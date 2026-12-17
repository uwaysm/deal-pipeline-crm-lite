"""CRUD operations for the pipeline and its related records."""

from datetime import date, datetime
from sqlite3 import Connection
from typing import Any

from .stages import validate

SOURCES = ("Proprietary outreach", "Broker", "Inbound", "Referral")
PRIORITIES = ("High", "Medium", "Low")
FIELDS = {
    "targets": (
        "name",
        "industry",
        "state",
        "suburb",
        "revenue",
        "ebitda",
        "asking_price",
        "source",
        "owner",
        "priority",
        "date_sourced",
    ),
    "contacts": ("name", "role"),
    "notes": ("activity_type", "text", "logged_at"),
    "actions": ("description", "due_date", "completed_on"),
}
Record = dict[str, Any]


def normalise(table: str, values: Record) -> Record:
    """Only allow known column names. Bind all data separately."""
    if table not in FIELDS or not values or values.keys() - set(FIELDS[table]):
        raise ValueError("Unknown record or fields")
    result = values.copy()
    for key, value in values.items():
        if key in ("date_sourced", "due_date", "completed_on"):
            if key == "completed_on" and value is None:
                continue
            result[key] = date.fromisoformat(str(value)).isoformat()
        elif key == "logged_at":
            result[key] = datetime.fromisoformat(str(value)).isoformat(
                timespec="seconds"
            )
        elif key in ("revenue", "ebitda", "asking_price"):
            result[key] = int(str(value))
        elif key in ("source", "priority"):
            options = SOURCES if key == "source" else PRIORITIES
            result[key] = next(
                (s for s in options if s.lower() == value.strip().lower()), None
            )
            if not result[key]:
                raise ValueError(f"Invalid {key}")
        else:
            result[key] = value.strip()
            if not result[key]:
                raise ValueError(f"Enter a {key.replace('_', ' ')}")
    return result


def insert_target(
    db: Connection, values: Record, stage: str, target_id: int | None = None
) -> int:
    """Insert a target and initial event within the caller's transaction."""
    validate(db, stage)
    fields = normalise("targets", values)
    if set(fields) != set(FIELDS["targets"]):
        raise ValueError("Incomplete target fields")
    cursor = db.execute(
        """INSERT INTO targets VALUES (:id, :name, :industry, :state,
        :suburb, :revenue, :ebitda, :asking_price, :source, :owner, :priority, :date_sourced)""",
        dict(fields, id=target_id),
    )
    key = cursor.lastrowid
    db.execute(
        "INSERT INTO history(target_id,to_stage,changed_at) VALUES (?,?,?)",
        (key, stage, fields["date_sourced"] + "T00:00:00"),
    )
    return key


def add_target(
    db: Connection, name: str, *, stage: str = "Sourced", **values: Any
) -> int:
    fields = {
        "name": name,
        "industry": "Other",
        "state": "WA",
        "suburb": "Unknown",
        "revenue": 0,
        "ebitda": 0,
        "asking_price": 0,
        "source": SOURCES[0],
        "owner": "Unassigned",
        "priority": "Medium",
        "date_sourced": date.today(),
    }
    with db:
        return insert_target(db, fields | values, stage)


def targets(db: Connection, search: str = "", **filters: str) -> list[Record]:
    if filters.keys() - {"stage", "industry", "state", "source", "priority"}:
        raise ValueError("Unknown filter")
    if "stage" in filters:
        validate(db, filters["stage"])
    rows = db.execute(
        """SELECT t.*, h.to_stage AS stage FROM targets t JOIN history h
        ON h.id=(SELECT max(id) FROM history WHERE target_id=t.id)
        WHERE instr(lower(t.name), lower(?)) > 0 ORDER BY t.id""",
        (search.strip(),),
    )
    return [dict(r) for r in rows if all(r[k] == v for k, v in filters.items())]


def related(db: Connection, table: str, target_id: int | None = None) -> list[Record]:
    ordering = {
        "contacts": "id",
        "notes": "logged_at DESC, id DESC",
        "actions": "due_date, id",
        "history": "id DESC",
    }
    if table not in ordering:
        raise ValueError("Unknown table")
    return [
        dict(r)
        for r in db.execute(
            f"SELECT * FROM {table} WHERE (? IS NULL OR target_id=?) ORDER BY {ordering[table]}",
            (target_id, target_id),
        )
    ]


def require_target(db: Connection, target_id: int) -> None:
    if not db.execute("SELECT 1 FROM targets WHERE id=?", (target_id,)).fetchone():
        raise ValueError(f"Unknown target {target_id}")


def add_contact(db: Connection, target_id: int, name: str, role: str) -> int:
    require_target(db, target_id)
    with db:
        return db.execute(
            "INSERT INTO contacts(target_id,name,role) VALUES (?,?,?)",
            (target_id, name.strip(), role.strip()),
        ).lastrowid


def add_note(
    db: Connection,
    target_id: int,
    text: str,
    activity_type: str = "Note",
    at: datetime | None = None,
) -> int:
    require_target(db, target_id)
    with db:
        return db.execute(
            """INSERT INTO notes(target_id,text,activity_type,logged_at)
            VALUES (?,?,?,?)""",
            (
                target_id,
                text.strip(),
                activity_type,
                (at or datetime.now()).isoformat(timespec="seconds"),
            ),
        ).lastrowid


def add_action(
    db: Connection,
    target_id: int,
    description: str,
    due_date: date,
    created_on: date | None = None,
) -> int:
    require_target(db, target_id)
    with db:
        return db.execute(
            """INSERT INTO actions(target_id,description,due_date,created_on)
            VALUES (?,?,?,?)""",
            (
                target_id,
                description.strip(),
                due_date.isoformat(),
                (created_on or date.today()).isoformat(),
            ),
        ).lastrowid


def update(db: Connection, table: str, key: int, **changes: Any) -> None:
    values = normalise(table, changes)
    assignments = ", ".join(f"{k}=?" for k in values)
    with db:
        if not db.execute(
            f"UPDATE {table} SET {assignments} WHERE id=?", (*values.values(), key)
        ).rowcount:
            raise ValueError(f"Unknown record {key}")
        if "date_sourced" in values:
            start = values["date_sourced"] + "T00:00:00"
            if db.execute(
                "SELECT 1 FROM history WHERE target_id=? AND from_stage IS NOT NULL AND changed_at<?",
                (key, start),
            ).fetchone():
                raise ValueError("Date sourced follows a stage change")
            db.execute(
                "UPDATE history SET changed_at=? WHERE target_id=? AND from_stage IS NULL",
                (start, key),
            )


def delete(db: Connection, table: str, key: int) -> None:
    if table not in FIELDS:
        raise ValueError("Unknown table")
    with db:
        if not db.execute(f"DELETE FROM {table} WHERE id=?", (key,)).rowcount:
            raise ValueError(f"Unknown record {key}")
