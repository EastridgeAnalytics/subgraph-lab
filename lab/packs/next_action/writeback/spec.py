"""The pack's write-back spec for the lab's engine (`lab/writeback`, page 09 "What goes back", decision 60).

`next_action_spec(run)` says once, as plain values, everything a run writes on the master graph; the engine derives the
rest (the push store's constraints, `--labels`, the customer keys checked before a push, the constraints it may make on
the master graph, the plan's counts, the Bolt fallback, the retract). The kinds are `contracts/staged.py`'s, in the
order the pack stages them: property targets, then the pack's own nodes, then the relationships that need them.

The spec is built per run because the marker (`NextActionRun`, pushed last) carries the run's own facts: when it
started, the seed's fingerprint, the model hash, the pull's route and the settings it ran with. Built without a run,
the marker carries none of them (for checking a table's shape).
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from lab.packs.next_action.contracts.graph import (
    ACTION,
    CLUSTER_PROPS,
    CONVERSATION,
    CONVERSATION_RESULT_PROPS,
    HAS_MEMBER,
    HAS_REPLAY_STEP,
    MAP_CLUSTER_KEY,
    MAP_CLUSTER_LABEL,
    MAP_PREFIX,
    MAP_PROPS,
    NEXT_ACTION_PREFIX,
    NEXT_ACTION_RUN_KEY,
    NEXT_ACTION_RUN_LABEL,
    RECOMMENDED,
    RECOMMENDED_KEY,
    RECOMMENDED_PROPS,
    REPLAY_CHOSE,
    REPLAY_NEXT,
    REPLAY_STEP_KEY,
    REPLAY_STEP_LABEL,
    REPLAY_STEP_PROPS,
    SPLITS_INTO,
    TURN,
)
from lab.packs.next_action.contracts.staged import NextActionStagedKind as K
from lab.roundtrip.push import utc_iso
from lab.writeback import End, OwnNode, PropertyTarget, Relationship, RunMarker, WritebackSpec

if TYPE_CHECKING:
    from lab.packs.next_action.run import NextActionRun

CONFIRM_HINT = "`python -m lab.packs.next_action push {run_id} --confirm`, or the pack's push route"
PARENT, FROM_STEP, TO_STEP = "parent_key", "from_step", "to_step"  # the staged columns of an end that is not its key


def marker_properties(run: NextActionRun | None) -> dict:
    """The run's own facts on `NextActionRun`; a None is left out by the engine, and `params` goes as JSON."""
    if run is None:
        return {}
    m = run.manifest
    started = min((s.started_at for s in m.steps if s.started_at), default=None) or m.created_at
    return {"started_at": utc_iso(started), "seed_fingerprint": m.seed_fingerprint, "model_hash": m.model_hash,
            "route_pull": m.routes["pull"].value if "pull" in m.routes else None, "params": dict(m.params)}


def next_action_spec(run: NextActionRun | None = None) -> WritebackSpec:
    conversation = End(CONVERSATION, "conversation_id")
    cluster = End(MAP_CLUSTER_LABEL, MAP_CLUSTER_KEY)
    step = End(REPLAY_STEP_LABEL, REPLAY_STEP_KEY)
    action = End(ACTION, "action_id")
    return WritebackSpec(
        name="next action",
        marker=RunMarker(NEXT_ACTION_RUN_LABEL, NEXT_ACTION_RUN_KEY, marker_properties(run)),
        targets=(
            PropertyTarget(K.CONVERSATION_MAP.value, CONVERSATION, "conversation_id", MAP_PREFIX, allowed=MAP_PROPS),
            PropertyTarget(K.CONVERSATION_NEXT_ACTION.value, CONVERSATION, "conversation_id", NEXT_ACTION_PREFIX,
                           allowed=CONVERSATION_RESULT_PROPS),
        ),
        nodes=(
            OwnNode(K.CLUSTER.value, MAP_CLUSTER_LABEL, MAP_CLUSTER_KEY, allowed=CLUSTER_PROPS,
                    required=("member_label", "level", "headline", "name", "size")),
            OwnNode(K.REPLAY_STEP.value, REPLAY_STEP_LABEL, REPLAY_STEP_KEY, allowed=REPLAY_STEP_PROPS,
                    required=REPLAY_STEP_PROPS),
        ),
        relationships=(
            Relationship(K.CLUSTER_SPLIT.value, SPLITS_INTO, End(MAP_CLUSTER_LABEL, MAP_CLUSTER_KEY, PARENT), cluster),
            Relationship(K.CLUSTER_MEMBER.value, HAS_MEMBER, cluster, conversation),
            Relationship(K.REPLAY_HAS_STEP.value, HAS_REPLAY_STEP, conversation, step),
            Relationship(K.REPLAY_NEXT.value, REPLAY_NEXT, End(REPLAY_STEP_LABEL, REPLAY_STEP_KEY, FROM_STEP),
                         End(REPLAY_STEP_LABEL, REPLAY_STEP_KEY, TO_STEP)),
            Relationship(K.REPLAY_CHOSE.value, REPLAY_CHOSE, step, action),
            Relationship(K.RECOMMENDATION.value, RECOMMENDED, End(TURN, "turn_id"), action, key=RECOMMENDED_KEY,
                         prefix=NEXT_ACTION_PREFIX, allowed=RECOMMENDED_PROPS),
        ),
        confirm_hint=CONFIRM_HINT,
    )


__all__ = ["CONFIRM_HINT", "FROM_STEP", "PARENT", "TO_STEP", "marker_properties", "next_action_spec"]
