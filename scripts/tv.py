#!/usr/bin/env python3
"""tv.py - mirror board.png onto the physical TV (HDMI framebuffer).

Quick path (2026-11-29): the board's real home is the headless sway
session (VNC), which never touches HDMI. This pushes boardd's latest
render to /dev/fb0 so the TV shows the board. The console framebuffer
is 3840x2160 at 16bpp RGB565 (65k colors), which bands badly on the
board's gradients - so each channel gets Bayer 8x8 ordered dithering
before quantization, which makes the gradients read smooth again.

    tv.py           push one frame
    tv.py --watch   keep pushing whenever board.png changes

Limits: shows the main board (and recipe mode) only - announcement
and alert cards live in the sway session and don't reach the TV
this way. If something writes to the console (kernel messages, a
login), it can scribble over the picture until the next push.
The console cursor needs one sudo command from Boss to hide:
    printf '\\033[?25l' | sudo tee /dev/tty1 >/dev/null
"""
import os
import sys
import time

from PIL import Image, ImageChops

FB = "/dev/fb0"
SRC = "/home/technick/board/board.png"
W, H = 3840, 2160

R_HI = [v & 0xF8 for v in range(256)]
G_HI = [v >> 5 for v in range(256)]
G_LO = [(v & 0x1C) << 3 for v in range(256)]
B_LO = [v >> 3 for v in range(256)]

BAYER = [
    0, 32, 8, 40, 2, 34, 10, 42,
    48, 16, 56, 24, 50, 18, 58, 26,
    12, 44, 4, 36, 14, 46, 6, 38,
    60, 28, 52, 20, 62, 30, 54, 22,
    3, 35, 11, 43, 1, 33, 9, 41,
    51, 19, 59, 27, 49, 17, 57, 25,
    15, 47, 7, 39, 13, 45, 5, 37,
    63, 31, 55, 23, 61, 29, 53, 21,
]


def _tile():
    # Repeat the 8x8 pattern by byte multiplication - a NEAREST
    # resize here would scale each cell into a giant block instead
    # of tiling it (that bug shipped once; the TV showed a mosaic).
    rows = [bytes(BAYER[r * 8:(r + 1) * 8]) * (W // 8) for r in range(8)]
    return Image.frombytes("L", (W, H), b"".join(rows) * (H // 8))


TILE = _tile()


def _dither(ch, step):
    """Ordered-dither one 8-bit channel ahead of `step`-size
    quantization. Signed offsets are split into add/subtract passes
    so ImageChops clipping only ever costs a few LSB at the very
    brightest pixels."""
    pos = [max(0, int((t / 64 - 0.5) * step + 0.5)) for t in range(256)]
    neg = [max(0, -int((t / 64 - 0.5) * step + 0.5)) for t in range(256)]
    out = ImageChops.add(ch, TILE.point(pos))
    out = ImageChops.subtract(out, TILE.point(neg))
    return out


def frame():
    im = Image.open(SRC).convert("RGB")
    if im.size != (W, H):
        im = im.resize((W, H))
    r, g, b = im.split()
    r = _dither(r, 8)
    g = _dither(g, 4)
    b = _dither(b, 8)
    hi = ImageChops.add(r.point(R_HI), g.point(G_HI))
    lo = ImageChops.add(g.point(G_LO), b.point(B_LO))
    out = bytearray(2 * W * H)
    out[0::2] = lo.tobytes()
    out[1::2] = hi.tobytes()
    return bytes(out)


def push():
    with open(FB, "wb") as f:
        f.write(frame())


if __name__ == "__main__":
    if "--watch" in sys.argv:
        last = 0
        while True:
            try:
                m = os.path.getmtime(SRC)
                if m != last:
                    last = m
                    push()
            except Exception:
                pass
            time.sleep(2)
    else:
        push()
