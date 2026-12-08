"""The write-back engine against a live Neo4j, through the real `relate push` (`lab/writeback`).

Hand-made tables of every shape the next-best-action example writes (`map_*` and `next_action_*` on `Conversation`; a
three-tier `MapCluster` tree with `SPLITS_INTO` and `HAS_MEMBER`; a `ReplayStep` chain with `HAS_REPLAY_STEP`,
`REPLAY_NEXT` and `REPLAY_CHOSE` to an existing `Action`; a keyed `RECOMMENDED` from `Turn` to `Action`; the
`NextActionRun` marker), and a second spec mapping another label (`Item`, with its own marker). It proves: the dry run
lists every entity and skips nothing; a push is refused without the JSON boolean true and only asked for by an agent; the
push lands with the expected counts; a second push creates nothing; a customer key the master graph lacks stops the push
before anything is sent; the Bolt fallback lands the same rows when relate cannot reach the Query API; and retract
leaves the whole graph (nodes, properties, relationships) as it was before the push, with only the constraints on the
examples' own labels added.

Live: it wipes the Neo4j it points at, so it refuses anything but a local one. Its own ports, never another suite's:

    docker run -d --name sgl-na-w-live -p 127.0.0.1:31697:7687 -p 127.0.0.1:31484:7474 \
        -e NEO4J_AUTH=neo4j/<password> neo4j:2026.08.1
    NEO4J_PASSWORD=<password> uv run pytest -q -m live tests/core/test_writeback_engine_live.py
"""
from __future__ import annotations

import json
import time

import pytest

from lab.common.neo4j import neo4j_session
from lab.settings import reload_settings
from lab.writeback import WritebackNotConfirmed, push, retract, review, stage

pytestmark = pytest.mark.live

CUSTOMER = (("Conversation", "conversation_id"), ("Turn", "turn_id"), ("Action", "action_id"), ("Item", "item_id"))
ENTITIES = {"Conversation", "MapCluster", "ReplayStep", "Action", "Turn",
            "(MapCluster)-[:SPLITS_INTO]->(MapCluster)", "(MapCluster)-[:HAS_MEMBER]->(Conversation)",
            "(Conversation)-[:HAS_REPLAY_STEP]->(ReplayStep)", "(ReplayStep)-[:REPLAY_NEXT]->(ReplayStep)",
            "(ReplayStep)-[:REPLAY_CHOSE]->(Action)", "(Turn)-[:RECOMMENDED]->(Action)"}
CREATED = {"MapCluster": 4, "ReplayStep": 3, "(MapCluster)-[:SPLITS_INTO]->(MapCluster)": 3,
           "(MapCluster)-[:HAS_MEMBER]->(Conversation)": 6, "(Conversation)-[:HAS_REPLAY_STEP]->(ReplayStep)": 3,
           "(ReplayStep)-[:REPLAY_NEXT]->(ReplayStep)": 2, "(ReplayStep)-[:REPLAY_CHOSE]->(Action)": 3,
           "(Turn)-[:RECOMMENDED]->(Action)": 3}


def wipe(session) -> None:
    session.run("MATCH (n) DETACH DELETE n").consume()
    for r in session.run("SHOW CONSTRAINTS YIELD name RETURN name").data():
        session.run(f"DROP CONSTRAINT `{r['name']}`").consume()


@pytest.fixture
def master(wb_neo4j):
    """The customer's graph: six conversations, three turns, three actions, five items, a key constraint per label, and
    a few relationships of the customer's own."""
    with neo4j_session(wb_neo4j) as session:
        wipe(session)
        for label, key in CUSTOMER:
            session.run(f"CREATE CONSTRAINT FOR (n:{label}) REQUIRE n.{key} IS UNIQUE").consume()
        session.run("UNWIND range(1, 6) AS i CREATE (:Conversation {conversation_id: 'CV-' + i, outcome: "
                    "CASE WHEN i % 2 = 0 THEN 'handoff' ELSE 'resolved' END, quality: toFloat(i) / 10})").consume()
        session.run("UNWIND range(1, 3) AS i CREATE (:Turn {turn_id: 'T-' + i, index: i})").consume()
        session.run("UNWIND ['look_up_device', 'firmware_update', 'confirm_resolved'] AS a "
                    "CREATE (:Action {action_id: a, name: replace(a, '_', ' ')})").consume()
        session.run("UNWIND range(1, 5) AS i CREATE (:Item {item_id: 'IT-' + i, name: 'item ' + i})").consume()
        session.run("MATCH (c:Conversation {conversation_id: 'CV-1'}), (t:Turn) WHERE t.turn_id IN ['T-1', 'T-2'] "
                    "CREATE (c)-[:HAS_TURN]->(t)").consume()
        session.run("MATCH (t:Turn {turn_id: 'T-1'}), (a:Action {action_id: 'look_up_device'}) "
                    "CREATE (t)-[:TOOK]->(a)").consume()
        yield wb_neo4j, session
        wipe(session)


def snapshot(session, drop: dict[str, tuple[str, ...]] | None = None) -> dict:
    """Every node with its labels and properties, every relationship with its type, properties and both ends, as
    comparable values. `drop` leaves named properties out, by label."""
    drop = drop or {}

    def canon(*parts) -> str:
        return json.dumps(parts, sort_keys=True, default=str)

    found = session.run("MATCH (n) RETURN elementId(n) AS id, labels(n) AS l, properties(n) AS p").data()
    nodes = {}
    for r in found:
        gone = {x for label in r["l"] for x in drop.get(label, ())}
        nodes[r["id"]] = canon(sorted(r["l"]), {k: v for k, v in r["p"].items() if k not in gone})
    rels = session.run("MATCH (a)-[x]->(b) RETURN elementId(a) AS a, elementId(b) AS b, type(x) AS t, "
                       "properties(x) AS p").data()
    return {"nodes": sorted(nodes.values()),
            "rels": sorted(canon(r["t"], r["p"], nodes[r["a"]], nodes[r["b"]]) for r in rels)}


def constraints(session) -> set[tuple]:
    return {(r["t"], tuple(r["l"]), tuple(r["p"])) for r in session.run(
        "SHOW CONSTRAINTS YIELD type AS t, labelsOrTypes AS l, properties AS p RETURN t, l, p").data()}


def count(session, query: str, **params) -> int:
    return session.run(query, **params).single()["n"]


def timed(fn, *args, **kwargs):
    t0 = time.perf_counter()
    out = fn(*args, **kwargs)
    return out, time.perf_counter() - t0


def test_every_shape_round_trips_and_retract_leaves_the_graph_as_it_was(master, wb_make_run, wb_spec, wb_item_spec,
                                                                        wb_frames, wb_item_frames, wb_stage_all):
    settings, session = master
    before, before_constraints = snapshot(session), constraints(session)
    run = wb_make_run("run-20261206T130000Z-wblive")
    wb_stage_all(run, wb_spec, wb_frames(run.id))

    plan, review_s = timed(review.preview, run, wb_spec)
    entities = {e.entity: e for e in plan.plan}
    assert set(entities) == ENTITIES and "(dangling)" not in entities and "NextActionRun" not in entities
    assert not any(e.skipped for e in plan.plan)
    assert {name: entities[name].created for name in CREATED} == CREATED
    assert entities["Conversation"].updated == 6 and entities["Conversation"].created == 0
    assert entities["Action"].updated == 3 and entities["Turn"].updated == 2  # bare ends: updates that set nothing
    assert plan.missing_on_master == {"Conversation": 0, "Action": 0, "Turn": 0} and plan.conflicts == {}
    assert plan.constraints_to_create == ["MapCluster.cluster_key", "ReplayStep.step_key", "NextActionRun.run_id"]
    assert snapshot(session) == before and constraints(session) == before_constraints  # a review writes nothing

    with pytest.raises(WritebackNotConfirmed):
        push.apply(run, wb_spec, False)
    asked = push.request(run, wb_spec, True)  # LAB_PERSON_CONFIRMS is on by default: an agent only asks
    assert asked.waiting_for_person and not asked.pushed
    assert snapshot(session) == before and constraints(session) == before_constraints

    first, push_s = timed(push.apply, run, wb_spec, True)
    assert first.pushed, first.message
    by = {e.entity: e for e in first.entities}
    assert list(by)[-1] == "NextActionRun" and all(e.landed for e in first.entities)
    assert by["MapCluster"].created == 4 and by["(Turn)-[:RECOMMENDED]->(Action)"].created == 3
    assert by["Conversation"].created == 0 and by["Turn"].created == 0 and by["Action"].created == 0
    added = constraints(session) - before_constraints
    assert {c[1:] for c in added} == {(("MapCluster",), ("cluster_key",)), (("ReplayStep",), ("step_key",)),
                                       (("NextActionRun",), ("run_id",))}  # the example's own labels only

    r = run.id
    assert count(session, "MATCH (c:Conversation) WHERE c.map_run_id = $r AND c.map_x IS NOT NULL "
                          "AND c.outcome IS NOT NULL RETURN count(c) AS n", r=r) == 6  # the customer's own stay
    assert count(session, "MATCH (c:Conversation) WHERE c.next_action_run_id = $r "
                          "AND c.next_action_replay_outcome IS NOT NULL RETURN count(c) AS n", r=r) == 2
    assert count(session, "MATCH (k:MapCluster {run_id: $r}) RETURN count(k) AS n", r=r) == 4
    assert count(session, "MATCH (:MapCluster)-[x:SPLITS_INTO]->(:MapCluster) RETURN count(x) AS n") == 3
    assert session.run("MATCH (c:Conversation) RETURN c.conversation_id AS c, "
                       "COUNT { (:MapCluster {run_id: $r})-[:HAS_MEMBER]->(c) } AS n ORDER BY c", r=r).data() == [
        {"c": f"CV-{i}", "n": 1} for i in range(1, 7)]  # every member has exactly one HAS_MEMBER
    tree = session.run("MATCH p = (root:MapCluster {run_id: $r, level: 0})-[:SPLITS_INTO*0..]->(k:MapCluster) "
                       "RETURN k.level AS level, length(p) AS depth", r=r).data()
    assert sorted((t["level"], t["depth"]) for t in tree) == [(0, 0), (1, 1), (1, 1), (2, 2)]
    assert count(session, "MATCH (:Conversation {conversation_id: 'CV-1'})-[:HAS_REPLAY_STEP]->(s:ReplayStep {run_id: $r}) "
                          "RETURN count(s) AS n", r=r) == 3
    assert session.run("MATCH p = (s:ReplayStep {index: 1})-[:REPLAY_NEXT*]->(e:ReplayStep) WHERE NOT (e)-[:REPLAY_NEXT]->() "
                       "RETURN [x IN nodes(p) | [(x)-[:REPLAY_CHOSE]->(a:Action) | a.action_id][0]] AS path").single()[
        "path"] == ["look_up_device", "firmware_update", "confirm_resolved"]
    recs = session.run("MATCH (t:Turn)-[x:RECOMMENDED]->(a:Action) RETURN t.turn_id AS t, a.action_id AS a, "
                       "x.next_action_rec_key AS k, x.next_action_run_id AS r, x.next_action_rank AS rank").data()
    assert len(recs) == 3 and all(x["r"] == r and x["k"] == stage.relationship_key(r, x["t"], x["a"]) for x in recs)
    marker = session.run("MATCH (n:NextActionRun {run_id: $r}) RETURN properties(n) AS p", r=r).single()["p"]
    assert marker["model_hash"] == "m-1" and marker["route_push"] == "relate" and json.loads(marker["counts"])["cluster"] == 4
    assert count(session, "MATCH (n) WHERE n:Conversation OR n:Turn OR n:Action RETURN count(n) AS n") == 12  # no node made

    mid = snapshot(session)
    second, again_s = timed(push.apply, run, wb_spec, True)
    assert second.pushed, second.message
    assert sum(e.created for e in second.entities if e.entity != "NextActionRun") == 0
    assert snapshot(session) == mid  # a second push creates nothing and changes nothing

    # a second spec on another label, side by side with the first run
    other = wb_make_run("run-20261206T130000Z-wbitem")
    wb_stage_all(other, wb_item_spec, wb_item_frames(other.id))
    item_plan = review.preview(other, wb_item_spec)
    assert {e.entity for e in item_plan.plan} == {"Item", "MapCluster", "(MapCluster)-[:HAS_MEMBER]->(Item)",
                                                  "(MapCluster)-[:SPLITS_INTO]->(MapCluster)"}
    assert item_plan.constraints_to_create == ["ItemMapRun.run_id"]  # MapCluster's is there already
    landed = push.apply(other, wb_item_spec, True)
    assert landed.pushed, landed.message
    assert count(session, "MATCH (k:MapCluster {run_id: $r, member_label: 'Item'})-[:HAS_MEMBER]->(:Item) "
                          "RETURN count(*) AS n", r=other.id) == 5
    assert count(session, "MATCH (i:Item) WHERE i.map_run_id = $r RETURN count(i) AS n", r=other.id) == 5
    assert count(session, "MATCH (n:ItemMapRun {run_id: $r}) RETURN count(n) AS n", r=other.id) == 1

    taken_back, retract_s = timed(retract.retract, run, wb_spec, confirm=True)
    assert taken_back.deleted == {"NextActionRun": 1, "(Turn)-[:RECOMMENDED]->(Action)": 3, "MapCluster": 4,
                                  "ReplayStep": 3}
    assert taken_back.cleaned == {"conversation_map": 6, "conversation_next_action": 2}
    assert count(session, "MATCH (k:MapCluster) RETURN count(k) AS n") == 3  # the other run's map stays
    assert count(session, "MATCH (i:Item) WHERE i.map_run_id = $r RETURN count(i) AS n", r=other.id) == 5
    retract.retract(other, wb_item_spec, confirm=True)
    assert snapshot(session) == before  # nodes, properties and relationships exactly as loaded
    assert {c[1:] for c in constraints(session) - before_constraints} == {
        (("MapCluster",), ("cluster_key",)), (("ReplayStep",), ("step_key",)), (("NextActionRun",), ("run_id",)),
        (("ItemMapRun",), ("run_id",))}  # only the constraints the pushes made on the examples' own labels
    assert run.manifest.push == [] and run.manifest.step("push").status.value == "pending"
    print(f"\nreview {review_s:.1f}s, push {push_s:.1f}s, push again {again_s:.1f}s, retract {retract_s:.1f}s; "
          + "; ".join(f"{e.entity} {e.total}/{e.created}c/{e.updated}u" for e in first.entities))


def test_a_customer_key_the_master_graph_lacks_stops_the_push_before_anything_is_sent(master, wb_make_run, wb_spec,
                                                                                      wb_frames):
    settings, session = master
    run = wb_make_run("run-20261206T130000Z-wbmiss")
    frames = wb_frames(run.id)
    stage.stage(run, wb_spec, "conversation_map", frames["conversation_map"])
    recs = frames["recommendation"].with_columns(
        frames["recommendation"]["turn_id"].replace({"T-2": "T-9"}).alias("turn_id"))
    stage.stage(run, wb_spec, "recommendation", recs)
    before, before_constraints = snapshot(session), constraints(session)

    plan = review.preview(run, wb_spec)
    assert plan.missing_on_master == {"Conversation": 0, "Action": 0, "Turn": 1}
    assert "STOP: 1 Turn keys" in plan.plan_text and "T-9" in plan.plan_text
    result = push.apply(run, wb_spec, True)
    assert not result.pushed and "1 Turn keys" in result.message and "T-9" in result.message
    assert snapshot(session) == before and constraints(session) == before_constraints  # not even a constraint
    assert run.manifest.push == []


def test_the_bolt_fallback_lands_the_same_rows_when_relate_cannot_reach_the_query_api(master, wb_make_run, wb_spec,
                                                                                     wb_frames, wb_stage_all,
                                                                                     monkeypatch):
    settings, session = master
    before = snapshot(session)
    run = wb_make_run("run-20261206T130000Z-wbbolt")
    wb_stage_all(run, wb_spec, wb_frames(run.id))
    review.preview(run, wb_spec)
    by_relate = push.apply(run, wb_spec, True)
    assert by_relate.pushed and run.manifest.routes["push"].value == "relate", by_relate.message
    marker_varies = {"NextActionRun": ("route_push", "finished_at")}
    landed_by_relate = snapshot(session, marker_varies)
    retract.retract(run, wb_spec, confirm=True)
    assert snapshot(session) == before

    monkeypatch.setenv("NEO4J_QUERY_URI", "http://127.0.0.1:9")  # nothing listens there: relate cannot reach it
    reload_settings()
    by_bolt = push.apply(run, wb_spec, True)  # the review on record is still newer than the last thing staged
    assert by_bolt.pushed, by_bolt.message
    m = run.manifest
    assert m.routes["push"].value == "bolt" and m.fallbacks[-1].step == "push"
    assert "Query API" in m.fallbacks[-1].reason
    assert {e.entity for e in by_bolt.entities} == {e.entity for e in by_relate.entities}
    assert snapshot(session, marker_varies) == landed_by_relate  # the same rows, the same properties, the same links
    assert session.run("MATCH (n:NextActionRun {run_id: $r}) RETURN n.route_push AS r", r=run.id).single()["r"] == "bolt"
    retract.retract(run, wb_spec, confirm=True)
    assert snapshot(session) == before
