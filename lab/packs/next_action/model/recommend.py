"""Recommendations (page 09, "Learning", step 8): the trained model as a `Policy`, as staged `RECOMMENDED` relationships,
and as the answer to `next_action_recommend`.

Page 09: "For a view, score every allowed action and return the top LAB_NEXT_ACTION_TOP_K, best first, with the model hash. For
the run's write-back, every decision point of the test and holdout conversations gets its top K as `RECOMMENDED` from
its Turn to the Action (the turn the logged agent took at that step), staged through the lab's write-back engine as the
`recommendation` kind. Training conversations get none: a recommendation where the model learned the answer says
nothing." The same step stages the evaluation's replayed paths (`artifacts/replay.parquet`), when the run has one, as
each test and holdout conversation's `ReplayStep` chain and its replay path (`writeback.tables`)."

The score is the one the policy ranks by (`gnn.NextActionGNN.score`): the estimated return of the action plus the checkpoint's
`temperature` times the log of the logged agent's estimated probability of taking it. It is a ranking, not a
probability; it can be below zero for an action the logs almost never take there.

A live view is scored from the checkpoint alone: the node vectors of the training graph are saved with the weights, and
the view attaches to its customer, issue and device through the vocabulary saved beside them. A logged conversation and
step is first rebuilt into its view from the run's Relate store.

The model track owns this file.
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from lab.packs.next_action.contracts.graph import ACTION_BY_ID, ACTION_IDS
from lab.packs.next_action.model.dataset import Vocab, encode

if TYPE_CHECKING:
    from lab.packs.next_action.contracts.api import NextActionRecommendIn, NextActionRecommendOut
    from lab.packs.next_action.contracts.sim import AgentView
    from lab.packs.next_action.run import NextActionRun


class LearnedPolicy:
    name = "learned"

    def __init__(self, model, meta: dict, name: str | None = None):
        self.model = model
        self.meta = meta
        self.vocab = Vocab.from_dict(meta["vocab"])
        self.model_hash = meta["model_hash"]
        self.temperature = float(meta.get("temperature", 0.0))
        if name:
            self.name = name

    def score_all(self, views: list[AgentView]) -> list[dict[str, float]]:
        """Allowed action -> score, for many views at once."""
        import torch

        if not views:
            return []
        batch = encode(views, self.vocab)
        with torch.no_grad():
            q = self.model.score(batch, self.temperature)
        return [{a: float(q[i, j]) for j, a in enumerate(ACTION_IDS) if a in v.allowed} for i, v in enumerate(views)]

    def scores(self, view: AgentView) -> dict[str, float]:
        """Allowed action -> score."""
        return self.score_all([view])[0]

    def ranked(self, view: AgentView) -> list[tuple[str, float]]:
        """Allowed actions best first; ties go to the earlier action in the catalogue."""
        s = self.scores(view)
        return sorted(s.items(), key=lambda kv: (-kv[1], ACTION_IDS.index(kv[0])))

    def choose(self, view: AgentView) -> str:
        return self.ranked(view)[0][0]


RECOMMENDATIONS_FILE = "recommendations.parquet"  # the staged top K, kept in the run's artifacts for the screen to read
_CACHE: dict[tuple[str, float], tuple[Any, dict]] = {}
_LOCK = threading.Lock()


def load_policy(folder: Path, name: str = "learned") -> LearnedPolicy:
    """The policy saved in `folder`, cached by the file's path and modification time."""
    from lab.packs.next_action.model import checkpoint

    path = folder / checkpoint.MODEL_FILE
    if not path.exists():
        raise ValueError(f"no trained next-best-action model in {folder}: run the train step first")
    key = (str(path.resolve()), path.stat().st_mtime)
    with _LOCK:
        if key not in _CACHE:
            _CACHE[key] = checkpoint.load(folder)
        model, meta = _CACHE[key]
    return LearnedPolicy(model, meta, name)


def run_policy(run: NextActionRun) -> LearnedPolicy:
    return load_policy(run.paths.artifacts)


_GRAPHS: dict[str, Any] = {}


def run_graph(run: NextActionRun):
    """The graph in the run's Relate store, read once per run and process."""
    from lab.packs.next_action.graphdata.frames import read_graph

    with _LOCK:
        if run.id not in _GRAPHS:
            conn = run.store(read_only=True)
            try:
                _GRAPHS[run.id] = read_graph(conn)
            finally:
                conn.close()
        return _GRAPHS[run.id]


def recommend(run: NextActionRun, request: NextActionRecommendIn) -> NextActionRecommendOut:
    from lab.packs.next_action.contracts.api import NextActionRecommendOut, Recommendation
    from lab.packs.next_action.model.dataset import index_of
    from lab.settings import get_settings

    policy = run_policy(run)
    logged = None
    if request.view is not None:
        view = request.view
    else:
        step = request.step or 0
        gi = index_of(run_graph(run))
        view = gi.view(request.conversation_id, step)  # ValueError for an unknown conversation or step
        logged = gi.convs[request.conversation_id].turns[step][1]
    k = request.k or get_settings().next_action_top_k
    ranked = policy.ranked(view)[:k]
    return NextActionRecommendOut(
        run_id=run.id, model_hash=policy.model_hash, conversation_id=view.conversation_id, step=view.step,
        allowed=list(view.allowed),
        recommendations=[Recommendation(action_id=a, name=ACTION_BY_ID[a].name, score=round(s, 6), rank=i + 1)
                         for i, (a, s) in enumerate(ranked)],
        logged_action=logged,
    )


def recommendation_frame(run: NextActionRun, policy: LearnedPolicy | None = None, k: int | None = None):
    """The `recommendation` table: the top K for every test and holdout decision point, none for training."""
    import polars as pl

    from lab.packs.next_action.model.dataset import decision_points
    from lab.settings import get_settings
    from lab.writeback.stage import relationship_key

    policy = policy or run_policy(run)
    k = k or get_settings().next_action_top_k
    graph = run_graph(run)
    rows = []
    for split in ("test", "holdout"):
        points = decision_points(graph, split)
        for turn_id, scores in zip(points.frame["turn_id"], policy.score_all(points.views), strict=True):
            ranked = sorted(scores.items(), key=lambda kv: (-kv[1], ACTION_IDS.index(kv[0])))[:k]
            for rank, (action, score) in enumerate(ranked, start=1):
                rows.append({"next_action_rec_key": relationship_key(run.id, turn_id, action), "turn_id": turn_id,
                             "action_id": action, "next_action_score": round(score, 6), "next_action_rank": rank,
                             "next_action_model_hash": policy.model_hash})
    schema = {"next_action_rec_key": pl.String, "turn_id": pl.String, "action_id": pl.String, "next_action_score": pl.Float64,
              "next_action_rank": pl.Int64, "next_action_model_hash": pl.String}
    return pl.DataFrame(rows, schema=schema, orient="row")


def stage_recommendations(run: NextActionRun) -> int:
    """Stage the top K for every test and holdout decision point, and the replayed paths when the run has them (the
    `ReplayStep` chain and each conversation's logged and replay paths). Returns the recommendation rows staged."""
    from lab.packs.next_action.writeback.tables import stage_paths, stage_replay
    from lab.packs.next_action.writeback.tables import stage_recommendations as stage

    run.manifest.start("recommend")
    run.save()
    df = recommendation_frame(run)
    try:
        staged = stage(run, df)
        df.write_parquet(run.paths.artifacts / RECOMMENDATIONS_FILE)
        replayed = stage_replay(run)
        stage_paths(run, run_graph(run))
    finally:
        run.close()
    run.reload()
    run.manifest.finish("recommend", {"recommendations": int(staged), "turns": df["turn_id"].n_unique(),
                                      "replay_steps": replayed.get("replay_step", 0)},
                        note="top K for every test and holdout decision point, none for training; the replayed paths "
                             + ("staged beside them" if replayed else "not staged: the run has no replay (no answer key)"))
    run.manifest.relate["recommend"] = ("staged into the run's push store through the lab's write-back engine: RECOMMENDED"
                                        + (", and the ReplayStep chains" if replayed else ""))
    run.save()
    return int(staged)
