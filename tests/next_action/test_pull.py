"""The pack's way in without a Neo4j (page 09, "One run"): a run from `source: frames` builds its store with `build_store`,
records that route as `frames` and never as `relate`, refuses a store that already holds a graph, and leaves none behind
when it fails. The Relate route and the Bolt fallback are in `test_pull_live.py`."""
from __future__ import annotations

import polars as pl
import pytest

from lab.contracts.manifest import StepStatus
from lab.packs.next_action.contracts.graph import NODES, RELS
from lab.packs.next_action.contracts.manifest import NextActionRunSpec
from lab.packs.next_action.graphdata.frames import read_graph
from lab.packs.next_action.graphdata.pull import KEYED, PULL_QUERY, pull, pull_statements
from lab.packs.next_action.graphdata.store import rel_rows
from lab.packs.next_action.run import NextActionRun
from lab.packs.next_action.sim.writer import generate, read_frames
from lab.roundtrip.pull import StoreNotEmpty


@pytest.fixture(scope="module")
def small(tmp_path_factory):
    out = tmp_path_factory.mktemp("next-action-pull") / "frames"
    meta = generate(out, "small")
    return out, meta


def test_the_pull_statements_cover_every_label_and_type_once():
    stmts = pull_statements()
    assert len(stmts) == len(RELS) + len(NODES) and PULL_QUERY == ";\n".join(stmts)
    for r in RELS:
        assert f"MATCH (a:{r.start})-[x:{r.type}]->(b:{r.end}) RETURN a, x, b" in stmts
    assert all(f"MATCH (n:{n.label}) RETURN n" in stmts for n in NODES)
    assert KEYED == {n.label: n.key for n in NODES}


def test_a_run_from_frames_builds_the_store_and_says_frames(small, tmp_path):
    frames_dir, meta = small
    run = NextActionRun.create(NextActionRunSpec(source="frames", frames_dir=str(frames_dir)), data_dir=tmp_path)
    result = pull(run)
    assert result.route == "frames" and result.reason is None
    frames, _ = read_frames(frames_dir)
    assert result.nodes == sum(frames[n.frame].height for n in NODES)
    assert result.relationships == sum(len(rel_rows(frames, r)) for r in RELS)
    run.reload()
    m = run.manifest
    assert "pull" not in m.routes and not m.fallbacks  # a route is Relate or Bolt, and this was neither
    assert m.relate["pull"].startswith("no: source is frames") and "relate pull" not in m.relate["pull"]
    step = m.step("pull")
    assert step.status is StepStatus.DONE and step.counts == {
        "nodes": result.nodes, "relationships": result.relationships, "constraints": len(NODES)}
    assert m.seed_fingerprint == meta.fingerprint
    conn = run.store(read_only=True)
    try:
        graph = read_graph(conn)
    finally:
        conn.close()
    assert graph.nodes["Conversation"].height == frames["conversations"].height
    assert graph.rels["TOOK"].height == frames["turns"].height


def test_a_store_that_already_holds_a_graph_is_refused_and_left_alone(small, tmp_path):
    run = NextActionRun.create(NextActionRunSpec(source="frames", frames_dir=str(small[0])), data_dir=tmp_path)
    first = pull(run)
    with pytest.raises(StoreNotEmpty):
        pull(run)
    conn = run.store(read_only=True)
    try:
        assert read_graph(conn).counts()["Turn"] == pl.read_parquet(small[0] / "turns.parquet").height
    finally:
        conn.close()
    assert first.nodes > 0


def test_a_failed_pull_leaves_no_store_and_says_why(tmp_path):
    run = NextActionRun.create(NextActionRunSpec(source="frames", frames_dir=str(tmp_path / "nowhere")), data_dir=tmp_path)
    with pytest.raises(FileNotFoundError):
        pull(run)
    assert not run.paths.store.exists()
    run.reload()
    step = run.manifest.step("pull")
    assert step.status is StepStatus.FAILED and "FileNotFoundError" in (step.note or "")


def test_what_the_pack_writes_back_never_comes_back_into_a_run_store_or_a_training_graph(small, tmp_path):
    """Decision 63: the pull names only the customer's labels and types, and the graph a run reads (`read_graph`, then
    the training graph) holds only the customer's labels and their own properties. A run store that somehow held a
    pushed run's `MapCluster`, `ReplayStep`, their links and the `map_*` and `next_action_*` properties gives the same
    frames as one that did not."""
    from lab.common.store import open_store
    from lab.packs.next_action.contracts.graph import OWN_LABELS, SEED_LABEL, WRITE_TYPES
    from lab.packs.next_action.graphdata.store import build_store

    text = PULL_QUERY
    assert not any(f":{name})" in text or f":{name}]" in text for name in (*OWN_LABELS, SEED_LABEL, *WRITE_TYPES))
    frames, _ = small
    clean, dirty = tmp_path / "clean", tmp_path / "dirty"
    build_store(frames, clean)
    build_store(frames, dirty)
    conn = open_store(dirty)
    try:
        conn.execute("MATCH (c:Conversation) SET c.map_x = 1.0, c.map_cluster = 0, c.map_run_id = 'run-x', "
                     "c.next_action_replay_path = 'a > b', c.next_action_replay_outcome = 'resolved'")
        conn.execute("MATCH (c:Conversation) WITH c LIMIT 3 CREATE (k:MapCluster {cluster_key: c.conversation_id, "
                     "run_id: 'run-x', level: 1})-[:HAS_MEMBER]->(c) CREATE (s:ReplayStep {step_key: c.conversation_id, "
                     "index: 1, reaction: 'helped', run_id: 'run-x'}) CREATE (c)-[:HAS_REPLAY_STEP]->(s) "
                     "WITH s MATCH (a:Action) WITH s, a LIMIT 1 CREATE (s)-[:REPLAY_CHOSE]->(a)")
        conn.execute("MATCH (t:Turn)-[:TOOK]->(a:Action) WITH t, a LIMIT 5 CREATE (t)-[:RECOMMENDED "
                     "{next_action_rec_key: t.turn_id, next_action_run_id: 'run-x'}]->(a)")
    finally:
        conn.close()
    graphs = []
    for store in (clean, dirty):
        conn = open_store(store, read_only=True)
        try:
            graphs.append(read_graph(conn))
        finally:
            conn.close()
    a, b = graphs
    assert set(b.nodes) == {n.label for n in NODES} and set(b.rels) == {r.type for r in RELS}
    for label in a.nodes:
        assert a.nodes[label].equals(b.nodes[label]), label
    for t in a.rels:
        assert a.rels[t].equals(b.rels[t]), t
    assert not {c for f in b.nodes.values() for c in f.columns if c.startswith(("map_", "next_action_"))}
