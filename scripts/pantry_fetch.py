#!/usr/bin/env python3
"""Fetch LifeOS inventory alerts from Supabase and emit the small
JSON the musepi board renders in its pantry section.

Alert philosophy (Boss, 2026-11-28): no raw stock counts. Only:
- meal_flags: an out/low item that a planned meal (today..+3 days)
  actually needs — matched by name against the plan's title/details.
- use_soon: items with an exp_date within the next 7 days (or past),
  still in stock — soonest first.
- forgotten: three picks per day, rotated deterministically as a
  daily window through the pool, from in-stock freezer items
  untouched for 10+ days — the deep-storage things the household
  may have forgotten it owns. (Boss, 2026-12-11: at least three
  forgotten items on the board, not one.)

Usage: pantry_fetch.py > pantry.json
"""
import json
import re
import subprocess
import sys
from datetime import date, timedelta

CLI = "/home/hatch/workspace/custom-connectors/custom.supabase-lifeos/bin/supabase_cli.py"


def get(table, query):
    out = subprocess.run(["python3", CLI, "get", table, query],
                         capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or "supabase get failed")
    return json.loads(out.stdout)


def norm(name):
    return re.sub(r"\s*\([^)]*\)", "", name).strip().lower()


def main():
    today = date.today()
    horizon = (today + timedelta(days=7)).isoformat()
    last_day = (today + timedelta(days=3)).isoformat()

    exp = get("inventory_items",
              f"exp_date=lte.{horizon}&status=neq.out"
              "&select=item,exp_date&order=exp_date&limit=10")
    use_soon = [{"item": r["item"], "exp_date": r["exp_date"]}
                for r in exp if r.get("exp_date")][:4]

    stock = get("inventory_items",
                "status=in.(low,out)&select=item,status"
                "&order=last_mention.desc&limit=80")
    plans = get("meal_plans",
                f"plan_date=gte.{today.isoformat()}"
                f"&plan_date=lte.{last_day}&status=eq.planned"
                "&select=plan_date,slot,title,details"
                "&order=plan_date&limit=10")
    flags = []
    for plan in plans:
        text = (plan["title"] + " " + (plan.get("details") or "")).lower()
        pdate = date.fromisoformat(plan["plan_date"])
        when = "Tonight" if pdate == today else pdate.strftime("%a")
        for row in stock:
            if norm(row["item"]) and norm(row["item"]) in text:
                flags.append({"when": when, "item": row["item"],
                              "status": row["status"]})
    flags.sort(key=lambda f: 0 if f["status"] == "out" else 1)
    meal_flags = flags[:2]

    cutoff = (today - timedelta(days=10)).isoformat()
    pool = get("inventory_items",
               "status=eq.in_stock&location=ilike.*freezer*"
               f"&last_mention=lte.{cutoff}"
               "&select=item,location,last_mention,type"
               "&order=last_mention.asc&limit=40")

    def prepared(row):
        t = (row.get("type") or "").lower()
        return ("prepared" in t or "frozen" in t or "soup" in t
                or "ravioli" in t or "dumpling" in t)

    pool.sort(key=lambda r: 0 if prepared(r) else 1)
    forgotten = []
    if pool:
        start = (today.timetuple().tm_yday * 3) % len(pool)
        for i in range(min(3, len(pool))):
            pick = pool[(start + i) % len(pool)]
            days = (today - date.fromisoformat(
                pick["last_mention"])).days
            forgotten.append({"item": pick["item"],
                              "location": pick["location"],
                              "days": days})

    data = {
        "generated": today.isoformat(),
        "use_soon": use_soon,
        "meal_flags": meal_flags,
        "forgotten": forgotten,
    }
    json.dump(data, sys.stdout, indent=1)
    print()


def inventory_main():
    """Fuller snapshot for the board's Inventory Overview page:
    headline stats, grocery list, and the attention lists."""
    today = date.today()
    horizon = (today + timedelta(days=7)).isoformat()
    # targeted small queries — the CLI caps output around 20k chars,
    # so never pull the whole table in one call
    srows = get("inventory_items", "select=status&limit=1000")
    stats = {"total": len(srows),
             "in_stock": sum(1 for r in srows
                             if r["status"] == "in_stock"),
             "low": sum(1 for r in srows if r["status"] == "low"),
             "out": sum(1 for r in srows if r["status"] == "out")}
    groc = get("grocery_items",
               "status=eq.needed&select=item,quantity"
               "&order=created_at&limit=30")
    stats["grocery"] = len(groc)
    exp = get("inventory_items",
              f"exp_date=lte.{horizon}&status=neq.out"
              "&select=item,exp_date,location&order=exp_date&limit=50")
    exp = [r for r in exp if r.get("exp_date")]
    use_soon = [{"item": r["item"], "exp_date": r["exp_date"],
                 "location": r["location"]} for r in exp[:8]]
    low_items = [{"item": r["item"], "quantity": r.get("quantity"),
                  "location": r.get("location")}
                 for r in get("inventory_items",
                              "status=eq.low&select=item,quantity,"
                              "location&order=item&limit=30")]
    cutoff = (today - timedelta(days=10)).isoformat()

    def prepared(r):
        t = (r.get("type") or "").lower()
        return ("prepared" in t or "frozen" in t or "soup" in t
                or "ravioli" in t or "dumpling" in t)

    pool = get("inventory_items",
               "status=eq.in_stock&location=ilike.*freezer*"
               f"&last_mention=lte.{cutoff}"
               "&select=item,location,last_mention,type"
               "&order=last_mention.asc&limit=40")
    pool.sort(key=lambda r: 0 if prepared(r) else 1)
    forgotten = [{"item": r["item"], "location": r["location"],
                  "days": (today - date.fromisoformat(
                      r["last_mention"])).days}
                 for r in pool[:7]]
    from collections import Counter
    lrows = get("inventory_items", "select=location&limit=1000")
    counts = Counter(r["location"] for r in lrows if r.get("location"))
    locs = [{"name": n, "count": c}
            for n, c in counts.most_common(10)]
    from datetime import datetime as _dt
    _now = _dt.now()
    gen = (_now.strftime("%b ") + str(_now.day)
           + _now.strftime(", %I:%M %p").replace(", 0", ", "))
    data = {"generated": gen,
            "use_soon_total": len(exp),
            "forgotten_total": len(pool),
            "location_count": len(counts),
            "stats": stats,
            "grocery_items": [{"item": g["item"],
                               "quantity": g.get("quantity")}
                              for g in groc],
            "use_soon": use_soon, "low_items": low_items,
            "forgotten": forgotten, "locations": locs}
    json.dump(data, sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    if "--inventory" in sys.argv:
        inventory_main()
    else:
        main()
