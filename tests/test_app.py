from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from deal_pipeline.db import connect
from deal_pipeline.repository import related, targets


def test_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "workspace.sqlite"
    monkeypatch.setenv("DEAL_PIPELINE_DB", str(path))
    app = AppTest.from_file(
        Path(__file__).resolve().parents[1] / "app/streamlit_app.py", default_timeout=15
    ).run()
    assert not app.exception and not app.error
    assert len(app.metric) == 4 and len(app.get("plotly_chart")) == 2
    app.radio[0].set_value("Pipeline").run()
    assert not app.exception and not app.error
    assert len(app.dataframe[0].value) == 40
    app.selectbox(key="filter-stage").select("NDA").run()
    assert set(app.dataframe[0].value["Stage"]) == {"NDA"}
    app.text_area[0].input("Sample discussion")
    next(b for b in app.button if b.label == "Log note").click().run()
    assert not app.exception and not app.error
    next(b for b in app.button if b.label == "Move target").click().run()
    assert not app.exception and not app.error
    app.radio[0].set_value("Weekly report").run()
    assert not app.exception and not app.error
    assert len(app.get("download_button")) == 3
    db = connect(path)
    assert len(targets(db)) == 40
    assert related(db, "notes", 4)[0]["text"] == "Sample discussion"
    assert related(db, "history", 4)[0]["to_stage"] == "CIM received"
    db.close()
