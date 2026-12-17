"""SQLite connections and schema upgrades."""

import sqlite3
from pathlib import Path

from .stages import DEFAULT, configure

SCHEMA = """
BEGIN;
CREATE TABLE stages(name TEXT PRIMARY KEY, position INTEGER NOT NULL);
CREATE TABLE targets(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL CHECK(trim(name) <> ''),
    industry TEXT NOT NULL, state TEXT NOT NULL, suburb TEXT NOT NULL,
    revenue INTEGER NOT NULL CHECK(revenue >= 0), ebitda INTEGER NOT NULL,
    asking_price INTEGER NOT NULL CHECK(asking_price >= 0),
    source TEXT NOT NULL, owner TEXT NOT NULL, priority TEXT NOT NULL,
    date_sourced TEXT NOT NULL
);
CREATE TABLE history(
    id INTEGER PRIMARY KEY, target_id INTEGER NOT NULL REFERENCES targets ON DELETE CASCADE,
    from_stage TEXT REFERENCES stages, to_stage TEXT NOT NULL REFERENCES stages,
    changed_at TEXT NOT NULL, reason TEXT NOT NULL DEFAULT ''
);
CREATE INDEX target_history ON history(target_id, id);
CREATE TABLE contacts(
    id INTEGER PRIMARY KEY, target_id INTEGER NOT NULL REFERENCES targets ON DELETE CASCADE,
    name TEXT NOT NULL CHECK(trim(name) <> ''), role TEXT NOT NULL CHECK(trim(role) <> '')
);
CREATE TABLE notes(
    id INTEGER PRIMARY KEY, target_id INTEGER NOT NULL REFERENCES targets ON DELETE CASCADE,
    activity_type TEXT NOT NULL, text TEXT NOT NULL CHECK(trim(text) <> ''), logged_at TEXT NOT NULL
);
CREATE TABLE actions(
    id INTEGER PRIMARY KEY, target_id INTEGER NOT NULL REFERENCES targets ON DELETE CASCADE,
    description TEXT NOT NULL CHECK(trim(description) <> ''), due_date TEXT NOT NULL,
    created_on TEXT NOT NULL, completed_on TEXT,
    done INTEGER GENERATED ALWAYS AS (completed_on IS NOT NULL)
);
PRAGMA user_version=1;
"""


def connect(path: str | Path = ":memory:") -> sqlite3.Connection:
    """Initialise a new database or open an existing pipeline."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version == 0:
        with db:
            db.executescript(SCHEMA)
            configure(db, list(DEFAULT))
    elif version != 1:
        db.close()
        raise ValueError("Unsupported pipeline schema")
    return db
