"""One database for both examples, opt-in (the join's section 4; decisions 52 and 59, narrowed by decision 84): each seed
loader is as strict as ever by default, and with `--alongside` accepts the other example's exact labels and
relationship types, its write-backs included; the next-action example's data is accepted only with its `NextActionSeed`
marker. The two loaders name each other's labels in literal lists (the examples never import each other); these tests
hold the lists to each example's own. The live check is in `test_loader_live.py`."""
from __future__ import annotations

from pathlib import Path

import pytest

from lab.packs.fraud.generator import load as fraud_load
from lab.packs.next_action.sim import loader as na_load

FP = "a" * 64


@pytest.fixture(scope="module")
def fraud_folder(tmp_path_factory) -> Path:
    from lab.packs.fraud.generator.model import build
    from lab.packs.fraud.generator.writer import write

    out = tmp_path_factory.mktemp("fraud-seed")
    write(build("small", 42), out, "small", 42)
    return out


def fraud_keys(folder: Path) -> dict[str, list[str]]:
    keys = fraud_load.keys()
    return {label: [r[key] for r in fraud_load.rows(folder, fraud_load.NODE_FILES[label])][:2] for label, key in
            keys.items()}


class FakeDb:
    """The reads both guards make, answered over a small in-memory graph of (label, key value) nodes and typed links."""

    def __init__(self, nodes=(), rels=(), markers=()):
        self.nodes, self.rels, self.markers, self.asked = list(nodes), list(rels), list(markers), []

    def __call__(self, query: str, **params) -> list[dict]:
        self.asked.append(query)
        assert not any(w in query.upper() for w in ("CREATE", "MERGE", "SET ", "DELETE")), "a guard only reads"
        labels = [n[0] for n in self.nodes]
        if "NextActionSeed" in query and "fingerprint" in query:
            return [{"fingerprint": m} for m in self.markers]
        if "NextActionSeed" in query:
            return [{"n": len(self.markers)}]
        if "NOT (size(labels(n)) = 1" in query:
            odd = [x for x in labels if x not in params["labels"]]
            return [{"n": len(odd), "labels": [[x] for x in odd[:5]]}]
        if "type(r)" in query:
            odd = [r for r in self.rels if r not in params["types"]]
            return [{"n": len(odd), "types": odd[:5]}]
        if "labels(n)[0] IN $labels" in query:
            return [{"n": sum(1 for x in labels if x in params["labels"])}]
        if "IS NULL OR NOT" in query:  # the fraud guard's key check, one label at a time
            label = query.split("(n:")[1].split(")")[0]
            return [{"n": sum(1 for x, k in self.nodes if x == label and (k is None or k not in params["keys"]))}]
        return [{"n": len(self.nodes) + len(self.markers)}]


def fraud_graph(folder: Path) -> tuple[list, list]:
    nodes = [(label, k) for label, ks in fraud_keys(folder).items() for k in ks]
    return nodes + [("Alert", None), ("RiskCommunity", None), ("LabRun", None)], [
        *fraud_load.REL_FILES, "ALERT_ON", "IN_RISK_COMMUNITY"]


def next_action_graph() -> tuple[list, list]:
    nodes = [(label, None) for label in na_load.LABELS if label != "NextActionSeed"]
    return nodes, list(na_load.TYPES)


# ---- the literal lists are each example's own ------------------------------------------------------------------------
def test_each_loader_names_the_other_examples_labels_and_types_exactly():
    from lab.packs.fraud.contracts import graph as fraud_graph_names

    assert set(na_load.FRAUD_LABELS) == {*fraud_load.NODE_FILES, fraud_graph_names.ALERT_LABEL,
                                         fraud_graph_names.COMMUNITY_LABEL, fraud_graph_names.LABRUN_LABEL}
    assert set(na_load.FRAUD_TYPES) == {*fraud_load.REL_FILES, fraud_graph_names.ALERT_ON, fraud_graph_names.IN_COMMUNITY}
    assert set(fraud_load.NEXT_ACTION_LABELS) == set(na_load.LABELS)
    assert set(fraud_load.NEXT_ACTION_TYPES) == set(na_load.TYPES)
    assert fraud_load.NEXT_ACTION_MARKER == na_load.SEED_LABEL


# ---- the next-action loader --------------------------------------------------------------------------------------------
def test_the_next_action_loader_is_strict_by_default(fraud_folder):
    nodes, rels = fraud_graph(fraud_folder)
    with pytest.raises(na_load.Refused, match="not this pack's"):
        na_load.check_target(FakeDb(nodes, rels), FP)


def test_alongside_fraud_the_next_action_loader_accepts_the_bank_and_its_write_backs(fraud_folder):
    nodes, rels = fraud_graph(fraud_folder)
    assert na_load.check_target(FakeDb(nodes, rels), FP, "fraud") == "alongside fraud"
    mine, my_rels = next_action_graph()
    assert na_load.check_target(FakeDb([*nodes, *mine], [*rels, *my_rels], [FP]), FP, "fraud") == "this seed"
    with pytest.raises(na_load.Refused, match="no NextActionSeed marker"):  # its own data needs its marker
        na_load.check_target(FakeDb([*nodes, ("Conversation", None)], rels), FP, "fraud")
    with pytest.raises(na_load.Refused, match="another seed"):
        na_load.check_target(FakeDb([*nodes, *mine], [*rels, *my_rels], ["b" * 64]), FP, "fraud")
    with pytest.raises(na_load.Refused, match="not this pack's"):
        na_load.check_target(FakeDb([*nodes, ("Gadget", None)], rels), FP, "fraud")
    with pytest.raises(na_load.Refused, match="relationships of types"):
        na_load.check_target(FakeDb(nodes, [*rels, "KNOWS"]), FP, "fraud")
    with pytest.raises(ValueError, match="fraud"):
        na_load.check_target(FakeDb(), FP, "payments")


# ---- the fraud loader --------------------------------------------------------------------------------------------------
def test_the_fraud_loader_is_strict_by_default(fraud_folder):
    nodes, rels = fraud_graph(fraud_folder)
    mine, my_rels = next_action_graph()
    seed_only = [n for n in nodes if n[0] in fraud_load.NODE_FILES]
    assert fraud_load.check_target(FakeDb(seed_only, list(fraud_load.REL_FILES)), fraud_folder) == "seed only"
    with pytest.raises(fraud_load.Refused, match="other labels"):
        fraud_load.check_target(FakeDb([*seed_only, *mine], [*fraud_load.REL_FILES, *my_rels], [FP]), fraud_folder)


def test_alongside_next_action_the_fraud_loader_accepts_its_seed_only_with_its_marker(fraud_folder):
    nodes, rels = fraud_graph(fraud_folder)
    seed_only = [n for n in nodes if n[0] in fraud_load.NODE_FILES]
    mine, my_rels = next_action_graph()
    seed_types = list(fraud_load.REL_FILES)
    db = FakeDb([*seed_only, *mine, ("NextActionSeed", None)], [*seed_types, *my_rels], [FP])
    assert fraud_load.check_target(db, fraud_folder, "next_action") == "alongside next_action"
    assert fraud_load.check_target(FakeDb([*mine, ("NextActionSeed", None)], my_rels, [FP]), fraud_folder,
                                   "next_action") == "alongside next_action"  # only the next-action seed so far
    with pytest.raises(fraud_load.Refused, match="no NextActionSeed marker"):
        fraud_load.check_target(FakeDb([*seed_only, *mine], [*seed_types, *my_rels]), fraud_folder, "next_action")
    with pytest.raises(fraud_load.Refused, match="not one of this seed's"):  # its own keys are still checked
        fraud_load.check_target(FakeDb([*seed_only, ("Account", "ACC-NOT-MINE"), *mine, ("NextActionSeed", None)],
                                       [*seed_types, *my_rels], [FP]), fraud_folder, "next_action")
    with pytest.raises(fraud_load.Refused, match="other labels"):  # the fraud write-backs: not the seed's, as before
        fraud_load.check_target(FakeDb(nodes, rels), fraud_folder, "next_action")
    with pytest.raises(ValueError, match="next_action"):
        fraud_load.check_target(FakeDb(), fraud_folder, "fraud")
