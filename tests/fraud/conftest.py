"""The fraud example's fixtures. Every fraud test runs on the fixture graph; `live` tests need the test Neo4j
(`tests/README.md`). The data folder is the root's (`tests/conftest.py`) with the shipped factor and policy files named.
The core's tests import the graph fixtures from here (`tests/core/conftest.py`)."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from lab.packs.fraud.contracts.recipe import Recipe
from lab.packs.fraud.run import Run
from lab.settings import reload_settings
from tests.fraud.fixtures.graph_loader import build_fixture_store, ground_truth

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def fixture_store_path(tmp_path_factory) -> Path:
    """The fixture graph as a closed Relate store, built once per session. Copy it; do not write to it."""
    path = tmp_path_factory.mktemp("fixture") / "store"
    build_fixture_store(path)
    return path


@pytest.fixture
def data_dir(data_dir, monkeypatch) -> Path:
    """The root's fresh LAB_DATA_DIR for one test, with the shipped factor and policy files named and settings reloaded."""
    monkeypatch.setenv("LAB_FACTORS_FILE", str(REPO / "lab" / "packs" / "fraud" / "factors" / "factors.yaml"))
    monkeypatch.setenv("LAB_POLICY_FILE", str(REPO / "lab" / "packs" / "fraud" / "factors" / "policy.yaml"))
    reload_settings()
    return data_dir


@pytest.fixture
def fixture_run(data_dir, fixture_store_path) -> Run:
    """A run whose store holds the fixture graph, as if `relate pull` had just filled it."""
    run = Run.create(Recipe(), data_dir=data_dir)
    shutil.copytree(fixture_store_path, run.paths.store)
    yield run
    run.close()


@pytest.fixture(scope="session")
def truth():
    return ground_truth()


LOCAL_HOSTS = ("localhost", "127.0.0.1", "neo4j")


@pytest.fixture(scope="session")
def live_neo4j():
    """The local Neo4j, wiped and loaded with the fixture graph. Live tests only.

    Refuses to touch anything but a local Neo4j: this deletes every node on the master graph it is pointed at.
    """
    from urllib.parse import urlparse

    from lab.common.neo4j import neo4j_session
    from lab.settings import get_settings
    from tests.fraud.fixtures.graph_loader import CONSTRAINTS, GRAPH, LOADS

    # Live tests run against the `neo4j-test` service, never the bundled demo Neo4j (which holds the seed).
    bolt = os.environ.get("LAB_TEST_NEO4J_BOLT_PORT", "27697")
    http = os.environ.get("LAB_TEST_NEO4J_HTTP_PORT", "27484")
    os.environ["NEO4J_URI"] = f"bolt://localhost:{bolt}"
    os.environ["NEO4J_QUERY_URI"] = f"http://localhost:{http}"
    s = reload_settings()
    host = urlparse(s.neo4j_uri).hostname
    if host not in LOCAL_HOSTS:
        pytest.fail(f"live tests wipe the master graph; refusing NEO4J_URI host {host!r}")
    import polars as pl

    try:
        with neo4j_session(s) as session:
            session.run("MATCH (n) CALL (n) { DETACH DELETE n } IN TRANSACTIONS OF 5000 ROWS").consume()
            for stmt in CONSTRAINTS:
                session.run(stmt.replace("CREATE CONSTRAINT FOR", "CREATE CONSTRAINT IF NOT EXISTS FOR")).consume()
            for name, stmt in LOADS:
                rows = pl.read_csv(GRAPH / name, infer_schema=False).to_dicts()
                session.run(stmt, rows=rows).consume()
    except Exception as e:  # noqa: BLE001
        pytest.fail(f"live tests need the test Neo4j (docker compose --profile test up -d neo4j-test): {e}")
    return get_settings()
