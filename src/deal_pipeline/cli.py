"""Offline deal-pipeline command line."""

import argparse
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

from .db import connect
from .export import csv_bytes, report_csv, workbook
from .reports import snapshot
from .repository import add_note, targets
from .seed import seed
from .stages import move


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="deal-pipeline")
    commands = root.add_subparsers(dest="command", required=True)
    for command in ("init", "list", "move", "note", "report", "export"):
        sub = commands.add_parser(command)
        sub.add_argument("--db", type=Path, required=True)
        if command == "init":
            sub.add_argument("--seed", type=Path)
        if command in ("list", "move"):
            sub.add_argument("--stage", required=command == "move")
        if command in ("move", "note"):
            sub.add_argument("--target", type=int, required=True)
        if command == "move":
            sub.add_argument("--reason", default="")
        if command == "note":
            sub.add_argument("--text", required=True)
        if command in ("report", "export"):
            sub.add_argument("--week", type=date.fromisoformat, default=date.today())
            sub.add_argument("--out", type=Path, required=True)
            sub.add_argument("--format", choices=("csv", "xlsx", "excel"))
    return root


def run(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    if args.command == "init":
        if args.seed:
            seed(db, args.seed)
        print(f"Pipeline ready with {len(targets(db))} targets")
    elif args.command == "list":
        filters = {"stage": args.stage} if args.stage else {}
        for row in targets(db, **filters):
            print(
                f"{row['id']}  {row['name']}  {row['stage']}  EBITDA A${row['ebitda']:,}"
            )
    elif args.command == "move":
        move(db, args.target, args.stage, args.reason)
        print(f"Moved target {args.target} to {args.stage}")
    elif args.command == "note":
        add_note(db, args.target, args.text)
        print(f"Note recorded for target {args.target}")
    else:
        if args.out.resolve() == args.db.resolve():
            raise ValueError("Output must differ from the database")
        fmt = args.format or args.out.suffix.lower().lstrip(".")
        if fmt == "csv":
            data = (
                report_csv(db, args.week)
                if args.command == "report"
                else csv_bytes(snapshot(db, date.today()).pipeline)
            )
        elif fmt in ("xlsx", "excel"):
            data = workbook(db, args.week)
        else:
            raise ValueError("Choose a .csv or .xlsx output file")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(data)
        print(f"Saved {args.out}")


def main() -> None:
    root = parser()
    args = root.parse_args()
    try:
        if args.command != "init" and not args.db.is_file():
            raise ValueError("Missing database. Run deal-pipeline init first.")
        with closing(connect(args.db)) as db:
            run(db, args)
    except (ValueError, sqlite3.Error, OSError) as exc:
        root.error(str(exc))
