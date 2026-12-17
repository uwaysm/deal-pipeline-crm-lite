"""Keep the narrated example consistent with the real pipeline and downloads."""

import json
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from deal_pipeline.db import connect
from deal_pipeline.export import workbook
from deal_pipeline.reports import weekly

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


@pytest.fixture(autouse=True)
def scripts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(SCRIPTS))


def test_storyboard() -> None:
    scenes = json.loads((SCRIPTS / "demo_narration.json").read_text())
    assert 7 <= len(scenes) <= 10
    assert len({s["id"] for s in scenes}) == len(scenes)
    assert scenes[0]["action"] == "title" and scenes[-1]["action"] == "credits"
    for scene in scenes:
        assert scene["action"] and 0 < len(scene["caption"]) <= 65
        assert len(scene["narration"].splitlines()) == 1


@pytest.mark.parametrize("day", [date(2025, 1, 1), date(2026, 12, 17), date(2028, 2, 29)])
def test_recording_day(day: date, tmp_path: Path) -> None:
    from demo_sample import seed_demo

    path = tmp_path / "demo.sqlite"
    seed_demo(path, day)
    with closing(connect(path)) as db:
        snap, sections = weekly(db, day, today=day)
        assert len(snap.pipeline) == 40
        assert (len(snap.overdue), len(snap.stale)) == (8, 3)
        assert len(sections["Upcoming actions"]) == 14
        assert snap.pipeline[17]["days_in_stage"] == 7
        assert snap.pipeline[17]["last_activity"] == (day - timedelta(days=7)).isoformat()


def test_demo_workflow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from demo_sample import NOTE, ROOT, TARGET, seed_demo, workbook_card

    path = tmp_path / "demo.sqlite"
    download = tmp_path / "weekly_pipeline.xlsx"
    today = date.today()
    seed_demo(path, today)
    monkeypatch.setenv("DEAL_PIPELINE_DB", str(path))
    app = AppTest.from_file(ROOT / "app/streamlit_app.py", default_timeout=15).run()
    assert [m.value for m in app.metric] == ["30", "2", "8", "3"]
    app.radio[0].set_value("Pipeline").run()
    app.selectbox(key="filter-industry").select("Fabrication").run()
    assert len(app.dataframe[0].value) == 5
    next(w for w in app.selectbox if w.label == "Select a target").set_value(18).run()
    assert app.subheader[0].value == TARGET
    assert app.text[0].value == "Reviewed plant utilisation"
    assert app.dataframe[1].value.iloc[0]["Role"] == "Adviser"
    assert next(w for w in app.selectbox if w.label == "New stage").value == "Responded"
    with closing(connect(path)) as db:
        download.write_bytes(workbook(db, today))
        with pytest.raises(ValueError, match="missing the stage change"):
            workbook_card(download)
        next(b for b in app.button if b.label == "Move target").click().run()
        assert app.success[0].value == "Moved to Responded"
        app.text_area[0].input(NOTE)
        next(b for b in app.button if b.label == "Log note").click().run()
        assert app.success[0].value == "Note logged" and app.text[0].value == NOTE
        app.radio[0].set_value("Weekly report").run()
        assert not app.exception and not app.error
        _, sections = weekly(db, today)
        assert any(row["name"] == TARGET for row in sections["Stage changes"])
        download.write_bytes(workbook(db, today))
    preview = workbook_card(download)
    assert preview.count("<td>") == 20
    assert f'<tr class="selected"><td>{TARGET}</td><td>Responded</td>' in preview
    assert "A$7,070,000" in preview and "A$3,959,200" in preview
    assert "Weekly report" in preview and "Stage history" in preview


def test_demo_timing_and_captions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("playwright.sync_api")
    import record_demo as demo

    scenes = json.loads((SCRIPTS / "demo_narration.json").read_text())
    for index, scene in enumerate(scenes):
        assert callable(getattr(demo.Walkthrough, scene["action"]))
        scene.update(start=index * 8, end=(index + 1) * 8)
    monkeypatch.setattr(demo, "WORK", tmp_path)
    assert demo.ass_time(59.999) == "0:01:00.00"
    demo.captions(scenes)
    script = (tmp_path / "captions.ass").read_text()
    assert script.count("Dialogue:") == len(scenes) * 2
    assert "0:00:00.12,0:00:07.90" in script
    assert all(scene["caption"] in script for scene in scenes)


def test_marker_requires_three_frames(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("playwright.sync_api")
    import record_demo as demo

    pixels = bytes([255, 80, 81, 255, 70, 80, 90, 232])
    monkeypatch.setattr(demo.subprocess, "check_output", lambda args: pixels)
    assert demo.first_title_frame(tmp_path / "capture.webm") == 7
    pixels = pixels[:4]
    with pytest.raises(RuntimeError, match="marker missing"):
        demo.first_title_frame(tmp_path / "capture.webm")
