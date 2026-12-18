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

Lights (2026-12-05): the christmas string lights are NOT this
daemon's job any more — lightsd, a layer-shell overlay client
(snow/lightsd.c), draws and animates them live. The swap-frame
ticker that used to live here (two pre-built 4K JPEGs swapped
once a second) was retired at Boss's word once the snow overlay
proved the pattern: the builds churned ~68 MB a cycle and the
swaps hitched the snow. Same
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
LOG = os.path.join(HOME, "board", "boardd.log")
HL_NOW = os.path.join(HOME, "board", "hl_now")
TICK = os.path.join(HOME, "announce", "tick.wav")
XDG_DIRS = ["/run/user/1000", "/tmp/gui-xdg"]
SWAP_LOCK = threading.Lock()
_hl_state = {"primed": False, "label": ""}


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
        if v in ("inventory", "timeview", "droplets"):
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


def output_active():
    """Is the panel output actually on? A tick for a dark panel is
    a sound effect for nobody. Fail quiet: any doubt, no tick."""
    try:
        out = subprocess.run(["swaymsg", "-t", "get_outputs"],
                             env=sway_env(), capture_output=True,
                             text=True, timeout=5)
        return any(o.get("active")
                   for o in json.loads(out.stdout or "[]"))
    except Exception:
        return False


_output_state = {"active": None, "checked": 0.0}


def output_return_check():
    """The 2026-12-18 wake lesson: when the panel output goes
    off and comes back (panel_off.sh / panel_on.sh), a swaybg
    started against the dead output can sit unpresented
    indefinitely -- process alive, image right, screen dark.
    Watch for the output's return edge (from the watch
    thread -- the main loop is busy rendering) and
    re-swap at once instead of waiting for the next full
    render (which can lag minutes behind the wake on the
    droplets page). do_swap already refuses to stomp a
    foreign (card) swaybg, and a spurious edge costs one
    seamless swaybg churn. Primed on first read: no swap
    for the state boardd starts in."""
    now = time.time()
    if now - _output_state["checked"] < 2.0:
        return
    _output_state["checked"] = now
    cur = output_active()
    prev = _output_state["active"]
    _output_state["active"] = cur
    if prev is False and cur:
        log("output returned: re-swapping swaybg")
        do_swap()


def _output_watch_loop():
    """output_return_check on its own thread: the main loop
    spends most of its life inside full_cycle's render on
    the droplets page, so a 25 s panel-off window can fall
    entirely between two main-loop iterations and the edge
    is never seen (proven 2026-12-18: the check existed and
    never fired). do_swap is lock-serialized, so calling it
    from here is safe."""
    while True:
        try:
            output_return_check()
        except Exception:
            pass
        time.sleep(0.5)


def tick_check():
    """A little sound when the day timeline's highlight bar moves
    to a different task (Boss, 2026-12-10). board.py publishes the
    highlighted row's label to ~/board/hl_now on every render; this
    runs after a successful full cycle and compares. The move is
    recorded even when the tick itself is gated off (panel dark,
    an announcement owns the screen, Spotify playing), so a stale
    move never dings late. The first read after boardd starts only
    primes the state - no tick for wherever the bar already sits."""
    try:
        label = open(HL_NOW).read().strip()
    except Exception:
        return
    prev = _hl_state["label"]
    _hl_state["label"] = label
    if not _hl_state["primed"]:
        _hl_state["primed"] = True
        return
    if not label or not prev or label == prev:
        return
    if not output_active():
        return
    imgs = swaybg_images()
    if imgs and not all(daemon_owned(p) for _, p in imgs):
        return
    st = np_state()
    if st is False or (isinstance(st, dict) and st.get("playing")):
        return
    try:
        subprocess.Popen(["pw-play", TICK],
                         stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        log(f"hl tick: {prev!r} -> {label!r}")
    except Exception:
        pass


def full_cycle():
    if pulse_running():
        return
    r = subprocess.run([sys.executable, BOARD] + theme_arg()
                       + recipe_arg() + page_arg(),
                       capture_output=True, timeout=90)
    if r.returncode != 0:
        # a failed render used to be invisible: the board just
        # froze on the last good frame (2026-12-06). Log it.
        err = r.stderr.decode(errors="replace").strip().splitlines()
        log("render FAILED rc=%d: %s" % (r.returncode,
            err[-1] if err else "no stderr"))
    do_swap()
    if r.returncode == 0:
        tick_check()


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
                "playing": st.get("status") == "playing",
                "active": bool(st.get("is_active"))}
    except Exception:
        return False


LOOP_FLAG = os.path.join(HOME, "board", "loop_frozen_by_boardd")
YIELD = os.path.join(HOME, "board", "np_yield")
PAUSE_TIMEOUT = 300
_pause = {"uri": None, "since": None, "yielded": False}


def _set_yield(on):
    try:
        if on:
            with open(YIELD, "w") as fh:
                fh.write(str(int(time.time())))
        elif os.path.exists(YIELD):
            os.unlink(YIELD)
    except Exception:
        pass


def np_display(st):
    """Display verdict for the portrait slot, from np_state()'s
    value: 'music' (now-playing card), 'portrait' (the avatar), or
    'unknown' (a failed read - change nothing).

    Boss's pause timeout (2026-12-11): a track paused for over
    five minutes gives the slot back to the avatar. Spotify
    Connect sessions outlive the phone app - an abandoned pause
    would otherwise hold the board forever, and Boss would have
    to reconnect the device just to release it. The yield is
    published as ~/board/np_yield so board.py and portraitd read
    the same verdict; playing again, a different track, or an
    unload clears it. A loaded track whose session is already
    inactive (is_active false - an abandoned Connect device)
    yields immediately, no timer needed."""
    if st is False:
        return "unknown"
    if st is None:
        _pause.update(uri=None, since=None, yielded=False)
        _set_yield(False)
        return "portrait"
    if st.get("playing"):
        _pause.update(uri=st.get("uri"), since=None, yielded=False)
        _set_yield(False)
        return "music"
    if not st.get("active"):
        _pause.update(uri=None, since=None, yielded=False)
        _set_yield(False)
        return "portrait"
    now = time.time()
    if _pause["uri"] != st.get("uri") or _pause["since"] is None:
        _pause.update(uri=st.get("uri"), since=now, yielded=False)
        _set_yield(False)
        return "music"
    if not _pause["yielded"] and now - _pause["since"] >= PAUSE_TIMEOUT:
        _pause["yielded"] = True
        _set_yield(True)
        log("np yield: paused over 5 min - portrait returns")
    return "portrait" if _pause["yielded"] else "music"


def _tunes_pid():
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open("/proc/%s/cmdline" % pid, "rb") as fh:
                cmd = fh.read().replace(b"\0", b" ").decode(
                    "utf-8", "replace")
        except OSError:
            continue
        if "pw-play" in cmd and "/board/themes/" in cmd:
            return int(pid)
    return None


def _proc_state(pid):
    try:
        with open("/proc/%s/stat" % pid) as fh:
            return fh.read().rsplit(")", 1)[1].split()[0]
    except OSError:
        return None


def music_gate(st):
    """Board music yields to Spotify (Boss, 2026-12-06): while
    Soloist is actively playing, freeze the season loop's pw-play
    (SIGSTOP); release it when playback stops or pauses. Called
    with np_state()'s value on every poll: dict = loaded,
    None = stopped, False = unknown (a failed read changes
    nothing, per np_state's contract). Only ever releases a
    freeze it owns (LOOP_FLAG), so report_card's announcement
    freezes are never undone early; re-asserts every poll, so
    an outside SIGCONT heals within one cycle."""
    import signal
    if st is False:
        return
    playing = isinstance(st, dict) and bool(st.get("playing"))
    pid = _tunes_pid()
    if pid is None:
        return
    state = _proc_state(pid)
    if playing and state != "T":
        try:
            os.kill(pid, signal.SIGSTOP)
            with open(LOOP_FLAG, "w") as fh:
                fh.write(str(pid))
            log("music gate: loop frozen for spotify")
        except OSError:
            pass
    elif not playing and state == "T" and os.path.exists(LOOP_FLAG):
        try:
            os.kill(pid, signal.SIGCONT)
            os.unlink(LOOP_FLAG)
            log("music gate: loop released")
        except OSError:
            pass


def main():
    log("boardd start (music mode)")
    if os.path.exists(LOOP_FLAG):
        pid = _tunes_pid()
        if pid is not None and _proc_state(pid) == "T":
            import signal
            try:
                os.kill(pid, signal.SIGCONT)
            except OSError:
                pass
        try:
            os.unlink(LOOP_FLAG)
        except OSError:
            pass
    next_full = 0.0
    music = False
    last_uri = None
    last_playing = None
    last_tile = 0.0
    threading.Thread(target=_output_watch_loop,
                     daemon=True).start()
    while True:
        try:
            now = time.time()
            if now >= next_full:
                full_cycle()
                next_full = (int(time.time()) // 30 + 1) * 30
                last_tile = time.time()
                if page_arg():
                    music = False
                else:
                    st = np_state()
                    music_gate(st)
                    disp = np_display(st)
                    if disp == "music":
                        music = True
                        last_uri = st.get("uri")
                        last_playing = st.get("playing")
                    elif disp == "portrait":
                        music = False
                        last_uri = last_playing = None
                continue
            if page_arg():
                music = False
                st = np_state()
                music_gate(st)
                np_display(st)
            else:
                st = np_state()
                music_gate(st)
                disp = np_display(st)
                if disp == "music":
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
                elif disp == "portrait" and music:
                    # playback ended, the session went inactive, or
                    # the pause timeout yielded the slot: restore
                    # the portrait at once
                    music = False
                    last_uri = last_playing = None
                    next_full = 0.0
                    continue
        except Exception as e:
            log(f"cycle error: {e}")
        time.sleep(max(0.2, min(2.0, next_full - time.time())))


if __name__ == "__main__":
    main()
