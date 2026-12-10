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

# Triage thumbnail: 96x60 luma samples (Y sits at even offsets in YUYV).
TW, TH = 96, 60
TIDX = []
for _ty in range(TH):
    _row = _ty * (H // TH)
    for _tx in range(TW):
        _col = _tx * W // TW
        TIDX.append((_row * W + _col) * 2)

# Trigger tuning (EMA-smoothed luma diffs, 0-255 scale). v1.1 values are
# provisional; eyed.log records transitions + motion peaks for calibration.
CHANGE_HI = 3.0    # frame-to-frame motion that counts as "something moved"
SETTLE_LO = 1.2    # motion below this counts as "holding still"
SETTLE_NEED = 8    # consecutive still frames (~0.5 s at 15 fps) to settle
ACTIVE_MAX = 225   # give up on an unsettled scene after ~15 s
COOLDOWN = 45      # frames ignored after a capture (~3 s)
NEW_SCENE = 4.0    # settled scene must differ from the pre-activity
                   # scene by at least this, or it was just a removal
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


class Trigger:
    """Change-then-settle state machine over EMA-smoothed thumbs.

    Motion is measured frame-to-frame (current smoothed thumb vs the
    previous one); the capture gate compares the settled scene against
    the scene as it was BEFORE the activity started, and also against
    the remembered pre-placement scene - so taking the item away again
    (the counter returning to how it looked empty) never fires.
    """

    def __init__(self):
        self.ema = None          # smoothed current thumb
        self.prev_ema = None     # smoothed previous thumb
        self.baseline = None     # scene while calm (rolling)
        self.scene_before = None  # baseline snapshot when activity began
        self.last_empty = None   # scene_before of the most recent capture
        self.mode = "idle"       # idle | active | cooldown
        self.settle = 0
        self.active_frames = 0
        self.cool = 0
        self.peak = 0.0          # motion peak this second (diagnostics)
        self.peak_ts = 0.0

    def reset(self):
        self.ema = None
        self.prev_ema = None
        self.baseline = None
        self.mode = "idle"
        self.settle = 0
        self.active_frames = 0

    def feed(self, raw):
        """Feed one raw thumb; return True exactly once per capture."""
        if self.ema is None:
            self.ema = raw
            self.prev_ema = raw
            self.baseline = raw
            return False
        self.prev_ema = self.ema
        # EMA alpha 0.5: halves sensor-grain noise, one frame of lag.
        self.ema = bytes((a + b) // 2 for a, b in zip(self.ema, raw))
        motion = mean_diff(self.ema, self.prev_ema)

        now = time.time()
        if motion > self.peak:
            self.peak = motion
        if now - self.peak_ts >= 1.0:
            if self.peak > 1.0:
                log(f"motion peak {self.peak:.2f} mode={self.mode}")
            self.peak = 0.0
            self.peak_ts = now

        if self.mode == "idle":
            if motion > CHANGE_HI:
                self.mode = "active"
                self.scene_before = self.baseline
                self.active_frames = 1
                self.settle = 0
                log(f"active (motion {motion:.2f})")
            elif motion < SETTLE_LO:
                self.baseline = self.ema  # absorb slow light drift
            return False

        if self.mode == "active":
            self.active_frames += 1
            if motion < SETTLE_LO:
                self.settle += 1
            else:
                self.settle = 0
            if self.settle >= SETTLE_NEED:
                scene_diff = mean_diff(self.ema, self.scene_before)
                self.mode = "cooldown"
                self.cool = COOLDOWN
                self.baseline = self.ema
                if scene_diff < NEW_SCENE:
                    log(f"settled but scene ~unchanged "
                        f"(diff {scene_diff:.2f}) - no capture")
                    return False
                if (self.last_empty is not None
                        and mean_diff(self.ema, self.last_empty) < NEW_SCENE):
                    log("settled back at the pre-placement scene "
                        "(item removed) - no capture")
                    return False
                log(f"settled, new scene (diff {scene_diff:.2f}) - CAPTURE")
                self.last_empty = self.scene_before
                return True
            if self.active_frames > ACTIVE_MAX:
                log("active timeout - back to idle")
                self.baseline = self.ema
                self.mode = "idle"
            return False

        # cooldown: normally just a refractory period, but real motion
        # ends it early - a fresh placement must never be eaten by the
        # previous capture's cooldown. The scene gates in "active"
        # keep the early exit honest (a retreating hand settles back
        # to the scene_before and is suppressed there).
        if motion > CHANGE_HI:
            self.mode = "active"
            self.scene_before = self.baseline
            self.active_frames = 1
            self.settle = 0
            log(f"cooldown cut short by motion {motion:.2f} - active")
            return False
        self.cool -= 1
        if self.cool <= 0:
            self.baseline = self.ema
            self.mode = "idle"
        return False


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
    log("eyed v1.1 starting (cores 0-1 by unit, mule-yielding)")
    proc = None
    trig = Trigger()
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
                trig.reset()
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
                trig.reset()
        if mule:
            continue

        if trig.feed(thumb(frame)):
            handle_capture(frame, "settle")


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        sys.exit(0)
