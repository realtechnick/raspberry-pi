#!/usr/bin/env python3
"""
Droplets v2 — glass redesign (design lab, VM only).

Boss's critique of v1 (2026-12-15): the bubbles were garish, opaque,
not glassy — sheen was rough white circles, no color pulled from
behind. This rewrite builds each bubble as actual fake glass:

  - the backdrop behind the bubble is cropped, magnified ~6% and
    shifted (a refraction fake), so the sky/hills show *through* it;
  - the cluster color is only a dye wash over that backdrop;
  - shape is an amorphous blob (polar harmonics), never a circle;
  - light comes from a rim that is bright top-left and deep at the
    bottom (glass thickness), an elongated specular streak, an inner
    top shade, and a soft caustic pool at the bottom — no stickers.

Bubbles are dynamic: radius = label-fit floor x importance x time.
Importance is stated per item or inferred (hub dishes, the evening's
planned session, errands before they happen). Time swells a cluster
as its part of the day arrives and lets it subside after. Done items
go clear and shrink. Two frames of the same Tuesday are rendered —
10:00 AM and 6:30 PM — so the breathing is visible.

Geography kept from v1 at Boss's word: two hills at the bottom,
distinct but together — the left carries the TOGETHER cluster, the
right carries KELSIE's.
"""

import math
import os
import random
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 3840, 2160
FONT_PATH = os.path.expanduser("~/.local/share/fonts/Nunito.ttf")
SS = 2  # supersample for bubble tiles

INK_DEEP = (7, 44, 63)
DONE_INK = (88, 118, 132)
# live ink (set by render()). Kelsie's ruling (v20 review): the
# font stays DARK at every hour — the pale night ink was hard to
# read against the luminous glass. Night adjustment = deepen
# toward near-black + a stronger white halo behind the glyphs,
# never a light font.
INK_NOW = INK_DEEP
DONE_NOW = DONE_INK
DK_NOW = 0.0
SUB_NOW = (10, 70, 96)
HALO_NOW = 80

# ---------------------------------------------------------------- helpers

def lerp(c1, c2, t):
    return tuple(int(round(a + (b - a) * t)) for a, b in zip(c1, c2))

def shade(c, f):
    return tuple(max(0, min(255, int(round(v * f)))) for v in c)

def mix(c1, c2, t):
    return lerp(c1, c2, t)

FONT_FAMILY = "sn_pro"   # adopted (Boss, v41); others on the shelf

# family -> (file stem, {weight bucket: file weight}). Roboto
# has no 600/800 statics — its buckets land on 700/900.
FAMILIES = {
    "nunito_sans": ("NunitoSans",
                    {600: 600, 700: 700, 800: 800, 900: 900}),
    "sn_pro": ("SNPro", {600: 600, 700: 700, 800: 800, 900: 900}),
    "roboto": ("Roboto", {600: 700, 700: 700, 800: 900, 900: 900}),
}

def font(size, weight=800):
    # Static weights on disk per family; the variable Nunito
    # stays as fallback if they're missing.
    pick = 900 if weight >= 850 else 800 if weight >= 750 \
        else 700 if weight >= 650 else 600
    stem, wmap = FAMILIES.get(FONT_FAMILY, FAMILIES["nunito_sans"])
    path = os.path.expanduser(
        f"~/.local/share/fonts/{stem}-{wmap[pick]}.ttf")
    if os.path.exists(path):
        return ImageFont.truetype(path, int(size))
    f = ImageFont.truetype(FONT_PATH, int(size))
    try:
        f.set_variation_by_axes([weight])
    except Exception:
        pass
    return f

def wrap(draw, text, fnt, max_w):
    words = text.split()
    lines, cur = [], ""
    for w_ in words:
        trial = (cur + " " + w_).strip()
        if draw.textlength(trial, font=fnt) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w_
    if cur:
        lines.append(cur)
    return lines

_NOISE_TILE = None


def _noise_tile(size=1024):
    """Deterministic triangular dither tile: values in
    {0, 1, 2} with probabilities 1/4, 1/2, 1/4, so adding
    (tile - 1) to a channel is a +/-1-level triangular
    dither — the standard cure for gradient banding at 8
    bits per channel. Built once from a fixed seed; the
    field is identical every render, so frame-to-frame
    pixel diffs stay exact and animation doesn't shimmer.
    v57: pure PIL/stdlib — v56 used numpy, which the Pi
    doesn't have; randbytes keeps this fast everywhere."""
    global _NOISE_TILE
    if _NOISE_TILE is None:
        rng = random.Random(20261217)
        b1 = rng.randbytes(size * size)
        b2 = rng.randbytes(size * size)
        data = bytes((x > 127) + (y > 127)
                     for x, y in zip(b1, b2))
        _NOISE_TILE = Image.frombytes("L", (size, size), data)
    return _NOISE_TILE


def _dither(img):
    """Dither an RGBA image's color channels (alpha
    untouched) with the shared noise tile and return the
    new image. The tile repeats every 1024 px; at +/-1
    level the repetition is invisible."""
    from PIL import ImageChops
    tile = _noise_tile()
    w, h = img.size
    noise = Image.new("L", (w, h))
    for yy in range(0, h, tile.height):
        for xx in range(0, w, tile.width):
            noise.paste(tile, (xx, yy))
    r, g, b, a = img.split()
    return Image.merge("RGBA", (
        ImageChops.add(r, noise, 1, -1),
        ImageChops.add(g, noise, 1, -1),
        ImageChops.add(b, noise, 1, -1), a))


def vgrad(size, stops):
    # v56/v57: the gradient is computed in FLOAT (the old
    # per-row integer lerp left the dusk sky with ~185
    # distinct colors over 720 rows — flat runs up to 20 px
    # tall, i.e. visible bands), and background() dithers
    # the finished sky on top. PIL is 8 bits per channel
    # end to end and so is the panel path, so the
    # smoothness has to come from dither, not bit depth.
    w_, h_ = size
    strip = Image.new("RGB", (1, h_))
    px = strip.load()
    stops = sorted(stops)
    for y in range(h_):
        t = y / max(1, h_ - 1)
        c = stops[-1][1]
        for i in range(len(stops) - 1):
            p0, c0 = stops[i]
            p1, c1 = stops[i + 1]
            if p0 <= t <= p1:
                f = (t - p0) / max(1e-6, p1 - p0)
                c = tuple(c0[k] + (c1[k] - c0[k]) * f
                          for k in range(3))
                break
        px[0, y] = tuple(int(round(v)) for v in c)
    return strip.resize((w_, h_))

# ---------------------------------------------------------------- backdrop

# ------------------------------------------------------- sun & sky
# The full span of the day behind the droplets (Boss, 2026-12-15):
# a real sun arcing left/sunrise -> right/sunset over Wyoming, PA,
# the sky keyed to its altitude, a moon on the same arc at night.
# Solar math adapted from the time view's frame-lab sun.py (NOAA
# approximation, ~2 min accuracy — plenty for design work).

from datetime import date as _date

_LAT, _LON = 41.3122, -75.8366

def _sun_event(day, sunrise):
    import math as _m
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    N = day.timetuple().tm_yday
    lng_hour = _LON / 15.0
    t = N + ((6 if sunrise else 18) - lng_hour) / 24.0
    M = 0.9856 * t - 3.289
    L = (M + 1.916 * _m.sin(_m.radians(M))
         + 0.020 * _m.sin(_m.radians(2 * M)) + 282.634) % 360
    RA = _m.degrees(_m.atan(0.91764 * _m.tan(_m.radians(L)))) % 360
    RA += (_m.floor(L / 90) * 90 - _m.floor(RA / 90) * 90)
    RA /= 15.0
    sin_dec = 0.39782 * _m.sin(_m.radians(L))
    cos_dec = _m.cos(_m.asin(sin_dec))
    cos_h = ((_m.cos(_m.radians(90.833))
              - sin_dec * _m.sin(_m.radians(_LAT)))
             / (cos_dec * _m.cos(_m.radians(_LAT))))
    cos_h = max(-1.0, min(1.0, cos_h))
    Hh = _m.degrees(_m.acos(cos_h))
    if sunrise:
        Hh = 360 - Hh
    Hh /= 15.0
    T = Hh + RA - 0.06571 * t - 6.622
    ut = T - lng_hour
    midnight_utc = datetime(day.year, day.month, day.day,
                            tzinfo=ZoneInfo("UTC"))
    local = (midnight_utc + timedelta(hours=ut)).astimezone(
        ZoneInfo("America/New_York"))
    while local.date() < day:
        local += timedelta(days=1)
    while local.date() > day:
        local -= timedelta(days=1)
    return local

def _sun_times(day):
    sr = _sun_event(day, True)
    ss = _sun_event(day, False)
    noon = sr + (ss - sr) / 2
    N = day.timetuple().tm_yday
    decl = 23.45 * math.sin(math.radians(360 * (284 + N) / 365.0))
    max_alt = 90.0 - _LAT + decl
    dec = lambda d: d.hour + d.minute / 60.0 + d.second / 3600.0
    return dec(sr), dec(ss), dec(noon), max_alt

H_SR, H_SS, H_NOON, MAX_ALT = _sun_times(_date.today())

# True-altitude model (v74, Boss, Dec 17): the old curve was
# a sine fitted between sunrise and sunset by day and a
# shallow -15 deg sine spread over the whole night — it sank
# the sun far too slowly after sunset (it claimed -2.5 deg
# at 5:22 PM on Dec 17 when the real sun stood at -9 deg),
# so the board sat in sunset orange an hour after dark.
# Now: declination for TODAY's date, the hour angle anchored
# exactly on the real sunrise/sunset, altitude from the
# spherical formula — the steepness is physics, not a fit.
_N_TODAY = _date.today().timetuple().tm_yday
_DECL = math.radians(
    23.45 * math.sin(math.radians(360 * (284 + _N_TODAY) / 365.0)))
_LAT_R = math.radians(_LAT)
_COSH0 = ((math.sin(math.radians(-0.583))
           - math.sin(_LAT_R) * math.sin(_DECL))
          / (math.cos(_LAT_R) * math.cos(_DECL)))
_H0 = math.degrees(math.acos(max(-1.0, min(1.0, _COSH0))))

def sun_alt(hour):
    """Sun altitude in degrees at a decimal hour, today."""
    h = hour % 24.0
    if H_SR <= h <= H_SS:
        H = -_H0 + 2 * _H0 * (h - H_SR) / (H_SS - H_SR)
    else:
        if h < H_SR:
            h += 24.0
        H = _H0 + (360.0 - 2 * _H0) * (h - H_SS) / (
            24.0 - H_SS + H_SR)
    s = (math.sin(_LAT_R) * math.sin(_DECL)
         + math.cos(_LAT_R) * math.cos(_DECL)
         * math.cos(math.radians(H)))
    return math.degrees(math.asin(max(-1.0, min(1.0, s))))

def darkness(hour):
    """0 = full day, 1 = deep night, keyed to TRUE altitude:
    twilight's end (-6 deg) reads ~2/3 dark, full night
    by -11 deg."""
    t = max(0.0, min(1.0, (2.0 - sun_alt(hour)) / 13.0))
    return t * t * (3 - 2 * t)

# Night tint (Boss, 2026-12-22): the panel has a cool cast, so
# the whole droplets scene warms after dark. wlsunset cannot do
# this -- the vc4 KMS driver rejects its gamma ramps (proven
# 2026-11-29, see board.py) -- so the tint is baked into the
# render itself. Boss's rule: the tint starts moving at sunset,
# lands at the full deep scale by 19:00, holds through the
# night, ramps out over the last hour before sunrise, and stays
# off all day (no tint in the AM). The deep scale is the classic
# board's night tint.
TINT_DEEP = (1.00, 0.68, 0.44)
# Standing daytime warm grade, as a fraction of the night
# tint (Boss, 2026-12-28: "not quite as warm as night, but
# warmer than it is currently" — panel cool-cast correction).
DAY_WARM = 0.40

def _smooth01(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)

def night_tint(hour):
    """(f, (sr, sg, sb)) at a decimal hour: f is the tint
    strength 0..1; the scale lerps (1, 1, 1) -> TINT_DEEP.
    The DAY_WARM floor (Boss, 2026-12-28) is a standing warm
    grade under the whole day: this panel's white runs cool
    (its warmest calibration, nominal D65, measures ~7000K),
    so a partial night tint stays on at all hours and the
    night ramp climbs from the floor to full over it.
    Luminance rule (Boss's catch, 2026-12-28): a bare channel
    scale darkens as it warms and greys the blues — measured
    at 0.40: sky luminance -11.5%, blue chroma halved. So
    the scale is renormalized to hold white's luminance at
    a target that follows the NIGHT fraction only: 1.0 by
    day (warm at full brightness) easing to the deep tint's
    own 0.748 at full night — which leaves the settled
    night scale bit-identical to before."""
    h = hour % 24.0
    if h >= H_SS:
        # evening: ramp in from sunset, full by 19:00 (or, when
        # sunset falls after 19:00, 45 min after sunset)
        full_by = 19.0 if H_SS < 19.0 else H_SS + 0.75
        n = _smooth01((h - H_SS) / max(0.05, full_by - H_SS))
    elif h < H_SR:
        # small hours: hold, then out over the last hour
        # before sunrise
        n = _smooth01((H_SR - h) / 1.0)
    else:
        n = 0.0
    f = max(n, DAY_WARM)
    raw = tuple(1.0 + (d - 1.0) * f for d in TINT_DEEP)
    lum_raw = 0.299 * raw[0] + 0.587 * raw[1] + 0.114 * raw[2]
    lum_deep = 0.299 * TINT_DEEP[0] + 0.587 * TINT_DEEP[1] \
        + 0.114 * TINT_DEEP[2]
    lum_want = 1.0 + (lum_deep - 1.0) * n
    k = lum_want / lum_raw if lum_raw else 1.0
    return f, tuple(s * k for s in raw)

def apply_tint(img, scale):
    """Channel-scale an image by (sr, sg, sb) via per-channel
    LUTs. Alpha, if any, passes through untouched."""
    sr, sg, sb = scale
    if sr == 1.0 and sg == 1.0 and sb == 1.0:
        return img
    luts = [[min(255, int(round(i * s))) for i in range(256)]
            for s in (sr, sg, sb)]
    bands = img.split()
    out = [bands[0].point(luts[0]), bands[1].point(luts[1]),
           bands[2].point(luts[2])] + list(bands[3:])
    return Image.merge(img.mode, out)

def fmt_time(h):
    h = h % 24
    hh = int(h)
    mm = int(round((h - hh) * 60))
    if mm == 60:
        hh, mm = (hh + 1) % 24, 0
    return f"{hh % 12 or 12}:{mm:02d} {'AM' if hh < 12 else 'PM'}"

# sky gradient stops (t = 0, .34, .60, .80, 1) keyed by sun altitude
SKY_KEYS = [
    (-16.0, [(8, 14, 40), (16, 26, 62), (34, 44, 88),
             (26, 44, 66), (14, 30, 40)]),
    (-8.0,  [(24, 36, 82), (52, 68, 120), (104, 102, 148),
             (66, 84, 96), (28, 50, 56)]),
    (-2.5,  [(50, 82, 146), (104, 126, 178), (216, 150, 128),
             (150, 130, 96), (66, 94, 72)]),
    (1.5,   [(86, 158, 226), (140, 198, 242), (246, 214, 168),
             (196, 222, 158), (140, 220, 140)]),
    (8.0,   [(100, 184, 238), (150, 214, 248), (226, 244, 252),
             (198, 242, 204), (152, 232, 152)]),
    (26.0,  [(104, 192, 242), (152, 218, 249), (224, 246, 255),
             (198, 244, 206), (154, 234, 154)]),
]

def sky_stops(hour):
    alt = sun_alt(hour)
    keys = SKY_KEYS
    if alt <= keys[0][0]:
        cols = keys[0][1]
    elif alt >= keys[-1][0]:
        cols = keys[-1][1]
    else:
        for i in range(len(keys) - 1):
            a0, c0 = keys[i]
            a1, c1 = keys[i + 1]
            if a0 <= alt <= a1:
                t = (alt - a0) / (a1 - a0)
                cols = [lerp(x, y, t) for x, y in zip(c0, c1)]
                break
    cols = list(cols)
    # descending sun warms the horizon band (sunset is not dawn run
    # backwards) — a TWILIGHT effect only (v74 follow-up, Boss):
    # the fade factor now dies as the sun sinks from -2 to -7 deg.
    # Ungated, it burned at full strength all night and left a
    # warm mauve band on the horizon at 2 AM.
    if hour > H_NOON and alt < 7:
        w = 0.30 * (1 - max(0.0, alt) / 7.0)
        if alt < -2.0:
            w *= max(0.0, (alt + 7.0) / 5.0)
        cols[2] = lerp(cols[2], (255, 166, 92), w)
        cols[3] = lerp(cols[3], (240, 170, 110), w)
    return [(0.00, cols[0]), (0.34, cols[1]), (0.60, cols[2]),
            (0.80, cols[3]), (1.00, cols[4])]

def _glow_sprite(size, rgb, peak, power=2.0):
    # numpy-free (v57 follow-up — the Pi has no numpy): the
    # falloff is perfectly smooth, so it's computed on a
    # small grid and upscaled bicubic; visually identical.
    S = 128
    small = Image.new("L", (S, S))
    px = small.load()
    c = (S - 1) / 2.0
    for yy in range(S):
        for xx in range(S):
            r = math.hypot(xx - c, yy - c) / (S / 2)
            px[xx, yy] = int(max(0.0, 1.0 - r) ** power * peak)
    out = Image.new("RGBA", (size, size), rgb + (0,))
    out.putalpha(small.resize((size, size), Image.BICUBIC))
    return out

WX_TREAT = {
    "clear":    dict(desat=0.0,  dim=1.0,  sun=1.0,  precip=None,
                     cloud=None, cloud_dark=None, cloud_a=0),
    "overcast": dict(desat=0.58, dim=0.86, sun=0.45, precip=None,
                     cloud=(168, 178, 192), cloud_dark=(104, 114, 130),
                     cloud_a=150, blur=88),
    "rain":     dict(desat=0.62, dim=0.82, sun=0.25, precip="rain",
                     cloud=(112, 124, 140), cloud_dark=(74, 86, 104),
                     cloud_a=165, blur=80),
    "snow":     dict(desat=0.38, dim=1.05, sun=0.40, precip="snow",
                     cloud=(228, 234, 242), cloud_dark=(168, 180, 198),
                     cloud_a=138, blur=96),
}

def wx_from_wmo(code):
    """Open-Meteo WMO code -> droplets condition. The production
    feed reads the same wx_cache.json the classic board keeps."""
    if code in (0, 1):
        return "clear"
    if code in (2, 3, 45, 48):
        return "overcast"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow"
    return "rain"   # drizzle, rain, showers, thunder -> rain

def weather_layer(hour, t, weather):
    """Clouds + precipitation on a transparency. In production
    this rides the animated middle layer with the underlay and
    the beads, so the weather moves smoothly while the droplets
    stay baked. Rain and snow fall BEHIND the glass: the board
    is a window, and the day stays dry inside it."""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if weather == "clear":
        return layer
    tr = WX_TREAT[weather]
    cl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    cd = ImageDraw.Draw(cl)
    rngc = random.Random(1234)
    drift = (t * 7) % 900
    for _ in range(26):
        cx = (rngc.uniform(0, W + 1200) + drift) % (W + 1200) - 600
        cy = rngc.uniform(30, 540)
        rx = rngc.uniform(340, 780)
        ry = rx * 0.34
        cd.ellipse([cx - rx, cy - ry, cx + rx, cy + ry],
                   fill=tr["cloud_dark"] + (int(tr["cloud_a"] * 0.8),))
        cd.ellipse([cx - rx * 0.92, cy - ry * 1.5, cx + rx * 0.92,
                    cy + ry * 0.4],
                   fill=tr["cloud"] + (tr["cloud_a"],))
    # soft and diffuse (Boss): a long blur melts the puffs into
    # one breathing cloud mass
    layer.alpha_composite(cl.filter(
        ImageFilter.GaussianBlur(tr.get("blur", 55))))
    d = ImageDraw.Draw(layer)
    if tr["precip"] == "rain":
        rngr = random.Random(777)
        for _ in range(150):
            x0 = rngr.uniform(0, W + 300)
            y0 = rngr.uniform(0, H + 240)
            ln = rngr.uniform(52, 96)
            spd = rngr.uniform(760, 1080)
            y = (y0 + t * spd) % (H + 240) - 120
            x = x0 - y * 0.12
            d.line([x, y, x - ln * 0.22, y + ln],
                   fill=(198, 220, 242, 84), width=3)
    elif tr["precip"] == "snow":
        rngs2 = random.Random(555)
        for _ in range(120):
            x0 = rngs2.uniform(0, W)
            y0 = rngs2.uniform(0, H + 120)
            r = rngs2.uniform(3, 9)
            spd = rngs2.uniform(55, 130)
            ph = rngs2.uniform(0, 6.28)
            y = (y0 + t * spd) % (H + 120) - 60
            x = x0 + math.sin(t * 0.7 + ph) * 34
            a = int(rngs2.uniform(90, 175))
            d.ellipse([x - r, y - r, x + r, y + r],
                      fill=(245, 249, 255, a))
    return layer

def background(hour, variant="pools", t=0.0, with_underlay=True,
               weather="clear"):
    alt = sun_alt(hour)
    dk = darkness(hour)
    img = vgrad((W, H), sky_stops(hour)).convert("RGBA")

    # stars, fading in with darkness (deterministic field)
    if dk > 0.03:
        st = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sdd = ImageDraw.Draw(st)
        rngs = random.Random(99)
        for _ in range(240):
            sx = rngs.uniform(0, W)
            sy = (rngs.random() ** 1.4) * H * 0.74
            sr_ = rngs.uniform(1.6, 4.4)
            sa = int(dk * rngs.uniform(50, 190))
            sdd.ellipse([sx - sr_, sy - sr_, sx + sr_, sy + sr_],
                        fill=(235, 242, 255, sa))
        img.alpha_composite(st)

    # aurora ribbons: NOT drawn here anymore (Boss,
    # 2026-12-18) -- the spec lives in RIBBONS below, the
    # feed exports it via threads.json, and bubbled
    # animates the bands live (soft sprites, traveling
    # wave). The composite fallback simply goes without
    # them; the live split board is the real surface.

    horizon_y = H * 0.80
    if alt > -2.5:
        # the big sun, arcing sunrise-left to sunset-right
        p = max(0.0, min(1.0, (hour - H_SR) / (H_SS - H_SR)))
        sx = 430 + (W - 860) * p
        sy = horizon_y - math.sin(math.pi * p) * H * 0.58
        s = math.sin(math.pi * max(0.001, p)) ** 0.5
        s *= WX_TREAT[weather]["sun"]   # cloud swallows the sun
        scol = lerp((255, 158, 74), (255, 246, 218),
                    max(0.0, min(1.0, alt / 18.0)))
        wash = _glow_sprite(1500, scol, int(118 * s))
        img.alpha_composite(wash, (int(sx - 750), int(sy - 750)))
        core = _glow_sprite(620, scol, int(150 * s), power=1.4)
        img.alpha_composite(core, (int(sx - 310), int(sy - 310)))
        if abs(alt) < 5:  # horizon glow at dawn / dusk
            hg = _glow_sprite(1700, (255, 170, 100),
                              int(105 * (1 - abs(alt) / 5.0)))
            img.alpha_composite(hg, (int(sx - 850),
                                     int(horizon_y - 850)))
    elif dk > 0.25:
        # the moon takes the same arc through the night
        span = 24 - H_SS + H_SR
        q = ((hour - H_SS) if hour > H_SS
             else (hour + 24 - H_SS)) / span
        mx = 430 + (W - 860) * q
        my = horizon_y - math.sin(math.pi * q) * H * 0.44
        mg = _glow_sprite(760, (205, 222, 250),
                          int(95 * dk * WX_TREAT[weather]["sun"]))
        img.alpha_composite(mg, (int(mx - 380), int(my - 380)))
        ml = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        md = ImageDraw.Draw(ml)
        mr = 52
        md.ellipse([mx - mr, my - mr, mx + mr, my + mr],
                   fill=(233, 239, 249,
                         int(172 * dk
                             * (0.35 + 0.65
                                * WX_TREAT[weather]["sun"]))))
        # softened (v52): the disc's hard bright edge used to
        # cross a droplet's rim without changing character,
        # so the eye read the moon as pasted ON TOP of the
        # glass even though it sits in the background layer.
        # A hazier, dimmer low moon reads as what it is — a
        # distant sky object behind the window.
        ml = ml.filter(ImageFilter.GaussianBlur(5))
        img.alpha_composite(ml)

    # weather treatment: the whole sky mutes under cloud —
    # desaturate + dim everything rendered so far (sky, sun,
    # ribbons, stars). The droplets stay vivid against it:
    # the household's day glows through the gloom.
    if weather != "clear":
        from PIL import ImageEnhance
        tr = WX_TREAT[weather]
        flat = img.convert("RGB")
        flat = ImageEnhance.Color(flat).enhance(1 - tr["desat"])
        flat = ImageEnhance.Brightness(flat).enhance(tr["dim"])
        img = flat.convert("RGBA")
        if weather == "snow":
            # ground cover (Boss): a soft white fall over the
            # low field, deepening toward the bottom edge
            strip = Image.new("L", (1, 256))
            for i in range(256):
                strip.putpixel((0, i), int(112 * (i / 255) ** 1.6))
            bh = int(H * 0.42)
            band = Image.merge("RGBA", (
                Image.new("L", (W, bh), 238),
                Image.new("L", (W, bh), 244),
                Image.new("L", (W, bh), 252),
                strip.resize((W, bh))))
            gw = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            gw.alpha_composite(band, (0, H - bh))
            img.alpha_composite(gw)
        # static cloud deck (Boss, 2026-12-28): the clouds
        # live in the baked sky — in the animated layer
        # their drift never read as motion anyway, and
        # baking them costs the frame loop nothing. Same
        # puffs as weather_layer's spec (fixed seed, so the
        # deck is identical every render), minus the drift.
        cl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        cd = ImageDraw.Draw(cl)
        rngc = random.Random(1234)
        for _ in range(26):
            cx = rngc.uniform(0, W + 1200) - 600
            cy = rngc.uniform(30, 540)
            rx = rngc.uniform(340, 780)
            ry = rx * 0.34
            cd.ellipse([cx - rx, cy - ry, cx + rx, cy + ry],
                       fill=tr["cloud_dark"]
                       + (int(tr["cloud_a"] * 0.8),))
            cd.ellipse([cx - rx * 0.92, cy - ry * 1.5,
                        cx + rx * 0.92, cy + ry * 0.4],
                       fill=tr["cloud"] + (tr["cloud_a"],))
        img.alpha_composite(cl.filter(
            ImageFilter.GaussianBlur(tr.get("blur", 55))))

    if variant == "hills":
        # two hills — distinct, but together. Left carries TOGETHER
        # and is warm sand (rose glass over green grass mixes to
        # mud); right carries KELSIE and stays green. Both sink
        # toward night tones as the light goes.
        # (Kelsie, v19 review: they read as "misplaced circles" —
        # variants below are the alternatives she asked for.)
        hills = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        hd = ImageDraw.Draw(hills)
        sand = lerp((222, 170, 108), (64, 58, 92), dk) + (132,)
        grn = lerp((82, 188, 94), (26, 62, 74), dk) + (128,)
        hd.ellipse([-350, H - 640, 2350, H + 520], fill=sand)
        hd.ellipse([1750, H - 560, 4250, H + 580], fill=grn)
        img.alpha_composite(hills.filter(ImageFilter.GaussianBlur(6)))
        hd2 = ImageDraw.Draw(img)
        ga = int(85 * (1 - 0.45 * dk))
        hd2.arc([-350, H - 640, 2350, H + 520], 185, 303,
                fill=(255, 255, 255, ga), width=4)
        hd2.arc([1750, H - 560, 4250, H + 580], 224, 325,
                fill=(255, 255, 255, int(78 * (1 - 0.45 * dk))),
                width=4)
    elif variant == "shore":
        # ONE continuous rolling shoreline — the two grounds become
        # a single landmass (distinct but together, literally), with
        # a nearer darker ridge for depth. No circles.
        shore = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sdd = ImageDraw.Draw(shore)
        crest = []
        for x in range(0, W + 1, 40):
            y = (H - 360 + 95 * math.sin(x / 880 + 1.1)
                 + 46 * math.sin(x / 347 + 0.4))
            crest.append((x, y))
        far = lerp((104, 198, 110), (34, 68, 80), dk) + (150,)
        sdd.polygon(crest + [(W, H), (0, H)], fill=far)
        crest2 = []
        for x in range(0, W + 1, 40):
            y = (H - 130 + 40 * math.sin(x / 640 + 3.4)
                 + 22 * math.sin(x / 291 + 1.2))
            crest2.append((x, y))
        near = lerp((74, 168, 84), (22, 50, 62), dk) + (175,)
        sdd.polygon(crest2 + [(W, H), (0, H)], fill=near)
        img.alpha_composite(shore.filter(ImageFilter.GaussianBlur(3)))
        hd2 = ImageDraw.Draw(img)
        hd2.line(crest, fill=(255, 255, 255,
                              int(64 * (1 - 0.45 * dk))), width=4)
    # variant "pools": no ground at all — clusters get soft color
    # pools of light under their bubbles in render() instead.

    if with_underlay:
        img.alpha_composite(underlay_layer(hour, t))
    # v56: one dither over the finished background — the
    # weather treatment's enhance ops and the glow sprites
    # re-quantize the sky after vgrad's own dither, so the
    # last word before the glass goes on is a fresh noise
    # field. Fixed seed: identical every render.
    return _dither(img)

def underlay_layer(hour, t=0.0):
    """Soft bubbles floating behind everything (Kelsie, 2026-12-15).
    The old sparkle motif — an arc with a dot under it — read as
    "weird boobies" to her and is GONE. These are plain luminous
    discs: faint fill, a soft rim of light, a gentle top glow, the
    whole layer blurred a touch so they sit out of focus. They
    RISE slowly with the hour, and drift with t when animated.
    As its own layer, this is the piece that becomes a snowd-style
    live underlay daemon in the layered production design."""
    dk = darkness(hour)
    und = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ud = ImageDraw.Draw(und)
    rngu = random.Random(31)
    # night bokeh (Boss, Dec 17): same curve as bubbled.c —
    # discs fade hard and swell as darkness deepens, and the
    # whole layer blurs wider, so night reads as diffuse
    # bokeh instead of distinct circles
    fade = 1 - 0.30 * dk - 0.45 * dk * dk
    grow = 1 + 0.45 * dk

    def _ubub(bx, by, br, tint, strength):
        br = br * grow
        a_fill = int(21 * strength * fade)
        ud.ellipse([bx - br, by - br, bx + br, by + br],
                   fill=tint + (a_fill,))
        a_rim = int(52 * strength * fade)
        ud.ellipse([bx - br, by - br, bx + br, by + br],
                   outline=(255, 255, 255, a_rim),
                   width=max(2, int(br * 0.055)))
        # soft top glow — a squashed, offset wash, NOT a dot
        gw, gh = br * 1.15, br * 0.52
        ud.ellipse([bx - gw / 2, by - br * 0.78 - gh / 2,
                    bx + gw / 2, by - br * 0.78 + gh / 2],
                   fill=(255, 255, 255, int(a_rim * 0.5)))

    for _ in range(17):
        br = rngu.uniform(26, 130)
        bx0 = rngu.uniform(0, W)
        rate = rngu.uniform(14, 42)          # px per hour, rising
        base_y = rngu.uniform(0, H + 400)
        phase = rngu.uniform(0, 6.28)
        tint = rngu.choice([(255, 255, 255), (210, 235, 255),
                            (255, 240, 220), (225, 250, 235)])
        # animation drift: a wide spread of speeds — some bubbles
        # barely creep, some sail (Boss: "most are static, they can
        # move a bit more, some fast some slow") — plus a per-bubble
        # sway with its own amplitude and frequency
        speed = rngu.uniform(8, 45)
        sway_a = rngu.uniform(10, 34)
        sway_f = rngu.uniform(0.3, 0.8)
        by = (base_y - hour * rate - t * speed) % (H + 400) - 200
        bx = bx0 + math.sin(t * sway_f + phase) * sway_a
        _ubub(bx, by, br, tint, rngu.uniform(0.6, 1.15))
    # hero bubbles: three on deliberate tracks that carry them UNDER
    # the big glass droplets during an animated clip, so the glass
    # refraction visibly bends them as they pass beneath (Boss's
    # ask: the underlay should highlight the bubbles' transparency)
    for (sx, sy, vx, vy, br) in [
            (2430, 1270, 56, -40, 95),    # under Ramen ~t=9
            (660, 2080, 48, -27, 80),     # under Photograph ~t=10
            (1680, 1180, 44, -42, 64)]:   # under Cardboard ~t=9
        _ubub(sx + vx * t, sy + vy * t, br, (255, 255, 255), 1.55)
    return und.filter(ImageFilter.GaussianBlur(3 + 9 * dk))

# ---------------------------------------------------------------- glass

def blob_points(cx, cy, R, seed, squash=0.96):
    """Amorphous blob outline: polar harmonics, deterministic per seed."""
    rng = random.Random(seed)
    h1 = (rng.uniform(0.020, 0.034), rng.uniform(0, 6.28), 3)
    h2 = (rng.uniform(0.012, 0.022), rng.uniform(0, 6.28), 5)
    h3 = (rng.uniform(0.008, 0.016), rng.uniform(0, 6.28), 2)
    pts = []
    for i in range(121):
        th = 2 * math.pi * i / 120
        rr = R * (1 + h1[0] * math.sin(h1[2] * th + h1[1])
                  + h2[0] * math.sin(h2[2] * th + h2[1])
                  + h3[0] * math.sin(h3[2] * th + h3[1]))
        pts.append((cx + rr * math.cos(th), cy + rr * math.sin(th) * squash))
    return pts

def _path_at(pts, cx, cy, f):
    """The same blob scaled toward its center by factor f."""
    return [(cx + (x - cx) * f, cy + (y - cy) * f) for (x, y) in pts]

# The dinner rating heart (Boss, 2026-12-21): dusty rose —
# softer and greyer than Kelsie's bubblegum pink, deeper
# than a blush; distinct from together's raspberry too.
DUSTY_ROSE = (208, 138, 152)
# Rating tiers (Boss, 2026-12-22): 6-7 earns a green
# rounded box; 5 or lower, a brown poop.
BOX_GREEN = (104, 186, 102)
POOP_BROWN = (122, 74, 38)

def box_points(cx, cy, R, squash=0.96):
    """A rounded box: a superellipse (exponent ~4.5) —
    squarish sides, generously rounded corners, spanning
    the blob's footprint."""
    e = 2.0 / 4.5
    pts = []
    for i in range(121):
        t = 2 * math.pi * i / 120
        c, s = math.cos(t), math.sin(t)
        x = math.copysign(abs(c) ** e, c)
        y = math.copysign(abs(s) ** e, s)
        pts.append((cx + R * x, cy + R * squash * y))
    return pts

def poop_points(cx, cy, R):
    """The poop silhouette: a union of stacked ellipses —
    three swirl tiers plus the offset curl tip — traced
    as one outline by ray-casting from an interior point
    (the farthest ellipse intersection per direction).
    A width-profile polygon collapsed into a fin, and an
    ellipse-union MASK left the sheen tracing the wrong
    path; the ray-cast outline keeps mask, rim and sheen
    all on the same contour (2026-12-22 proofs)."""
    ell = [(0.00, 0.38, 0.98, 0.52), (0.03, 0.02, 0.80, 0.46),
           (0.07, -0.31, 0.55, 0.38), (0.22, -0.56, 0.26, 0.24)]
    ox, oy = cx + 0.05 * R, cy + 0.05 * R
    pts = []
    for i in range(121):
        th = 2 * math.pi * i / 120
        dx, dy = math.cos(th), math.sin(th)
        best = 0.0
        for (ex, ey, rx, ry) in ell:
            exx, eyy = cx + ex * R, cy + ey * R
            ux, uy = (ox - exx) / (rx * R), (oy - eyy) / (ry * R)
            vx, vy = dx / (rx * R), dy / (ry * R)
            a = vx * vx + vy * vy
            b = 2 * (ux * vx + uy * vy)
            c = ux * ux + uy * uy - 1
            disc = b * b - 4 * a * c
            if disc < 0:
                continue
            sq = math.sqrt(disc)
            for t in ((-b + sq) / (2 * a), (-b - sq) / (2 * a)):
                if t > best:
                    best = t
        pts.append((ox + best * dx, oy + best * dy))
    return pts

def heart_points(cx, cy, R):
    """A true parametric heart in the blob's footprint:
    x = 16 sin^3 t, y = 13 cos t - 5 cos 2t - 2 cos 3t
    - cos 4t, y flipped for screen space, the curve's
    bounding box centered on (cx, cy) and scaled so its
    long side spans 2R."""
    raw = []
    for i in range(121):
        t = 2 * math.pi * i / 120
        hx = 16 * math.sin(t) ** 3
        hy = 13 * math.cos(t) - 5 * math.cos(2 * t) \
            - 2 * math.cos(3 * t) - math.cos(4 * t)
        raw.append((hx, -hy))
    xs = [p[0] for p in raw]
    ys = [p[1] for p in raw]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    s = 2 * R / max(x1 - x0, y1 - y0)
    mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    return [(cx + (x - mx) * s, cy + (y - my) * s)
            for (x, y) in raw]

def _heart_glow(img, cx, cy, R):
    """The halo Boss asked for around the rating heart:
    two nested heart silhouettes, rose-red, blurred wide
    so the heart sits in its own blush of light."""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.polygon(heart_points(cx, cy, R * 1.55),
              fill=(206, 84, 108, 44))
    d.polygon(heart_points(cx, cy, R * 1.30),
              fill=(216, 92, 116, 82))
    img.alpha_composite(layer.filter(
        ImageFilter.GaussianBlur(16)))

def _resize_rgba(img, size):
    """Resize an RGBA image without the dark fringe a plain resize
    bleeds in from transparent-black pixels (PIL resamples RGB and A
    independently, so the black RGB of fully transparent pixels
    contaminates the silhouette — it drew a thin dark contour around
    every bubble that survived three rounds of 'rim removal').
    Premultiply by alpha, resize, unpremultiply.
    numpy-free (v57 follow-up): PIL's own RGBa mode is the
    same premultiplied pipeline."""
    return img.convert("RGBa").resize(size, Image.LANCZOS) \
        .convert("RGBA")

def glass_bubble(img, cx, cy, R, color, seed, done=False, ghost=False,
                 squash=0.96, flat=False, shape="blob"):
    """Composite one glass blob onto img (img is the live canvas, so the
    backdrop crop refracts whatever is already beneath)."""
    pts = heart_points(cx, cy, R) if shape == "heart" \
        else box_points(cx, cy, R, squash) if shape == "box" \
        else poop_points(cx, cy, R) if shape == "poop" \
        else blob_points(cx, cy, R, seed, squash)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    pad = R * 0.22
    x0, y0 = int(min(xs) - pad), int(min(ys) - pad)
    x1, y1 = int(max(xs) + pad), int(max(ys) + pad)
    tw, th = x1 - x0, y1 - y0

    # (drop shadows live in render() now — a tile-clipped shadow cut
    #  off at the tile edge; Boss caught it in v9)
    # --- tile at supersample
    TW, TH = tw * SS, th * SS
    lpts = [((x - x0) * SS, (y - y0) * SS) for (x, y) in pts]
    lcx, lcy = (cx - x0) * SS, (cy - y0) * SS
    mask = Image.new("L", (TW, TH), 0)
    ImageDraw.Draw(mask).polygon(lpts, fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(2.0 * SS))
    # inner mask: ramps from 0 at the rim to full a little way inside.
    # Every interior light/shade layer is clipped by THIS, never by
    # the hard mask — so shading feathers out before it reaches the
    # rim instead of visibly clipping against the border (Boss, v10).
    inner = mask.filter(ImageFilter.GaussianBlur(5 * SS)).point(
        lambda v: 0 if v < 118 else min(255, (v - 118) * 4))

    tile = Image.new("RGBA", (TW, TH), (0, 0, 0, 0))

    # 1) refracted backdrop: crop a slightly smaller, shifted region of
    #    the canvas and stretch it to the tile — the world bends a
    #    little inside the glass.
    shrink = 0.045
    sx0 = int(cx - (cx - x0) * (1 - shrink) + R * 0.020)
    sy0 = int(cy - (cy - y0) * (1 - shrink) + R * 0.030)
    sx1 = int(cx + (x1 - cx) * (1 - shrink) + R * 0.020)
    sy1 = int(cy + (y1 - cy) * (1 - shrink) + R * 0.030)
    sx0, sy0 = max(0, sx0), max(0, sy0)
    sx1, sy1 = min(W, sx1), min(H, sy1)
    back = img.crop((sx0, sy0, sx1, sy1)).resize((TW, TH), Image.BICUBIC)
    back = back.filter(ImageFilter.GaussianBlur(1.1 * SS))
    from PIL import ImageEnhance
    back = ImageEnhance.Color(back.convert("RGB")).enhance(1.30) \
        .convert("RGBA")
    # alpha_composite, NOT paste: paste-with-mask blends the source
    # RGB toward transparent black across the mask's soft fringe,
    # leaving the fringe PREMULTIPLIED — every later composite then
    # treats it as straight alpha and darkens it a second time.
    # That double-darkened fringe was the "harsh line" around every
    # bubble (proven on a flat-background test bubble: a luminance
    # dip below BOTH interior and background, exactly at the edge).
    # ghost grey (Maddy flag, 2026-12-17): shared by both paths
    gcol = mix(color, (146, 150, 156), 0.78) \
        if (ghost and not done) else color
    if flat:
        # LAYERED MODE (Boss's design, v24): no backdrop to refract —
        # the tile is a transparency layer. The body is the dye color
        # at partial alpha; whatever moves beneath (the live underlay
        # daemon) shows through by plain compositing. Static
        # transparency instead of dynamic glass — accepted trade,
        # keeps the animated layer cheap.
        # ghost (tomorrow) must NOT read as done: done stays
        # clear/quiet in the cluster colour, a ghost goes
        # GREY (gcol, above) and fainter still.
        body_a = 20 if (ghost and not done) else \
            42 if (done or ghost) else BODY_ALPHA
        body = Image.new("RGBA", (TW, TH),
                         mix(gcol, (255, 255, 255), WHITE_MIX) + (255,))
        body.putalpha(mask.point(lambda v: v * body_a // 255))
        tile.alpha_composite(body)
    else:
        back.putalpha(mask)
        tile.alpha_composite(back)

        # 2) dye wash — lerp the refracted backdrop toward the
        #    cluster color. The lerp keeps the backdrop's shapes and
        #    luminance, so the world still bends through the glass.
        #    (An HSV hue-swing was tried in v8: blue->amber travels
        #    through green and split two-tone over mixed backdrops.
        #    Reverted. The one backdrop a lerp can't survive is rose
        #    over green — complements — so the TOGETHER cluster's
        #    hill is warm sand, not grass: see background().)
        dye_amt = 0.05 if (ghost and not done) else \
            DYE_DONE if (done or ghost) else DYE_AMT
        dye = Image.new("RGBA", (TW, TH),
                        mix(gcol, (255, 255, 255), WHITE_MIX) + (255,))
        tile = Image.composite(Image.blend(tile, dye, dye_amt),
                               tile, mask)

    # 3) soft top light — a cosine falloff across the WHOLE height,
    #    so the light dies out asymptotically and never draws its own
    #    edge across the bubble (v9's ended mid-bubble; Boss saw the
    #    line)
    light = Image.new("RGBA", (TW, TH), (0, 0, 0, 0))
    lg = Image.new("L", (1, TH))
    for yy in range(TH):
        t = yy / TH
        a = int(64 * (0.5 + 0.5 * math.cos(math.pi * t)) ** 1.5)
        lg.putpixel((0, yy), a if not (done or ghost) else a // 2)
    la = lg.resize((TW, TH))
    white = Image.new("RGBA", (TW, TH), (255, 255, 255, 255))
    white.putalpha(Image.composite(la, Image.new("L", (TW, TH), 0),
                                   inner))
    tile.alpha_composite(white.filter(ImageFilter.GaussianBlur(6 * SS)))

    # 4) caustic pool — light gathered at the bottom of the blob.
    #    Built as an alpha map over a constant color: blurring an RGBA
    #    layer blends its RGB toward transparent-black and fringes grey.
    from PIL import ImageChops
    # v53 (proactive, after Boss's v51 stamp catch): the pool was
    # the same centered ellipse on every droplet — same width,
    # same depth, same peak — so every bottom wore an identical
    # pale bowl. Seed-vary its drift, size, depth and strength
    # around the old averages (look preserved, stamp gone), and
    # add a smaller second lobe so the pool's edge is never a
    # clean ellipse arc. Light still gathers low; where exactly
    # is each droplet's own business.
    rng_c = random.Random(seed ^ 0xCA05)
    caus_l = Image.new("L", (TW, TH), 0)
    cd = ImageDraw.Draw(caus_l)
    cw = TW * (0.29 + 0.06 * rng_c.random())
    chh = TH * (0.125 + 0.03 * rng_c.random())
    ccx = lcx + TW * (rng_c.random() - 0.5) * 0.07
    ccy = lcy + TH * (0.29 + 0.035 * rng_c.random())
    lw = cw * (0.45 + 0.25 * rng_c.random())
    lh = chh * (0.55 + 0.30 * rng_c.random())
    lx = ccx + (rng_c.random() - 0.5) * cw * 0.9
    ly = ccy + (rng_c.random() - 0.5) * chh * 0.8
    # softened (v55, Boss: the pool "looks harsh and doesn't
    # blend into the droplet" — same complaint as the v54
    # sheen, same cure): a filled ellipse, however blurred,
    # keeps a plateau at full strength with a visible edge
    # where the blur gives out. The pool is now RINGS — 16
    # concentric ellipses whose alpha follows a smooth
    # falloff, brightest at the heart and melting to nothing
    # at the rim, so there is no plateau and no edge to see.
    # Bigger blur, lower peak, and the light itself is
    # tinted toward the droplet's own dye, so it reads as
    # light gathered INSIDE the glass instead of a warm
    # white patch sitting under it.
    def _pool(cx_, cy_, w_, h_, top):
        for i in range(16):
            s = 1.0 - i * (0.88 / 15)
            v = int(top * (1 - s ** 1.6) ** 1.2)
            cd.ellipse([cx_ - w_ * s, cy_ - h_ * s,
                        cx_ + w_ * s, cy_ + h_ * s], fill=v)
    _pool(ccx, ccy, cw, chh, 255)
    _pool(lx, ly, lw, lh, 165)
    caus_l = caus_l.filter(
        ImageFilter.GaussianBlur((13.0 + 4.0 * rng_c.random()) * SS))
    caus_l = ImageChops.multiply(caus_l, inner)
    peak = int((34 + 10 * rng_c.random()) if (done or ghost)
               else (58 + 14 * rng_c.random()))
    caus_l = caus_l.point(lambda v: v * peak // 255)
    caus = Image.new("RGBA", (TW, TH),
                     mix((255, 252, 235), color, 0.38) + (255,))
    caus.putalpha(caus_l)
    tile.alpha_composite(caus)

    # 5) (removed in v13) — there used to be a dark "inner shade" arc
    #    here, but the path fractions 0.52–0.98 run along the BOTTOM
    #    and LEFT perimeter, not the top: it was a dark line hugging
    #    the inside of the bottom half of every bubble. Boss caught
    #    it in v11/v12 close-ups even after the rim strokes were
    #    deleted. The bottom now gets the same treatment as the top:
    #    clean edge, light effects only (caustic below, sheen above).

    # 6) NO rim strokes at all (Boss, v11 review: the contour line
    #    around the bottom of every bubble read as a harsh border in
    #    his close-up clip — removed entirely). The edge is defined
    #    only by the dye, the refraction, and the soft mask. What
    #    stays is the bright sheen hugging the top-left INSIDE the
    #    glass — a light effect, not an outline.
    #    (A luminous-edge/halo treatment was tried in v17 from a
    #    reference kit — Boss called it a regression; reverted.)
    rim = Image.new("RGBA", (TW, TH), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rim)
    n = len(lpts)
    faint = 70 if (done or ghost) else 92
    for (lo, hi, wdt, alp) in [(0.555, 0.955, 2.2, faint),
                               (0.60, 0.915, 1.6, faint + 22),
                               (0.65, 0.865, 1.2, faint + 42)]:
        seg = [lpts[i] for i in range(n) if lo <= i / n <= hi]
        rd.line(seg, fill=(255, 255, 255, alp), width=int(wdt * SS),
                joint="curve")
    tile.alpha_composite(rim)

    # 7) specular — a bright band hugging the top-left rim (light on
    #    the glass edge, not a floating oval), plus one pinpoint.
    #    Alpha-map construction, same anti-fringe rule as the caustic.
    streak_l = Image.new("L", (TW, TH), 0)
    sld2 = ImageDraw.Draw(streak_l)
    arc = _path_at(lpts, lcx, lcy, 0.865)
    n2 = len(arc)
    seg = [arc[i] for i in range(n2) if 0.555 <= i / n2 <= 0.815]
    # softened (v54, Boss: the shimmer line reads harsh): the
    # band used to be one uniform-alpha stroke — a painted
    # line with hard ends. Now it is drawn in pieces under a
    # raised-cosine envelope (brightest mid-span, melting to
    # ~15% at both ends), a touch wider, blurred nearly
    # double, and its peak alpha drops 150 -> 108. A sheen,
    # not a stripe.
    nseg = max(2, len(seg) - 1)
    for i in range(nseg):
        t = (i + 0.5) / nseg
        env = 0.15 + 0.85 * math.sin(math.pi * t) ** 1.2
        sld2.line([seg[i], seg[i + 1]], fill=int(255 * env),
                  width=int(R * 0.058 * SS), joint="curve")
    streak_l = streak_l.filter(ImageFilter.GaussianBlur(8 * SS))
    streak_l = ImageChops.multiply(streak_l, inner)
    speak = 78 if (done or ghost) else 108
    streak_l = streak_l.point(lambda v: v * speak // 255)
    streak = Image.new("RGBA", (TW, TH), (255, 255, 255, 255))
    streak.putalpha(streak_l)
    tile.alpha_composite(streak)
    # the glint (v51, Boss: "a harsh white dot in the same
    # spot on every droplet — uncanny"): the old pinpoint
    # was a near-opaque circle at a FIXED tile offset with a
    # 1.6 px blur. Now it rides the droplet's own rim arc —
    # a seed-chosen spot inside the streak's span, stretched
    # along the rim tangent, feathered hard, peak alpha
    # nearly halved. Same light source, but each droplet
    # catches it where its own curve says it should.
    rng_g = random.Random(seed ^ 0x61A7)
    gi = int((0.60 + 0.17 * rng_g.random()) * (n2 - 1))
    gi = max(2, min(n2 - 3, gi))
    gx, gy = arc[gi]
    tx_, ty_ = arc[gi + 2][0] - arc[gi - 2][0], \
        arc[gi + 2][1] - arc[gi - 2][1]
    tang = math.degrees(math.atan2(ty_, tx_))
    grx = R * (0.046 + 0.016 * rng_g.random()) * SS
    gry = grx * 0.40
    gs = int(grx * 4) + 8
    glint = Image.new("L", (gs, gs), 0)
    gd = ImageDraw.Draw(glint)
    gd.ellipse([gs / 2 - grx, gs / 2 - gry, gs / 2 + grx, gs / 2 + gry],
               fill=255)
    glint = glint.filter(ImageFilter.GaussianBlur(3.0 * SS))
    glint = glint.rotate(-tang, resample=Image.BICUBIC, center=(gs / 2, gs / 2))
    pin_l = Image.new("L", (TW, TH), 0)
    pin_l.paste(glint, (int(gx - gs / 2), int(gy - gs / 2)))
    pin_l = ImageChops.multiply(pin_l, mask)
    ppeak = 80 if (done or ghost) else 120
    pin_l = pin_l.point(lambda v: v * ppeak // 255)
    pin = Image.new("RGBA", (TW, TH), (255, 255, 255, 255))
    pin.putalpha(pin_l)
    tile.alpha_composite(pin)

    tile = _resize_rgba(tile, (tw, th))
    img.alpha_composite(tile, (x0, y0))

def fit_label(draw, label, R, squash):
    """Largest font whose wrapped lines fit the blob's chords with
    real breathing room (v10's fit let 'Photograph listing items'
    crowd the rim — Boss). Returns (fnt, lines, block_h, lh, fsize)."""
    ry = R * squash
    max_lines = 5 if R > 230 else 4
    fsize = max(40, min(118, R * 0.40))
    while True:
        fnt = font(fsize, 800)
        lines = wrap(draw, label, fnt, R * 1.44)
        asc, desc = fnt.getmetrics()
        lh = (asc + desc) * 1.04
        block_h = lh * len(lines)
        fits = len(lines) <= max_lines and block_h <= ry * 1.32
        if fits:
            for i, ln in enumerate(lines):
                off = (i + 0.5) * lh - block_h / 2
                chord = 2 * R * math.sqrt(
                    max(0.0, 1 - (off / ry) ** 2)) * 0.88
                if draw.textlength(ln, font=fnt) > chord:
                    fits = False
                    break
        if fits or fsize <= 27:
            return fnt, lines, block_h, lh, fsize
        fsize *= 0.92

def _bottom_margin(draw, label, R, sq, sub=None):
    """Px between the lowest glyph (sub-line included, on
    bubble_text's own sub model) and the blob's inner bottom,
    allowing a 6% inward dip for the polar harmonics. This
    is the number Boss sees — negative means text crosses
    the rim."""
    _f, _l, block_h, _lh, _fs = fit_label(draw, label, R, sq)
    bottom = -(R * 0.09 if sub else 0.0) + block_h / 2
    if sub:
        label_w = max(draw.textlength(ln, font=_f) for ln in _l)
        _sz, slines, lh_s, _ok = _sub_layout(
            draw, sub, R, sq, block_h, label_w)
        bottom += R * 0.055 + len(slines) * lh_s
    return R * sq * 0.94 - bottom


def choose_squash(draw, label, R, sub=None):
    """Blobs grow taller when a label needs the room (Boss,
    v49): the old rule picked the FLATTEST squash whose font
    cleared 42 px, so a 3–4 line label could fit on paper
    while its last line crowded — or crossed — the blob's
    bottom rim. Now the squash is driven by the true bottom
    margin: step up until the lowest glyph clears the rim
    by ~24 px, font still legible. One- and two-line labels
    stay at the stock 0.96 — tallness is earned by content,
    not sprayed. (First cut compared the block against
    1.18× the HALF-height — a full height against a half —
    and chased its own tail growing radii; the margin is
    the honest measure.)"""
    for sq in (0.96, 1.05, 1.14, 1.23, 1.32):
        if _bottom_margin(draw, label, R, sq, sub) >= 24 \
                and fit_label(draw, label, R, sq)[4] >= 42:
            return sq
    return 1.32

def _sub_atoms(sub):
    """Split a sub into (text, sep_before) atoms at its natural
    joints: ' · ' segment breaks (the dot is dropped at a line
    break, restored when the atoms share a line) and ', '
    breaks (the comma stays with the atom before it)."""
    atoms = []
    for seg in sub.split(" · "):
        pieces = seg.split(", ")
        for pi, piece in enumerate(pieces):
            text = piece + ("," if pi < len(pieces) - 1 else "")
            if not atoms:
                atoms.append((text, ""))
            elif pi > 0:
                atoms.append((text, " "))
            else:
                atoms.append((text, " · "))
    return atoms


def _sub_layout(draw, sub, R, squash, block_h, label_w):
    """Sub model (Boss, 2026-12-29): one line when one line
    honestly fits — the v60 rule, sub shrunk to its chord,
    legible at >= 30 px. When it can't (the long ribbons:
    Laundry's chain, Ship's holiday hours), the sub WRAPS to
    roughly the label block's width, up to 4 lines, each line
    inside the chord at its own height. Returns (sf_size,
    lines, lh_s, ok): ok when the result is contained at a
    legible size; layout grows the droplet until ok."""
    # one line first
    sf_size = max(36, R * 0.20)
    while True:
        sf = font(sf_size, 700)
        asc_s, desc_s = sf.getmetrics()
        lh_s = (asc_s + desc_s) * 1.04
        off = -(R * 0.09) + block_h / 2 + R * 0.055 + lh_s / 2
        chord1 = 2 * R * math.sqrt(
            max(0.0, 1 - (off / (R * squash)) ** 2)) * 0.88
        if draw.textlength(sub, font=sf) <= chord1:
            if sf_size >= 30:
                return sf_size, [sub], lh_s, True
            break
        if sf_size <= 24:
            break
        sf_size *= 0.92
    # wrap: word tokens carrying their original separators
    tokens = []
    for text, sep in _sub_atoms(sub):
        for wi, w in enumerate(text.split(" ")):
            tokens.append((w, sep if wi == 0 else " "))
    base = max(label_w, R * 0.95)
    sf_size = max(36, R * 0.20)
    while True:
        sf = font(sf_size, 700)
        asc_s, desc_s = sf.getmetrics()
        lh_s = (asc_s + desc_s) * 1.04

        def chord(i):
            off = -(R * 0.09) + block_h / 2 + R * 0.055 \
                + (i + 0.5) * lh_s
            return 2 * R * math.sqrt(
                max(0.0, 1 - (off / (R * squash)) ** 2)) * 0.88

        def pack(target, cap_lines=True):
            lines = []
            cur = ""
            for w, sep in tokens:
                trial = (cur + sep + w) if cur else w
                if cur and draw.textlength(trial, font=sf) \
                        > min(target, chord(len(lines))):
                    lines.append(cur)
                    cur = w
                    if cap_lines and len(lines) > 4:
                        return None
                    if draw.textlength(cur, font=sf) \
                            > min(target, chord(len(lines))):
                        return None
                else:
                    cur = trial
            if cur:
                lines.append(cur)
            if cap_lines and len(lines) > 4:
                return None
            return lines

        for target in (base, base * 1.3, base * 1.7,
                       float("inf")):
            lines = pack(target)
            if lines is not None:
                return sf_size, lines, lh_s, sf_size >= 30
        if sf_size <= 24:
            lines = pack(float("inf"), cap_lines=False) \
                or [sub]
            return sf_size, lines, lh_s, False
        sf_size *= 0.92

def bubble_text(img, cx, cy, R, label, sub=None, done=False, ghost=False,
                squash=0.96):
    d = ImageDraw.Draw(img)
    fnt, lines, block_h, lh, _fs = fit_label(d, label, R, squash)
    sf = None
    sub_lines = []
    lh_s = 0.0
    if sub:
        # the sub wraps to the label block's width, up to 4
        # lines, each inside its chord (Boss, 2026-12-29;
        # model in _sub_layout). Layout has already grown the
        # droplet until the wrap fits at a legible size.
        label_w = max(d.textlength(ln, font=fnt) for ln in lines)
        _sz, sub_lines, lh_s, _ok = _sub_layout(
            d, sub, R, squash, block_h, label_w)
        sf = font(_sz, 700)
    # done text (v76, Boss): the old DONE_NOW wash — a pale
    # blue-grey at 205 — read greenish and faint over the
    # clear done glass, and the white halo pass at full
    # strength outlined every glyph. Done is carried by the
    # shrink, the clear glass and the green glow now, so the
    # words use the dark ink and the halo drops to a third.
    # v77 (Boss, same evening): a little more dim and
    # translucent than the v76 full-strength pass — ink
    # mixed 22% toward the old wash, alpha 198.
    ink = (150, 156, 162, 150) if (ghost and not done) else \
        (mix(INK_NOW, DONE_NOW, 0.22) + (198,)) if done else \
        (DONE_NOW + (205,)) if ghost else (INK_NOW + (255,))
    # Night text (Boss, 2026-12-28): after dark the ink was
    # losing to the dimmed, tinted glass — worst on home's
    # plum. As DK_NOW rises: the ink goes nearer black, and
    # the white halo pass under the glyphs eases partway
    # down — at night its bright bottom edge read as a hard
    # outline and fought the letters, but killing it
    # entirely lost the grounding. A stroke pass was tried
    # for boldness and rejected the same evening (letters
    # bled together); the blacker ink alone carries it.
    # Day renders are untouched (dk = 0).
    dk = DK_NOW
    if not done and not ghost:
        ink = mix(INK_NOW, (3, 8, 12), dk) + (255,)
    halo_a = HALO_NOW // 3 if done else HALO_NOW
    halo_a = int(halo_a * (1.0 - 0.35 * dk))
    halo_dy = 3.0 - 0.75 * dk
    y0 = cy - (R * 0.09 if sub else 0) - block_h / 2
    # soft dark shadow under the glyphs (Boss, v41): SN Pro read
    # a little hard on the pale glass — not thinness (it lays
    # MORE ink than Nunito Sans at the same weight) but contrast:
    # the letters floated. A blurred dark pass dropped just
    # below the text grounds them against the bright bubble.
    sub_h = (R * 0.055 + len(sub_lines) * lh_s + 46) if sub else 0
    bx0 = max(0, int(cx - R * 1.05))
    by0 = max(0, int(y0 - 26))
    bx1 = min(W, int(cx + R * 1.05))
    by1 = min(H, int(y0 + block_h + sub_h + 30))
    sh = Image.new("RGBA", (bx1 - bx0, by1 - by0), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    yy = y0 - by0 + 5
    for ln in lines:
        w_ = d.textlength(ln, font=fnt)
        sd.text((cx - w_ / 2 - bx0, yy), ln, font=fnt,
                fill=(9, 40, 62, 105))
        yy += lh
    if sub:
        sy0 = cy - (R * 0.09 if sub else 0) + block_h / 2 \
            + R * 0.055
        for j, sl in enumerate(sub_lines):
            sw0 = d.textlength(sl, font=sf)
            sd.text((cx - sw0 / 2 - bx0, sy0 + j * lh_s - by0 + 5),
                    sl, font=sf, fill=(9, 40, 62, 70))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(5)),
                        (bx0, by0))
    d = ImageDraw.Draw(img)
    y = y0
    for ln in lines:
        w_ = d.textlength(ln, font=fnt)
        d.text((cx - w_ / 2, y + halo_dy), ln, font=fnt,
               fill=(255, 255, 255, halo_a))
        d.text((cx - w_ / 2, y), ln, font=fnt, fill=ink)
        y += lh
    if sub:
        sy = cy - (R * 0.09 if sub else 0) + block_h / 2 + R * 0.055
        sub_fill = (148, 154, 160, 150) if (ghost and not done) \
            else (SUB_NOW + (192,)) if done \
            else (DONE_NOW + (185,)) if ghost \
            else (mix(SUB_NOW, (4, 14, 20), dk) + (230,))
        for j, sl in enumerate(sub_lines):
            sw_ = d.textlength(sl, font=sf)
            d.text((cx - sw_ / 2, sy + j * lh_s), sl, font=sf,
                   fill=sub_fill)

# ---------------------------------------------------------------- threads

def _bezier(p1, p2, bend=0.16, n=61):
    """The thread curve: a quadratic bezier bowing off the
    straight line. Single source of truth — the static line, the
    exported thread paths and the animated beads all ride it."""
    x1, y1 = p1
    x2, y2 = p2
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    dx, dy = x2 - x1, y2 - y1
    dist = max(1.0, math.hypot(dx, dy))
    nx, ny = -dy / dist, dx / dist
    cxp, cyp = mx + nx * dist * bend, my + ny * dist * bend
    pts = []
    for i in range(n):
        t = i / (n - 1)
        x = (1 - t) ** 2 * x1 + 2 * (1 - t) * t * cxp + t ** 2 * x2
        y = (1 - t) ** 2 * y1 + 2 * (1 - t) * t * cyp + t ** 2 * y2
        pts.append((x, y))
    return pts

def _inside_blob(x, y, blobs):
    """blobs: (x, y, R, squash) tuples — elliptical hit test."""
    for (bx, by, bR, bsq) in blobs:
        dx = (x - bx) / (bR * 1.02)
        dy = (y - by) / (bR * bsq * 1.02)
        if dx * dx + dy * dy < 1.0:
            return True
    return False

def draw_connection(img, p1, p2, bend=0.16, beads=True,
                    blobs=None, tone="warm"):
    pts = _bezier(p1, p2, bend)
    # WARM THREAD (v64, Kelsie: the slate-and-white line read
    # too harsh — softer, diffuse, yellow). Both passes are
    # warm gold and each is blurred before compositing, so the
    # line falls off like light through water instead of
    # ending at a crisp edge.
    # The rating heart's thread is RED (Boss, 2026-12-21):
    # same two-pass construction, red family.
    if tone == "red":
        soft_cols = ((255, 70, 80, 44), (255, 120, 120, 80))
        bold_cols = ((225, 35, 50, 70), (240, 60, 70, 160),
                     (255, 170, 170, 130))
    else:
        soft_cols = ((255, 190, 90, 40), (255, 226, 155, 72))
        bold_cols = ((255, 186, 82, 62), (255, 214, 120, 148),
                     (255, 242, 205, 118))
    # SOFT everywhere first: a wide faint glow + a pale core.
    soft = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ds = ImageDraw.Draw(soft)
    ds.line(pts, fill=soft_cols[0], width=15)
    ds.line(pts, fill=soft_cols[1], width=5)
    img.alpha_composite(soft.filter(ImageFilter.GaussianBlur(5)))
    # PRESENT only OUTSIDE the bubbles: the glow travels the
    # open sky, then softens as it dives into a droplet — the
    # blob interiors are punched out with a blurred mask, so
    # the line fades at the rim instead of cliff-cutting.
    bold = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    db = ImageDraw.Draw(bold)
    db.line(pts, fill=bold_cols[0], width=17)
    db.line(pts, fill=bold_cols[1], width=6)
    db.line(pts, fill=bold_cols[2], width=2)
    if blobs:
        from PIL import ImageChops
        cut = Image.new("L", (W, H), 0)
        dc = ImageDraw.Draw(cut)
        for (bx, by, bR, bseed, bsq) in blobs:
            dc.polygon(blob_points(bx, by, bR * 0.97, bseed, bsq),
                       fill=255)
        cut = cut.filter(ImageFilter.GaussianBlur(6))
        bold.putalpha(ImageChops.subtract(bold.getchannel("A"),
                                          cut))
    img.alpha_composite(bold.filter(ImageFilter.GaussianBlur(4)))
    if beads:
        if tone == "red":
            bead_cols = ((255, 170, 170, 115), (240, 60, 70, 60),
                         (255, 150, 150, 170))
        else:
            bead_cols = ((255, 232, 170, 115), (255, 196, 96, 60),
                         (255, 228, 160, 170))
        simple = [(b[0], b[1], b[2], b[4]) for b in blobs] \
            if blobs else None
        for t in (0.3, 0.52, 0.74):
            x, y = pts[int(t * 60)]
            br = 9 + 5 * t
            if simple and _inside_blob(x, y, simple):
                ds2 = ImageDraw.Draw(img)
                ds2.ellipse([x - br, y - br, x + br, y + br],
                            outline=bead_cols[0], width=3)
            else:
                db2 = ImageDraw.Draw(img)
                db2.ellipse([x - br - 2, y - br - 2, x + br + 2,
                             y + br + 2], fill=bead_cols[1])
                db2.ellipse([x - br, y - br, x + br, y + br],
                            outline=bead_cols[2], width=3)

# ---------------------------------------------------------------- chrome

def caption(img, cx, cy, text, size=50):
    # size < 50 when the placement shrank the pill to keep it
    # out of the title/clock zones and clear of the glass
    # (Boss, v50) — every dimension scales with the font.
    d = ImageDraw.Draw(img)
    k = size / 50
    fnt = font(size, 800)
    label = "  ".join(text.upper())
    tw_ = d.textlength(label, font=fnt)
    pad_x, pad_y = 40 * k, 20 * k
    box = [cx - tw_ / 2 - pad_x, cy - 50 * k - pad_y,
           cx + tw_ / 2 + pad_x, cy + 50 * k + pad_y]
    # night dark-mode (v78, Boss): the frosted white pill
    # kept its daytime brightness while everything else
    # dimmed with dk, so at night the group labels glared.
    # The pill inverts with darkness — dark glass, soft
    # pale text — on the same dk curve as the rest.
    dk = DK_NOW
    fill_c = lerp((255, 255, 255), (13, 24, 48), dk)
    fill_a = int(92 + (165 - 92) * dk)
    out_c = lerp((255, 255, 255), (140, 175, 220), dk)
    out_a = int(185 + (95 - 185) * dk)
    line_a = int(225 + (60 - 225) * dk)
    txt_c = lerp((8, 74, 104), (186, 208, 232), dk)
    pill = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    pd = ImageDraw.Draw(pill)
    pd.rounded_rectangle(box, radius=52 * k,
                         fill=fill_c + (fill_a,),
                         outline=out_c + (out_a,), width=3)
    pd.line([box[0] + 52 * k, box[1] + 3, box[2] - 52 * k, box[1] + 3],
            fill=(255, 255, 255, line_a), width=3)
    img.alpha_composite(pill)
    d = ImageDraw.Draw(img)
    d.text((cx - tw_ / 2, cy - 37 * k), label, font=fnt,
           fill=txt_c + (235,))

DAY_TITLE = "Tuesday"
DAY_SUB = "December 15th"   # full write-out (Boss, v42)
# Sensor lines under the masthead (Boss, 2026-12-29): set by
# droplets_feed from ~/board/sensors/switchbot.json each render;
# empty list = nothing drawn (proof renders stay clean).
SENSOR_LINES = []

def title_block(img, day, subtitle, clock):
    # tucked into the top-left corner, carved in. v42 (Boss):
    # the etch alone didn't read as sunken — now a soft BLURRED
    # dark cast sits above the glyphs (the carving's inner
    # shadow), the hard dark rim and bright lower bevel stay,
    # and the main fill goes slightly translucent so the sky
    # ghosts through the letters like frosted glass.
    dk = DK_NOW
    fnt = font(168, 800)
    cast = Image.new("RGBA", (1700, 330), (0, 0, 0, 0))
    cd = ImageDraw.Draw(cast)
    cd.text((94, 24 - 12), day, font=fnt, fill=(6, 52, 78, 165))
    img.alpha_composite(cast.filter(ImageFilter.GaussianBlur(8)),
                        (0, 0))
    d = ImageDraw.Draw(img)
    d.text((94, 24 - 7), day, font=fnt, fill=(8, 64, 92, 230))
    d.text((94, 24 + 5), day, font=fnt,
           fill=lerp((255,255,255),(140,175,220),dk)+(int(135-75*dk),))
    d.text((94, 24), day, font=fnt,
           fill=lerp((255,255,255),(186,208,232),dk)+(int(242-72*dk),))
    sf = font(54, 700)
    d.text((99, 212 - 4), subtitle, font=sf, fill=(8, 64, 92, 205))
    d.text((99, 212 + 3), subtitle, font=sf,
           fill=lerp((255,255,255),(140,175,220),dk)+(int(110-55*dk),))
    d.text((99, 212), subtitle, font=sf,
           fill=lerp((255,255,255),(186,208,232),dk)+(int(235-70*dk),))
    # sensor lines (Boss, 2026-12-29): same carved treatment as
    # the date, a step smaller, stacked under it. Content is
    # droplets_feed's call (SENSOR_LINES); drawing lives here so
    # the composite and split paths match.
    lf = font(46, 700)
    for i, line in enumerate(SENSOR_LINES):
        ly = 284 + 58 * i
        d.text((99, ly - 3), line, font=lf, fill=(8, 64, 92, 205))
        d.text((99, ly + 2), line, font=lf,
               fill=lerp((255,255,255),(140,175,220),dk)+(int(110-55*dk),))
        d.text((99, ly), line, font=lf,
               fill=lerp((255,255,255),(186,208,232),dk)+(int(235-70*dk),))
    # clock pill, top right — which moment of the day this frame
    # is. v45 (Boss): the text sat off-center (drawn from its
    # top-left corner by PIL's default anchor, so the glyph box
    # never matched the pill) and a touch small. Now the pill is
    # sized from the text's true bounding box and the text is
    # drawn with anchor="mm" at the pill's exact center, at 66px.
    cf = font(88, 800)
    tb = d.textbbox((0, 0), clock, font=cf)
    tw_ = tb[2] - tb[0]
    th_ = tb[3] - tb[1]
    # tucked tight into the corner (Boss, v46): 64 px off the
    # right edge, 56 off the top — the caption obstacle rect
    # below is updated to match.
    box = [W - 64 - tw_ - 84, 56, W - 64, 56 + th_ + 48]
    pill = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    pd = ImageDraw.Draw(pill)
    pd.rounded_rectangle(box, radius=(box[3] - box[1]) // 2,
                         fill=lerp((255,255,255),(13,24,48),dk)+(int(92+73*dk),),
                         outline=lerp((255,255,255),(140,175,220),dk)+(int(185-90*dk),), width=3)
    img.alpha_composite(pill)
    d = ImageDraw.Draw(img)
    d.text(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2),
           clock, font=cf, fill=lerp((8,74,104),(186,208,232),dk)+(235,),
           anchor="mm")

# ---------------------------------------------------------------- scene
# Tuesday Dec 15 — the household's actual day.
# imp: importance 0.85..1.30, stated here or inferred (annotated).
# peak: the hour a cluster's part of the day centers on.

BLUE = (46, 155, 230)
LIME = (88, 185, 60)
AMBER = (245, 154, 35)
VIOLET = (139, 111, 216)
# Together deepened to raspberry (Boss, 2026-12-21, palette
# audit fix A): the old rose (232,106,146) sat too close to
# Kelsie's new pink; this value separates the two clusters
# at a glance while the green done-pool still reads inside it.
ROSE = (205, 70, 110)
# Kelsie's pink (Boss, 2026-12-21): her cluster was teal-green,
# the same family as the green completion glow, so a finished
# Kelsie droplet read as just... green on green. Pink makes
# the green done-glow unmistakable.
PINK = (245, 145, 195)

# Themes (2026-12-28): "classic" is the original pastel
# palette above. "warm" is Kelsie's approved middle state —
# warmer, deeper cluster colors at the same brightness:
# the white wash in the dye is halved-ish, the dye itself
# is stronger, the flat body carries a little more color.
# droplets_feed selects per render from the ~/board/theme
# file (absent = classic); set_theme.sh swaps it live.
WHITE_MIX = 0.18
DYE_AMT = 0.42
DYE_DONE = 0.10
BODY_ALPHA = 89
THEMES = {
    "classic": dict(BLUE=(46, 155, 230), AMBER=(245, 154, 35),
                    VIOLET=(139, 111, 216), ROSE=(205, 70, 110),
                    PINK=(245, 145, 195), NICK=(100, 128, 155),
                    WHITE_MIX=0.18, DYE_AMT=0.42, DYE_DONE=0.10,
                    BODY_ALPHA=89),
    "warm":    dict(BLUE=(32, 143, 210), AMBER=(239, 139, 22),
                    VIOLET=(142, 86, 202), ROSE=(194, 55, 101),
                    PINK=(240, 120, 158), NICK=(150, 118, 88),
                    WHITE_MIX=0.12, DYE_AMT=0.46, DYE_DONE=0.12,
                    BODY_ALPHA=96),
}
THEME = "classic"


def apply_theme(name):
    global BLUE, AMBER, VIOLET, ROSE, PINK
    global WHITE_MIX, DYE_AMT, DYE_DONE, BODY_ALPHA, THEME
    t = THEMES.get(name)
    if not t:
        return
    BLUE, AMBER, VIOLET = t["BLUE"], t["AMBER"], t["VIOLET"]
    ROSE, PINK = t["ROSE"], t["PINK"]
    WHITE_MIX, DYE_AMT = t["WHITE_MIX"], t["DYE_AMT"]
    DYE_DONE, BODY_ALPHA = t["DYE_DONE"], t["BODY_ALPHA"]
    CLUSTERS["out"]["color"] = BLUE
    CLUSTERS["home"]["color"] = VIOLET
    CLUSTERS["dinner"]["color"] = AMBER
    CLUSTERS["together"]["color"] = ROSE
    CLUSTERS["nick"]["color"] = t["NICK"]
    CLUSTERS["kelsie"]["color"] = PINK
    THEME = name

CLUSTERS = {
    "out":      dict(color=BLUE,   anchor=(660, 900),  peak=10.5,
                     sigma=2.6, floor=0.85),
    "home":     dict(color=VIOLET, anchor=(1920, 810), peak=14.5,
                     sigma=2.8, floor=0.85),
    # dinner stays a quiet moon until mid-afternoon, then grows —
    # low floor, late narrow swell (Boss, v9 review)
    "dinner":   dict(color=AMBER,  anchor=(3050, 840), peak=18.75,
                     sigma=1.6, floor=0.62),
    "together": dict(color=ROSE,   anchor=(760, 1700), peak=19.0,
                     sigma=2.4, floor=0.85),
    # Nick's own cluster (Boss, 2026-12-15: "i am part of the home
    # too!") — appears only when Nick tasks are on the day; the
    # bottom row is the household's people: together / nick /
    # kelsie. Slate = his: steel, denim, tech.
    "nick":     dict(color=(100, 128, 155), anchor=(1920, 1730),
                     peak=21.0, sigma=2.4, floor=0.85),
    "kelsie":   dict(color=PINK,   anchor=(3080, 1700), peak=20.5,
                     sigma=2.2, floor=0.85),
}
ROWS = [("out", "home", "dinner"), ("together", "nick", "kelsie")]

def _it(label, cluster, imp=1.0, kind="normal", sub=None,
        part_of=None, link=None, time=None):
    return dict(label=label, sub=sub, cluster=cluster, imp=imp,
                kind=kind, part_of=part_of, link=link, time=time)

# The day as data — NO coordinates. Placement is computed by
# _layout() (Boss, v28: droplets are dynamically placed and sized,
# and they never quite touch).
ITEMS = [
    _it("Counseling", "out", link="Five Below"),
    _it("Five Below", "out", imp=0.95),
    _it("Pick up and unpack", "out"),
    _it("Start paint on heart shelf", "home", imp=0.95),
    _it("Cardboard cat piece for the table", "home", imp=0.90),
    _it("Island curtains", "home", imp=0.90),
    _it("Ramen", "dinner", imp=1.08, kind="hub",
        sub="tonight · for two"),
    _it("Tempura shrimp", "dinner", imp=0.90, kind="mini",
        part_of="Ramen"),
    _it("Cucumber salad", "dinner", imp=0.90, kind="mini",
        part_of="Ramen"),
    _it("Apple", "dinner", imp=0.85, kind="mini", part_of="Ramen"),
    _it("Tacos tomorrow", "dinner", imp=0.85, kind="tomorrow"),
    _it("Cut Nick's hair", "together", imp=0.95),
    _it("Photograph listing items", "together", imp=1.08,
        link="Nick lists items"),
    _it("Nick lists items", "together", imp=1.08),
    # Shower is Kelsie's (Boss, v28) — it was misclustered as
    # together, which is why it wore together's rose.
    _it("Shower", "kelsie", imp=0.85),
    _it("Bra calculator measurements", "kelsie", imp=1.05,
        sub="after dinner"),
]

# threads come from the items themselves: `link` fields, part_of,
# and time inference (below). (Pre-v31 this was a hand list.)

# done state for the day's arc: the two errands land mid-afternoon
DONE_PM = {"Counseling", "Five Below"}

# feed-adapter override (v57): when a real outline drives the
# render, the adapter sets DONE_SET to the day's exact done
# labels and the demo's time-based rule steps aside.
DONE_SET = None

# Critical = a red drop shadow. Inferred for the demo: Counseling is
# a fixed-time appointment — miss the time, miss the thing. The
# household can mark any bubble critical explicitly.
CRIT = {"Counseling"}

def draw_pools(img, placed):
    """Soft cluster-color glow pools beneath a cluster's bubbles."""
    by_cl = {}
    for (label, _s, info, x, y, R, _d, _g, _sq) in placed:
        by_cl.setdefault(id(info), (info, []))[1].append((x, y, R))
    for info, pts in by_cl.values():
        cxp = sum(p[0] for p in pts) / len(pts)
        cyp = sum(p[1] for p in pts) / len(pts)
        rad = max(math.hypot(p[0] - cxp, p[1] - cyp) + p[2] * 1.25
                  for p in pts)
        size = int(rad * 2)
        spr = _glow_sprite(size, info["color"], 52, power=1.5)
        img.alpha_composite(spr, (int(cxp - rad), int(cyp - rad)))

GAP = 44        # droplets NEVER quite touch (Boss, v28;
                # widened 2026-12-29 — see _reff)
RING_GAP = 16   # hub-to-mini air: sub-droplets hug their
                # main droplet (Boss, 2026-12-29)


def _gap(a, b):
    """Separation between two nodes: GAP inside a cluster,
    double across clusters. The moat is what keeps the groups
    visually delineated (Boss, v61): with one gap everywhere,
    a 10-item home cluster relaxed straight into the dinner
    zone and the groups lost their edges."""
    return GAP if a["spec"]["cluster"] == b["spec"]["cluster"] \
        else GAP * 2
CAPTIONS = {}   # cluster -> (x, y, size); recomputed by _layout()

def _base_radius(spec, density):
    n = len(spec["label"])
    if spec["kind"] == "mini":
        r = 96 + 1.3 * n
    elif spec["kind"] == "hub":
        r = (168 + 2.3 * n) * 1.35
    elif spec["kind"] == "tomorrow":
        r = (168 + 2.3 * n) * 0.80
    else:
        r = 168 + 2.3 * n
    return r * density

def _reff(nd, ux, uy):
    """A node's radius along a direction, treating the blob
    as an ellipse (semi-axes R and R·squash). Tall droplets
    (v49) reach further vertically than the old circular
    separation assumed, so the no-touch rule measures this
    instead of R alone."""
    # the drawn glass bulges past this ellipse — the blob
    # harmonics push the outline out by up to ~10% of R
    # depending on direction (Boss, 2026-12-29: pairs parked
    # at the ellipse minimum were visibly kissing). Measure
    # separation against the bulged radius so the no-touch
    # rule holds for the glass as drawn, not the model.
    s = nd["squash"]
    if abs(s - 1.0) < 1e-9:
        return nd["R"] * 1.10
    den = math.sqrt((s * ux) ** 2 + uy ** 2)
    if den < 1e-9:      # coincident nodes: direction undefined
        return nd["R"] * s * 1.10
    return nd["R"] * s / den * 1.10

def _layout(hour, items):
    """Dynamic placement (Boss, v28): items seed around their
    cluster's zone anchor, then relax — pairwise separation
    enforces the GAP so no two droplets ever quite touch, anchor
    springs keep clusters coherent, dinner minis ring their hub.
    Sizes come from the label, importance, the cluster's time
    swell, and a density factor, so packed days shrink to stay
    legible and sparse days spread into the freed water."""
    import zlib
    n = len(items)
    density = 1.0 if n <= 11 else (11.0 / n) ** 0.35
    scratch = ImageDraw.Draw(Image.new("RGBA", (W, H)))
    done = DONE_SET if DONE_SET is not None else (
        DONE_PM if hour >= 15.5 else set())
    nodes = []
    for spec in items:
        info = CLUSTERS[spec["cluster"]]
        R = _base_radius(spec, density) * spec["imp"] \
            * time_scale(hour, info)
        is_done = spec["label"] in done
        is_ghost = spec["kind"] == "tomorrow"
        if is_done:
            R *= 0.80
        if is_ghost:
            R *= 0.92
        # legibility floor: grow the bubble, never shrink the
        # font below readability. The tomorrow ghost gets a
        # lower floor and a hard cap (v61): it is a quiet
        # preview, and the old floor grew a long-named ghost
        # ("Maple chicken meatballs + ravioli") larger than
        # tonight's hub itself.
        floor_fs = 44 if is_ghost else 56
        cap_r = 260 if is_ghost else 350
        sq = choose_squash(scratch, spec["label"], R,
                           spec["sub"])
        while fit_label(scratch, spec["label"], R, sq)[4] \
                < floor_fs and R < cap_r:
            R += 12
            sq = choose_squash(scratch, spec["label"], R,
                           spec["sub"])
        # if even the tallest squash can't give the lowest
        # glyph its 24 px (dense 3-liners measured -6 px at
        # the cap), grow the droplet itself until it can
        cap_r2 = 300 if is_ghost else 380
        while R < cap_r2 and _bottom_margin(
                scratch, spec["label"], R, sq, spec["sub"]) < 24:
            R += 12
            sq = choose_squash(scratch, spec["label"], R,
                               spec["sub"])
        # sub containment (Boss, 2026-12-29): a sub is part of
        # the droplet's size, not a font-shrinking problem. If
        # the sub only fits its chord by shrinking below a
        # legible 30 px, grow the droplet until it fits at a
        # real size — the text stays inside the glass, always.
        # (Step-chains still belong in minis; this is the net
        # for everything else.)
        if spec["sub"]:
            cap_r3 = 300 if is_ghost else 440
            while R < cap_r3:
                _f3, _l3, _bh, _lh3, _fs3 = fit_label(
                    scratch, spec["label"], R, sq)
                _lw = max(scratch.textlength(ln, font=_f3)
                          for ln in _l3)
                _sz, _sl, _lhs, _ok = _sub_layout(
                    scratch, spec["sub"], R, sq, _bh, _lw)
                if _ok and _sz >= 30:
                    break
                R += 12
                sq = choose_squash(scratch, spec["label"], R,
                                   spec["sub"])
        nodes.append(dict(spec=spec, info=info, R=R, done=is_done,
                          ghost=is_ghost, squash=sq, x=0.0, y=0.0))
    # masthead corner (Boss, 2026-12-29): the top-left block —
    # weekday, date, sensor lines — is a hard boundary for
    # droplets too, not just captions. A node whose glass
    # enters the rect is pushed out along whichever exit is
    # shorter; applied at every clamp site below.
    _mast_bottom = 290 + (150 if SENSOR_LINES else 0)

    def _zone_push(nd):
        R = nd["R"]
        ry = R * nd["squash"]
        if nd["x"] - R < 1452 and nd["y"] - ry < _mast_bottom:
            down = (_mast_bottom + ry) - nd["y"]
            right = (1452 + R) - nd["x"]
            if down <= right:
                nd["y"] += down
            else:
                nd["x"] += right

    # the hub outranks its minis (v58, found by the feed
    # adapter's first real menu): radii are label-driven, so
    # a long-named side ("Pan-fried Bachan's canned salmon",
    # R 263) outgrew its own hub ("Bibimbap", R 155) and the
    # separation weights — which move the smaller node more —
    # shoved the hub out of its own ring. A hub is sized from
    # the family it carries: never smaller than 1.12x its
    # largest mini, and it carries triple mass in the
    # relaxation, so the ring settles around the meal.
    # a node with minis of its own is a hub for ring purposes,
    # dinner or not (2026-12-24: a pack put Lunch break as
    # part_of Sort craft room -- the layout only knew dinner
    # hubs and crashed on the schedule hub)
    mini_targets = {nd["spec"]["part_of"] for nd in nodes
                    if nd["spec"]["part_of"]}

    def _is_hub(nd):
        return (nd["spec"]["kind"] == "hub"
                or nd["spec"]["label"] in mini_targets)

    for nd in nodes:
        if _is_hub(nd):
            fam = [m for m in nodes
                   if m["spec"]["part_of"] == nd["spec"]["label"]]
            if fam:
                need = 1.12 * max(m["R"] for m in fam)
                if nd["R"] < need:
                    nd["R"] = need
                    nd["squash"] = choose_squash(
                        scratch, nd["spec"]["label"], nd["R"],
                        nd["spec"]["sub"])
        nd["mass"] = nd["R"] * (3.0 if _is_hub(nd) else 1.0)
    # tomorrow's ghost (v61, Boss): it must read as LATER and
    # LESSER than tonight — capped at 0.78x the hub and parked
    # on the hub's right (time flows left to right) via the
    # ring machinery at angle 0 with extra distance. The ring
    # link is node-level (ring_of), NOT spec part_of, so no
    # thread ever flows from tomorrow into tonight.
    _hub = next((nd for nd in nodes
                 if nd["spec"]["kind"] == "hub"), None)
    if _hub is not None:
        for nd in nodes:
            if nd["spec"]["kind"] == "tomorrow":
                cap = 0.78 * _hub["R"]
                if nd["R"] > cap:
                    nd["R"] = cap
                    nd["squash"] = choose_squash(
                        scratch, nd["spec"]["label"], nd["R"],
                        nd["spec"]["sub"])
                if nd["spec"]["cluster"] == "dinner":
                    nd["ring_of"] = _hub["spec"]["label"]
    # anchors: a present cluster leans toward an empty same-row
    # slot, so the day spreads into freed space without losing
    # its geography
    present = {nd["spec"]["cluster"] for nd in nodes}
    anchors = {}
    for row in ROWS:
        for key in row:
            ax, ay = CLUSTERS[key]["anchor"]
            bx, by = ax, ay
            for other in row:
                if other != key and other not in present:
                    ox, oy = CLUSTERS[other]["anchor"]
                    ax += (ox - ax) * 0.38
                    ay += (oy - ay) * 0.38
            # v61: the lean is capped at 300 px — uncapped, an
            # empty OUT dragged the dinner anchor ~860 px left
            # into the home cluster (Boss: "dinner is smashed
            # into the home area, everything shifted left").
            # A cluster may lean toward freed space; it may
            # not move house.
            dl = math.hypot(ax - bx, ay - by)
            if dl > 300:
                ax = bx + (ax - bx) * 300 / dl
                ay = by + (ay - by) * 300 / dl
            anchors[key] = (ax, ay)
    by_cl = {}
    for nd in nodes:
        by_cl.setdefault(nd["spec"]["cluster"], []).append(nd)
    for key, group in by_cl.items():
        group.sort(key=lambda nd: (
            not _is_hub(nd),
            zlib.crc32(nd["spec"]["label"].encode())))
        ax, ay = anchors[key]
        for k, nd in enumerate(group):
            if nd["spec"]["part_of"] or nd.get("ring_of"):
                nd["x"], nd["y"] = ax, ay   # ringed below
            elif k == 0:
                nd["x"], nd["y"] = ax, ay
            else:
                ang = k * 2.39996           # golden angle
                rad = 235 + 125 * k
                nd["x"] = ax + rad * math.cos(ang)
                nd["y"] = ay + rad * math.sin(ang) * 0.82
    hubs = {nd["spec"]["label"]: nd for nd in nodes
            if _is_hub(nd)}
    minis = [nd for nd in nodes
             if nd["spec"]["part_of"] or nd.get("ring_of")]
    ring_ang, seen = {}, {}
    fam_n = {}
    for nd in minis:
        if nd["spec"]["kind"] != "tomorrow":
            h = nd["spec"]["part_of"] or nd.get("ring_of")
            fam_n[h] = fam_n.get(h, 0) + 1
    for nd in minis:
        h = nd["spec"]["part_of"] or nd.get("ring_of")
        if nd["spec"]["kind"] == "tomorrow":
            ring_ang[id(nd)] = 0
            continue
        idx = seen.get(h, 0)
        seen[h] = idx + 1
        if fam_n.get(h, 0) >= 4:
            # big families spread EVENLY (Boss, 2026-12-29):
            # the hand-tuned set has 35-degree pairs, and at
            # hug distance two minis 35 degrees apart cannot
            # both fit — the ring blew out to fit them and
            # the threads stretched. Even spacing lets every
            # sub-droplet sit at hug distance at once.
            ring_ang[id(nd)] = 90 - idx * (360.0 / fam_n[h])
        else:
            # sides and below first — a mini above the hub
            # crowds the caption and the clock (v28)
            ring_ang[id(nd)] = [125, 55, 180, -125, 90, -55][idx % 6]

    def _pair_need(a, b, ux, uy):
        """How far apart two nodes' centers must stay.
        Ring pairs (a mini and its hub): the need IS the ring
        distance, so separation never pushes a sub-droplet
        off its main droplet — the family stays a tight ball
        (Boss, 2026-12-29). Family disc: an unrelated node
        measures from a hub to the family's OUTER edge (hub
        + ring + biggest mini), so other droplets never
        interleave into the ring or read as part of the job;
        they settle outside the family in their own space."""
        if b["spec"]["part_of"] == a["spec"]["label"] \
                or b.get("ring_of") == a["spec"]["label"]:
            hub, mini = a, b
        elif a["spec"]["part_of"] == b["spec"]["label"] \
                or a.get("ring_of") == b["spec"]["label"]:
            hub, mini = b, a
        else:
            hub = mini = None
        if hub is not None:
            # hug distance in the pair's actual direction:
            # the two glasses' bulged radii plus a breath of
            # air — very close, never touching, whatever the
            # two squashes are (the old unit-space ring math
            # let a tall mini kiss the hub: Dry laundry,
            # Boss 2026-12-29)
            air = 40 if mini["spec"]["kind"] == "tomorrow" \
                else 10
            return _reff(hub, ux, uy) + _reff(mini, ux, uy) \
                + air
        need = _reff(a, ux, uy) + _reff(b, ux, uy) \
            + _gap(a, b)
        for h_node, other in ((a, b), (b, a)):
            sibs = [m for m in minis
                    if (m["spec"]["part_of"]
                        or m.get("ring_of"))
                    == h_node["spec"]["label"]]
            if sibs and all(other is not m for m in sibs):
                ext = h_node["R"] + RING_GAP \
                    + max(m["R"] for m in sibs)
                s = h_node["squash"]
                den = math.sqrt((s * ux) ** 2 + uy ** 2)
                fam = ext * s / den * 1.10 if den > 1e-9 \
                    else ext * s * 1.10
                need = max(need, fam + _reff(other, ux, uy)
                           + _gap(h_node, other))
        return need

    def ring_point(nd):
        tgt = nd["spec"]["part_of"] or nd.get("ring_of")
        h = hubs[tgt]
        a = math.radians(ring_ang[id(nd)])
        ux, uy = math.cos(a), math.sin(a)
        air = 40 if nd["spec"]["kind"] == "tomorrow" else 10
        rr = _reff(h, ux, uy) + _reff(nd, ux, uy) + air
        sibs = [m for m in minis
                if (m["spec"]["part_of"] or m.get("ring_of")) == tgt]
        if len(sibs) > 1:
            # the ring must also fit the minis NEXT to each
            # other: the chord between neighbours at ring
            # radius rr is 2*rr*sin(dmin/2) — grow rr until
            # the tightest pair fits side by side (v36)
            angs = sorted(ring_ang[id(m)] for m in sibs)
            deltas = [angs[i + 1] - angs[i]
                      for i in range(len(angs) - 1)]
            deltas.append(angs[0] + 360 - angs[-1])
            deltas = [d for d in deltas if d > 0]
            dmin = math.radians(min(deltas)) if deltas else 0.0
            maxRe = max(_reff(m, ux, uy) for m in sibs)
            if dmin > 0:
                rr = max(rr, (2 * maxRe + GAP)
                         / (2 * math.sin(dmin / 2)))
        return (h["x"] + ux * rr, h["y"] + uy * rr)

    free = [nd for nd in nodes
            if not (nd["spec"]["part_of"] or nd.get("ring_of"))]
    alln = free + minis
    # two phases: springs shape the layout first, then a
    # separation-only phase lets the no-touch rule WIN — with the
    # springs live throughout, the two forces equilibrate a few
    # px short of the gap (measured: min gap 2–6 px, v28 first cut)
    for phase in range(2):
        # the anchor spring never fully lets go (Boss,
        # 2026-12-29): with it off in phase 2, separation
        # shoves could exile a node from its cluster for good
        # — the kitchen cabinet ended up parked across the
        # board from the home family it belongs to.
        spring = 0.035 if phase == 0 else 0.012
        for _ in range(220):
            for i in range(len(alln)):
                a = alln[i]
                for j in range(i + 1, len(alln)):
                    b = alln[j]
                    dx, dy = b["x"] - a["x"], b["y"] - a["y"]
                    d = math.hypot(dx, dy) or 0.01
                    need = _pair_need(a, b, dx / d, dy / d)
                    if d < need:
                        push = (need - d) * 0.5
                        ux, uy = dx / d, dy / d
                        wa = b["mass"] / (a["mass"] + b["mass"])
                        wb = a["mass"] / (a["mass"] + b["mass"])
                        a["x"] -= ux * push * 2 * wa
                        a["y"] -= uy * push * 2 * wa
                        b["x"] += ux * push * 2 * wb
                        b["y"] += uy * push * 2 * wb
            if spring:
                for nd in free:
                    ax, ay = anchors[nd["spec"]["cluster"]]
                    nd["x"] += (ax - nd["x"]) * spring
                    nd["y"] += (ay - nd["y"]) * spring
            for nd in minis:
                tx, ty = ring_point(nd)
                nd["x"] += (tx - nd["x"]) * 0.45
                nd["y"] += (ty - nd["y"]) * 0.45
            for nd in alln:
                R = nd["R"]
                nd["x"] = min(max(nd["x"], R + 46), W - R - 46)
                nd["y"] = min(max(nd["y"],
                                  296 + R * nd["squash"] * 1.08),
                              H - R * nd["squash"] - 36)
                _zone_push(nd)
    # BLOOM (Boss, v36): the relaxed layout can still huddle in
    # the middle — the packed day measured 60% of the width with
    # both edges empty. Stretch the whole constellation toward
    # the usable canvas, re-separate, then inflate every radius
    # uniformly as far as the no-touch gap allows. The day uses
    # the full span of the screen, spacing stays comfortable,
    # and the type stays BIG (Kelsie's rule).
    def _separate(iters, spring=0.012):
        for _ in range(iters):
            for i in range(len(alln)):
                a = alln[i]
                for j in range(i + 1, len(alln)):
                    b = alln[j]
                    dx, dy = b["x"] - a["x"], b["y"] - a["y"]
                    d = math.hypot(dx, dy) or 0.01
                    need = _pair_need(a, b, dx / d, dy / d)
                    if d < need:
                        push = (need - d) * 0.5
                        ux, uy = dx / d, dy / d
                        wa = b["mass"] / (a["mass"] + b["mass"])
                        wb = a["mass"] / (a["mass"] + b["mass"])
                        a["x"] -= ux * push * 2 * wa
                        a["y"] -= uy * push * 2 * wa
                        b["x"] += ux * push * 2 * wb
                        b["y"] += uy * push * 2 * wb
            for nd in minis:
                tx, ty = ring_point(nd)
                nd["x"] += (tx - nd["x"]) * 0.45
                nd["y"] += (ty - nd["y"]) * 0.45
            if spring:
                for nd in free:
                    ax, ay = anchors[nd["spec"]["cluster"]]
                    nd["x"] += (ax - nd["x"]) * spring
                    nd["y"] += (ay - nd["y"]) * spring
            for nd in alln:
                R = nd["R"]
                nd["x"] = min(max(nd["x"], R + 46), W - R - 46)
                nd["y"] = min(max(nd["y"],
                                  296 + R * nd["squash"] * 1.08),
                              H - R * nd["squash"] - 36)
                _zone_push(nd)

    UX0, UX1, UY0, UY1 = 60, W - 60, 300, H - 46
    for _round in range(2):
        x0 = min(nd["x"] - nd["R"] for nd in alln)
        x1 = max(nd["x"] + nd["R"] for nd in alln)
        y0 = min(nd["y"] - nd["R"] * nd["squash"] for nd in alln)
        y1 = max(nd["y"] + nd["R"] * nd["squash"] for nd in alln)
        sx = min((UX1 - UX0) / max(1.0, x1 - x0), 1.30)
        sy = min((UY1 - UY0) / max(1.0, y1 - y0), 1.30)
        if sx > 1.03 or sy > 1.03:
            cxm, cym = (x0 + x1) / 2, (y0 + y1) / 2
            for nd in alln:
                nd["x"] = cxm + (nd["x"] - cxm) * sx
                nd["y"] = cym + (nd["y"] - cym) * sy
            _separate(160)
        # inflate radii to the gap limit (a mini and its hub are
        # exempt — the ring defines their distance, and the
        # re-separation re-rings them at the new sizes)
        k = 1.0
        while k < 1.28:
            nk = k + 0.04
            ok = True
            for i in range(len(alln)):
                for j in range(i + 1, len(alln)):
                    a, b = alln[i], alln[j]
                    if a["spec"]["part_of"] == b["spec"]["label"] \
                            or b["spec"]["part_of"] \
                            == a["spec"]["label"]:
                        continue
                    d = math.hypot(b["x"] - a["x"],
                                   b["y"] - a["y"])
                    _ux = (b["x"] - a["x"]) / d if d else 1.0
                    _uy = (b["y"] - a["y"]) / d if d else 0.0
                    if d < (_reff(a, _ux, _uy)
                            + _reff(b, _ux, _uy)) * nk + _gap(a, b):
                        ok = False
                        break
                if not ok:
                    break
            if not ok:
                break
            k = nk
        if k > 1.01:
            for nd in alln:
                nd["R"] *= k
            _separate(220)
        elif sx <= 1.03 and sy <= 1.03:
            break
    _separate(220)   # final convergence, whatever the rounds did

    # final clearance pass (v49): the relax phases equilibrate
    # a few px short when the day is dense and tall — minis
    # get dragged back by their ring pull, and cascades end
    # mid-shove (measured: a mini 5 px off a tall neighbour,
    # two free nodes 12 px apart). Final word, applied to
    # EVERY pair with the elliptical measure: push apart by
    # the full deficit, weighted, until nothing is closer
    # than GAP or the iteration budget runs out.
    for _ in range(160):
        moved = False
        for i in range(len(alln)):
            a = alln[i]
            for j in range(i + 1, len(alln)):
                b = alln[j]
                dx, dy = b["x"] - a["x"], b["y"] - a["y"]
                d = math.hypot(dx, dy) or 0.01
                ux, uy = dx / d, dy / d
                need = _pair_need(a, b, ux, uy)
                if d < need:
                    push = (need - d) * 0.5
                    wa = b["mass"] / (a["mass"] + b["mass"])
                    wb = a["mass"] / (a["mass"] + b["mass"])
                    a["x"] -= ux * push * 2 * wa
                    a["y"] -= uy * push * 2 * wa
                    b["x"] += ux * push * 2 * wb
                    b["y"] += uy * push * 2 * wb
                    moved = True
        for nd in alln:
            nd["x"] = min(max(nd["x"], nd["R"] + 46), W - nd["R"] - 46)
            nd["y"] = min(max(nd["y"], 296 + nd["R"] * nd["squash"]),
                          H - nd["R"] * nd["squash"] - 36)
            _zone_push(nd)
        if not moved:
            break

    # settle (Boss, 2026-12-29): BLOOM's stretch and radius
    # inflation leave clusters smeared — today the whole home
    # family slid to the right edge, dinner got cornered, and
    # the kitchen cabinet sat exiled on the far left. Final
    # word: the same full-deficit separation, but with the
    # anchor springs LIVE, so every free node is pulled back
    # toward its cluster's home while the no-touch rule holds.
    # Clusters end coherent and near their anchors; the board
    # stays organic, it just doesn't drift apart.
    for _ in range(120):
        for i in range(len(alln)):
            a = alln[i]
            for j in range(i + 1, len(alln)):
                b = alln[j]
                dx, dy = b["x"] - a["x"], b["y"] - a["y"]
                d = math.hypot(dx, dy) or 0.01
                ux, uy = dx / d, dy / d
                need = _pair_need(a, b, ux, uy)
                if d < need:
                    push = (need - d) * 0.5
                    wa = b["mass"] / (a["mass"] + b["mass"])
                    wb = a["mass"] / (a["mass"] + b["mass"])
                    a["x"] -= ux * push * 2 * wa
                    a["y"] -= uy * push * 2 * wa
                    b["x"] += ux * push * 2 * wb
                    b["y"] += uy * push * 2 * wb
        for nd in minis:
            tx, ty = ring_point(nd)
            nd["x"] += (tx - nd["x"]) * 0.45
            nd["y"] += (ty - nd["y"]) * 0.45
        for nd in free:
            ax, ay = anchors[nd["spec"]["cluster"]]
            nd["x"] += (ax - nd["x"]) * 0.03
            nd["y"] += (ay - nd["y"]) * 0.03
        for nd in alln:
            nd["x"] = min(max(nd["x"], nd["R"] + 46),
                          W - nd["R"] - 46)
            nd["y"] = min(max(nd["y"], 296 + nd["R"] * nd["squash"]),
                          H - nd["R"] * nd["squash"] - 36)
            _zone_push(nd)

    # spread (Boss, 2026-12-29): use the whole board. The
    # settled constellation is scaled outward — expand-only,
    # capped per axis — until it fills the usable rect, then
    # a final clearance runs with the springs barely on, so
    # the spread survives but nothing touches and clusters
    # stay coherent. The corner zones still rule: clamps and
    # the zone push run inside the clearance.
    if len(alln) > 1:
        gx0 = min(nd["x"] - nd["R"] for nd in alln)
        gx1 = max(nd["x"] + nd["R"] for nd in alln)
        gy0 = min(nd["y"] - nd["R"] * nd["squash"] for nd in alln)
        gy1 = max(nd["y"] + nd["R"] * nd["squash"] for nd in alln)
        sx = min((W - 92) / max(1.0, gx1 - gx0), 1.15)
        sy = min((H - 200 - 300) / max(1.0, gy1 - gy0), 1.15)
        if sx > 1.02 or sy > 1.02:
            cxm, cym = (gx0 + gx1) / 2, (gy0 + gy1) / 2
            for nd in alln:
                nd["x"] = cxm + (nd["x"] - cxm) * sx
                nd["y"] = cym + (nd["y"] - cym) * sy
            for _ in range(160):
                moved = False
                for i in range(len(alln)):
                    a = alln[i]
                    for j in range(i + 1, len(alln)):
                        b = alln[j]
                        dx, dy = b["x"] - a["x"], b["y"] - a["y"]
                        d = math.hypot(dx, dy) or 0.01
                        ux, uy = dx / d, dy / d
                        need = _pair_need(a, b, ux, uy)
                        if d < need:
                            push = (need - d) * 0.5
                            wa = b["mass"] / (a["mass"] + b["mass"])
                            wb = a["mass"] / (a["mass"] + b["mass"])
                            a["x"] -= ux * push * 2 * wa
                            a["y"] -= uy * push * 2 * wa
                            b["x"] += ux * push * 2 * wb
                            b["y"] += uy * push * 2 * wb
                            moved = True
                for nd in minis:
                    tx, ty = ring_point(nd)
                    nd["x"] += (tx - nd["x"]) * 0.30
                    nd["y"] += (ty - nd["y"]) * 0.30
                for nd in free:
                    ax, ay = anchors[nd["spec"]["cluster"]]
                    nd["x"] += (ax - nd["x"]) * 0.003
                    nd["y"] += (ay - nd["y"]) * 0.003
                for nd in alln:
                    nd["x"] = min(max(nd["x"], nd["R"] + 46),
                                  W - nd["R"] - 46)
                    nd["y"] = min(max(
                        nd["y"], 296 + nd["R"] * nd["squash"]),
                        H - nd["R"] * nd["squash"] - 36)
                    _zone_push(nd)
                if not moved:
                    break
            # re-settle (Boss, 2026-12-29): the expansion
            # flings light strays — the kitchen cabinet rode
            # it to the far left and strangled the OUT &
            # ABOUT pill. A short settle with real springs
            # brings strays home to their clusters while the
            # separation oracle keeps every gap the spread
            # bought.
            for _ in range(80):
                for i in range(len(alln)):
                    a = alln[i]
                    for j in range(i + 1, len(alln)):
                        b = alln[j]
                        dx, dy = b["x"] - a["x"], b["y"] - a["y"]
                        d = math.hypot(dx, dy) or 0.01
                        ux, uy = dx / d, dy / d
                        need = _pair_need(a, b, ux, uy)
                        if d < need:
                            push = (need - d) * 0.5
                            wa = b["mass"] / (a["mass"] + b["mass"])
                            wb = a["mass"] / (a["mass"] + b["mass"])
                            a["x"] -= ux * push * 2 * wa
                            a["y"] -= uy * push * 2 * wa
                            b["x"] += ux * push * 2 * wb
                            b["y"] += uy * push * 2 * wb
                for nd in minis:
                    tx, ty = ring_point(nd)
                    nd["x"] += (tx - nd["x"]) * 0.45
                    nd["y"] += (ty - nd["y"]) * 0.45
                for nd in free:
                    ax, ay = anchors[nd["spec"]["cluster"]]
                    nd["x"] += (ax - nd["x"]) * 0.02
                    nd["y"] += (ay - nd["y"]) * 0.02
                for nd in alln:
                    nd["x"] = min(max(nd["x"], nd["R"] + 46),
                                  W - nd["R"] - 46)
                    nd["y"] = min(max(
                        nd["y"], 296 + nd["R"] * nd["squash"]),
                        H - nd["R"] * nd["squash"] - 36)
                    _zone_push(nd)

    # COMPLETE DAY (v80, Boss): when the whole day is done,
    # the droplets come together — every one of today's
    # droplets leans toward the shared centroid, then the
    # same clearance math re-runs so nothing touches. The
    # day ends as one constellation, not a scatter.
    if COMPLETE_DAY:
        live = [nd for nd in alln
                if nd["spec"].get("kind") != "tomorrow"]
        if len(live) > 1:
            cxm = sum(nd["x"] for nd in live) / len(live)
            cym = sum(nd["y"] for nd in live) / len(live)
            for nd in live:
                nd["x"] += (cxm - nd["x"]) * 0.20
                nd["y"] += (cym - nd["y"]) * 0.20
            for _ in range(160):
                moved = False
                for i in range(len(alln)):
                    a = alln[i]
                    for j in range(i + 1, len(alln)):
                        b = alln[j]
                        dx, dy = b["x"] - a["x"], b["y"] - a["y"]
                        d = math.hypot(dx, dy) or 0.01
                        ux, uy = dx / d, dy / d
                        need = _pair_need(a, b, ux, uy)
                        if d < need:
                            push = (need - d) * 0.5
                            wa = b["mass"] / (a["mass"]
                                              + b["mass"])
                            wb = a["mass"] / (a["mass"]
                                              + b["mass"])
                            a["x"] -= ux * push * 2 * wa
                            a["y"] -= uy * push * 2 * wa
                            b["x"] += ux * push * 2 * wb
                            b["y"] += uy * push * 2 * wb
                            moved = True
                for nd in alln:
                    nd["x"] = min(max(nd["x"], nd["R"] + 46),
                                  W - nd["R"] - 46)
                    nd["y"] = min(max(
                        nd["y"],
                        296 + nd["R"] * nd["squash"]),
                        H - nd["R"] * nd["squash"] - 36)
                    _zone_push(nd)
                if not moved:
                    break

    # captions follow their cluster AND dodge every bubble, the
    # title block, the clock AND the thread corridors (v28's
    # first cut parked DINNER on top of Apple and HOME on Start
    # paint; v37's nit was Bra's long thread spearing straight
    # through the KELSIE pill — legible through the translucent
    # glass, but messy. Threads are soft obstacles: a caption
    # nudges off the line rather than the line rerouting.)
    CAPTIONS.clear()
    fnt43 = font(50, 800)
    obstacles = [(nd["x"], nd["y"], nd["R"], nd["squash"])
                 for nd in nodes]
    # HARD zones (Boss, v50): a caption pill may NEVER cross
    # under the day/date (top-left) or the clock (top-right)
    # — not as a graze, not as a least-bad fallback. These
    # are filters, not scores: candidates that intersect a
    # zone (plus a 12 px moat) are rejected outright, and
    # the pill shrinks until it fits somewhere legal.
    # the title zone grows when the masthead carries its
    # sensor lines (2026-12-29): two lines under the date end
    # at ~396, so the hard floor follows them down.
    _title_bottom = 278 + (130 if SENSOR_LINES else 0)
    HARD = [(30 - 12, 16 - 12, 1320 + 12, _title_bottom + 12),
            (3330 - 12, 36 - 12, 3816 + 12, 200 + 12)]

    def crosses(cx, cy, hw, hh):
        return any(not (cx + hw < x0 or cx - hw > x1
                        or cy + hh < y0 or cy - hh > y1)
                   for (x0, y0, x1, y1) in HARD)
    _pos = {nd["spec"]["label"]: (nd["x"], nd["y"]) for nd in nodes}
    thread_pts = [pt for a, b in _thread_pairs(items)
                  if a in _pos and b in _pos
                  for pt in _bezier(_pos[a], _pos[b])[::2]]

    def clearance(cx, cy, hw, hh=70):
        """Worst overlap margin for a caption pill at (cx, cy):
        >= 0 is clean sky, negative is how deep it sits in the
        worst obstacle. Thread points use signed distance to the
        pill rect (negative inside, by penetration depth) minus
        a 14px corridor, so a line through the pill's heart
        scores far worse than one grazing its edge."""
        worst = 1e9
        for (ox, oy, oR, osq) in obstacles:
            nx = min(max(ox, cx - hw), cx + hw)
            ny = min(max(oy, cy - hh), cy + hh)
            # tall droplets (v49) reach past their circle
            # vertically — measure the obstacle's radius along
            # the direction to the pill's nearest point, or a
            # caption that "clears" the circle sits on glass
            _dx, _dy = nx - ox, ny - oy
            _dd = math.hypot(_dx, _dy)
            if _dd > 1e-6:
                oRe = _reff(dict(R=oR, squash=osq),
                            _dx / _dd, _dy / _dd)
            else:
                oRe = oR * osq
            worst = min(worst, _dd - (oRe + 14))
        for (px, py) in thread_pts:
            dx = abs(px - cx) - hw
            dy = abs(py - cy) - hh
            if dx > 0 or dy > 0:
                sd = math.hypot(max(dx, 0.0), max(dy, 0.0))
            else:
                sd = max(dx, dy)   # inside: -penetration depth
            worst = min(worst, sd - 14)
            if worst < -90:
                break
        return worst

    placed_pills = []   # v50: pills already placed are hard
    # obstacles for the next ones — independent per-cluster
    # searches parked OUT & ABOUT and HOME on top of each
    # other the moment the hard zones pushed OUT rightward
    for key, group in by_cl.items():
        disp = "out & about" if key == "out" else key
        cxp = sum(nd["x"] for nd in group) / len(group)
        top = min(nd["y"] - nd["R"] * nd["squash"] for nd in group)
        bottom = max(nd["y"] + nd["R"] * nd["squash"]
                     for nd in group)
        grid = [(dx, dy)
                for dy in (0, -85, -170, -255, 95, 190, -340, 285,
                           380, -425, -42, 42, -128, 140, -510, 475)
                for dx in (0, -110, 110, -220, 220, -330, 330,
                           -440, 440, -550, 550, -660, 660,
                           -880, 880)]
        grid.sort(key=lambda p: p[0] ** 2 + p[1] ** 2)
        # placement history in one breath: nearest clean
        # candidate within 700 px of home wins (a farther
        # clean spot is a divorce, not a dodge); otherwise
        # the least-bad near spot, scored clearance minus a
        # 0.30/px distance tax; cy clamped to the canvas.
        # v50 (Boss): the title and clock zones are HARD —
        # a candidate that crosses one is rejected at every
        # size, never scored — and the pill itself shrinks
        # (50 -> 44 -> 38 -> 32) until it fits somewhere
        # legal: the largest size with a clean spot wins;
        # if no size is clean, the least-bad legal spot
        # across sizes, with a small tax per shrink step.
        spot = None
        best = (-1e9, None)
        for size in (50, 44, 38, 32):
            k = size / 50
            tw = scratch.textlength("  ".join(disp.upper()),
                                    font=font(size, 800))
            hw = tw / 2 + 40 * k
            hh = 70 * k
            if key in ("together", "nick", "kelsie"):
                # bottom-row captions live UNDER their cluster
                # (Boss, 2026-12-29), biased to their corners:
                # together bottom-left, nick bottom-center,
                # kelsie bottom-right — which also frees the
                # space above the bottom clusters.
                if key == "together":
                    bx = cxp * 0.5 + (hw + 330) * 0.5
                elif key == "kelsie":
                    bx = cxp * 0.5 + (W - hw - 330) * 0.5
                else:
                    bx = cxp * 0.5 + (W / 2) * 0.5
                base = (min(max(bx, hw + 30), W - hw - 30),
                        bottom + 100)
            else:
                base = (min(max(cxp, hw + 30), W - hw - 30),
                        top - 100)
            for dx, dy in grid:
                cx = min(max(base[0] + dx, hw + 30), W - hw - 30)
                cy = min(max(base[1] + dy, hh + 16), H - hh - 16)
                if crosses(cx, cy, hw, hh):
                    continue
                if any(not (cx + hw + 6 < px0 or cx - hw - 6 > px1
                            or cy + hh + 6 < py0 or cy - hh - 6 > py1)
                       for (px0, py0, px1, py1) in placed_pills):
                    continue
                cl = clearance(cx, cy, hw, hh)
                dist = math.hypot(dx, dy)
                if cl >= 0 and dist <= 700:
                    spot = (cx, cy, size)
                    break
                score = cl - 0.30 * dist - (50 - size) * 2
                if score > best[0]:
                    best = (score, (cx, cy, size))
            if spot:
                break
        CAPTIONS[key] = spot or best[1]
        _fx, _fy, _fs = CAPTIONS[key]
        _fk = _fs / 50
        _ftw = scratch.textlength("  ".join(disp.upper()),
                                  font=font(_fs, 800))
        _fhw = _ftw / 2 + 40 * _fk
        placed_pills.append((_fx - _fhw, _fy - 70 * _fk,
                             _fx + _fhw, _fy + 70 * _fk))
    return [(nd["spec"]["label"], nd["spec"]["sub"], nd["info"],
             nd["x"], nd["y"], nd["R"], nd["done"], nd["ghost"],
             nd["squash"]) for nd in nodes]

def _place(hour, items=None):
    return _layout(hour, ITEMS if items is None else items)

def _resolve_anchor(phrase, items, exclude=None):
    """'dinner' -> the dinner hub; otherwise a label match."""
    phrase = phrase.strip().lower()
    for s in items:
        if s is not exclude and phrase in s["label"].lower():
            return s["label"]
    if phrase in CLUSTERS:
        for s in items:
            if s["cluster"] == phrase and s["kind"] == "hub":
                return s["label"]
        for s in items:
            if s["cluster"] == phrase:
                return s["label"]
    return None

def infer_threads(items):
    """Threads the DATA implies (Boss, v31: the lines coordinate
    time too) —
    · relative phrases: a sub like 'after dinner' threads the
      anchor droplet to this one ('before X' runs the other way);
    · the day's spine: items carrying explicit times thread to
      the next timed item, in time order, across clusters."""
    import re
    pairs = []
    for s in items:
        sub = (s.get("sub") or "").strip().lower()
        m = re.match(r"(after|before)\s+(.+)", sub)
        if m:
            anchor = _resolve_anchor(m.group(2), items, exclude=s)
            if anchor:
                pairs.append((anchor, s["label"])
                             if m.group(1) == "after"
                             else (s["label"], anchor))
    # errand pairs (v62, Boss): "Order groceries" exists to be
    # put away — an Order X item threads to a Put X away item
    # when both are on the board. Declared chains (trash ->
    # bathroom -> mop) stay Maddy's to pack via link; this one
    # pattern is safe to infer because the labels name it.
    labels = {s["label"].lower(): s["label"] for s in items}
    for s in items:
        m = re.match(r"order\s+(.+)", s["label"].strip().lower())
        if m:
            tgt = labels.get("put %s away" % m.group(1).strip())
            if tgt and tgt != s["label"]:
                pairs.append((s["label"], tgt))
    timed = sorted((s for s in items if s.get("time") is not None),
                   key=lambda s: s["time"])
    for a, b in zip(timed, timed[1:]):
        # the spine flows within a stretch of the day; a long
        # silent gap (lunch to dinner) breaks the chain rather
        # than stringing one line across the whole board
        if b["time"] - a["time"] <= 3.0:
            pairs.append((a["label"], b["label"]))
    return pairs

def _thread_pairs(items):
    """(from, to) label pairs. Direction is meaning: beads travel
    from the droplet that declares the relationship toward the
    one it names — a dish flows into its hub, an errand flows
    into the next stop (Boss, v30: the threads are a system).
    Declared links first, then part_of, then time-inferred;
    duplicates collapse."""
    pairs = [(s["label"], s["link"]) for s in items
             if s.get("link")]
    pairs += [(s["label"], s["part_of"]) for s in items
              if s["part_of"]]
    pairs += infer_threads(items)
    seen, out = set(), []
    for p in pairs:
        if p not in seen and p[0] != p[1]:
            seen.add(p)
            out.append(p)
    return out

def _threads(placed, items):
    pos = {p[0]: (p[3], p[4]) for p in placed}
    return [(pos[a], pos[b]) for a, b in _thread_pairs(items)
            if a in pos and b in pos]

def _thread_paths(placed, items):
    pos = {p[0]: (p[3], p[4]) for p in placed}
    return [dict(frm=a, to=b, pts=_bezier(pos[a], pos[b]))
            for a, b in _thread_pairs(items)
            if a in pos and b in pos]

def export_threads(placed, items, path):
    """The boardd -> bubbled handoff (Boss's design): every 30 s
    render writes the thread polylines to a JSON the overlay
    animates from, so bubbled never needs to know the layout —
    it just walks beads along the lines it is handed."""
    import json
    data = dict(threads=[
        dict(frm=p["frm"], to=p["to"],
             pts=[[round(x), round(y)] for x, y in p["pts"][::2]])
        for p in _thread_paths(placed, items)])
    with open(path, "w") as f:
        json.dump(data, f)
    return path

def thread_beads_layer(paths, t, travel=7.0):
    """Animated beads riding the thread curves toward the parent
    droplet: three per thread, evenly phased; each swells as it
    travels and shrinks/fades as the parent absorbs it. Drawn on
    its own transparency — in production this is bubbled's second
    job, alongside the underlay discs."""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for p in paths:
        pts = p["pts"]
        n = len(pts) - 1
        for k in range(3):
            frac = (t / travel + k / 3.0) % 1.0
            x, y = pts[min(n, int(frac * n))]
            if frac < 0.10:
                a, br = frac / 0.10, 16 + 56 * frac
            elif frac > 0.86:
                q = (frac - 0.86) / 0.14
                a, br = 1 - q, 24 * (1 - q) + 9
            else:
                a, br = 1.0, 22 + 5 * math.sin(frac * math.pi)
            if BLOB_SPOTS and _inside_blob(x, y, BLOB_SPOTS):
                # inside a droplet the bead goes soft again
                d.ellipse([x - br, y - br, x + br, y + br],
                          fill=(255, 232, 120, int(60 * a)))
            else:
                # v69: saturated lemon — the old pale gold
                # matched the line's own core and vanished.
                # v70 (Boss): softer, diffuse edges — stacked
                # translucent halos, no outline, and the whole
                # bead layer gets a small blur below.
                d.ellipse([x - br * 1.5, y - br * 1.5,
                           x + br * 1.5, y + br * 1.5],
                          fill=(255, 226, 90, int(40 * a)))
                d.ellipse([x - br * 1.15, y - br * 1.15,
                           x + br * 1.15, y + br * 1.15],
                          fill=(255, 220, 70, int(80 * a)))
                d.ellipse([x - br, y - br, x + br, y + br],
                          fill=(255, 226, 80, int(150 * a)))
                d.ellipse([x - br * 0.5, y - br * 0.5,
                           x + br * 0.5, y + br * 0.5],
                          fill=(255, 244, 140, int(200 * a)))
    return layer.filter(ImageFilter.GaussianBlur(3))

def _set_inks(hour):
    global INK_NOW, DONE_NOW, SUB_NOW, HALO_NOW, DK_NOW
    dk = darkness(hour)
    DK_NOW = dk
    INK_NOW = lerp((7, 44, 63), (4, 26, 40), dk)
    DONE_NOW = lerp((88, 118, 132), (62, 90, 104), dk)
    SUB_NOW = lerp((10, 70, 96), (6, 44, 66), dk)
    HALO_NOW = int(80 + 55 * dk)

def _snow_caps(img, placed):
    """Little snow caps (Boss's over-the-top detail): a soft
    mound of snow settled on each droplet's top arc, its lower
    edge sagging in seed-determined lumps. Static per render —
    snow accumulates; it belongs on the baked foreground."""
    import zlib
    caps = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    cd = ImageDraw.Draw(caps)
    for (label, sub, _i, x, y, R, _d, ghost, sq) in placed:
        # label-aware ceiling (v44): the stock edge sits at
        # ~y-0.64R, but a tall three-line label's first line
        # starts at ~y-0.69R — the cap nibbled it (measured
        # +9..+12px overlap on three Tuesday droplets). The
        # edge now lifts to clear the first line's actual
        # glyph box, only over that line's width, blending
        # back to the stock sag at the sides where no text is.
        fnt, lines, block_h, lh, _fs = fit_label(cd, label, R, sq)
        text_top = y - (R * 0.09 if sub else 0) - block_h / 2
        # per-line ceilings (v47; domed in v48): EVERY line
        # of the label is a constraint, not just the first —
        # a wide second line ("calculator" under "Bra") has
        # its own top, and a snow tongue at the side can
        # reach it. v47's ceiling was a flat RECTANGLE and
        # the clamp forced the snow edge onto it — a hard
        # box around the text (Boss: "looks terrible, not
        # natural"). v48's ceiling is a DOME: highest over
        # the line's center, curving away at its ends and
        # relaxing on a slope beyond, so protected snow
        # follows a mound, not a shelf.
        margin = max(16.0, R * 0.065)
        line_half = [cd.textlength(ln, font=fnt) / 2 + R * 0.03
                     for ln in lines]
        max_half = max(line_half) if line_half else 0.0

        def ceil_at(dx):
            c = None
            for i, hw_i in enumerate(line_half):
                zw = hw_i + R * 0.06
                if abs(dx) <= zw + R * 0.30:
                    t = min(1.0, abs(dx) / zw)
                    dome = R * 0.10 * (1 - t * t)
                    cand = text_top + i * lh - margin - dome
                    if abs(dx) > zw:
                        cand += (abs(dx) - zw) * 0.55
                    c = cand if c is None else min(c, cand)
            return c
        seed = zlib.crc32(label.encode()) % 10000
        pts = blob_points(x, y, R, seed, sq)
        n = len(pts) - 1
        arc = [pts[i] for i in range(n + 1)
               if 1.05 * math.pi <= 2 * math.pi * i / n
               <= 1.95 * math.pi]
        if len(arc) < 4:
            continue
        rngc = random.Random(seed + 7)
        # fluffier, more organic snow (Boss, v47): the cap
        # wraps further around the shoulders, its lower edge
        # droops at the sides as if spilling over, seed-placed
        # tongues sag down between the lumps, and the whole
        # mound sits slightly proud of the glass instead of
        # tracing it exactly.
        lumps = [rngc.uniform(0.65, 1.35) for _ in range(7)]

        def lump_at(f):
            pos = f * 6
            i = min(5, int(pos))
            u = pos - i
            u = u * u * (3 - 2 * u)
            return lumps[i] * (1 - u) + lumps[i + 1] * u

        tongues = [(rngc.uniform(0.14, 0.86), rngc.uniform(0.05, 0.10),
                    rngc.uniform(0.05, 0.11)) for _ in range(3)]
        # puff the arc itself outward, lump-varied, so the
        # mound's top is snow-shaped, not glass-shaped
        arc_out = []
        for (ax, ay) in arc:
            dx, dy = ax - x, ay - y
            dl = math.hypot(dx, dy) or 1.0
            puff = R * 0.028 * lump_at(0.5 + dx / (2.4 * R))
            arc_out.append((ax + dx / dl * puff, ay + dy / dl * puff))
        edge = []
        for k in range(33):
            f = k / 32
            ex = arc[-1][0] + (arc[0][0] - arc[-1][0]) * f
            # the cap's lower edge bows UP toward the crown —
            # snow depth at center is ~0.3R, so the first line
            # of the label stays clear of it
            rise = math.sin(f * math.pi) * R * 0.34
            lump = lump_at(f) - 1.0
            ey = (arc[-1][1] + (arc[0][1] - arc[-1][1]) * f) \
                - rise * (1 + lump * 0.38)
            # tongues: soft gaussian sags where snow is
            # sliding down in little runs
            for (tf, tw_, td) in tongues:
                ey += R * td * math.exp(-((f - tf) / tw_) ** 2)
            # side spill: near the ends the edge droops down
            # the flank and pushes a touch outward, snow
            # slumping over the shoulder
            endf = min(f, 1 - f)
            if endf < 0.16:
                droop = (0.16 - endf) / 0.16
                ey += R * 0.13 * droop * droop
                ex += (1 if f > 0.5 else -1) * R * 0.035 * droop
            edge.append((ex, ey))
        # enforce the ceilings on the ORGANIC edge (v48):
        # lift each intruding point fully onto the DOMED
        # ceiling, smooth the whole edge (two moving-average
        # passes, so lifts melt into the lumps instead of
        # cornering), then clamp once more to the dome as
        # the hard guarantee. The clamped shape is a smooth
        # mound because the ceiling itself is one.
        edge = [(ex, min(ey, ceil_at(ex - x))
                 if ceil_at(ex - x) is not None else ey)
                for (ex, ey) in edge]
        for _ in range(2):
            ys = [p[1] for p in edge]
            sm = [sum(ys[max(0, i - 2):i + 3])
                  / len(ys[max(0, i - 2):i + 3])
                  for i in range(len(ys))]
            edge = [(p[0], sm[i]) for i, p in enumerate(edge)]
        edge = [(ex, min(ey, ceil_at(ex - x))
                 if ceil_at(ex - x) is not None else ey)
                for (ex, ey) in edge]
        # surface clamp, the actual fin fix (v48): the
        # ceiling's relaxed slope extends wider than the
        # text, out where the blob's shoulder falls BELOW
        # the ceiling — clamping the edge up to the ceiling
        # there pokes it through the glass top and the cap
        # polygon self-intersects into fins. The edge may
        # never sit above the droplet's own surface: where
        # ceiling and surface fight, the surface wins (the
        # text doesn't reach that far out anyway).
        arc_sorted = sorted(arc_out)

        def arc_y(ex):
            if ex <= arc_sorted[0][0]:
                return arc_sorted[0][1]
            if ex >= arc_sorted[-1][0]:
                return arc_sorted[-1][1]
            for i in range(len(arc_sorted) - 1):
                (x0, y0), (x1, y1) = arc_sorted[i], arc_sorted[i + 1]
                if x0 <= ex <= x1 and x1 > x0:
                    return y0 + (y1 - y0) * (ex - x0) / (x1 - x0)
            return arc_sorted[-1][1]

        edge = [(ex, max(ey, arc_y(ex) + 2)) for (ex, ey) in edge]
        a = 100 if ghost else 185
        cd.polygon(arc_out + edge, fill=(243, 248, 255, a))
        cd.line(edge, fill=(168, 188, 214, a // 2), width=5)
        # clinging puffs: little snowballs stuck along the
        # lower edge, seed-placed
        for _ in range(4):
            # puffs stay off the cap's ends (v48): near the
            # shoulders the spilled edge leaves the silhouette,
            # and a puff centered there floats half outside
            # the glass — reads as a white paper tab sticking
            # out of the bubble ("Photograph")
            f = rngc.uniform(0.18, 0.82)
            ex = arc[-1][0] + (arc[0][0] - arc[-1][0]) * f
            ey = min(edge, key=lambda p: abs(p[0] - ex))[1]
            pr = R * rngc.uniform(0.045, 0.085)
            # a puff hangs 0.8·pr BELOW the edge — inside the
            # text zone that can nibble a glyph on its own
            # ("Photograph"'s h), so skip puffs whose bottom
            # would cross the local ceiling
            c = ceil_at(ex - x)
            if c is not None and ey + pr * 0.8 > c:
                continue
            cd.ellipse([ex - pr, ey - pr * 0.8, ex + pr,
                        ey + pr * 0.8], fill=(243, 248, 255, a))
    img.alpha_composite(caps.filter(ImageFilter.GaussianBlur(2.6)))

DRIP_SPOTS = []
BLOB_SPOTS = []
LABEL_SPOTS = []
COMPLETE_DAY = False

# Aurora ribbon spec (Boss, 2026-12-18): (base_y, amp,
# color, alpha, thick) in 4K space -- the sine bands that
# used to be baked into the sky, now animated live by
# bubbled from the threads.json export. Alpha is dimmed
# by darkness there, as it was here: x(1 - 0.5*dk).
RIBBONS = [
    (300, 90, (64, 224, 208), 46, 150),
    (520, 120, (120, 230, 120), 38, 190),
    (180, 70, (150, 130, 255), 32, 120),
]
SPARKLE_SPOTS = []

def drips_layer(t):
    """Rain on the glass (Boss's over-the-top detail): a bead
    gathers at a droplet's bottom rim, swells, then runs off
    and falls away. Animated middle layer — the spots arrive
    via the same render handoff as the thread paths."""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    import zlib
    for (x, y, R, sq, label) in DRIP_SPOTS:
        h = zlib.crc32(label.encode())
        period = 6.0 + (h % 500) / 100.0
        ph = (t + (h % 997) / 100.0) % period
        if ph > 1.7:
            continue
        base_y = y + R * sq * 0.99
        bx = x + ((h >> 3) % 41 - 20) / 20.0 * R * 0.18
        if ph < 0.55:                    # gathering at the rim
            r = 5 + 13 * (ph / 0.55)
            yy, a, stretch = base_y + r * 0.4, 0.9, 1.0
        else:                            # the run-off
            q = (ph - 0.55) / 1.15
            r = 17 - 5 * q
            yy = base_y + 10 + q * q * 250
            a = 0.95 * (1 - q * 0.7)
            stretch = 1.0 + q * 0.9
        d.ellipse([bx - r, yy - r * stretch, bx + r,
                   yy + r * stretch],
                  fill=(205, 226, 246, int(120 * a)),
                  outline=(238, 246, 255, int(225 * a)), width=4)
    return layer

def _cast_shadow_tile(x, y, R, seed, squash, scol):
    """One droplet's cast shadow (v67 redesign, Boss: the
    ellipses read as pill blobs that float — a shadow has to
    be CAST from its droplet). The shape is the blob's own
    silhouette squashed onto the ground: each outline point
    keeps its x (stance widened a touch, nudged a hair
    down-sun) while its height above the blob's bottom is
    compressed to 34%, so the shadow's contour mirrors the
    droplet that casts it. Density is graded — strongest at
    the contact line, easing to a third at the far edge —
    and the tile blurs in proportion to R.
    Returns (tile, left, top)."""
    from PIL import ImageChops as _IC
    pts = blob_points(x, y, R, seed, squash)
    bottom = max(py for (_px, py) in pts)
    tl_x, tl_y = x - 1.25 * R, bottom - 0.85 * R
    tw, th = int(2.5 * R), int(1.25 * R)
    tile = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    td = ImageDraw.Draw(tile)
    td.polygon([(x + (px - x) * 0.98 + R * 0.02 - tl_x,
                 bottom + (py - bottom) * 0.34 + R * 0.03
                 - tl_y) for (px, py) in pts], fill=scol)
    # the contact line sits at 0.85R of the 1.25R tile —
    # 68% down the gradient. Above it the shadow hides under
    # the glass (kept moderate), at it the density is full,
    # below it the penumbra eases away.
    lut = []
    for v in range(256):
        f = v / 255.0
        if f < 0.55:
            m = 0.35 + (f / 0.55) * 0.45
        elif f < 0.68:
            m = 0.80 + ((f - 0.55) / 0.13) * 0.20
        else:
            m = 1.0 - ((f - 0.68) / 0.32) * 0.70
        lut.append(int(255 * m))
    grad = Image.linear_gradient("L").resize((tw, th)) \
        .point(lut)
    tile.putalpha(_IC.multiply(tile.getchannel("A"), grad))
    tile = tile.filter(
        ImageFilter.GaussianBlur(max(8, R * 0.05)))
    return tile, int(tl_x), int(tl_y)


def _status_glow_tile(x, y, R, seed, squash, rgb):
    """Status glow inside the glass (v72/v73 crit red;
    v75, Boss: done gets the same treatment in green — one
    status language, two colors). Everything is measured
    off the blob's own outline: a vertical gradient clipped
    by the blob's mask, peaking AT the blob's actual bottom
    edge and falling off over the lower half of its actual
    height, so the glow pools along the inner bottom of
    every droplet, whatever its size. (The v72 first cut
    placed an ellipse by formula and it floated
    bottom-center, blind to squash — Boss caught it.)
    Returns (tile, left, top)."""
    from PIL import ImageChops as _IC
    pts = blob_points(x, y, R, seed, squash)
    pad = 40
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    left, top = int(min(xs)) - pad, int(min(ys)) - pad
    tw = int(max(xs)) + pad - left
    th = int(max(ys)) + pad - top
    btop, bbot = min(ys), max(ys)
    glow_h = (bbot - btop) * 0.52
    grad = Image.new("L", (tw, th), 0)
    gd = ImageDraw.Draw(grad)
    for ty in range(th):
        wy = top + ty
        f = (wy - (bbot - glow_h)) / glow_h
        if f > 0:
            gd.line([(0, ty), (tw, ty)],
                    fill=int(165 * min(f, 1.0) ** 1.35))
    mpts = blob_points(x, y, R * 0.96, seed, squash)
    mask = Image.new("L", (tw, th), 0)
    ImageDraw.Draw(mask).polygon(
        [(px - left, py - top) for (px, py) in mpts], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(8))
    alpha = _IC.multiply(grad, mask).filter(
        ImageFilter.GaussianBlur(10))
    tile = Image.new("RGBA", (tw, th), rgb + (255,))
    tile.putalpha(alpha)
    return tile, left, top

def _day_complete(specs):
    """The golden state (v80, Boss): every item that belongs
    to TODAY is done. Tomorrow's ghosts don't count against
    it — they're not today's work."""
    if not specs:
        return False
    done_any = False
    for s in specs:
        if s.get("kind") in ("tomorrow", "rating"):
            # ghosts aren't today's work; the rating heart is
            # a verdict, not a task — neither blocks the gold.
            continue
        if s["label"] in DONE_SET:
            done_any = True
        else:
            return False
    return done_any

def _sparkle_points(placed):
    """Seeded sparkles inside each done droplet (v80):
    (x, y, size, phase) in 4K space — drawn on the fg by
    _draw_sparkles and exported for bubbled's live twinkle."""
    import zlib as _zl
    pts = []
    for (label, _s, _i, x, y, R, is_done, is_ghost,
         _sq) in placed:
        if not is_done or is_ghost:
            continue
        rng = random.Random(_zl.crc32(label.encode()) + 80)
        for _ in range(5):
            a = rng.uniform(0, 6.283)
            rr = R * rng.uniform(0.15, 0.78)
            pts.append((x + rr * math.cos(a),
                        y + rr * math.sin(a) * 0.9,
                        rng.uniform(9, 20),
                        rng.uniform(0, 6.283)))
    return pts

def _draw_sparkles(img, pts, t=2.6):
    """Soft 4-point glints (v80): two slim crossed diamonds
    and a bright heart, alpha breathing with each point's
    phase — the static twin of bubbled's live twinkle."""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for (x, y, sz, ph) in pts:
        tw = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(t * 1.3 + ph))
        a = int(150 * tw)
        d.polygon([(x, y - sz), (x + sz * 0.18, y),
                   (x, y + sz), (x - sz * 0.18, y)],
                  fill=(255, 236, 180, a))
        d.polygon([(x - sz * 0.7, y), (x, y - sz * 0.18),
                   (x + sz * 0.7, y), (x, y + sz * 0.18)],
                  fill=(255, 236, 180, int(a * 0.8)))
        d.ellipse([x - sz * 0.16, y - sz * 0.16,
                   x + sz * 0.16, y + sz * 0.16],
                  fill=(255, 250, 225, int(190 * tw)))
    img.alpha_composite(layer.filter(
        ImageFilter.GaussianBlur(1.2)))


def render_stack(hour, variant="pools", items=None,
                 weather="clear"):
    """Boss's layered design (v24): a (background, foreground) pair.
    Background = sky / sun / pools only, a static image. Foreground
    = threads, shadows, flat-alpha glass droplets, captions, title
    — a transparency layer, also static. In production the live
    underlay animates BETWEEN them (a snowd-class daemon), so
    background bubbles drift behind the droplets and show through
    their static transparency. No per-frame glass cost at all."""
    _set_inks(hour)
    specs = ITEMS if items is None else items
    global COMPLETE_DAY, SPARKLE_SPOTS
    COMPLETE_DAY = _day_complete(specs)
    placed = _place(hour, specs)
    global THREAD_PATHS, WX_NOW, DRIP_SPOTS, BLOB_SPOTS
    global LABEL_SPOTS
    THREAD_PATHS = _thread_paths(placed, specs)
    WX_NOW = weather
    DRIP_SPOTS = [(p[3], p[4], p[5], p[8], p[0]) for p in placed
                  if p[5] > 140 and not p[7]]
    BLOB_SPOTS = [(p[3], p[4], p[5], p[8]) for p in placed]
    # every droplet with its label, for the feed's pop
    # origins (Boss, 2026-12-30): (label, x, y, R, squash)
    LABEL_SPOTS = [(p[0], p[3], p[4], p[5], p[8])
                   for p in placed]
    SPARKLE_SPOTS = _sparkle_points(placed) \
        if COMPLETE_DAY else []
    bg = background(hour, variant, with_underlay=False,
                    weather=weather)
    if variant == "pools":
        draw_pools(bg, placed)
    fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    # static thread LINES only — the beads are animated by the
    # overlay from the exported paths, never baked in
    import zlib as _zl
    blobs = [(p[3], p[4], p[5],
              _zl.crc32(p[0].encode()) % 10000, p[8])
             for p in placed]
    spec_by_label = {s["label"]: s for s in specs}
    rating_labels = {s["label"] for s in specs
                     if s.get("kind") == "rating"
                     and s.get("tier", "heart") == "heart"}
    pos2label = {(p[3], p[4]): p[0] for p in placed}
    for p1, p2 in _threads(placed, specs):
        tone = "red" if (pos2label.get(p1) in rating_labels
                         or pos2label.get(p2) in rating_labels) \
            else "warm"
        draw_connection(fg, p1, p2, beads=False, blobs=blobs,
                        tone=tone)
    if COMPLETE_DAY:
        # cohesion web (v80): within each cluster the done
        # droplets chain into one constellation, and the
        # clusters link nearest-to-nearest — the whole day
        # visibly holding together
        by_label = {s["label"]: s for s in specs}
        groups = {}
        for p in placed:
            if p[6] and not p[7]:
                groups.setdefault(
                    by_label[p[0]].get("cluster"), []).append(p)
        reps = []
        for cl, ps in groups.items():
            ps.sort(key=lambda p: (p[3], p[4]))
            for p1, p2 in zip(ps, ps[1:]):
                draw_connection(fg, (p1[3], p1[4]),
                                (p2[3], p2[4]), beads=False,
                                blobs=blobs)
            reps.append(ps[0])
        reps.sort(key=lambda p: (p[3], p[4]))
        for p1, p2 in zip(reps, reps[1:]):
            draw_connection(fg, (p1[3], p1[4]),
                            (p2[3], p2[4]), beads=False,
                            blobs=blobs)
    # shadows: plain translucent darkening — NO punch-out here.
    # This layer composites over the live underlay, so a shadow
    # correctly falls on whatever is beneath, bubbles included.
    # drop shadows: OFF (v68, Boss — three designs tried
    # Dec 17, none landed; the board runs shadowless until
    # a better idea shows up. _cast_shadow_tile stays in
    # the file, unused, as the last attempt.)
    # STATUS (v75, Boss): no status shadows — done reads as
    # a GREEN glow pooled inside the droplet's bottom, the
    # same in-glass language as the red crit glow. (The
    # green cast shadow restored earlier today for Kelsie
    # is replaced by this, at Boss's word.)
    import zlib
    for (label, sub, info, x, y, R, is_done, is_ghost,
         squash) in placed:
        seed = zlib.crc32(label.encode()) % 10000
        col = info["color"]
        if COMPLETE_DAY and is_done:
            col = mix(col, (250, 190, 90), 0.45)
        spec = spec_by_label.get(label, {})
        is_rating = spec.get("kind") == "rating"
        tier = spec.get("tier", "heart") if is_rating else None
        shape, text_dy = "blob", 0.0
        if is_rating:
            # the rating droplet (Boss, 2026-12-21/22): the
            # grade picks the shape — heart, box or poop;
            # only the heart gets the halo.
            if tier == "box":
                col, shape = BOX_GREEN, "box"
            elif tier == "poop":
                col, shape, text_dy = POOP_BROWN, "poop", R * 0.10
            else:
                col, shape, text_dy = DUSTY_ROSE, "heart", \
                    -R * 0.05
                _heart_glow(fg, x, y, R)
        glass_bubble(fg, x, y, R, col, seed,
                     done=is_done, ghost=is_ghost, squash=squash,
                     flat=True, shape=shape)
        if label in CRIT and not is_done:
            tile, tx, ty = _status_glow_tile(
                x, y, R, seed, squash, (240, 70, 48))
            fg.alpha_composite(tile, (tx, ty))
        elif is_done:
            tile, tx, ty = _status_glow_tile(
                x, y, R, seed, squash,
                (255, 176, 66) if COMPLETE_DAY
                else (46, 196, 104))
            fg.alpha_composite(tile, (tx, ty))
        bubble_text(fg, x, y + text_dy,
                    R, label, sub=sub,
                    done=is_done, ghost=is_ghost, squash=squash)
    if COMPLETE_DAY:
        _draw_sparkles(fg, SPARKLE_SPOTS)
    if weather == "snow":
        _snow_caps(fg, placed)
    for name, (cx, cy, csz) in CAPTIONS.items():
        caption(fg, cx, cy, name if name != "out" else "out & about",
                size=csz)
    title_block(fg, DAY_TITLE, DAY_SUB,
                fmt_time(hour))
    return bg, fg

THREAD_PATHS = []
WX_NOW = "clear"

def stack_frame(hour, t, variant="pools", stack=None):
    bg, fg = stack or render_stack(hour, variant)
    frame = bg.copy()
    frame.alpha_composite(underlay_layer(hour, t))
    if WX_NOW != "clear":
        frame.alpha_composite(weather_layer(hour, t, WX_NOW))
    if THREAD_PATHS:
        # the animated middle: underlay discs AND thread beads —
        # both are bubbled's job in production
        frame.alpha_composite(thread_beads_layer(THREAD_PATHS, t))
    if WX_NOW == "rain" and DRIP_SPOTS:
        frame.alpha_composite(drips_layer(t))
    frame.alpha_composite(fg)
    return frame

def time_scale(hour, info):
    return info["floor"] + (1.15 - info["floor"]) * math.exp(
        -((hour - info["peak"]) ** 2) / (2 * info["sigma"] ** 2))

def render(hour, variant="pools", t=0.0, weather="clear"):
    global INK_NOW, DONE_NOW, SUB_NOW, HALO_NOW, DK_NOW
    dk = darkness(hour)
    # dark font at every hour (Kelsie); night = deeper ink + halo
    DK_NOW = dk
    INK_NOW = lerp((7, 44, 63), (4, 26, 40), dk)
    DONE_NOW = lerp((88, 118, 132), (62, 90, 104), dk)
    SUB_NOW = lerp((10, 70, 96), (6, 44, 66), dk)
    HALO_NOW = int(80 + 55 * dk)
    img = background(hour, variant, t, weather=weather)
    global COMPLETE_DAY, SPARKLE_SPOTS
    COMPLETE_DAY = _day_complete(ITEMS)
    placed = _place(hour)
    import zlib as _zl2
    blobs = [(p[3], p[4], p[5],
              _zl2.crc32(p[0].encode()) % 10000, p[8])
             for p in placed]
    _rating_labels = {s["label"] for s in ITEMS
                      if s.get("kind") == "rating"
                      and s.get("tier", "heart") == "heart"}
    _pos2label = {(p[3], p[4]): p[0] for p in placed}
    for p1, p2 in _threads(placed, ITEMS):
        _tone = "red" if (_pos2label.get(p1) in _rating_labels
                          or _pos2label.get(p2)
                          in _rating_labels) else "warm"
        draw_connection(img, p1, p2, blobs=blobs, tone=_tone)
    if COMPLETE_DAY:
        by_label = {s["label"]: s for s in ITEMS}
        groups = {}
        for p in placed:
            if p[6] and not p[7]:
                groups.setdefault(
                    by_label[p[0]].get("cluster"), []).append(p)
        reps = []
        for cl, ps in groups.items():
            ps.sort(key=lambda p: (p[3], p[4]))
            for p1, p2 in zip(ps, ps[1:]):
                draw_connection(img, (p1[3], p1[4]),
                                (p2[3], p2[4]), blobs=blobs)
            reps.append(ps[0])
        reps.sort(key=lambda p: (p[3], p[4]))
        for p1, p2 in zip(reps, reps[1:]):
            draw_connection(img, (p1[3], p1[4]),
                            (p2[3], p2[4]), blobs=blobs)
        SPARKLE_SPOTS = _sparkle_points(placed)
    if variant == "pools":
        draw_pools(img, placed)
    if weather != "clear":
        img.alpha_composite(weather_layer(hour, t, weather))
    # drop shadows: OFF (v68, Boss — see render_stack note;
    # the old canvas-wide punched shadow pass that lived here
    # is gone entirely as of v75 — status lives in the glass
    # now, not under it)
    # STATUS (v75, Boss): done = green glow inside the
    # bottom, same as render_stack; no status shadows.
    import zlib
    _spec_by_label = {s["label"]: s for s in ITEMS}
    for (label, sub, info, x, y, R, is_done, is_ghost, squash) in placed:
        seed = zlib.crc32(label.encode()) % 10000
        col = info["color"]
        if COMPLETE_DAY and is_done:
            col = mix(col, (250, 190, 90), 0.45)
        spec = _spec_by_label.get(label, {})
        is_rating = spec.get("kind") == "rating"
        tier = spec.get("tier", "heart") if is_rating else None
        shape, text_dy = "blob", 0.0
        if is_rating:
            if tier == "box":
                col, shape = BOX_GREEN, "box"
            elif tier == "poop":
                col, shape, text_dy = POOP_BROWN, "poop", R * 0.10
            else:
                col, shape, text_dy = DUSTY_ROSE, "heart", \
                    -R * 0.05
                _heart_glow(img, x, y, R)
        glass_bubble(img, x, y, R, col, seed,
                     done=is_done, ghost=is_ghost, squash=squash,
                     shape=shape)
        if label in CRIT and not is_done:
            tile, tx, ty = _status_glow_tile(
                x, y, R, seed, squash, (240, 70, 48))
            img.alpha_composite(tile, (tx, ty))
        elif is_done:
            tile, tx, ty = _status_glow_tile(
                x, y, R, seed, squash,
                (255, 176, 66) if COMPLETE_DAY
                else (46, 196, 104))
            img.alpha_composite(tile, (tx, ty))
        bubble_text(img, x, y + text_dy,
                    R, label, sub=sub,
                    done=is_done, ghost=is_ghost, squash=squash)
    if COMPLETE_DAY:
        _draw_sparkles(img, SPARKLE_SPOTS, t)
    if weather == "snow":
        _snow_caps(img, placed)
    for name, (cx, cy, csz) in CAPTIONS.items():
        caption(img, cx, cy, name if name != "out" else "out & about",
                size=csz)
    title_block(img, DAY_TITLE, DAY_SUB,
                fmt_time(hour))
    return img

if __name__ == "__main__":
    import sys
    here = os.path.dirname(os.path.abspath(__file__))
    pv = os.path.join(here, "previews")
    if len(sys.argv) > 1 and sys.argv[1] == "wx":
        # weather designs (Boss): the same Tuesday afternoon
        # under three skies, plus a rain clip — weather rides
        # the animated middle layer, behind the glass.
        SS = 1
        for wxn in ("overcast", "rain", "snow"):
            stack = render_stack(14.5, weather=wxn)
            stack_frame(14.5, 3.0, stack=stack).convert("RGB") \
                .save(os.path.join(
                    pv, f"droplets_v33_wx_{wxn}_20261216.png"))
            print("wx still", wxn, flush=True)
        stack = render_stack(14.5, weather="rain")
        fdir = "/tmp/droplets_wxrain"
        os.makedirs(fdir, exist_ok=True)
        for i in range(100):
            stack_frame(14.5, i / 10.0, stack=stack) \
                .convert("RGB").resize((1280, 720), Image.LANCZOS) \
                .save(os.path.join(fdir, f"f{i:03d}.png"))
        print("frames done")
    elif len(sys.argv) > 1 and sys.argv[1] == "threadclip":
        # the full stack in motion at 6:30 PM: static bg + fg,
        # bubbled's two jobs animated between them — underlay
        # discs and thread beads. The beads are drawn from the
        # EXPORTED threads.json, loaded fresh each frame, exactly
        # as the overlay will consume it.
        import json
        SS = 1
        stack = render_stack(18.5)
        placed = _place(18.5)
        export_threads(placed, ITEMS, "/tmp/threads.json")
        stack_frame(18.5, 9.0, stack=stack).convert("RGB").save(
            os.path.join(pv, "droplets_v31_stack_still_20261215.png"))
        fdir = "/tmp/droplets_threads"
        os.makedirs(fdir, exist_ok=True)
        for i in range(120):
            t = i / 10.0
            with open("/tmp/threads.json") as f:
                paths = [dict(frm=p["frm"], to=p["to"],
                              pts=[tuple(q) for q in p["pts"]])
                         for p in json.load(f)["threads"]]
            fr = stack[0].copy()
            fr.alpha_composite(underlay_layer(18.5, t))
            fr.alpha_composite(thread_beads_layer(paths, t))
            fr.alpha_composite(stack[1])
            fr.convert("RGB").resize((1280, 720),
                                     Image.LANCZOS).save(
                os.path.join(fdir, f"f{i:03d}.png"))
            if i % 30 == 0:
                print("thread frame", i, flush=True)
        print("frames done")
    elif len(sys.argv) > 1 and sys.argv[1] == "daystack":
        # the full day on the layered stack: 48 frames, 30-min
        # steps; each frame gets its own stack (sky, sizes, done
        # states all move with the hour) + a drifting underlay.
        SS = 1
        fdir = "/tmp/droplets_daystack"
        os.makedirs(fdir, exist_ok=True)
        for i in range(48):
            h = i * 0.5
            stack = render_stack(h)
            fr = stack_frame(h, i * 8.0, stack=stack) \
                .convert("RGB").resize((1280, 720), Image.LANCZOS)
            fr.save(os.path.join(fdir, f"f{i:03d}.png"))
            if i % 12 == 0:
                print("day frame", fmt_time(h), flush=True)
        print("frames done")
    elif len(sys.argv) > 1 and sys.argv[1] == "clipstack":
        # Boss's layered stack, animated: static bg + static fg,
        # only the underlay moves. FG is rendered ONCE — the
        # per-frame cost is one underlay draw + two composites,
        # which is exactly the production performance story.
        SS = 1
        stack = render_stack(18.5)
        stack[0].convert("RGB").save(
            os.path.join(pv, "droplets_v31_layer_bg_20261215.png"))
        stack[1].save(
            os.path.join(pv, "droplets_v31_layer_fg_20261215.png"))
        stack_frame(18.5, 9.0, stack=stack).convert("RGB").save(
            os.path.join(pv, "droplets_v31_stack_still_20261215.png"))
        fdir = "/tmp/droplets_stack"
        os.makedirs(fdir, exist_ok=True)
        for i in range(120):
            fr = stack_frame(18.5, i / 10.0, stack=stack) \
                .convert("RGB").resize((1280, 720), Image.LANCZOS)
            fr.save(os.path.join(fdir, f"f{i:03d}.png"))
            if i % 30 == 0:
                print("stack frame", i, flush=True)
        print("frames done")
    elif len(sys.argv) > 1 and sys.argv[1] == "clip":
        # animated proof: the underlay drifting under the glass at
        # 6:30 PM. SS=1 for speed; output 1280x720 mp4 via ffmpeg.
        SS = 1
        fdir = "/tmp/droplets_clip"
        os.makedirs(fdir, exist_ok=True)
        for i in range(120):
            fr = render(18.5, t=i / 10.0).convert("RGB") \
                .resize((1280, 720), Image.LANCZOS)
            fr.save(os.path.join(fdir, f"f{i:03d}.png"))
            if i % 20 == 0:
                print("clip frame", i, flush=True)
        print("frames done")
    elif len(sys.argv) > 1 and sys.argv[1] == "dayloop":
        frames = []
        for i in range(48):
            h = i * 0.5
            fr = render(h).convert("RGB").resize((1152, 648),
                                                 Image.LANCZOS)
            frames.append(fr)
            print("frame", fmt_time(h), flush=True)
        out = os.path.join(pv, "droplets_dayloop_20261215.gif")
        frames[0].save(out, save_all=True, append_images=frames[1:],
                       duration=110, loop=0)
        print("wrote", out)
    else:
        for hour, tag in [(12.0, "noon"), (16.67, "sunset")]:
            out = os.path.join(
                pv, f"droplets_v22_pools_{tag}_20261215.png")
            render(hour).convert("RGB").save(out)
            print("wrote", out)
