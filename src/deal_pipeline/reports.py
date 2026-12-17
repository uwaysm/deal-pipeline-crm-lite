"""Date-bounded pipeline metrics and Monday-to-Sunday partner reports."""

import itertools
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from sqlite3 import Connection
from statistics import mean

from .repository import Record, related, targets
from .stages import TERMINAL, stages


@dataclass
class Snapshot:
    as_of: date
    pipeline: list[Record]
    summary: list[Record]
    sources: list[Record]
    actions: list[Record]
    history: list[Record]
    stale: list[Record]
    overdue: list[Record]


def day(timestamp: str) -> date:
    return date.fromisoformat(timestamp[:10])


def snapshot(db: Connection, as_of: date, stale_days: int = 30) -> Snapshot:
    """Count distinct entrants reaching the next stage. Age current holdings only."""
    if stale_days < 1:
        raise ValueError("Use a positive number of days")
    pipeline = [t for t in targets(db) if day(t["date_sourced"]) <= as_of]
    names = {t["id"]: t["name"] for t in pipeline}

    def included(table: str, field: str) -> list[Record]:
        return [
            dict(r, name=names[r["target_id"]])
            for r in related(db, table)
            if r["target_id"] in names and day(r[field]) <= as_of
        ]

    history = included("history", "changed_at")
    history.sort(key=lambda h: (h["changed_at"], h["id"]), reverse=True)
    actions = included("actions", "created_on")
    last = {t["id"]: day(t["date_sourced"]) for t in pipeline}
    for note in included("notes", "logged_at"):
        key = note["target_id"]
        last[key] = max(last[key], day(note["logged_at"]))
    for action in actions:
        key = action["target_id"]
        if action["completed_on"] and day(action["completed_on"]) > as_of:
            action.update(completed_on=None, done=0)
        last[key] = max(last[key], day(action["completed_on"] or action["created_on"]))
        action["overdue"] = not action["done"] and day(action["due_date"]) < as_of

    order = stages(db)
    successor = dict(itertools.pairwise(order))
    entered = defaultdict(set)
    converted = defaultdict(set)
    latest = {}
    for event in reversed(history):
        key, stage = event["target_id"], event["to_stage"]
        latest[key] = event
        entered[stage].add(key)
        if successor.get(event["from_stage"]) == stage:
            converted[event["from_stage"]].add(key)
    groups = defaultdict(list)
    for t in pipeline:
        key = t["id"]
        event = latest[key]
        since = day(event["changed_at"])
        last_activity = max(last[key], since)
        t.update(
            stage=event["to_stage"],
            days_in_stage=(as_of - since).days,
            last_activity=last_activity.isoformat(),
            stale=event["to_stage"] not in TERMINAL
            and (as_of - last_activity).days >= stale_days,
        )
        groups[t["stage"]].append(t)
    summary = []
    for stage in order:
        group = groups[stage]
        rate = None
        if entered[stage] and stage not in TERMINAL:
            rate = len(converted[stage]) / len(entered[stage])
        summary.append(
            {
                "stage": stage,
                "count": len(group),
                "ebitda": sum(t["ebitda"] for t in group),
                "average_days": round(mean(t["days_in_stage"] for t in group), 1)
                if group
                else None,
                "next_stage": successor.get(stage) if stage not in TERMINAL else None,
                "conversion": rate,
            }
        )
    sources = [
        {"source": s, "count": n}
        for s, n in Counter(t["source"] for t in pipeline).items()
    ]
    return Snapshot(
        as_of,
        pipeline,
        summary,
        sources,
        actions,
        history,
        [t for t in pipeline if t["stale"]],
        [a for a in actions if a["overdue"]],
    )


def weekly(
    db: Connection, week: date, stale_days: int = 30, today: date | None = None
) -> tuple[Snapshot, dict[str, list[Record]]]:
    """Use Sunday for past weeks and today's close for the current week."""
    monday = week - timedelta(days=week.weekday())
    sunday = monday + timedelta(days=6)
    now = today or date.today()
    end = now if monday <= now <= sunday else sunday
    snap = snapshot(db, end, stale_days)
    return snap, {
        "New targets": [t for t in snap.pipeline if day(t["date_sourced"]) >= monday],
        "Stage changes": [
            h
            for h in snap.history
            if h["from_stage"] and day(h["changed_at"]) >= monday
        ],
        "Upcoming actions": [
            a
            for a in snap.actions
            if not a["done"] and end <= day(a["due_date"]) <= end + timedelta(days=7)
        ],
        "Overdue actions": snap.overdue,
        "Stage summary": snap.summary,
        "Stale targets": snap.stale,
        "Deals by source": snap.sources,
    }
