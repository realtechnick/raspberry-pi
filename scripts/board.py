#!/usr/bin/env python3
"""musepi main board — design mock renderer (iteration 2).

3840x2160 design canvas (LG 4K landscape). Japandi cottage-core with
skeuomorphic touches (soft shadows, glossy sheen, stitched borders,
plaques and pills) and a hint of Frutiger Aero (airy discs, dew bubbles).
Iteration-2 fixes: clock auto-fits inside a bordered plaque (the PM was
clipped in v1), all data text auto-fits or right-aligns (weather hi/lo
and the dinner serves line overflowed in v1).
Content is MOCK (Fri Nov 27 Thanksgiving) except live clock, weather
(Open-Meteo, keyless, quiet fallback) and the vitals footer.
Lives on the Pi as ~/board/board.py; this is the repo copy.
"""
import glob, json, math, os, random, subprocess, sys, time, urllib.request
from datetime import datetime

W, H = 3840, 2160
HOME = os.path.expanduser("~")
OUT = os.path.join(HOME, "board", "board.png")

# Night filter (Boss, 2026-11-29): the LG panel skews cool even
# at its warmest setting, so the board warms itself. The
# compositor route failed -- wlsunset's gamma control is
# rejected by the vc4 KMS driver ("gamma control failed") -- so
# the tint lives here in the renderer: a multiplicative
# channel scale on the finished frame, cut deeper than a true
# 3300K because this panel's native white point leans very
# cool and cancels a share of it (Boss, 2026-11-29: preview
# screenshots read far more amber than the panel itself).
# Multiplicative means
# black stays black; nothing is lifted. ~/board/tint_override
# containing "off" disables it.
TINT_FACTORS = (1.0, 0.68, 0.44)
# Day factor (Boss, 2026-12-01): the full night cut was being
# applied around the clock, ambering the daytime board. The
# light theme now gets only a whisper of warmth -- the panel
# still leans cool, so not quite zero.
TINT_DAY = (1.0, 0.94, 0.86)


def tint_factors(theme="dark"):
    """The per-channel multipliers night_tint applies — also used
    to pre-tint decorations drawn over an already-tinted frame."""
    try:
        with open(os.path.join(HOME, "board", "tint_override")) as f:
            if f.read().strip() == "off":
                return (1.0, 1.0, 1.0)
    except Exception:
        pass
    return TINT_DAY if theme == "light" else TINT_FACTORS


def tint_rgb(rgb, theme="dark"):
    f = tint_factors(theme)
    return tuple(min(255, int(c * f[i])) for i, c in enumerate(rgb))


def night_tint(img, theme="dark"):
    try:
        with open(os.path.join(HOME, "board", "tint_override")) as f:
            if f.read().strip() == "off":
                return img
    except Exception:
        pass
    lut = []
    for fct in tint_factors(theme):
        lut += [min(255, int(i * fct)) for i in range(256)]
    return img.convert("RGB").point(lut)


BULB_COLS = [(226, 60, 52), (246, 196, 92), (96, 204, 116),
             (255, 222, 160)]
STRIP_H = 280
STRIP_OUT = os.path.join(HOME, "board", "strip_base.png")
THEME_NOW = os.path.join(HOME, "board", "theme_now")


def draw_strands(img, theme="dark", phase=0):
    """The christmas string lights, drawn over a FINISHED (already
    tinted) frame or strip: wire, glow, bulbs, with every color
    pre-tinted by the theme's factors — pixel-equivalent to
    drawing before the tint, since per-channel scaling commutes
    with alpha compositing. Bulb k wears BULB_COLS[(k + phase) % 4],
    so stepping phase rotates the colors along the strand. Only
    touches the top STRIP_H rows. NOTE (2026-12-05): this is now
    the reference implementation only — the live strands are
    drawn by lightsd (snow/lightsd.c), a cairo port of this
    function; render() no longer calls it. Keep the two in sync
    if the art ever changes."""
    from PIL import Image, ImageDraw, ImageFilter
    wire = tint_rgb((22, 42, 26), theme)
    cols = [tint_rgb(c, theme) for c in BULB_COLS]
    sock = tint_rgb((40, 40, 40), theme)
    shine = tint_rgb((255, 255, 255), theme)
    glow = Image.new("RGBA", (W, STRIP_H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    d = ImageDraw.Draw(img, "RGBA")

    def strand(x0, x1, ytop, sag, ph, bulbs_only=False):
        pts = []
        for i in range(81):
            t = i / 80
            pts.append((x0 + (x1 - x0) * t,
                        ytop + sag * 4 * t * (1 - t)))
        if not bulbs_only:
            d.line(pts, fill=wire, width=5)
        n = int((x1 - x0) // 150)
        for k in range(1, n):
            t = k / n
            x = x0 + (x1 - x0) * t
            y = ytop + sag * 4 * t * (1 - t)
            col = cols[(k + ph) % 4]
            if not bulbs_only:
                gd.ellipse([x - 48, y - 4, x + 48, y + 92],
                           fill=col + (120,))
            else:
                d.line([x, y, x, y + 16], fill=wire, width=5)
                d.ellipse([x - 7, y + 12, x + 7, y + 24], fill=sock)
                d.ellipse([x - 17, y + 24, x + 17, y + 64],
                          fill=col + (255,))
                d.ellipse([x - 6, y + 30, x + 2, y + 42],
                          fill=shine + (170,))

    strand(-30, W / 2 + 20, -6, 118, phase)
    strand(W / 2 - 20, W + 30, -6, 118, phase + 2)
    g = glow.filter(ImageFilter.GaussianBlur(16))
    img.paste(g, (0, 0), g)
    strand(-30, W / 2 + 20, -6, 118, phase, bulbs_only=True)
    strand(W / 2 - 20, W + 30, -6, 118, phase + 2, bulbs_only=True)
XDG_DIRS = ["/run/user/1000", "/tmp/gui-xdg"]

PAPER = (243, 238, 228)
PANEL_T = (239, 232, 215)
PANEL_B = (229, 220, 196)
PANEL_DEEP = (226, 217, 193)
SAGE_T = (143, 163, 127)
SAGE_B = (112, 131, 95)
SAGE = (143, 163, 130)
SAGE_DEEP = (107, 114, 80)
OLIVE = (84, 92, 64)
INK = (62, 66, 52)
SOFT = (112, 114, 94)
LINE = (198, 188, 162)
CREAM = (250, 247, 240)
CRIMSON = (178, 34, 38)
GOLDX = (198, 138, 44)
SEASON = None

# Theme palettes — render() loads one into the module globals.
# Dark = Japandi after sundown: warm charcoal ground, moss panels,
# luminous sage accents, cream ink.
PALETTES = {
    "light": dict(
        PAPER=(243, 238, 228), PANEL_T=(239, 232, 215),
        PANEL_B=(229, 220, 196), PANEL_DEEP=(226, 217, 193),
        SAGE_T=(143, 163, 127), SAGE_B=(112, 131, 95),
        SAGE=(143, 163, 130), SAGE_DEEP=(107, 114, 80),
        OLIVE=(84, 92, 64), INK=(62, 66, 52), SOFT=(112, 114, 94),
        LINE=(198, 188, 162), SHADOWC=(118, 106, 76, 120),
        PILL_HL=(216, 206, 178), HL_B=(208, 198, 168),
        DISC1=(168, 190, 150), DISC2=(190, 198, 160)),
    "dark": dict(
        PAPER=(36, 38, 32), PANEL_T=(57, 59, 48),
        PANEL_B=(45, 47, 38), PANEL_DEEP=(67, 69, 56),
        SAGE_T=(85, 102, 69), SAGE_B=(60, 75, 48),
        SAGE=(150, 172, 128), SAGE_DEEP=(172, 196, 150),
        OLIVE=(186, 204, 164), INK=(233, 229, 213),
        SOFT=(196, 194, 172), LINE=(96, 98, 80),
        SHADOWC=(8, 8, 6, 140), PILL_HL=(88, 90, 72),
        HL_B=(75, 77, 61), DISC1=(92, 112, 76), DISC2=(82, 98, 68)),
}

# Season packs — a pack swaps the whole palette pair (day + night)
# and switches on its decoration layer in render(). Selected by the
# --season flag or ~/board/season_override (see BOARD_MANUAL). New
# packs slot in here; render() only knows the pack's name.
SEASON_PALETTES = {
    "christmas": {
        "light": dict(
            PAPER=(250, 245, 232), PANEL_T=(252, 248, 238),
            PANEL_B=(244, 236, 216), PANEL_DEEP=(238, 228, 200),
            SAGE_T=(46, 96, 54), SAGE_B=(28, 70, 36),
            SAGE=(40, 92, 48), SAGE_DEEP=(24, 64, 32),
            OLIVE=(30, 74, 38), INK=(52, 44, 34), SOFT=(116, 102, 80),
            LINE=(206, 192, 158), SHADOWC=(118, 106, 76, 120),
            PILL_HL=(240, 226, 190), HL_B=(232, 214, 168),
            DISC1=(170, 200, 160), DISC2=(196, 210, 170),
            CRIMSON=(178, 34, 38), GOLDX=(198, 138, 44)),
        "dark": dict(
            PAPER=(14, 28, 22), PANEL_T=(30, 54, 40),
            PANEL_B=(22, 42, 30), PANEL_DEEP=(40, 68, 50),
            SAGE_T=(24, 62, 38), SAGE_B=(14, 44, 26),
            SAGE=(140, 190, 130), SAGE_DEEP=(170, 214, 150),
            OLIVE=(170, 210, 160), INK=(238, 233, 216),
            SOFT=(198, 196, 174), LINE=(70, 96, 76),
            SHADOWC=(4, 6, 4, 150), PILL_HL=(52, 84, 58),
            HL_B=(42, 70, 48), DISC1=(36, 66, 46), DISC2=(30, 56, 40),
            CRIMSON=(216, 72, 62), GOLDX=(240, 205, 150)),
    },
}


# Type scale — every text element on the board takes one of these
# sizes, and one of two weights (bold for titles, regular for body),
# so the whole page reads as one system instead of a pile of sizes.
T_H1 = 84      # panel headlines
T_H2 = 60      # panel headers
T_TITLE = 58   # row titles, menu items
T_BODY = 50    # body lines, notes, strips
T_SMALL = 40   # kickers and labels
T_MICRO = 32   # footer


def theme_for(wx, now=None):
    """auto theme: dark between sunset and sunrise (Open-Meteo daily
    sun times ride along with the weather fetch); hour fallback."""
    now = now or datetime.now()
    if wx and len(wx) > 5 and wx[4] and wx[5]:
        return "dark" if (now >= wx[4] or now < wx[5]) else "light"
    return "dark" if (now.hour >= 17 or now.hour < 7) else "light"


def find_font(*keys):
    roots = [os.path.expanduser("~/.local/share/fonts"),
             "/usr/share/fonts"]
    files = []
    for root in roots:
        files += glob.glob(root + "/**/*.ttf", recursive=True) + \
            glob.glob(root + "/**/*.otf", recursive=True)
    for keyset in keys:
        for f in files:
            name = os.path.basename(f).lower()
            if all(k in name for k in keyset):
                return f
    return files[0] if files else None


WEIGHTS = {"thin": 200, "normal": 400, "bold": 700, "black": 900}


def font(size, rounded=False, bold=True, weight=None, display=False):
    from PIL import ImageFont
    # Nunito everywhere (Boss, 2026-11-28): one variable font, weight
    # chosen by name or number — thin 200 / normal 400 / bold 700 /
    # black 900. The rounded/display params are legacy hints from the
    # Liberation/Fredoka era and no longer select a different family.
    if display and globals().get("SEASON") == "christmas":
        dp = os.path.expanduser(
            "~/.local/share/fonts/MountainsOfChristmas-%d.ttf"
            % (700 if bold else 400))
        try:
            return ImageFont.truetype(dp, size)
        except Exception:
            pass
    if weight is None:
        weight = 700 if bold else 400
    if isinstance(weight, str):
        weight = WEIGHTS[weight]
    path = find_font(("nunito",), ("liberationsans", "bold"),
                     ("dejavusans", "bold"))
    f = ImageFont.truetype(path, size)
    if path and "nunito" in os.path.basename(path).lower():
        try:
            f.set_variation_by_axes([weight])
        except Exception:
            pass
    return f


def weather():
    """Open-Meteo for Wyoming, PA — no key. (tempF, label, hi, lo,
    sunset, sunrise) or None. Cached 10 min so the board daemon's
    30-second re-renders don't hammer the API."""
    cache = os.path.join(HOME, "board", "wx_cache.json")
    try:
        if time.time() - os.path.getmtime(cache) < 600:
            t, label, hi, lo, ss, sr, code, wind = \
                json.load(open(cache))
            parse = lambda s: datetime.fromisoformat(s) if s else None
            return t, label, hi, lo, parse(ss), parse(sr), code, wind
    except Exception:
        pass
    try:
        url = ("https://api.open-meteo.com/v1/forecast?latitude=41.3122"
               "&longitude=-75.8366&current=temperature_2m,weather_code,"
               "wind_speed_10m"
               "&daily=temperature_2m_max,temperature_2m_min,sunrise,sunset"
               "&temperature_unit=fahrenheit&wind_speed_unit=mph"
               "&timezone=America%2FNew_York")
        with urllib.request.urlopen(url, timeout=4) as r:
            j = json.load(r)
        codes = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy",
                 3: "Overcast", 45: "Fog", 48: "Fog", 51: "Drizzle",
                 53: "Drizzle", 55: "Drizzle", 61: "Rain", 63: "Rain",
                 65: "Rain", 71: "Snow", 73: "Snow", 75: "Snow",
                 80: "Showers", 81: "Showers", 82: "Showers",
                 95: "Thunderstorm"}
        cur = j["current"]
        try:
            sunset = datetime.fromisoformat(j["daily"]["sunset"][0])
            sunrise = datetime.fromisoformat(j["daily"]["sunrise"][0])
        except Exception:
            sunset = sunrise = None
        out = (round(cur["temperature_2m"]),
               codes.get(cur["weather_code"], ""),
               round(j["daily"]["temperature_2m_max"][0]),
               round(j["daily"]["temperature_2m_min"][0]),
               sunset, sunrise,
               cur["weather_code"], round(cur["wind_speed_10m"]))
        try:
            os.makedirs(os.path.dirname(cache), exist_ok=True)
            json.dump([out[0], out[1], out[2], out[3],
                       sunset.isoformat() if sunset else None,
                       sunrise.isoformat() if sunrise else None,
                       out[6], out[7]],
                      open(cache, "w"))
        except Exception:
            pass
        return out
    except Exception:
        return None


def day_outline():
    """The day's editorial content, filled in at
    ~/board/day_outline.json; None when the file is missing or
    malformed (the built-in day in code is then used).

    The second Maddy-facing seam, after recipe.json: a day is DATA,
    not code. Fields, each optional: title; schedule[] ({time, label,
    sub} -- empty time = an anytime row); dayparts {morning, midday,
    afternoon, evening, winddown} each {headline, lines[], next_up};
    dinner {dish, menu[], strip, serves}. Filling them in takes no
    code change, no GitHub push, and no approval."""
    try:
        p = os.path.join(os.path.expanduser("~"), "board",
                         "day_outline.json")
        with open(p) as f:
            return json.load(f)
    except Exception:
        return None


def now_block(hour):
    base = _builtin_now_block(hour)
    o = day_outline()
    if not o:
        return base
    if 5 <= hour < 10:
        key = "morning"
    elif 10 <= hour < 14:
        key = "midday"
    elif 14 <= hour < 18:
        key = "afternoon"
    elif 18 <= hour < 21:
        key = "evening"
    else:
        key = "winddown"
    dp = (o.get("dayparts") or {}).get(key)
    if not dp:
        return base
    return (base[0], dp.get("headline", base[1]),
            dp.get("lines", base[2]), dp.get("next_up", base[3]))


PLACE_BG = (52, 84, 96)


def day_schedule():
    o = day_outline()
    rows = (o or {}).get("schedule")
    if not rows:
        return [(t, l, s, "", False) for t, l, s in SCHEDULE]
    out = []
    for r in rows:
        if isinstance(r, dict):
            out.append((r.get("time", ""), r.get("label", ""),
                        r.get("sub", ""), r.get("place", ""),
                        bool(r.get("done"))))
        else:
            t = tuple(r)
            out.append((t + ("",) * 4)[:4] + (False,))
    return out


def day_title():
    o = day_outline()
    return (o or {}).get("title") or "Saturday \u2014 Leftovers & recovery"


def current_hl(rows, now):
    """Index of the schedule row the highlight sits on: the most
    recent timed slot that has started, or the first timed slot
    before anything has started; -1 when no row is timed. Untimed
    rows never light, and an unparseable time (e.g. the literal
    "ANYTIME" in the time field) counts as untimed - it must never
    kill the render (2026-12-06 freeze).

    Exception (2026-12-11, Maddy's board update): a schedule row in
    day_outline.json carrying "current": true (and not done) takes
    the highlight outright, timed or not -- that is how an ANYTIME
    task is named the current task. Row order in the outline matches
    `rows`, so the raw index carries over."""
    try:
        for i, r in enumerate((day_outline() or {}).get("schedule")
                              or []):
            if i >= len(rows):
                break
            if isinstance(r, dict) and r.get("current") \
                    and not r.get("done"):
                return i
    except Exception:
        pass
    now_min = now.hour * 60 + now.minute
    hl = -1
    first_timed = -1
    for i, (t, _t2, _n2, _p2, _d2) in enumerate(rows):
        if not t:
            continue
        try:
            hh, mm = t.replace(" AM", "").replace(" PM", "").split(":")
            mins = (int(hh) % 12) * 60 + int(mm) \
                + (720 if t.endswith("PM") else 0)
        except ValueError:
            continue
        if first_timed < 0:
            first_timed = i
        if now_min >= mins:
            hl = i
    if hl < 0:
        hl = first_timed
    return hl


BUILTIN_DINNER = {
    "dish": "Leftovers, plated",
    "menu": ["Turkey & gravy, reheated", "Mashed potatoes, encore",
             "Broccoli, fresh-steamed"],
    "strip": "Reheat 5:45 \u00b7 plate 6:00 \u00b7 zero heroics",
    "serves": "Serves about 6:00 PM \u2014 the no-cooking edition",
}


def day_dinner():
    d = dict(BUILTIN_DINNER)
    od = (day_outline() or {}).get("dinner") or {}
    for k in d:
        if od.get(k):
            d[k] = od[k]
    return d


SCHEDULE = [
    ("10:15 AM", "Morning briefing", "The day, pulled together"),
    ("12:00 PM", "Leftover lunch", "The fridge is full; graze freely"),
    ("2:00 PM", "Midday briefing", "Check the morning's threads"),
    ("4:00 PM", "Fresh air reset", "A short walk, if the day allows"),
    ("6:00 PM", "Leftovers, plated", "Turkey & the works, encore"),
    ("8:00 PM", "Zelda: Ocarina of Time", "Co-op run with Kelsie, 25 hrs in"),
    ("", "eBay re-listings", "Weekend list, whenever it fits"),
    ("", "Board updates", "Today's contents, refreshed"),
]


def _builtin_now_block(hour):
    if 5 <= hour < 10:
        return ("MORNING", "A slow Saturday",
                ["Recovery rules: water first, food second.",
                 "Briefing at 10:15 pulls the day together.",
                 "The fridge is full — lunch needs no plan.",
                 "Nowhere to be. That's the point."],
                "12:00 PM — Leftover lunch")
    if 10 <= hour < 14:
        return ("MIDDAY", "Leftovers & lounging",
                ["Friday was the feast; today is the echo.",
                 "Midday briefing at 2:00, threads tied.",
                 "A walk at 4:00 if the day allows.",
                 "Pie counts as a food group today."],
                "2:00 PM — Midday briefing")
    if 14 <= hour < 18:
        return ("AFTERNOON", "The quiet after",
                ["Dinner is already cooked — it's in the fridge.",
                 "Reheat at 6:00; the recipe card has the steps.",
                 "Fresh broccoli is tonight's one cooked thing.",
                 "Evening: Hyrule, if the legs hold."],
                "6:00 PM — Leftovers, plated")
    if 18 <= hour < 21:
        return ("EVENING", "Encore plates & Hyrule",
                ["Leftovers, plated — zero cooking heroics.",
                 "Then Zelda with Kelsie at 8:00, 25 hours in.",
                 "Mom's visit: survived, fed, wined.",
                 "Hydrate. That is the whole assignment."],
                "8:00 PM — Zelda: Ocarina of Time")
    return ("EVENING", "Wind-down mode",
            ["The feast is behind us; the fridge remembers.",
             "Leftovers keep through the weekend.",
             "Tomorrow: eBay re-listings, maybe.",
             "Rest is the whole agenda now."],
            "10:15 AM — Morning briefing, tomorrow")

def vitals():
    try:
        mem = {}
        for line in open("/proc/meminfo"):
            k, v = line.split(":")
            mem[k] = int(v.split()[0])
        avail = mem["MemAvailable"] // 1024
    except Exception:
        avail = None
    try:
        temp = int(open("/sys/class/thermal/thermal_zone0/temp").read()) / 1000
    except Exception:
        temp = None
    return avail, temp


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def art_kind(code):
    """Open-Meteo weather code -> conditions-art kind."""
    if code == 0:
        return "clear"
    if code == 1:
        return "mostly_clear"
    if code == 2:
        return "partly"
    if code == 3:
        return "overcast"
    if code in (45, 48):
        return "fog"
    if code in (51, 53, 55):
        return "drizzle"
    if code in (61, 63, 65, 66, 67, 80, 81, 82):
        return "rain"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow"
    if code in (95, 96, 99):
        return "storm"
    return "overcast"


def conditions_art(img, over, cx, cy, kind, night, windy=False):
    """Pictogram for the weather panel, drawn on a transparent tile and
    pasted at (cx, cy). Palette-relative (clouds mix PANEL_DEEP/CREAM),
    so it sits right in both themes. night swaps sun for a crescent
    moon; windy adds swirl strokes."""
    from PIL import Image, ImageDraw
    SUN = (243, 203, 96)
    SUN_IN = (255, 226, 140)
    MOON = (240, 235, 205)
    CLOUD = lerp(PANEL_DEEP, CREAM, 0.38)
    CLOUD_D = lerp(PANEL_DEEP, CREAM, 0.10)
    DROP = (126, 168, 208)
    FLAKE = (245, 248, 250)
    BOLT = (246, 208, 84)
    if sum(PANEL_DEEP) / 3 > 150:
        # Light panel: the pale set above is authored for the
        # dark board and vanishes on cream (cloud lands within
        # a few points of the panel color itself). Deepen every
        # glyph color to carry on a light ground. (Boss,
        # 2026-12-06: weather glyphs barely visible by day.)
        SUN = (224, 150, 40)
        SUN_IN = (248, 190, 80)
        MOON = (140, 138, 118)
        CLOUD = (130, 142, 155)
        CLOUD_D = (103, 116, 131)
        DROP = (70, 120, 180)
        FLAKE = (110, 140, 175)
        BOLT = (228, 158, 28)
    tile = Image.new("RGBA", (480, 260), (0, 0, 0, 0))
    t = ImageDraw.Draw(tile)
    X, Y = 240, 104

    def cloud(dx, dy, fill, s=1.0):
        t.ellipse([X + dx - 104 * s, Y + dy - 2 * s,
                   X + dx - 10 * s, Y + dy + 62 * s], fill=fill + (255,))
        t.ellipse([X + dx - 52 * s, Y + dy - 44 * s,
                   X + dx + 52 * s, Y + dy + 60 * s], fill=fill + (255,))
        t.ellipse([X + dx + 8 * s, Y + dy - 8 * s,
                   X + dx + 104 * s, Y + dy + 58 * s], fill=fill + (255,))
        # int box: Pillow 10.2 rounded_rectangle rejects float coords
        t.rounded_rectangle([int(X + dx - 104 * s), int(Y + dy + 16 * s),
                             int(X + dx + 104 * s), int(Y + dy + 58 * s)],
                            radius=int(20 * s), fill=fill + (255,))

    def sun(dx, dy, r=54):
        for a in range(0, 360, 45):
            ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
            t.line([X + dx + ca * (r + 12), Y + dy + sa * (r + 12),
                    X + dx + ca * (r + 34), Y + dy + sa * (r + 34)],
                   fill=SUN + (255,), width=11)
        t.ellipse([X + dx - r, Y + dy - r, X + dx + r, Y + dy + r],
                  fill=SUN + (255,))
        t.ellipse([X + dx - r * 0.68, Y + dy - r * 0.68,
                   X + dx + r * 0.68, Y + dy + r * 0.68],
                  fill=SUN_IN + (255,))

    def moon(dx, dy, r=52):
        t.ellipse([X + dx - r, Y + dy - r, X + dx + r, Y + dy + r],
                  fill=MOON + (255,))
        alpha = tile.getchannel("A")
        ad = ImageDraw.Draw(alpha)
        ad.ellipse([X + dx - r * 0.28, Y + dy - r * 1.18,
                    X + dx + r * 1.35, Y + dy + r * 0.75], fill=0)
        tile.putalpha(alpha)
        for sx, sy, sr in [(-88, -52, 5), (-64, 20, 4), (88, -66, 4)]:
            t.ellipse([X + dx + sx - sr, Y + dy + sy - sr,
                       X + dx + sx + sr, Y + dy + sy + sr],
                      fill=MOON + (255,))

    def drops(n, length, spread=150):
        for i in range(n):
            x = X - spread / 2 + spread * (i + 0.5) / n
            t.line([x, Y + 72, x - 6, Y + 72 + length],
                   fill=DROP + (255,), width=8)

    def flakes():
        for i in range(5):
            x = X - 70 + i * 35
            y = Y + 86 + (i % 2) * 22
            for a in (0, 60, 120):
                ca = math.cos(math.radians(a)) * 11
                sa = math.sin(math.radians(a)) * 11
                t.line([x - ca, y - sa, x + ca, y + sa],
                       fill=FLAKE + (255,), width=5)

    def bolt():
        t.polygon([(X + 6, Y + 54), (X - 22, Y + 102), (X - 2, Y + 102),
                   (X - 12, Y + 138), (X + 28, Y + 88), (X + 6, Y + 88)],
                  fill=BOLT + (255,))

    od = ImageDraw.Draw(over)
    if kind == "clear":
        if night:
            moon(0, -4)
        else:
            od.ellipse([cx - 115, cy - 115, cx + 115, cy + 115],
                       fill=SUN + (24,))
            sun(0, -4)
    elif kind == "mostly_clear":
        if night:
            moon(-40, -18, 44)
        else:
            sun(-40, -18, 46)
        cloud(54, 28, CLOUD, 0.72)
    elif kind == "partly":
        if night:
            moon(-54, -28, 38)
        else:
            sun(-54, -28, 40)
        cloud(18, 18, CLOUD, 0.95)
    elif kind == "overcast":
        cloud(-28, -22, CLOUD_D, 0.9)
        cloud(24, 14, CLOUD, 1.0)
    elif kind == "fog":
        cloud(0, -10, CLOUD, 0.95)
        for i, (ln, yy) in enumerate([(150, 76), (110, 98), (140, 120)]):
            x0 = X - ln / 2 + (12 if i == 1 else 0)
            t.line([x0, Y + yy, x0 + ln, Y + yy],
                   fill=SOFT + (255,), width=9)
            t.ellipse([x0 - 4, Y + yy - 4, x0 + 5, Y + yy + 5],
                      fill=SOFT + (255,))
            t.ellipse([x0 + ln - 5, Y + yy - 4, x0 + ln + 4, Y + yy + 5],
                      fill=SOFT + (255,))
    elif kind == "drizzle":
        cloud(0, -10, CLOUD, 1.0)
        drops(4, 20)
    elif kind == "rain":
        cloud(0, -10, CLOUD, 1.0)
        drops(6, 34)
    elif kind == "snow":
        cloud(0, -10, CLOUD, 1.0)
        flakes()
    elif kind == "storm":
        cloud(-16, -14, CLOUD_D, 0.9)
        cloud(14, 6, CLOUD, 1.0)
        bolt()
    if windy:
        for ox, oy, ln in [(96, -34, 74), (108, 4, 58)]:
            t.line([X + ox, Y + oy, X + ox + ln, Y + oy],
                   fill=SAGE_DEEP + (255,), width=8)
            t.arc([X + ox + ln - 16, Y + oy - 15,
                   X + ox + ln + 14, Y + oy + 15],
                  start=270, end=90, fill=SAGE_DEEP + (255,), width=8)
    img.paste(tile, (cx - 240, cy - 130), tile)


def inventory_data():
    """Full inventory snapshot dropped at ~/board/inventory.json by
    the LifeOS fetch (--inventory mode); None when absent."""
    try:
        p = os.path.join(os.path.expanduser("~"), "board",
                         "inventory.json")
        with open(p) as f:
            return json.load(f)
    except Exception:
        return None


def pantry_alerts():
    """Inventory alerts dropped at ~/board/pantry.json by the
    LifeOS fetch; None when absent (the section simply hides)."""
    try:
        p = os.path.join(os.path.expanduser("~"), "board", "pantry.json")
        with open(p) as f:
            return json.load(f)
    except Exception:
        return None


def location_color(loc):
    """Pill fill for an ingredient's home location, matched by
    keyword (Boss, 2026-11-29: locations wear colored pills --
    chest freezer is blue, every family gets its own color)."""
    s = (loc or "").lower()
    if "chest freezer" in s:
        return (70, 98, 143)
    if "freezer" in s:
        return (74, 99, 126)
    if "fridge" in s or "refrigerator" in s:
        return (57, 107, 98)
    if "spice" in s:
        return (116, 67, 48)
    if "pantry" in s or "cabinet" in s or "lazy susan" in s:
        return (103, 80, 49)
    if "counter" in s:
        return (83, 96, 59)
    return (95, 87, 102)


def recipe_data():
    """Tonight's recipe, filled in at ~/board/recipe.json; None when
    absent or malformed (the card then uses its built-in default).

    This is the Maddy-facing seam: a recipe is DATA, not code.
    Filling in the fields -- dish, subtitle, ingredients[], steps[]
    ({mins, time, text}), plan[] ({time, label}) -- takes no code
    change, no GitHub push, and no approval. Same pattern as
    pantry.json / inventory.json."""
    try:
        p = os.path.join(os.path.expanduser("~"), "board", "recipe.json")
        with open(p) as f:
            r = json.load(f)
        ings = []
        for x in r["ingredients"]:
            if isinstance(x, dict):
                ings.append([str(x["item"]),
                             str(x.get("location") or "") or None])
            else:
                ings.append([str(x), None])
        steps = [(int(s["mins"]), str(s["time"]), str(s["text"]))
                 for s in r["steps"]]
        plan = [(str(x["time"]), str(x["label"])) for x in r["plan"]]
        if not (ings and steps and plan):
            return None
        return {"dish": str(r["dish"]), "subtitle": str(r["subtitle"]),
                "ingredients": ings, "steps": steps, "plan": plan}
    except Exception:
        return None


def _fmt_ms(ms):
    ms = max(0, int(ms))
    return "%d:%02d" % (ms // 60000, (ms // 1000) % 60)


def _np_cover(url, track_id):
    """Cache a track's cover art under ~/board/np_cache/ (one
    download per track); returns the local path or None."""
    try:
        cache = os.path.join(HOME, "board", "np_cache")
        os.makedirs(cache, exist_ok=True)
        pth = os.path.join(cache, track_id + ".jpg")
        if os.path.exists(pth) and os.path.getsize(pth) > 0:
            return pth
        req = urllib.request.Request(
            url, headers={"User-Agent": "musepi-board"})
        with urllib.request.urlopen(req, timeout=5) as r:
            data = r.read()
        with open(pth + ".tmp", "wb") as f:
            f.write(data)
        os.replace(pth + ".tmp", pth)
        return pth
    except Exception:
        return None


def now_playing():
    """Live playback state from the Soloist player (soloist ctl
    now --json), or None when nothing is playing. Drives the
    portrait panel's now-playing swap (Boss's spec, 2026-11-30):
    the card replaces the portrait while a track is loaded on the
    active device -- playing OR paused -- and the portrait returns
    when playback ends. Any failure (player down, ctl error, bad
    JSON, cover unreachable) reads as None, so the panel simply
    falls back to the portrait."""
    try:
        out = subprocess.run(
            [os.path.join(HOME, "soloist", "soloist"), "ctl", "now",
             "--json"], capture_output=True, timeout=4)
        st = json.loads(out.stdout.decode())
        if st.get("status") not in ("playing", "paused"):
            return None
        if not st.get("is_active"):
            return None
        if st.get("status") == "paused" and os.path.exists(
                os.path.join(HOME, "board", "np_yield")):
            # Boss's pause timeout (2026-12-11): boardd publishes
            # np_yield when a pause runs over five minutes - the
            # portrait slot belongs to the avatar again
            return None
        item = st.get("item") or {}
        dec = item.get("decorations") or {}
        title = (dec.get("identity") or {}).get("name")
        if not title:
            return None
        names = []
        for c in dec.get("creators") or []:
            n = (((c.get("entity") or {}).get("decorations") or {})
                 .get("identity") or {}).get("name")
            if n:
                names.append(str(n))
        album = (((dec.get("parent") or {}).get("entity") or {})
                 .get("decorations") or {}).get("identity", {}) \
            .get("name", "")
        covers = (dec.get("visual_identity") or {}).get("cover") or []
        url = None
        for c in covers:
            if c.get("size") == "large":
                url = c.get("url")
        if not url and covers:
            url = covers[-1].get("url")
        dur = int((dec.get("playback") or {}).get("duration_ms") or 0)
        posd = st.get("position") or {}
        pos = int(posd.get("position_ms") or 0)
        if st.get("status") == "playing":
            ts = int(posd.get("timestamp_ms") or 0)
            if ts:
                pos += int((time.time() * 1000 - ts) *
                           float(posd.get("speed") or 1))
        if dur:
            pos = max(0, min(pos, dur))
        tid = (item.get("uri") or "").rsplit(":", 1)[-1]
        cover = _np_cover(url, tid) if (url and tid) else None
        if cover is None:
            return None
        return {"uri": str(item.get("uri") or ""),
                "title": str(title), "artists": ", ".join(names),
                "album": str(album or ""), "cover": cover,
                "duration_ms": dur, "position_ms": pos,
                "playing": st.get("status") == "playing"}
    except Exception:
        return None


def stitched_on(d, x, y, w, h, inset=28, color=CREAM, radius=34):
    # dashes walk the true rounded-rect path, corners
    # included (the old version stopped short of every
    # corner), over a darker groove pass so the thread sits
    # IN the material (Boss, 2026-11-29: more prominent,
    # better quality)
    import math
    x0, y0 = x + inset, y + inset
    x1, y1 = x + w - inset, y + h - inset
    r = min(radius, (x1 - x0) / 2, (y1 - y0) / 2)
    pts = [(x0 + r, y0), (x1 - r, y0)]

    def arc(cx, cy, a0, a1):
        steps = max(6, int(r / 3))
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            pts.append((cx + r * math.cos(a),
                        cy + r * math.sin(a)))

    arc(x1 - r, y0 + r, -90, 0)
    pts.append((x1, y1 - r))
    arc(x1 - r, y1 - r, 0, 90)
    pts.append((x0 + r, y1))
    arc(x0 + r, y1 - r, 90, 180)
    pts.append((x0, y0 + r))
    arc(x0 + r, y0 + r, 180, 270)
    dash, gap, wd = 34, 14, 6
    groove = tuple(int(c * 0.5) for c in color)

    def dash_walk(off, col):
        on, remain = True, dash
        for i in range(len(pts) - 1):
            ax, ay = pts[i]
            bx, by = pts[i + 1]
            seg = math.hypot(bx - ax, by - ay)
            if seg < 0.01:
                continue
            t = 0.0
            while t < seg:
                step = min(remain, seg - t)
                if on:
                    d.line([ax + (bx - ax) * t / seg + off,
                            ay + (by - ay) * t / seg + off,
                            ax + (bx - ax) * (t + step) / seg + off,
                            ay + (by - ay) * (t + step) / seg + off],
                           fill=col, width=wd)
                t += step
                remain -= step
                if remain <= 0:
                    on = not on
                    remain = gap if not on else dash

    dash_walk(1.5, groove)
    dash_walk(0.0, color)


def leather_panel(img, theme, x, y, w, h, radius=48):
    """Aged leather backing (Boss, 2026-11-29: lean into the
    skeuomorphism -- leather with a patina). Value-noise
    mottling and fine grain in a half-scale texture tile,
    patina = darkened edges + a worn lighter center where
    hands would rub, then a crisp grain pass at full size."""
    shadowc = PALETTES[theme]["SHADOWC"]
    from PIL import Image, ImageDraw, ImageFilter, ImageChops
    import random as _random
    base = (124, 85, 57) if theme == "dark" else (160, 118, 82)
    deep = (94, 61, 38) if theme == "dark" else (124, 86, 54)
    pad = 44
    sh = Image.new("RGBA", ((w + pad * 2) // 2, (h + pad * 2) // 2),
                   (0, 0, 0, 0))
    shd = ImageDraw.Draw(sh)
    shd.rounded_rectangle([pad // 2, pad // 2 + 5, pad // 2 + w // 2,
                           pad // 2 + 5 + h // 2], radius=radius // 2,
                          fill=shadowc)
    sh = sh.filter(ImageFilter.GaussianBlur(9)).resize(
        (w + pad * 2, h + pad * 2), Image.BICUBIC)
    img.paste(sh, (x - pad, y - pad + 4), sh)
    tw, th = w // 2, h // 2
    rng = _random.Random(41)
    gx, gy = 22, 17
    grid = [[rng.random() for _ in range(gx + 1)]
            for _ in range(gy + 1)]
    tile = Image.new("RGB", (tw, th))
    tp = tile.load()
    for yy in range(th):
        v = yy / max(1, th - 1)
        fy = v * gy
        j = min(gy - 1, int(fy))
        ty = fy - j
        for xx in range(tw):
            u = xx / max(1, tw - 1)
            fx = u * gx
            i = min(gx - 1, int(fx))
            tx = fx - i
            n = ((grid[j][i] * (1 - tx) + grid[j][i + 1] * tx)
                 * (1 - ty)
                 + (grid[j + 1][i] * (1 - tx)
                    + grid[j + 1][i + 1] * tx) * ty)
            e = min(u, 1 - u, v, 1 - v) / 0.16
            e = max(0.0, min(1.0, e))
            edge = 0.80 + 0.20 * (e * e * (3 - 2 * e))
            du, dv = u - 0.5, v - 0.44
            wear = max(0.0, 1.0 - (du * du + dv * dv) / 0.11)
            f = (edge * (0.90 + 0.20 * n) * (1 + 0.20 * wear * wear)
                 * (1 + 0.06 * (1 - (u * 0.6 + v * 0.4))))
            g = rng.randint(-5, 5)
            tp[xx, yy] = tuple(
                max(0, min(255, int((base[k] + (deep[k] - base[k])
                                     * (v * 0.35)) * f) + g))
                for k in range(3))
    tile = tile.resize((w, h), Image.BICUBIC)
    noise = Image.effect_noise((w, h), 30).convert("RGB").point(
        lambda q: 110 + (q - 128) // 4)
    tile = ImageChops.multiply(tile, noise)
    tile = tile.convert("RGBA")
    mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0, 0, w - 1, h - 1], radius=radius,
                         fill=255)
    tile.putalpha(mask)
    img.paste(tile, (x, y), tile)


NP_PAD = 48
NP_LX, NP_LW = 84, 800
# render()'s panel geometry, recomputed from its constants:
# py = M + ph_h + 44 + 300 + 46 with M=84, ph_h=500; ph = H-M-py
NP_PY = 84 + 500 + 44 + 300 + 46
NP_PH = 2160 - 84 - NP_PY


def np_panel_tile(theme, np):
    """The now-playing panel as a self-contained RGBA tile
    (leather + stitching + card), drawn at tile origin so boardd's
    music mode can paste it over a live frame between full
    renders. render() pastes this same tile, so the full board
    and the fast path can never drift apart."""
    from PIL import Image, ImageDraw, ImageFilter
    OX = OY = NP_PAD
    LW = NP_LW
    img = Image.new("RGBA", (LW + 2 * NP_PAD, NP_PH + 2 * NP_PAD),
                    (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    THREAD = (224, 198, 154)
    SHADOW = (0, 0, 0, 88)

    def text(x, y, s, f, fill=(0, 0, 0), sh=None, so=None):
        ox, oy = (3, 4) if so is None else so
        d.text((x + ox, y + oy), s, font=f,
               fill=SHADOW if sh is None else sh)
        d.text((x, y), s, font=f, fill=fill)

    def centered(cx, y, s, f, fill=(0, 0, 0)):
        w = d.textlength(s, font=f)
        d.text((cx - w / 2 + 3, y + 4), s, font=f, fill=SHADOW)
        d.text((cx - w / 2, y), s, font=f, fill=fill)

    def fit(s, size, max_w, rounded=True, bold=True, min_size=34,
            weight=None):
        while size > min_size:
            f = font(size, rounded=rounded, bold=bold, weight=weight)
            if d.textlength(s, font=f) <= max_w:
                return f
            size -= 4
        return font(min_size, rounded=rounded, bold=bold,
                    weight=weight)

    def fit_trunc(s, size, max_w, **kw):
        """fit() plus Boss's overflow rule (2026-12-01): a line
        still too wide at the minimum size is cut off with '..'
        so it never spills past the stitching."""
        f = fit(s, size, max_w, **kw)
        if d.textlength(s, font=f) <= max_w:
            return s, f
        while s and d.textlength(s + "..", font=f) > max_w:
            s = s[:-1]
        return (s.rstrip() + "..") if s else "..", f

    # the leather base depends only on the theme -- cache it in
    # np_cache so the 2s music-mode tick does not repay its
    # per-pixel cost every time (bump the version if the leather
    # recipe changes)
    base = None
    cache_p = os.path.join(HOME, "board", "np_cache",
                           "leather_v1_%s.png" % theme)
    try:
        base = Image.open(cache_p).convert("RGBA")
        if base.size != img.size:
            base = None
    except Exception:
        base = None
    if base is not None:
        img.paste(base, (0, 0))
        d = ImageDraw.Draw(img)
    else:
        leather_panel(img, theme, OX, OY, LW, NP_PH)
        try:
            os.makedirs(os.path.dirname(cache_p), exist_ok=True)
            img.save(cache_p)
        except Exception:
            pass
    stitched_on(d, OX, OY, LW, NP_PH, inset=30, color=THREAD)
    # --- NOW PLAYING: the cover print takes the portrait's
    # place on the leather panel (Boss's spec, 2026-11-30;
    # composition from the 2026-12-01 preview). Typography is
    # the board's standard cream-on-dark with shadow, NOT the
    # portrait's deboss -- Boss found the tooled dark-on-
    # leather text unreadable on the panel (2026-12-01). ---
    CREAM_T = (240, 234, 218)
    TAN_T = (224, 198, 154)
    centered(OX + LW / 2, OY + 40,
             "NOW PLAYING" if np["playing"] else "PAUSED",
             font(44, rounded=True), CREAM_T)
    cov = Image.open(np["cover"]).convert("RGB")
    cov = cov.resize((540, 540), Image.LANCZOS)
    bw_ = 16
    ow_, oh_ = 540 + bw_ * 2, 540 + bw_ * 2
    mg = 44
    cv = Image.new("RGBA", (ow_ + mg * 2, oh_ + mg * 2),
                   (0, 0, 0, 0))
    cvd = ImageDraw.Draw(cv)
    cvd.rectangle([mg, mg, mg + ow_ - 1, mg + oh_ - 1],
                  fill=(240, 234, 218, 255))
    cv.paste(cov, (mg + bw_, mg + bw_))
    sx0, sy0 = mg - 24, mg - 24
    sx1, sy1 = mg + ow_ + 24, mg + oh_ + 24
    dash, gap = 26, 16
    xx = sx0 + 30
    while xx < sx1 - 30:
        cvd.line([xx, sy0, min(xx + dash, sx1 - 30), sy0],
                 fill=THREAD + (235,), width=5)
        cvd.line([xx, sy1, min(xx + dash, sx1 - 30), sy1],
                 fill=THREAD + (235,), width=5)
        xx += dash + gap
    yy = sy0 + 30
    while yy < sy1 - 30:
        cvd.line([sx0, yy, sx0, min(yy + dash, sy1 - 30)],
                 fill=THREAD + (235,), width=5)
        cvd.line([sx1, yy, sx1, min(yy + dash, sy1 - 30)],
                 fill=THREAD + (235,), width=5)
        yy += dash + gap
    sh2 = Image.new("RGBA", cv.size, (0, 0, 0, 0))
    shd2 = ImageDraw.Draw(sh2)
    shd2.rectangle([mg, mg, mg + ow_ - 1, mg + oh_ - 1],
                   fill=(0, 0, 0, 165))
    sh2 = sh2.filter(ImageFilter.GaussianBlur(16))
    pcx, pcy = OX + LW / 2, OY + 130 + oh_ / 2
    img.paste(sh2, (int(pcx - sh2.width / 2 + 10),
                    int(pcy - sh2.height / 2 + 16)), sh2)
    img.paste(cv, (int(pcx - cv.width / 2),
                   int(pcy - cv.height / 2)), cv)
    # the nameplate recess goes down BEFORE the text lines and
    # lower than it was: at OY+838 its blurred top edge painted a
    # dark band over the artists' descenders (Boss, 2026-12-01)
    plate = Image.new("RGBA", (LW - 150, 210), (0, 0, 0, 0))
    pd_ = ImageDraw.Draw(plate)
    pd_.rounded_rectangle([0, 0, LW - 151, 209], radius=40,
                          fill=(43, 26, 16, 96))
    plate = plate.filter(ImageFilter.GaussianBlur(10))
    img.paste(plate, (OX + 75, OY + 888), plate)
    _t, _tf = fit_trunc(np["title"], 64, LW - 110, rounded=True)
    centered(OX + LW / 2, OY + 746, _t, _tf, CREAM_T)
    if np["artists"]:
        _a, _af = fit_trunc(np["artists"], 48, LW - 110,
                            rounded=True)
        centered(OX + LW / 2, OY + 746 + 86, _a, _af, TAN_T)
    bx0, bx1 = OX + 125, OX + LW - 125
    by = OY + 962
    frac = (np["position_ms"] / np["duration_ms"]
            if np["duration_ms"] else 0.0)
    d.rounded_rectangle([bx0, by, bx1, by + 16], radius=8,
                        fill=(26, 15, 8))
    if frac > 0:
        d.rounded_rectangle(
            [bx0, by, bx0 + (bx1 - bx0) * frac, by + 16],
            radius=8, fill=(240, 205, 150))
        d.ellipse([bx0 + (bx1 - bx0) * frac - 13, by - 5,
                   bx0 + (bx1 - bx0) * frac + 13, by + 21],
                  fill=(240, 205, 150))
    text(bx0, by + 36, _fmt_ms(np["position_ms"]),
         font(38, rounded=True), (240, 205, 150))
    _tt = _fmt_ms(np["duration_ms"])
    text(bx1 - d.textlength(_tt, font=font(38, rounded=True)),
         by + 36, _tt, font(38, rounded=True), (240, 205, 150))
    # no album line: Boss had it dropped (2026-12-01) -- it read
    # as placeholder text ("Temporary Time") between the times
    return img


def portrait_off():
    """Kelsie's call (2026-12-11, via Maddy): the Secundo panel is
    off. ~/board/portrait_override containing "off" removes the
    whole left-column portrait slot -- the portrait AND its
    now-playing swap -- leaving plain linen under the weather
    panel. Delete the file to bring the panel back."""
    try:
        return open(os.path.join(
            HOME, "board", "portrait_override")).read().strip() == "off"
    except Exception:
        return False


def np_tile_update(theme="auto"):
    """boardd music-mode fast path: redraw ONLY the now-playing
    panel over the current board.png and save it back. The tile
    is tinted before pasting (the frame already carries the
    tint; per-channel multiplication commutes with alpha
    compositing, so the result matches a full render)."""
    from PIL import Image
    try:
        if portrait_off():
            return "portrait-off"
        np = now_playing()
        if np is None:
            return "no-music"
        if theme == "auto":
            theme = theme_for(weather())
        tile = np_panel_tile(theme, np)
        frame = Image.open(OUT).convert("RGB")
        alpha = tile.split()[3]
        tinted = night_tint(tile.convert("RGB"), theme)
        frame.paste(tinted, (NP_LX - NP_PAD, NP_PY - NP_PAD), alpha)
        frame.save(OUT, compress_level=1)
        return "tiled " + np["uri"]
    except Exception as e:
        return "error: %s" % e


def render(theme="auto", wx=None, recipe=None, page=None, season=None):
    from PIL import Image, ImageDraw, ImageFilter
    if wx is None:
        wx = weather()
    if theme == "auto":
        theme = theme_for(wx)
    if season is None:
        try:
            with open(os.path.join(HOME, "board",
                                   "season_override")) as f:
                season = f.read().strip() or None
        except Exception:
            season = None
    if season not in SEASON_PALETTES:
        season = None
    globals()["SEASON"] = season
    xmas = season == "christmas"
    if season:
        globals().update(SEASON_PALETTES[season][theme])
    else:
        globals().update(PALETTES[theme])
    img = Image.new("RGB", (W, H), PAPER)
    over = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    do = ImageDraw.Draw(over)
    d = ImageDraw.Draw(img)
    now = datetime.now()
    if recipe is None:
        recipe = 17 <= now.hour < 20
    # Publish the highlighted row's label for boardd, which plays a
    # little tick when the day timeline's bar moves to a different
    # task (Boss, 2026-12-10). Written here, before the layout
    # branches, so recipe and page renders keep it fresh too. Never
    # fatal: a state file must not be able to kill a render.
    try:
        _rows = day_schedule()
        _hl = current_hl(_rows, now)
        with open(os.path.join(HOME, "board", "hl_now"), "w") as fh:
            fh.write(_rows[_hl][1] if 0 <= _hl < len(_rows) else "")
    except Exception:
        pass

    # --- linen ground: an 8px weave cell (warp/weft shading) tiled into
    # a 240px tile with slubs and fibre flecks, then tiled over the page ---
    cell = 8
    small = Image.new("RGB", (cell, cell))
    px = small.load()
    for yy in range(cell):
        for xx in range(cell):
            dx = -6 if (xx // 2) % 2 else 2
            dy = -5 if (yy // 2) % 2 else 2
            px[xx, yy] = tuple(max(0, min(255, PAPER[i] + dx + dy))
                               for i in range(3))
    ltile = Image.new("RGB", (240, 240))
    for tx in range(0, 240, cell):
        for ty in range(0, 240, cell):
            ltile.paste(small, (tx, ty))
    ltd = ImageDraw.Draw(ltile, "RGBA")
    r2 = random.Random(7)
    for _ in range(5):
        yy = r2.randrange(240)
        ltd.line([0, yy, 240, yy], fill=(120, 108, 84, 26), width=2)
    for _ in range(260):
        x, y = r2.randrange(240), r2.randrange(240)
        c = (255, 255, 255, 20) if r2.random() < 0.5 else (110, 100, 80, 18)
        ltd.line([x, y, x + r2.randrange(2, 7), y], fill=c, width=1)
    for tx in range(0, W, 240):
        for ty in range(0, H, 240):
            img.paste(ltile, (tx, ty))

    def soft_disc(cx, cy, r, color, strength):
        # Smooth radial falloff, computed small and upscaled. The old
        # version drew 10 flat rings; at the board's old VNC scale the
        # steps averaged away, but at native 4K on the TV they showed
        # as literal bands (Boss, 2026-11-29). The tile is a flat
        # PAPER->color lerp like the rings were, pasted through a
        # feathered circular mask so the linen survives outside it.
        S = 256
        small = Image.new("RGB", (S, S), PAPER)
        mask = Image.new("L", (S, S), 0)
        spx = small.load()
        mpx = mask.load()
        c = (S - 1) / 2
        for yy in range(S):
            for xx in range(S):
                t = math.hypot(xx - c, yy - c) / c
                if t < 1:
                    a = strength * (1 - t) ** 1.4 + 0.02 * (1 - t)
                    spx[xx, yy] = tuple(int(v) for v in lerp(PAPER, color, a))
                    mpx[xx, yy] = 255 if t < 0.97 else int(255 * (1 - t) / 0.03)
        tile = small.resize((2 * r, 2 * r), Image.BICUBIC)
        m = mask.resize((2 * r, 2 * r), Image.BICUBIC)
        x0, y0 = cx - r, cy - r
        cx0, cy0 = max(0, x0), max(0, y0)
        cx1, cy1 = min(W, x0 + 2 * r), min(H, y0 + 2 * r)
        box = (cx0 - x0, cy0 - y0, cx1 - x0, cy1 - y0)
        img.paste(tile.crop(box), (cx0, cy0), m.crop(box))

    soft_disc(W - 260, 130, 640, DISC1, 0.38)
    soft_disc(200, H - 120, 560, DISC2, 0.32)

    def fit(s, size, max_w, rounded=True, bold=True, min_size=34,
            weight=None, display=False):
        while size > min_size:
            f = font(size, rounded=rounded, bold=bold, weight=weight,
                     display=display)
            if d.textlength(s, font=f) <= max_w:
                return f
            size -= 4
        return font(min_size, rounded=rounded, bold=bold, weight=weight,
                    display=display)

    def panel(x, y, w, h, top=PANEL_T, bottom=PANEL_B, radius=44,
              outline=None, owidth=4, sheen=True, grad=(0.0, 1.0)):
        # one soft shadow: drawn at half scale, blurred, upscaled
        pad = 44
        sh = Image.new("RGBA", ((w + pad * 2) // 2, (h + pad * 2) // 2),
                       (0, 0, 0, 0))
        shd = ImageDraw.Draw(sh)
        shd.rounded_rectangle([pad // 2, pad // 2 + 5, pad // 2 + w // 2,
                               pad // 2 + 5 + h // 2], radius=radius // 2,
                              fill=SHADOWC)
        sh = sh.filter(ImageFilter.GaussianBlur(9)).resize(
            (w + pad * 2, h + pad * 2), Image.BICUBIC)
        img.paste(sh, (x - pad, y - pad + 4), sh)
        # body on its own tile: gradient + sheen, alpha-clipped by the
        # rounded mask, pasted once — a single clean edge, no overshoot
        tile = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        td2 = ImageDraw.Draw(tile)
        step = 4
        for yy in range(0, h, step):
            c = lerp(top, bottom,
                     grad[0] + (yy / max(1, h)) * (grad[1] - grad[0]))
            td2.rectangle([0, yy, w, yy + step], fill=c + (255,))
        if sheen:
            # sheen on its own strip, composited over: ImageDraw cannot
            # alpha-blend in place on an RGBA image (it replaces the RGB
            # and keeps only the ink's alpha — learned by pixel sample)
            sh_h = int(h * 0.42)
            strip = Image.new("RGBA", (w, sh_h), (0, 0, 0, 0))
            sd = ImageDraw.Draw(strip)
            for yy in range(sh_h):
                a = int(44 * (1 - yy / max(1, sh_h)) ** 1.6)
                sd.line([0, yy, w, yy], fill=(255, 255, 255, a))
            tile.alpha_composite(strip, (0, 0))
        mask = Image.new("L", (w, h), 0)
        md = ImageDraw.Draw(mask)
        md.rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
        tile.putalpha(mask)
        img.paste(tile, (x, y), tile)
        if outline:
            d.rounded_rectangle([x, y, x + w - 1, y + h - 1], radius=radius,
                                outline=outline, width=owidth)

    def bubbles(x, y, spots):
        for bx, by, r in spots:
            do.ellipse([x + bx - r, y + by - r, x + bx + r, y + by + r],
                       fill=(255, 255, 255, 16),
                       outline=(255, 255, 255, 66), width=3)
            do.ellipse([x + bx - r * 0.45, y + by - r * 0.55,
                        x + bx - r * 0.05, y + by - r * 0.15],
                       fill=(255, 255, 255, 52))

    def leaf(x, y, s, color):
        d.polygon([(x, y), (x + s * 0.5, y - s * 0.30), (x + s, y),
                   (x + s * 0.5, y + s * 0.30)], fill=color)
        d.line([x + 4, y, x + s - 4, y], fill=PAPER, width=3)

    # ---------- season pack helpers: christmas ----------
    # Garland v2 (Boss, 2026-12-11): layered needle boughs, not
    # flat discs. Each garland is built on its own RGBA tile: a
    # soft cast shadow, a dark foliage mass, three needle layers
    # fanning outward (deep -> mid -> fresh) plus sparse pale
    # tips, then shaded-sphere ornaments (gold baubles, holly
    # berry clusters) and warm glow dots woven in. Tiles are
    # composited pre-tint like all board art. The greens ramp is
    # theme-keyed: day mode gets fresher, brighter foliage (the
    # v1 discs read muddy-dark on the pale panels).
    if theme == "light":
        GRN = [(30, 70, 38), (42, 94, 50), (60, 120, 64),
               (90, 150, 82), (132, 184, 108)]
    else:
        GRN = [(18, 46, 26), (27, 68, 37), (41, 94, 51),
               (66, 124, 68), (106, 158, 96)]
    _spr = {}

    def _sphere(r, c_dark, c_mid, c_hi):
        """Shaded bauble sprite: concentric discs walked toward an
        upper-left light (dark -> mid -> hi), specular dot, soft
        contact shadow under the sphere. Cached per (r, colors)."""
        key = ("s", r, c_dark, c_mid)
        if key in _spr:
            return _spr[key]
        pad = max(4, r // 2)
        S = 2 * (r + pad)
        sp = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sp)
        cx = cy = r + pad
        sd.ellipse([cx - r, cy + r // 2, cx + r, cy + r + pad - 2],
                   fill=(0, 0, 0, 64))
        lx, ly = cx - 0.36 * r, cy - 0.40 * r
        N = 26
        for i in range(N + 1):
            f = i / N
            ccx = cx + (lx - cx) * f * 0.62
            ccy = cy + (ly - cy) * f * 0.62
            rr = r * (1 - 0.52 * f)
            if f < 0.6:
                g = f / 0.6
                col = tuple(int(c_dark[k] + (c_mid[k] - c_dark[k]) * g)
                            for k in range(3))
            else:
                g = (f - 0.6) / 0.4
                col = tuple(int(c_mid[k] + (c_hi[k] - c_mid[k]) * g)
                            for k in range(3))
            sd.ellipse([ccx - rr, ccy - rr, ccx + rr, ccy + rr],
                       fill=col + (255,))
        sd.ellipse([lx - r * 0.20, ly - r * 0.22, lx + r * 0.16,
                    ly + r * 0.10], fill=(255, 255, 255, 165))
        _spr[key] = sp
        return sp

    def _glow(r):
        """A warm light dot: blurred halo + bright core (RGBA)."""
        key = ("g", r)
        if key in _spr:
            return _spr[key]
        S = 6 * r
        sp = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sp)
        sd.ellipse([r, r, S - r, S - r], fill=(255, 186, 92, 255))
        sp = sp.filter(ImageFilter.GaussianBlur(r * 0.9))
        sd = ImageDraw.Draw(sp)
        c = S // 2
        sd.ellipse([c - r // 2, c - r // 2, c + r // 2, c + r // 2],
                   fill=(255, 230, 170, 255))
        _spr[key] = sp
        return sp

    def _paste_c(tile, sp, cx, cy):
        tile.paste(sp, (int(cx - sp.width / 2), int(cy - sp.height / 2)),
                   sp)

    def _bough(tile, pts, nors, seed, thick=1.0, lights=True,
               droop=1.0):
        """Draw one garland run on `tile` along spine points `pts`
        with outward (droop) normals `nors` (tile coordinates).
        `droop` scales needle reach — panel-top bands run shorter
        so they clear the panel headers beneath them."""
        rnd = random.Random(seed)
        td = ImageDraw.Draw(tile)
        # cast shadow: the mass silhouette, offset + blurred
        sh = Image.new("RGBA", tile.size, (0, 0, 0, 0))
        shd = ImageDraw.Draw(sh)
        for (x, y) in pts[::2]:
            rx, ry = 31 * thick, 24 * thick
            shd.ellipse([x - rx + 9, y - ry + 13, x + rx + 9,
                         y + ry + 13], fill=(22, 28, 16, 105))
        tile.alpha_composite(sh.filter(ImageFilter.GaussianBlur(9)))
        # foliage mass: dark core, a mid pass riding higher —
        # kept slim so the needle layers carry the silhouette
        for (x, y), (nx, ny) in zip(pts, nors):
            rx, ry = 26 * thick, 19 * thick
            td.ellipse([x - rx, y - ry, x + rx, y + ry],
                       fill=GRN[0] + (255,))
        for (x, y), (nx, ny) in zip(pts, nors):
            rx, ry = 22 * thick, 16 * thick
            ox, oy = x - nx * 9 * thick, y - ny * 9 * thick
            td.ellipse([ox - rx, oy - ry, ox + rx, oy + ry],
                       fill=GRN[1] + (255,))
        # needle layers: (count, length, color, fan, start offset);
        # a negative offset past -10 is the back fan (up/outward).
        # Fans run wide — needles radiating in a spray read as
        # boughs; tight vertical fans read as lawn.
        layers = [(3, 24, GRN[1], 1.30, -16),
                  (6, 44, GRN[1], 1.15, -4),
                  (6, 36, GRN[2], 1.05, 3),
                  (4, 28, GRN[3], 0.95, 9)]
        for cnt, ln, col, fan, off in layers:
            back = off < -10
            for (x, y), (nx, ny) in zip(pts, nors):
                bx = x + nx * off * thick
                by = y + ny * off * thick
                base = math.atan2(-ny if back else ny,
                                  -nx if back else nx)
                for _ in range(cnt):
                    a = base + rnd.uniform(-fan, fan)
                    L = ln * thick * droop * rnd.uniform(0.7, 1.25)
                    sx = bx + rnd.uniform(-7, 7)
                    sy = by + rnd.uniform(-5, 5)
                    td.line([sx, sy, sx + L * math.cos(a),
                             sy + L * math.sin(a)],
                            fill=col + (255,),
                            width=max(2, int(3.2 * thick)))
        # body texture: short needles at every angle across the
        # mass, so the core reads as foliage, not a solid ribbon
        for (x, y), (nx, ny) in zip(pts, nors):
            for _ in range(3):
                a = rnd.uniform(0, math.tau)
                L = rnd.uniform(13, 21) * thick
                sx = x + rnd.uniform(-10, 10)
                sy = y + rnd.uniform(-8, 8)
                td.line([sx, sy, sx + L * math.cos(a),
                         sy + L * math.sin(a)],
                        fill=(GRN[2] if rnd.random() < 0.6
                              else GRN[3]) + (255,),
                        width=max(2, int(2.6 * thick)))
        # sparse pale tips on the lit face
        for (x, y), (nx, ny) in zip(pts, nors):
            if rnd.random() < 0.45:
                base = math.atan2(ny, nx)
                for _ in range(2):
                    a = base + rnd.uniform(-0.6, 0.6)
                    L = 20 * thick * rnd.uniform(0.8, 1.2)
                    sx = x + nx * 14 * thick
                    sy = y + ny * 14 * thick
                    td.line([sx, sy, sx + L * math.cos(a),
                             sy + L * math.sin(a)],
                            fill=GRN[4] + (255,), width=2)
        # ornaments + glow dots, nestled on the outward face
        spacing = rnd.uniform(120, 165)
        acc = spacing * 0.6
        kind = 0
        for i in range(1, len(pts) - 1):
            x0, y0 = pts[i - 1]
            x1, y1 = pts[i]
            acc += math.hypot(x1 - x0, y1 - y0)
            if acc < spacing:
                continue
            acc = 0.0
            spacing = rnd.uniform(120, 175)
            x, y = pts[i]
            nx, ny = nors[i]
            ox = x + nx * 17 * thick
            oy = y + ny * 17 * thick
            k = kind % 3
            kind += 1
            if k == 0:
                r = int(rnd.uniform(14, 19) * thick)
                _paste_c(tile, _sphere(r, (110, 72, 18), GOLDX,
                                       (255, 222, 150)), ox, oy)
                td.rectangle([ox - 4 * thick, oy - r - 7 * thick,
                              ox + 4 * thick, oy - r + 1],
                             fill=(146, 102, 30, 255))
            elif k == 1:
                for dx, dy, rr in [(-10, 3, 9), (9, 6, 10), (1, -8, 8)]:
                    _paste_c(tile, _sphere(int(rr * thick), (94, 14, 18),
                                           (188, 40, 42), (255, 128, 118)),
                             ox + dx * thick, oy + dy * thick)
            elif lights:
                _paste_c(tile, _glow(int(9 * thick)), ox, oy)
            else:
                r = int(rnd.uniform(11, 14) * thick)
                _paste_c(tile, _sphere(r, (94, 14, 18), (178, 34, 38),
                                       (255, 128, 118)), ox, oy)

    def star(cx, cy, r, color):
        pts = []
        for i in range(10):
            ang = -math.pi / 2 + i * math.pi / 5
            rr = r if i % 2 == 0 else r * 0.45
            pts.append((cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
        d.polygon(pts, fill=color)

    def bauble(cx, cy, r, color):
        c_dark = tuple(int(c * 0.45) for c in color)
        c_hi = tuple(int(c + (255 - c) * 0.55) for c in color)
        _paste_c(img, _sphere(r, c_dark, color, c_hi), cx, cy)

    def garland(x, y, w, seed=3):
        """A lush bough band draped along a panel's top edge:
        layered needles with a gentle mid-span sag, shaded gold
        baubles, berry clusters and warm glow dots woven in."""
        if not xmas:
            return
        TW, TH = int(w) + 140, 190
        tile = Image.new("RGBA", (TW, TH), (0, 0, 0, 0))
        pts, nors = [], []
        step = 13
        n = max(8, int(w) // step)
        for i in range(n + 1):
            t = i / n
            pts.append((70 + t * w, 84 + math.sin(t * math.pi) * 10))
            nors.append((0.0, 1.0))
        _bough(tile, pts, nors, seed, thick=1.0, lights=True,
               droop=0.85)
        img.paste(tile, (int(x) - 70, int(y) - 100), tile)

    def garland_rect(x, y, w, h, seed=6):
        """Bough framing a rectangle (the portrait print): needle
        layers run the perimeter, ornaments ride the outward
        face, a two-tone star crowns the top."""
        if not xmas:
            return
        OFF = 95
        TW, TH = int(w) + OFF * 2, int(h) + OFF * 2
        tile = Image.new("RGBA", (TW, TH), (0, 0, 0, 0))
        pts, nors = [], []
        step = 13
        edges = [((OFF, OFF), (1, 0), (0, -1), w),
                 ((OFF + w, OFF), (0, 1), (1, 0), h),
                 ((OFF + w, OFF + h), (-1, 0), (0, 1), w),
                 ((OFF, OFF + h), (0, -1), (-1, 0), h)]
        for (sx, sy), (dx, dy), (nx, ny), ln in edges:
            m = max(4, int(ln) // step)
            for i in range(m):
                t = i / m
                pts.append((sx + dx * ln * t, sy + dy * ln * t))
                nors.append((float(nx), float(ny)))
        _bough(tile, pts, nors, seed, thick=1.0, lights=True)
        img.paste(tile, (int(x) - OFF, int(y) - OFF), tile)
        star(x + w / 2, y - 10, 32, (168, 110, 30))
        star(x + w / 2, y - 13, 26, GOLDX)

    def top_garland():
        """Bough swags across the frame top, following the string
        lights' own curves (draw_strands' spans + sag) so lightsd's
        bulbs nestle into the foliage. Drawn on the overlay in the
        frame pass; no baked glow dots here — the live bulbs are
        the light."""
        if not xmas:
            return
        tile = Image.new("RGBA", (W, 300), (0, 0, 0, 0))
        for (x0, x1) in [(-30, W / 2 + 20), (W / 2 - 20, W + 30)]:
            pts, nors = [], []
            n = int((x1 - x0) // 16)
            for i in range(n + 1):
                t = i / n
                gx = x0 + (x1 - x0) * t
                gy = -16 + 118 * 4 * t * (1 - t)
                slope = 118 * 4 * (1 - 2 * t) / (x1 - x0)
                inv = 1.0 / math.hypot(slope, 1.0)
                pts.append((gx, gy))
                nors.append((-slope * inv * 0.45, inv))
            _bough(tile, pts, nors, 21 + int(x0) % 7, thick=1.0,
                   lights=False)
        over.paste(tile, (0, 0), tile)

    # every board text casts a soft drop shadow (Boss,
    # 2026-11-29): one offset pass in translucent black under
    # the real ink, both in the two helpers everything uses
    SHADOW = (0, 0, 0, 88)
    # the day panel's text shadow runs much lighter in the light
    # theme: full-strength black under dark ink on pale panels
    # read as a heavy ghost (Boss, 2026-12-01). Dark theme keeps
    # the standard shadow -- it sits on dark panels already.
    # 2026-12-11: the alpha is REAL now (see _shadow_text) -- on
    # the RGB canvas it was ignored for weeks, so the "alpha 18"
    # day shadow actually drew solid black and read as a bold
    # ghost on the day list, the weather box and the footer
    # (Boss). 56 is a true soft shadow on paper.
    DAY_SH = (0, 0, 0, 56) if theme == "light" else SHADOW
    DAY_SO = (2, 2) if theme == "light" else (3, 4)

    def _shadow_text(x, y, s, f, shc, ox, oy):
        """One text shadow pass with real alpha, composited
        through a small RGBA tile (ImageDraw on the RGB canvas
        drops a fill's alpha entirely)."""
        if shc[3] >= 255:
            d.text((x + ox, y + oy), s, font=f, fill=shc)
            return
        bb = d.textbbox((0, 0), s, font=f)
        tile = Image.new("RGBA",
                         (bb[2] - bb[0] + ox + 4,
                          bb[3] - bb[1] + oy + 4), (0, 0, 0, 0))
        td = ImageDraw.Draw(tile)
        td.text((ox - bb[0] + 2, oy - bb[1] + 2), s, font=f,
                fill=shc)
        img.paste(tile, (int(x + bb[0]) - 2, int(y + bb[1]) - 2),
                  tile)

    def text(x, y, s, f, fill=INK, sh=None, so=None):
        ox, oy = (3, 4) if so is None else so
        _shadow_text(x, y, s, f, SHADOW if sh is None else sh,
                     ox, oy)
        d.text((x, y), s, font=f, fill=fill)

    def centered(cx, y, s, f, fill=INK, sh=None, so=None):
        w = d.textlength(s, font=f)
        ox, oy = (3, 4) if so is None else so
        _shadow_text(cx - w / 2, y, s, f,
                     SHADOW if sh is None else sh, ox, oy)
        d.text((cx - w / 2, y), s, font=f, fill=fill)

    def stitched(x, y, w, h, inset=28, color=CREAM, radius=34):
        stitched_on(d, x, y, w, h, inset=inset, color=color,
                    radius=radius)

    M = 84
    GAP = 46
    LX, LW = M, 800
    MX = LX + LW + GAP
    MW = 1380
    RX = MX + MW + GAP
    RW = W - M - RX

    # ---------- TIME VIEW PAGE (full-page takeover) ----------
    if page == "timeview":
        sys.path.insert(0, os.path.join(HOME, "board", "timeview"))
        import tv_feed
        tv_feed.render_now().save(OUT)
        return OUT

    # ---------- DROPLETS PAGE (full-page takeover) ----------
    if page == "droplets":
        import shutil
        import subprocess
        ddir = os.path.join(HOME, "board", "droplets")
        cache = os.path.join(ddir, "frame_cache.png")
        stamp = os.path.join(ddir, "frame_cache.stamp")
        key = ""
        try:
            key = "%d|%d|%s" % (
                int(os.path.getmtime(
                    os.path.join(HOME, "board", "day_outline.json"))),
                int(os.path.getmtime(
                    os.path.join(HOME, "board", "wx_cache.json"))),
                time.strftime("%Y%m%d%H%M"))
        except Exception:
            pass
        hit = False
        try:
            hit = (open(stamp).read() == key
                   and os.path.exists(cache))
        except Exception:
            pass
        if not hit:
            subprocess.run(
                [sys.executable,
                 os.path.join(ddir, "droplets_feed.py"),
                 os.path.join(HOME, "board", "day_outline.json"),
                 cache], check=True)
            try:
                open(stamp, "w").write(key)
            except Exception:
                pass
        # split mode (v63): when bubbled + glassd are live, the
        # wallpaper layer is the droplets BACKGROUND only and
        # the glass rides its own layer surface on top; the
        # composite cache stays the fallback when split is off
        src_file = cache
        if os.path.exists(os.path.join(ddir, "split.on")):
            bg = os.path.join(ddir, "bg.png")
            if os.path.exists(bg):
                # wallpaper copy at 1080p (Boss, 2026-12-18):
                # the background is diffuse sky/sun/pools
                # with no fine detail, so swaybg gets a half-
                # res copy and the compositor upscales it --
                # bg.png itself stays 4K on disk for proofs
                # and the composite fallback. Cached by
                # mtime so the resize runs once per render.
                wall = os.path.join(ddir, "bg_wall.png")
                try:
                    if (not os.path.exists(wall)
                            or os.path.getmtime(bg)
                            > os.path.getmtime(wall)):
                        from PIL import Image as _Im
                        _im = _Im.open(bg)
                        if _im.size[0] > 1920:
                            _im = _im.resize((1920, 1080),
                                             _Im.LANCZOS)
                        _im.save(wall)
                    src_file = wall
                except Exception:
                    src_file = bg
        shutil.copyfile(src_file, OUT)
        return OUT

    # ---------- INVENTORY PAGE (full-page takeover) ----------
    if page == "inventory":
        inv = inventory_data()
        GOLD = (240, 205, 150) if theme == "dark" else (176, 124, 44)
        stats = (inv or {}).get("stats", {})
        text(M + 4, M + 2, "LIFEOS \u00b7 KITCHEN INVENTORY",
             font(T_SMALL, bold=True), SAGE_DEEP)
        text(M, M + 58, "Inventory Overview", font(108, weight="black"),
             INK)
        # total + in stock ride in the header band as compact chips;
        # last updated sits right-aligned beneath them
        upd = "Last updated \u2014"
        if inv and inv.get("generated"):
            upd = "Last updated " + inv["generated"]
        f_up = font(38, weight="thin")
        text(W - M - d.textlength(upd, font=f_up), M + 240, upd, f_up,
             SOFT)
        chips = [("TOTAL ITEMS", stats.get("total")),
                 ("IN STOCK", stats.get("in_stock"))]
        cw_, ch_ = 560, 210
        for i, (lab, num) in enumerate(chips):
            cx0 = W - M - (2 - i) * cw_ - (1 - i) * 36
            panel(cx0, M + 16, cw_, ch_, PANEL_T, PANEL_B, radius=40)
            text(cx0 + 44, M + 46, lab, font(38, bold=True), SOFT)
            ns = "\u2014" if num is None else str(num)
            text(cx0 + 44, M + 96, ns, font(96, weight="black"), INK)
        # four list boxes across the center, one per category, each
        # with its count in a bubble beside the title; grocery is blue
        ay, ah = 392, H - M - 392
        bw = (W - 2 * M - 3 * 36) // 4
        BLUE_T = (58, 74, 102) if theme == "dark" else (110, 130, 158)
        BLUE_B = (34, 44, 64) if theme == "dark" else (78, 98, 128)
        CREAM_TX = (240, 244, 232)
        SUB_TX = (206, 214, 190)
        SUB_BLUE = (196, 208, 226)

        def entry(x, y, name, detail, sub=SUB_TX):
            text(x, y, name, fit(name, 50, bw - 112), CREAM_TX)
            if detail:
                text(x, y + 64, detail, fit(detail, 38, bw - 112,
                                            bold=False), sub)

        def att_box(i, title, count, blue=False):
            bx = M + i * (bw + 36)
            panel(bx, ay, bw, ah, BLUE_T if blue else SAGE_T,
                  BLUE_B if blue else SAGE_B, radius=48)
            bubbles(bx, ay, [(bw - 90, ah - 80, 24), (66, 84, 18)])
            leaf(bx + 52, ay + 88, 58,
                 (170, 190, 220) if blue else SAGE_DEEP)
            f_t = fit(title, 58, bw - 300, bold=True)
            text(bx + 124, ay + 40, title, f_t,
                 (240, 244, 232) if blue else GOLD)
            if count is not None:
                cs = str(count)
                f_c = font(58, weight="black")
                ccx = bx + 124 + d.textlength(title, font=f_t) + 68
                d.ellipse([ccx - 52, ay + 23, ccx + 52, ay + 127],
                          fill=(240, 244, 232) if blue else GOLD)
                bb = d.textbbox((0, 0), cs, font=f_c)
                d.text((ccx - (bb[0] + bb[2]) / 2,
                        ay + 75 - (bb[1] + bb[3]) / 2), cs, font=f_c,
                       fill=BLUE_B if blue else (58, 50, 30))
            return bx + 56

        ey = ay + 190
        x0 = att_box(0, "USE SOON", (inv or {}).get("use_soon_total"))
        us = (inv or {}).get("use_soon") or []
        if not inv:
            entry(x0, ey, "No inventory data yet",
                  "the fetch hasn't run")
        elif not us:
            text(x0, ey, "Nothing expiring this week",
                 font(50, weight="thin"), CREAM_TX)
        for j, it in enumerate(us[:8]):
            ed = it.get("exp_date") or ""
            try:
                edt = datetime.strptime(ed, "%Y-%m-%d").date()
                tdy = datetime.now().date()
                if edt < tdy:
                    desc = "past its date"
                elif edt == tdy:
                    desc = "expires today"
                else:
                    desc = "by " + edt.strftime("%b ") + str(edt.day)
            except Exception:
                desc = ""
            det = (desc + " \u00b7 " + it["location"]) if desc \
                else it["location"]
            entry(x0, ey + j * 138, it["item"], det)
        ust = (inv or {}).get("use_soon_total") or 0
        if ust > 8:
            text(x0, ey + 8 * 138, f"+{ust - 8} more expiring",
                 font(44, weight="thin"), GOLD)
        x1 = att_box(1, "RUNNING LOW", stats.get("low"))
        low = (inv or {}).get("low_items") or []
        if inv and not low:
            text(x1, ey, "Nothing running low",
                 font(50, weight="thin"), CREAM_TX)
        for j, it in enumerate(low[:9]):
            det = it.get("quantity") or ""
            if it.get("location"):
                det = (det + " \u00b7 " if det else "") + it["location"]
            entry(x1, ey + j * 138, it["item"], det)
        if len(low) > 9:
            text(x1, ey + 9 * 138, f"+{len(low) - 9} more running low",
                 font(44, weight="thin"), GOLD)
        x2 = att_box(2, "FORGOTTEN",
                     (inv or {}).get("forgotten_total"))
        fo = (inv or {}).get("forgotten") or []
        if inv and not fo:
            text(x2, ey, "Nothing forgotten",
                 font(50, weight="thin"), CREAM_TX)
        for j, it in enumerate(fo[:7]):
            det = (f"{it['location'].lower()} \u00b7 {it['days']} days "
                   "untouched")
            entry(x2, ey + j * 138, it["item"], det)
        fot = (inv or {}).get("forgotten_total") or 0
        if fot > 7:
            text(x2, ey + 7 * 138, f"+{fot - 7} more in the freezer",
                 font(44, weight="thin"), GOLD)
        x3 = att_box(3, "GROCERY LIST", stats.get("grocery"), blue=True)
        gro = (inv or {}).get("grocery_items") or []
        if inv and not gro:
            text(x3, ey, "The list is clear",
                 font(50, weight="thin"), CREAM_TX)
        for j, it in enumerate(gro[:9]):
            entry(x3, ey + j * 138, it["item"], it.get("quantity"),
                  sub=SUB_BLUE)
        avail, temp = vitals()
        vt = "musepi \u00b7 inventory overview"
        if avail:
            vt += f" \u00b7 memory available {avail} MB"
        if temp:
            vt += f" \u00b7 cpu {temp:.0f}\u00b0C"
        centered(W / 2, H - 76, vt, font(32), SOFT, sh=DAY_SH,
                 so=DAY_SO)
        img = Image.alpha_composite(img.convert("RGBA"),
                                    over).convert("RGB")
        night_tint(img, theme).save(OUT)
        return OUT

    # ---------- LEFT: clock plaque ----------
    ph_h = 500
    panel(LX, M, LW, ph_h, PANEL_B, PANEL_DEEP, radius=48)
    d.rounded_rectangle([LX + 7, M + 7, LX + LW - 8, M + ph_h - 8],
                        radius=42, outline=OLIVE, width=6)
    d.rounded_rectangle([LX + 22, M + 22, LX + LW - 23, M + ph_h - 23],
                        radius=34, outline=SAGE, width=3)
    # clock stack: Liberation Sans Bold, everything centered, and the
    # vertical gaps measured from real ink heights so the spacing is
    # even (top gap = between gaps = bottom gap)
    clock = now.strftime("%-I:%M")
    ampm = now.strftime("%p")
    size = 250
    # time + AM/PM are fitted as ONE group and centered together,
    # AM/PM a fixed proportion of the time's size. (The old
    # shrink-to-the-leftover-room loop starved PM to a comical
    # 24px, smashed against the plaque border -- Boss, 2026-11-29.)
    while size > 120:
        f_c = font(size, bold=True)
        asize = max(54, int(size * 0.32))
        f_a = font(asize, bold=True)
        cw = d.textlength(clock, font=f_c)
        aw = d.textlength(ampm, font=f_a)
        if cw + 18 + aw <= LW - 96:
            break
        size -= 8
    f_w = font(92, rounded=True)
    f_d = font(54, rounded=True)
    wk = now.strftime("%A")
    dt = now.strftime("%B %-d, %Y")

    def ink(s, f):
        bb = d.textbbox((0, 0), s, font=f)
        return bb[3] - bb[1], bb[1]

    hc, tc = ink(clock, f_c)
    hw, tw = ink(wk, f_w)
    hd, td = ink(dt, f_d)
    gap = (ph_h - (hc + hw + hd)) / 4
    y = M + gap
    gx = LX + (LW - (cw + 18 + aw)) / 2
    text(gx, y - tc, clock, f_c, OLIVE, sh=DAY_SH, so=DAY_SO)
    # AM/PM sits on the same ink bottom as the time (Boss, 2026-11-29)
    ab = d.textbbox((0, 0), ampm, font=f_a)
    text(gx + cw + 18, y + hc - ab[3], ampm, f_a, SAGE_DEEP,
         sh=DAY_SH, so=DAY_SO)
    y += hc + gap
    centered(LX + LW / 2, y - tw, wk, f_w, INK, sh=DAY_SH, so=DAY_SO)
    y += hw + gap
    centered(LX + LW / 2, y - td, dt, f_d, SOFT, sh=DAY_SH, so=DAY_SO)

    # ---------- LEFT: weather ----------
    wy = M + ph_h + 44
    panel(LX, wy, LW, 300)
    # the three left lines share one ink edge, not one draw x (at
    # 148px the temp's side bearings pushed it visibly right --
    # Boss, 2026-11-29)
    def inkx(x, s, f):
        return x - d.textbbox((0, 0), s, font=f)[0]

    f_wp = font(T_SMALL, rounded=True)
    text(inkx(LX + 44, "WYOMING, PA", f_wp), wy + 26, "WYOMING, PA",
         f_wp, SOFT, sh=DAY_SH, so=DAY_SO)
    if wx:
        # temp + condition centered under the WYOMING label, shifted
        # right off the panel edge (Boss, 2026-11-29)
        f_tmp = font(148, rounded=True)
        centered(LX + 215, wy + 66, f"{wx[0]}°", f_tmp, SAGE_DEEP,
                 sh=DAY_SH, so=DAY_SO)
        f_cd = font(T_BODY, rounded=True, bold=False)
        centered(LX + 215, wy + 228, wx[1], f_cd, INK, sh=DAY_SH,
                 so=DAY_SO)
        hilo = f"Hi {wx[2]}° · Lo {wx[3]}°"
        f_hl = fit(hilo, T_BODY, 330, rounded=True, bold=False)
        text(LX + LW - 42 - d.textlength(hilo, font=f_hl), wy + 228,
             hilo, f_hl, SOFT, sh=DAY_SH, so=DAY_SO)
        if len(wx) > 7:
            night = False
            if wx[4] and wx[5]:
                night = not (wx[5] <= now < wx[4])
            conditions_art(img, over, LX + 578, wy + 138,
                           art_kind(wx[6]), night, wx[7] >= 12)
    else:
        f_tmp = font(148, rounded=True)
        centered(LX + 215, wy + 66, "--°", f_tmp, SAGE_DEEP,
                 sh=DAY_SH, so=DAY_SO)
        text(LX + 46, wy + 224, "Weather unavailable", font(50), SOFT,
             sh=DAY_SH, so=DAY_SO)

    # ---------- LEFT: portrait ----------
    # Leather backing, photo stitched on (Boss, 2026-11-29).
    py = wy + 300 + 46
    ph = H - M - py
    THREAD = (224, 198, 154)
    np = None if portrait_off() else now_playing()
    if portrait_off():
        pass
    elif np is not None:
        _tile = np_panel_tile(theme, np)
        img.paste(_tile, (LX - NP_PAD, py - NP_PAD), _tile)
    else:
        leather_panel(img, theme, LX, py, LW, ph)
        stitched(LX, py, LW, ph, inset=30, color=THREAD)
        av = None
        try:
            av = Image.open(os.path.join(
                HOME, "board",
                "avatar_photo_" + ("night" if theme == "dark" else "day")
                + ".webp")).convert("RGB")
        except Exception:
            av = None
        if av is not None:
            # the photo print: cream border, its stitch ring drawn on
            # the same transparent canvas so the whole keepsake tilts
            # together by a degree and a bit. The print's corners are
            # rounded (Boss, 2026-12-07): photo masked at radius 40,
            # the cream backing rounded concentrically at 40 + bw_.
            bw_ = 16
            ow_, oh_ = av.width + bw_ * 2, av.height + bw_ * 2
            mg = 44
            cv = Image.new("RGBA", (ow_ + mg * 2, oh_ + mg * 2), (0, 0, 0, 0))
            cvd = ImageDraw.Draw(cv)
            cvd.rounded_rectangle([mg, mg, mg + ow_ - 1, mg + oh_ - 1],
                                  radius=40 + bw_,
                                  fill=(240, 234, 218, 255))
            rad_mask = Image.new("L", (av.width, av.height), 0)
            ImageDraw.Draw(rad_mask).rounded_rectangle(
                [0, 0, av.width - 1, av.height - 1], radius=40, fill=255)
            cv.paste(av, (mg + bw_, mg + bw_), rad_mask)
            sx0, sy0 = mg - 24, mg - 24
            sx1, sy1 = mg + ow_ + 24, mg + oh_ + 24
            dash, gap = 26, 16
            xx = sx0 + 30
            while xx < sx1 - 30:
                cvd.line([xx, sy0, min(xx + dash, sx1 - 30), sy0],
                         fill=THREAD + (235,), width=5)
                cvd.line([xx, sy1, min(xx + dash, sx1 - 30), sy1],
                         fill=THREAD + (235,), width=5)
                xx += dash + gap
            yy = sy0 + 30
            while yy < sy1 - 30:
                cvd.line([sx0, yy, sx0, min(yy + dash, sy1 - 30)],
                         fill=THREAD + (235,), width=5)
                cvd.line([sx1, yy, sx1, min(yy + dash, sy1 - 30)],
                         fill=THREAD + (235,), width=5)
                yy += dash + gap
            sh2 = Image.new("RGBA", cv.size, (0, 0, 0, 0))
            shd2 = ImageDraw.Draw(sh2)
            shd2.rounded_rectangle([mg, mg, mg + ow_ - 1, mg + oh_ - 1],
                                   radius=40 + bw_, fill=(0, 0, 0, 165))
            sh2 = sh2.filter(ImageFilter.GaussianBlur(16))
            ang = 0.0
            cvr = cv.rotate(ang, resample=Image.BICUBIC, expand=True)
            shr = sh2.rotate(ang, resample=Image.BICUBIC, expand=True)
            pcx, pcy = LX + LW / 2, py + 70 + oh_ / 2
            img.paste(shr, (int(pcx - shr.width / 2 + 10),
                            int(pcy - shr.height / 2 + 16)), shr)
            img.paste(cvr, (int(pcx - cvr.width / 2),
                            int(pcy - cvr.height / 2)), cvr)
            garland_rect(pcx - 316, pcy - 349, 632, 699)
            # a smooth tooled nameplate recess first -- stamping
            # over the grain is what made the name hard to read --
            # then a crisp deboss: bright lip 2px below, near-black
            # groove on top
            plate = Image.new("RGBA", (LW - 150, 236), (0, 0, 0, 0))
            pd_ = ImageDraw.Draw(plate)
            pd_.rounded_rectangle([0, 0, LW - 151, 235], radius=40,
                                  fill=(43, 26, 16, 96))
            plate = plate.filter(ImageFilter.GaussianBlur(10))
            img.paste(plate, (LX + 75, py + 838), plate)

            def debossed(cxx, yy, s, f, dark, lite):
                wtxt = d.textlength(s, font=f)
                d.text((cxx - wtxt / 2, yy + 2), s, font=f, fill=lite)
                d.text((cxx - wtxt / 2, yy), s, font=f, fill=dark)
            debossed(LX + LW / 2, py + 866, "SECUNDO",
                     font(84, rounded=True), (28, 17, 10), (224, 188, 132))
            debossed(LX + LW / 2, py + 866 + 112, "your muse, on duty",
                     font(46, rounded=True), (40, 25, 15), (206, 168, 114))
        else:
            centered(LX + LW / 2, py + ph * 0.24, "S", font(360, rounded=True), CREAM)
            centered(LX + LW / 2, py + ph * 0.60, "SECUNDO", font(84, rounded=True), CREAM)
            centered(LX + LW / 2, py + ph * 0.60 + 118, "your muse, on duty", font(46, rounded=True), (232, 238, 220))
    if recipe:
        # ----- RECIPE MODE: left + center merge into one card -----
        X0 = MX
        WD = MW + GAP + RW
        BURG_T = (116, 44, 52)
        BURG_B = (72, 25, 33)
        GOLD = (240, 205, 150)
        panel(X0, M, WD, H - 2 * M, BURG_T, BURG_B, radius=48,
              grad=(0.0, 1.0))
        garland(X0, M, WD, seed=9)
        bubbles(X0, M, [(WD - 70, (H - 2 * M) - 64, 20)])
        # DINNER TIME sits inside a cream corner TAG that
        # envelops it, like the label on a real recipe card
        # (Boss, 2026-11-29): the earlier feathered wash read as
        # a stray shadow and contained nothing. DT shrinks to
        # tag-label size; the dish beside it is the headline.
        f_dt = font(124, rounded=True)
        dt_w = int(d.textlength("DINNER TIME", font=f_dt))
        dt_bb = d.textbbox((0, 0), "DINNER TIME", font=f_dt)
        tag_w = 44 + dt_w + 56
        tag_h = 30 + (dt_bb[3] - dt_bb[1]) + 36
        ink_bot = M + 30 + (dt_bb[3] - dt_bb[1])
        # layered like real card stock (Boss, 2026-11-29): the
        # sage plate slides out from UNDER the cream tag -- the
        # tag keeps its rounded right side and floats on a drop
        # shadow that falls across the sage, the plate tucked
        # beneath it and running to the right corner
        plate_x = X0 + tag_w - 70
        plate_w = (X0 + WD) - plate_x
        plate = Image.new("RGBA", (plate_w, tag_h), (0, 0, 0, 0))
        pdg = ImageDraw.Draw(plate)
        for yy in range(0, tag_h, 4):
            c = lerp((112, 130, 94), (86, 104, 70), yy / tag_h)
            pdg.rectangle([0, yy, plate_w, yy + 4], fill=c + (255,))

        def gold_rule(ii, rr, col, wd_):
            t_ = ii
            b_ = tag_h - 1 - ii
            r_ = plate_w - 1 - ii
            # the runs carry on left, THROUGH behind the tag, so
            # where the tag's rounded corner curves away the
            # lines show through the notch instead of cutting
            # off short of it (Boss, 2026-11-30)
            l_ = 6
            pdg.line([l_, t_, r_ - rr, t_], fill=col, width=wd_)
            pdg.arc([r_ - 2 * rr, t_, r_, t_ + 2 * rr], start=-90,
                    end=0, fill=col, width=wd_)
            pdg.line([r_, t_ + rr, r_, b_ - rr], fill=col, width=wd_)
            pdg.arc([r_ - 2 * rr, b_ - 2 * rr, r_, b_], start=0,
                    end=90, fill=col, width=wd_)
            pdg.line([l_, b_, r_ - rr, b_], fill=col, width=wd_)

        gold_rule(0, 40, GOLD, 5)
        gold_rule(9, 32, (240, 244, 232), 2)
        pmask = Image.new("L", plate.size, 0)
        ImageDraw.Draw(pmask).rounded_rectangle(
            [0, 0, plate_w - 1, tag_h - 1], radius=48, fill=255)
        plate.putalpha(pmask)
        img.paste(plate, (plate_x, M), plate)
        # the tag's drop shadow, then the tag itself. The
        # shadow lives on a PADDED canvas: drawn at tile size,
        # the blur clipped at the tile's edge and left harsh
        # cuts around the corners (Boss, 2026-11-29). Stronger
        # now, too -- it has to sell the plate sliding under.
        PAD = 40
        tsh = Image.new("RGBA", (tag_w + 2 * PAD, tag_h + 2 * PAD),
                        (0, 0, 0, 0))
        ImageDraw.Draw(tsh).rounded_rectangle(
            [PAD, PAD, PAD + tag_w - 1, PAD + tag_h - 1],
            radius=46, fill=(0, 0, 0, 170))
        tsh = tsh.filter(ImageFilter.GaussianBlur(14))
        img.paste(tsh, (X0 + 11 - PAD, M + 10 - PAD), tsh)
        tag = Image.new("RGBA", (tag_w, tag_h), (0, 0, 0, 0))
        tdg = ImageDraw.Draw(tag)
        for yy in range(0, tag_h, 4):
            c = lerp((243, 235, 217), (229, 216, 191), yy / tag_h)
            tdg.rectangle([0, yy, tag_w, yy + 4], fill=c + (255,))
        tmask = Image.new("L", tag.size, 0)
        ImageDraw.Draw(tmask).rounded_rectangle(
            [0, 0, tag_w - 1, tag_h - 1], radius=46, fill=255)
        tag.putalpha(tmask)
        img.paste(tag, (X0, M), tag)
        stitched(X0, M, tag_w, tag_h, inset=13,
                 color=(150, 84, 76))
        text(X0 + 44 - dt_bb[0], M + 30 - dt_bb[1], "DINNER TIME",
             f_dt, (104, 32, 42))
        ix = X0 + 64
        RD = recipe_data()
        dish = RD["dish"] if RD else "Skillet Turkey Meatballs"
        f_dish = fit(dish, 126, WD - tag_w - 120, rounded=True,
                     display=True)
        dish_w = int(d.textlength(dish, font=f_dish))
        dish_bb = d.textbbox((0, 0), dish, font=f_dish)
        # dish title centered in the sage segment, BASELINE
        # aligned with the tag's DINNER TIME. It used to align
        # ink bottoms, which floated the baseline up by the
        # depth of any descender or comma in the title (the
        # Teriyaki 'y' cost 23px -- Boss, 2026-11-30)
        dish_y = (M + 30 - dt_bb[1]) + f_dt.getmetrics()[0] \
            - f_dish.getmetrics()[0]
        text(X0 + tag_w + (WD - tag_w - dish_w) / 2 - dish_bb[0],
             dish_y, dish, f_dish, (240, 244, 232))
        rsub = RD["subtitle"] if RD else "Weeknight skillet \u00b7 serves 2 \u00b7 on the table at 6:00 PM"
        f_sub = fit(rsub, 70, WD - 128, rounded=True, bold=False,
                    weight="thin")
        sbb = d.textbbox((0, 0), rsub, font=f_sub)
        # centered in the gap between the masthead band and the
        # section headers (Boss, 2026-11-29: it crowded
        # INGREDIENTS / THE METHOD where it sat)
        gap_top = M + tag_h + 8
        gap_bot = M + 292
        sub_y = (gap_top + (gap_bot - gap_top
                            - (sbb[3] - sbb[1])) / 2 - sbb[1])
        text(ix, sub_y, rsub, f_sub, (240, 244, 232))
        text(ix, M + 278, "INGREDIENTS", font(68, rounded=True),
             (238, 243, 228))
        ings = RD["ingredients"] if RD else ["Ground turkey, 1 lb of the 2", "Panko, half a cup",
                "Egg, 1, beaten", "Italian seasoning, 1 tsp",
                "Garlic, 2 cloves, minced",
                "Compound garlic butter, 2 tbsp",
                "Frozen broccoli, the 12 oz bag",
                "Mozzarella balls, the last of them",
                "Olive oil, for the pan", "Salt & pepper, to taste"]
        # the column auto-scales (Boss, 2026-11-30): a recipe
        # carrying more ingredients than fit at full size steps
        # the type down until the last row's ink clears the
        # timeline -- floor 54px, still readable across a room
        parsed = []
        for ing in ings:
            if isinstance(ing, (list, tuple)):
                name = ing[0]
                loc = ing[1] if len(ing) > 1 else None
            else:
                name, loc = ing, None
            # everything after the first comma drops to an
            # indented second line in smaller, softer type, so
            # the title keeps its full size even beside a pill
            # (Boss, 2026-11-29)
            title, det = name, None
            if ", " in name:
                title, det = name.split(", ", 1)
            parsed.append((title, det, loc))
        T_SIZE, D_SIZE = 84, 54
        while T_SIZE > 54 and parsed:
            rd_ = T_SIZE + D_SIZE + 14
            rp_ = T_SIZE + 24
            adv = [rd_ if det else rp_ for _t, det, _l in parsed]
            ext = (T_SIZE + 4 + D_SIZE) if parsed[-1][1] else T_SIZE
            if 388 + sum(adv) - adv[-1] + ext <= 1752:
                break
            T_SIZE -= 6
            D_SIZE = int(T_SIZE * 0.64)
        row_d = T_SIZE + D_SIZE + 14
        row_p = T_SIZE + 24
        iy = M + 388
        f_loc = font(max(30, int(T_SIZE * 0.43)), rounded=True)
        pill_r = max(19, int(T_SIZE * 0.29))
        for title, det, loc in parsed:
            leaf(ix + 6, iy + 36 - (84 - T_SIZE), 44, CREAM)
            pw = (d.textlength(loc, font=f_loc) + 36) if loc else 0
            f_ing = fit(title, T_SIZE, 950 - (pw + 16 if pw else 0),
                        rounded=True, bold=False)
            text(ix + 66, iy, title, f_ing, (240, 244, 232))
            if loc:
                # the location rides in a pill after the title,
                # ink-centered on the title (Boss, 2026-11-29)
                px0 = ix + 66 + d.textlength(title, font=f_ing) + 16
                tbb = d.textbbox((0, 0), title, font=f_ing)
                cy = iy + (tbb[1] + tbb[3]) / 2
                d.rounded_rectangle([px0, cy - pill_r, px0 + pw,
                                     cy + pill_r], radius=pill_r,
                                    fill=location_color(loc))
                lb = d.textbbox((0, 0), loc, font=f_loc)
                text(px0 + pw / 2 - (lb[0] + lb[2]) / 2,
                     cy - (lb[1] + lb[3]) / 2,
                     loc, f_loc, (240, 244, 232))
            if det:
                text(ix + 102, iy + T_SIZE + 4, det,
                     fit(det, D_SIZE, 900, rounded=True, bold=False),
                     (224, 216, 196))
                iy += row_d
            else:
                iy += row_p
        sx = X0 + 1080
        text(sx, M + 278, "THE METHOD", font(68, rounded=True),
             (238, 243, 228))
        steps = RD["steps"] if RD else [(1040, "5:20", "Mix turkey, panko, egg, Italian seasoning, garlic and salt until just combined."),
                 (1048, "5:28", "Roll 16 meatballs, golf-ball size. Damp hands keep the mix from sticking."),
                 (1056, "5:36", "Sear in olive oil over medium-high, turning, until browned all over, 8 to 10 minutes."),
                 (1066, "5:46", "Drop the heat, add the garlic butter, and baste until they hit 165°F inside."),
                 (1072, "5:52", "Steam the broccoli while the meatballs rest — bright green, still with bite."),
                 (1080, "6:00", "Plate it up. Mozzarella dots on top if you're feeling fancy.")]
        steps = steps[:12]
        now_min = now.hour * 60 + now.minute
        cur = -1
        for i, (mins, _t, _x) in enumerate(steps):
            if now_min >= mins:
                cur = i
        # rounds of six, synced to the cooking timeline
        # (Boss, 2026-11-30): the round on show holds the
        # current step -- when step 6 is expected complete and
        # step 7's time arrives, the board flips to 7-12 alone
        PER = 6
        page = max(cur, 0) // PER if len(steps) > PER else 0
        first = page * PER
        shown = steps[first:first + PER]
        f_step = font(68, rounded=True, bold=False)
        f_num = font(58, rounded=True)
        sy = M + 384
        for j, (mins, tstr, txt) in enumerate(shown):
            words = txt.split()
            lines, cur_l = [], ""
            for w_ in words:
                t2 = (cur_l + " " + w_).strip()
                if d.textlength(t2, font=f_step) <= (X0 + WD - 64) - (sx + 118) or not cur_l:
                    cur_l = t2
                else:
                    lines.append(cur_l)
                    cur_l = w_
            if cur_l:
                lines.append(cur_l)
            if first + j == cur:
                # the plate HUGS the text: its bottom is the wrapped
                # block's measured ink bottom + pad, never a fixed
                # height (the fixed sy+192 plate sliced through the
                # second line's ink -- measured bottom is ~sy+215.
                # Boss, 2026-11-29). Caps keep it off the next row
                # and off the timeline for freak-descender texts.
                tb, ly_m = 0, sy + 62
                for ln in lines[:2]:
                    tb = max(tb, ly_m + d.textbbox((0, 0), ln,
                                                   font=f_step)[3])
                    ly_m += 74
                pb = min(tb + 20, sy + 206, M + 1752)
                d.rounded_rectangle(
                    [sx - 28, sy - 16, X0 + WD - 40, pb], radius=28,
                    fill=lerp(BURG_B, (10, 4, 6), 0.5),
                    outline=lerp(BURG_B, CREAM, 0.3), width=2)
            cx, cy = sx + 46, sy + 46
            d.ellipse([cx - 46, cy - 46, cx + 46, cy + 46], fill=(233, 220, 196))
            # ink-center the numeral in its badge (a hardcoded offset
            # left the numbers visibly off-center -- Boss, 2026-11-29)
            nb = d.textbbox((0, 0), str(first + j + 1), font=f_num)
            d.text((cx - (nb[0] + nb[2]) / 2, cy - (nb[1] + nb[3]) / 2),
                   str(first + j + 1), font=f_num, fill=(110, 38, 46))
            # the step time is a label, not the headline: it stays
            # small so the step text itself carries the row
            text(sx + 118, sy + 2, tstr, font(56, rounded=True),
                 GOLD)
            ly2 = sy + 52
            for ln in lines[:2]:
                text(sx + 118, ly2, ln, f_step, (240, 244, 232))
                ly2 += 74
            sy += 232
        ty = H - M - 274
        plan = RD["plan"] if RD else [("5:20", "Mix & roll"), ("5:36", "Sear"),
                ("5:46", "Garlic butter"), ("6:00", "Plate it up")]
        ly3 = ty + 148
        d.line([ix + 70, ly3, X0 + WD - 134, ly3],
               fill=lerp(BURG_B, CREAM, 0.5), width=4)
        # when the steps paginate, the plan point where the
        # next round appears keeps its dot like every other
        # point -- it just carries a brown dot at its center
        # (Boss, 2026-11-30)
        fi = None
        if len(steps) > PER:
            flip_s = steps[PER][1]
            for i, (tstr, _l) in enumerate(plan):
                if tstr == flip_s:
                    fi = i
                    break
            if fi is None:
                def _pm(s):
                    hh, mm = s.split(":")
                    return (int(hh) % 12) * 60 + int(mm)

                fi = len(plan) - 1
                for i, (tstr, _l) in enumerate(plan):
                    if _pm(tstr) >= _pm(flip_s):
                        fi = i
                        break
        for i, (tstr, lab) in enumerate(plan):
            px = ix + 70 + int((WD - 268) * i / (len(plan) - 1))
            d.ellipse([px - 17, ly3 - 17, px + 17, ly3 + 17], fill=CREAM)
            if i == fi:
                d.ellipse([px - 8, ly3 - 8, px + 8, ly3 + 8],
                          fill=(92, 52, 36))
            centered(px, ly3 - 112, tstr, font(68, rounded=True),
                     GOLD)
            f_lab = fit(lab, 62, 560, rounded=True, bold=False)
            lw_ = d.textlength(lab, font=f_lab)
            if i == 0:
                text(ix + 60, ly3 + 32, lab, f_lab, (240, 244, 232))
            elif i == len(plan) - 1:
                text(int(X0 + WD - 134 - lw_), ly3 + 32, lab, f_lab,
                     (240, 244, 232))
            else:
                centered(px, ly3 + 32, lab, f_lab, (240, 244, 232))
    else:
        panel(MX, M, MW, H - 2 * M, PANEL_T, PANEL_B, radius=48)
        leaf(MX + 56, M + 84, 54, CRIMSON if xmas else SAGE_DEEP)
        text(MX + 128, M + 44, "THE DAY", font(72, display=True),
             SAGE_DEEP, sh=DAY_SH, so=DAY_SO)
        text(MX + 56, M + 122, day_title(),
             fit(day_title(), T_TITLE, MW - 112, rounded=True), INK,
             sh=DAY_SH, so=DAY_SO)
        d.line([MX + 56, M + 222, MX + MW - 56, M + 222], fill=LINE, width=4)
        d.line([MX + 56, M + 234, MX + MW - 56, M + 234], fill=LINE, width=2)
        y = M + 272
        # the highlight follows the listed times (see current_hl)
        rows = day_schedule()
        hl = current_hl(rows, now)
        # rows must END inside the panel, not just start there:
        # the old budget (1720 // n, floored at 176) let the last
        # rows fall off the bottom from 10 rows up -- the 11-item
        # trip-prep list lost its last row entirely (2026-12-07).
        # Budget the span as (n-1) gaps plus the last row's own
        # height (~165: note baseline at +104, ink to ~+159).
        # Past a dozen rows even that pitch (~110) is smaller than a
        # two-line row's content, and subs collide with the next
        # title (16-row list, 2026-12-11) -- so dense lists switch
        # to a compact geometry: pill, title and note all shrink,
        # keeping one clean line-pair per task at any count.
        compact = len(rows) > 12
        if len(rows) <= 8:
            rh = 196
        elif compact:
            rh = max(104, 1555 // (len(rows) - 1))
        else:
            rh = max(110, 1555 // (len(rows) - 1))
        if compact:
            p_top, p_bot, p_cx, p_cy, pill_r = 24, 74, 178, 49, 25
            f_done, f_time = 28, 38
            t_y, t_size = 10, 46
            n_y, n_size = 62, 38
            c_top, c_note, c_plain = 10, 102, 74
            box_pad, box_clamp = 24, 16
            pl_size, pl_half = 30, 21
            strike_t, strike_n = 2, 2
        else:
            p_top, p_bot, p_cx, p_cy, pill_r = 49, 115, 206, 82, 33
            f_done, f_time = 34, 48
            t_y, t_size = 26, T_TITLE
            n_y, n_size = 104, T_BODY
            c_top, c_note, c_plain = 26, 159, 115
            box_pad, box_clamp = 32, 20
            pl_size, pl_half = 38, 27
            strike_t, strike_n = 3, 2
        for i, (t, title, note, place, done) in enumerate(rows):
            if i == hl:
                # the box hugs the row's CONTENT (its title, pill
                # and note extents - c_top/c_note/c_plain in the
                # geometry block above), not the row pitch: the old
                # pitch-tall box sat 16 too high and its bottom edge
                # cut through the note at dense pitches (Boss,
                # 2026-12-10). Clamp only at extreme density, where
                # the box centers on the content instead.
                c_bot = c_note if note else c_plain
                box_h = min(c_bot - c_top + box_pad, rh + box_clamp)
                box_top = y + (c_top + c_bot) // 2 - box_h // 2
                panel(MX + 28, box_top, MW - 56, box_h, PANEL_DEEP, HL_B,
                      radius=30, sheen=True)
                d.rounded_rectangle([MX + 28, box_top, MX + 40,
                                     box_top + box_h],
                                    radius=6,
                                    fill=CRIMSON if xmas else OLIVE)
            # Done styling (Maddy's spec, relayed by Boss 2026-12-10;
            # fade deepened to 0.5 by Boss the same evening): a
            # completed task stays on the board, faded to ~0.5
            # opacity and struck through with a thin line; the green
            # COMPLETED pill stays as the status marker, at FULL
            # strength - the fade never touches the tag (Boss,
            # 2026-12-11). The fade blends the row's ink colors 50%
            # toward the row's own background (paper, or the
            # highlight panel).
            row_bg = PANEL_DEEP if i == hl else PAPER

            def faded(c):
                if not done:
                    return c
                return tuple(round(c[k] + (row_bg[k] - c[k]) * 0.50)
                             for k in range(3))

            d.rounded_rectangle([MX + 56, y + p_top, MX + 56 + (p_cx - 56) * 2, y + p_bot], radius=pill_r,
                                fill=PANEL_DEEP if i != hl else PILL_HL,
                                outline=LINE, width=2)
            if done:
                # a completed row says so on its pill, in a green
                # that stays legible on either theme (Boss, 2026-12-08)
                # - done wins over the time: a timed row that is done
                # shows COMPLETED, not its time (Boss, 2026-12-10;
                # before this, `if t` ran first and timed done rows
                # kept showing their times)
                f_t, s_t = font(f_done, rounded=True), "COMPLETED"
                c_t = (46, 150, 78) if theme == "light" else (126, 216, 150)
            elif t:
                f_t, s_t, c_t = font(f_time, rounded=True), t, SAGE_DEEP
            else:
                f_t, s_t, c_t = font(f_done, rounded=True), "ANYTIME", SOFT
            bb = d.textbbox((0, 0), s_t, font=f_t)
            _shadow_text(MX + p_cx - (bb[0] + bb[2]) / 2,
                         y + p_cy - (bb[1] + bb[3]) / 2,
                         s_t, f_t, DAY_SH, 2, 2)
            d.text((MX + p_cx - (bb[0] + bb[2]) / 2,
                    y + p_cy - (bb[1] + bb[3]) / 2),
                   s_t, font=f_t, fill=c_t)
            f_pl = font(pl_size, rounded=True)
            pw = (d.textlength(place, font=f_pl) + 40) if place else 0
            f_tt = fit(title, t_size,
                       MW - 448 - (pw + 16 if pw else 0), rounded=True)
            text(MX + 392, y + t_y, title, f_tt, faded(INK), sh=DAY_SH,
                 so=DAY_SO)
            if done:
                tb = d.textbbox((MX + 392, y + t_y), title, font=f_tt)
                cy = (tb[1] + tb[3]) // 2
                tw = d.textlength(title, font=f_tt)
                d.line([MX + 386, cy, MX + 398 + tw, cy],
                       fill=faded(INK), width=strike_t)
            if place:
                tb = d.textbbox((0, 0), title, font=f_tt)
                px = MX + 392 + d.textlength(title, font=f_tt) + 16
                pcy = y + t_y + (tb[1] + tb[3]) / 2
                d.rounded_rectangle([px, pcy - pl_half, px + pw, pcy + pl_half],
                                    radius=pl_half, fill=faded(PLACE_BG))
                pb = d.textbbox((0, 0), place, font=f_pl)
                _shadow_text(px + pw / 2 - (pb[0] + pb[2]) / 2,
                             pcy - (pb[1] + pb[3]) / 2,
                             place, f_pl, DAY_SH, 2, 2)
                d.text((px + pw / 2 - (pb[0] + pb[2]) / 2,
                        pcy - (pb[1] + pb[3]) / 2),
                       place, font=f_pl, fill=faded((240, 244, 232)))
            f_nt = fit(note, n_size, MW - 448, rounded=False, bold=False)
            text(MX + 392, y + n_y, note, f_nt, faded(SOFT), sh=DAY_SH,
                 so=DAY_SO)
            if done and note:
                nb = d.textbbox((MX + 392, y + n_y), note, font=f_nt)
                cy = (nb[1] + nb[3]) // 2
                nw = d.textlength(note, font=f_nt)
                d.line([MX + 386, cy, MX + 398 + nw, cy],
                       fill=faded(SOFT), width=strike_n)
            y += rh
        ry = M
        pan = pantry_alerts()
        has_pan = bool(pan and (pan.get("use_soon") or pan.get("meal_flags")
                                or pan.get("forgotten")))
        # a pantry_spotlight in the day outline takes over the
        # pantry box for the night (Boss, 2026-12-08: the cookie
        # dedication) -- same slot, same geometry, its own words
        spot = (day_outline() or {}).get("pantry_spotlight") or {}
        show_pan = has_pan or bool(spot)
        gh = 820 if show_pan else 1040
        # one continuous gradient down the whole right column, so the two
        # sage boxes read as a single column of green, not two restarts
        colf = lambda yy: (yy - M) / (H - 2 * M)
        panel(RX, ry, RW, gh, SAGE_T, SAGE_B, radius=48,
              grad=(colf(ry), colf(ry + gh)))
        garland(RX, ry, RW, seed=4)
        bubbles(RX, ry, [(RW - 110, 74, 26), (RW - 52, 130, 16),
                         (RW - 70, gh - 64, 20)])
        leaf(RX + 56, ry + 84, 54, CRIMSON if xmas else SAGE_DEEP)
        text(RX + 128, ry + 44, "RIGHT NOW", font(72, display=True),
             (238, 243, 228))
        label, head, lines, next_up = now_block(now.hour)
        text(RX + 56, ry + 170, label, font(T_SMALL, rounded=True), (238, 243, 228))
        text(RX + 56, ry + 234, head, font(98, display=True), CREAM)
        # one size for the whole block: fit the longest line once, so
        # sibling lines never render at mismatched sizes
        ls = 54
        while ls > 40 and any(d.textlength(ln, font=font(ls, rounded=True, bold=False)) > RW - 112 for ln in lines):
            ls -= 2
        f_lines = font(ls, rounded=True, bold=False)
        ly = ry + 384
        for ln in lines:
            text(RX + 56, ly, ln, f_lines, (240, 244, 232))
            ly += int(ls * 1.55)
        plines = []
        if has_pan:
            for fl in (pan.get("meal_flags") or [])[:2]:
                plines.append((f"{fl['when']}: {fl['item']} is "
                               f"{fl['status']}", (240, 205, 150)))
            # forgotten items next, three of them (Boss, 2026-12-11:
            # at least three in the box, not the old one-a-day pick);
            # legacy pantry.json files carried a single dict -- wrap
            fo = pan.get("forgotten") or []
            if isinstance(fo, dict):
                fo = [fo]
            for fi in fo[:3]:
                plines.append((f"Forgotten: {fi['item']} — "
                               f"{fi['location'].lower()}",
                               (240, 244, 232)))
            us = pan.get("use_soon") or []
            if us and len(plines) < 5:
                ed = us[0].get("exp_date") or ""
                try:
                    edt = datetime.strptime(ed, "%Y-%m-%d").date()
                    tdy = datetime.now().date()
                    if edt < tdy:
                        desc = " — past its date"
                    elif edt == tdy:
                        desc = " — today"
                    else:
                        desc = " — by " + edt.strftime("%b ") + str(edt.day)
                except Exception:
                    desc = ""
                s = "Use soon: " + us[0]["item"] + desc
                if len(us) > 1:
                    s += f" +{len(us) - 1} more"
                plines.append((s, (240, 205, 150)))
        ry += gh + 36
        dh = 700 if show_pan else H - M - ry
        panel(RX, ry, RW, dh, SAGE_T, SAGE_B, radius=48,
              grad=(colf(ry), colf(ry + dh)))
        garland(RX, ry, RW, seed=8)
        bubbles(RX, ry, [(RW - 90, dh - 80, 24), (66, 84, 18)])
        text(RX + 56, ry + 40, "TONIGHT'S DINNER", font(48, display=True), (238, 243, 228))
        # the dish title shrinks to fit the box (Boss, 2026-12-06):
        # at a fixed 98px a long title ran off the panel edge
        _dish = day_dinner()["dish"]
        text(RX + 56, ry + 104, _dish,
             fit(_dish, 98, RW - 112, display=True, min_size=28), CREAM)
        menu = day_dinner()["menu"]
        my = ry + 226
        for _mi, mitem in enumerate(menu):
            if xmas:
                bauble(RX + 82, my + 30, 16,
                       CRIMSON if _mi % 2 == 0 else GOLDX)
            else:
                leaf(RX + 62, my + 32, 40, CREAM)
            text(RX + 124, my, mitem,
                 fit(mitem, 58, RW - 180, rounded=True), (240, 244, 232))
            my += 80
        d.line([RX + 56, ry + 506, RX + RW - 56, ry + 506],
               fill=lerp(SAGE_B, CREAM, 0.35), width=3)
        strip = day_dinner()["strip"]
        text(RX + 56, ry + 540, strip,
             fit(strip, T_BODY, RW - 112, rounded=True, bold=False), (240, 244, 232))
        serves = day_dinner()["serves"]
        f_sv = fit(serves, T_BODY, RW - 112, rounded=True, bold=False)
        text(RX + 56, ry + dh - 96, serves, f_sv, (232, 238, 220))
        if show_pan:
            ry += dh + 36
            ph = H - M - ry
            panel(RX, ry, RW, ph, SAGE_T, SAGE_B, radius=48,
                  grad=(colf(ry), colf(ry + ph)))
            garland(RX, ry, RW, seed=12)
            bubbles(RX, ry, [(RW - 90, ph - 80, 24), (66, 84, 18)])
            leaf(RX + 56, ry + 80, 48, CRIMSON if xmas else SAGE_DEEP)
            if spot:
                text(RX + 124, ry + 40,
                     spot.get("headline", "TONIGHT'S TREAT"),
                     font(50, display=True), (238, 243, 228))
                py_ = ry + 136
                for s in spot.get("lines", [])[:3]:
                    text(RX + 56, py_, s,
                         fit(s, 54, RW - 112, rounded=True, bold=False),
                         (240, 244, 232))
                    py_ += 70
            else:
                text(RX + 124, ry + 40, "PANTRY \u2014 NEEDS A LOOK",
                     font(50, display=True), (238, 243, 228))
                # up to 5 lines (Boss, 2026-12-11: three forgotten
                # items guaranteed room); past 3 lines the box
                # tightens -- smaller type, closer step -- so five
                # still fit the ~400px box
                shown = plines[:5]
                if len(shown) <= 3:
                    py_, pitch, base = ry + 136, 70, 54
                else:
                    py_, pitch, base = ry + 118, 58, 48
                # one size for the whole block: fit the longest
                # line once, so sibling lines never render at
                # mismatched sizes (same rule as the daypart block)
                ls = base
                while ls > 34 and any(
                        d.textlength(s, font=font(ls, rounded=True,
                                                  bold=False)) > RW - 112
                        for s, _c in shown):
                    ls -= 2
                f_box = font(ls, rounded=True, bold=False)
                for s, c in shown:
                    text(RX + 56, py_, s, f_box, c)
                    py_ += pitch
    avail, temp = vitals()
    vt = "musepi \u00b7 main board v0.5"
    if avail: vt += f" \u00b7 memory available {avail} MB"
    if temp: vt += f" \u00b7 cpu {temp:.0f}\u00b0C"
    if xmas:
        # ============ christmas frame: snow + drifts ============
        # (no baked garland across the top — Boss, 2026-12-11: the
        # string lights alone keep the top light and readable.
        # top_garland() stays in the helpers, unused, in case the
        # swags are ever wanted back.)
        r5 = random.Random(21)
        for _ in range(380):
            fx, fy = r5.randrange(W), r5.randrange(H)
            fr = r5.choice([2, 2, 3, 3, 4, 5])
            do.ellipse([fx - fr, fy - fr, fx + fr, fy + fr],
                       fill=(255, 255, 255, r5.randrange(26, 80)))
        if theme == "light":
            # drifts only by day: the night tint would turn them peach
            for gx in range(-20, W, 90):
                r = r5.randrange(40, 65)
                do.ellipse([gx - r, H - 30, gx + r, H + 16],
                           fill=(252, 252, 250, 235))
    fw = font(32, rounded=True)
    centered(W / 2, H - 76, vt, fw, SOFT, sh=DAY_SH, so=DAY_SO)
    img = Image.alpha_composite(img.convert("RGBA"), over).convert("RGB")
    img = night_tint(img, theme)
    # theme_now is the board's theme contract, written on EVERY
    # render: lightsd reads it in season, portraitd reads it all
    # year (both pre-tint their colors the way this render does).
    try:
        with open(THEME_NOW, "w") as f:
            f.write(theme)
    except Exception:
        pass
    img.save(OUT)
    return OUT

def sway_env():
    env = dict(os.environ)
    for d in XDG_DIRS:
        socks = glob.glob(os.path.join(d, "sway-ipc.*.sock"))
        if socks:
            env["XDG_RUNTIME_DIR"] = d
            env["SWAYSOCK"] = socks[0]
            break
    else:
        env["XDG_RUNTIME_DIR"] = XDG_DIRS[0]
    env.setdefault("WAYLAND_DISPLAY", "wayland-1")
    return env

def show():
    env = sway_env()
    subprocess.run(["swaymsg", "workspace", "1"], env=env, capture_output=True)
    subprocess.Popen(["swaybg", "-i", OUT, "-m", "fill"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

if __name__ == "__main__":
    th = "auto"
    if "--theme" in sys.argv:
        th = sys.argv[sys.argv.index("--theme") + 1]
    rc = None
    if "--recipe" in sys.argv:
        rc = sys.argv[sys.argv.index("--recipe") + 1] == "on"
    pg = None
    if "--page" in sys.argv:
        pg = sys.argv[sys.argv.index("--page") + 1]
    sn = None
    if "--season" in sys.argv:
        sn = sys.argv[sys.argv.index("--season") + 1]
    if "--np-state" in sys.argv:
        print(json.dumps(now_playing()))
        sys.exit(0)
    if "--np-tile" in sys.argv:
        print(np_tile_update(theme=th))
        sys.exit(0)
    print("rendered (%s):" % th,
          render(theme=th, recipe=rc, page=pg, season=sn))
    if "--show" in sys.argv: show()
