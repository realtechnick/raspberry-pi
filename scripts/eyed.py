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

import collections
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

# Trigger tuning. v1.3: settle is judged by DRIFT of a slow EMA of the
# scene (does the scene's average stop moving?), not by frame-to-frame
# motion - a hand-held target jitters forever at frame rate (measured
# peaks 4-14 while "held still") but its slow average converges.
CHANGE_HI = 3.0    # floor for the ambient-relative activity threshold
SETTLE_LO = 1.2    # motion below this counts as calm (idle baseline roll)
DRIFT_LO = 2.6     # floor for the ambient-relative settle threshold
                   # (measured ambient drift floor on this camera: ~2.07)
DRIFT_NEED = 10    # low-drift frames to settle (brief excursions decay
                   # the count by 2 instead of resetting it)
PRESENCE_NEED = 75   # frames (~5 s) of sustained new-scene presence
                     # that fire a capture even if drift never settles -
                     # the hand-held path; sharpest buffered frame wins
PRESENCE_DRIFT = 15  # presence counts only while drift is below this
                     # (scene is being presented, not mid-swing)
ILLUM_RESID = 5.0    # per-region residual under a fitted brightness
                     # scalar below this = illumination, not content
HOME_TOL = 8.0       # settled scene within this of the learned home
                     # scene counts as "just the empty station" - a
                     # generous tolerance, since a real object on the
                     # counter is never this close to the empty room
QUIET_MIN_DIFF = 10.0  # an event that never saw motion above the
                     # activity threshold (pure scene-divergence entry:
                     # daylight drift, AGC wander) must change the scene
                     # by at least this to capture - below it, it is
                     # the environment moving, not an arrival. Real
                     # placements arrive with a hand (motion) and/or
                     # diffs of 15-80; measured drift false-fires sat
                     # at diff 4.4, resid ~6, on 2026-12-10.
DRIFT_RESID_MAX = 10.0  # ...and its illumination residual must also
                     # sit under this. A quietly-arrived OBJECT still
                     # leaves a large regional residual (a scalar
                     # cannot fit a localized thing), so high resid
                     # vetoes the drift verdict and the normal gates
                     # decide. Measured: drift ~6, small object ~20.
WARMUP = 45        # frames after stream start with no decisions (~3 s,
                   # lets the sensor's AGC settle)
ACTIVE_MAX = 300   # give up on an unsettled scene after ~20 s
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


def grad_energy(t):
    """Mean neighbour-to-neighbour luma step over a thumb. Objects ADD
    edges (outlines, labels, texture); shadows REMOVE them (a shadow
    scales every gradient down with the brightness)."""
    s = 0
    n = 0
    for y in range(TH):
        row = y * TW
        for x in range(TW - 1):
            s += abs(t[row + x + 1] - t[row + x])
            n += 1
    for y in range(TH - 1):
        row = y * TW
        for x in range(TW):
            s += abs(t[row + TW + x] - t[row + x])
            n += 1
    return s / n


def mean_luma(t):
    return sum(t) / len(t)


def illum_resid(new, before):
    """Largest per-region residual after fitting a brightness scalar
    per region (4x3 grid). A pure illumination change - a shadow
    falling, a shadow lifting, a lamp - is absorbed by the regional
    scalars and leaves a small residual everywhere; a content change
    (an object arriving or leaving) cannot be fitted by any scalar
    and leaves a large residual in its region."""
    worst = 0.0
    for ry in range(3):
        for rx in range(4):
            sn = 0.0
            sb = 0.0
            n = 0
            for y in range(ry * 20, ry * 20 + 20):
                row = y * TW
                for x in range(rx * 24, rx * 24 + 24):
                    sn += new[row + x]
                    sb += before[row + x]
                    n += 1
            k = sn / max(1.0, sb)
            r = 0.0
            for y in range(ry * 20, ry * 20 + 20):
                row = y * TW
                for x in range(rx * 24, rx * 24 + 24):
                    r += abs(new[row + x]
                             - min(255.0, before[row + x] * k))
            worst = max(worst, r / n)
    return worst


class Trigger:
    """Change-then-settle state machine over smoothed thumbs.

    Two smoothed views of the scene: a fast EMA (alpha 0.5) whose
    frame-to-frame motion detects activity, and a slow EMA (alpha
    0.12, ~0.5 s time constant) that represents the scene itself. A
    capture fires when the slow scene stops DRIFTING (its value now
    vs ~1.3 s ago barely changes) while differing from the scene as
    it was before the activity - hand tremor is fast and zero-mean,
    so it moves the fast view but not the slow one. The gate also
    compares against the remembered pre-placement scene, so taking
    the item away again never fires.
    """

    def __init__(self):
        self.ema = None          # fast smoothed thumb (motion)
        self.prev_ema = None
        self.slow = None         # slow smoothed thumb (scene identity)
        self.slow_hist = []      # recent slow thumbs for drift checks
        self.baseline = None     # slow scene while calm (rolling)
        self.scene_before = None  # baseline snapshot when activity began
        self.last_empty = None   # scene_before of the most recent capture
        self.last_captured = None  # slow scene of the most recent capture
        self.home = None         # the station at rest, learned during
        self.calm_frames = 0     # long calm idle - survives session
                                 # chaos that pollutes last_empty
        self.amb_motion = 2.0    # ambient floors, learned from windows
        self.amb_drift = 1.5     # spent wholly in idle - thresholds
        # (inits biased low: a cold start should be eager and let the
        # room teach it caution within seconds, never the reverse)
        self.idle_peak = 0.0     # ride on these, not on absolutes
        self.idle_peak_drift = 0.0
        self.mode = "idle"       # idle | active | cooldown
        self.evt_peak = 0.0      # peak motion of the current event -
                                 # distinguishes an arrival (a hand
                                 # moved) from pure divergence drift
        self.still = 0
        self.present = 0
        self.active_frames = 0
        self.age = 0
        self.cool = 0
        self.peak = 0.0          # motion peak this second (diagnostics)
        self.peak_drift = 0.0
        self.peak_ts = 0.0

    def reset(self):
        self.ema = None
        self.prev_ema = None
        self.slow = None
        self.slow_hist = []
        self.baseline = None
        self.mode = "idle"
        self.evt_peak = 0.0
        self.still = 0
        self.present = 0
        self.active_frames = 0
        self.age = 0

    @property
    def change_hi(self):
        return max(CHANGE_HI, self.amb_motion * 1.6)

    @property
    def drift_lo(self):
        return max(DRIFT_LO, self.amb_drift * 1.5)

    def _exit_active(self, scene_diff, kind):
        """Leave active for cooldown; fire only a genuinely new scene."""
        self.mode = "cooldown"
        self.cool = COOLDOWN
        self.calm_frames = 0
        self.baseline = self.slow
        self.still = 0
        self.present = 0
        resid = illum_resid(self.slow, self.scene_before)
        if (self.evt_peak < self.change_hi
                and scene_diff < QUIET_MIN_DIFF
                and resid < DRIFT_RESID_MAX):
            # Born of divergence alone, small, and fittable as light:
            # the environment drifted (daylight, AGC), nothing arrived.
            # Suppress, and ratchet home to the settled scene - the
            # station at rest in the CURRENT light. Without the
            # ratchet, home goes stale whenever the light changes
            # materially and the home gate deadlocks (2026-12-10
            # table false-fires).
            log(f"{kind}: environmental drift only (diff "
                f"{scene_diff:.2f}, peak motion {self.evt_peak:.2f}, "
                f"resid {resid:.2f}) - no capture; home re-learned")
            self.home = self.slow
            return None
        if scene_diff < NEW_SCENE:
            log(f"{kind}: scene ~unchanged (diff {scene_diff:.2f}) "
                f"- no capture")
            return None
        if (self.home is not None
                and mean_diff(self.slow, self.home) < HOME_TOL):
            # The station is empty again: the last captured thing has
            # demonstrably left, so the removal reference and the
            # same-scene reference have both done their jobs - clear
            # them, or a later re-placement of the same item would be
            # mistaken for its removal / its own first capture.
            log(f"{kind}: scene is just the empty station "
                f"- no capture")
            self.last_empty = None
            self.last_captured = None
            return None
        if (self.last_empty is not None
                and mean_diff(self.slow, self.last_empty) < NEW_SCENE):
            log(f"{kind}: back at the pre-placement scene "
                f"(item removed) - no capture")
            self.last_empty = None
            return None
        if (self.last_captured is not None
                and mean_diff(self.slow, self.last_captured) < NEW_SCENE):
            log(f"{kind}: same scene as the last capture - no capture")
            return None
        if resid < ILLUM_RESID:
            log(f"{kind}: illumination change only (resid "
                f"{resid:.2f}, luma {mean_luma(self.scene_before):.0f} "
                f"-> {mean_luma(self.slow):.0f}) - no capture")
            return None
        g_before = grad_energy(self.scene_before)
        g_new = grad_energy(self.slow)
        log(f"{kind}: new scene (diff {scene_diff:.2f}, resid "
            f"{resid:.2f}, grad {g_before:.2f} -> {g_new:.2f}) - CAPTURE")
        self.last_empty = self.scene_before
        self.last_captured = self.slow
        return kind

    def feed(self, raw):
        """Feed one raw thumb; return 'settle', 'presence' or None."""
        if self.ema is None:
            self.ema = raw
            self.prev_ema = raw
            self.slow = raw
            self.baseline = raw
            self.slow_hist = [raw]
            return None
        self.prev_ema = self.ema
        # Fast EMA alpha 0.5: halves sensor-grain noise, one frame of lag.
        self.ema = bytes((a + b) // 2 for a, b in zip(self.ema, raw))
        motion = mean_diff(self.ema, self.prev_ema)
        # Slow EMA alpha ~0.12: the scene itself, tremor averaged out.
        self.slow = bytes((a * 88 + b * 12) // 100
                          for a, b in zip(self.slow, raw))
        self.slow_hist.append(self.slow)
        if len(self.slow_hist) > 20:
            self.slow_hist.pop(0)
        drift = mean_diff(self.slow, self.slow_hist[0])

        if self.mode == "idle" and motion < 8.0 and drift < 8.0:
            # Ambient evidence counts only from frames spent in idle
            # AND at ambient magnitudes; a busy second that happens to
            # END in idle, or the first frame of an event seen from
            # idle, must not teach the room's floor to be the event.
            if motion > self.idle_peak:
                self.idle_peak = motion
            if drift > self.idle_peak_drift:
                self.idle_peak_drift = drift

        self.age += 1
        if self.age <= WARMUP:
            self.baseline = self.slow  # let the AGC settle, no decisions
            return None

        now = time.time()
        if motion > self.peak:
            self.peak = motion
        if drift > self.peak_drift:
            self.peak_drift = drift
        if now - self.peak_ts >= 1.0:
            if self.peak > 1.0 or self.peak_drift > 0.5:
                log(f"peak motion {self.peak:.2f} drift "
                    f"{self.peak_drift:.2f} mode={self.mode}")
            if self.idle_peak > 0.0 or self.idle_peak_drift > 0.0:
                # Learn the room's ambient floors from idle-only
                # windows, clamped to sane ceilings.
                self.amb_motion = min(
                    6.0, 0.7 * self.amb_motion + 0.3 * self.idle_peak)
                self.amb_drift = min(
                    4.0, 0.7 * self.amb_drift
                    + 0.3 * self.idle_peak_drift)
            self.idle_peak = 0.0
            self.idle_peak_drift = 0.0
            self.peak = 0.0
            self.peak_drift = 0.0
            self.peak_ts = now

        if self.mode == "idle":
            # Home learning: after ~5 s of continuous calm, snapshot
            # the scene as the station-at-rest; keep refreshing it
            # while calm persists so it tracks the empty room's own
            # slow light drift.
            if motion < self.change_hi and drift < self.drift_lo:
                self.calm_frames += 1
                if self.calm_frames % 75 == 0:
                    # Adopt as home only a scene consistent with the
                    # current home (the empty room drifting in light),
                    # or - after ~5 unbroken calm minutes - any scene
                    # at all: something that sits that long IS the
                    # room at rest, furniture included. A placed item
                    # never becomes home just by sitting calmly.
                    if (self.home is None
                            or mean_diff(self.slow, self.home) < NEW_SCENE
                            or self.calm_frames >= 4500):
                        self.home = self.slow
            else:
                self.calm_frames = 0
            diverged = mean_diff(self.slow, self.baseline)
            if motion > self.change_hi or diverged > NEW_SCENE:
                self.mode = "active"
                self.scene_before = self.baseline
                self.active_frames = 1
                self.evt_peak = motion
                self.still = 0
                self.present = 0
                log(f"active (motion {motion:.2f}, "
                    f"diverged {diverged:.2f})")
            elif diverged < 2.0:
                # Leak the baseline toward the scene very slowly -
                # light-drift timescale (minutes), far too slow to
                # absorb any real arrival.
                self.baseline = bytes(
                    (a * 98 + b * 2) // 100
                    for a, b in zip(self.baseline, self.slow))
            elif drift < self.drift_lo:
                # The 2.0-4.0 band used to be a dead zone: no leak,
                # no entry, so slow drift accumulated there until it
                # crossed NEW_SCENE and fired as a fake arrival. Leak
                # gently on calm frames only (tau ~13 s) - tracks
                # sunlight ramps, still far too slow to chase a real
                # placement, which moves drift while it happens.
                self.baseline = bytes(
                    (a * 995 + b * 5) // 1000
                    for a, b in zip(self.baseline, self.slow))
            return None

        if self.mode == "active":
            self.active_frames += 1
            if motion > self.evt_peak:
                self.evt_peak = motion
            scene_diff = mean_diff(self.slow, self.scene_before)
            if drift < self.drift_lo:
                self.still += 1
            else:
                self.still = max(0, self.still - 2)
            if scene_diff > NEW_SCENE and drift < PRESENCE_DRIFT:
                self.present += 1
            else:
                self.present = max(0, self.present - 2)
            if self.still >= DRIFT_NEED:
                return self._exit_active(scene_diff, "settle")
            if self.present >= PRESENCE_NEED:
                return self._exit_active(scene_diff, "presence")
            if self.active_frames > ACTIVE_MAX:
                log("active timeout - back to idle")
                self.baseline = self.slow
                self.mode = "idle"
            return None

        # cooldown: normally just a refractory period, but real motion
        # ends it early - a fresh placement must never be eaten by the
        # previous capture's cooldown. The scene gates in "active"
        # keep the early exit honest (a retreating hand settles back
        # to the scene_before and is suppressed there).
        if motion > self.change_hi:
            self.mode = "active"
            self.scene_before = self.baseline
            self.active_frames = 1
            self.evt_peak = motion
            self.still = 0
            self.present = 0
            log(f"cooldown cut short by motion {motion:.2f} - active")
            return None
        self.cool -= 1
        if self.cool <= 0:
            self.baseline = self.slow
            self.mode = "idle"
        return None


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


def sharpness_small(frame):
    """Cheap sharpness on a half-res luma - for ranking buffered frames."""
    img = luma_image(frame).resize((W // 2, H // 2))
    return ImageStat.Stat(img.filter(ImageFilter.FIND_EDGES)).mean[0]


def pick_sharpest(frames):
    """The crispest of the recent frames - a held item's best moment."""
    return max(frames, key=sharpness_small)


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
    log("eyed v1.7 starting (cores 0-1 by unit, mule-yielding)")
    proc = None
    trig = Trigger()
    buf = collections.deque(maxlen=12)  # ~0.8 s of frames for best-pick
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

        buf.append(frame)
        decision = trig.feed(thumb(frame))
        if decision:
            handle_capture(pick_sharpest(list(buf)), decision)


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        sys.exit(0)
