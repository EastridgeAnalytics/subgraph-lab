"""The seed loader and the pack's pull against a real Neo4j (page 09; decisions 59 and 64).

Live: it wipes the Neo4j it points at, so it refuses anything but a local one.

    NEO4J_PASSWORD=... uv run pytest -m live tests/next_action
"""
from __future__ import annotations

import pytest

from lab.common.store import open_store
from lab.packs.next_action.contracts.graph import NODES, RELS, SEED_LABEL
from lab.packs.next_action.contracts.manifest import NextActionRunSpec
from lab.packs.next_action.graphdata.frames import read_graph
from lab.packs.next_action.graphdata.pull import pull
from lab.packs.next_action.graphdata.store import build_store, rel_rows
from lab.packs.next_action.run import NextActionRun
from lab.packs.next_action.sim.loader import Refused, load
from lab.packs.next_action.sim.writer import generate, read_frames
from lab.roundtrip.pull import StoreNotEmpty
from lab.settings import reload_settings

pytestmark = pytest.mark.live


@pytest.fixture
def neo4j(next_action_neo4j):
    from lab.common.neo4j import neo4j_session

    s = next_action_neo4j

    def wipe(session):
        session.run("MATCH (n) DETACH DELETE n").consume()
        for r in session.run("SHOW CONSTRAINTS YIELD name RETURN name").data():
            session.run(f"DROP CONSTRAINT {r['name']}").consume()

    with neo4j_session(s) as session:
        wipe(session)
        yield s, session
        wipe(session)


@pytest.fixture(scope="module")
def seed(tmp_path_factory):
    root = tmp_path_factory.mktemp("next-action-live")
    generate(root / "a", "small", seed=42)
    generate(root / "b", "small", seed=43)
    return root


def counts(session) -> dict[str, int]:
    nodes = {r["l"]: r["n"] for r in session.run("MATCH (n) RETURN labels(n)[0] AS l, count(*) AS n").data()}
    rels = {r["t"]: r["n"] for r in session.run("MATCH ()-[r]->() RETURN type(r) AS t, count(*) AS n").data()}
    return {**nodes, **rels}


def test_load_twice_the_second_creates_nothing(neo4j, seed):
    settings, session = neo4j
    frames, meta = read_frames(seed / "a")
    first = load(seed / "a", settings)
    assert first["created"] == first["landed"] > 0
    graph = counts(session)
    for spec in NODES:
        assert graph[spec.label] == frames[spec.frame].height, spec.label
        assert first[f"created:{spec.label}"] == frames[spec.frame].height
    for rel in RELS:
        assert graph[rel.type] == len(rel_rows(frames, rel)), rel.type
    marker = session.run(f"MATCH (s:{SEED_LABEL}) RETURN s.fingerprint AS f, s.seed AS seed, s.size AS size").data()
    assert marker == [{"f": meta.fingerprint, "seed": 42, "size": "small"}]
    second = load(seed / "a", settings)
    assert second["created"] == 0 and second["landed"] == first["landed"]
    assert counts(session) == graph
    # the answer key and the patience are not in the graph
    props = {r["k"] for r in session.run("MATCH (n) UNWIND keys(n) AS k RETURN DISTINCT k").data()}
    assert not props & {"true_cause", "pattern", "best_path", "patience", "detected_correct", "quality_oracle"}


def test_a_load_that_stopped_part_way_is_finished(neo4j, seed):
    settings, session = neo4j
    load(seed / "a", settings)
    before = counts(session)
    session.run("MATCH (a:Article) WITH a LIMIT 3 DETACH DELETE a").consume()
    session.run("MATCH (:Turn)-[r:NEXT]->(:Turn) WITH r LIMIT 5 DELETE r").consume()
    cut = counts(session)
    again = load(seed / "a", settings)
    assert again["created:Article"] == 3 and again["created:NEXT"] == 5
    assert again["created:OFFERED"] == before["OFFERED"] - cut["OFFERED"]  # a deleted article took its OFFERED edges
    assert counts(session) == before


def test_another_seed_a_payments_node_and_a_strange_type_are_refused_before_anything_is_written(neo4j, seed):
    settings, session = neo4j
    load(seed / "a", settings)
    before = counts(session)
    with pytest.raises(Refused, match="another seed"):
        load(seed / "b", settings)
    assert counts(session) == before
    session.run("CREATE (:Account {account_id: 'x'})").consume()
    with pytest.raises(Refused, match="not this pack's"):
        load(seed / "a", settings)
    session.run("MATCH (n:Account) DELETE n").consume()
    session.run("MATCH (c:Customer) WITH c LIMIT 1 MATCH (a:Asset) WITH c, a LIMIT 1 "
                "CREATE (c)-[:USES_DEVICE]->(a)").consume()
    with pytest.raises(Refused, match="relationships of types"):
        load(seed / "a", settings)
    session.run("MATCH ()-[r:USES_DEVICE]->() DELETE r").consume()
    assert counts(session) == before
    assert load(seed / "a", settings)["created"] == 0


def test_data_with_no_marker_is_refused(neo4j, seed):
    settings, session = neo4j
    session.run("CREATE (:Customer {customer_id: 'CU-0001'})").consume()
    with pytest.raises(Refused, match="no NextActionSeed marker"):
        load(seed / "a", settings)
    assert counts(session) == {"Customer": 1}


def test_the_frames_must_match_their_fingerprint(neo4j, seed, tmp_path):
    settings, session = neo4j
    copy = tmp_path / "copy"
    generate(copy, "small", seed=42)
    (copy / "customers.parquet").write_bytes((seed / "b" / "customers.parquet").read_bytes())
    with pytest.raises(Refused, match="does not match"):
        load(copy, settings)
    assert counts(session) == {}


def _graph(store):
    conn = open_store(store, read_only=True)
    try:
        return read_graph(conn)
    finally:
        conn.close()


def _same(a, b):
    for label in a.nodes:
        key = a.nodes[label].columns[0]
        assert a.nodes[label].sort(key).equals(b.nodes[label].sort(key)), label
    for t in a.rels:
        assert a.rels[t].equals(b.rels[t]), t


def test_the_pull_by_relate_matches_build_store_label_by_label(neo4j, seed, tmp_path):
    settings, session = neo4j
    load(seed / "a", settings)
    run = NextActionRun.create(NextActionRunSpec(source="neo4j", frames_dir=str(seed / "a")), data_dir=tmp_path)
    result = pull(run)
    assert result.route == "relate" and result.reason is None
    build_store(seed / "a", tmp_path / "built")
    pulled, built = _graph(run.paths.store), _graph(tmp_path / "built")
    _same(pulled, built)
    assert pulled.counts() == built.counts()
    run.reload()
    m = run.manifest
    assert m.routes["pull"].value == "relate" and not m.fallbacks and m.relate["pull"].startswith("relate pull --query")
    assert m.step("pull").counts["nodes"] == result.nodes == sum(pulled.nodes[n.label].height for n in NODES)
    assert m.step("pull").counts["relationships"] == result.relationships
    assert m.seed_fingerprint == read_frames(seed / "a")[1].fingerprint
    with pytest.raises(StoreNotEmpty):
        pull(run)


def test_a_dead_query_api_falls_back_to_bolt_and_says_so(neo4j, seed, tmp_path, monkeypatch):
    settings, session = neo4j
    load(seed / "a", settings)
    monkeypatch.setenv("NEO4J_QUERY_URI", "http://localhost:1")  # nothing listens here; Bolt still works
    reload_settings()
    run = NextActionRun.create(NextActionRunSpec(source="neo4j", frames_dir=str(seed / "a")), data_dir=tmp_path)
    result = pull(run)
    assert result.route == "bolt" and result.reason and result.reason.startswith("Query API unreachable")
    build_store(seed / "a", tmp_path / "built")
    _same(_graph(run.paths.store), _graph(tmp_path / "built"))
    run.reload()
    m = run.manifest
    assert m.routes["pull"].value == "bolt"
    assert [(f.step, f.route.value) for f in m.fallbacks] == [("pull", "bolt")] and m.fallbacks[0].reason == result.reason
    assert m.relate["pull"].startswith("no: the Query API could not be reached")
    assert m.step("pull").counts["nodes"] == result.nodes


def test_a_pull_that_fails_for_another_reason_leaves_no_store_and_does_not_fall_back(neo4j, seed, tmp_path,
                                                                                    monkeypatch):
    settings, session = neo4j
    load(seed / "a", settings)
    monkeypatch.setenv("NEO4J_PASSWORD", "not-the-password")
    reload_settings()
    run = NextActionRun.create(NextActionRunSpec(source="neo4j", frames_dir=str(seed / "a")), data_dir=tmp_path)
    with pytest.raises(Exception):  # noqa: B017 (a bad credential: the same over Bolt, so no fallback)
        pull(run)
    assert not run.paths.store.exists() or not any(run.paths.store.iterdir())
    run.reload()
    assert run.manifest.step("pull").status.value == "failed" and not run.manifest.fallbacks


def test_the_lab_driver_says_nothing_about_a_type_the_graph_lacks_and_still_raises_an_error(neo4j, caplog):
    """The lab's drivers are quiet about notifications (`lab.common.neo4j.QUIET`): a statement on a relationship type the
    database does not have logs nothing, where a driver made without the setting logs a warning. An error still raises."""
    import logging

    from neo4j import GraphDatabase
    from neo4j.exceptions import CypherSyntaxError

    settings, session = neo4j
    query = "MATCH ()-[:NO_SUCH_TYPE_YET]->() RETURN count(*) AS n"
    with caplog.at_level(logging.DEBUG, logger="neo4j.notifications"):
        assert session.run(query).single()["n"] == 0
    assert not [r for r in caplog.records if r.name == "neo4j.notifications"]
    loud = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        with caplog.at_level(logging.DEBUG, logger="neo4j.notifications"), loud.session(
                database=settings.neo4j_database) as other:
            other.run(query).consume()
    finally:
        loud.close()
    assert [r for r in caplog.records if r.name == "neo4j.notifications" and r.levelno >= logging.WARNING]
    with pytest.raises(CypherSyntaxError):
        session.run("MATCH (n RETURN n").consume()


def test_both_seeds_share_one_database_only_when_asked(neo4j, seed, tmp_path):
    """The bank through its own loader, then this seed: refused by default, loaded with `--alongside fraud`, and a
    second load creates nothing. The bank's loader then refuses the database by default and, with `--alongside
    next_action`, finds its own seed whole and creates nothing. A pull of this seed brings only its own graph."""
    from lab.packs.fraud.generator import load as bank
    from lab.packs.fraud.generator.model import build
    from lab.packs.fraud.generator.writer import write as write_files

    settings, session = neo4j
    write_files(build("small", 42), tmp_path / "bank", "small", 42)

    def read(query: str, **params) -> list[dict]:
        return session.execute_read(lambda tx: tx.run(query, params).data())

    def write(statement: str, rows: list[dict]) -> dict:
        c = session.execute_write(lambda tx: tx.run(statement, rows=rows).consume()).counters
        return {"nodes_created": c.nodes_created, "relationships_created": c.relationships_created}

    assert bank.load(tmp_path / "bank", read, write, 5000, say=lambda m: None)["state"] == "empty"
    banked = counts(session)
    with pytest.raises(Refused, match="not this pack's"):
        load(seed / "a", settings)
    assert counts(session) == banked
    first = load(seed / "a", settings, alongside="fraud")
    assert first["created"] == first["landed"] > 0
    assert load(seed / "a", settings, alongside="fraud")["created"] == 0
    both = counts(session)
    with pytest.raises(bank.Refused, match="other labels"):
        bank.load(tmp_path / "bank", read, write, 5000, say=lambda m: None)
    again = bank.load(tmp_path / "bank", read, write, 5000, say=lambda m: None, alongside="next_action")
    assert again["state"] == "alongside next_action" and again["created"] == {"nodes": 0, "relationships": 0}
    assert not again["mismatch"] and counts(session) == both
    run = NextActionRun.create(NextActionRunSpec(source="neo4j", frames_dir=str(seed / "a")), data_dir=tmp_path)
    assert pull(run).route == "relate"
    build_store(seed / "a", tmp_path / "built")
    _same(_graph(run.paths.store), _graph(tmp_path / "built"))
