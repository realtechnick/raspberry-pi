#!/usr/bin/env python3
"""musepi board daemon: re-render + re-show the main board every 30s,
aligned to the :00/:30 wall-clock boundaries so the clock stays true.

Announcement etiquette: while an announcement or alert owns the
background (swaybg serving anything but board.png, or the alert pulse
running), the daemon still re-renders (so the board is fresh) but does
NOT swap the picture. Once the background is free again — e.g. after a
dismiss kills swaybg — the next cycle restores the board by itself.
No workspace switching: swaybg is per-output, so the swap never yanks
Boss off the workspace he's using.
"""
import glob
import os
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
BOARD = os.path.join(HOME, "board", "board.py")
BOARD_PNG = os.path.join(HOME, "board", "board.png")
LOG = os.path.join(HOME, "board", "boardd.log")
XDG_DIRS = ["/run/user/1000", "/tmp/gui-xdg"]


def log(msg):
    try:
        with open(LOG, "a") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except Exception:
        pass


def swaybg_images():
    out = subprocess.run(["pgrep", "-x", "swaybg"],
                         capture_output=True, text=True).stdout.split()
    imgs = []
    for pid in out:
        try:
            args = open(f"/proc/{pid}/cmdline", "rb").read() \
                .decode().split("\0")
            if "-i" in args:
                imgs.append((int(pid), args[args.index("-i") + 1]))
        except Exception:
            pass
    return imgs


def pulse_running():
    pat = "^/bin/bash " + HOME + "/announce/pulse.sh$"
    return subprocess.run(["pgrep", "-f", pat],
                          capture_output=True).returncode == 0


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
    return env


def theme_arg():
    """Manual theme override: ~/board/theme_override containing
    light|dark wins over the sun-driven auto choice. Delete the file
    (or write auto) to go back to following the sun."""
    try:
        v = open(os.path.join(HOME, "board", "theme_override")) \
            .read().strip()
        if v in ("light", "dark"):
            return ["--theme", v]
    except Exception:
        pass
    return []


def page_arg():
    """Page override: ~/board/page_override containing a page name
    (inventory) renders that page instead of the main board."""
    try:
        v = open(os.path.join(HOME, "board", "page_override")) \
            .read().strip()
        if v in ("inventory",):
            return ["--page", v]
    except Exception:
        pass
    return []


def recipe_arg():
    """Manual recipe-mode override: ~/board/recipe_override containing
    on|off wins over the dinner-hours auto window (16:00-20:00)."""
    try:
        v = open(os.path.join(HOME, "board", "recipe_override")) \
            .read().strip()
        if v in ("on", "off"):
            return ["--recipe", v]
    except Exception:
        pass
    return []


def main():
    log("boardd start")
    while True:
        try:
            if not pulse_running():
                subprocess.run([sys.executable, BOARD] + theme_arg()
                               + recipe_arg() + page_arg(),
                               capture_output=True, timeout=90)
                imgs = swaybg_images()
                owned = imgs and all(p.endswith("board.png")
                                     for _, p in imgs)
                if not imgs or owned:
                    env = sway_env()
                    old = [pid for pid, _ in imgs]
                    subprocess.run(
                        ["swaymsg", "exec",
                         f"swaybg -o '*' -i {BOARD_PNG} -m fill"],
                        env=env, capture_output=True)
                    time.sleep(0.8)
                    for pid in old:
                        try:
                            os.kill(pid, 15)
                        except Exception:
                            pass
        except Exception as e:
            log(f"cycle error: {e}")
        time.sleep(30 - (time.time() % 30))


if __name__ == "__main__":
    main()
