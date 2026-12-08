"""The write-back engine's review and push without a Neo4j (`lab/writeback/review.py`, `push.py`): stand-ins for `relate
push` and for the master graph's Bolt session (`wb_fakes` in this folder's conftest). Nothing is touched without the
JSON boolean `true`; an agent only asks; a push needs a fresh review; skipped rows, missing customer keys and another
run's keys stop it before anything is sent; the marker goes last; a stopped push resumes; the Bolt fallback runs only
when relate cannot reach the Query API."""
from __future__ import annotations

import json

import polars as pl
import pytest

from lab.api.errors import as_api_error
from lab.contracts.manifest import PushEntity, StepStatus
from lab.roundtrip.stage import StagedError
from lab.settings import reload_settings
from lab.writeback import (
    NothingStaged,
    ReviewNeeded,
    WritebackError,
    WritebackNotConfirmed,
    push,
    retract,
    review,
    stage,
)


@pytest.fixture
def staged(wb_run, wb_spec, wb_frames, wb_stage_all):
    wb_stage_all(wb_run, wb_spec, wb_frames(wb_run.id))
    wb_run.close()
    return wb_run


def boom(*a, **k):
    raise AssertionError("nothing may run before the confirm check")


NODES = ["Conversation", "MapCluster", "ReplayStep", "Action", "Turn"]
RELS = ["(Conversation)-[:HAS_REPLAY_STEP]->(ReplayStep)", "(MapCluster)-[:HAS_MEMBER]->(Conversation)",
        "(Turn)-[:RECOMMENDED]->(Action)", "(ReplayStep)-[:REPLAY_CHOSE]->(Action)",
        "(ReplayStep)-[:REPLAY_NEXT]->(ReplayStep)", "(MapCluster)-[:SPLITS_INTO]->(MapCluster)"]


# ---- the gate --------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("confirm", [False, None, "true", 1, "yes"])
def test_without_the_json_true_nothing_is_touched(staged, wb_spec, monkeypatch, confirm):
    for target in ("lab.roundtrip.push.relate_cli", "lab.writeback.push.neo4j_session", "lab.writeback.push.credentials_file",
                   "lab.writeback.retract.neo4j_session", "lab.writeback.review.neo4j_session", "subprocess.run",
                   "lab.writeback.review.counts_of", "lab.writeback.push.counts_of"):
        monkeypatch.setattr(target, boom)
    before = staged.paths.manifest.read_bytes()
    with pytest.raises(WritebackNotConfirmed, match="Nothing was sent"):
        push.apply(staged, wb_spec, confirm)
    with pytest.raises(WritebackNotConfirmed, match="Nothing was sent"):
        push.request(staged, wb_spec, confirm)
    with pytest.raises(WritebackNotConfirmed, match="Nothing was touched"):
        retract.retract(staged, wb_spec, confirm)
    assert staged.paths.manifest.read_bytes() == before


def test_an_agents_request_records_the_ask_and_sends_nothing(staged, wb_spec, wb_fakes, monkeypatch):
    relate, session = wb_fakes.patch(monkeypatch, wb_fakes.Relate(), wb_fakes.Session())
    review.preview(staged, wb_spec)
    monkeypatch.setattr(push, "apply", boom)
    result = push.request(staged, wb_spec, True)
    assert not result.pushed and result.waiting_for_person and result.entities == []
    assert f"python -m lab.packs.next_action push {staged.id} --confirm" in result.message
    assert staged.manifest.push_requested_at and relate.real_pushes == [] and session.writes() == []
    assert review.preview(staged, wb_spec).push_requested_at == staged.manifest.push_requested_at


def test_with_person_confirms_off_a_request_is_the_push(staged, wb_spec, monkeypatch):
    monkeypatch.setenv("LAB_PERSON_CONFIRMS", "0")
    reload_settings()
    seen = []
    monkeypatch.setattr(push, "apply", lambda run, spec, confirm=False: seen.append(confirm) or "pushed")
    assert push.request(staged, wb_spec, True) == "pushed" and seen == [True]


def test_a_push_needs_a_review_newer_than_the_last_thing_staged(staged, wb_spec, wb_frames, wb_fakes, monkeypatch):
    relate, session = wb_fakes.patch(monkeypatch, wb_fakes.Relate(), wb_fakes.Session())
    with pytest.raises(ReviewNeeded, match="open the review"):
        push.apply(staged, wb_spec, True)
    with pytest.raises(ReviewNeeded):
        push.request(staged, wb_spec, True)
    review.preview(staged, wb_spec)
    stage.stage(staged, wb_spec, "conversation_map", wb_frames(staged.id)["conversation_map"].head(2))
    with pytest.raises(ReviewNeeded, match="staged in .* after the review"):
        push.apply(staged, wb_spec, True)
    assert relate.real_pushes == [] and session.writes() == []


def test_nothing_staged_is_a_409_and_the_errors_map_to_their_statuses(wb_run, wb_spec):
    with pytest.raises(NothingStaged) as e:
        review.preview(wb_run, wb_spec)
    assert as_api_error(e.value).status == 409
    assert as_api_error(ReviewNeeded("x")).status == 409
    assert as_api_error(WritebackNotConfirmed("x")).status == 400
    assert as_api_error(retract.WritebackRetractNotConfirmed("x")).status == 400
    assert as_api_error(WritebackError("x")).status == 502
    assert as_api_error(StagedError(["x"])).status == 422


# ---- the review ------------------------------------------------------------------------------------------------------
def test_the_review_lists_every_entity_and_counts_it_on_the_master_graph(staged, wb_spec, wb_fakes, monkeypatch):
    relate, session = wb_fakes.patch(monkeypatch, wb_fakes.Relate(), wb_fakes.Session())
    r = review.preview(staged, wb_spec)
    assert {e.entity for e in r.plan} == {*NODES, *RELS} and not any(e.skipped for e in r.plan)
    by = {e.entity: e for e in r.plan}
    assert by["Conversation"].total == 6 and by["Conversation"].updated == 6 and by["Conversation"].created == 0
    assert by["MapCluster"].created == 4 and by["(Turn)-[:RECOMMENDED]->(Action)"].created == 3
    assert by["(MapCluster)-[:SPLITS_INTO]->(MapCluster)"].created == 3
    assert r.missing_on_master == {"Conversation": 0, "Action": 0, "Turn": 0} and r.conflicts == {}
    assert r.constraints_to_create == ["MapCluster.cluster_key", "ReplayStep.step_key", "NextActionRun.run_id"]
    assert r.staged["cluster"] == 4 and r.push_requested_at is None
    assert "added by the lab" in r.plan_text and "no customer label gets a constraint" in r.plan_text
    flag, labels = relate.selector(relate.dry_runs[0])
    assert flag == "--labels" and labels == NODES
    assert session.writes() == [] and set(session.modes) == {"read"}  # a review only reads
    assert staged.manifest.step("review").status is StepStatus.DONE


def test_the_review_says_stop_for_a_missing_key_and_for_another_runs_key(staged, wb_spec, wb_frames, wb_fakes,
                                                                        monkeypatch):
    clusters = wb_frames(staged.id)["cluster"]["cluster_key"].to_list()
    session = wb_fakes.Session(missing={"Action": ["confirm_resolved"]},
                               taken={"MapCluster": {clusters[0]: "run-20261101T000000Z-other1"}})
    wb_fakes.patch(monkeypatch, wb_fakes.Relate(), session)
    r = review.preview(staged, wb_spec)
    assert r.missing_on_master["Action"] == 1 and r.conflicts == {"MapCluster": 1}
    assert "STOP: 1 Action keys" in r.plan_text and "STOP: 1 MapCluster keys" in r.plan_text
    by = {e.entity: e for e in r.plan}
    assert by["Action"].created == 1 and by["MapCluster"].created == 3


# ---- the push --------------------------------------------------------------------------------------------------------
def test_the_push_sends_every_label_then_the_marker_last(staged, wb_spec, wb_fakes, monkeypatch):
    relate, session = wb_fakes.patch(monkeypatch, wb_fakes.Relate(), wb_fakes.Session())
    review.preview(staged, wb_spec)
    result = push.apply(staged, wb_spec, True)
    assert result.pushed, result.message
    assert [relate.selector(c) for c in relate.real_pushes] == [("--labels", NODES), ("--labels", ["NextActionRun"])]
    assert [e.entity for e in result.entities][-1] == "NextActionRun" and all(e.landed for e in result.entities)
    made = [q for q, _ in session.writes() if q.startswith("CREATE CONSTRAINT")]
    assert made == [f"CREATE CONSTRAINT IF NOT EXISTS FOR (n:{label}) REQUIRE n.{key} IS UNIQUE"
                    for label, key in (("MapCluster", "cluster_key"), ("ReplayStep", "step_key"),
                                       ("NextActionRun", "run_id"))]  # own labels only, never a customer label
    assert staged.manifest.step("push").status is StepStatus.DONE and staged.manifest.routes["push"].value == "relate"
    assert "NextActionRun" in result.message and "written last" in result.message


def test_the_marker_carries_the_examples_properties_and_keeps_its_time_when_nothing_changed(staged, wb_spec, wb_fakes,
                                                                                         monkeypatch):
    from lab.common.store import rows

    wb_fakes.patch(monkeypatch, wb_fakes.Relate(), wb_fakes.Session())
    review.preview(staged, wb_spec)
    push.apply(staged, wb_spec, True)
    marker = rows(staged.push_store(), "MATCH (n:NextActionRun) RETURN properties(n) AS p")[0]["p"]
    staged.close()
    assert marker["run_id"] == staged.id and marker["model_hash"] == "m-1" and marker["params"] == '{"seed":7}'
    assert marker["route_push"] == "relate" and json.loads(marker["counts"])["cluster"] == 4
    monkeypatch.setattr("lab.writeback.push.iso_utc", lambda: "2031-01-01T00:00:00Z")
    push.apply(staged, wb_spec, True)
    again = rows(staged.push_store(), "MATCH (n:NextActionRun) RETURN properties(n) AS p")[0]["p"]
    assert again == marker  # pushing twice changes nothing, the marker's finished_at included


def test_rows_relate_would_skip_stop_the_push_before_anything_is_sent(staged, wb_spec, wb_fakes, monkeypatch):
    relate, session = wb_fakes.patch(monkeypatch, wb_fakes.Relate(), wb_fakes.Session())
    review.preview(staged, wb_spec)
    skipping = [PushEntity(entity="Conversation", total=6, skipped=2, batches=1)]
    monkeypatch.setattr(push, "dry_run", lambda run, spec, settings, with_text: (skipping, ""))
    result = push.apply(staged, wb_spec, True)
    assert not result.pushed and "would skip" in result.message
    assert relate.real_pushes == [] and session.writes() == [] and staged.manifest.push == []


def test_a_missing_customer_key_stops_the_push_before_anything_is_sent(staged, wb_spec, wb_fakes, monkeypatch):
    relate, session = wb_fakes.patch(monkeypatch, wb_fakes.Relate(), wb_fakes.Session(missing={"Turn": ["T-2"]}))
    review.preview(staged, wb_spec)
    result = push.apply(staged, wb_spec, True)
    assert not result.pushed and "1 Turn keys" in result.message and "T-2" in result.message
    assert relate.real_pushes == [] and session.writes() == []  # not even a constraint
    assert staged.manifest.step("push").status is StepStatus.FAILED and staged.manifest.push == []


def test_another_runs_keys_stop_the_push_before_anything_is_sent(staged, wb_spec, wb_frames, wb_fakes, monkeypatch):
    rec = stage.relationship_key(staged.id, "T-2", "look_up_device")
    session = wb_fakes.Session(taken={"RECOMMENDED": {rec: "run-20261101T000000Z-other1"}})
    relate, _ = wb_fakes.patch(monkeypatch, wb_fakes.Relate(), session)
    review.preview(staged, wb_spec)
    result = push.apply(staged, wb_spec, True)
    assert not result.pushed and "under another run" in result.message
    assert relate.real_pushes == [] and session.writes() == []


def test_a_stopped_push_resumes_with_what_did_not_land_and_the_marker_last(staged, wb_spec, wb_fakes, monkeypatch):
    relate, session = wb_fakes.patch(monkeypatch, wb_fakes.Relate(fail_at="ReplayStep"), wb_fakes.Session())
    review.preview(staged, wb_spec)
    first = push.apply(staged, wb_spec, True)
    assert not first.pushed and "batch 1 of ReplayStep" in first.message and "Apply again" in first.message
    landed = {e.entity: e.landed for e in staged.manifest.push}
    assert landed["Conversation"] and landed["MapCluster"] and not landed["ReplayStep"] and not landed["NextActionRun"]
    assert "An earlier push of this run stopped" in review.preview(staged, wb_spec).plan_text

    healthy = wb_fakes.Relate()
    wb_fakes.patch(monkeypatch, healthy, session)
    second = push.apply(staged, wb_spec, True)
    assert second.pushed and second.resumed, second.message
    calls = [healthy.selector(c) for c in healthy.real_pushes]
    assert calls[0] == ("--labels", ["ReplayStep", "Action", "Turn"])  # only the labels that did not land
    # no relationship landed before the stop (relate sends nodes first), so every type goes by --types
    assert calls[1][0] == "--types" and set(calls[1][1]) == {"HAS_REPLAY_STEP", "HAS_MEMBER", "RECOMMENDED",
                                                             "REPLAY_CHOSE", "REPLAY_NEXT", "SPLITS_INTO"}
    assert calls[-1] == ("--labels", ["NextActionRun"]) and all(e.landed for e in second.entities)


def test_the_bolt_fallback_runs_only_when_relate_cannot_reach_the_query_api(staged, wb_spec, wb_fakes, monkeypatch):
    relate, session = wb_fakes.patch(monkeypatch, wb_fakes.Relate(unreachable=True), wb_fakes.Session())
    review.preview(staged, wb_spec)
    result = push.apply(staged, wb_spec, True)
    assert result.pushed, result.message
    m = staged.manifest
    assert m.routes["push"].value == "bolt" and m.fallbacks[-1].step == "push"
    assert "Query API unreachable" in m.fallbacks[-1].reason
    merges = [q for q, _ in session.writes() if q.startswith("UNWIND")]
    for label in NODES:
        assert any(f"MERGE (n:{label} " in q for q in merges), label
    assert any("MERGE (a)-[x:RECOMMENDED {next_action_rec_key: r.key}]->(b) SET x += r.props" in q for q in merges)
    assert any("MERGE (a)-[x:SPLITS_INTO]->(b)" in q for q in merges)
    assert any(q.startswith("MERGE (n:NextActionRun") for q, _ in session.writes())  # the marker, last, over Bolt
    assert len(relate.real_pushes) == 1  # relate was tried once, and never for the marker after it fell back
    assert all(e.landed for e in result.entities) and result.entities[-1].entity == "NextActionRun"


def test_a_failure_that_is_not_about_reaching_the_query_api_never_falls_back(staged, wb_spec, wb_fakes, monkeypatch):
    relate, session = wb_fakes.patch(monkeypatch, wb_fakes.Relate(fail_at="Conversation"), wb_fakes.Session())
    review.preview(staged, wb_spec)
    result = push.apply(staged, wb_spec, True)
    assert not result.pushed and "HTTP 400" in result.message
    assert "push" not in [f.step for f in staged.manifest.fallbacks]
    assert not [q for q, _ in session.writes() if q.startswith("UNWIND")]


def test_the_engine_is_generic_a_second_spec_on_another_label(wb_make_run, wb_item_spec, wb_item_frames, wb_stage_all,
                                                             wb_fakes, monkeypatch):
    run = wb_make_run("run-20261206T120000Z-wbitem")
    wb_stage_all(run, wb_item_spec, wb_item_frames(run.id))
    relate, session = wb_fakes.patch(monkeypatch, wb_fakes.Relate(), wb_fakes.Session())
    r = review.preview(run, wb_item_spec)
    assert {e.entity for e in r.plan} == {"Item", "MapCluster", "(MapCluster)-[:HAS_MEMBER]->(Item)",
                                          "(MapCluster)-[:SPLITS_INTO]->(MapCluster)"}
    assert r.missing_on_master == {"Item": 0}
    result = push.apply(run, wb_item_spec, True)
    assert result.pushed and [relate.selector(c) for c in relate.real_pushes] == [
        ("--labels", ["Item", "MapCluster"]), ("--labels", ["ItemMapRun"])]


def test_an_empty_relationship_kind_is_left_out_of_the_selector(wb_run, wb_spec, wb_frames):
    frames = wb_frames(wb_run.id)
    stage.stage(wb_run, wb_spec, "conversation_map", frames["conversation_map"])
    stage.stage(wb_run, wb_spec, "recommendation", frames["recommendation"].filter(pl.col("turn_id") == "T-9"))
    assert review.selector(wb_run, wb_spec) == ["Conversation"]  # no Turn, no Action: relate is not given them
