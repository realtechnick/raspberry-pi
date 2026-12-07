#!/usr/bin/env python3
"""portrait_prep — build the living-portrait assets portraitd needs.

For each board theme (day/night), reads ~/board/avatar_photo_<theme>.webp,
finds Secundo's bead eyes, and writes into ~/board/portrait_assets/:
  base_<theme>.png       the print as PNG (cairo cannot read WebP)
  clean_<theme>_<i>.png  the eye patch with the bead erased (lens texture)
  mask_<theme>_<i>.png   RGBA, alpha = the bead's shape
  eyes_<theme>.json      {"eyes": [[cx, cy], ...],
                          "lenses": [[cx, cy, rx, ry], ...]}

The blink portraitd plays replays the recipe verified in the
2026-12-05 living-portrait previews (Boss-approved v3): a lid line
sweeps down over the bead, the covered part of the bead is replaced
by the clean patch through the bead mask, and a soft seam arc fades
in at full close. No breathing (Boss: it read as a zoom pulse).

Lens ellipses are derived from the bead centers with fixed offsets —
they are a property of this avatar's aviator geometry (the left lens
is centered on its bead; the right lens sits 16px right of its bead
because of the gaze), and outfit variants keep the same face, so the
offsets hold across Wardrobe swaps. If a future print breaks bead
detection, prep fails loudly and portraitd keeps the old assets.
"""
import json
import os
import sys

from PIL import Image, ImageDraw, ImageFilter

HOME = os.path.expanduser("~")
BOARD = os.path.join(HOME, "board")
OUT = os.path.join(BOARD, "portrait_assets")
PATCH = 44            # eye patch size (bead ~18px across, centered)
LENS_DX = (0, 16)     # lens center offset from bead center, per eye
LENS_DY = -4
LENS_RX, LENS_RY = 45, 31   # the v3 preview's clipped glint geometry


def find_beads(img):
    """Two darkest blob clusters in the lens band = the bead eyes.
    Scan window and threshold are the ones measured on the real
    prints (2026-12-05): both themes put the beads on top with
    ~225px each; a wider window or looser threshold lets hair and
    frame shadows outscore them."""
    px = img.load()
    pts = [(x, y) for y in range(180, 249) for x in range(185, 436)
           if sum(px[x, y]) < 90]
    if not pts:
        return None
    xs = sorted(set(x for x, _ in pts))
    clusters, cur = [], [xs[0]]
    for a, b in zip(xs, xs[1:]):
        if b - a > 6:
            clusters.append(cur)
            cur = [b]
        else:
            cur.append(b)
    clusters.append(cur)
    scored = []
    for c in clusters:
        cset = set(c)
        cpts = [(x, y) for x, y in pts if x in cset]
        scored.append((len(cpts), cpts))
    scored.sort(key=lambda s: -s[0])
    if len(scored) < 2 or scored[1][0] < 40:
        return None
    beads = []
    for _, cpts in scored[:2]:
        beads.append((round(sum(p[0] for p in cpts) / len(cpts)),
                      round(sum(p[1] for p in cpts) / len(cpts))))
    beads.sort()
    return beads


def eye_assets(img, cx, cy):
    patch = img.crop((cx - 22, cy - 22, cx + 22, cy + 22)).convert("RGB")
    pp = patch.load()
    mask = Image.new("L", (PATCH, PATCH), 0)
    mp = mask.load()
    for y in range(PATCH):
        for x in range(PATCH):
            dx, dy = x - 22, y - 22
            if dx * dx + dy * dy <= 17 * 17 and sum(pp[x, y]) < 130:
                mp[x, y] = 255
    mask = mask.filter(ImageFilter.MaxFilter(3))
    # clean patch: bead area filled with lens texture stretched in
    # from both sides and crossfaded (the preview recipe)
    left = img.crop((cx - 16, cy - 13, cx - 13, cy + 13)).resize(
        (13, 26), Image.BICUBIC)
    right = img.crop((cx + 13, cy - 13, cx + 16, cy + 13)).resize(
        (13, 26), Image.BICUBIC)
    fill = Image.new("RGB", (26, 26))
    for i in range(26):
        t = i / 25.0
        for j in range(26):
            a = left.getpixel((min(i, 12), j))
            b = right.getpixel((max(0, i - 13), j))
            fill.putpixel((i, j), tuple(
                int(a[k] * (1 - t) + b[k] * t) for k in range(3)))
    clean = patch.copy()
    clean.paste(fill, (9, 9))
    clean = Image.composite(clean, patch, mask)
    mask_rgba = Image.new("RGBA", (PATCH, PATCH), (255, 255, 255, 0))
    mask_rgba.putalpha(mask)
    return clean, mask_rgba


def build(theme):
    src = os.path.join(BOARD, "avatar_photo_%s.webp" % theme)
    img = Image.open(src).convert("RGB")
    beads = find_beads(img)
    if beads is None or len(beads) != 2:
        print("portrait_prep: %s: bead detection failed" % theme,
              file=sys.stderr)
        return False
    if not (60 <= beads[1][0] - beads[0][0] <= 140):
        print("portrait_prep: %s: bead spacing implausible %s"
              % (theme, beads), file=sys.stderr)
        return False
    # the base portrait carries rounded corners (Boss, 2026-12-07)
    # as alpha, matching board.py's print mask (radius 40):
    # portraitd's surface shows the board's cream backing through
    # the cut corners, so the living portrait rounds identically
    base = img.convert("RGBA")
    rad_mask = Image.new("L", (img.width, img.height), 0)
    ImageDraw.Draw(rad_mask).rounded_rectangle(
        [0, 0, img.width - 1, img.height - 1], radius=40, fill=255)
    base.putalpha(rad_mask)
    base.save(os.path.join(OUT, "base_%s.png" % theme))
    lenses = []
    for i, (cx, cy) in enumerate(beads):
        clean, mask = eye_assets(img, cx, cy)
        clean.save(os.path.join(OUT, "clean_%s_%d.png" % (theme, i)))
        mask.save(os.path.join(OUT, "mask_%s_%d.png" % (theme, i)))
        lenses.append([cx + LENS_DX[i], cy + LENS_DY, LENS_RX, LENS_RY])
    with open(os.path.join(OUT, "eyes_%s.json" % theme), "w") as f:
        json.dump({"eyes": beads, "lenses": lenses}, f)
    print("portrait_prep: %s: beads at %s" % (theme, beads))
    return True


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    themes = sys.argv[1:] or ["day", "night"]
    results = [build(t) for t in themes]
    sys.exit(0 if all(results) else 1)
