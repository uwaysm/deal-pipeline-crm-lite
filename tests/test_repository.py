from datetime import date, datetime
from pathlib import Path
from sqlite3 import Connection, IntegrityError

import pytest

from deal_pipeline.db import connect
from deal_pipeline.repository import (
    add_action,
    add_contact,
    add_note,
    add_target,
    delete,
    related,
    targets,
    update,
)
from deal_pipeline.seed import seed
from deal_pipeline.stages import DEFAULT, configure, move, stages


def test_seed_and_reopen(tmp_path: Path, sample: Path) -> None:
    path = tmp_path / "data/test.sqlite"
    db = connect(path)
    seed(db, sample)
    with pytest.raises(ValueError, match="empty"):
        seed(db, sample)
    db.close()
    db = connect(path)
    assert len(targets(db)) == 40
    assert {r["stage"] for r in targets(db)} == set(DEFAULT)
    assert len(targets(db, state="WA")) > 20
    assert len(related(db, "contacts")) == len(related(db, "notes")) == 40
    assert len(related(db, "history")) > 40
    assert {r["done"] for r in related(db, "actions")} == {0, 1}
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    with pytest.raises(IntegrityError):
        db.execute("INSERT INTO contacts VALUES(1+500,999,'Sample','Owner')")
    db.close()


def test_bad_seed_rolls_back(db: Connection, tmp_path: Path, sample: Path) -> None:
    file = tmp_path / "pipeline.csv"
    file.write_text(sample.read_text().replace("NDA", "Unknown"))
    with pytest.raises(ValueError, match="Invalid stage"):
        seed(db, file)
    assert not targets(db)
    file.write_text("name\nSample\n")
    with pytest.raises(ValueError, match="CSV"):
        seed(db, file)
    file.write_text(sample.read_text())
    seed(db, file)
    assert len(targets(db)) == 40 and not related(db, "notes")


def test_crud_and_search(db: Connection) -> None:
    key = add_target(
        db, "Sample Quay", source="broker", industry="Hire", priority="low"
    )
    add_target(db, "Sample Dune")
    update(db, "targets", key, ebitda="-500", date_sourced="2026-01-02")
    assert related(db, "history", key)[0]["changed_at"].startswith("2026-01-02")
    rows = targets(
        db,
        "QUA",
        stage="Sourced",
        industry="Hire",
        source="Broker",
        state="WA",
        priority="Low",
    )
    assert len(rows) == 1 and rows[0]["ebitda"] == -500
    assert not targets(db, "' OR 1=1")
    contact = add_contact(db, key, "Owner A", "Owner")
    note = add_note(db, key, "Call")
    action = add_action(db, key, "Visit", date(2026, 1, 3))
    for table, item, field, value in [
        ("contacts", contact, "role", "Broker"),
        ("notes", note, "text", "Meeting"),
        ("actions", action, "due_date", "2026-01-04"),
    ]:
        update(db, table, item, **{field: value})
        assert related(db, table, key)[0][field] == value
        delete(db, table, item)
        assert not related(db, table, key)
    add_note(db, key, "Another call")
    delete(db, "targets", key)
    assert not related(db, "notes", key) and not related(db, "history", key)
    assert len(targets(db)) == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("date_sourced", "2026-02-30"),
        ("source", "Invalid"),
        ("priority", "none"),
        ("name", " "),
        ("revenue", "17.5"),
        ("id", "2"),
        ("stage", "Closed"),
    ],
)
def test_invalid_fields(db: Connection, field: str, value: str) -> None:
    key = add_target(db, "Sample")
    with pytest.raises(ValueError):
        update(db, "targets", key, **{field: value})


@pytest.mark.parametrize("lost", ["Declined", "Dead"])
def test_history(db: Connection, lost: str) -> None:
    order = list(DEFAULT)
    order.insert(2, "Review")
    configure(db, order)
    assert stages(db) == order
    with pytest.raises(ValueError):
        configure(db, order[:-1])
    key = add_target(db, "Sample", date_sourced="2026-01-01")
    move(db, key, "Review", at=datetime(2026, 1, 3))
    for stage in ("Review", lost, "Invalid"):
        with pytest.raises(ValueError):
            move(db, key, stage)
    with pytest.raises(ValueError):
        move(db, key, "NDA", at=datetime(2026, 1, 2))
    with pytest.raises(ValueError):
        update(db, "targets", key, date_sourced="2026-01-05")
    move(db, key, lost, "Outside mandate", datetime(2026, 1, 4))
    with pytest.raises(ValueError):
        move(db, key, "NDA")
    events = related(db, "history", key)
    assert len(events) == 3
    assert events[0]["reason"] == "Outside mandate"
    assert events[0]["from_stage"] == "Review"
    assert events[0]["changed_at"] == "2026-01-04T00:00:00"
