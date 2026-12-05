#!/usr/bin/env python3
"""musepi board daemon: re-render + re-show the main board every 30s,
aligned to the :00/:30 wall-clock boundaries so the clock stays true.

Music mode (2026-12-01): while Spotify plays through the Pi, the
30s cadence is too coarse for the now-playing panel -- the cover
lags track changes and the progress bar leaps. Between full
renders the daemon therefore polls the player every ~2s and, when
the track changed or the song is playing, redraws ONLY the
now-playing panel (board.py --np-tile composites it over the
current frame) and swaps. When playback stops, a full render runs
at once so the portrait returns promptly. Polling at 2s bounds
the panel's lag at a few seconds; the full board keeps its 30s
cycle for everything else.

Announcement etiquette: while an announcement or alert owns the
background (swaybg serving anything but board.png, or the alert
pulse running), the daemon still re-renders (so the board is
fresh) but does NOT swap the picture. Once the background is free
again — e.g. after a dismiss kills swaybg — the next cycle
restores the board by itself. No workspace switching: swaybg is
per-output, so the swap never yanks Boss off the workspace he's
using. The music fast path follows the same etiquette.

Lights mode (2026-12-04): while the christmas season pack is
live, a ticker thread animates the string lights. Per 30s board
cycle it pre-builds TWO frames — the current board with the
strip drawn at bulb phase 0 and at phase 2 (each bulb toggles
to the opposite color) — and then simply swaps between those
two files once a second; no rendering happens in the swap loop
(a render-per-second version flashed the whole screen on every
swap and ran the Pi hot — Boss's call, and he was right). Same
etiquette: it never swaps over a pulse or a foreign background,
and it hands the screen back to board.png when the season ends.
"""
import glob
import importlib.util
import json
import os
import subprocess
import sys
import threading
import time

HOME = os.path.expanduser("~")
BOARD = os.path.join(HOME, "board", "board.py")
BOARD_PNG = os.path.join(HOME, "board", "board.png")
SWAP_A = os.path.join(HOME, "board", "board_swap_a.jpg")
SWAP_B = os.path.join(HOME, "board", "board_swap_b.jpg")
LOG = os.path.join(HOME, "board", "boardd.log")
XDG_DIRS = ["/run/user/1000", "/tmp/gui-xdg"]
SWAP_LOCK = threading.Lock()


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
    on|off wins over the dinner-hours auto window (17:00-20:00)."""
    try:
        v = open(os.path.join(HOME, "board", "recipe_override")) \
            .read().strip()
        if v in ("on", "off"):
            return ["--recipe", v]
    except Exception:
        pass
    return []


def daemon_owned(path):
    """A swaybg image is ours if it is a board frame in ~/board
    (board.png, board_tick.jpg, retired names included) —
    announcement cards live in ~/announce and stay foreign."""
    return (os.path.dirname(path) == os.path.join(HOME, "board")
            and os.path.basename(path).startswith("board"))


def do_swap(path=BOARD_PNG, settle=0.8):
    """Point swaybg at a daemon-owned frame (new process first,
    then retire the old) — unless an announcement or alert owns
    the screen. Serialized: the lights ticker swaps too."""
    with SWAP_LOCK:
        imgs = swaybg_images()
        owned = imgs and all(daemon_owned(p) for _, p in imgs)
        if not imgs or owned:
            env = sway_env()
            old = [pid for pid, _ in imgs]
            subprocess.run(
                ["swaymsg", "exec",
                 f"swaybg -o '*' -i {path} -m fill"],
                env=env, capture_output=True)
            time.sleep(settle)
            for pid in old:
                try:
                    os.kill(pid, 15)
                except Exception:
                    pass


def full_cycle():
    if pulse_running():
        return
    subprocess.run([sys.executable, BOARD] + theme_arg()
                   + recipe_arg() + page_arg(),
                   capture_output=True, timeout=90)
    do_swap()


SOLOIST = os.path.join(HOME, "soloist", "soloist")


def np_state():
    """Playback state, read straight from Soloist's ctl (a full
    board.py subprocess per poll cost ~1s of the cadence --
    Boss measured ~6s effective, 2026-12-01). A dict while a
    track is loaded, None when nothing is loaded, False when the
    read itself failed (unknown — callers must not treat a
    failed read as 'stopped')."""
    try:
        out = subprocess.run([SOLOIST, "ctl", "now", "--json"],
                             capture_output=True, text=True, timeout=6)
        st = json.loads(out.stdout.strip() or "null")
        if not isinstance(st, dict):
            return None
        item = st.get("item")
        if not isinstance(item, dict):
            return None
        return {"uri": item.get("uri") or "",
                "playing": st.get("status") == "playing"}
    except Exception:
        return False


def season_now():
    try:
        with open(os.path.join(HOME, "board",
                               "season_override")) as f:
            return f.read().strip() or None
    except Exception:
        return None


def load_boardmod():
    spec = importlib.util.spec_from_file_location("boardmod",
                                                  BOARD)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class LightsTicker(threading.Thread):
    """Christmas string-lights animation (Boss, 2026-12-04): while
    the christmas pack is live, the two swap frames are QUEUED UP
    once per board cycle — the current frame with the strip drawn
    at bulb phase 0 and at phase 2, so each bulb toggles between
    opposite colors — and the ticker then just swaps between
    those two ready files once a second. No rendering in the swap
    loop: the first version rebuilt the frame every second, which
    flashed the whole screen on each swap (the old swaybg was
    retired before the new one had decoded) and kept the CPU
    busy enough to heat the Pi. Frames are JPEG q92 (a 4K PNG
    encode costs ~0.9s on this Pi, JPEG ~0.12s — and the swap
    settle can stay generous, which is what kills the flash).
    Rebuilds happen when board.png or strip_base.png changes
    (a full render, or an np tile re-basing the frame). Follows
    the same announcement etiquette as every other path: never
    swap while a pulse runs or a foreign swaybg owns the
    background."""

    def __init__(self, boardmod):
        super().__init__(daemon=True)
        self.bm = boardmod
        self.frame = None
        self.frame_mt = 0.0
        self.strip = None
        self.strip_mt = 0.0
        self.built_key = None
        self.which = 0
        self.active = False

    def _refresh(self):
        from PIL import Image
        for path, attr in ((BOARD_PNG, "frame"),
                           (self.bm.STRIP_OUT, "strip")):
            try:
                mt = os.path.getmtime(path)
            except Exception:
                continue
            if mt != getattr(self, attr + "_mt"):
                try:
                    img = Image.open(path).convert("RGB")
                    img.load()  # board.png is written non-atomically
                    setattr(self, attr, img)
                    setattr(self, attr + "_mt", mt)
                except Exception:
                    pass

    def _foreign_bg(self):
        return any(not daemon_owned(p)
                   for _, p in swaybg_images())

    def _build(self):
        """Queue the two swap frames for the current board cycle:
        phase 0 and phase 2 over the lights-free strip base."""
        bm = self.bm
        theme = "dark"
        try:
            with open(bm.THEME_NOW) as f:
                theme = f.read().strip() or "dark"
        except Exception:
            pass
        for phase, path in ((0, SWAP_A), (2, SWAP_B)):
            img = self.frame.copy()
            strip = self.strip.copy()
            bm.draw_strands(strip, theme, phase=phase)
            img.paste(strip, (0, 0))
            img.save(path, quality=92)
        self.built_key = (self.frame_mt, self.strip_mt)

    def run(self):
        next_tick = time.time()
        while True:
            try:
                on = (season_now() == "christmas"
                      and not page_arg())
                if on:
                    self._refresh()
                    if self.frame is not None \
                            and self.strip is not None:
                        if not self.active:
                            log("lights ticker on")
                            self.active = True
                        if self.built_key != (self.frame_mt,
                                              self.strip_mt):
                            self._build()
                        if not pulse_running() \
                                and not self._foreign_bg():
                            do_swap(SWAP_A if self.which == 0
                                    else SWAP_B, settle=0.7)
                            self.which ^= 1
                elif self.active:
                    log("lights ticker off")
                    self.active = False
                    do_swap(BOARD_PNG)
            except Exception as e:
                log(f"lights error: {e}")
            next_tick += 1.0
            delay = next_tick - time.time()
            if delay < 0.05:
                next_tick = time.time()
                delay = 0.05
            time.sleep(delay)


def main():
    log("boardd start (music mode)")
    try:
        LightsTicker(load_boardmod()).start()
    except Exception as e:
        log(f"lights ticker unavailable: {e}")
    next_full = 0.0
    music = False
    last_uri = None
    last_playing = None
    last_tile = 0.0
    while True:
        try:
            now = time.time()
            if now >= next_full:
                full_cycle()
                next_full = (int(time.time()) // 30 + 1) * 30
                last_tile = time.time()
                st = np_state() if not page_arg() else None
                if isinstance(st, dict):
                    music = True
                    last_uri = st.get("uri")
                    last_playing = st.get("playing")
                elif st is None:
                    music = False
                    last_uri = last_playing = None
                continue
            if page_arg():
                music = False
            else:
                st = np_state()
                if isinstance(st, dict):
                    changed = (st.get("uri") != last_uri
                               or st.get("playing") != last_playing)
                    due = st.get("playing") and now - last_tile >= 2
                    if changed or due:
                        if not pulse_running():
                            last_tile = time.time()
                            subprocess.run(
                                [sys.executable, BOARD, "--np-tile"]
                                + theme_arg(),
                                capture_output=True, timeout=30)
                            do_swap()
                            if changed and st.get("uri") != last_uri:
                                log("np tile: " + str(st.get("uri")))
                            last_uri = st.get("uri")
                            last_playing = st.get("playing")
                    music = True
                elif st is None and music:
                    # playback ended: restore the portrait at once
                    music = False
                    last_uri = last_playing = None
                    next_full = 0.0
                    continue
        except Exception as e:
            log(f"cycle error: {e}")
        time.sleep(max(0.2, min(2.0, next_full - time.time())))


if __name__ == "__main__":
    main()
