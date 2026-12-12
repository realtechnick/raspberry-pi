"""Timed events for the frame lab (Boss, 2026-12-11: the arc
stays clean — only tasks WITH TIMES appear on it; ambient periods
never do). Every event gets a dot at its start and a span rail for
its duration; the box features the current event, or the next one
(COMING UP inside 45 minutes, NEXT beyond that)."""

EVENTS = [  # Saturday Dec 12 — a busy day
    dict(start=8.5,  end=9.0,  title="Bins out — trash + recycling",
         lines=["Curb by 9 · Bulk Day Eve prep"]),
    dict(start=10.0, end=11.0, title="Cookie dough — batch one",
         lines=["Brown butter · chill one hour"]),
    dict(start=11.5, end=12.25, title="Call Mom — Vestal plans",
         lines=["Senior Center knitting · Wed 9:30 AM"]),
    dict(start=13.5, end=14.25, title="Grocery run — Giant",
         lines=["Baking stock · eggs · butter"]),
    dict(start=16.0, end=16.5, title="Call Paul Peterson",
         lines=["Retirement distributions sitting in cash",
                "LPL Financial · he retires June 2027"]),
    dict(start=18.5, end=20.0, title="Game night — Big Walk",
         lines=["Matt joins · snacks at 6"]),
]

APPT_LEAD = 0.75  # hours; inside this, the box says COMING UP


def state_at(events, now):
    """(mode, featured, after): mode 'now' when inside an event,
    else 'ahead' featuring the next event; `after` is the event
    following the featured one (for the box footer)."""
    featured = after = None
    for i, e in enumerate(events):
        if e["start"] <= now < e["end"]:
            featured = e
            after = events[i + 1] if i + 1 < len(events) else None
            return "now", featured, after
        if e["start"] > now and featured is None:
            featured = e
            after = events[i + 1] if i + 1 < len(events) else None
            return "ahead", featured, after
    return "done", events[-1], None
