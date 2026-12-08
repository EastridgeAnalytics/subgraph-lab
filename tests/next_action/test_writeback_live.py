"""The pack's whole loop against a live Neo4j (page 09, "One run" and "What goes back"): the small seed loaded by the
seed loader, a run pulled with `relate pull`, mapped, trained, evaluated and staged, the review, an agent's push that
only asks, a person's push, the Cypher proof of what landed, a second push that creates nothing, and a retract that
leaves the whole graph as loaded. Then a missing customer key that stops the push, and the Bolt fallback. Live: it wipes
the Neo4j it points at, so it refuses anything but a local one.

    NEO4J_PASSWORD=... uv run pytest -q -m live tests/next_action/test_writeback_live.py
"""
from __future__ import annotations

import time

import polars as pl
import pytest

pytest.importorskip("torch_geometric")

from lab.mapping.pipeline import POINTS_FILE, TREE_FILE  # noqa: E402
from lab.packs.next_action.contracts.manifest import NextActionRunSpec  # noqa: E402
from lab.packs.next_action.graphdata.store import build_store  # noqa: E402
from lab.packs.next_action.pipeline import run_all  # noqa: E402
from lab.packs.next_action.run import NextActionRun  # noqa: E402
from lab.packs.next_action.sim.loader import load  # noqa: E402
from lab.packs.next_action.sim.writer import generate, read_frames  # noqa: E402
from lab.packs.next_action.writeback import push, retract, review, tables  # noqa: E402
from lab.settings import reload_settings  # noqa: E402
from lab.writeback.stage import relationship_key  # noqa: E402

pytestmark = pytest.mark.live

OWN_CONSTRAINTS = {("MapCluster", "cluster_key"), ("ReplayStep", "step_key"), ("NextActionRun", "run_id")}


@pytest.fixture(scope="module")
def frames_dir(tmp_path_factory):
    path = tmp_path_factory.mktemp("next-action-live") / "frames"
    generate(path, "small")
    return path


def wipe(session) -> None:
    session.run("MATCH (n) DETACH DELETE n").consume()
    for r in session.run("SHOW CONSTRAINTS YIELD name RETURN name").data():
        session.run(f"DROP CONSTRAINT {r['name']}").consume()


@pytest.fixture
def master(next_action_neo4j, frames_dir, data_dir, monkeypatch):
    """The master graph as the seed loader leaves it, and two training epochs so the run is quick."""
    from lab.common.neo4j import neo4j_session

    monkeypatch.setenv("LAB_NEXT_ACTION_EPOCHS", "2")
    s = reload_settings()
    with neo4j_session(s) as session:
        wipe(session)
        load(frames_dir, s)
        yield s, session
        wipe(session)


def snapshot(session) -> tuple:
    """Every node with its labels and properties, every relationship with its type, properties and ends."""
    nodes = session.run("MATCH (n) RETURN labels(n) AS l, properties(n) AS p").data()
    rels = session.run("MATCH (a)-[r]->(b) RETURN type(r) AS t, properties(r) AS p, elementId(a) AS a, "
                       "elementId(b) AS b").data()
    return (sorted(repr((sorted(r["l"]), sorted(r["p"].items()))) for r in nodes),
            sorted(repr((r["t"], sorted(r["p"].items()), r["a"], r["b"])) for r in rels))


def constraints(session) -> set[tuple[str, str]]:
    return {(r["l"][0], r["p"][0]) for r in session.run(
        "SHOW CONSTRAINTS YIELD labelsOrTypes AS l, properties AS p, entityType WHERE entityType = 'NODE' "
        "RETURN l, p").data()}


def one(session, query: str, **params):
    return session.run(query, **params).single()[0]


def test_the_whole_loop_from_the_seed_to_a_retract(master, frames_dir):
    from lab.packs.next_action.api import ops

    settings, session = master
    before, before_constraints = snapshot(session), constraints(session)
    run = NextActionRun.create(NextActionRunSpec(source="neo4j", frames_dir=str(frames_dir)))
    t0 = time.perf_counter()
    run_all(run)
    run_s = time.perf_counter() - t0
    run.reload()
    m = run.manifest
    assert m.routes["pull"].value == "relate" and m.relate["pull"].startswith("relate pull --query")
    assert all(m.step(s).status.value == "done" for s in ("pull", "frames", "map", "train", "evaluate", "recommend",
                                                           "review"))
    assert snapshot(session) == before  # the run, its staging and its review wrote nothing to the master graph

    plan = review.preview(run)
    assert plan.missing_on_master == {"Conversation": 0, "Turn": 0, "Action": 0}
    entities = {e.entity: e for e in plan.plan}
    assert entities["Conversation"].total == 120 and entities["Conversation"].updated == 120
    assert entities["MapCluster"].created == plan.staged["cluster"]
    assert entities["ReplayStep"].created == plan.staged["replay_step"] > 0
    assert "NextActionRun" not in entities and "(dangling)" not in entities
    assert snapshot(session) == before

    asked = ops.request_push(run.id, True)  # the agent's tool: LAB_PERSON_CONFIRMS is on by default, so it asks
    assert asked.waiting_for_person and not asked.pushed and snapshot(session) == before

    t0 = time.perf_counter()
    first = ops.push(run.id, True)  # a person's confirm
    push_s = time.perf_counter() - t0
    assert first.pushed, first.message
    by = {e.entity: e for e in first.entities}
    assert list(by)[-1] == "NextActionRun" and all(e.landed for e in first.entities)
    assert by["Conversation"].created == 0 and by["Conversation"].updated == 120
    assert constraints(session) - before_constraints <= OWN_CONSTRAINTS  # the pack's own labels only

    # The Cypher proof
    r = {"r": run.id}
    assert one(session, "MATCH (k:MapCluster {run_id: $r, level: 0}) RETURN count(k)", **r) == 1
    assert one(session, "MATCH (k:MapCluster {run_id: $r, level: 0, name: 'All'}) RETURN count(k)", **r) == 1
    assert one(session, "MATCH (k:MapCluster {run_id: $r}) WHERE k.name IS NULL RETURN count(k)", **r) == 0
    assert one(session, "MATCH (k:MapCluster {run_id: $r, level: 0}) WHERE NOT ()-[:SPLITS_INTO]->(k) "
                        "RETURN count(k)", **r) == 1
    assert one(session, "MATCH (k:MapCluster {run_id: $r, headline: true}) WHERE NOT "
                        "(:MapCluster {run_id: $r, level: 0})-[:SPLITS_INTO]->(k) RETURN count(k)", **r) == 0
    assert one(session, "MATCH (k:MapCluster {run_id: $r}) WHERE k.level > 0 AND NOT "
                        "(:MapCluster {run_id: $r})-[:SPLITS_INTO]->(k) RETURN count(k)", **r) == 0
    assert one(session, "MATCH (c:Conversation) OPTIONAL MATCH (k:MapCluster {run_id: $r})-[:HAS_MEMBER]->(c) "
                        "WITH c, count(k) AS n WHERE n <> 1 RETURN count(c)", **r) == 0
    assert one(session, "MATCH (c:Conversation) WHERE c.map_run_id = $r AND c.map_x IS NOT NULL "
                        "AND c.next_action_logged_path IS NOT NULL RETURN count(c)", **r) == 120
    replay = pl.read_parquet(run.paths.artifacts / tables.REPLAY_FILE)
    held = sorted(set(replay["conversation_id"]))
    split_of = {x["c"]: x["s"] for x in session.run("MATCH (c:Conversation) RETURN c.conversation_id AS c, "
                                                    "c.split AS s").data()}
    assert held == sorted(c for c, s in split_of.items() if s in ("test", "holdout"))
    chains = session.run(
        "MATCH (c:Conversation)-[:HAS_REPLAY_STEP]->(s:ReplayStep {run_id: $r}) WITH c, count(s) AS n "
        "MATCH (c)-[:HAS_REPLAY_STEP]->(first:ReplayStep {index: 1}) WHERE NOT ()-[:REPLAY_NEXT]->(first) "
        "MATCH p = (first)-[:REPLAY_NEXT*0..]->(last) WHERE NOT (last)-[:REPLAY_NEXT]->() "
        "RETURN c.conversation_id AS c, n, [x IN nodes(p) | x.index] AS order, "
        "[x IN nodes(p) | [(x)-[:REPLAY_CHOSE]->(a:Action) | a.action_id]] AS chose, "
        "c.next_action_replay_path AS path, c.next_action_replay_outcome AS outcome", **r).data()
    assert sorted(x["c"] for x in chains) == held
    want = {c: part.sort("step") for (c,), part in replay.group_by(["conversation_id"])}
    for x in chains:
        assert x["order"] == list(range(1, x["n"] + 1)), x["c"]
        assert x["chose"] == [[a] for a in want[x["c"]]["action_id"]], x["c"]
        assert x["path"] and x["outcome"] == want[x["c"]]["outcome"][0]
    assert one(session, "MATCH (c:Conversation) WHERE c.split = 'train' AND (c.next_action_replay_path IS NOT NULL "
                        "OR (c)-[:HAS_REPLAY_STEP]->()) RETURN count(c)") == 0
    assert one(session, "MATCH (:Turn)-[x:RECOMMENDED {next_action_run_id: $r}]->(:Action) RETURN count(x)",
               **r) == plan.staged["recommendation"]
    assert one(session, "MATCH (n:NextActionRun {run_id: $r}) RETURN count(n)", **r) == 1
    mid = snapshot(session)

    t0 = time.perf_counter()
    second = ops.push(run.id, True)
    second_s = time.perf_counter() - t0
    assert second.pushed, second.message
    assert sum(e.created for e in second.entities if e.entity != "NextActionRun") == 0
    assert snapshot(session) == mid  # nothing created, nothing changed

    # Decision 63: a new run's pull from this graph brings none of what the pack wrote back into its store or its frames
    from lab.common.store import open_store, rows
    from lab.packs.next_action.contracts.graph import OWN_LABELS, WRITE_TYPES
    from lab.packs.next_action.graphdata.frames import read_graph
    from lab.packs.next_action.graphdata.pull import pull

    again = NextActionRun.create(NextActionRunSpec(source="neo4j", frames_dir=str(frames_dir)))
    pull(again)
    graphs = []
    for store in (again.paths.store, run.paths.store):
        conn = open_store(store, read_only=True)
        try:
            if store == again.paths.store:
                labels = {x["l"] for x in rows(conn, "MATCH (n) UNWIND labels(n) AS l RETURN DISTINCT l")}
                types = {x["t"] for x in rows(conn, "MATCH ()-[x]->() RETURN DISTINCT type(x) AS t")}
                assert not labels & {*OWN_LABELS, "NextActionSeed"} and not types & set(WRITE_TYPES)
            graphs.append(read_graph(conn))
        finally:
            conn.close()
    for label in graphs[0].nodes:
        assert graphs[0].nodes[label].equals(graphs[1].nodes[label]), label
    again.close()

    t0 = time.perf_counter()
    result = retract.retract(run, confirm=True)
    retract_s = time.perf_counter() - t0
    assert result.deleted["NextActionRun"] == 1 and result.deleted["MapCluster"] == plan.staged["cluster"]
    assert result.deleted["ReplayStep"] == plan.staged["replay_step"]
    assert result.deleted["(Turn)-[:RECOMMENDED]->(Action)"] == plan.staged["recommendation"]
    assert result.cleaned == {"conversation_map": 120, "conversation_next_action": 120}
    assert snapshot(session) == before  # the whole graph as loaded
    assert run.manifest.step("push").status.value == "pending" and run.manifest.push == []
    print(f"\nrun {run_s:.1f}s, push {push_s:.1f}s, push again {second_s:.1f}s, retract {retract_s:.1f}s; "
          + "; ".join(f"{e.entity} {e.total}/{e.created}c/{e.updated}u" for e in first.entities))
    run.close()


def staged_run(frames_dir, ids: list[str]) -> NextActionRun:
    """A run from the frames with a hand-made map of `ids` and three turns' recommendations staged, and a review on
    record as a person's push needs."""
    run = NextActionRun.create(NextActionRunSpec(source="frames", frames_dir=str(frames_dir)))
    build_store(frames_dir, run.paths.store)
    run.paths.artifacts.mkdir(parents=True, exist_ok=True)
    pl.DataFrame({"member_key": ids, "x": [float(i) for i in range(len(ids))], "y": [0.0] * len(ids),
                  "cluster": [0] * len(ids), "cluster_key": ["kx"] * len(ids), "leaf_key": ["kx"] * len(ids),
                  "prob": [1.0] * len(ids)}).write_parquet(run.paths.artifacts / POINTS_FILE)
    pl.DataFrame({"cluster_key": ["root", "kx"], "parent_key": [None, "root"], "level": [0, 1], "headline": [False, True],
                  "label": [None, 0], "name": ["All", "Cluster 0"], "size": [len(ids), len(ids)], "x": [0.0, 0.0],
                  "y": [0.0, 0.0],
                  "member_keys": [[], ids], "defeat_rate": [0.0, 0.0], "mean_quality": [50.0, 50.0],
                  "top_issue": ["x", "x"], "top_detected": ["x", "x"], "summary": ["all", "kx"]},
                 schema_overrides={"label": pl.Int64, "member_keys": pl.List(pl.String)}
                 ).write_parquet(run.paths.artifacts / TREE_FILE)
    tables.stage_map(run)
    turns = read_frames(frames_dir)[0]["turns"].head(3)["turn_id"].to_list()
    pairs = [(t, a) for t in turns for a in ("power_check", "firmware_update")]
    tables.stage_recommendations(run, pl.DataFrame({
        "next_action_rec_key": [relationship_key(run.id, t, a) for t, a in pairs], "turn_id": [t for t, _ in pairs],
        "action_id": [a for _, a in pairs], "next_action_score": [0.9 - i / 10 for i in range(len(pairs))],
        "next_action_rank": [1, 2] * 3, "next_action_model_hash": ["live-test"] * len(pairs)}))
    run.close()
    return run


def test_a_customer_key_the_master_graph_lacks_stops_the_push(master, frames_dir):
    settings, session = master
    ids = read_frames(frames_dir)[0]["conversations"]["conversation_id"].to_list()[:4]
    run = staged_run(frames_dir, ids)
    turn = read_frames(frames_dir)[0]["turns"]["turn_id"][0]
    session.run("MATCH (t:Turn {turn_id: $t}) DETACH DELETE t", t=turn).consume()
    before, before_constraints = snapshot(session), constraints(session)
    plan = review.preview(run)
    assert plan.missing_on_master["Turn"] == 1 and "STOP: 1 Turn keys" in plan.plan_text
    result = push.apply(run, True)
    assert not result.pushed and "1 Turn keys" in result.message and turn in result.message
    assert snapshot(session) == before and constraints(session) == before_constraints
    run.close()


def test_the_bolt_fallback_runs_only_when_the_query_api_cannot_be_reached(master, frames_dir, monkeypatch):
    settings, session = master
    ids = read_frames(frames_dir)[0]["conversations"]["conversation_id"].to_list()[:12]
    run = staged_run(frames_dir, ids)
    before = snapshot(session)
    review.preview(run)
    monkeypatch.setenv("NEO4J_QUERY_URI", "http://127.0.0.1:9")  # nothing listens: the Query API is unreachable
    reload_settings()
    result = push.apply(run, True)
    assert result.pushed, result.message
    run.reload()
    assert run.manifest.routes["push"].value == "bolt" and run.manifest.fallbacks[-1].step == "push"
    assert one(session, "MATCH (c:Conversation) WHERE c.map_run_id = $r RETURN count(c)", r=run.id) == 12
    assert one(session, "MATCH (:MapCluster {run_id: $r})-[x:HAS_MEMBER]->(:Conversation) RETURN count(x)",
               r=run.id) == 12
    assert one(session, "MATCH (:MapCluster {cluster_key: 'root'})-[x:SPLITS_INTO]->(:MapCluster) RETURN count(x)") == 1
    assert one(session, "MATCH (:Turn)-[x:RECOMMENDED]->(:Action) RETURN count(x)") == 6
    assert one(session, "MATCH (n:NextActionRun {run_id: $r}) RETURN count(n)", r=run.id) == 1
    retract.retract(run, confirm=True)
    assert snapshot(session) == before
    run.close()
