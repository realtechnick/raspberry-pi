#!/usr/bin/env python3
"""Golden-day celebration: when the droplets board
flips to complete — every one of today's items done —
the panel plays Boss's completion clip (the Watts
wave/ocean passage, his pick 2026-12-18, converted
from his m4a upload to Opus: pw-play cannot decode
AAC, and Opus is what the board's audio already
speaks).

Watches the complete flag the feed writes into
threads.json (v80). Latched per completion: fires
exactly once, re-arms when the day goes incomplete
again, and never fires on service start. Gates: the
droplets page + panel hours (08:00-23:00) — and a
completion first seen while the panel is off is
HELD until 10:00, when Boss is up, instead of firing
at 08:00 (his call after the first celebration voice
proved far too loud far too early).

History: v1 played a slow low TTS "good job" at 0.8 —
Boss: "terrifying, sounded like a possessed robot."
The clip that replaced it is his own upload, heard by
his ears first. DRY_RUN=1 exercises the trigger chain
and logs WOULD-PLAY instead of calling pw-play.
"""
import json
import os
import subprocess
import time

BOARD = os.path.expanduser("~/board")
THREADS = os.environ.get(
    "CELEBRATE_THREADS",
    os.path.join(BOARD, "droplets", "threads.json"))
SOUND = os.path.join(BOARD, "droplets", "completion.opus")
STATE = os.environ.get(
    "CELEBRATE_STATE",
    os.path.join(BOARD, "droplets", "celebrate.state"))
PAGE = os.path.join(BOARD, "page_override")
TARGET = "alsa_output.platform-fef00700.hdmi.hdmi-stereo"
VOL = "0.4"
DRY = os.environ.get("DRY_RUN") == "1"


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
    print(line, flush=True)
    try:
        with open(os.path.join(BOARD, "celebrate.log"),
                  "a") as f:
            f.write(line + "\n")
    except OSError:
        pass


def complete_now():
    try:
        with open(THREADS) as f:
            return int(json.load(f).get("complete", 0))
    except Exception:
        return 0


def page_ok():
    try:
        with open(PAGE) as f:
            return f.read().strip() == "droplets"
    except OSError:
        return False


def gated():
    return page_ok() and 8 <= time.localtime().tm_hour < 23


def should_play(hour, held, page_ok=True):
    """Fresh completion: play at once in panel hours.
    Held completion (finished while the panel was off):
    wait until 10:00, when Boss is up."""
    if not page_ok:
        return False
    if held:
        return 10 <= hour < 23
    return 8 <= hour < 23


def play():
    if DRY:
        log("WOULD PLAY completion.opus (dry run; "
            "gates %s)" % ("open" if gated() else "closed"))
        return
    env = dict(os.environ)
    env.setdefault("XDG_RUNTIME_DIR", "/run/user/1000")
    env.setdefault("DBUS_SESSION_BUS_ADDRESS",
                   "unix:path=/run/user/1000/bus")
    # the sink-unity assert, same lesson as the ambience:
    # a ducked sink would swallow the moment entirely
    subprocess.run(["wpctl", "set-volume",
                    "@DEFAULT_AUDIO_SINK@", "1.0"],
                   env=env, capture_output=True, timeout=5)
    subprocess.run(["pw-play", "--volume", VOL,
                    "--target", TARGET, SOUND],
                   env=env, capture_output=True, timeout=60)
    log("played completion.opus — the day completed")


def read_state():
    """(complete, celebrated, held) — celebrated latches
    per completion, so a day finished after panel-off
    still gets its moment, exactly once; held marks a
    completion first seen while the panel was off, so
    it waits for 10:00 instead of firing at 08:00.
    Two-field state files from v80 still parse."""
    try:
        parts = open(STATE).read().split(",")
        c, d = int(parts[0]), int(parts[1])
        held = int(parts[2]) if len(parts) > 2 else 0
        return c, d, held
    except Exception:
        return None, 0, 0


def write_state(c, d, held=0):
    with open(STATE, "w") as f:
        f.write("%d,%d,%d" % (c, d, held))


def main():
    last, celebrated, held = read_state()
    if last is None:
        last = complete_now()
        celebrated = 0
        held = 0
        write_state(last, celebrated, held)
        log("init: complete=%d (armed, no fire on start)"
            % last)
    while True:
        cur = complete_now()
        if cur == 0 and (last != 0 or celebrated or held):
            last, celebrated, held = 0, 0, 0
            write_state(0, 0, 0)
        elif cur == 1:
            last = 1
            if not celebrated:
                hour = time.localtime().tm_hour
                if DRY or should_play(hour, held, page_ok()):
                    play()
                    celebrated = 1
                    write_state(1, 1, held)
                elif not held and not (8 <= hour < 23):
                    held = 1
                    write_state(1, 0, 1)
                    log("completion held overnight; "
                        "celebration waits for 10:00")
        time.sleep(10)


if __name__ == "__main__":
    main()
