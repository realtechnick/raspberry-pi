#!/usr/bin/env python3
"""Droplets feed adapter: day_outline.json -> droplets frame.

Reads the board's live outline (the same file the classic board
renders), builds droplet specs per FEED_CONTRACT.md — Maddy's
tags when present, Secundo's inference fallback when not — and
renders one droplets frame.

STAGING tool (v57, 2026-12-17): writes a PNG where told; it
never touches board.png, page_override, or the live page. The
flip to production waits for Boss's word.

Usage: droplets_feed.py [outline.json] [out.png] [hour]
"""
import json
import os
import re
import sys
from datetime import datetime

import droplets as D

OUT_WORDS = ("ship", "pick up", "pickup", "drop off", "store",
             "ups", "post office", "pharmacy", "appointment",
             "returns", "grocery", "groceries", "library",
             "price chopper", "walmart", "target", "errand")
TOGETHER_WORDS = ("hair", "game", "movie", "walk", "date night")


def parse_time(s):
    """'7:30 PM' -> 19.5 ; '' / unparseable -> None."""
    if not s:
        return None
    m = re.match(r"\s*(\d{1,2})(?::(\d{2}))?\s*([AaPp][Mm])", s)
    if not m:
        return None
    h = int(m.group(1)) % 12
    if m.group(3).lower() == "pm":
        h += 12
    return h + int(m.group(2) or 0) / 60.0


def infer(row, dish, menu):
    """FEED_CONTRACT fallback order. Gets it wrong sometimes —
    a tag always wins."""
    label = row.get("label", "")
    low = label.lower()
    sub = (row.get("sub") or "").lower()
    if label in menu or (dish and dish.lower() in low):
        return "dinner"
    if "kelsie" in low or "kelsie" in sub \
            or low.startswith("bra "):
        return "kelsie"
    if low.startswith("nick ") or "nick lists" in low:
        return "nick"
    if any(k in low for k in OUT_WORDS):
        return "out"
    if any(k in low for k in TOGETHER_WORDS):
        return "together"
    return "home"


def build_items(outline):
    items, done, crit = [], set(), set()
    dinner = outline.get("dinner") or {}
    dish = dinner.get("dish")
    menu = dinner.get("menu") or []
    for row in outline.get("schedule") or []:
        label = (row.get("label") or "").strip()
        if not label:
            continue
        if dish and (label == dish
                     or label.lower() == "dinner plan"):
            continue  # the dinner block renders it as the hub
        cluster = row.get("cluster")
        if cluster not in D.CLUSTERS:
            cluster = infer(row, dish, menu)
        try:
            imp = float(row.get("imp") or 1.0)
        except (TypeError, ValueError):
            imp = 1.0
        items.append(D._it(
            label, cluster, imp=imp,
            kind=row.get("kind") or "normal",
            sub=(row.get("sub") or None),
            part_of=row.get("part_of"),
            link=row.get("link"),
            time=parse_time(row.get("time", ""))))
        if row.get("done"):
            done.add(label)
        if row.get("crit"):
            crit.add(label)
    if dish:
        if dinner.get("done"):
            # dinner done means the whole dinner family:
            # hub AND its menu minis together (Boss,
            # 2026-12-18 -- the ravioli catch)
            done.add(dish)
            for mitem in menu:
                done.add(mitem)
        serves = dinner.get("serves") or ""
        sub = ("tonight · for two" if "Nick + Kelsie" in serves
               else "tonight")
        items.append(D._it(dish, "dinner", imp=1.08, kind="hub",
                           sub=sub))
        for mitem in menu:
            items.append(D._it(mitem, "dinner", imp=0.90,
                               kind="mini", part_of=dish))
        grade = dinner.get("grade")
        if dinner.get("done") and grade not in (None, ""):
            # the rating droplet (Boss, 2026-12-21; tiers
            # 2026-12-22): on a night dinner earned a grade,
            # a verdict droplet hangs off the hub as one more
            # satellite, wearing the grade as its label. Only
            # once dinner is done — no grade, no droplet; not
            # done, no droplet. The grade picks the shape:
            # 8-10 a dusty-rose heart, 6-7 a green rounded
            # box, 5 or lower a brown poop.
            try:
                gv = float(str(grade).strip())
            except ValueError:
                gv = 10.0
            tier = "heart" if gv >= 8 else \
                "box" if gv >= 6 else "poop"
            item = D._it(str(grade), "dinner", imp=0.92,
                         kind="rating", part_of=dish)
            item["tier"] = tier
            items.append(item)
    return items, done, crit


def _ordinal(day):
    if 11 <= day % 100 <= 13:
        return f"{day}th"
    return f"{day}" + {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")


def render_frame(outline_path, out_path, hour=None):
    now = datetime.now()
    if hour is None:
        hour = now.hour + now.minute / 60.0
    with open(outline_path) as f:
        outline = json.load(f)
    items, done, crit = build_items(outline)

    weather = "clear"
    wx_path = os.path.join(os.path.dirname(outline_path),
                           "wx_cache.json")
    try:
        with open(wx_path) as f:
            wx = json.load(f)
        weather = D.wx_from_wmo(wx[6])
    except Exception:
        pass
    # wx_override (Boss preview hook, 2026-12-28): a file in
    # ~/board/ holding one condition word replaces the live
    # weather for BOTH the baked render and bubbled's animated
    # layer, so any sky can be auditioned on the panel. Delete
    # the file and the next render is back to live weather.
    try:
        with open(os.path.join(os.path.dirname(outline_path),
                               "wx_override")) as f:
            _ovr = f.read().strip().lower()
        if _ovr in ("clear", "overcast", "rain", "snow"):
            weather = _ovr
    except Exception:
        pass

    # theme (2026-12-28): a file beside the outline holding
    # "warm" selects the warm theme; absent/anything else is
    # classic. Read on every render so set_theme.sh swaps the
    # board live on the next cycle, no restarts.
    try:
        with open(os.path.join(os.path.dirname(outline_path),
                               "theme")) as f:
            D.apply_theme(f.read().strip().lower())
    except Exception:
        pass

    # sensor lines for the masthead (Boss, 2026-12-29): the
    # SwitchBot listener keeps ~/board/sensors/switchbot.json
    # fresh; a reading older than 15 minutes reads as no signal.
    # The indoor line is a placeholder until the BME280 lands.
    outdoor = "Outdoor: no signal"
    try:
        with open(os.path.join(os.path.dirname(outline_path),
                               "sensors", "switchbot.json")) as f:
            sb = json.load(f)
        seen = datetime.strptime(sb["seen_at"], "%Y-%m-%dT%H:%M:%S%z")
        age = (now.astimezone() - seen).total_seconds()
        if age <= 900:
            outdoor = (f"Outdoor: {sb['temp_f']:.1f}\u00b0F"
                       f" \u00b7 {sb['humidity_pct']}%")
    except Exception:
        pass
    D.SENSOR_LINES = [outdoor, "Indoor temp: coming soon"]

    D.DONE_SET = done
    D.CRIT = crit
    D.DAY_TITLE = now.strftime("%A")
    D.DAY_SUB = now.strftime("%B ") + _ordinal(now.day)
    stack = D.render_stack(hour, items=items, weather=weather)
    frame = D.stack_frame(hour, 3.0, stack=stack)
    # Night tint (Boss, 2026-12-22): baked into every layer --
    # composite, bg, fg -- and exported so bubbled can match
    # its aurora, beads and sparkles to the same scale.
    tf, tscale = D.night_tint(hour)
    frame = D.apply_tint(frame, tscale)
    frame.convert("RGB").save(out_path)
    # production split for the live layers (v63): bg.png is what
    # swaybg shows in split mode, fg.png is glassd's glass, and
    # threads.json drives bubbled's beads. Written beside the
    # composite every render; temp + rename so the daemons
    # never read a half-written file.
    split_dir = os.path.dirname(os.path.abspath(out_path))
    bg, fg = stack
    bg = D.apply_tint(bg, tscale)
    fg = D.apply_tint(fg, tscale)
    bg.convert("RGB").save(out_path + ".bg_tmp.png")
    os.replace(out_path + ".bg_tmp.png",
               os.path.join(split_dir, "bg.png"))
    fg.save(out_path + ".fg_tmp.png")
    os.replace(out_path + ".fg_tmp.png",
               os.path.join(split_dir, "fg.png"))
    # thank-you bubble pops (Boss, 2026-12-30): a droplet
    # that transitioned open->done since the previous render
    # of the SAME day releases one bubble, formed from its
    # own done-glow; bubbled animates it. State lives beside
    # threads.json; a new day resets the baseline, so a fresh
    # pack never pops the items it arrived with already done.
    import time as _time
    pops = []
    try:
        state_path = os.path.join(split_dir, "pops_state.json")
        day_key = now.strftime("%Y-%m-%d")
        prev = None
        try:
            with open(state_path) as f:
                st = json.load(f)
            if st.get("day") == day_key:
                prev = set(st.get("done") or [])
        except Exception:
            prev = None
        if prev is not None:
            spots = {s[0]: s for s in D.LABEL_SPOTS}
            dish_label = (outline.get("dinner") or {}).get("dish")
            fresh = sorted(done - prev,
                           key=lambda l: (l != dish_label, l))
            for label in fresh[:3]:
                s = spots.get(label)
                if not s:
                    continue
                if D.COMPLETE_DAY:
                    col = (255, 176, 66)
                elif label in crit:
                    col = (240, 70, 48)
                else:
                    col = (46, 196, 104)
                pops.append([round(s[1]), round(s[2]),
                             round(s[3]), col[0], col[1],
                             col[2], round(_time.time(), 1)])
        with open(state_path + ".tmp", "w") as f:
            json.dump({"day": day_key, "done": sorted(done)}, f)
        os.replace(state_path + ".tmp", state_path)
    except Exception:
        pops = []
    import zlib as _zl
    data = dict(
        threads=[dict(frm=p["frm"], to=p["to"],
                      pts=[[round(x), round(y)]
                           for x, y in p["pts"]])
                 for p in D.THREAD_PATHS],
        blobs=[[round(x), round(y), round(r), sq]
               for (x, y, r, sq) in D.BLOB_SPOTS],
        # weather for bubbled's animated layer (Boss,
        # 2026-12-28): the condition word plus the rain-drip
        # anchors (droplet bottoms, with the label crc the
        # drip timing derives from)
        wx=weather,
        drips=[[round(x), round(y), round(r), sq,
                _zl.crc32(label.encode())]
               for (x, y, r, sq, label) in D.DRIP_SPOTS],
        sparkles=[[round(x), round(y), round(sz, 1),
                   round(ph, 2)]
                  for (x, y, sz, ph) in D.SPARKLE_SPOTS],
        bands=[[by, amp, col[0], col[1], col[2], a, th]
               for (by, amp, col, a, th) in D.RIBBONS],
        pops=pops,
        complete=1 if D.COMPLETE_DAY else 0,
        dk=D.darkness(hour),
        tint=[round(x, 3) for x in tscale])
    with open(out_path + ".threads_tmp.json", "w") as f:
        json.dump(data, f)
    os.replace(out_path + ".threads_tmp.json",
               os.path.join(split_dir, "threads.json"))
    print(f"items={len(items)} done={len(done)} crit={len(crit)} "
          f"weather={weather} hour={hour:.2f} tint={tf:.2f} "
          f"-> {out_path}")


def main():
    outline_path = (sys.argv[1] if len(sys.argv) > 1
                    else "/home/technick/board/day_outline.json")
    out_path = (sys.argv[2] if len(sys.argv) > 2
                else "/home/technick/board/droplets/staged.png")
    hour = (float(sys.argv[3]) if len(sys.argv) > 3 else None)
    render_frame(outline_path, out_path, hour)


if __name__ == "__main__":
    main()
