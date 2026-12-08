"""The pack's live tests have their own Neo4j, so a `-m live` run never wipes the payments fixture."""
from __future__ import annotations

import os
from urllib.parse import urlparse

import pytest

from lab.settings import reload_settings


@pytest.fixture
def next_action_neo4j(monkeypatch):
    """Settings pointed at the pack's throwaway Neo4j (`LAB_TEST_NEXT_ACTION_NEO4J_BOLT_PORT`, default 28697, and
    `LAB_TEST_NEXT_ACTION_NEO4J_HTTP_PORT`, default 28484). The payments suite's `LAB_TEST_NEO4J_*` are never read.
    The tests wipe what they are pointed at, so a non-local host is refused."""
    bolt = os.environ.get("LAB_TEST_NEXT_ACTION_NEO4J_BOLT_PORT", "28697")
    http = os.environ.get("LAB_TEST_NEXT_ACTION_NEO4J_HTTP_PORT", "28484")
    monkeypatch.setenv("NEO4J_URI", f"bolt://localhost:{bolt}")
    monkeypatch.setenv("NEO4J_QUERY_URI", f"http://localhost:{http}")
    s = reload_settings()
    if urlparse(s.neo4j_uri).hostname not in ("localhost", "127.0.0.1"):
        pytest.fail("this test wipes the database; refusing a non-local Neo4j")
    yield s
    reload_settings()
