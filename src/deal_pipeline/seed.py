"""Atomic import of a target CSV and optional companion files."""

import csv
from datetime import date, datetime
from pathlib import Path
from sqlite3 import Connection

from .repository import insert_target, targets
from .stages import append_move


def records(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def seed(db: Connection, path: Path) -> None:
    """Import once, preserving any existing pipeline."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM targets").fetchone():
            raise ValueError("Seed requires an empty pipeline")
        prefix = path.stem.removesuffix("pipeline")

        def companion(name: str) -> list[dict[str, str]]:
            file = path.with_name(prefix + name + ".csv")
            return records(file) if file.exists() else []

        try:
            events = companion("history")
            tracked = {int(e["target_id"]) for e in events}
            expected = {}
            for row in records(path):
                key = int(row.pop("id"))
                stage = row.pop("stage")
                expected[key] = stage
                initial = "Sourced" if key in tracked else stage
                insert_target(db, row, initial, key)
            for event in events:
                append_move(
                    db,
                    int(event["target_id"]),
                    event["to_stage"],
                    event["reason"],
                    datetime.fromisoformat(event["changed_at"]),
                    event["from_stage"],
                )
            if not expected or {r["id"]: r["stage"] for r in targets(db)} != expected:
                raise ValueError("Empty pipeline or inconsistent stages")
            for row in companion("contacts"):
                db.execute(
                    "INSERT INTO contacts(target_id,name,role) VALUES (?,?,?)",
                    (int(row["target_id"]), row["name"], row["role"]),
                )
            for row in companion("activities"):
                db.execute(
                    """INSERT INTO notes(target_id,activity_type,text,logged_at)
                           VALUES (?,?,?,?)""",
                    (
                        int(row["target_id"]),
                        row["activity_type"],
                        row["text"],
                        datetime.fromisoformat(row["logged_at"]).isoformat(),
                    ),
                )
            for row in companion("actions"):
                done = row["completed_on"]
                db.execute(
                    """INSERT INTO actions(target_id,description,due_date,created_on,completed_on)
                           VALUES (?,?,?,?,?)""",
                    (
                        int(row["target_id"]),
                        row["description"],
                        date.fromisoformat(row["due_date"]).isoformat(),
                        date.fromisoformat(row["created_on"]).isoformat(),
                        date.fromisoformat(done).isoformat() if done else None,
                    ),
                )
        except (KeyError, TypeError, AttributeError) as exc:
            raise ValueError(f"Invalid CSV field or reference: {exc}") from exc
