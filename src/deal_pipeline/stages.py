"""Ordered pipeline stages and audited moves."""

from datetime import datetime
from sqlite3 import Connection

DEFAULT = (
    "Sourced",
    "Contacted",
    "Responded",
    "NDA",
    "CIM received",
    "Management meeting",
    "IOI",
    "LOI",
    "Due diligence",
    "Closed",
    "Declined",
    "Dead",
)
LOST = ("Declined", "Dead")
TERMINAL = ("Closed", *LOST)


def stages(db: Connection) -> list[str]:
    return [r[0] for r in db.execute("SELECT name FROM stages ORDER BY position")]


def configure(db: Connection, order: list[str]) -> None:
    """Reorder the funnel or add intermediate stages without orphaning history."""
    if (
        not set(DEFAULT).union(stages(db)).issubset(order)
        or len(set(order)) != len(order)
        or order[0] != "Sourced"
        or tuple(order[-3:]) != TERMINAL
        or any(not s.strip() for s in order)
    ):
        raise ValueError(
            "Keep all existing stages, starting at Sourced and ending with Closed, Declined, Dead"
        )
    with db:
        db.executemany(
            """INSERT INTO stages(position, name) VALUES (?, ?)
            ON CONFLICT(name) DO UPDATE SET position=excluded.position""",
            enumerate(order),
        )


def validate(db: Connection, stage: str) -> None:
    if stage not in stages(db):
        raise ValueError(
            f"Invalid stage '{stage}'. Choose from {', '.join(stages(db))}"
        )


def move(
    db: Connection,
    target_id: int,
    stage: str,
    reason: str = "",
    at: datetime | None = None,
) -> None:
    """Append a transition. The latest event is the authoritative stage."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        append_move(db, target_id, stage, reason, at or datetime.now())


def append_move(
    db: Connection,
    target_id: int,
    stage: str,
    reason: str,
    at: datetime,
    expected_from: str | None = None,
) -> None:
    """Validate a move under the caller's write lock."""
    when = at.isoformat(timespec="seconds")
    validate(db, stage)
    previous = db.execute(
        """SELECT to_stage, changed_at FROM history
        WHERE target_id=? ORDER BY id DESC LIMIT 1""",
        (target_id,),
    ).fetchone()
    if not previous:
        raise ValueError(f"Unknown target {target_id}")
    if expected_from is not None and previous[0] != expected_from:
        raise ValueError(f"Inconsistent history for target {target_id}")
    if previous[0] in TERMINAL or previous[0] == stage:
        raise ValueError(f"Cannot move from {previous[0]} to {stage}")
    if when < previous[1]:
        raise ValueError("Move predates the current stage")
    if stage in LOST and not reason.strip():
        raise ValueError("A reason is required for Declined or Dead")
    db.execute(
        """INSERT INTO history(target_id, from_stage, to_stage, changed_at, reason)
               VALUES (?, ?, ?, ?, ?)""",
        (target_id, previous[0], stage, when, reason.strip()),
    )
