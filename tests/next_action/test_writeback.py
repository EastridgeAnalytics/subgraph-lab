"""The pack's doors to the lab's write-back engine, without a Neo4j (page 09, "What goes back"): nothing is touched
without a confirm, a missing customer key stops the push before anything is sent, a request only records the ask, the
review of an empty run says "map the run first", and every error answers with the status it always had."""
from __future__ import annotations

from contextlib import contextmanager

import pytest

from lab.contracts.manifest import PushEntity
from lab.packs.next_action.contracts.manifest import NextActionRunSpec
from lab.packs.next_action.run import NextActionRun
from lab.packs.next_action.writeback import push, retract, review, tables
from lab.packs.next_action.writeback.spec import next_action_spec
from lab.settings import reload_settings
from lab.writeback import push as engine_push
from lab.writeback import review as engine_review
from tests.next_action.test_writeback_stage import graph, points, tree


@pytest.fixture
def run(data_dir, tmp_path) -> NextActionRun:
    from lab.mapping.pipeline import POINTS_FILE, TREE_FILE

    r = NextActionRun.create(NextActionRunSpec(source="frames", frames_dir=str(tmp_path)), data_dir=data_dir)
    r.paths.artifacts.mkdir(parents=True, exist_ok=True)
    points().write_parquet(r.paths.artifacts / POINTS_FILE)
    tree().write_parquet(r.paths.artifacts / TREE_FILE)
    tables.stage_map(r)
    tables.stage_paths(r, graph())
    r.close()
    yield r
    r.close()


def reviewed(run: NextActionRun) -> NextActionRun:
    """A review on record, newer than the last thing staged, as a person's push needs (decision 37)."""
    run.manifest.start("review")
    run.manifest.finish("review", {"entities": 1})
    run.save()
    return run


def boom(*a, **k):
    raise AssertionError("nothing may run before the confirm check")


@contextmanager
def no_session(*a, **k):
    yield object()


def plan() -> list[PushEntity]:
    return [PushEntity(entity="Conversation", total=4, batches=1), PushEntity(entity="MapCluster", total=4, batches=1),
            PushEntity(entity="(MapCluster)-[:HAS_MEMBER]->(Conversation)", kind="relationship", total=4, batches=1)]


@pytest.mark.parametrize("confirm", [False, None, "true", 1, "yes"])
def test_apply_request_and_retract_without_the_json_true_touch_nothing(run, monkeypatch, confirm):
    for target in ("lab.writeback.push.relate_call", "lab.writeback.push.neo4j_session",
                   "lab.writeback.push.credentials_file", "lab.writeback.retract.neo4j_session",
                   "lab.writeback.review.relate_dry_run", "subprocess.run"):
        monkeypatch.setattr(target, boom)
    before = run.paths.manifest.read_bytes()
    with pytest.raises(push.NextActionPushNotConfirmed, match="Nothing was sent"):
        push.apply(run, confirm)
    with pytest.raises(push.NextActionPushNotConfirmed, match="Nothing was touched"):
        retract.retract(run, confirm)
    with pytest.raises(push.NextActionPushNotConfirmed):
        push.request(run, confirm)
    assert run.paths.manifest.read_bytes() == before


def test_the_retract_command_without_confirm_prints_the_refusal_and_exits_1(data_dir, tmp_path, monkeypatch, capsys):
    """A person who forgets `--confirm` reads the refusal and how to run it again, with no traceback."""
    from lab.packs.next_action.__main__ import main

    monkeypatch.setattr("lab.writeback.retract.neo4j_session", boom)
    r = NextActionRun.create(NextActionRunSpec(source="frames", frames_dir=str(tmp_path)), data_dir=data_dir)
    r.close()
    before = r.paths.manifest.read_bytes()
    assert main(["retract", r.id]) == 1
    out, err = capsys.readouterr()
    assert out == "" and err.startswith(f"retract of {r.id} not confirmed: ")
    assert "Nothing was touched." in err and "Run again with --confirm" in err and "Traceback" not in err
    assert r.paths.manifest.read_bytes() == before


def test_a_missing_customer_key_stops_the_push_before_anything_is_sent(run, monkeypatch):
    calls = []
    reviewed(run)
    monkeypatch.setattr(engine_push, "dry_run", lambda r, s, settings, with_text: (plan(), ""))
    monkeypatch.setattr(engine_push, "neo4j_session", no_session)
    monkeypatch.setattr(engine_push, "missing_customer_keys",
                        lambda r, s, settings, session: {"Conversation": ["CV-00009"], "Turn": [], "Action": []})
    monkeypatch.setattr(engine_push, "master_state", lambda r, s, settings, session: ({}, {}))
    monkeypatch.setattr(engine_push, "ensure_master_constraints", lambda *a, **k: calls.append("constraints"))
    monkeypatch.setattr(engine_push, "relate_call", lambda *a, **k: calls.append("relate"))
    result = push.apply(run, True)
    assert result.pushed is False and "1 Conversation keys" in result.message and "CV-00009" in result.message
    assert calls == [] and run.manifest.step("push").status.value == "failed" and run.manifest.push == []


def test_a_push_without_a_fresh_review_is_refused(run, monkeypatch):
    from lab.api.errors import as_api_error
    from lab.writeback import ReviewNeeded

    monkeypatch.setattr(engine_push, "dry_run", boom)
    with pytest.raises(ReviewNeeded) as e:
        push.apply(run, True)
    assert as_api_error(e.value).status == 409


def test_a_request_records_the_ask_and_sends_nothing(run, monkeypatch):
    monkeypatch.setenv("LAB_PERSON_CONFIRMS", "1")
    reload_settings()
    monkeypatch.setattr(engine_push, "apply", boom)
    reviewed(run)
    result = push.request(run, True)
    assert result.pushed is False and result.waiting_for_person and result.entities == []
    assert "python -m lab.packs.next_action push" in result.message and "--confirm" in result.message
    run.reload()
    assert run.manifest.push_requested_at


def test_a_request_with_the_setting_off_is_the_push(run, monkeypatch):
    monkeypatch.setenv("LAB_PERSON_CONFIRMS", "0")
    reload_settings()
    seen = []
    monkeypatch.setattr(engine_push, "apply", lambda r, spec, confirm=False: seen.append((spec.name, confirm)) or "pushed")
    assert push.request(run, True) == "pushed" and seen == [("next action", True)]
    reload_settings()


def test_the_review_selects_the_labels_the_push_store_holds(run):
    # nothing of the replay or the recommendations is staged: ReplayStep, Turn and Action are not given to relate
    assert engine_review.selector(run, next_action_spec(run)) == ["Conversation", "MapCluster"]
    run.close()


def test_the_review_answers_in_the_packs_shape(run, monkeypatch):
    from lab.writeback.review import Review

    got = Review(run_id=run.id, plan=plan(), plan_text="text", staged={"cluster": 4},
                 missing_on_master={"Conversation": 0, "Turn": 0, "Action": 0}, conflicts={},
                 constraints_to_create=["MapCluster.cluster_key"])
    monkeypatch.setattr(engine_review, "preview", lambda r, spec: got)
    out = review.preview(run)
    assert type(out).__name__ == "NextActionReview" and out.plan == plan() and out.staged == {"cluster": 4}
    assert out.missing_on_master == {"Conversation": 0, "Turn": 0, "Action": 0} and out.push_requested_at is None


def test_the_pack_errors_answer_as_they_always_have(data_dir, tmp_path):
    from lab.api.errors import as_api_error
    from lab.packs.next_action.mapping.pipeline import NothingMapped

    empty = NextActionRun.create(NextActionRunSpec(source="frames", frames_dir=str(tmp_path)), data_dir=data_dir)
    with pytest.raises(review.NothingStaged, match="map the run first") as e:
        review.preview(empty)
    assert as_api_error(e.value).status == 409
    assert as_api_error(NothingMapped("x")).status == 409
    assert as_api_error(push.NextActionPushNotConfirmed("x")).status == 400
    assert as_api_error(review.NextActionReviewError("x")).status == 502
