#!/usr/bin/env python3
"""eyed.py - MusePi kitchen eye watcher.

Watches the PlayStation Eye on /dev/video0. Non-trigger frames are
discarded in memory and never written anywhere. When the scene changes
and then holds still (an item placed in front of the lens), the settled
frame is captured: sharpness-gated, barcode-attempted with zbarimg,
spooled to ~/eye/spool/ with a manifest line for Secundo to pull and
process, and acknowledged locally with a chime + a board card that
self-dismisses. While the browser mule (Chromium) is running, the
watcher drains the stream but does no processing - it shares cores 0-1
with the mule by design and yields to it.

Stop switch: touch ~/eye/disabled (watcher idles) or systemctl --user
stop eyed. Log: ~/eye/eyed.log.
"""

import glob
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageStat

HOME = os.path.expanduser("~")
EYE_DIR = os.path.join(HOME, "eye")
SPOOL = os.path.join(EYE_DIR, "spool")
MANIFEST = os.path.join(SPOOL, "manifest.jsonl")
LOG = os.path.join(EYE_DIR, "eyed.log")
DISABLED = os.path.join(EYE_DIR, "disabled")
CARD_PNG = os.path.join(EYE_DIR, "card.png")
CHIME = os.path.join(HOME, "announce", "chime.wav")
DEVICE = "/dev/video0"

W, H = 640, 480
FS = W * H * 2  # YUYV bytes per frame

# Triage thumbnail: 96x60 luma samples.
TW, TH = 96, 60
TIDX = []
for _ty in range(TH):
    _row = _ty * (H // TH)
    for _tx in range(TW):
        _col = _tx * W // TW
        TIDY = (_row * W + _col) * 2  # Y sits at even offsets in YUYV
        TIDX.append(TIDY)

CHANGE_HI = 7.0    # mean abs luma diff that counts as "scene changed"
SETTLE_LO = 3.0    # diff below this counts as "holding still"
SETTLE_NEED = 8    # consecutive still frames (~0.5 s at 15 fps) to fire
ACTIVE_MAX = 225   # give up on an unsettled scene after ~15 s
COOLDOWN = 45      # frames ignored after a capture (~3 s)
BLUR_THRESH = 12.0  # provisional edge-energy floor; calibrate from logs
DUPE_WINDOW = 90   # seconds: same barcode will not re-fire inside this
CARD_HOLD = 20     # seconds the feedback card stays up

_state = {"last_code": None, "last_code_ts": 0.0}
_dismiss_timer = None
_card_lock = threading.Lock()


def log(msg):
    line = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    try:
        with open(LOG, "a") as f:
            f.write(line + "\n")
    except OSError:
        pass
    print(line, flush=True)


def thumb(frame):
    return bytes(frame[i] for i in TIDX)


def mean_diff(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def mule_running():
    try:
        r = subprocess.run(["pgrep", "-fi", "chrom"], capture_output=True,
                           timeout=3)
        return r.returncode == 0
    except Exception:
        return False


def luma_image(frame):
    return Image.frombytes("L", (W, H), frame[0::2])


def sharpness(frame):
    edges = luma_image(frame).filter(ImageFilter.FIND_EDGES)
    return ImageStat.Stat(edges).mean[0]


def preview_rgb(frame):
    """Half-res (320x240) RGB conversion of a YUYV frame for the card."""
    img = Image.new("RGB", (W // 2, H // 2))
    px = img.load()
    for oy in range(H // 2):
        row_start = oy * 2 * W * 2  # source row 2*oy, W*2 bytes per row
        for ox in range(W // 2):
            p = row_start + ox * 4  # pair for source pixel (2*ox, 2*oy)
            y0 = frame[p]; u = frame[p + 1]; v = frame[p + 3]
            du = u - 128; dv = v - 128
            r = int(y0 + 1.402 * dv)
            g = int(y0 - 0.344 * du - 0.714 * dv)
            b = int(y0 + 1.772 * du)
            px[ox, oy] = (max(0, min(255, r)),
                          max(0, min(255, g)),
                          max(0, min(255, b)))
    return img


def try_barcode(frame):
    """Return (code_type, value) or None. Decodes from the luma plane."""
    tmp = os.path.join(EYE_DIR, ".decode.png")
    try:
        luma_image(frame).save(tmp)
        r = subprocess.run(["zbarimg", "--quiet", tmp], capture_output=True,
                           text=True, timeout=8)
        for line in r.stdout.splitlines():
            if ":" in line:
                t, v = line.split(":", 1)
                if v.strip():
                    return t.strip(), v.strip()
    except Exception as e:
        log(f"barcode attempt failed: {e}")
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    return None


def _font(size, bold=True):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    try:
        return ImageFont.truetype(
            f"/usr/share/fonts/truetype/dejavu/{name}", size)
    except Exception:
        return ImageFont.load_default()


def _sway_env():
    env = dict(os.environ)
    env["XDG_RUNTIME_DIR"] = "/run/user/1000"
    socks = glob.glob("/run/user/1000/sway-ipc.*.sock")
    if socks:
        env["SWAYSOCK"] = socks[0]
    return env


def dismiss_card():
    env = _sway_env()
    try:
        subprocess.run(["pkill", "-x", "swaybg"], capture_output=True,
                       timeout=5)
        subprocess.run(["swaymsg", "reload"], env=env, capture_output=True,
                       timeout=5)
        subprocess.run(["swaymsg", "workspace", "1"], env=env,
                       capture_output=True, timeout=5)
    except Exception:
        pass


def show_card(headline, lines, frame, ok):
    global _dismiss_timer
    with _card_lock:
        card = Image.new("RGB", (1920, 1080), (0, 0, 0))
        prev = preview_rgb(frame).resize((1152, 864), Image.LANCZOS)
        card.paste(prev, (48, 108))
        d = ImageDraw.Draw(card)
        accent = (120, 220, 140) if ok else (240, 120, 110)
        d.text((48, 34), "KITCHEN EYE", font=_font(34), fill=(255, 210, 90))
        d.text((1248, 108), headline, font=_font(56), fill=accent)
        y = 220
        for ln in lines:
            d.text((1248, y), ln, font=_font(38, bold=False),
                   fill=(235, 235, 235))
            y += 62
        card.save(CARD_PNG)
        env = _sway_env()
        try:
            subprocess.run(["swaymsg", "workspace", "4"], env=env,
                           capture_output=True, timeout=5)
            subprocess.run(["pkill", "-x", "swaybg"], capture_output=True,
                           timeout=5)
            time.sleep(0.7)
            subprocess.run(
                ["swaymsg", "exec",
                 f"swaybg -o '*' -i {CARD_PNG} -m fill"],
                env=env, capture_output=True, timeout=5)
        except Exception as e:
            log(f"card show failed: {e}")
        if _dismiss_timer:
            _dismiss_timer.cancel()
        _dismiss_timer = threading.Timer(CARD_HOLD, dismiss_card)
        _dismiss_timer.daemon = True
        _dismiss_timer.start()


def chime():
    try:
        subprocess.run(["pw-play", CHIME], capture_output=True, timeout=10)
    except Exception:
        pass


def handle_capture(frame, trigger):
    ts = datetime.now()
    sharp = sharpness(frame)
    code = try_barcode(frame)
    stamp = ts.strftime("%Y%m%d_%H%M%S")

    if code:
        ctype, value = code
        now = time.time()
        if (_state["last_code"] == value
                and now - _state["last_code_ts"] < DUPE_WINDOW):
            log(f"dupe suppressed {ctype} {value} sharp={sharp:.1f}")
            return
        _state["last_code"] = value
        _state["last_code_ts"] = now

    if sharp < BLUR_THRESH:
        log(f"rejected blurry sharp={sharp:.1f} trigger={trigger}")
        show_card("TOO BLURRY", ["Hold it steady,", "then try again."],
                  frame, ok=False)
        _manifest(ts, None, None, trigger, code, sharp, spooled=False)
        return

    os.makedirs(SPOOL, exist_ok=True)
    yuv_path = os.path.join(SPOOL, f"scan_{stamp}.yuv")
    jpg_path = os.path.join(SPOOL, f"scan_{stamp}.jpg")
    with open(yuv_path, "wb") as f:
        f.write(frame)
    preview_rgb(frame).save(jpg_path, quality=80)
    _manifest(ts, yuv_path, jpg_path, trigger, code, sharp, spooled=True)
    if code:
        log(f"captured {code[0]} {code[1]} sharp={sharp:.1f}")
        show_card("SCAN CAPTURED",
                  [code[0], code[1][:26], "", "Queued for Secundo."],
                  frame, ok=True)
    else:
        log(f"captured photo sharp={sharp:.1f}")
        show_card("PHOTO CAPTURED",
                  ["No barcode found.", "", "Queued for Secundo."],
                  frame, ok=True)
    chime()


def _manifest(ts, yuv_path, jpg_path, trigger, code, sharp, spooled):
    try:
        os.makedirs(SPOOL, exist_ok=True)
        entry = {
            "ts": ts.isoformat(timespec="seconds"),
            "yuv": os.path.basename(yuv_path) if yuv_path else None,
            "jpg": os.path.basename(jpg_path) if jpg_path else None,
            "trigger": trigger,
            "code_type": code[0] if code else None,
            "code": code[1] if code else None,
            "sharpness": round(sharp, 2),
            "spooled": spooled,
        }
        with open(MANIFEST, "a") as f:
            f.write(json.dumps(entry) + "\n")
    except Exception as e:
        log(f"manifest write failed: {e}")


def start_stream():
    cmd = ["v4l2-ctl", "-d", DEVICE,
           "--set-fmt-video=width=640,height=480,pixelformat=YUYV",
           "--set-parm=15", "--stream-mmap=3", "--stream-to=-"]
    return subprocess.Popen(cmd, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL)


def run():
    os.makedirs(SPOOL, exist_ok=True)
    log("eyed starting (cores 0-1 by unit, mule-yielding)")
    proc = None
    baseline = None
    mode = "idle"          # idle | active | cooldown
    settle = 0
    active_frames = 0
    cool = 0
    mule = False
    frame_no = 0

    while True:
        if os.path.exists(DISABLED):
            if proc:
                proc.terminate()
                proc = None
                log("disabled flag set - stream stopped")
            time.sleep(2)
            continue
        if proc is None:
            try:
                proc = start_stream()
                baseline = None
                mode = "idle"
                log("stream up")
            except Exception as e:
                log(f"stream start failed: {e}")
                time.sleep(3)
                continue

        try:
            frame = proc.stdout.read(FS)
        except Exception:
            frame = None
        if not frame or len(frame) < FS:
            log("stream EOF - restarting")
            try:
                proc.terminate()
            except Exception:
                pass
            proc = None
            time.sleep(2)
            continue

        frame_no += 1

        # The mule owns these cores when it runs: drain, never process.
        if frame_no % 30 == 1:
            m = mule_running()
            if m != mule:
                mule = m
                log("mule detected - yielding" if mule
                    else "mule gone - resuming")
                baseline = None
                mode = "idle"
        if mule:
            continue

        t = thumb(frame)
        if baseline is None:
            baseline = t
            continue
        d = mean_diff(t, baseline)

        if mode == "idle":
            if d > CHANGE_HI:
                mode = "active"
                active_frames = 1
                settle = 0
            else:
                baseline = t  # rolling baseline absorbs slow light drift
        elif mode == "active":
            active_frames += 1
            if d < SETTLE_LO:
                settle += 1
            else:
                settle = 0
            if settle >= SETTLE_NEED:
                mode = "cooldown"
                cool = COOLDOWN
                if mean_diff(t, baseline) < CHANGE_HI:
                    # Scene settled back to how it looked before the
                    # activity (item removed / passed through): the
                    # watcher only captures NEW scenes.
                    log("scene returned to baseline - no capture")
                else:
                    handle_capture(frame, "settle")
                baseline = t
            elif active_frames > ACTIVE_MAX:
                baseline = t
                mode = "idle"
        elif mode == "cooldown":
            cool -= 1
            if cool <= 0:
                baseline = t
                mode = "idle"


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        sys.exit(0)
