"""What the app's Next action screen reads (page 09, "Routes and tools"; `app/src/api/types.ts`, `NextAction*` and `Na*`).

Five read-only answers, each from the run's own stores and artifacts, never from the master graph:

| Function | Route | Reads |
|---|---|---|
| `runs_list` | `GET /api/next-action/runs` | every pack run's manifest, newest first |
| `map_points` | `GET .../runs/{run_id}/map/points` | `artifacts/map_points.parquet`, `map_tree.parquet`, the run store's conversations |
| `map_tree` | `GET .../runs/{run_id}/map/tree` | `artifacts/map_tree.parquet` |
| `conversations` | `GET .../runs/{run_id}/conversations?split=test\\|holdout` | the run store, `map_points.parquet`, `replay.parquet` |
| `conversation` | `GET .../runs/{run_id}/conversations/{conversation_id}` | the run store, `recommendations.parquet`, `replay.parquet` |

The run store is the graph `relate pull` brought in (`graphdata.frames.read_graph`, read once per run and process). A
replay exists only for a run with the answer key, on its test and holdout conversations: elsewhere the replay is null,
and the screen says there is none. Names come from the graph's own `Action`, `Issue`, `Product` and `Firmware` nodes.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import polars as pl

from lab.api.errors import NotFound
from lab.common.errors import RunNotReady
from lab.contracts.manifest import StepStatus
from lab.packs.next_action.contracts.api import (
    NaConversationDetail,
    NaConversationRow,
    NaConversations,
    NaDevice,
    NaLoggedTurn,
    NaMapPoint,
    NaMapPoints,
    NaMapTree,
    NaRecommendation,
    NaReplay,
    NaReplayStep,
    NaTreeNode,
    NextActionRunsList,
    NextActionRunSummary,
)
from lab.packs.next_action.contracts.graph import ACTION, CONVERSATION, FIRMWARE, ISSUE, PRODUCT, TURN

if TYPE_CHECKING:
    from lab.packs.next_action.graphdata.frames import GraphFrames
    from lab.packs.next_action.run import NextActionRun

FINER = 2  # the cluster tree's finer level


def runs_list() -> NextActionRunsList:
    from lab.packs.next_action.pipeline import step_names
    from lab.packs.next_action.run import NextActionRun, list_next_action_runs

    out = []
    for rid in list_next_action_runs():
        try:
            run = NextActionRun(rid)
        except (OSError, ValueError):  # a folder being made, or one that is not a run: not listed
            continue
        m, names = run.manifest, step_names(run.spec)
        done = sum(1 for n in names if m.step(n).status in (StepStatus.DONE, StepStatus.SKIPPED))
        out.append(NextActionRunSummary(run_id=rid, status=m.status, created_at=m.created_at,
                                        finished_at=m.finished_at, steps_done=done, steps_total=len(names)))
    return NextActionRunsList(runs=out)


# ---- what the run holds ----------------------------------------------------------------------------------------------
def _graph(run: NextActionRun) -> GraphFrames:
    from lab.packs.next_action.model.recommend import run_graph

    if run.manifest.step("pull").status is not StepStatus.DONE or not run.paths.store.exists():
        raise RunNotReady(f"run {run.id} has no run store yet: its pull step is {run.manifest.step('pull').status.value}")
    return run_graph(run)


def _artifact(run: NextActionRun, name: str) -> pl.DataFrame | None:
    path = run.paths.artifacts / name
    return pl.read_parquet(path) if path.is_file() else None


def _map(run: NextActionRun) -> tuple[pl.DataFrame, pl.DataFrame]:
    from lab.mapping.pipeline import POINTS_FILE, TREE_FILE
    from lab.packs.next_action.mapping.pipeline import NothingMapped

    step = run.manifest.step("map")
    points, tree = _artifact(run, POINTS_FILE), _artifact(run, TREE_FILE)
    if step.status is not StepStatus.DONE or points is None or tree is None:
        raise NothingMapped(f"run {run.id} has no map yet: its map step is {step.status.value}")
    return points, tree


def _replay(run: NextActionRun) -> pl.DataFrame | None:
    from lab.packs.next_action.writeback.tables import REPLAY_FILE

    return _artifact(run, REPLAY_FILE)


def _names(graph: GraphFrames, label: str, key: str, column: str) -> dict[str, str]:
    f = graph.nodes[label]
    return dict(zip(f[key], f[column], strict=True))


def _rel(graph: GraphFrames, rtype: str) -> dict[str, str]:
    return dict(graph.rels[rtype].iter_rows())


def _conversations(graph: GraphFrames) -> dict[str, dict]:
    """conversation id -> its row, with the customer's stated issue by name."""
    issue = _names(graph, ISSUE, "issue_id", "name")
    stated = _rel(graph, "REPORTED")
    return {r["conversation_id"]: {**r, "issue": issue.get(stated.get(r["conversation_id"]), "")}
            for r in graph.nodes[CONVERSATION].to_dicts()}


# ---- the map -----------------------------------------------------------------------------------------------------------
def map_points(run: NextActionRun) -> NaMapPoints:
    points, tree = _map(run)
    conv = _conversations(_graph(run))
    finer = set(tree.filter(pl.col("level") == FINER)["cluster_key"])
    out = []
    for p in points.to_dicts():
        c = conv[p["member_key"]]
        out.append(NaMapPoint(
            conversation_id=p["member_key"], x=p["x"], y=p["y"], cluster=p["cluster"], cluster_key=p["cluster_key"],
            fine_cluster_key=p["leaf_key"] if p["leaf_key"] in finer else None, outcome=c["outcome"],
            defeat=bool(c["defeat"]), issue=c["issue"], split=c["split"], turns=int(c["turns"]),
            quality=float(c["quality"] or 0.0)))
    return NaMapPoints(run_id=run.id, points=out)


def map_tree(run: NextActionRun) -> NaMapTree:
    _, tree = _map(run)
    fields = list(NaTreeNode.model_fields)
    return NaMapTree(run_id=run.id, nodes=[NaTreeNode(**{k: r[k] for k in fields}) for r in tree.to_dicts()])


# ---- the conversations -------------------------------------------------------------------------------------------------
def _replays(run: NextActionRun) -> dict[str, pl.DataFrame]:
    replay = _replay(run)
    if replay is None:
        return {}
    return {c: part.sort("step") for (c,), part in replay.group_by(["conversation_id"])}


def conversations(run: NextActionRun, split: str) -> NaConversations:
    from lab.mapping.pipeline import POINTS_FILE

    conv = _conversations(_graph(run))
    points = _artifact(run, POINTS_FILE)
    cluster = dict(points.select("member_key", "cluster").iter_rows()) if points is not None else {}
    replays = _replays(run)
    rows = []
    for cid in sorted(c for c, r in conv.items() if r["split"] == split):
        c, rep = conv[cid], replays.get(cid)
        rows.append(NaConversationRow(
            conversation_id=cid, issue=c["issue"], outcome=c["outcome"], defeat=bool(c["defeat"]),
            cluster=int(cluster.get(cid, -1)), replay_outcome=rep["outcome"][0] if rep is not None else None,
            replay_defeat=bool(rep["defeat"][0]) if rep is not None else None))
    return NaConversations(run_id=run.id, conversations=rows)


def _action_name(graph: GraphFrames, action_id: str) -> str:
    from lab.packs.next_action.writeback.tables import action_name

    return _names(graph, ACTION, "action_id", "name").get(action_id) or action_name(action_id)


def _recommendations(run: NextActionRun, turn_ids: list[str]) -> dict[str, list[NaRecommendation]]:
    from lab.packs.next_action.model.recommend import RECOMMENDATIONS_FILE
    from lab.packs.next_action.writeback.tables import action_name

    recs = _artifact(run, RECOMMENDATIONS_FILE)
    if recs is None:
        return {}
    out: dict[str, list[NaRecommendation]] = {}
    for r in recs.filter(pl.col("turn_id").is_in(turn_ids)).sort("turn_id", "next_action_rank").to_dicts():
        out.setdefault(r["turn_id"], []).append(NaRecommendation(
            action_id=r["action_id"], name=action_name(r["action_id"]), score=r["next_action_score"],
            rank=r["next_action_rank"]))
    return out


def conversation(run: NextActionRun, conversation_id: str) -> NaConversationDetail:
    from lab.packs.next_action.writeback.tables import PATH_JOIN, action_name

    graph = _graph(run)
    conv = _conversations(graph)
    if conversation_id not in conv:
        raise NotFound(f"run {run.id} has no conversation {conversation_id}")
    c = conv[conversation_id]
    issue = _names(graph, ISSUE, "issue_id", "name")
    detected = issue.get(_rel(graph, "DETECTED_AS").get(conversation_id), "")
    device = None
    asset = _rel(graph, "ABOUT_ASSET").get(conversation_id)
    if asset is not None:
        product, firmware = _rel(graph, "IS_MODEL").get(asset), _rel(graph, "RUNS_FIRMWARE").get(asset)
        if product is not None:
            device = NaDevice(product=_names(graph, PRODUCT, "product_id", "model_code").get(product, product),
                              family=_names(graph, PRODUCT, "product_id", "family").get(product, ""),
                              firmware=_names(graph, FIRMWARE, "firmware_id", "version").get(firmware, "") if firmware
                              else "")
    turns = graph.rels["HAS_TURN"].filter(pl.col("start") == conversation_id)["end"].to_list()
    index = _names(graph, TURN, "turn_id", "index")
    reaction = _names(graph, TURN, "turn_id", "reaction")
    took = _rel(graph, "TOOK")
    recs = _recommendations(run, turns)
    logged = []
    for turn in sorted(turns, key=lambda t: index[t]):
        action = took.get(turn, "")
        logged.append(NaLoggedTurn(index=int(index[turn]), turn_id=turn, action_id=action,
                                   action_name=_action_name(graph, action), reaction=reaction[turn],
                                   recommendations=recs.get(turn, [])[:3]))
    rep = _replays(run).get(conversation_id)
    replay = None if rep is None else NaReplay(
        outcome=rep["outcome"][0], defeat=bool(rep["defeat"][0]), quality=float(rep["quality"][0]),
        steps=[NaReplayStep(index=int(s["step"]), action_id=s["action_id"], action_name=action_name(s["action_id"]),
                            reaction=s["reaction"]) for s in rep.to_dicts()])
    return NaConversationDetail(
        conversation_id=conversation_id, issue_reported=c["issue"], issue_detected=detected, device=device,
        split=c["split"], outcome=c["outcome"], defeat=bool(c["defeat"]), quality=float(c["quality"] or 0.0),
        logged=logged, logged_path=PATH_JOIN.join(t.action_name for t in logged), replay=replay,
        replay_path=PATH_JOIN.join(s.action_name for s in replay.steps) if replay else None)

