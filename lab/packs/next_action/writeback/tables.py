"""The pack's staged tables, built from a run's frozen artifacts and its run store, and staged through the lab's
write-back engine (page 09, "What goes back"; the kinds are `contracts/staged.py`'s).

| Function | Reads | Stages |
|---|---|---|
| `stage_map(run)` | `artifacts/map_points.parquet`, `artifacts/map_tree.parquet` | `conversation_map`, `cluster`, `cluster_split`, `cluster_member` |
| `stage_paths(run, graph)` | the run store's turns, `artifacts/replay.parquet` when it exists, `artifacts/conversation_vectors.parquet` when the run asked for vectors | `conversation_next_action` |
| `stage_replay(run)` | `artifacts/replay.parquet` | `replay_step`, `replay_has_step`, `replay_next`, `replay_chose` |
| `stage_recommendations(run, df)` | the model's top K | `recommendation` |

The table builders (`map_tables`, `path_table`, `replay_tables`) are pure: the same files give the same tables. The
replay mirrors the seed's logged path, so Bloom shows the two side by side: `HAS_REPLAY_STEP` from the conversation to
every step (as `HAS_TURN` goes to every turn), `REPLAY_NEXT` between consecutive steps (as `NEXT`), `REPLAY_CHOSE` from
each step to its action (as `TOOK`). A replay exists only for a run from simulated data, on its test and holdout
conversations: without `replay.parquet` there is no replay to stage and no replay path on any conversation.
"""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import polars as pl

from lab.common.ids import sha1_hex
from lab.mapping.pipeline import POINTS_FILE, TREE_FILE
from lab.packs.next_action.contracts.graph import ACTION, ACTION_BY_ID, CONVERSATION, TURN
from lab.packs.next_action.contracts.staged import MAP_KINDS, REPLAY_KINDS
from lab.packs.next_action.contracts.staged import NextActionStagedKind as K
from lab.packs.next_action.writeback.spec import FROM_STEP, PARENT, TO_STEP, next_action_spec

if TYPE_CHECKING:
    from lab.packs.next_action.graphdata.frames import GraphFrames
    from lab.packs.next_action.run import NextActionRun

REPLAY_FILE = "replay.parquet"  # the frozen replay table, written by `model.evaluate`
VECTORS_FILE = "conversation_vectors.parquet"  # each conversation's map vector, written only when the run asks for them
PATH_JOIN = " > "


# ---- the tables ----------------------------------------------------------------------------------------------------
def map_tables(points: pl.DataFrame, tree: pl.DataFrame) -> dict[str, pl.DataFrame]:
    """The four map kinds from the two frozen map tables: `map_*` on every conversation; one `MapCluster` per kept
    tree node; `SPLITS_INTO` from each parent to its child; `HAS_MEMBER` from the node a conversation is attached to
    directly (the deepest kept node holding it, the root when none does), so each conversation has exactly one."""
    conversation_map = points.select(
        pl.col("member_key").alias("conversation_id"), pl.col("x").alias("map_x"), pl.col("y").alias("map_y"),
        pl.col("cluster").alias("map_cluster"), pl.col("cluster_key").alias("map_cluster_key"),
        pl.col("leaf_key").alias("map_leaf_key"), pl.col("prob").alias("map_cluster_prob"))
    cluster = tree.select(
        "cluster_key", pl.lit(CONVERSATION).alias("member_label"), "level", "headline", "label", "name", "size",
        pl.col("x").alias("map_x"), pl.col("y").alias("map_y"), "defeat_rate", "mean_quality", "top_issue",
        "top_detected", "summary")
    split = tree.filter(pl.col("parent_key").is_not_null()).select(pl.col("parent_key").alias(PARENT), "cluster_key")
    member = (tree.select("cluster_key", pl.col("member_keys").alias("conversation_id"))
              .explode("conversation_id").drop_nulls("conversation_id").sort("cluster_key", "conversation_id"))
    return {K.CONVERSATION_MAP.value: conversation_map, K.CLUSTER.value: cluster, K.CLUSTER_SPLIT.value: split,
            K.CLUSTER_MEMBER.value: member}


def logged_paths(graph: GraphFrames) -> dict[str, str]:
    """conversation id -> its logged actions, by name, in turn order, joined with " > "."""
    names = dict(zip(graph.nodes[ACTION]["action_id"], graph.nodes[ACTION]["name"], strict=True))
    index = dict(zip(graph.nodes[TURN]["turn_id"], graph.nodes[TURN]["index"], strict=True))
    took = dict(graph.rels["TOOK"].iter_rows())
    turns: dict[str, list[tuple[int, str]]] = {}
    for conversation, turn in graph.rels["HAS_TURN"].iter_rows():
        if turn in took:
            turns.setdefault(conversation, []).append((index[turn], names.get(took[turn], took[turn])))
    return {c: PATH_JOIN.join(name for _, name in sorted(t)) for c, t in turns.items()}


def action_name(action_id: str) -> str:
    spec = ACTION_BY_ID.get(action_id)
    return spec.name if spec else action_id


def path_table(graph: GraphFrames, replay: pl.DataFrame | None = None, vectors: pl.DataFrame | None = None
               ) -> pl.DataFrame:
    """`conversation_next_action`: every conversation in the run store with its logged path; the replay's path and
    outcome where the replay has the conversation (null elsewhere, which the engine leaves off the node); and its map
    vector as `next_action_embedding` when `vectors` (`conversation_id`, `vector`) is given."""
    ids = graph.nodes[CONVERSATION]["conversation_id"].to_list()
    logged = logged_paths(graph)
    df = pl.DataFrame({"conversation_id": ids, "next_action_logged_path": [logged.get(c, "") for c in ids]},
                      schema={"conversation_id": pl.String, "next_action_logged_path": pl.String})
    if replay is not None and replay.height:
        paths = (replay.sort("conversation_id", "step").group_by("conversation_id", maintain_order=True)
                 .agg(pl.col("action_id"), pl.col("outcome").first()))
        df = df.join(pl.DataFrame({
            "conversation_id": paths["conversation_id"],
            "next_action_replay_path": [PATH_JOIN.join(action_name(a) for a in acts) for acts in paths["action_id"]],
            "next_action_replay_outcome": paths["outcome"],
        }, schema={"conversation_id": pl.String, "next_action_replay_path": pl.String,
                   "next_action_replay_outcome": pl.String}), on="conversation_id", how="left")
    if vectors is not None:
        df = df.join(vectors.select("conversation_id", pl.col("vector").alias("next_action_embedding")),
                     on="conversation_id", how="left")
    return df


def step_key(run_id: str, conversation_id: str, index: int) -> str:
    """sha1(run | conversation | index): a `ReplayStep`'s key."""
    return sha1_hex(f"{run_id}|{conversation_id}|{index}")


def replay_tables(run_id: str, replay: pl.DataFrame) -> dict[str, pl.DataFrame]:
    """The four replay kinds from `replay.parquet`: a `ReplayStep` per row, `HAS_REPLAY_STEP` from the conversation to
    each, `REPLAY_NEXT` from each step to the next, `REPLAY_CHOSE` from each step to its action."""
    rows = replay.sort("conversation_id", "step").select("conversation_id", "step", "action_id", "reaction")
    keyed = rows.with_columns(pl.Series("step_key", [step_key(run_id, c, i) for c, i in
                                                     zip(rows["conversation_id"], rows["step"], strict=True)],
                                        dtype=pl.String))
    steps = keyed.select("step_key", pl.col("step").alias("index"), "reaction")
    has = keyed.select("conversation_id", "step_key")
    nxt = (keyed.with_columns(pl.col("step_key").shift(-1).over("conversation_id").alias(TO_STEP))
           .filter(pl.col(TO_STEP).is_not_null()).select(pl.col("step_key").alias(FROM_STEP), TO_STEP))
    chose = keyed.select("step_key", "action_id")
    return {K.REPLAY_STEP.value: steps, K.REPLAY_HAS_STEP.value: has, K.REPLAY_NEXT.value: nxt,
            K.REPLAY_CHOSE.value: chose}


# ---- staging -------------------------------------------------------------------------------------------------------
def read_artifact(run: NextActionRun, name: str) -> pl.DataFrame | None:
    path = Path(run.paths.artifacts) / name
    return pl.read_parquet(path) if path.is_file() else None


def stage_tables(run: NextActionRun, tables: dict[str, pl.DataFrame]) -> dict[str, int]:
    """Stage each table through the engine, in the spec's order (own nodes before the links that need them)."""
    from lab.writeback import stage

    spec = next_action_spec(run)
    out = {}
    for kind in spec.kinds:
        if kind in tables:
            out[kind] = stage.stage(run, spec, kind, tables[kind])
    return out


def stage_map(run: NextActionRun) -> dict[str, int]:
    points, tree = read_artifact(run, POINTS_FILE), read_artifact(run, TREE_FILE)
    if points is None or tree is None:
        raise FileNotFoundError(f"run {run.id} has no map tables in {run.paths.artifacts}: map the run first")
    return stage_tables(run, map_tables(points, tree))


def stage_paths(run: NextActionRun, graph: GraphFrames) -> dict[str, int]:
    return stage_tables(run, {K.CONVERSATION_NEXT_ACTION.value: path_table(
        graph, read_artifact(run, REPLAY_FILE), read_artifact(run, VECTORS_FILE) if run.spec.vectors else None)})


def stage_replay(run: NextActionRun) -> dict[str, int]:
    """The replay chain, when the run has a replay; nothing when it has none."""
    replay = read_artifact(run, REPLAY_FILE)
    if replay is None:
        return {}
    return stage_tables(run, replay_tables(run.id, replay))


def stage_recommendations(run: NextActionRun, df: pl.DataFrame) -> int:
    return stage_tables(run, {K.RECOMMENDATION.value: df})[K.RECOMMENDATION.value]


__all__ = ["MAP_KINDS", "PATH_JOIN", "POINTS_FILE", "REPLAY_FILE", "REPLAY_KINDS", "TREE_FILE", "VECTORS_FILE",
           "action_name", "logged_paths", "map_tables", "path_table", "read_artifact", "replay_tables", "stage_map",
           "stage_paths", "stage_recommendations", "stage_replay", "stage_tables", "step_key"]
