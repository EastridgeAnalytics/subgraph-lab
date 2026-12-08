"""The write-back spec (`lab/writeback/spec.py`): what the engine derives from it, and the specs it refuses; and the
engine's own boundary: it imports no pack and nothing fraud-bound, and names no example's labels in its code."""
from __future__ import annotations

import ast
import dataclasses
from pathlib import Path

import pytest

from lab.writeback import End, OwnNode, PropertyTarget, Relationship, RunMarker, SpecError, WritebackSpec
from lab.writeback.retract import retract_statements


def test_the_engine_derives_labels_keys_and_constraints_from_the_spec(wb_spec):
    assert list(wb_spec.kinds) == ["conversation_map", "conversation_next_action", "cluster", "replay_step",
                                   "cluster_split", "cluster_member", "replay_start", "replay_next", "replay_chose",
                                   "recommendation"]
    assert wb_spec.push_labels == ("Conversation", "MapCluster", "ReplayStep", "Action", "Turn")
    assert wb_spec.customer_keys == {"Conversation": "conversation_id", "Action": "action_id", "Turn": "turn_id"}
    assert wb_spec.own_keys == {"MapCluster": "cluster_key", "ReplayStep": "step_key"}
    assert "NextActionRun" not in wb_spec.push_labels  # the marker is its own push, last


def test_master_constraints_are_the_own_labels_and_the_marker_never_a_customer_label(wb_spec, wb_item_spec):
    for spec in (wb_spec, wb_item_spec):
        made = {label for label, _ in spec.master_constraints}
        assert made == {*spec.own_keys, spec.marker.label}
        assert not made & set(spec.customer_keys)
    assert wb_spec.master_constraints == (("MapCluster", "cluster_key"), ("ReplayStep", "step_key"),
                                          ("NextActionRun", "run_id"))


def test_the_push_store_gets_a_constraint_per_label_and_per_keyed_relationship_type(wb_spec):
    statements = wb_spec.push_store_constraints()
    assert all(s.startswith("CREATE CONSTRAINT IF NOT EXISTS") for s in statements)
    for label, key in (("Conversation", "conversation_id"), ("Turn", "turn_id"), ("Action", "action_id"),
                       ("MapCluster", "cluster_key"), ("ReplayStep", "step_key"), ("NextActionRun", "run_id")):
        assert f"FOR (n:{label}) REQUIRE n.{key} IS UNIQUE" in "\n".join(statements)
    rels = [s for s in statements if "()-[r:" in s]
    assert rels == ["CREATE CONSTRAINT IF NOT EXISTS FOR ()-[r:RECOMMENDED]-() REQUIRE r.next_action_rec_key IS UNIQUE"]


def test_a_relationship_is_named_as_relate_names_it(wb_spec):
    by = {r.kind: r for r in wb_spec.relationships}
    assert by["cluster_split"].entity == "(MapCluster)-[:SPLITS_INTO]->(MapCluster)"
    assert by["recommendation"].entity == "(Turn)-[:RECOMMENDED]->(Action)"
    assert by["recommendation"].run_property == "next_action_run_id" and by["cluster_member"].run_property is None


def test_the_retract_deletes_the_marker_first_and_never_a_customer_node(wb_spec):
    statements = retract_statements(wb_spec, batch=500)
    assert [what for what, _ in statements] == ["NextActionRun", "(Turn)-[:RECOMMENDED]->(Action)", "MapCluster",
                                                "ReplayStep"]
    for _what, statement in statements:
        assert "$run" in statement and "LIMIT 500" in statement and statement.endswith("RETURN count(*) AS c")
        for customer in wb_spec.customer_keys:
            assert f"MATCH (n:{customer})" not in statement  # a customer label's nodes are never matched to be deleted
    assert "DELETE x" in statements[1][1] and "x.next_action_run_id = $run" in statements[1][1]
    assert "DETACH DELETE n" in statements[2][1] and "n.run_id = $run" in statements[2][1]


def _replace(spec: WritebackSpec, **changes) -> WritebackSpec:
    return dataclasses.replace(spec, **changes)


@pytest.mark.parametrize("change, message", [
    (lambda s: {"nodes": (*s.nodes, OwnNode("cluster", "Other", "k"))}, "kinds must be unique"),
    (lambda s: {"targets": (*s.targets, PropertyTarget("t2", "Conversation", "id", "x_"))},
     "label 'Conversation' has more than one key"),
    (lambda s: {"nodes": (*s.nodes, OwnNode("own_conv", "Conversation", "conversation_id"))},
     "cannot be both the example's own and a customer label"),
    (lambda s: {"targets": (*s.targets, PropertyTarget("t3", "Conversation", "conversation_id", "map_cluster_"))},
     "overlap"),
    (lambda s: {"relationships": (*s.relationships, Relationship("loose", "SEEN_WITH", End("Turn", "turn_id"),
                                                                 End("Action", "action_id")))},
     "needs a prefix"),
    (lambda s: {"relationships": (*s.relationships, Relationship("loose", "SEEN_WITH", End("Turn", "turn_id"),
                                                                 End("Action", "action_id"), prefix="seen_"))},
     "needs a key"),
    (lambda s: {"relationships": (*s.relationships, Relationship("self", "NEAR", End("MapCluster", "cluster_key"),
                                                                 End("MapCluster", "cluster_key")))},
     "give one end its own column"),
    (lambda s: {"marker": RunMarker("NextActionRun", "run_id", {"finished_at": "x"})}, "written by the engine"),
    (lambda s: {"marker": RunMarker("MapCluster")}, "used elsewhere"),
    (lambda s: {"marker": RunMarker("NextActionRun", "run_id", {"started_at": ...})}, "is a ellipsis"),
    (lambda s: {"targets": (PropertyTarget("t", "Conversation", "conversation_id", "map_",
                                           allowed=("x",)),)}, "does not start with 'map_'"),
    (lambda s: {"targets": (PropertyTarget("t", "Conversation", "map_id", "map_"),)}, "starts with the prefix"),
    (lambda s: {"relationships": (*s.relationships, Relationship("rec2", "RECOMMENDED", End("Turn", "turn_id"),
                                                                 End("Conversation", "conversation_id"),
                                                                 key="other_key", prefix="next_action_"))},
     "different keys"),
    (lambda s: {"nodes": (OwnNode("cluster", "MapCluster", "cluster_key", allowed=("run_id",)), *s.nodes[1:])},
     "a stamp the engine fills"),
])
def test_a_spec_that_cannot_be_written_back_safely_is_refused(wb_spec, change, message):
    with pytest.raises(SpecError, match=message):
        _replace(wb_spec, **change(wb_spec))


def test_a_spec_takes_lists_and_holds_tuples():
    spec = WritebackSpec(name="tiny", marker=RunMarker("TinyRun"),
                         targets=[PropertyTarget("t", "Thing", "thing_id", "tiny_")])
    assert isinstance(spec.targets, tuple) and spec.customer_keys == {"Thing": "thing_id"}
    assert spec.master_constraints == (("TinyRun", "run_id"),)


ENGINE = Path(__file__).resolve().parents[2] / "lab" / "writeback"
# What `test_import_direction.py` keeps out of the core (the packs, the model examples), and the engine's own layering:
# it never reaches the API. `lab.adapters`, `lab.runs` and `lab.pipeline` are core since the fraud move, so in bounds.
OUT_OF_BOUNDS = ("lab.packs", "examples", "lab.api")
EXAMPLE_NAMES = ("Conversation", "Turn", "Action", "MapCluster", "ReplayStep", "NextActionRun", "ConversationCluster",
                 "IN_CLUSTER", "RECOMMENDED", "Account", "Alert", "RiskCommunity", "LabRun", "next_action_", "risk_")


def _docstrings(tree: ast.AST) -> set[int]:
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                found.add(id(first.value))
    return found


def test_the_engine_imports_no_pack_nothing_fraud_bound_and_names_no_example_label():
    modules = sorted(ENGINE.glob("*.py"))
    assert len(modules) >= 7
    for path in modules:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            for name in names:
                assert not any(name == b or name.startswith(b + ".") for b in OUT_OF_BOUNDS), f"{path.name} imports {name}"
        docs = _docstrings(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
                assert not any(n in node.value for n in EXAMPLE_NAMES), f"{path.name}:{node.lineno} names {node.value!r}"
