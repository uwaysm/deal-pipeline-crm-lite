from collections.abc import Iterator
from pathlib import Path
from sqlite3 import Connection

import pytest

from deal_pipeline.db import connect


@pytest.fixture
def db() -> Iterator[Connection]:
    db = connect()
    yield db
    db.close()


@pytest.fixture
def sample() -> Path:
    return Path(__file__).resolve().parents[1] / "data/sample/sample_pipeline.csv"
