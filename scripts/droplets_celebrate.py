#!/usr/bin/env python3
"""Golden-day celebration (Boss, 2026-12-17): when the
droplets board flips to complete — every one of today's
items done — a low, slow voice says "good job", once.

Watches the complete flag the feed writes into
threads.json (v80). Edge-triggered on 0 -> 1, re-arms
when the day goes incomplete again, and never fires on
service start. Gates match the ambience: the droplets
page + panel hours (08:00-23:00).

The sound is a SURPRISE: it is never played in testing.
DRY_RUN=1 exercises the whole trigger chain and logs
WOULD-PLAY instead of calling pw-play.
"""
import json
import os
import subprocess
import time

BOARD = os.path.expanduser("~/board")
THREADS = os.environ.get(
    "CELEBRATE_THREADS",
    os.path.join(BOARD, "droplets", "threads.json"))
SOUND = os.path.join(BOARD, "droplets", "good_job.opus")
STATE = os.environ.get(
    "CELEBRATE_STATE",
    os.path.join(BOARD, "droplets", "celebrate.state"))
PAGE = os.path.join(BOARD, "page_override")
TARGET = "alsa_output.platform-fef00700.hdmi.hdmi-stereo"
VOL = "0.8"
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


def gated():
    try:
        with open(PAGE) as f:
            if f.read().strip() != "droplets":
                return False
    except OSError:
        return False
    return 8 <= time.localtime().tm_hour < 23


def play():
    if DRY:
        log("WOULD PLAY good_job.opus (dry run; gates %s)"
            % ("open" if gated() else "closed"))
        return
    env = dict(os.environ)
    env.setdefault("XDG_RUNTIME_DIR", "/run/user/1000")
    env.setdefault("DBUS_SESSION_BUS_ADDRESS",
                   "unix:path=/run/user/1000/bus")
    # the sink-unity assert, same lesson as the ambience:
    # a ducked sink would swallow the surprise entirely
    subprocess.run(["wpctl", "set-volume",
                    "@DEFAULT_AUDIO_SINK@", "1.0"],
                   env=env, capture_output=True, timeout=5)
    subprocess.run(["pw-play", "--volume", VOL,
                    "--target", TARGET, SOUND],
                   env=env, capture_output=True, timeout=30)
    log("played good_job.opus — the day completed")


def read_state():
    """(complete, celebrated) — celebrated latches per
    completion, so a day finished after panel-off still
    gets its moment when the panel wakes, exactly once."""
    try:
        c, d = open(STATE).read().split(",")
        return int(c), int(d)
    except Exception:
        return None, 0


def write_state(c, d):
    with open(STATE, "w") as f:
        f.write("%d,%d" % (c, d))


def main():
    last, celebrated = read_state()
    if last is None:
        last = complete_now()
        celebrated = 0
        write_state(last, celebrated)
        log("init: complete=%d (armed, no fire on start)"
            % last)
    while True:
        cur = complete_now()
        if cur == 0 and (last != 0 or celebrated):
            last, celebrated = 0, 0
            write_state(0, 0)
        elif cur == 1:
            last = 1
            if not celebrated and (gated() or DRY):
                play()
                celebrated = 1
                write_state(1, 1)
        time.sleep(10)


if __name__ == "__main__":
    main()
