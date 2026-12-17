import sys
from pathlib import Path

import pytest
from openpyxl import load_workbook

from deal_pipeline.cli import main
from deal_pipeline.db import connect
from deal_pipeline.repository import related


def test_cli(
    tmp_path: Path,
    sample: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = tmp_path / "test.sqlite"

    def run(command: str, *args: str) -> str:
        monkeypatch.setattr(
            sys, "argv", ["deal-pipeline", command, "--db", str(path), *args]
        )
        main()
        return capsys.readouterr().out

    run("init", "--seed", str(sample))
    assert "NDA" in run("list", "--stage", "NDA")
    run("move", "--target", "12", "--stage", "LOI")
    assert "12 " in run("list", "--stage", "LOI")
    run("note", "--target", "12", "--text", "Call with owner")
    db = connect(path)
    assert related(db, "notes", 12)[0]["text"] == "Call with owner"
    db.close()
    file = tmp_path / "exports/weekly.xlsx"
    run("report", "--week", "2026-12-14", "--out", str(file))
    assert load_workbook(file)["Pipeline"].max_row == 41
    run("export", "--format", "csv", "--out", str(file.with_suffix(".csv")))
    assert "Sample" in file.with_suffix(".csv").read_text()
    for error, args in [
        ("Unknown target", ["note", "--target", "999", "--text", "Test"]),
        ("Invalid stage", ["list", "--stage", "Not a stage"]),
        ("invalid", ["report", "--week", "yesterday", "--out", str(file)]),
    ]:
        with pytest.raises(SystemExit) as exc:
            run(*args)
        assert exc.value.code == 2 and error in capsys.readouterr().err
