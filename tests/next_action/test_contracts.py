"""The next-best-action pack's contracts (page 09): they load, they validate, they match their exported schemas, and
they keep clear of the payments core."""
from __future__ import annotations

import polars as pl
import pytest
from pydantic import ValidationError

from lab.packs.fraud.contracts.tools import TOOLS
from lab.packs.next_action.contracts import (
    NEXT_ACTION_TOOLS,
    NODES,
    RELS,
    NextActionStagedKind,
    ScorecardWeights,
)
from lab.packs.next_action.contracts.api import NEXT_ACTION_ROUTES, NextActionRecommendIn
from lab.packs.next_action.contracts.export import OUT, render
from lab.packs.next_action.contracts.frames import FRAMES, frame_errors
from lab.packs.next_action.contracts.graph import (
    ACTION_IDS,
    CLUSTER_PROPS,
    CONVERSATION_RESULT_PROPS,
    MAP_PREFIX,
    MAP_PROPS,
    NEXT_ACTION_PREFIX,
    OWN_LABELS,
    PAYMENTS_NAMES,
    SEED_LABEL,
    WRITE_TYPES,
)
from lab.packs.next_action.contracts.sim import AgentView


def test_schemas_on_disk_match_the_models():
    rendered = render()
    on_disk = {p.name: p.read_text(encoding="utf-8") for p in OUT.glob("*.json")}
    assert set(on_disk) == set(rendered), "run `uv run python -m lab.packs.next_action schemas`"
    stale = [n for n, text in rendered.items() if on_disk[n] != text]
    assert not stale, f"schemas out of date: {stale}; a contract change is a decision on 08"


def test_labels_and_types_never_meet_the_payments_seed():
    names = {n.label for n in NODES} | {r.type for r in RELS} | {*OWN_LABELS, SEED_LABEL, *WRITE_TYPES}
    assert not names & PAYMENTS_NAMES


def test_every_node_and_relationship_reads_columns_its_frame_has():
    for n in NODES:
        assert n.key == FRAMES[n.frame].key and set(n.props) <= set(FRAMES[n.frame].names), n.label
        assert FRAMES[n.frame].graph_safe
    for r in RELS:
        assert {r.start_col, r.end_col} <= set(FRAMES[r.frame].names), r.type


def test_the_answer_key_and_its_scores_stay_out_of_the_graph():
    assert not FRAMES["answer_key"].graph_safe and not FRAMES["scorecard"].graph_safe
    loaded = {p for n in NODES for p in n.props}
    assert not loaded & {"true_cause", "pattern", "best_path", "patience", "quality_oracle", "path_efficiency",
                         "right_first_action"}


def test_frame_errors_names_what_is_wrong():
    good = pl.DataFrame({"issue_id": ["a", "b"], "name": ["A", "B"]})
    assert frame_errors("issues", good) == []
    assert frame_errors("issues", good.with_columns(pl.lit("a").alias("issue_id")))  # duplicate key
    assert frame_errors("issues", good.select("name", "issue_id"))  # column order
    assert frame_errors("nope", good)


def test_the_write_back_names_are_the_frozen_ones():
    """`common.md`'s frozen names: the map properties, the cluster nodes' properties, the pack's own labels and the six
    relationship types; `ConversationCluster`, `IN_CLUSTER` and the old `next_action_x`, `_y`, `_cluster*` are retired."""
    assert MAP_PROPS == ("map_x", "map_y", "map_cluster", "map_cluster_key", "map_leaf_key", "map_cluster_prob")
    assert all(p.startswith(MAP_PREFIX) for p in MAP_PROPS) and all(p.startswith(NEXT_ACTION_PREFIX)
                                                                   for p in CONVERSATION_RESULT_PROPS)
    assert {"next_action_logged_path", "next_action_replay_path", "next_action_replay_outcome"} <= set(CONVERSATION_RESULT_PROPS)
    assert set(CLUSTER_PROPS) == {"member_label", "level", "headline", "label", "name", "size", "map_x", "map_y",
                                  "defeat_rate", "mean_quality", "top_issue", "top_detected", "summary"}
    assert OWN_LABELS == ("MapCluster", "ReplayStep", "NextActionRun")
    assert set(WRITE_TYPES) == {"SPLITS_INTO", "HAS_MEMBER", "RECOMMENDED", "HAS_REPLAY_STEP", "REPLAY_NEXT", "REPLAY_CHOSE"}
    import lab.packs.next_action.contracts.graph as graph

    retired = ("ConversationCluster", "IN_CLUSTER", "next_action_x", "next_action_y", "next_action_cluster")
    assert not any(r in str(v) for r in retired for k, v in vars(graph).items() if k.isupper())


def test_the_spec_names_every_staged_kind_in_order():
    from lab.packs.next_action.writeback.spec import next_action_spec

    spec = next_action_spec()
    assert list(spec.kinds) == [k.value for k in NextActionStagedKind]
    assert spec.own_keys == {"MapCluster": "cluster_key", "ReplayStep": "step_key"}
    assert spec.customer_keys == {"Conversation": "conversation_id", "Turn": "turn_id", "Action": "action_id"}
    assert spec.master_constraints == (("MapCluster", "cluster_key"), ("ReplayStep", "step_key"),
                                       ("NextActionRun", "run_id"))
    assert spec.push_labels == ("Conversation", "MapCluster", "ReplayStep", "Action", "Turn")


def test_tools_and_routes_are_the_packs_own():
    assert set(NEXT_ACTION_TOOLS) == {"next_action_run", "next_action_status", "next_action_map", "next_action_recommend", "next_action_preview_push", "next_action_apply_push"}
    assert not set(NEXT_ACTION_TOOLS) & set(TOOLS)
    assert all(path.startswith("/api/next-action/") for _, path, _, _ in NEXT_ACTION_ROUTES)


def test_scorecard_weights_load_and_refuse_a_bad_file():
    w = ScorecardWeights.load()
    assert w.outcome_value["handed_off_required"] > w.outcome_value["handed_off_not_required"]
    with pytest.raises(ValidationError):
        ScorecardWeights.model_validate({**w.model_dump(), "oracle_quality_weight": 0.9})


def test_an_agent_view_holds_nothing_hidden():
    hidden = {"true_cause", "pattern", "patience", "outcome", "stated_issue", "seed", "quality"}
    assert not set(AgentView.model_fields) & hidden
    with pytest.raises(ValidationError):
        AgentView(conversation_id="c", step=1, detected_issue="restarts", customer_id="x", allowed=list(ACTION_IDS))
    with pytest.raises(ValidationError):
        NextActionRecommendIn()  # a view or a conversation, one of them
