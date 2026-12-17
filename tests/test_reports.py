from datetime import date, datetime
from sqlite3 import Connection
from pathlib import Path
from io import BytesIO, StringIO
import csv

import pytest
from openpyxl import load_workbook

from deal_pipeline.export import csv_bytes, workbook, report_csv
from deal_pipeline.reports import snapshot, weekly
from deal_pipeline.repository import add_action, add_note, add_target, update
from deal_pipeline.seed import seed
from deal_pipeline.stages import move

MON = date(2026, 12, 14)
SUN = date(2026, 12, 20)


def test_conversion_and_age(db: Connection) -> None:
    a = add_target(db, "Sample A", date_sourced=MON, ebitda=500)
    add_target(db, "Sample B", date_sourced=MON, ebitda=800)
    add_target(db, "Sample C", date_sourced="2026-12-16", ebitda=400, source="Referral")
    move(db, a, "Contacted", at=datetime(2026, 12, 15))
    move(db, a, "Sourced", at=datetime(2026, 12, 16))
    move(db, a, "Contacted", at=datetime(2026, 12, 17))
    snap = snapshot(db, SUN)
    first, second, third = snap.summary[:3]
    assert first["count"] == 2 and first["ebitda"] == 1200
    assert first["conversion"] == pytest.approx(1 / 3)
    assert first["average_days"] == 5 and second["average_days"] == 3
    assert second["conversion"] == 0 and third["conversion"] is None
    assert snap.sources == [
        {"source": "Proprietary outreach", "count": 2},
        {"source": "Referral", "count": 1},
    ]


def test_week_boundaries_and_activity(db: Connection) -> None:
    old = add_target(db, "Sample Old", date_sourced="2026-11-20")
    active = add_target(db, "Sample Active", date_sourced="2026-11-01")
    add_note(db, active, "Meeting", at=datetime(2026, 12, 18))
    add_note(db, old, "Next week", at=datetime(2026, 12, 21))
    add_target(db, "Sample Closed", date_sourced="2026-11-01", stage="Closed")
    new = add_target(db, "Sample New", date_sourced=MON)
    add_target(db, "Sample Sunday", date_sourced=SUN)
    add_target(db, "Sample Later", date_sourced="2026-12-21")
    move(db, new, "NDA", at=datetime(2026, 12, 20, 23, 59))
    move(db, new, "LOI", at=datetime(2026, 12, 21))
    for d in (19, 20, 27, 28):
        add_action(db, new, str(d), date(2026, 12, d), MON)
    later = add_action(db, new, "Paid later", MON, MON)
    update(db, "actions", later, completed_on="2026-12-21")
    done = add_action(db, new, "Done", MON, MON)
    update(db, "actions", done, completed_on=SUN)
    snap, sections = weekly(db, date(2026, 12, 16), today=date(2027, 1, 1))
    assert snap.as_of == SUN
    assert [t["name"] for t in sections["New targets"]] == [
        "Sample New",
        "Sample Sunday",
    ]
    assert sections["New targets"][0]["stage"] == "NDA"
    assert [h["to_stage"] for h in sections["Stage changes"]] == ["NDA"]
    assert [t["id"] for t in snap.stale] == [old]
    assert [a["description"] for a in snap.overdue] == ["Paid later", "19"]
    assert [a["description"] for a in sections["Upcoming actions"]] == ["20", "27"]
    assert weekly(db, SUN, today=MON)[0].as_of == MON
    assert not snapshot(db, SUN, 31).stale
    with pytest.raises(ValueError):
        snapshot(db, SUN, 0)


def test_exports(db: Connection, sample: Path) -> None:
    seed(db, sample)
    snap = snapshot(db, date(2026, 12, 17))
    assert snap.overdue and snap.stale
    rows = list(csv.DictReader(StringIO(csv_bytes(snap.pipeline).decode("utf-8-sig"))))
    assert len(rows) == 40 and rows[0]["name"] == "Sample Amberfin Marine"
    assert csv_bytes([{"name": "=1+2"}], ["name"]).endswith(b"'=1+2\r\n")
    assert b"Stage changes" in report_csv(db, MON)
    book = load_workbook(BytesIO(workbook(db, MON)))
    assert book.sheetnames == [
        "Pipeline",
        "Stage summary",
        "Weekly report",
        "Next actions",
        "Stage history",
    ]
    for sheet in book:
        assert sheet.freeze_panes == "A2" and sheet.auto_filter.ref == sheet.dimensions
        assert sheet["A1"].font.bold and sheet["A1"].fill.patternType == "solid"
    assert "A$" in book["Pipeline"]["F2"].number_format
    assert book["Pipeline"]["L2"].is_date
    assert "%" in book["Stage summary"]["F2"].number_format
    assert "Stale targets" in {c.value for c in book["Weekly report"]["B"]}


def test_empty_export(db: Connection) -> None:
    assert load_workbook(BytesIO(workbook(db, MON)))["Pipeline"].max_row == 1
