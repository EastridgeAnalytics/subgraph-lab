"""Staging through the write-back engine (`lab/writeback/stage.py`), on a real push store and no Neo4j: the checks
refuse a bad table before anything is written, a kind staged again replaces what it staged, and staging the same table
twice changes nothing, stamps included."""
from __future__ import annotations

import datetime as dt

import polars as pl
import pytest

from lab.common.store import rows
from lab.contracts.manifest import PushEntity, StepStatus
from lab.roundtrip.stage import StagedError
from lab.writeback import stage
from lab.writeback.review import selector


def props(run, query: str) -> list[dict]:
    return rows(run.push_store(), query)


def conversation(run, cid: str) -> dict:
    found = props(run, f"MATCH (n:Conversation {{conversation_id: '{cid}'}}) RETURN properties(n) AS p")
    return found[0]["p"] if found else {}


def test_every_kind_stages_and_the_counts_are_the_push_stores(wb_run, wb_spec, wb_frames, wb_stage_all):
    frames = wb_frames(wb_run.id)
    staged = wb_stage_all(wb_run, wb_spec, frames)
    assert staged == {k: f.height for k, f in frames.items()}
    assert stage.staged_counts(wb_run, wb_spec) == {
        "conversation_map": 6, "conversation_next_action": 2, "cluster": 4, "replay_step": 3, "cluster_split": 3,
        "cluster_member": 6, "replay_start": 3, "replay_next": 2, "replay_chose": 3, "recommendation": 3}
    step = wb_run.manifest.step("stage")
    assert step.status is StepStatus.DONE and step.counts["cluster"] == 4 and "recommendation" in step.note
    c1 = conversation(wb_run, "CV-1")
    assert c1["map_run_id"] == wb_run.id and c1["next_action_run_id"] == wb_run.id
    assert c1["map_at"].endswith("Z") and c1["next_action_at"].endswith("Z")
    assert c1["next_action_logged_path"] == '["look_up_device","confirm_resolved"]'  # a list of strings goes as JSON
    cluster = props(wb_run, "MATCH (k:MapCluster {level: 0}) RETURN properties(k) AS p")[0]["p"]
    assert cluster["run_id"] == wb_run.id and cluster["created_at"].endswith("Z") and "label" not in cluster  # null left out
    # every member has exactly one HAS_MEMBER, and the tree hangs from one root
    assert props(wb_run, "MATCH (c:Conversation) RETURN c.conversation_id AS c, COUNT { (:MapCluster)-[:HAS_MEMBER]->(c) } "
                         "AS n ORDER BY c") == [{"c": f"CV-{i}", "n": 1} for i in range(1, 7)]
    assert props(wb_run, "MATCH (k:MapCluster) WHERE NOT ()-[:SPLITS_INTO]->(k) RETURN k.level AS l") == [{"l": 0}]
    # the ends a relationship needs are in the push store, bare: Turn and Action carry only their keys
    assert props(wb_run, "MATCH (a:Action) RETURN properties(a) AS p ORDER BY a.action_id")[0]["p"] == {
        "action_id": "confirm_resolved"}
    rec = props(wb_run, "MATCH (:Turn {turn_id: 'T-2'})-[x:RECOMMENDED]->() RETURN properties(x) AS p")[0]["p"]
    assert rec["next_action_rec_key"] == stage.relationship_key(wb_run.id, "T-2", "look_up_device")
    assert rec["next_action_run_id"] == wb_run.id and rec["next_action_rank"] == 1
    assert selector(wb_run, wb_spec) == ["Conversation", "MapCluster", "ReplayStep", "Action", "Turn"]


def test_staging_the_same_table_twice_changes_nothing_stamps_included(wb_run, wb_spec, wb_frames, wb_stage_all,
                                                                     monkeypatch):
    frames = wb_frames(wb_run.id)
    wb_stage_all(wb_run, wb_spec, frames)

    def everything():
        nodes = props(wb_run, "MATCH (n) RETURN labels(n) AS l, properties(n) AS p")
        links = props(wb_run, "MATCH (a)-[x]->(b) RETURN type(x) AS t, properties(x) AS p, properties(a) AS a, "
                              "properties(b) AS b")
        return (sorted(repr((sorted(r["l"]), sorted(r["p"].items()))) for r in nodes),
                sorted(repr((r["t"], *(sorted(r[k].items()) for k in ("p", "a", "b")))) for r in links))

    first = everything()
    na_at = conversation(wb_run, "CV-1")["next_action_at"]
    monkeypatch.setattr("lab.writeback.stage.iso_utc", lambda: "2031-01-01T00:00:00Z")  # the clock moved on
    wb_stage_all(wb_run, wb_spec, frames)
    assert everything() == first
    files = sorted(p.name for p in wb_run.paths.staged.glob("*.parquet"))
    assert len(files) == len(frames)  # one copy per table, named by its content

    changed = frames["conversation_map"].with_columns(
        pl.when(pl.col("conversation_id") == "CV-2").then(9.5).otherwise(pl.col("map_x")).alias("map_x"))
    stage.stage(wb_run, wb_spec, "conversation_map", changed)
    assert conversation(wb_run, "CV-2")["map_at"] == "2031-01-01T00:00:00Z"  # the row that changed is stamped anew
    assert conversation(wb_run, "CV-1")["map_at"] != "2031-01-01T00:00:00Z"  # the rest keep their stamp
    assert conversation(wb_run, "CV-1")["next_action_at"] == na_at  # the other target is untouched


def test_restaging_own_nodes_replaces_the_runs_nodes_and_their_relationships(wb_run, wb_spec, wb_frames, wb_stage_all):
    frames = wb_frames(wb_run.id)
    wb_stage_all(wb_run, wb_spec, frames)
    created = {r["k"]: r["c"] for r in props(wb_run, "MATCH (k:MapCluster) RETURN k.cluster_key AS k, k.created_at AS c")}
    fine = frames["cluster"].filter(pl.col("level") == 2)["cluster_key"][0]
    kept = frames["cluster"].filter(pl.col("level") < 2).with_columns(
        pl.when(pl.col("level") == 0).then(pl.lit("everything")).otherwise(pl.col("summary")).alias("summary"))
    stage.stage(wb_run, wb_spec, "cluster", kept)
    now = {r["k"]: r for r in props(wb_run, "MATCH (k:MapCluster) RETURN k.cluster_key AS k, k.created_at AS c, "
                                            "k.summary AS s, k.level AS l")}
    assert fine not in now and len(now) == 3  # the fine cluster is gone ...
    assert props(wb_run, f"MATCH ()-[x]-(:MapCluster {{cluster_key: '{fine}'}}) RETURN count(x) AS n") == [{"n": 0}]
    assert stage.staged_counts(wb_run, wb_spec)["cluster_split"] == 2  # ... with its SPLITS_INTO ...
    assert stage.staged_counts(wb_run, wb_spec)["cluster_member"] == 3  # ... and its HAS_MEMBER (CV-1..3)
    headline = [k for k, r in now.items() if r["l"] == 1]
    assert all(now[k]["c"] == created[k] for k in headline)  # unchanged rows keep created_at
    root = next(k for k, r in now.items() if r["l"] == 0)
    assert now[root]["s"] == "everything"
    # the members the fine cluster held were left with no HAS_MEMBER; they keep their map_* properties
    assert conversation(wb_run, "CV-1")["map_x"] == 0.0


def test_restaging_a_property_target_replaces_its_properties_and_leaves_the_other_target(wb_run, wb_spec, wb_frames,
                                                                                         wb_stage_all):
    frames = wb_frames(wb_run.id)
    for kind in ("conversation_map", "conversation_next_action"):
        stage.stage(wb_run, wb_spec, kind, frames[kind])
    fewer = frames["conversation_map"].filter(pl.col("conversation_id").is_in(["CV-1", "CV-3"])).select(
        "conversation_id", "map_x", "map_y")
    stage.stage(wb_run, wb_spec, "conversation_map", fewer)
    assert stage.staged_counts(wb_run, wb_spec)["conversation_map"] == 2
    c1 = conversation(wb_run, "CV-1")
    assert "map_cluster_prob" not in c1 and c1["map_x"] == 0.0  # a column the new table drops comes off
    assert c1["next_action_replay_outcome"] == "resolved"  # the other prefix is untouched
    assert conversation(wb_run, "CV-2").keys() >= {"next_action_run_id"} and "map_x" not in conversation(wb_run, "CV-2")
    assert conversation(wb_run, "CV-5") == {}  # left with only its key and no link: dropped from the push store
    stage.stage(wb_run, wb_spec, "conversation_map", fewer.clear())  # an empty table clears the kind
    assert stage.staged_counts(wb_run, wb_spec)["conversation_map"] == 0 and conversation(wb_run, "CV-3") == {}


def test_restaging_a_relationship_kind_is_the_new_tables_links(wb_run, wb_spec, wb_frames, wb_stage_all):
    frames = wb_frames(wb_run.id)
    wb_stage_all(wb_run, wb_spec, frames)
    stage.stage(wb_run, wb_spec, "recommendation", frames["recommendation"].head(1))
    assert stage.staged_counts(wb_run, wb_spec)["recommendation"] == 1
    assert props(wb_run, "MATCH (t:Turn) RETURN t.turn_id AS t") == [{"t": "T-1"}]  # T-2 had nothing left: dropped


@pytest.mark.parametrize("kind, change, message", [
    ("conversation_map", lambda f: f.with_columns(pl.lit(1).alias("outcome")), "does not start with 'map_'"),
    ("conversation_map", lambda f: f.with_columns(pl.lit(float("nan")).alias("map_x")), "NaN or infinite"),
    ("conversation_map", lambda f: f.with_columns(pl.lit(float("inf")).alias("map_y")), "NaN or infinite"),
    ("conversation_map", lambda f: f.with_columns(pl.lit(dt.datetime(2026, 12, 6)).alias("map_seen")),
     "UTC ISO-8601 strings"),
    ("conversation_map", lambda f: f.with_columns(pl.lit(dt.date(2026, 12, 6)).alias("map_day")), "UTC ISO-8601"),
    ("conversation_map", lambda f: f.with_columns(pl.lit("run-other").alias("map_run_id")), "this run's id"),
    ("conversation_map", lambda f: pl.concat([f, f.head(1)]), "duplicate keys"),
    ("conversation_map", lambda f: f.with_columns(pl.lit(None, dtype=pl.String).alias("conversation_id")), "nulls"),
    ("conversation_map", lambda f: f.drop("conversation_id"), "no key column"),
    ("conversation_map", lambda f: f.with_columns(pl.Series("map_v", [[1.0, float("nan")]] * 6)), "list with a NaN"),
    ("cluster", lambda f: f.drop("level"), "needs a 'level' column"),
    ("cluster", lambda f: f.with_columns(pl.lit("x").alias("colour")), "not a cluster property"),
    ("recommendation", lambda f: f.with_columns(pl.lit("abc").alias("next_action_rec_key")), r"sha1\(run id"),
    ("recommendation", lambda f: f.with_columns(pl.lit(1).alias("score")), "does not start with 'next_action_'"),
    ("cluster_split", lambda f: pl.concat([f, f.head(1)]), "one relationship per pair"),
    ("cluster_member", lambda f: f.with_columns(pl.lit(0.5).alias("prob")), "carries no properties"),
    ("nope", lambda f: f, "no kind 'nope'"),
])
def test_a_table_that_breaks_its_primitive_is_refused_before_anything_is_written(wb_run, wb_spec, wb_frames, kind,
                                                                                change, message):
    frames = wb_frames(wb_run.id)
    if kind in ("recommendation", "cluster_split", "cluster_member"):  # their ends must be staged first
        stage.stage(wb_run, wb_spec, "cluster", frames["cluster"])
    before = stage.staged_counts(wb_run, wb_spec) if wb_run.paths.push_store.exists() else None
    with pytest.raises(StagedError, match=message) as e:
        stage.stage(wb_run, wb_spec, kind, change(frames.get(kind, frames["conversation_map"])))
    assert str(e.value).startswith("staged table rejected: ")
    if before is not None:
        assert stage.staged_counts(wb_run, wb_spec) == before


def test_every_problem_is_named_at_once(wb_run, wb_spec, wb_frames):
    bad = wb_frames(wb_run.id)["conversation_map"].with_columns(pl.lit(1).alias("outcome"), pl.lit(2).alias("csat"))
    with pytest.raises(StagedError) as e:
        stage.stage(wb_run, wb_spec, "conversation_map", bad)
    assert len(e.value.errors) == 2


def test_a_map_column_becomes_json_and_a_float_list_stays_a_list(wb_run, wb_spec, wb_frames):
    f = wb_frames(wb_run.id)["conversation_map"].with_columns(
        pl.Series("map_parts", [{"a": 1, "b": 2}] * 6), pl.Series("map_vector", [[0.1, 0.2]] * 6))
    stage.stage(wb_run, wb_spec, "conversation_map", f)
    c = conversation(wb_run, "CV-1")
    assert c["map_parts"] == '{"a":1,"b":2}' and c["map_vector"] == [0.1, 0.2]


def test_a_link_to_an_own_node_not_staged_is_refused(wb_run, wb_spec, wb_frames):
    """A bare own node would carry no run id, and no retract could find it."""
    frames = wb_frames(wb_run.id)
    with pytest.raises(StagedError, match="MapCluster keys in column 'cluster_key' are not staged"):
        stage.stage(wb_run, wb_spec, "cluster_member", frames["cluster_member"])
    assert props(wb_run, "MATCH (n) RETURN count(n) AS n") == [{"n": 0}]


def test_a_keyed_relationship_takes_its_key_from_the_run_and_its_ends(wb_run, wb_spec, wb_frames):
    frames = wb_frames(wb_run.id)
    f = frames["recommendation"]
    given = f.with_columns(pl.Series("next_action_rec_key", [stage.relationship_key(wb_run.id, t, a)
                                                             for t, a in zip(f["turn_id"], f["action_id"], strict=True)]))
    assert stage.stage(wb_run, wb_spec, "recommendation", given) == 3
    with pytest.raises(StagedError, match="repeat"):
        stage.stage(wb_run, wb_spec, "recommendation", pl.concat([f, f.head(1)]))


def test_staging_after_a_stopped_push_forgets_it_and_keeps_the_runs_status(wb_run, wb_spec, wb_frames):
    wb_run.manifest.push = [PushEntity(entity="Conversation", total=6, landed=True),
                            PushEntity(entity="NextActionRun", total=1, landed=False)]
    wb_run.manifest.status = StepStatus.DONE
    stage.stage(wb_run, wb_spec, "conversation_map", wb_frames(wb_run.id)["conversation_map"])
    assert wb_run.manifest.push == [] and wb_run.manifest.status is StepStatus.DONE
    wb_run.manifest.push = [PushEntity(entity="Conversation", total=6, landed=True)]
    stage.stage(wb_run, wb_spec, "conversation_map", wb_frames(wb_run.id)["conversation_map"])
    assert len(wb_run.manifest.push) == 1  # a finished push stays on the record


def test_two_specs_stage_into_two_runs_without_meeting(wb_make_run, wb_spec, wb_item_spec, wb_frames, wb_item_frames,
                                                       wb_stage_all):
    a, b = wb_make_run("run-20261206T120000Z-wbaaaa"), wb_make_run("run-20261206T120000Z-wbbbbb")
    wb_stage_all(a, wb_spec, wb_frames(a.id))
    wb_stage_all(b, wb_item_spec, wb_item_frames(b.id))
    assert stage.staged_counts(b, wb_item_spec) == {"item_map": 5, "cluster": 3, "cluster_split": 2, "cluster_member": 5}
    assert selector(b, wb_item_spec) == ["Item", "MapCluster"]
    assert rows(b.push_store(), "MATCH (k:MapCluster) RETURN DISTINCT k.member_label AS m") == [{"m": "Item"}]
