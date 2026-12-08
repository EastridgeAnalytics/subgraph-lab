"""The Next action screen's routes (page 09, "Routes and tools"): the shapes of `app/src/api/types.ts`, field for field,
served from a real run's stores and artifacts. A run with the answer key has a replay for every test and holdout
conversation and none for training; a run without one has none at all; a run not mapped answers 409, an unknown
conversation 404, a split other than test or holdout 422."""
from __future__ import annotations

import re
from pathlib import Path

import polars as pl
import pytest

pytest.importorskip("torch_geometric")

from fastapi.testclient import TestClient  # noqa: E402

from lab.api.app import create_app  # noqa: E402
from lab.api.ops import LabState  # noqa: E402
from lab.api.worker import Worker  # noqa: E402
from lab.packs.next_action.contracts import api as contracts  # noqa: E402
from lab.packs.next_action.contracts.manifest import NextActionRunSpec  # noqa: E402
from lab.packs.next_action.run import NextActionRun  # noqa: E402
from lab.packs.next_action.sim.writer import generate  # noqa: E402
from lab.settings import reload_settings  # noqa: E402

LOCAL = "http://127.0.0.1"
TYPES = Path(__file__).resolve().parents[2] / "app" / "src" / "api" / "types.ts"
SCREEN_MODELS = ("NextActionRunSummary", "NextActionRunsList", "NextActionReview", "NaMapPoint", "NaMapPoints",
                 "NaTreeNode", "NaMapTree", "NaConversationRow", "NaConversations", "NaDevice", "NaRecommendation",
                 "NaLoggedTurn", "NaReplayStep", "NaReplay", "NaConversationDetail")


def ts_fields(name: str) -> list[str]:
    """The field names of one `export interface` in types.ts, comments left out."""
    text = TYPES.read_text(encoding="utf-8")
    body = re.search(rf"export interface {name} \{{([^}}]*)\}}", text)  # no interface here nests braces
    assert body, name
    clean = re.sub(r"/\*\*.*?\*/", "", body.group(1), flags=re.S)
    return re.findall(r"(\w+)\??:", clean)


def fake_review(run):
    """The review needs the master graph; here it only records its step, as the real one does."""
    run.manifest.start("review")
    run.manifest.finish("review", {"entities": 1}, note="test: no master graph")
    run.save()


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    """A lab with both examples on, and two pack runs on the small frames: one with the answer key (a replay), one
    from the same frames that never ran past its pull (no map, no evaluation, so no replay)."""
    from lab.packs.next_action import pipeline
    from lab.packs.next_action.graphdata.store import build_store

    root = tmp_path_factory.mktemp("next-action-screen")
    frames = root / "frames"
    generate(frames, "small")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("LAB_DATA_DIR", str(root / "data"))
        mp.setenv("LAB_PACKS", "fraud,next_action")
        mp.setenv("LAB_NEXT_ACTION_EPOCHS", "2")
        mp.setattr("lab.packs.next_action.writeback.review.preview", fake_review)
        reload_settings()
        with_key = pipeline.run_all(NextActionRun.create(NextActionRunSpec(source="frames", frames_dir=str(frames))))
        bare = NextActionRun.create(NextActionRunSpec(source="frames", frames_dir=str(frames)))
        build_store(frames, bare.paths.store)
        bare.manifest.start("pull")
        bare.manifest.finish("pull", {"nodes": 1})
        bare.save()
        client = TestClient(create_app(state=LabState(worker=Worker()), supervise=False), base_url=LOCAL)
        yield {"client": client, "run": NextActionRun(with_key.id), "bare": NextActionRun(bare.id)}
    reload_settings()


def test_every_screen_shape_has_the_types_ts_fields_in_order():
    for name in SCREEN_MODELS:
        assert list(getattr(contracts, name).model_fields) == ts_fields(name), name


def test_the_screen_routes_are_on_the_pack_route_list_and_have_no_tool():
    paths = {p for _, p, _, _ in contracts.NEXT_ACTION_ROUTES}
    assert {"/api/next-action/runs/{run_id}/map/points", "/api/next-action/runs/{run_id}/map/tree",
            "/api/next-action/runs/{run_id}/conversations",
            "/api/next-action/runs/{run_id}/conversations/{conversation_id}"} <= paths
    assert ("GET", "/api/next-action/runs", None, "NextActionRunsList") in contracts.NEXT_ACTION_ROUTES
    assert len(contracts.NEXT_ACTION_TOOLS) == 6


def test_the_runs_list_answers_200_newest_first(served):
    r = served["client"].get("/api/next-action/runs")
    assert r.status_code == 200
    runs = r.json()["runs"]
    assert [x["run_id"] for x in runs] == sorted((served["run"].id, served["bare"].id), reverse=True)
    full = next(x for x in runs if x["run_id"] == served["run"].id)
    assert full["status"] == "done" and full["steps_done"] == full["steps_total"] == 7 and full["finished_at"]


def test_the_map_points_and_the_tree_come_from_the_runs_map(served):
    from lab.mapping.pipeline import POINTS_FILE, TREE_FILE

    c, run = served["client"], served["run"]
    points = c.get(f"/api/next-action/runs/{run.id}/map/points").json()["points"]
    tree = c.get(f"/api/next-action/runs/{run.id}/map/tree").json()["nodes"]
    file_points = pl.read_parquet(run.paths.artifacts / POINTS_FILE)
    file_tree = pl.read_parquet(run.paths.artifacts / TREE_FILE)
    assert len(points) == file_points.height == 120 and [n["cluster_key"] for n in tree] == file_tree["cluster_key"].to_list()
    assert [n["level"] for n in tree].count(0) == 1
    finer = {n["cluster_key"] for n in tree if n["level"] == 2}
    heads = {n["cluster_key"]: n["label"] for n in tree if n["level"] == 1}
    for p in points:
        assert p["fine_cluster_key"] is None or p["fine_cluster_key"] in finer
        assert (p["cluster"] == -1) == (p["cluster_key"] is None)
        assert p["cluster_key"] is None or heads[p["cluster_key"]] == p["cluster"]
        assert p["split"] in ("train", "test", "holdout") and 0 <= p["quality"] <= 100 and p["issue"]
    assert {n["level"] for n in tree} <= {0, 1, 2} and all(n["summary"] for n in tree)
    assert [n["name"] for n in tree] == file_tree["name"].to_list() and tree[0]["name"] == "All"
    assert all(n["name"] == f"Cluster {n['label']}" for n in tree if n["level"] == 1)
    names = {n["cluster_key"]: n["name"] for n in tree}
    for n in (n for n in tree if n["level"] == 2):
        stem = "Noise cluster " if names[n["parent_key"]] == "All" else names[n["parent_key"]] + "."
        assert n["name"].startswith(stem) and n["name"][len(stem):].isdigit()


def test_the_conversations_of_a_split_carry_their_replay(served):
    c, run = served["client"], served["run"]
    replay = pl.read_parquet(run.paths.artifacts / "replay.parquet")
    for split in ("test", "holdout"):
        rows = c.get(f"/api/next-action/runs/{run.id}/conversations?split={split}").json()["conversations"]
        want = sorted(set(replay.filter(pl.col("split") == split)["conversation_id"]))
        assert [r["conversation_id"] for r in rows] == want
        assert all(r["replay_outcome"] is not None and r["replay_defeat"] is not None for r in rows)
    assert c.get(f"/api/next-action/runs/{run.id}/conversations?split=train").status_code == 422


def test_one_conversation_has_its_logged_turns_its_top_three_and_its_replay(served):
    c, run = served["client"], served["run"]
    replay = pl.read_parquet(run.paths.artifacts / "replay.parquet")
    cid = sorted(set(replay.filter(pl.col("split") == "holdout")["conversation_id"]))[0]
    d = c.get(f"/api/next-action/runs/{run.id}/conversations/{cid}").json()
    assert d["split"] == "holdout" and d["device"] and d["issue_reported"] and d["issue_detected"]
    assert [t["index"] for t in d["logged"]] == list(range(1, len(d["logged"]) + 1))
    assert all(1 <= len(t["recommendations"]) <= 3 for t in d["logged"])
    assert all([r["rank"] for r in t["recommendations"]] == list(range(1, len(t["recommendations"]) + 1))
               for t in d["logged"])
    assert d["logged_path"] == " > ".join(t["action_name"] for t in d["logged"])
    mine = replay.filter(pl.col("conversation_id") == cid).sort("step")
    assert [s["action_id"] for s in d["replay"]["steps"]] == mine["action_id"].to_list()
    assert d["replay"]["outcome"] == mine["outcome"][0] and d["replay_path"].count(" > ") == mine.height - 1
    train = next(p["conversation_id"] for p in c.get(f"/api/next-action/runs/{run.id}/map/points").json()["points"]
                 if p["split"] == "train")
    t = c.get(f"/api/next-action/runs/{run.id}/conversations/{train}").json()
    assert t["replay"] is None and t["replay_path"] is None and all(not x["recommendations"] for x in t["logged"])
    assert c.get(f"/api/next-action/runs/{run.id}/conversations/CV-99999").status_code == 404


def test_a_run_without_the_answer_key_has_no_replay_and_a_run_not_mapped_answers_409(served):
    c, bare = served["client"], served["bare"]
    rows = c.get(f"/api/next-action/runs/{bare.id}/conversations?split=test").json()["conversations"]
    assert rows and all(r["replay_outcome"] is None and r["cluster"] == -1 for r in rows)
    d = c.get(f"/api/next-action/runs/{bare.id}/conversations/{rows[0]['conversation_id']}").json()
    assert d["replay"] is None and d["replay_path"] is None and d["logged"]
    r = c.get(f"/api/next-action/runs/{bare.id}/map/points")
    assert r.status_code == 409 and "no map yet" in r.json()["detail"]
    assert c.get(f"/api/next-action/runs/{bare.id}/map/tree").status_code == 409
