"""The seed loader's guard (page 09, "Loading the seed"; decision 59), against a fake `read` and no Neo4j, and the loader's
statements. The live load (twice, the second creating nothing) is in `test_loader_live.py`."""
from __future__ import annotations

import pytest

from lab.packs.next_action.contracts.graph import (
    CUSTOMER_LABELS,
    OWN_LABELS,
    PAYMENTS_NAMES,
    RELS,
    SEED_LABEL,
    WRITE_TYPES,
)
from lab.packs.next_action.sim.loader import (
    LABELS,
    TYPES,
    Refused,
    check_target,
    constraint_statements,
    merge_node,
    merge_rel,
)

FP = "a" * 64


class FakeDb:
    """The four reads the guard makes, answered with their real meaning over a small in-memory graph."""

    def __init__(self, nodes: list[list[str]] = (), rels: list[str] = (), markers: list[str] = ()):
        self.nodes, self.rels, self.markers, self.asked = list(nodes), list(rels), list(markers), []

    def __call__(self, query: str, **params) -> list[dict]:
        self.asked.append(query)
        assert not any(w in query.upper() for w in ("CREATE", "MERGE", "SET ", "DELETE")), "the guard only reads"
        if "NextActionSeed" in query:
            return [{"fingerprint": m} for m in self.markers]
        if "labels(n)" in query:
            odd = [n for n in self.nodes if not (len(n) == 1 and n[0] in params["labels"])]
            return [{"n": len(odd), "labels": [list(n) for n in odd[:5]]}]
        if "type(r)" in query:
            odd = [r for r in self.rels if r not in params["types"]]
            return [{"n": len(odd), "types": odd[:5]}]
        return [{"n": len(self.nodes)}]


def test_an_empty_database_passes():
    assert check_target(FakeDb(), FP) == "empty"


def test_this_seed_passes_and_so_does_this_seed_after_a_run_was_pushed():
    nodes = [[label] for label in (*CUSTOMER_LABELS, SEED_LABEL)]
    assert check_target(FakeDb(nodes, [r.type for r in RELS], [FP]), FP) == "this seed"
    after_a_run = [*nodes, *([label] for label in OWN_LABELS)]
    assert check_target(FakeDb(after_a_run, [*(r.type for r in RELS), *WRITE_TYPES], [FP]), FP) == "this seed"
    assert {"MapCluster", "ReplayStep", "NextActionRun", "NextActionSeed"} <= set(LABELS)
    assert {"SPLITS_INTO", "HAS_MEMBER", "RECOMMENDED", "HAS_REPLAY_STEP", "REPLAY_NEXT", "REPLAY_CHOSE"} <= set(TYPES)
    assert not {"ConversationCluster", "IN_CLUSTER"} & (set(LABELS) | set(TYPES))  # retired


@pytest.mark.parametrize("label", ["Account", "Device", "Email", "Address", "Phone", "TX", "Alert", "RiskCommunity", "LabRun"])
def test_a_payments_label_is_refused(label):
    db = FakeDb([["Customer"], [label]], [], [FP])
    with pytest.raises(Refused, match="labels that are not this pack's"):
        check_target(db, FP)


def test_a_node_with_two_labels_or_an_unknown_label_is_refused():
    with pytest.raises(Refused, match="not this pack's"):
        check_target(FakeDb([["Customer", "Account"]], [], [FP]), FP)
    with pytest.raises(Refused, match="not this pack's"):
        check_target(FakeDb([["Gadget"]], [], [FP]), FP)


def test_an_unknown_relationship_type_is_refused():
    with pytest.raises(Refused, match="relationships of types"):
        check_target(FakeDb([["Customer"]], ["USES_DEVICE"], [FP]), FP)


def test_another_seed_is_refused_and_so_is_data_without_a_marker():
    with pytest.raises(Refused, match="another seed"):
        check_target(FakeDb([["Customer"], [SEED_LABEL]], [], ["b" * 64]), FP)
    with pytest.raises(Refused, match="another seed"):
        check_target(FakeDb([["Customer"], [SEED_LABEL]], [], [FP, "c" * 64]), FP)
    with pytest.raises(Refused, match="no NextActionSeed marker"):
        check_target(FakeDb([["Customer"]], [], []), FP)


def test_the_guard_never_writes_and_its_names_are_the_packs_and_not_the_payments():
    db = FakeDb([["Customer"]], [], [FP])
    check_target(db, FP)
    assert len(db.asked) == 4
    assert not PAYMENTS_NAMES & (set(LABELS) | set(TYPES))


def test_the_statements_merge_on_the_key_and_create_constraints_if_not_exists():
    assert all("IF NOT EXISTS" in s and "IS UNIQUE" in s for s in constraint_statements())
    assert len(constraint_statements()) == len(CUSTOMER_LABELS) + 4  # the pack's three labels and the seed marker
    assert "MERGE (n:Conversation {conversation_id: r.key}) ON CREATE SET n += r.props" in merge_node("Conversation")
    rel = merge_rel(next(r for r in RELS if r.type == "TOOK"))
    assert "MATCH (a:Turn {turn_id: r.s})" in rel and "MATCH (b:Action {action_id: r.e})" in rel
    assert "MERGE (a)-[:TOOK]->(b)" in rel


def test_the_command_prints_a_refusal_and_exits_2_without_a_traceback(monkeypatch, tmp_path, capsys):
    """As the bank's loader does: the reason on stderr, nothing on stdout, exit 2."""
    import lab.packs.next_action.sim.loader as loader
    from lab.packs.next_action.__main__ import main

    def refuse(frames, alongside=None):
        raise Refused("39565 nodes with labels that are not this pack's, such as Account")

    monkeypatch.setattr(loader, "load", refuse)
    assert main(["load", "--frames", str(tmp_path)]) == 2
    out, err = capsys.readouterr()
    assert out == "" and err.startswith("Refused: 39565 nodes with labels that are not this pack's")
    assert "Nothing was written." in err and "Traceback" not in err
    assert main(["load", "--frames", str(tmp_path), "--alongside", "fraud"]) == 2
    assert "beside the fraud example's seed" in capsys.readouterr().err
