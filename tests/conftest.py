"""The fixtures every suite shares: a fresh data folder for each test. The fraud example's fixtures (its fixture graph, a
run on it, the live Neo4j) are in `tests/fraud/conftest.py`; the next-action pack's in `tests/next_action/conftest.py`."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ["DO_NOT_TRACK"] = "1"

from lab.settings import reload_settings  # noqa: E402


@pytest.fixture
def data_dir(tmp_path, monkeypatch) -> Path:
    """A fresh LAB_DATA_DIR for one test, with settings reloaded to see it."""
    d = tmp_path / "data"
    d.mkdir()
    monkeypatch.setenv("LAB_DATA_DIR", str(d))
    monkeypatch.delenv("LAB_RUN_ID", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    reload_settings()
    yield d
    reload_settings()
