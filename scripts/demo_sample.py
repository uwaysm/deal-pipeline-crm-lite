"""Sample data and workbook preview shared by the offline demo scripts."""

from contextlib import closing
from datetime import date
from html import escape
from pathlib import Path

from openpyxl import load_workbook

from deal_pipeline.db import connect
from deal_pipeline.seed import seed

ROOT = Path(__file__).resolve().parents[1]
TARGET = "Sample Silvergum Fabrication"
NOTE = "Owner offered a Friday site visit. Confirm the time."
SAMPLE_DAY = date(2026, 12, 17)


def seed_demo(path: Path, today: date) -> None:
    """Keep the fictional sample's ages and deadlines relative to recording day."""
    with closing(connect(path)) as db:
        seed(db, ROOT / "data/sample/sample_pipeline.csv")
        shift = f"{(today - SAMPLE_DAY).days:+d} days"
        with db:
            db.execute("UPDATE targets SET date_sourced=date(date_sourced, ?)", (shift,))
            db.execute(
                "UPDATE history SET changed_at=strftime('%Y-%m-%dT%H:%M:%S', changed_at, ?)",
                (shift,),
            )
            db.execute(
                "UPDATE notes SET logged_at=strftime('%Y-%m-%dT%H:%M:%S', logged_at, ?)",
                (shift,),
            )
            db.execute(
                """UPDATE actions SET due_date=date(due_date, ?),
                   created_on=date(created_on, ?), completed_on=date(completed_on, ?)""",
                (shift, shift, shift),
            )


def workbook_card(path: Path) -> str:
    """Show the same five businesses using only the downloaded Excel cells."""
    with closing(load_workbook(path, read_only=True, data_only=True)) as book:
        rows = book["Pipeline"].iter_rows(values_only=True)
        headers = next(rows)
        table = [
            "<small>PIPELINE &nbsp; / &nbsp; FABRICATION</small>",
            f"<strong>{escape(path.name)}</strong>",
            "<table><tr><th>Business</th><th>Stage</th><th>Revenue</th>"
            "<th>Asking price</th></tr>",
        ]
        updated = False
        for values in rows:
            row = dict(zip(headers, values))
            if row["Industry"] != "Fabrication":
                continue
            selected = row["Name"] == TARGET
            if selected:
                updated = row["Stage"] == "Responded"
            fields = (
                row["Name"], row["Stage"],
                f"A${row['Revenue']:,}", f"A${row['Asking price']:,}",
            )
            table.append('<tr class="selected">' if selected else "<tr>")
            table.extend(f"<td>{escape(value)}</td>" for value in fields)
            table.append("</tr>")
        if not updated:
            raise ValueError("The downloaded pipeline is missing the stage change")
        table.append("</table><small>" + "　 ·　 ".join(map(escape, book.sheetnames)) + "</small>")
        return "".join(table)
