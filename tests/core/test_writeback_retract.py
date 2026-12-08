"""The write-back engine's retract without a Neo4j (`lab/writeback/retract.py`): the statements it sends, in order, the
properties it removes, and the manifest it leaves ready for another push."""
from __future__ import annotations

from lab.contracts.manifest import PushEntity, Route, StepStatus
from lab.writeback import retract


def test_the_retract_sends_the_specs_deletes_then_removes_each_targets_properties(wb_run, wb_spec, wb_fakes,
                                                                                 monkeypatch):
    session = wb_fakes.Session(marked={"Conversation": [
        ("CV-1", {"map_x": 1.0, "map_run_id": wb_run.id, "next_action_run_id": wb_run.id, "next_action_replay_path": "[]",
                  "outcome": "resolved"}),
        ("CV-2", {"map_x": 2.0, "map_run_id": wb_run.id, "outcome": "handoff"}),
    ]})
    wb_fakes.patch(monkeypatch, session=session)
    wb_run.manifest.push = [PushEntity(entity="Conversation", total=2, landed=True)]
    wb_run.manifest.routes["push"] = Route.RELATE
    wb_run.manifest.finish("push", {"rows": 2})

    result = retract.retract(wb_run, wb_spec, confirm=True)
    deletes = [q for q, _ in session.statements if "DELETE" in q]
    assert [q.split(")")[0] for q in deletes] == ["MATCH (n:NextActionRun", "MATCH (:Turn", "MATCH (n:MapCluster",
                                                  "MATCH (n:ReplayStep"]
    assert all(session.modes[i] == "write" for i, (q, _) in enumerate(session.statements) if "DELETE" in q)
    removes = [(q, p) for q, p in session.statements if " REMOVE " in q]
    assert len(removes) == 2
    assert removes[0][0].endswith("REMOVE n.map_run_id, n.map_x") and removes[0][1]["keys"] == ["CV-1", "CV-2"]
    assert removes[1][0].endswith("REMOVE n.next_action_replay_path, n.next_action_run_id")
    assert removes[1][1]["keys"] == ["CV-1"]
    assert not any("outcome" in q for q, _ in removes)  # the customer's own property stays
    assert result.cleaned == {"conversation_map": 2, "conversation_next_action": 1}
    assert result.properties["conversation_map"] == ["map_run_id", "map_x"]
    assert set(result.deleted) == {"NextActionRun", "(Turn)-[:RECOMMENDED]->(Action)", "MapCluster", "ReplayStep"}

    m = wb_run.manifest
    assert m.push == [] and "push" not in m.routes
    assert m.step("push").status is StepStatus.PENDING and m.step("push").note.startswith("retracted:")


def test_a_retract_with_nothing_to_take_back_changes_nothing_on_the_master_graph(wb_run, wb_item_spec, wb_fakes,
                                                                                monkeypatch):
    session = wb_fakes.Session()
    wb_fakes.patch(monkeypatch, session=session)
    result = retract.retract(wb_run, wb_item_spec, confirm=True)
    assert not [q for q, _ in session.statements if " REMOVE " in q]
    assert result.cleaned == {"item_map": 0} and all(n == 0 for n in result.deleted.values())
    assert [q.split(")")[0] for q, _ in session.statements if "DELETE" in q] == ["MATCH (n:ItemMapRun",
                                                                                 "MATCH (n:MapCluster"]
