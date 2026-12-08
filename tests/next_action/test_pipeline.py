"""The pack's whole run (page 09, "One run"): `next_action_run` queues it on a background thread and answers at once; the run
does pull, frames, map, train, evaluate, recommend and review in that order, each recorded on the manifest, and stops
before the push. One pack run at a time. A run with no answer key skips its evaluation and says why."""
from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("torch_geometric")

from fastapi.testclient import TestClient  # noqa: E402

from lab.api.app import create_app  # noqa: E402
from lab.api.ops import LabState  # noqa: E402
from lab.api.worker import Worker  # noqa: E402
from lab.contracts.manifest import StepStatus  # noqa: E402
from lab.packs.next_action import pipeline  # noqa: E402
from lab.packs.next_action.contracts.manifest import NextActionRunSpec  # noqa: E402
from lab.packs.next_action.run import NextActionRun  # noqa: E402
from lab.packs.next_action.sim.writer import generate  # noqa: E402
from lab.settings import reload_settings  # noqa: E402

LOCAL = "http://127.0.0.1"
ORDER = ("pull", "frames", "map", "train", "evaluate", "recommend", "review")


@pytest.fixture(scope="module")
def frames_dir(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("next-action-pipeline") / "frames"
    generate(out, "small")
    return out


@pytest.fixture
def pack_on(monkeypatch, data_dir):
    monkeypatch.setenv("LAB_PACKS", "fraud,next_action")
    monkeypatch.setenv("LAB_NEXT_ACTION_EPOCHS", "2")
    reload_settings()
    yield
    monkeypatch.delenv("LAB_PACKS", raising=False)
    monkeypatch.delenv("LAB_NEXT_ACTION_EPOCHS", raising=False)
    reload_settings()


def fake_review(run):
    """The review needs the master graph; here it only records its step, as the real one does."""
    run.manifest.start("review")
    run.manifest.finish("review", {"conversations": 1}, note="test: no master graph")
    run.save()


def test_next_action_run_queues_the_whole_run_and_it_lands_in_order(pack_on, frames_dir, monkeypatch):
    monkeypatch.setattr("lab.packs.next_action.writeback.review.preview", fake_review)
    c = TestClient(create_app(state=LabState(worker=Worker()), supervise=False), base_url=LOCAL)
    t0 = time.monotonic()
    r = c.post("/api/next-action/runs", json={"spec": {"source": "frames", "frames_dir": str(frames_dir)}})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "queued" and time.monotonic() - t0 < 5  # answers at once
    rid = r.json()["run_id"]
    end = time.monotonic() + 300
    while time.monotonic() < end:
        m = c.get(f"/api/next-action/runs/{rid}").json()
        if m["status"] != "running":
            break
        time.sleep(0.5)
    assert m["status"] == "done", m
    steps = {s["name"]: s for s in m["steps"]}
    assert all(steps[n]["status"] == "done" for n in ORDER), {n: steps[n]["status"] for n in ORDER}
    started = [steps[n]["started_at"] for n in ORDER]
    assert started == sorted(started)
    assert steps["push"]["status"] == "pending"  # the push waits for a person
    assert "pull" not in m["routes"] and m["relate"]["pull"].startswith("no: source is frames")
    assert m["model_hash"] and m["evaluation"] and m["finished_at"]
    assert steps["recommend"]["counts"]["recommendations"] > 0
    assert m["params"] and "next_action_seed" in m["params"]  # the run records its settings


def test_one_pack_run_at_a_time(pack_on, frames_dir, monkeypatch):
    gate = threading.Event()

    def blocked(run):
        gate.wait(30)
        return run

    monkeypatch.setattr(pipeline, "run_all", blocked)
    spec = NextActionRunSpec(source="frames", frames_dir=str(frames_dir))
    first = pipeline.submit(None, spec)
    try:
        assert pipeline.running() == first.run_id
        from lab.api.errors import ApiError

        with pytest.raises(ApiError) as refused:
            pipeline.submit(None, spec)
        assert refused.value.status == 409 and first.run_id in refused.value.detail
    finally:
        gate.set()
    end = time.monotonic() + 10
    while pipeline.running() and time.monotonic() < end:
        time.sleep(0.05)
    assert pipeline.running() is None


def test_a_run_without_an_answer_key_skips_its_evaluation(pack_on, tmp_path):
    run = NextActionRun.create(NextActionRunSpec(source="neo4j"))
    assert pipeline._evaluate(run) is None
    run.reload()
    step = run.manifest.step("evaluate")
    assert step.status is StepStatus.SKIPPED and "no answer key" in step.note


def test_lab_next_action_answers_is_the_default_answer_key_for_a_run_from_neo4j(data_dir, tmp_path, monkeypatch):
    """`LAB_NEXT_ACTION_ANSWERS` (unset by default) names the generator folder a run from Neo4j evaluates against when
    its spec names none, so a run started from the screen replays its held-out conversations. A spec's own folder wins;
    a run from frames is unchanged."""
    assert NextActionRun.create(NextActionRunSpec(source="neo4j")).spec.frames_dir is None
    monkeypatch.setenv("LAB_NEXT_ACTION_ANSWERS", str(tmp_path / "answers"))
    reload_settings()
    try:
        assert NextActionRun.create(NextActionRunSpec(source="neo4j")).spec.frames_dir == str(tmp_path / "answers")
        given = NextActionRun.create(NextActionRunSpec(source="neo4j", frames_dir=str(tmp_path / "mine")))
        assert given.spec.frames_dir == str(tmp_path / "mine")
        frames = NextActionRun.create(NextActionRunSpec(source="frames", frames_dir=str(tmp_path / "f")))
        assert frames.spec.frames_dir == str(tmp_path / "f")
    finally:
        monkeypatch.delenv("LAB_NEXT_ACTION_ANSWERS")
        reload_settings()
