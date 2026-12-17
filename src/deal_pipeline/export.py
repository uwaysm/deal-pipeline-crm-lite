"""Spreadsheet and CSV downloads shared by the app and CLI."""

import csv
from datetime import date, datetime
from io import BytesIO, StringIO
from sqlite3 import Connection

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from .reports import weekly
from .repository import FIELDS, Record

PIPELINE = [
    "id",
    *FIELDS["targets"],
    "stage",
    "days_in_stage",
    "last_activity",
    "stale",
]
ACTIONS = [
    "id",
    "target_id",
    "name",
    "description",
    "due_date",
    "created_on",
    "completed_on",
    "done",
    "overdue",
]
HISTORY = ["id", "target_id", "name", "from_stage", "to_stage", "changed_at", "reason"]
MONEY = ("revenue", "ebitda", "asking_price")
DATES = (
    "date_sourced",
    "due_date",
    "created_on",
    "completed_on",
    "last_activity",
    "as_of",
)
AUD = '"A$"#,##0;[Red]-"A$"#,##0'


def safe(value: object) -> object:
    """Keep spreadsheet text from being interpreted as a formula."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def csv_bytes(rows: list[Record], columns: list[str] = PIPELINE) -> bytes:
    stream = StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(columns)
    for row in rows:
        writer.writerow(safe(row.get(k)) for k in columns)
    return stream.getvalue().encode("utf-8-sig")


def tables(db: Connection, week: date, stale_days: int = 30) -> dict[str, pd.DataFrame]:
    snap, sections = weekly(db, week, stale_days)
    report = []
    for title, rows in sections.items():
        for record in rows or [{}]:
            report.append({"as_of": snap.as_of.isoformat(), "section": title, **record})
    return {
        "Pipeline": pd.DataFrame(snap.pipeline, columns=PIPELINE),
        "Stage summary": pd.DataFrame(snap.summary),
        "Weekly report": pd.DataFrame(report),
        "Next actions": pd.DataFrame(snap.actions, columns=ACTIONS),
        "Stage history": pd.DataFrame(snap.history, columns=HISTORY),
    }


def report_csv(db: Connection, week: date, stale_days: int = 30) -> bytes:
    frame = tables(db, week, stale_days)["Weekly report"].astype(object).fillna("")
    return csv_bytes(frame.to_dict("records"), list(frame.columns))


def workbook(db: Connection, week: date, stale_days: int = 30) -> bytes:
    book = Workbook()
    book.remove(book.active)
    for title, frame in tables(db, week, stale_days).items():
        sheet = book.create_sheet(title)
        sheet.append(
            [
                c.replace("_", " ").capitalize().replace("Ebitda", "EBITDA")
                for c in frame.columns
            ]
        )
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="145953")
        for row in frame.itertuples(index=False, name=None):
            sheet.append([None if pd.isna(v) else safe(v) for v in row])
        for i, key in enumerate(frame.columns, 1):
            letter = get_column_letter(i)
            cells = sheet[letter]
            for cell in cells[1:]:
                if cell.value is None:
                    continue
                if key in MONEY:
                    cell.number_format = AUD
                elif key in DATES:
                    cell.value = date.fromisoformat(cell.value)
                    cell.number_format = "dd mmm yyyy"
                elif key == "changed_at":
                    cell.value = datetime.fromisoformat(cell.value)
                    cell.number_format = "dd mmm yyyy hh:mm"
                elif key == "conversion":
                    cell.number_format = "0.0%"
            width = max(len(str(c.value)) for c in cells) + 4
            sheet.column_dimensions[letter].width = min(55, max(16, width))
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()
