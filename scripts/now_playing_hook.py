#!/usr/bin/env python3
"""librespot --onevent hook for musepi: maintains the
now-playing state file under /run/musepi-np.

Installed at /usr/local/bin/musepi-onevent.py and wired via ONEVENT
in /etc/raspotify/conf. Runs as the raspotify service user on every
player event. board.py reads the state file each render: while a
track is active the now-playing card replaces the portrait panel;
when playback ends (stopped / session gone) the portrait returns.

Also appends one compact line per event to /tmp/onevent.log --
that log is how the real env-var set was verified.
"""
import json
import os
import time
import urllib.request

# NOTE: raspotify runs with PrivateTmp=yes, so the service's /tmp is
# a private namespace nobody else can see. State lives under /run
# instead, which is shared and world-readable.
BASE = "/run/musepi-np"
STATE = BASE + "/now_playing.json"
LOG = BASE + "/onevent.log"
COVER_DIR = BASE


def load_state():
    try:
        with open(STATE) as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(st):
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f)
    os.replace(tmp, STATE)


def main():
    try:
        os.makedirs(BASE, exist_ok=True)
    except Exception:
        pass
    env = os.environ
    ev = env.get("PLAYER_EVENT", "")
    now = time.time()
    st = load_state()

    try:
        with open(LOG, "a") as f:
            keys = ["TRACK_ID", "NAME", "ARTISTS", "ALBUM", "COVER_URL",
                    "DURATION_MS", "POSITION_MS", "VOLUME",
                    "CLIENT_NAME", "OLD_TRACK_ID"]
            got = {k: env.get(k) for k in keys if env.get(k)}
            f.write(json.dumps({"t": now, "event": ev, **got}) + "\n")
    except Exception:
        pass

    if ev in ("changed", "started"):
        st = {"active": True, "paused": False,
              "track_id": env.get("TRACK_ID", ""),
              "name": env.get("NAME", ""),
              "artists": env.get("ARTISTS", ""),
              "album": env.get("ALBUM", ""),
              "cover_url": env.get("COVER_URL", ""),
              "duration_ms": int(env.get("DURATION_MS") or 0),
              "position_ms": int(env.get("POSITION_MS") or 0),
              "position_at": now, "updated_at": now, "event": ev}
        url = st["cover_url"]
        if url and st["track_id"]:
            dest = os.path.join(COVER_DIR,
                                "np_cover_%s.jpg" % st["track_id"])
            if not os.path.exists(dest):
                try:
                    req = urllib.request.Request(
                        url, headers={"User-Agent": "musepi-board"})
                    with urllib.request.urlopen(req, timeout=6) as r:
                        data = r.read()
                    with open(dest, "wb") as f:
                        f.write(data)
                except Exception:
                    dest = ""
            st["cover"] = dest
    elif ev == "playing":
        st["active"] = True
        st["paused"] = False
        if env.get("POSITION_MS"):
            st["position_ms"] = int(env["POSITION_MS"])
        st["position_at"] = now
        st["updated_at"] = now
        st["event"] = ev
    elif ev == "paused":
        # freeze the extrapolated position before flagging paused
        if st.get("active") and not st.get("paused"):
            pos = st.get("position_ms", 0) + \
                int((now - st.get("position_at", now)) * 1000)
            dur = st.get("duration_ms", 0)
            st["position_ms"] = min(pos, dur) if dur else pos
        st["paused"] = True
        st["position_at"] = now
        st["updated_at"] = now
        st["event"] = ev
    elif ev in ("stopped", "session_disconnected", "session_deleted"):
        st["active"] = False
        st["paused"] = False
        st["updated_at"] = now
        st["event"] = ev
    elif ev == "seeked":
        if env.get("POSITION_MS"):
            st["position_ms"] = int(env["POSITION_MS"])
            st["position_at"] = now
            st["updated_at"] = now
    else:
        # volume/shuffle/repeat/etc: keep the state fresh, change nothing
        if st.get("active"):
            st["updated_at"] = now

    save_state(st)


if __name__ == "__main__":
    main()
