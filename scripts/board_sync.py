#!/usr/bin/env python3
"""board_sync.py -- mirror the musepi droplet board to the phone Space.

Every run (60 s timer): if the droplets frame changed since the last
successful sync, downscale it to a phone-sized JPEG and upload it, plus
a small status.json, to the public Supabase bucket `board-sync` using
the publishable key (anon role; storage policies scope anon writes to
that bucket only). The Space reads the two objects over plain HTTPS.

Key lives in ~/board/.publishable (never in git). Failures log one
line to ~/board/board_sync.log; successes are silent except for the
state file ~/board/board_sync.state.
"""
import json
import os
import sys
import time
import urllib.request

HOME = os.path.expanduser("~")
FRAME = os.path.join(HOME, "board", "droplets", "frame_cache.png")
THREADS = os.path.join(HOME, "board", "droplets", "threads.json")
OUTLINE = os.path.join(HOME, "board", "day_outline.json")
KEYFILE = os.path.join(HOME, "board", ".publishable")
STATE = os.path.join(HOME, "board", "board_sync.state")
LOG = os.path.join(HOME, "board", "board_sync.log")
BASE = ("https://zhnfwvcasoyirkzexpmj.supabase.co"
        "/storage/v1/object/board-sync")
WIDTH = 1440


def log(msg):
    try:
        with open(LOG, "a") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S ")
                     + msg + "\n")
    except OSError:
        pass


def upload(name, data, ctype, key):
    req = urllib.request.Request(BASE + "/" + name, data=data,
                                 method="POST")
    req.add_header("apikey", key)
    req.add_header("Authorization", "Bearer " + key)
    req.add_header("Content-Type", ctype)
    req.add_header("x-upsert", "true")
    with urllib.request.urlopen(req, timeout=30) as resp:
        if resp.status not in (200, 201):
            raise RuntimeError(f"{name}: HTTP {resp.status}")


def main():
    try:
        key = open(KEYFILE).read().strip()
        fmtime = os.path.getmtime(FRAME)
        last = 0.0
        if os.path.exists(STATE):
            last = float(json.load(open(STATE)).get("frame_mtime", 0))
        if fmtime <= last:
            return  # frame unchanged since last sync

        from PIL import Image
        img = Image.open(FRAME).convert("RGB")
        if img.width > WIDTH:
            img = img.resize((WIDTH, round(img.height * WIDTH
                                           / img.width)),
                             Image.LANCZOS)
        tmp = "/tmp/board_frame.jpg"
        img.save(tmp, "JPEG", quality=82)
        with open(tmp, "rb") as fh:
            jpg = fh.read()

        d = json.load(open(OUTLINE))
        rows = d.get("schedule", [])
        dinner = d.get("dinner", {})
        menu = dinner.get("menu", [])
        done = sum(1 for r in rows if r.get("done"))
        total = len(rows) + 1 + len(menu)
        if dinner.get("done"):
            done += 1 + len(menu)
        complete = 0
        try:
            complete = int(json.load(open(THREADS))
                           .get("complete", 0))
        except Exception:
            pass
        status = {
            "title": d.get("title", ""),
            "done": done,
            "total": total,
            "complete": complete,
            "frame_at": time.strftime(
                "%Y-%m-%dT%H:%M:%S%z", time.localtime(fmtime)),
        }
        upload("frame.jpg", jpg, "image/jpeg", key)
        upload("status.json", json.dumps(status).encode(),
               "application/json", key)
        json.dump({"frame_mtime": fmtime, "ok_at": time.time()},
                  open(STATE, "w"))
    except Exception as exc:  # noqa: BLE001 -- log and exit clean
        log(f"FAIL {type(exc).__name__}: {exc}")
        sys.exit(0)


if __name__ == "__main__":
    main()
