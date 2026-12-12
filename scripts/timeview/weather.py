"""Weather for the sun-arc board (Boss, 2026-12-11): the sky
answers to the weather. Overcast greys the day; rain streaks;
storms darken with heavy rain and cloud banks; lightning storms
flash with a bolt; snow falls on a pale grey day; blizzards fall
harder. Conditions are keyed to Open-Meteo WMO codes — the same
feed the production board's weather cache already carries — so
graduation is a lookup, not a redesign."""

import math
import random

# grey: 0..1 desaturation of the sky palette · bright: palette
# multiplier · sun: big-sun strength multiplier · sun_rad: its
# radius multiplier (clouds diffuse it) · cloud: 0..1 bank depth
# rain/snow: particle counts · bolt: lightning possible
CONDITIONS = {
    "clear":    dict(grey=0.00, bright=1.00, sun=1.00, sun_rad=1.00,
                     cloud=0.00, rain=0, snow=0, bolt=False),
    "overcast": dict(grey=0.55, bright=0.92, sun=0.22, sun_rad=1.55,
                     cloud=0.35, rain=0, snow=0, bolt=False),
    "rain":     dict(grey=0.62, bright=0.76, sun=0.07, sun_rad=1.60,
                     cloud=0.55, rain=380, snow=0, bolt=False),
    "storm":    dict(grey=0.50, bright=0.54, sun=0.00, sun_rad=1.60,
                     cloud=0.90, rain=950, snow=0, bolt=False),
    "thunder":  dict(grey=0.50, bright=0.54, sun=0.00, sun_rad=1.60,
                     cloud=0.90, rain=950, snow=0, bolt=True),
    "snow":     dict(grey=0.50, bright=1.07, sun=0.30, sun_rad=1.40,
                     cloud=0.30, rain=0, snow=240, bolt=False),
    "blizzard": dict(grey=0.55, bright=0.96, sun=0.12, sun_rad=1.50,
                     cloud=0.60, rain=0, snow=720, bolt=False),
}

_WMO = {0: "clear", 1: "clear", 2: "clear", 3: "overcast",
        45: "overcast", 48: "overcast",
        51: "rain", 53: "rain", 55: "rain", 56: "rain", 57: "rain",
        61: "rain", 63: "rain", 66: "rain", 67: "rain",
        80: "rain", 81: "rain",
        65: "storm", 82: "storm",
        71: "snow", 73: "snow", 77: "snow", 85: "snow", 86: "snow",
        75: "blizzard",
        95: "thunder", 96: "thunder", 99: "thunder"}


def from_wmo(code):
    return _WMO.get(int(code), "clear")


def greyify(color, grey, bright):
    lum = 0.299 * color[0] + 0.587 * color[1] + 0.114 * color[2]
    return tuple(max(0, min(255, int(
        (c + (lum - c) * grey) * bright))) for c in color)


def _soft_disc(rad, power, color, alpha):
    from PIL import Image
    S = 128
    t = Image.new("L", (S, S), 0)
    px = t.load()
    for yy in range(S):
        for xx in range(S):
            r = ((xx - S / 2) ** 2 + (yy - S / 2) ** 2) ** 0.5 / (S / 2)
            if r < 1.0:
                px[xx, yy] = int(255 * (1 - r) ** power)
    t = t.resize((rad * 2, rad * 2), Image.BICUBIC)
    return Image.merge("RGBA", (
        Image.new("L", t.size, color[0]),
        Image.new("L", t.size, color[1]),
        Image.new("L", t.size, color[2]),
        t.point(lambda a: int(a * alpha))))


def draw_clouds(img, when, cond, W, H):
    """Soft cloud banks along the top of the sky, seeded by the
    date so the bank is stable all day. Dark for storms, pale
    grey for overcast/snow."""
    depth = cond["cloud"]
    if depth <= 0:
        return
    rnd = random.Random(when.date().toordinal())
    dark = (44, 46, 58) if cond["bright"] < 0.7 else (168, 174, 184)
    for _ in range(16):
        cx = rnd.uniform(-0.08, 1.08) * W
        cy = rnd.uniform(-0.10, 0.30) * H
        rad = int(rnd.uniform(0.09, 0.20) * W)
        a = depth * rnd.uniform(0.10, 0.24)
        img.alpha_composite(_soft_disc(rad, 1.7, dark, a),
                            (int(cx - rad), int(cy - rad)))


def flash_at(when):
    """Lightning flash state for a render moment: deterministic
    from the 30-second bucket, roughly one bucket in six."""
    bucket = int(when.timestamp() // 30)
    return (bucket * 2654435761) % 6 == 0


def draw_lightning(img, when, W, H, horizon_y):
    """A flash wash over the sky + one jagged bolt to the horizon.
    Bolt shape is seeded by the bucket, so a flash holds still
    inside its 30 s window and is gone the next."""
    from PIL import Image, ImageDraw
    bucket = int(when.timestamp() // 30)
    rnd = random.Random(bucket)
    wash = Image.new("RGBA", (W, H), (206, 214, 255, 52))
    img.alpha_composite(wash)
    x = rnd.uniform(0.15, 0.85) * W
    y = rnd.uniform(0.03, 0.10) * H
    pts = [(x, y)]
    while y < horizon_y - 30:
        y += rnd.uniform(85, 165)
        x += rnd.uniform(-78, 78)
        pts.append((x, min(y, horizon_y - 10)))
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.line(pts, fill=(196, 198, 255, 70), width=30, joint="curve")
    d.line(pts, fill=(220, 222, 255, 130), width=11, joint="curve")
    d.line(pts, fill=(255, 255, 255, 255), width=4, joint="curve")
    # one fork, partway down
    fi = rnd.randrange(2, max(3, len(pts) - 2))
    fx, fy = pts[fi]
    fork = [(fx, fy)]
    for _ in range(3):
        fy += rnd.uniform(60, 110)
        fx += rnd.uniform(30, 95) * rnd.choice([-1, 1])
        fork.append((fx, fy))
    d.line(fork, fill=(220, 222, 255, 110), width=6, joint="curve")
    d.line(fork, fill=(255, 255, 255, 220), width=2, joint="curve")
    img.alpha_composite(layer)


def draw_precip(img, when, cond, W, H):
    """Rain streaks or snowflakes over the whole board, seeded by
    the 30 s bucket so consecutive renders shift — falling, in
    production's render rhythm. Blizzard snow drifts sideways."""
    from PIL import Image, ImageDraw, ImageFilter
    bucket = int(when.timestamp() // 30)
    rnd = random.Random(bucket * 97 + 13)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    if cond["rain"]:
        heavy = cond["rain"] > 600
        for _ in range(cond["rain"]):
            x = rnd.uniform(-40, W)
            y = rnd.uniform(-40, H)
            ln = rnd.uniform(70, 135) if heavy else rnd.uniform(42, 88)
            dx = ln * (0.42 if heavy else 0.27)
            a = int(rnd.uniform(55, 135))
            d.line([(x, y), (x + dx, y + ln)],
                   fill=(198, 220, 244, a), width=3 if heavy else 2)
    if cond["snow"]:
        heavy = cond["snow"] > 400
        for _ in range(cond["snow"]):
            r = rnd.uniform(4.5, 13) if heavy else rnd.uniform(3, 8.5)
            x = rnd.uniform(0, W) + (rnd.uniform(-70, 10) if heavy
                                     else rnd.uniform(-16, 16))
            y = rnd.uniform(0, H)
            a = int(rnd.uniform(95, 225))
            d.ellipse([x - r, y - r, x + r, y + r],
                      fill=(255, 255, 255, a))
        layer = layer.filter(ImageFilter.GaussianBlur(1.1))
    img.alpha_composite(layer)
