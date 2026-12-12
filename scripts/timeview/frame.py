"""Sun-arc board — STANDALONE design (Boss, 2026-12-11).

This is a new board in its own right, not a treatment over the
production board. draw_board(when) renders the complete design on
its own canvas:

  * a full-bleed sky whose gradient follows the sun's altitude
    (deep purple night -> dawn glow -> day blue -> sunset ember
    peaking at the horizon -> purple), the glow seated AT the
    horizon line, the ground below it deepened
  * the sun's full 24h path as one smooth curve, edge to edge, its
    span and peak driven by the day's real sunrise / sunset / max
    altitude (sun.py)
  * a horizon line the curve crosses exactly at sunrise and sunset
  * the sun: a glowing dot riding the curve; stars fade in at night
  * light time markers along the curve: 0:00, rising midpoint,
    sunrise, solar noon, falling midpoint, sunset, last midpoint,
    24:00 — with dotted drops under the crossings
  * date (top left) and a big clock (top right), after the watch
    face in Boss's reference

Ink is drawn on its own RGBA layer and composited over the sky:
PIL's ImageDraw writes at ink alpha and would erase what's beneath
it in the same image (the "dark moat" lesson).
"""
import math, os, random
from datetime import datetime
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import sun as sunmod

W, H = 3840, 2160
HORIZON_Y = int(H * 0.53)
PX_PER_DEG = 11.0
NIGHT_AMP_RATIO = 0.6
FONT = os.path.expanduser("~/.local/share/fonts/Nunito.ttf")


def _font(size, weight=600):
    f = ImageFont.truetype(FONT, size)
    try:
        f.set_variation_by_axes([weight])
    except Exception:
        pass
    return f


def altitude_frac(t, sr, ss):
    """Sine model of the sun's day: +1 at solar noon, 0 at sunrise
    and sunset, -1 at solar midnight."""
    if sr <= t <= ss:
        return math.sin(math.pi * (t - sr) / (ss - sr))
    nl = 24.0 - (ss - sr)
    tt = t if t >= ss else t + 24.0
    return -math.sin(math.pi * (tt - ss) / nl)


def curve_y(t, sr, ss, max_alt):
    a = altitude_frac(t, sr, ss)
    amp = max_alt * PX_PER_DEG * (1.0 if a >= 0 else NIGHT_AMP_RATIO)
    return HORIZON_Y - a * amp


def x_of(t):
    return t / 24.0 * W


# Sky keyframes: (altitude_frac, top_rgb, horizon_rgb). Morning and
# evening share the high stops; near/below the horizon they diverge —
# dawn gold-rose vs sunset ember.
_STOPS_AM = [
    (-1.00, (9, 5, 24), (26, 12, 50)),
    (-0.30, (20, 10, 42), (48, 22, 68)),
    (-0.08, (38, 18, 58), (96, 44, 84)),
    (0.00, (66, 36, 82), (255, 138, 76)),
    (0.18, (74, 96, 152), (255, 183, 118)),
    (0.45, (62, 116, 196), (178, 214, 240)),
    (1.00, (58, 124, 214), (196, 228, 250)),
]
_STOPS_PM = [
    (-1.00, (9, 5, 24), (26, 12, 50)),
    (-0.30, (20, 10, 42), (50, 20, 60)),
    (-0.08, (44, 16, 54), (110, 36, 66)),
    (0.00, (74, 28, 66), (255, 94, 52)),
    (0.18, (84, 74, 138), (255, 156, 92)),
    (0.45, (62, 116, 196), (186, 208, 236)),
    (1.00, (58, 124, 214), (196, 228, 250)),
]


def _lerp(c1, c2, f):
    return tuple(int(a + (b - a) * f) for a, b in zip(c1, c2))


def sky_colors(a, evening):
    stops = _STOPS_PM if evening else _STOPS_AM
    if a <= stops[0][0]:
        return stops[0][1], stops[0][2]
    for (a1, t1, b1), (a2, t2, b2) in zip(stops, stops[1:]):
        if a <= a2:
            f = (a - a1) / (a2 - a1)
            return _lerp(t1, t2, f), _lerp(b1, b2, f)
    return stops[-1][1], stops[-1][2]


def _glow_sprite(radius, color, peak_alpha):
    s = radius * 2
    # RGB is the glow color EVERYWHERE (alpha 0 in the field): PIL
    # blurs channels independently, so a transparent (0,0,0,0) field
    # would drag the disc's RGB toward black and the "glow" would
    # composite as a dark halo on a bright sky.
    sp = Image.new("RGBA", (s, s), color + (0,))
    d = ImageDraw.Draw(sp)
    d.ellipse([s * 0.30, s * 0.30, s * 0.70, s * 0.70],
              fill=color + (peak_alpha,))
    return sp.filter(ImageFilter.GaussianBlur(radius * 0.28))


def _sky_image(top, horizon_rgb, a_now, sr, ss, now):
    """Full-bleed sky: top color at the zenith blending to the
    horizon color AT the horizon line, then deepening below it.
    Stars fade in as the sun sinks; glow pools sit at the crossings."""
    col = Image.new("RGB", (1, H))
    for y in range(H):
        if y <= HORIZON_Y:
            c = _lerp(top, horizon_rgb, (y / HORIZON_Y) ** 0.92)
        else:
            # The ground keeps the horizon's hue, deepened — colour
            # fills the whole board, no black bottom (Boss,
            # 2026-12-11, reversing the fade-to-black).
            f = (y - HORIZON_Y) / (H - HORIZON_Y)
            ground = tuple(int(v * 0.34) for v in horizon_rgb)
            c = _lerp(horizon_rgb, ground, f ** 0.85)
        col.putpixel((0, y), c)
    sky = col.resize((W, H)).convert("RGBA")

    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    if a_now < 0.05:  # stars
        strength = min(1.0, (0.05 - a_now) / 0.45)
        rng = random.Random(20261211)
        for _ in range(300):
            x = rng.uniform(0, W)
            y = rng.uniform(0, HORIZON_Y * 0.96) ** 1.15 / \
                (HORIZON_Y * 0.96) ** 0.15
            r = rng.choice((1.6, 1.6, 2.4, 3.2))
            a = int(rng.uniform(50, 190) * strength)
            d.ellipse([x - r, y - r, x + r, y + r],
                      fill=(225, 230, 255, a))
    for tc in (sr, ss):  # horizon glow pools at the crossings
        near = max(0.0, 1.0 - abs(now - tc) / 2.5)
        pool = _glow_sprite(430, horizon_rgb, int(26 + 165 * near))
        ov.alpha_composite(pool, (int(x_of(tc)) - 430, HORIZON_Y - 430))
    sky.alpha_composite(ov)
    return sky


def _big_sun(img, now, sr, ss, sun_mul=1.0, rad_mul=1.0):
    """The large diffuse sun (Boss, 2026-12-11): a huge soft disc
    arcing edge to edge over the day — fades in at sunrise on the
    left, lifts and brightens into daytime, floats top-centre at
    midday, arcs down to the right and fades out with sunset. Gone
    all night. Pure atmosphere: the small dot on the arc remains
    the precise time marker."""
    if now <= sr or now >= ss:
        return
    p = (now - sr) / (ss - sr)              # 0 sunrise → 1 sunset
    arc = math.sin(math.pi * p)             # 0 → 1 → 0 over the day
    cx = (-0.12 + 1.24 * p) * W
    cy = HORIZON_Y - arc * (HORIZON_Y - int(H * 0.14))
    radius = int(W * 0.38 * rad_mul)
    # brightness: brightens as it climbs; hard fades at both ends
    edge = min(1.0, min(p, 1.0 - p) / 0.09)
    strength = (0.30 + 0.70 * arc) * edge * sun_mul
    if strength <= 0.01:
        return
    # colour: ember near the horizon, warm white at height
    col = _lerp((255, 148, 72), (255, 243, 212), arc)
    # radial profile on a small tile, scaled up huge = diffuse.
    # Two parts: a broad wash + a hotter core, so the sun has a
    # findable body inside its glow (the first cut was all wash
    # and read as nothing).
    S = 256

    def _sprite(rad, power, colr, alpha):
        t = Image.new("L", (S, S), 0)
        px = t.load()
        for yy in range(S):
            for xx in range(S):
                r = ((xx - S / 2) ** 2 + (yy - S / 2) ** 2) ** 0.5 \
                    / (S / 2)
                if r < 1.0:
                    px[xx, yy] = int(255 * (1 - r) ** power)
        t = t.resize((rad * 2, rad * 2), Image.BICUBIC)
        return Image.merge("RGBA", (
            Image.new("L", t.size, colr[0]),
            Image.new("L", t.size, colr[1]),
            Image.new("L", t.size, colr[2]),
            t.point(lambda a: int(a * alpha * strength))))

    img.alpha_composite(_sprite(radius, 1.5, col, 0.80),
                        (int(cx - radius), int(cy - radius)))
    core_r = int(radius * 0.36)
    core_col = _lerp(col, (255, 252, 236), 0.55)
    img.alpha_composite(_sprite(core_r, 1.1, core_col, 0.60),
                        (int(cx - core_r), int(cy - core_r)))


def draw_board(when: datetime, blocks=None, wx=None):
    sr_d, ss_d, noon_d, max_alt = sunmod.sun_times(when.date())
    sr, ss, noon = (sunmod.hours(sr_d), sunmod.hours(ss_d),
                    sunmod.hours(noon_d))
    now = sunmod.hours(when)
    a_now = altitude_frac(now, sr, ss)
    evening = now > noon
    top, horizon_rgb = sky_colors(a_now, evening)
    import weather as wxmod
    cond = wxmod.CONDITIONS[wx or "clear"]
    if wx:
        top = wxmod.greyify(top, cond["grey"], cond["bright"])
        horizon_rgb = wxmod.greyify(horizon_rgb, cond["grey"],
                                    cond["bright"])

    out = _sky_image(top, horizon_rgb, a_now, sr, ss, now)
    _big_sun(out, now, sr, ss, sun_mul=cond["sun"],
             rad_mul=cond["sun_rad"])
    if wx:
        wxmod.draw_clouds(out, when, cond, W, H)
        if cond["bolt"] and wxmod.flash_at(when):
            wxmod.draw_lightning(out, when, W, H, HORIZON_Y)
    ink = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ink)

    # --- horizon line ------------------------------------------------
    d.line([(0, HORIZON_Y), (W, HORIZON_Y)],
           fill=(255, 240, 210, 120), width=3)
    d.line([(0, HORIZON_Y + 4), (W, HORIZON_Y + 4)],
           fill=(255, 240, 210, 40), width=2)
    for tc in (sr, ss):  # dotted drops under the crossings
        x = int(x_of(tc))
        for y in range(HORIZON_Y + 26, HORIZON_Y + 150, 26):
            d.ellipse([x - 3, y, x + 3, y + 6], fill=(255, 240, 210, 130))

    # --- glass-box layout + pointer line ------------------------------
    # The pointer is drawn now, into the ink, BEFORE the arc: the
    # ribbon and the sun will paint over its tip (see glass.pointer).
    lay = None
    if blocks:
        import glass
        lay = glass.layout(when, blocks, sr, ss, noon, max_alt)
        glass.pointer(ink, lay, sr, ss, max_alt)
        d = ImageDraw.Draw(ink)

    # --- the arc -------------------------------------------------------
    pts = [(x_of(t / 50.0), curve_y(t / 50.0, sr, ss, max_alt))
           for t in range(0, 24 * 50 + 1)]
    split = int(now * 50)
    line_rgb = _lerp(horizon_rgb, (255, 255, 255), 0.35)
    if a_now > 0.3:
        # Daytime: the pale line nearly matches the pale sky, so give
        # the ribbon a bluer body of its own (Boss, 2026-12-11: the
        # shadow was doing all the visual work).
        line_rgb = _lerp(line_rgb, (88, 148, 222),
                         (a_now - 0.3) / 0.7 * 0.5)
    # drop shadow: the full line drawn dark, offset down, blurred —
    # on its own layer under the bright strokes. Its strength follows
    # the sky: full at night and at the horizon crossings, much
    # softer in bright day, where it overpowered the line itself.
    day_f = min(1.0, max(0.0, (a_now - 0.1) / 0.4))
    shadow_a = int(150 - 100 * day_f)
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ds = ImageDraw.Draw(shadow)
    ds.line([(x, y + 9) for x, y in pts], fill=(8, 5, 20, shadow_a),
            width=22, joint="curve")
    ink.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(9)))
    d = ImageDraw.Draw(ink)
    for seg, alpha_mul in ((pts[:split + 1], 1.0), (pts[split:], 0.42)):
        if len(seg) < 2:
            continue
        for width, base_a in ((24, 60), (11, 135), (5, 235)):
            d.line(seg, fill=line_rgb + (int(base_a * alpha_mul),),
                   width=width, joint="curve")

    # --- timed events on the arc (dots + span rails) ---------------------
    if blocks:
        import glass
        d = glass.event_marks(d, ink, blocks, lay["block"], now,
                              sr, ss, max_alt)

    # --- sun -----------------------------------------------------------
    sx, sy = x_of(now), curve_y(now, sr, ss, max_alt)
    if a_now >= -0.05:
        glow = _glow_sprite(320, horizon_rgb, 200)
        ink.alpha_composite(glow, (int(sx) - 320, int(sy) - 320))
        d = ImageDraw.Draw(ink)
    core = (255, 246, 224) if a_now >= 0 else (206, 208, 238)
    d.ellipse([sx - 19, sy - 19, sx + 19, sy + 19], fill=core + (255,))
    d.ellipse([sx - 30, sy - 30, sx + 30, sy + 30],
              outline=(255, 255, 255, 130), width=3)

    # --- time markers along the arc -------------------------------------
    marks = [(0.0, "0:00"), (sr / 2.0, None), (sr, None),
             ((sr + noon) / 2.0, None), (noon, None),
             ((noon + ss) / 2.0, None), (ss, None),
             ((ss + 24.0) / 2.0, None), (24.0, "24:00")]
    if blocks:
        # an appointment dot replaces any standard marker within
        # 45 minutes of it — two labels on one spot is mush
        appt_ts = [b["start"] for b in blocks]
        marks = [m for m in marks
                 if all(abs(m[0] - a) >= 0.75 for a in appt_ts)]
    f = _font(38, 600)
    for t, label in marks:
        if label is None:
            label = sunmod.fmt_time(t)
        mx, my = x_of(t), curve_y(t, sr, ss, max_alt)
        d.ellipse([mx - 9, my - 9, mx + 9, my + 9], fill=(16, 12, 28, 200))
        d.ellipse([mx - 5, my - 5, mx + 5, my + 5],
                  fill=(255, 250, 235, 235))
        tw = d.textlength(label, font=f)
        tx = min(max(mx - tw / 2, 24), W - tw - 24)
        ty = my + 30 if altitude_frac(t, sr, ss) >= 0 else my - 80
        d.text((tx + 2, ty + 2), label, font=f, fill=(8, 6, 18, 170))
        d.text((tx, ty), label, font=f, fill=(255, 252, 240, 215))

    # --- date + big clock (after Boss's watch-face reference) ------------
    ink_rgb = (255, 252, 244)
    date_s = when.strftime("%A").upper() + "  ·  " + \
        when.strftime("%B").upper() + " " + str(when.day)
    fd = _font(62, 600)
    d.text((112, 88), date_s, font=fd, fill=ink_rgb + (205,))
    hh = when.hour % 12 or 12
    clock = f"{hh}:{when.minute:02d}"
    ap = "AM" if when.hour < 12 else "PM"
    fc = _font(330, 700)
    fa = _font(96, 600)
    tw = d.textlength(clock, font=fc)
    taw = d.textlength(" " + ap, font=fa)
    x0 = W - 112 - tw - taw
    d.text((x0 + 4, 66), clock, font=fc, fill=(10, 6, 20, 130))
    d.text((x0, 62), clock, font=fc, fill=ink_rgb + (238,))
    d.text((x0 + tw, 62 + 330 - 96 - 18), " " + ap, font=fa,
           fill=ink_rgb + (205,))

    out.alpha_composite(ink)
    if blocks:
        import glass
        out = glass.info_box(out, lay)
    if wx and (cond["rain"] or cond["snow"]):
        wxmod.draw_precip(out, when, cond, W, H)
    return out.convert("RGB")
