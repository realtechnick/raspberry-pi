"""The Liquid Glass info box + schedule dots for the sun-arc board.

The PIL expression of the kit's GlassCard language (frosted card over
colour/motion): blurred backdrop with a saturation lift, a light
tint, a bright specular top edge, a soft border and a deep soft
shadow. Real WebGL refraction does not exist in a raster render —
this speaks the language, it is not the engine.

Also here: the red appointment dots on the arc, the thin pointer
line from the box up to the sun, and the box's content/state layout.
The box sizes itself to its contents.
"""
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

import frame
import sun as sunmod
from schedule import state_at

RED = (255, 74, 58)
INK = (255, 253, 248)
SUB = (226, 229, 242)
FAINT = (198, 203, 220)


def _text(d, xy, s, f, color, shadow=True):
    x, y = xy
    if shadow:
        d.text((x + 2, y + 3), s, font=f, fill=(12, 8, 24, 150))
    d.text((x, y), s, font=f, fill=color + (255,))


def _wrap(d, text, f, max_w):
    words, lines, cur = text.split(), [], ""
    for w_ in words:
        trial = (cur + " " + w_).strip()
        if d.textlength(trial, font=f) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w_
    if cur:
        lines.append(cur)
    return lines


def event_marks(d, ink, events, featured, now, sr, ss, max_alt):
    """Every timed event on the arc: a span rail above the curve
    for its duration, a red dot at its start, its start time as a
    label. Past events dim to history; the featured one is full
    strength with a halo on its dot."""
    f = frame._font(36, 600)
    for e in events:
        if e is featured:
            mul, rail_w = 1.0, 6
        elif e["end"] <= now:
            mul, rail_w = 0.42, 5
        else:
            mul, rail_w = 0.72, 5
        color = (255, 112, 88)
        # span rail, floating above the arc
        t0, t1 = max(0.0, e["start"]), min(24.0, e["end"])
        if t1 - t0 >= 0.05:
            n = max(2, int((t1 - t0) / 0.02))
            pts = [(frame.x_of(t0 + (t1 - t0) * i / n),
                    frame.curve_y(t0 + (t1 - t0) * i / n,
                                  sr, ss, max_alt) - 26)
                   for i in range(n + 1)]
            d.line(pts, fill=color + (int(50 * mul),),
                   width=rail_w + 8, joint="curve")
            d.line(pts, fill=color + (int(235 * mul),),
                   width=rail_w, joint="curve")
            for px, py in (pts[0], pts[-1]):
                d.ellipse([px - 3, py - 3, px + 3, py + 3],
                          fill=color + (int(235 * mul),))
        # start dot + label
        t = e["start"]
        mx, my = frame.x_of(t), frame.curve_y(t, sr, ss, max_alt)
        glow = frame._glow_sprite(52, RED, int(120 * mul))
        ink.alpha_composite(glow, (int(mx) - 52, int(my) - 52))
        d = ImageDraw.Draw(ink)
        if e is featured:
            d.ellipse([mx - 27, my - 27, mx + 27, my + 27],
                      outline=(255, 255, 255, 210), width=3)
            d.ellipse([mx - 20, my - 20, mx + 20, my + 20],
                      outline=RED + (190,), width=3)
        d.ellipse([mx - 11, my - 11, mx + 11, my + 11],
                  fill=RED + (int(255 * mul),))
        d.ellipse([mx - 4.5, my - 4.5, mx + 4.5, my + 4.5],
                  fill=(255, 196, 182, int(255 * mul)))
        label = sunmod.fmt_time(t)
        tw = d.textlength(label, font=f)
        tx = min(max(mx - tw / 2, 24), frame.W - tw - 24)
        ty = my + 32 if frame.altitude_frac(t, sr, ss) >= 0 \
            else my - 82
        d.text((tx + 2, ty + 2), label, font=f,
               fill=(20, 6, 8, int(170 * mul)))
        d.text((tx, ty), label, font=f,
               fill=(255, 158, 144, int(235 * mul)))
    return d


def _glass_card(img, rect, radius=64):
    """Composite a frosted glass card onto img (RGBA) at rect."""
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    # deep soft shadow
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle(
        [x0, y0 + 20, x1, y1 + 20], radius, fill=(0, 0, 0, 130))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(22)))
    # backdrop: blur + saturation/brightness lift, then a light tint
    crop = img.crop(rect).convert("RGBA").filter(
        ImageFilter.GaussianBlur(17))
    crop = ImageEnhance.Color(crop).enhance(1.14)
    crop = ImageEnhance.Brightness(crop).enhance(1.05)
    crop.alpha_composite(Image.new("RGBA", (w, h), (255, 255, 255, 58)))
    # inner sheen: brighter at the top, gone by halfway down
    sheen = Image.new("L", (1, h))
    for yy in range(h):
        sheen.putpixel((0, yy), int(30 * max(0.0, 1 - yy / (h * 0.55))))
    crop.alpha_composite(Image.merge(
        "RGBA", (Image.new("L", (w, h), 255),) * 3 +
        (sheen.resize((w, h)),)))
    # mask supersampled 2x so the corners land buttery (Boss,
    # 2026-12-11: smoother corners)
    mask = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, w * 2 - 1, h * 2 - 1], radius * 2, fill=255)
    mask = mask.resize((w, h), Image.LANCZOS)
    img.paste(crop, (x0, y0), mask)
    # border + specular: drawn on a 2x overlay, downscaled — the
    # border's corners get the same supersampled smoothness
    ov = Image.new("RGBA", (img.width * 2, img.height * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.rounded_rectangle([(x0 + 1) * 2, (y0 + 1) * 2, (x1 - 2) * 2,
                         (y1 - 2) * 2], radius * 2,
                        outline=(255, 255, 255, 105), width=4)
    d.line([((x0 + radius) * 2, (y0 + 2) * 2),
            ((x1 - radius) * 2, (y0 + 2) * 2)],
           fill=(255, 255, 255, 205), width=6)
    ov = ov.resize(img.size, Image.LANCZOS)
    d = ImageDraw.Draw(ov)
    spec = frame._glow_sprite(300, (255, 255, 255), 52)
    ov.alpha_composite(spec, (x0 + 60, y0 - 190))
    # clip the specular to the card
    ov.putalpha(Image.composite(ov.getchannel("A"),
                                Image.new("L", img.size, 0),
                                _card_mask(img.size, rect, radius)))
    img.alpha_composite(ov)


def _card_mask(size, rect, radius):
    m = Image.new("L", (size[0] * 2, size[1] * 2), 0)
    r2 = [rect[0] * 2, rect[1] * 2, rect[2] * 2, rect[3] * 2]
    ImageDraw.Draw(m).rounded_rectangle(r2, radius * 2, fill=255)
    return m.resize(size, Image.LANCZOS)


def layout(when, blocks, sr, ss, noon, max_alt):
    """Measure the box for the current state. Returns a dict the
    pointer and the box both draw from."""
    now = sunmod.hours(when)
    mode, block, next_appt = state_at(blocks, now)
    probe = ImageDraw.Draw(Image.new("RGBA", (64, 64)))
    fk = frame._font(44, 700)
    ft = frame._font(92, 700)
    fl = frame._font(54, 500)
    ff = frame._font(46, 600)
    if mode == "now":
        kicker = "NOW · %s – %s" % (sunmod.fmt_time(block["start"]),
                                    sunmod.fmt_time(block["end"]))
    elif mode == "ahead":
        mins = int(round((block["start"] - now) * 60))
        if block["start"] - now <= 0.75:
            kicker = "COMING UP · IN %d MIN" % mins
        elif mins >= 60:
            kicker = "NEXT · %s · IN %d H %02d M" % (
                sunmod.fmt_time(block["start"]), mins // 60,
                mins % 60)
        else:
            kicker = "NEXT · %s · IN %d MIN" % (
                sunmod.fmt_time(block["start"]), mins)
    else:
        kicker = "TODAY · ALL EVENTS DONE"
    title_lines = _wrap(probe, block["title"], ft, 1500)
    detail = block.get("lines", [])[:3]
    footer = None
    if next_appt is not None and mode in ("now", "ahead"):
        footer = "THEN · %s — %s" % (next_appt["title"].upper(),
                                     sunmod.fmt_time(next_appt["start"]))
    content_w = max(
        probe.textlength(kicker, font=fk) + 44,
        *[probe.textlength(t, font=ft) for t in title_lines],
        *[probe.textlength(t, font=fl) for t in detail],
        probe.textlength(footer, font=ff) if footer else 0)
    box_w = int(min(1760, max(980, content_w + 152)))
    title_lines = _wrap(probe, block["title"], ft, box_w - 152)
    box_h = 52 + 60 + 20 + 112 * len(title_lines) + 12
    box_h += 70 * len(detail)
    if footer:
        box_h += 76
    box_h += 52
    cx, cy = frame.W // 2, 1705
    rect = (cx - box_w // 2, cy - box_h // 2,
            cx - box_w // 2 + box_w, cy - box_h // 2 + box_h)
    return dict(now=now, mode=mode, block=block, kicker=kicker,
                title_lines=title_lines, detail=detail, footer=footer,
                rect=rect, fonts=(fk, ft, fl, ff))


def pointer(ink, lay, sr, ss, max_alt):
    """The thin line, drawn INTO the ink layer before the arc and
    the sun: it runs from a root buried in the box's corner glass
    to the point on the timeline for now — and the arc ribbon and
    the sun disc paint over its tip, so the line is seen to MEET
    the timeline at that point rather than chase the sun disc
    (Boss, 2026-12-11, from the 1:00 PM frame)."""
    now = lay["now"]
    x0, y0, x1, y1 = lay["rect"]
    sx, sy = frame.x_of(now), frame.curve_y(now, sr, ss, max_alt)
    radius = 64
    ccx, ccy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    hw, hh = (x1 - x0) / 2.0, (y1 - y0) / 2.0

    def _inside(px, py):
        qx = abs(px - ccx) - (hw - radius)
        qy = abs(py - ccy) - (hh - radius)
        ax, ay = max(qx, 0.0), max(qy, 0.0)
        return (ax * ax + ay * ay) ** 0.5 + min(max(qx, qy), 0.0) \
            - radius <= 0

    corner = (x0 + radius, y0 + radius) if sx <= ccx \
        else (x1 - radius, y0 + radius)
    vx, vy = corner[0] - sx, corner[1] - sy
    vl = max(1.0, (vx * vx + vy * vy) ** 0.5)
    ux, uy = vx / vl, vy / vl
    root = entry = (sx, sy)
    for step in range(0, int(vl) + 220):
        px, py = sx + ux * step, sy + uy * step
        root = (px, py)
        if _inside(px, py) and step > 40:
            entry = (px, py)
            root = (px + ux * 150, py + uy * 150)
            break
    ov = Image.new("RGBA", ink.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.line([root, (sx, sy)], fill=(255, 255, 255, 55), width=6)
    d.line([root, (sx, sy)], fill=(255, 255, 255, 170), width=2)
    # the buried run, drawn fatter so the glass frost leaves a
    # visible soft tail (see the corner work in the build log)
    d.line([entry, root], fill=(255, 255, 255, 150), width=19)
    d.line([entry, root], fill=(255, 255, 255, 200), width=8)
    ink.alpha_composite(ov)


def info_box(img, lay):
    """The glass card + its text, from a layout() dict."""
    block = lay["block"]
    is_appt = True
    x0, y0, x1, y1 = lay["rect"]
    fk, ft, fl, ff = lay["fonts"]
    _glass_card(img, (x0, y0, x1, y1))
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    tx0 = x0 + 76
    ty = y0 + 52
    if is_appt:
        d.ellipse([tx0, ty + 11, tx0 + 22, ty + 33],
                  fill=RED + (255,))
        _text(d, (tx0 + 42, ty), lay["kicker"], fk, INK)
    else:
        _text(d, (tx0, ty), lay["kicker"], fk, INK)
    ty += 60 + 20
    for t in lay["title_lines"]:
        _text(d, (tx0, ty), t, ft, INK)
        ty += 112
    ty += 12
    for t in lay["detail"]:
        _text(d, (tx0, ty), t, fl, SUB)
        ty += 70
    if lay["footer"]:
        ty += 14
        d.line([(tx0, ty), (x1 - 76, ty)], fill=(255, 255, 255, 70),
               width=2)
        _text(d, (tx0, ty + 18), lay["footer"], ff, FAINT,
              shadow=False)
    img.alpha_composite(ov)
    return img


def _glass_card(img, rect, radius=64):
    """Composite a frosted glass card onto img (RGBA) at rect."""
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    # deep soft shadow
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle(
        [x0, y0 + 20, x1, y1 + 20], radius, fill=(0, 0, 0, 130))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(22)))
    # backdrop: blur + saturation/brightness lift, then a light tint
    crop = img.crop(rect).convert("RGBA").filter(
        ImageFilter.GaussianBlur(17))
    crop = ImageEnhance.Color(crop).enhance(1.14)
    crop = ImageEnhance.Brightness(crop).enhance(1.05)
    crop.alpha_composite(Image.new("RGBA", (w, h), (255, 255, 255, 58)))
    # inner sheen: brighter at the top, gone by halfway down
    sheen = Image.new("L", (1, h))
    for yy in range(h):
        sheen.putpixel((0, yy), int(30 * max(0.0, 1 - yy / (h * 0.55))))
    crop.alpha_composite(Image.merge(
        "RGBA", (Image.new("L", (w, h), 255),) * 3 +
        (sheen.resize((w, h)),)))
    # mask supersampled 2x so the corners land buttery (Boss,
    # 2026-12-11: smoother corners)
    mask = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, w * 2 - 1, h * 2 - 1], radius * 2, fill=255)
    mask = mask.resize((w, h), Image.LANCZOS)
    img.paste(crop, (x0, y0), mask)
    # border + specular: drawn on a 2x overlay, downscaled — the
    # border's corners get the same supersampled smoothness
    ov = Image.new("RGBA", (img.width * 2, img.height * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.rounded_rectangle([(x0 + 1) * 2, (y0 + 1) * 2, (x1 - 2) * 2,
                         (y1 - 2) * 2], radius * 2,
                        outline=(255, 255, 255, 105), width=4)
    d.line([((x0 + radius) * 2, (y0 + 2) * 2),
            ((x1 - radius) * 2, (y0 + 2) * 2)],
           fill=(255, 255, 255, 205), width=6)
    ov = ov.resize(img.size, Image.LANCZOS)
    d = ImageDraw.Draw(ov)
    spec = frame._glow_sprite(300, (255, 255, 255), 52)
    ov.alpha_composite(spec, (x0 + 60, y0 - 190))
    # clip the specular to the card
    ov.putalpha(Image.composite(ov.getchannel("A"),
                                Image.new("L", img.size, 0),
                                _card_mask(img.size, rect, radius)))
    img.alpha_composite(ov)


def _card_mask(size, rect, radius):
    m = Image.new("L", (size[0] * 2, size[1] * 2), 0)
    r2 = [rect[0] * 2, rect[1] * 2, rect[2] * 2, rect[3] * 2]
    ImageDraw.Draw(m).rounded_rectangle(r2, radius * 2, fill=255)
    return m.resize(size, Image.LANCZOS)


def layout(when, blocks, sr, ss, noon, max_alt):
    """Measure the box for the current state. Returns a dict the
    pointer and the box both draw from."""
    now = sunmod.hours(when)
    mode, block, next_appt = state_at(blocks, now)
    probe = ImageDraw.Draw(Image.new("RGBA", (64, 64)))
    fk = frame._font(44, 700)
    ft = frame._font(92, 700)
    fl = frame._font(54, 500)
    ff = frame._font(46, 600)
    if mode == "now":
        kicker = "NOW · %s – %s" % (sunmod.fmt_time(block["start"]),
                                    sunmod.fmt_time(block["end"]))
    elif mode == "ahead":
        mins = int(round((block["start"] - now) * 60))
        if block["start"] - now <= 0.75:
            kicker = "COMING UP · IN %d MIN" % mins
        elif mins >= 60:
            kicker = "NEXT · %s · IN %d H %02d M" % (
                sunmod.fmt_time(block["start"]), mins // 60,
                mins % 60)
        else:
            kicker = "NEXT · %s · IN %d MIN" % (
                sunmod.fmt_time(block["start"]), mins)
    else:
        kicker = "TODAY · ALL EVENTS DONE"
    title_lines = _wrap(probe, block["title"], ft, 1500)
    detail = block.get("lines", [])[:3]
    footer = None
    if next_appt is not None and mode in ("now", "ahead"):
        footer = "THEN · %s — %s" % (next_appt["title"].upper(),
                                     sunmod.fmt_time(next_appt["start"]))
    content_w = max(
        probe.textlength(kicker, font=fk) + 44,
        *[probe.textlength(t, font=ft) for t in title_lines],
        *[probe.textlength(t, font=fl) for t in detail],
        probe.textlength(footer, font=ff) if footer else 0)
    box_w = int(min(1760, max(980, content_w + 152)))
    title_lines = _wrap(probe, block["title"], ft, box_w - 152)
    box_h = 52 + 60 + 20 + 112 * len(title_lines) + 12
    box_h += 70 * len(detail)
    if footer:
        box_h += 76
    box_h += 52
    cx, cy = frame.W // 2, 1705
    rect = (cx - box_w // 2, cy - box_h // 2,
            cx - box_w // 2 + box_w, cy - box_h // 2 + box_h)
    return dict(now=now, mode=mode, block=block, kicker=kicker,
                title_lines=title_lines, detail=detail, footer=footer,
                rect=rect, fonts=(fk, ft, fl, ff))


def pointer(ink, lay, sr, ss, max_alt):
    """The thin line, drawn INTO the ink layer before the arc and
    the sun: it runs from a root buried in the box's corner glass
    to the point on the timeline for now — and the arc ribbon and
    the sun disc paint over its tip, so the line is seen to MEET
    the timeline at that point rather than chase the sun disc
    (Boss, 2026-12-11, from the 1:00 PM frame)."""
    now = lay["now"]
    x0, y0, x1, y1 = lay["rect"]
    sx, sy = frame.x_of(now), frame.curve_y(now, sr, ss, max_alt)
    radius = 64
    ccx, ccy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    hw, hh = (x1 - x0) / 2.0, (y1 - y0) / 2.0

    def _inside(px, py):
        qx = abs(px - ccx) - (hw - radius)
        qy = abs(py - ccy) - (hh - radius)
        ax, ay = max(qx, 0.0), max(qy, 0.0)
        return (ax * ax + ay * ay) ** 0.5 + min(max(qx, qy), 0.0) \
            - radius <= 0

    corner = (x0 + radius, y0 + radius) if sx <= ccx \
        else (x1 - radius, y0 + radius)
    vx, vy = corner[0] - sx, corner[1] - sy
    vl = max(1.0, (vx * vx + vy * vy) ** 0.5)
    ux, uy = vx / vl, vy / vl
    root = entry = (sx, sy)
    for step in range(0, int(vl) + 220):
        px, py = sx + ux * step, sy + uy * step
        root = (px, py)
        if _inside(px, py) and step > 40:
            entry = (px, py)
            root = (px + ux * 150, py + uy * 150)
            break
    ov = Image.new("RGBA", ink.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.line([root, (sx, sy)], fill=(255, 255, 255, 55), width=6)
    d.line([root, (sx, sy)], fill=(255, 255, 255, 170), width=2)
    # the buried run, drawn fatter so the glass frost leaves a
    # visible soft tail (see the corner work in the build log)
    d.line([entry, root], fill=(255, 255, 255, 150), width=19)
    d.line([entry, root], fill=(255, 255, 255, 200), width=8)
    ink.alpha_composite(ov)


def info_box(img, lay):
    """The glass card + its text, from a layout() dict."""
    block = lay["block"]
    is_appt = True
    x0, y0, x1, y1 = lay["rect"]
    fk, ft, fl, ff = lay["fonts"]
    _glass_card(img, (x0, y0, x1, y1))
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    tx0 = x0 + 76
    ty = y0 + 52
    if is_appt:
        d.ellipse([tx0, ty + 11, tx0 + 22, ty + 33],
                  fill=RED + (255,))
        _text(d, (tx0 + 42, ty), lay["kicker"], fk, INK)
    else:
        _text(d, (tx0, ty), lay["kicker"], fk, INK)
    ty += 60 + 20
    for t in lay["title_lines"]:
        _text(d, (tx0, ty), t, ft, INK)
        ty += 112
    ty += 12
    for t in lay["detail"]:
        _text(d, (tx0, ty), t, fl, SUB)
        ty += 70
    if lay["footer"]:
        ty += 14
        d.line([(tx0, ty), (x1 - 76, ty)], fill=(255, 255, 255, 70),
               width=2)
        _text(d, (tx0, ty + 18), lay["footer"], ff, FAINT,
              shadow=False)
    img.alpha_composite(ov)
    return img


def block_segment_on(d, block, sr, ss, max_alt):
    color = (255, 112, 88) if block.get("appt") else (255, 178, 92)
    t0 = max(0.0, block["start"])
    t1 = min(24.0, block["end"])
    if t1 - t0 < 0.05:
        return
    n = max(2, int((t1 - t0) / 0.02))
    pts = [(frame.x_of(t0 + (t1 - t0) * i / n),
            frame.curve_y(t0 + (t1 - t0) * i / n, sr, ss, max_alt)
            - 26)
           for i in range(n + 1)]
    d.line(pts, fill=color + (55,), width=15, joint="curve")
    d.line(pts, fill=color + (235,), width=6, joint="curve")
    for px, py in (pts[0], pts[-1]):
        d.ellipse([px - 3, py - 3, px + 3, py + 3],
                  fill=color + (235,))
