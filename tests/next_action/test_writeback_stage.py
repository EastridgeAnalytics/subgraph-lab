"""The pack's staged tables (page 09, "What goes back"): built from the frozen artifacts (`map_points`, `map_tree`,
`replay`) and the run store, and staged through the lab's write-back engine. Each conversation has exactly one
`HAS_MEMBER`; the replay mirrors the logged path (`HAS_REPLAY_STEP` to every step, `REPLAY_NEXT` in order,
`REPLAY_CHOSE` on each); staging twice changes nothing; a bad table is refused with every error before anything is
written."""
from __future__ import annotations

import polars as pl
import pytest

from lab.common.ids import sha1_hex
from lab.common.store import rows
from lab.mapping.pipeline import POINTS_FILE, POINTS_SCHEMA, TREE_FILE, TREE_SCHEMA
from lab.packs.next_action.contracts.manifest import NextActionRunSpec
from lab.packs.next_action.graphdata.frames import GraphFrames
from lab.packs.next_action.mapping.summarize import SUMMARY_SCHEMA
from lab.packs.next_action.run import NextActionRun
from lab.packs.next_action.writeback import tables
from lab.packs.next_action.writeback.spec import next_action_spec
from lab.roundtrip.stage import StagedError
from lab.writeback.stage import relationship_key, staged_counts

CONVS = ["CV-00001", "CV-00002", "CV-00003", "CV-00004"]


@pytest.fixture
def run(data_dir, tmp_path) -> NextActionRun:
    r = NextActionRun.create(NextActionRunSpec(source="frames", frames_dir=str(tmp_path)), data_dir=data_dir)
    yield r
    r.close()


def points() -> pl.DataFrame:
    return pl.DataFrame({
        "member_key": CONVS, "x": [-10.0, 12.5, 30.0, 0.0], "y": [5.0, -7.5, 2.0, 0.0], "cluster": [0, 0, 1, -1],
        "cluster_key": ["h0", "h0", "h1", None], "leaf_key": ["f0", "h0", "h1", "root"], "prob": [0.9, 0.8, 1.0, 0.0],
    }, schema=POINTS_SCHEMA)


def tree() -> pl.DataFrame:
    """A root over two headline clusters, the first split once: every conversation attached to exactly one node."""
    summary = {"defeat_rate": [0.25, 0.5, 0.0, 1.0], "mean_quality": [60.0, 40.0, 90.0, 20.0],
               "top_issue": ["Restarts on its own"] * 4, "top_detected": ["Restarts on its own"] * 4,
               "summary": ["All 4", "A cluster of 2", "A cluster of 1", "A cluster of 1"]}
    return pl.DataFrame({
        "cluster_key": ["root", "h0", "h1", "f0"], "parent_key": [None, "root", "root", "h0"], "level": [0, 1, 1, 2],
        "headline": [False, True, True, False], "label": [None, 0, 1, None],
        "name": ["All", "Cluster 0", "Cluster 1", "Cluster 0.1"], "size": [4, 2, 1, 1],
        "x": [8.0, 1.25, 30.0, -10.0], "y": [0.0, -1.25, 2.0, 5.0],
        "member_keys": [["CV-00004"], ["CV-00002"], ["CV-00003"], ["CV-00001"]], **summary,
    }, schema={**TREE_SCHEMA, **SUMMARY_SCHEMA})


def replay() -> pl.DataFrame:
    """CV-00003 (test) replayed in three steps, CV-00004 (holdout) in one."""
    return pl.DataFrame({
        "conversation_id": ["CV-00003", "CV-00003", "CV-00003", "CV-00004"], "split": ["test", "test", "test", "holdout"],
        "step": [1, 2, 3, 1], "action_id": ["look_up_device", "firmware_update", "confirm_resolved", "hand_off"],
        "reaction": ["neutral", "helped", "helped", "neutral"], "outcome": ["resolved"] * 3 + ["handed_off"],
        "defeat": [False, False, False, False], "quality": [91.0, 91.0, 91.0, 70.0],
    })


def graph() -> GraphFrames:
    turns = [("CV-00001-01", "CV-00001", 1, "article_restart"), ("CV-00001-02", "CV-00001", 2, "factory_reset"),
             ("CV-00002-01", "CV-00002", 1, "confirm_resolved"), ("CV-00003-02", "CV-00003", 2, "hand_off"),
             ("CV-00003-01", "CV-00003", 1, "ask_clarifying"), ("CV-00004-01", "CV-00004", 1, "hand_off")]
    names = {"article_restart": "Offer the restart article", "factory_reset": "Walk through a factory reset",
             "confirm_resolved": "Confirm resolved", "hand_off": "Hand off to a person",
             "ask_clarifying": "Ask a clarifying question"}
    return GraphFrames(
        nodes={"Conversation": pl.DataFrame({"conversation_id": CONVS}),
               "Turn": pl.DataFrame({"turn_id": [t[0] for t in turns], "index": [t[2] for t in turns]}),
               "Action": pl.DataFrame({"action_id": list(names), "name": list(names.values())})},
        rels={"HAS_TURN": pl.DataFrame({"start": [t[1] for t in turns], "end": [t[0] for t in turns]}),
              "TOOK": pl.DataFrame({"start": [t[0] for t in turns], "end": [t[3] for t in turns]})})


def recommendations(run: NextActionRun) -> pl.DataFrame:
    pairs = [("CV-00003-01", "firmware_update", 0.9, 1), ("CV-00003-01", "power_check", 0.5, 2)]
    return pl.DataFrame({
        "next_action_rec_key": [relationship_key(run.id, t, a) for t, a, _, _ in pairs],
        "turn_id": [p[0] for p in pairs], "action_id": [p[1] for p in pairs], "next_action_score": [p[2] for p in pairs],
        "next_action_rank": [p[3] for p in pairs], "next_action_model_hash": ["abc", "abc"],
    })


def stage_all(run: NextActionRun) -> dict[str, int]:
    run.paths.artifacts.mkdir(parents=True, exist_ok=True)
    points().write_parquet(run.paths.artifacts / POINTS_FILE)
    tree().write_parquet(run.paths.artifacts / TREE_FILE)
    replay().write_parquet(run.paths.artifacts / tables.REPLAY_FILE)
    out = {**tables.stage_map(run), **tables.stage_replay(run), **tables.stage_paths(run, graph())}
    out["recommendation"] = tables.stage_recommendations(run, recommendations(run))
    return out


def snapshot(run: NextActionRun) -> tuple:
    c = run.push_store()
    nodes = sorted(map(str, rows(c, "MATCH (n) RETURN labels(n)[0] AS l, properties(n) AS p")))
    rels = sorted(map(str, rows(c, "MATCH (a)-[r]->(b) RETURN type(r) AS t, properties(r) AS p, "
                                   "properties(a) AS a, properties(b) AS b")))
    return nodes, rels


# ---- the tables ----------------------------------------------------------------------------------------------------
def test_the_map_tables_come_from_the_frozen_columns():
    t = tables.map_tables(points(), tree())
    conv = t["conversation_map"]
    assert conv.columns == ["conversation_id", "map_x", "map_y", "map_cluster", "map_cluster_key", "map_leaf_key",
                            "map_cluster_prob"]
    assert conv.row(0, named=True) == {"conversation_id": "CV-00001", "map_x": -10.0, "map_y": 5.0, "map_cluster": 0,
                                       "map_cluster_key": "h0", "map_leaf_key": "f0", "map_cluster_prob": 0.9}
    cluster = t["cluster"]
    assert set(cluster["member_label"]) == {"Conversation"} and cluster["map_x"].to_list() == [8.0, 1.25, 30.0, -10.0]
    assert cluster["name"].to_list() == ["All", "Cluster 0", "Cluster 1", "Cluster 0.1"]
    assert "member_keys" not in cluster.columns and "parent_key" not in cluster.columns
    assert t["cluster_split"].rows() == [("root", "h0"), ("root", "h1"), ("h0", "f0")]  # parent to child
    members = t["cluster_member"]
    assert sorted(members["conversation_id"]) == CONVS  # each conversation exactly once
    assert dict(members.select("conversation_id", "cluster_key").iter_rows()) == {
        "CV-00001": "f0", "CV-00002": "h0", "CV-00003": "h1", "CV-00004": "root"}


def test_the_replay_tables_mirror_the_logged_path(run):
    t = tables.replay_tables(run.id, replay())
    key = {(c, i): sha1_hex(f"{run.id}|{c}|{i}") for c, i in replay().select("conversation_id", "step").iter_rows()}
    assert t["replay_step"]["step_key"].to_list() == list(key.values())
    assert t["replay_step"].columns == ["step_key", "index", "reaction"]
    assert t["replay_has_step"].rows() == [(c, k) for (c, _), k in key.items()]  # to every step, as HAS_TURN
    assert t["replay_next"].rows() == [(key["CV-00003", 1], key["CV-00003", 2]), (key["CV-00003", 2], key["CV-00003", 3])]
    assert t["replay_chose"].rows() == [(key["CV-00003", 1], "look_up_device"), (key["CV-00003", 2], "firmware_update"),
                                        (key["CV-00003", 3], "confirm_resolved"), (key["CV-00004", 1], "hand_off")]


def test_the_path_table_has_every_logged_path_and_a_replay_path_only_where_one_exists():
    df = tables.path_table(graph(), replay()).sort("conversation_id")
    assert df["next_action_logged_path"].to_list() == [
        "Offer the restart article > Walk through a factory reset", "Confirm resolved",
        "Ask a clarifying question > Hand off to a person", "Hand off to a person"]
    assert df["next_action_replay_path"].to_list() == [
        None, None, "Look up the device > Advise a firmware update > Confirm resolved", "Hand off to a person"]
    assert df["next_action_replay_outcome"].to_list() == [None, None, "resolved", "handed_off"]
    without = tables.path_table(graph())
    assert without.columns == ["conversation_id", "next_action_logged_path"]  # no answer key: no replay at all
    vectors = pl.DataFrame({"conversation_id": CONVS, "vector": [[0.1, 0.2]] * 4})
    assert tables.path_table(graph(), None, vectors)["next_action_embedding"].to_list()[0] == [0.1, 0.2]


# ---- staging -------------------------------------------------------------------------------------------------------
def test_every_kind_lands_in_the_push_store_with_its_stamps(run):
    staged = stage_all(run)
    assert staged == {"conversation_map": 4, "cluster": 4, "cluster_split": 3, "cluster_member": 4, "replay_step": 4,
                      "replay_has_step": 4, "replay_next": 2, "replay_chose": 4, "conversation_next_action": 4,
                      "recommendation": 2}
    c = run.push_store()
    conv = rows(c, "MATCH (n:Conversation {conversation_id: 'CV-00003'}) RETURN properties(n) AS p")[0]["p"]
    assert conv["map_x"] == 30.0 and conv["map_run_id"] == run.id and conv["map_at"].endswith("Z")
    assert conv["next_action_replay_outcome"] == "resolved" and conv["next_action_run_id"] == run.id
    assert "next_action_replay_path" not in rows(c, "MATCH (n:Conversation {conversation_id: 'CV-00001'}) "
                                                    "RETURN properties(n) AS p")[0]["p"]
    assert "map_cluster_key" not in rows(c, "MATCH (n:Conversation {conversation_id: 'CV-00004'}) "
                                            "RETURN properties(n) AS p")[0]["p"]  # noise: no headline cluster
    root = rows(c, "MATCH (k:MapCluster {cluster_key: 'root'}) RETURN properties(k) AS p")[0]["p"]
    assert root["level"] == 0 and root["member_label"] == "Conversation" and root["run_id"] == run.id
    assert "label" not in root and root["map_x"] == 8.0 and root["name"] == "All"
    assert rows(c, "MATCH (k:MapCluster) RETURN k.name AS n ORDER BY n") == [
        {"n": "All"}, {"n": "Cluster 0"}, {"n": "Cluster 0.1"}, {"n": "Cluster 1"}]
    assert rows(c, "MATCH (c:Conversation) OPTIONAL MATCH (k:MapCluster)-[:HAS_MEMBER]->(c) "
                   "WITH c, count(k) AS n RETURN collect(DISTINCT n) AS n")[0]["n"] == [1]
    chain = rows(c, "MATCH (c:Conversation {conversation_id: 'CV-00003'})-[:HAS_REPLAY_STEP]->(s:ReplayStep) "
                    "WHERE NOT ()-[:REPLAY_NEXT]->(s) MATCH p = (s)-[:REPLAY_NEXT*0..]->(e) WHERE NOT (e)-[:REPLAY_NEXT]->() "
                    "UNWIND nodes(p) AS x MATCH (x)-[:REPLAY_CHOSE]->(a:Action) RETURN x.index AS i, a.action_id AS a")
    assert [(r["i"], r["a"]) for r in chain] == [(1, "look_up_device"), (2, "firmware_update"), (3, "confirm_resolved")]
    assert staged_counts(run, next_action_spec(run)) == staged
    assert run.manifest.step("stage").status.value == "done"


def test_staging_twice_changes_nothing(run):
    stage_all(run)
    before, files = snapshot(run), sorted(p.name for p in run.paths.staged.iterdir())
    stage_all(run)
    assert snapshot(run) == before
    assert sorted(p.name for p in run.paths.staged.iterdir()) == files


def test_without_a_replay_nothing_of_a_replay_is_staged(run):
    run.paths.artifacts.mkdir(parents=True, exist_ok=True)
    assert tables.stage_replay(run) == {}
    with pytest.raises(FileNotFoundError, match="map the run first"):
        tables.stage_map(run)


def test_a_bad_table_is_refused_with_every_error_and_nothing_is_written(run):
    conv = tables.map_tables(points(), tree())["conversation_map"]
    stray = conv.with_columns(pl.col("map_x").alias("outcome"), pl.lit("x").alias("map_colour"))
    with pytest.raises(StagedError) as e:
        tables.stage_tables(run, {"conversation_map": stray})
    assert "'outcome' does not start with 'map_'" in str(e.value) and "'map_colour' is not a" in str(e.value)
    with pytest.raises(StagedError, match="'map_y' has NaN"):
        tables.stage_tables(run, {"conversation_map": conv.with_columns(pl.Series("map_y", [1.0, float("nan"), 2.0, 3.0]))})
    wrong_key = recommendations(run).with_columns(pl.Series("next_action_rec_key", ["x", "y"]))
    with pytest.raises(StagedError, match="sha1"):
        tables.stage_recommendations(run, wrong_key)
    with pytest.raises(StagedError, match="not staged"):  # a link to a MapCluster that is not staged
        tables.stage_tables(run, {"cluster_member": tables.map_tables(points(), tree())["cluster_member"]})
    assert not run.paths.push_store.exists() or rows(run.push_store(), "MATCH (n) RETURN count(n) AS n")[0]["n"] == 0
    assert not list(run.paths.staged.glob("*.parquet"))
