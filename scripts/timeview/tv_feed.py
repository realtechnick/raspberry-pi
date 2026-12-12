"""Feed for the time view page on the musepi (Boss, 2026-12-11:
the Frame Lab sun-arc design, graduated to the panel as the
'time view' board style, swappable via ~/board/page_override).

Timed rows from the day outline become events on the arc (the
house rule: only tasks with times appear); the weather code in
the board's wx cache picks the sky condition. A timed row's time
is its start; events run one hour unless the day says otherwise.
"""

import json
import os
from datetime import datetime

import frame
import weather

BOARD = os.path.expanduser("~/board")


def _parse_time(s):
    s = (s or "").strip()
    if not s:
        return None
    for fmt in ("%I:%M %p", "%I %p", "%H:%M"):
        try:
            t = datetime.strptime(s.upper(), fmt)
            return t.hour + t.minute / 60.0
        except ValueError:
            pass
    return None


def events():
    try:
        d = json.load(open(os.path.join(BOARD, "day_outline.json")))
    except Exception:
        return []
    out = []
    for r in d.get("schedule", []):
        if r.get("done"):
            continue
        t = _parse_time(r.get("time"))
        if t is None:
            continue
        lines = [r["sub"]] if r.get("sub") else []
        out.append(dict(start=t, end=min(24.0, t + 1.0),
                        title=r["label"], lines=lines))
    return sorted(out, key=lambda e: e["start"])


def condition():
    try:
        wx = json.load(open(os.path.join(BOARD, "wx_cache.json")))
        return weather.from_wmo(wx[6])
    except Exception:
        return "clear"


def render_now():
    return frame.draw_board(datetime.now(), blocks=events(),
                            wx=condition())
