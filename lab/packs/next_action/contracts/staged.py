"""The pack's staged kinds: what goes into its push store and back to the master graph (page 09, "What goes back").

The pack writes back through the lab's write-back engine (`lab/writeback`, decision 60). Its spec
(`writeback/spec.py`, `next_action_spec`) names one primitive per kind below; the engine checks every staged table
against it and refuses one that breaks it with every error before anything is written. The tables come from the run's
frozen artifacts (`writeback/tables.py`) and the recommendations. In the order they are staged:

| kind | primitive | from | lands as |
|---|---|---|---|
| `conversation_map` | property target, `map_` | `map_points.parquet` | `map_x`, `map_y`, `map_cluster`, `map_cluster_key`, `map_leaf_key`, `map_cluster_prob` (and `map_run_id`, `map_at`) on every `Conversation` |
| `conversation_next_action` | property target, `next_action_` | the run store's turns, `replay.parquet` | `next_action_logged_path` on every `Conversation`, `next_action_replay_path` and `next_action_replay_outcome` where a replay exists (and `next_action_run_id`, `next_action_at`); `next_action_embedding` when the run asks |
| `cluster` | own node `MapCluster`, key `cluster_key` | `map_tree.parquet` | one node per kept tree node, with `member_label`, `level`, `headline`, `label`, `name` (`All`, `Cluster 3`, `Cluster 3.2`), `size`, `map_x`, `map_y` and the summary |
| `replay_step` | own node `ReplayStep`, key `step_key` | `replay.parquet` | one node per replayed step, with `index` and `reaction`; `step_key` is sha1(run \\| conversation \\| index) |
| `cluster_split` | relationship | `map_tree.parquet` | `(:MapCluster)-[:SPLITS_INTO]->(:MapCluster)`, parent to child |
| `cluster_member` | relationship | `map_tree.parquet` | `(:MapCluster)-[:HAS_MEMBER]->(:Conversation)`, each conversation once, from the deepest tree node holding it |
| `replay_has_step` | relationship | `replay.parquet` | `(:Conversation)-[:HAS_REPLAY_STEP]->(:ReplayStep)` to every step |
| `replay_next` | relationship | `replay.parquet` | `(:ReplayStep)-[:REPLAY_NEXT]->(:ReplayStep)` between consecutive steps |
| `replay_chose` | relationship | `replay.parquet` | `(:ReplayStep)-[:REPLAY_CHOSE]->(:Action)` |
| `recommendation` | relationship, key `next_action_rec_key`, `next_action_` | the model | `(:Turn)-[:RECOMMENDED {next_action_rec_key, next_action_score, next_action_rank, next_action_model_hash}]->(:Action)` |

The engine fills the stamps (`<prefix>run_id`, `<prefix>at` on the properties and `RECOMMENDED`; `run_id` and
`created_at` on `MapCluster` and `ReplayStep`) and the recommendation's key, sha1(run \\| turn \\| action) (decision 61).
A table is its kind's whole set: staging a kind again replaces it, and staging the same table twice changes nothing.
`NextActionRun` is the run marker, written by the push itself, last.
"""
from __future__ import annotations

from enum import StrEnum


class NextActionStagedKind(StrEnum):
    CONVERSATION_MAP = "conversation_map"
    CONVERSATION_NEXT_ACTION = "conversation_next_action"
    CLUSTER = "cluster"
    REPLAY_STEP = "replay_step"
    CLUSTER_SPLIT = "cluster_split"
    CLUSTER_MEMBER = "cluster_member"
    REPLAY_HAS_STEP = "replay_has_step"
    REPLAY_NEXT = "replay_next"
    REPLAY_CHOSE = "replay_chose"
    RECOMMENDATION = "recommendation"


MAP_KINDS = (NextActionStagedKind.CONVERSATION_MAP, NextActionStagedKind.CLUSTER, NextActionStagedKind.CLUSTER_SPLIT,
             NextActionStagedKind.CLUSTER_MEMBER)
REPLAY_KINDS = (NextActionStagedKind.REPLAY_STEP, NextActionStagedKind.REPLAY_HAS_STEP, NextActionStagedKind.REPLAY_NEXT,
                NextActionStagedKind.REPLAY_CHOSE)
