"""The recommender, part C (page 09, "Learning the next best action"): decision points rebuild the simulator's views; the
training graph and the training decision points hold no test or holdout conversation; the learned policy picks only
allowed actions; the checkpoint saves and loads to the same scores; replay pairs; evaluation runs end to end; the
staged recommendations are valid and hold no training turn; `recommend` answers a live view and a logged step."""
from __future__ import annotations

import time
from pathlib import Path

import polars as pl
import pytest

pytest.importorskip("torch_geometric")

from lab.common.store import open_store  # noqa: E402
from lab.packs.next_action.contracts.api import NextActionRecommendIn  # noqa: E402
from lab.packs.next_action.contracts.graph import ACTION_IDS, CONVERSATION, TURN  # noqa: E402
from lab.packs.next_action.contracts.manifest import NextActionRunSpec  # noqa: E402
from lab.packs.next_action.contracts.sim import AgentView, Policy  # noqa: E402
from lab.packs.next_action.graphdata.frames import GraphFrames, read_graph  # noqa: E402
from lab.packs.next_action.graphdata.store import build_store  # noqa: E402
from lab.packs.next_action.model import checkpoint  # noqa: E402
from lab.packs.next_action.model.baseline import LookupPolicy  # noqa: E402
from lab.packs.next_action.model.dataset import decision_points, encode, view_at  # noqa: E402
from lab.packs.next_action.model.evaluate import load_evaluation, table  # noqa: E402
from lab.packs.next_action.model.recommend import LearnedPolicy, load_policy, recommend, recommendation_frame  # noqa: E402
from lab.packs.next_action.model.replay import paired  # noqa: E402
from lab.packs.next_action.model.train import training_graph  # noqa: E402
from lab.packs.next_action.run import NextActionRun  # noqa: E402
from lab.packs.next_action.sim.policies import LoggedPolicy  # noqa: E402
from lab.packs.next_action.sim.simulator import replay  # noqa: E402
from lab.packs.next_action.sim.writer import generate, read_frames, scenarios_from_frames  # noqa: E402
from lab.settings import get_settings  # noqa: E402

FORBIDDEN = ("outcome", "defeat", "quality", "csat", "handoff_required", "repeat_contact_7d", "turns",
             "clarifying_questions", "repeated_actions", "ended_at")


@pytest.fixture(scope="module")
def frames_dir(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("next-action-model") / "frames"
    generate(out, "small")
    return out


@pytest.fixture(scope="module")
def graph(frames_dir, tmp_path_factory) -> GraphFrames:
    store = tmp_path_factory.mktemp("next-action-model-store") / "store"
    build_store(frames_dir, store)
    conn = open_store(store, read_only=True)
    try:
        return read_graph(conn)
    finally:
        conn.close()


@pytest.fixture(scope="module")
def trained(frames_dir, tmp_path_factory):
    """A run on the small frames, trained 2 epochs and evaluated: the end-to-end path, timed."""
    from lab.packs.next_action.model.evaluate import evaluate
    from lab.packs.next_action.model.train import train

    data = tmp_path_factory.mktemp("next-action-model-data")
    run = NextActionRun.create(NextActionRunSpec(source="frames", frames_dir=str(frames_dir), map=False), data_dir=data)
    t0 = time.perf_counter()
    build_store(frames_dir, run.paths.store)
    result = train(run, epochs=2)
    flat = evaluate(run)
    seconds = time.perf_counter() - t0
    run.close()
    return {"run": NextActionRun(run.id, data), "data": data, "result": result, "flat": flat, "seconds": seconds}


def held_out(graph: GraphFrames) -> set[str]:
    conv = graph.nodes[CONVERSATION]
    return set(conv.filter(pl.col("split") != "train")["conversation_id"])


# ---- decision points --------------------------------------------------------------------------------------------
def test_decision_points_are_the_views_the_simulator_showed(frames_dir, graph):
    frames, _ = read_frames(frames_dir)
    seen: dict[tuple[str, int], AgentView] = {}
    logged = LoggedPolicy(get_settings().next_action_exploration)

    class Spy:
        name = "logged"

        def decide(self, view):
            seen[(view.conversation_id, view.step)] = view
            return logged.decide(view)

        def choose(self, view):
            return self.decide(view).action_id

    replay(scenarios_from_frames(frames), Spy(), max_turns=get_settings().next_action_max_turns)
    rebuilt = 0
    for split in ("train", "test", "holdout"):
        points = decision_points(graph, split)
        assert set(points.frame["split"]) == {split}
        for (cid, step, action), view in zip(points.frame.select("conversation_id", "step", "action_id").iter_rows(),
                                             points.views, strict=True):
            assert view == seen[(cid, step)], (cid, step)
            assert action in view.allowed
            rebuilt += 1
    assert rebuilt == len(seen) == frames["turns"].height
    assert view_at(graph, "CV-00001", 0) == seen[("CV-00001", 0)]
    with pytest.raises(ValueError):
        view_at(graph, "CV-00001", 99)


def test_the_return_is_quality_discounted_and_reaches_no_answer_key(graph):
    points = decision_points(graph, "train")
    f = points.frame
    assert f["reward"].min() >= 0 and f["reward"].max() <= 1
    last = f.group_by("conversation_id").agg(pl.col("reward").last(), pl.col("step").max())
    q = dict(graph.nodes[CONVERSATION].select("conversation_id", "quality").iter_rows())
    assert all(abs(r - q[c] / 100) < 1e-9 for c, r, _ in last.iter_rows())
    assert not set(f.columns) & {"true_cause", "pattern", "best_path", "quality_oracle", "patience"}


# ---- no leakage --------------------------------------------------------------------------------------------------
def test_no_training_input_comes_from_a_held_out_conversation(graph):
    held = held_out(graph)
    points = decision_points(graph, "train")
    assert not held & set(points.frame["conversation_id"])
    tg = training_graph(graph)
    assert not held & set(tg.keys[CONVERSATION]) and not held & set(tg.conversations)
    turns_of_held = set(graph.rels["HAS_TURN"].filter(pl.col("start").is_in(list(held)))["end"])
    assert turns_of_held and not turns_of_held & set(tg.keys[TURN])
    assert tg.data[CONVERSATION].x.shape[1] == 1  # a conversation's own node says nothing about how it ended


def test_the_held_out_conversations_cannot_change_the_training_inputs(graph):
    """Rewrite every held-out conversation's outcome, scores and split label and drop its turns: the training graph and
    the training decision points stay exactly the same."""
    import torch

    held = list(held_out(graph))
    nodes = dict(graph.nodes)
    conv = nodes[CONVERSATION]
    is_held = pl.col("conversation_id").is_in(held)
    nodes[CONVERSATION] = conv.with_columns(
        pl.when(is_held).then(pl.lit("asked_for_person")).otherwise(pl.col("outcome")).alias("outcome"),
        pl.when(is_held).then(pl.lit(0.0)).otherwise(pl.col("quality")).alias("quality"),
        pl.when(is_held).then(pl.lit(True)).otherwise(pl.col("defeat")).alias("defeat"),
        pl.when(is_held).then(pl.lit("holdout")).otherwise(pl.col("split")).alias("split"))
    gone = set(graph.rels["HAS_TURN"].filter(pl.col("start").is_in(held))["end"])
    nodes[TURN] = nodes[TURN].filter(~pl.col("turn_id").is_in(list(gone)))
    rels = {k: v.filter(~pl.col("start").is_in(list(gone)) & ~pl.col("end").is_in(list(gone)))
            for k, v in graph.rels.items()}
    other = GraphFrames(nodes=nodes, rels=rels)
    a, b = training_graph(graph), training_graph(other)
    assert a.keys == b.keys
    for t in a.data.node_types:
        assert torch.equal(a.data[t].x, b.data[t].x), t
    for e in a.data.edge_types:
        assert torch.equal(a.data[e].edge_index, b.data[e].edge_index), e
    pa, pb = decision_points(graph, "train"), decision_points(other, "train")
    assert pa.frame.equals(pb.frame) and pa.views == pb.views


def test_the_model_reads_only_the_view(trained):
    """A view's numbers come from `AgentView` fields and the vocabulary of shared nodes; the saved vocabulary holds no
    conversation, turn or outcome."""
    policy = load_policy(trained["run"].paths.artifacts)
    vocab = policy.meta["vocab"]
    assert set(vocab["keys"]) == {"Customer", "Asset", "Product", "Firmware", "Issue", "Action"}
    blob = str(policy.meta)
    assert "CV-" not in blob and not any(f'"{w}"' in blob for w in ("true_cause", "pattern", "best_path"))


# ---- policies ----------------------------------------------------------------------------------------------------
def test_the_learned_and_lookup_policies_choose_only_allowed_actions(trained, graph):
    run = trained["run"]
    learned = load_policy(run.paths.artifacts)
    lookup = LookupPolicy.fit(decision_points(graph, "train"))
    assert isinstance(learned, Policy) and isinstance(lookup, Policy)
    for split in ("test", "holdout"):
        for view in decision_points(graph, split).views:
            assert set(learned.scores(view)) == set(view.allowed)
            assert learned.choose(view) in view.allowed and lookup.choose(view) in view.allowed
    frames, _ = read_frames(Path(run.spec.frames_dir))
    replay(scenarios_from_frames(frames), learned, max_turns=12)  # the simulator refuses a masked action


def test_the_checkpoint_saves_and_loads_to_the_same_scores(trained, graph, tmp_path):
    run = trained["run"]
    model, meta = checkpoint.load(run.paths.artifacts)
    assert meta["model_hash"] == trained["result"].model_hash == run.manifest.model_hash
    views = decision_points(graph, "test").views
    before = LearnedPolicy(model, meta).score_all(views)
    again = checkpoint.save(model, tmp_path, {k: v for k, v in meta.items() if k != "model_hash"})
    assert again == meta["model_hash"]
    model2, meta2 = checkpoint.load(tmp_path)
    assert LearnedPolicy(model2, meta2).score_all(views) == before
    blob = torch_load(tmp_path / checkpoint.MODEL_FILE)
    blob["state_dict"]["q.2.bias"] += 1.0
    torch_save(blob, tmp_path / checkpoint.MODEL_FILE)
    with pytest.raises(ValueError, match="does not hash"):
        checkpoint.load(tmp_path)


def test_the_encoder_is_the_cores_and_a_file_saved_before_the_move_still_loads(trained, graph, tmp_path):
    """The node vectors come from `lab.gnn.encoder.HeteroEncoder`, so the encoder's weights are named `encoder.*`. A file
    written before the move named them `inp.*`, `ids.*` and `convs.*`; it loads to the same scores."""
    from lab.gnn import checkpoint as core
    from lab.gnn.encoder import HeteroEncoder

    run = trained["run"]
    model, meta = checkpoint.load(run.paths.artifacts)
    assert isinstance(model.encoder, HeteroEncoder) and set(model.encoder.ids) == {"Product", "Firmware", "Issue", "Action",
                                                                                 "Article"}
    names = list(model.state_dict())
    assert any(n.startswith("encoder.convs.") for n in names) and not any(n.startswith(("inp.", "ids.", "convs.")) for n in names)
    old = {k.removeprefix("encoder."): v for k, v in model.state_dict().items()}
    folder = tmp_path / "before-the-move"
    folder.mkdir()
    old_hash = core.weights_hash(old)
    torch_save({"state_dict": old, "meta": {**meta, "model_hash": old_hash}}, folder / checkpoint.MODEL_FILE)
    again, again_meta = checkpoint.load(folder)
    views = decision_points(graph, "test").views
    assert LearnedPolicy(again, again_meta).score_all(views) == LearnedPolicy(model, meta).score_all(views)
    assert old_hash != meta["model_hash"]  # the same weights under other names hash differently


def torch_load(path):
    import torch

    return torch.load(path, weights_only=False)


def torch_save(obj, path):
    import torch

    torch.save(obj, path)


def test_paired_replay_of_a_policy_against_itself_differs_nowhere(frames_dir):
    frames, _ = read_frames(frames_dir)
    scenarios = scenarios_from_frames(frames)[:60]
    df = paired(scenarios, LoggedPolicy(0.12), LoggedPolicy(0.12), max_turns=12)
    assert df.height == 60
    assert df["diff_quality"].abs().max() == 0 and df["diff_defeat"].abs().max() == 0 and df["diff_turns"].abs().max() == 0


def test_same_seed_same_checkpoint(frames_dir, tmp_path):
    from lab.packs.next_action.model.train import train

    hashes = []
    for i in range(2):
        run = NextActionRun.create(NextActionRunSpec(source="frames", frames_dir=str(frames_dir), map=False), data_dir=tmp_path / str(i))
        build_store(frames_dir, run.paths.store)
        hashes.append(train(run, epochs=2, mlp=False).model_hash)
        run.close()
    assert hashes[0] == hashes[1]


# ---- evaluation --------------------------------------------------------------------------------------------------
def test_evaluation_runs_end_to_end_on_small_in_under_a_minute(trained):
    flat, run = trained["flat"], trained["run"]
    assert trained["seconds"] < 60, f"train (2 epochs) and evaluate took {trained['seconds']:.1f} s"
    ev = load_evaluation(run)
    assert ev["run_id"] == run.id and ev["model_hash"] == run.manifest.model_hash
    for split in ("test", "holdout"):
        for name in ("logged", "lookup", "mlp", "learned", "oracle"):
            for k in ("resolved_rate", "defeat_rate", "abandoned_rate", "mean_turns", "mean_quality",
                      "best_path_agreement", "right_first_action", "mean_quality_oracle"):
                assert f"{split}.{name}.{k}" in flat
        assert ev["metrics"][split]["oracle"]["defeat_rate"] == 0
        assert ev["metrics"][split]["oracle"]["best_path_agreement"] == 1.0
        pc = ev["paired"][split]["learned_vs_logged"]
        assert sum(pc.values()) == ev["sizes"][split]
    assert ev["paired"]["test"]["oracle_vs_logged"]["worse"] == 0
    assert "test.learned_vs_logged.defeat_rate_diff_lo" in flat and "test.ips.learned.ips" in flat
    assert len(ev["holdout_walkthrough"]) == ev["sizes"]["holdout"] and "walk-through" in ev["holdout_note"]
    assert run.manifest.evaluation == flat
    assert "learned" in table(ev) and "walk-through" in table(ev)


def test_the_replay_file_is_the_learned_policys_path_on_test_and_holdout(trained, graph, frames_dir):
    """`artifacts/replay.parquet`: the frozen columns, one row per replayed step of the learned policy, steps 1..n with
    no gap for every test and holdout conversation and none for training, each step's reaction as the simulator gave it."""
    from lab.packs.next_action.model.evaluate import REPLAY_FILE

    run = trained["run"]
    steps = pl.read_parquet(run.paths.artifacts / REPLAY_FILE)
    assert steps.columns == ["conversation_id", "split", "step", "action_id", "reaction", "outcome", "defeat", "quality"]
    assert dict(steps.schema) == {"conversation_id": pl.String, "split": pl.String, "step": pl.Int64,
                                  "action_id": pl.String, "reaction": pl.String, "outcome": pl.String,
                                  "defeat": pl.Boolean, "quality": pl.Float64}
    split_of = dict(graph.nodes[CONVERSATION].select("conversation_id", "split").iter_rows())
    assert set(steps["conversation_id"]) == held_out(graph)
    assert all(split_of[c] == s for c, s in steps.select("conversation_id", "split").iter_rows())
    assert set(steps["reaction"]) <= {"helped", "neutral", "unhelpful"} and set(steps["action_id"]) <= set(ACTION_IDS)
    for (cid,), part in steps.group_by(["conversation_id"]):
        assert part["step"].sort().to_list() == list(range(1, part.height + 1)), cid
        assert part["outcome"].n_unique() == part["defeat"].n_unique() == part["quality"].n_unique() == 1
    ev = load_evaluation(run)
    for walk in ev["holdout_walkthrough"]:
        mine = steps.filter(pl.col("conversation_id") == walk["conversation_id"]).sort("step")
        assert mine["action_id"].to_list() == walk["learned"]["actions"]
        assert mine["outcome"][0] == walk["learned"]["outcome"] and mine["quality"][0] == walk["learned"]["quality"]
    frames, _ = read_frames(frames_dir)
    holdout = sorted(c for c, s in split_of.items() if s == "holdout")
    records = replay(scenarios_from_frames(frames, holdout), load_policy(run.paths.artifacts),
                     max_turns=get_settings().next_action_max_turns)
    for r in records:
        mine = steps.filter(pl.col("conversation_id") == r.conversation_id).sort("step")
        assert mine["reaction"].to_list() == [t.reaction for t in r.turns]
    assert run.manifest.step("evaluate").counts["replay_steps"] == steps.height


# ---- recommendations ---------------------------------------------------------------------------------------------
def test_the_staged_recommendations_are_valid_and_hold_no_training_turn(trained, graph):
    """Through the lab's write-back engine: every row lands in the run's push store as RECOMMENDED with
    its key and score, and staging again changes nothing."""
    from lab.common.store import rows
    from lab.packs.next_action.model import recommend as rec
    from lab.packs.next_action.writeback.spec import next_action_spec
    from lab.writeback.stage import checked, staged_counts

    run = trained["run"]
    df = recommendation_frame(run)
    assert checked(run, next_action_spec(run), "recommendation", df).height == df.height  # passes the spec
    k = get_settings().next_action_top_k
    train_turns = set(graph.rels["HAS_TURN"].filter(~pl.col("start").is_in(list(held_out(graph))))["end"])
    held_turns = {t for s in ("test", "holdout") for t in decision_points(graph, s).frame["turn_id"]}
    assert not set(df["turn_id"]) & train_turns
    assert set(df["turn_id"]) == held_turns
    assert df.group_by("turn_id").len()["len"].max() <= k and set(df["next_action_rank"]) <= set(range(1, k + 1))
    assert set(df["next_action_model_hash"]) == {run.manifest.model_hash}

    assert rec.stage_recommendations(run) == df.height
    run.reload()
    assert run.manifest.step("recommend").counts["recommendations"] == df.height
    try:
        landed = rows(run.push_store(), "MATCH (t:Turn)-[r:RECOMMENDED]->(a:Action) RETURN t.turn_id AS turn_id, "
                      "a.action_id AS action_id, r.next_action_rec_key AS next_action_rec_key, r.next_action_rank AS next_action_rank, "
                      "r.next_action_score AS next_action_score, r.next_action_run_id AS next_action_run_id, r.next_action_model_hash AS next_action_model_hash")
        counts = staged_counts(run, next_action_spec(run))
        assert counts["recommendation"] == df.height == len(landed)
        assert counts["replay_step"] == run.manifest.step("recommend").counts["replay_steps"] > 0  # the replay beside it
        assert {r["next_action_rec_key"] for r in landed} == set(df["next_action_rec_key"])
        assert {r["next_action_run_id"] for r in landed} == {run.id}
        assert {r["next_action_model_hash"] for r in landed} == {run.manifest.model_hash}
        assert not {r["turn_id"] for r in landed} & train_turns
        assert rec.stage_recommendations(run) == df.height  # staging again adds nothing
        assert staged_counts(run, next_action_spec(run))["recommendation"] == df.height
    finally:
        run.close()


def test_recommend_answers_a_live_view_and_a_logged_step(trained, graph):
    run = trained["run"]
    cid = sorted(held_out(graph))[0]
    logged = recommend(run, NextActionRecommendIn(run_id=run.id, conversation_id=cid, step=0))
    view = view_at(graph, cid, 0)
    assert logged.conversation_id == cid and logged.step == 0 and logged.allowed == view.allowed
    assert logged.logged_action == decision_points(graph, "test" if cid in set(
        decision_points(graph, "test").frame["conversation_id"]) else "holdout").frame.filter(
        (pl.col("conversation_id") == cid) & (pl.col("step") == 0))["action_id"][0]
    assert logged.model_hash == run.manifest.model_hash
    assert [r.rank for r in logged.recommendations] == list(range(1, len(logged.recommendations) + 1))
    assert all(r.action_id in view.allowed for r in logged.recommendations)
    scores = [r.score for r in logged.recommendations]
    assert scores == sorted(scores, reverse=True)

    live = AgentView(conversation_id="live-1", step=1, detected_issue="no_power", customer_id="CU-0001",
                     history=[{"action_id": "article_restart", "reaction": "unhelpful"}],
                     allowed=[a for a in ACTION_IDS if a not in ("confirm_resolved", "firmware_update",
                                                                  "start_replacement")])
    out = recommend(run, NextActionRecommendIn(run_id=run.id, view=live, k=12))
    assert out.conversation_id == "live-1" and out.logged_action is None
    assert {r.action_id for r in out.recommendations} == set(live.allowed)
    stranger = live.model_copy(update={"customer_id": "nobody", "detected_issue": "restarts"})
    assert recommend(run, NextActionRecommendIn(run_id=run.id, view=stranger)).recommendations
    with pytest.raises(ValueError):
        recommend(run, NextActionRecommendIn(run_id=run.id, conversation_id=cid, step=50))


def test_the_route_and_the_tool_answer_with_the_pack_on(trained, monkeypatch):
    import asyncio
    import socket
    import threading

    import uvicorn
    from fastapi.testclient import TestClient
    from mcp import Client

    from lab.api.app import create_app
    from lab.api.ops import LabState
    from lab.api.worker import Worker
    from lab.settings import reload_settings

    run = trained["run"]
    monkeypatch.setenv("LAB_DATA_DIR", str(trained["data"]))
    monkeypatch.setenv("LAB_PACKS", "fraud,next_action")
    reload_settings()
    try:
        cid = sorted(held_out_ids(run))[0]
        app = create_app(state=LabState(worker=Worker()), supervise=False)
        c = TestClient(app, base_url="http://127.0.0.1")
        r = c.post("/api/next-action/recommend", json={"run_id": run.id, "conversation_id": cid, "step": 0})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["model_hash"] == run.manifest.model_hash and body["recommendations"]
        newest = c.post("/api/next-action/recommend", json={"conversation_id": cid, "step": 0})  # the newest trained run
        assert newest.status_code == 200 and newest.json()["run_id"] == run.id
        bad = c.post("/api/next-action/recommend", json={"run_id": run.id, "conversation_id": cid, "step": 99})
        assert bad.status_code == 422

        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        end = time.monotonic() + 20
        while not server.started and time.monotonic() < end:
            time.sleep(0.05)
        try:
            async def go():
                async with Client(f"http://127.0.0.1:{port}/mcp") as client:
                    names = {t.name for t in (await client.list_tools()).tools}
                    res = await client.call_tool("next_action_recommend", {"run_id": run.id, "conversation_id": cid,
                                                                   "step": 0})
                    return names, res

            names, res = asyncio.run(go())
        finally:
            server.should_exit = True
            thread.join(15)
        assert "next_action_recommend" in names
        assert not res.is_error, res.content
        assert run.manifest.model_hash in " ".join(getattr(b, "text", "") for b in res.content)
    finally:
        monkeypatch.delenv("LAB_PACKS", raising=False)
        monkeypatch.delenv("LAB_DATA_DIR", raising=False)
        reload_settings()


def held_out_ids(run: NextActionRun) -> set[str]:
    conn = run.store(read_only=True)
    try:
        return held_out(read_graph(conn))
    finally:
        conn.close()


def test_a_masked_action_is_never_scored(trained):
    policy = load_policy(trained["run"].paths.artifacts)
    view = AgentView(conversation_id="x", step=1, detected_issue="setup_question", customer_id="CU-0002",
                     history=[{"action_id": "article_setup", "reaction": "helped"}],
                     allowed=["confirm_resolved", "hand_off"])
    assert set(policy.scores(view)) == {"confirm_resolved", "hand_off"}
    batch = encode([view], policy.vocab)
    assert batch.allowed.sum() == 2


@pytest.mark.slow
def test_default_training_is_deterministic_and_timed(tmp_path):
    """Two trainings at the default size and settings with the same seed: the same model hash. Prints the time."""
    from lab.packs.next_action.model.train import train

    frames = tmp_path / "frames"
    generate(frames, "default")
    hashes = []
    for i in range(2):
        run = NextActionRun.create(NextActionRunSpec(source="frames", frames_dir=str(frames), map=False), data_dir=tmp_path / str(i))
        build_store(frames, run.paths.store)
        r = train(run, mlp=False)
        print(f"default training: {r.epochs} epochs, {r.seconds:.1f} s, {r.seconds_per_epoch:.3f} s per epoch")
        hashes.append(r.model_hash)
        run.close()
    assert hashes[0] == hashes[1]
