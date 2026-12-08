"""One pack run, step by step, stopping before the push (page 09, "One run"). The push waits for a person.

| Step | Owner | Calls | Relate's part |
|---|---|---|---|
| pull | data | `graphdata.pull.pull(run)` | `relate pull --query` into the fresh run store, or `frames`, recorded as such |
| frames | data | `graphdata.frames.read_graph(run.store())` | every frame is read from the run store through Arrow |
| embed, map | map | `mapping.pipeline.map_run(run)` | reads the run store; stages the map and the logged paths into the push store |
| dataset, train | model | `model.train.train(run)` | reads the run store |
| evaluate | model | `model.evaluate.evaluate(run)` | none: the simulator replays the held-out scenarios (`artifacts/replay.parquet`) |
| recommend | model | `model.recommend.stage_recommendations(run)` | stages the recommendations and the replayed paths into the push store |
| review | write-back | `writeback.review.preview(run)`, the lab's engine | `relate push --dry-run` on the push store |
| push | write-back | `writeback.push.apply(run, confirm=True)`, a person's confirm | `relate push` from the push store, `NextActionRun` last |

Each track's function records its own steps on the manifest, with counts, and `relate[step]`. This module orders them and
marks a step failed when a function raised before recording it. `evaluate` needs the answer key, so a run whose spec names
no generator folder records that step as skipped, with the reason, and goes on.

`submit` is what `next_action_run` and `POST /api/next-action/runs` call: it makes the run, marks it running, and runs `run_all` on one
background thread under the pack's own claim (`api.ops.claim`), so the caller gets the run id at once and polls
`next_action_status`. One pack run at a time: a second is refused with 409 while one is running, never queued. The push is never
part of it: it waits for a person (decision 54). The director owns this file.
"""
from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from lab.common.log import get_logger
from lab.contracts.manifest import StepStatus, now_iso
from lab.packs.next_action.contracts.api import NextActionRunOut
from lab.packs.next_action.contracts.manifest import NextActionRunSpec
from lab.packs.next_action.run import NextActionRun

log = get_logger("packs.next_action.pipeline")


def _frames(run: NextActionRun) -> dict[str, int]:
    from lab.packs.next_action.graphdata.frames import read_graph

    run.manifest.start("frames")
    run.save()
    counts = read_graph(run.store()).counts()
    run.manifest.finish("frames", counts)
    run.manifest.relate["frames"] = "every label and relationship read from the run's Relate store through Arrow"
    run.save()
    return counts


def _evaluate(run: NextActionRun) -> Any:
    from lab.packs.next_action.model.evaluate import evaluate

    folder = run.spec.frames_dir
    if not folder or not (Path(folder) / "answer_key.parquet").is_file():
        step = run.manifest.step("evaluate")
        step.status, step.finished_at = StepStatus.SKIPPED, now_iso()
        step.note = ("no answer key: the run's spec names no generator folder (frames_dir), so the held-out scenarios "
                     "cannot be replayed")
        run.manifest.relate["evaluate"] = "none: skipped, no answer key"
        run.save()
        return None
    return evaluate(run)


def step_names(spec: NextActionRunSpec) -> list[str]:
    """The steps a run's spec asks for, in order. The push is never one of them."""
    return ["pull", "frames", *(["map"] if spec.map else []), *(["train", "evaluate", "recommend"] if spec.learn else []),
            "review"]


def steps(run: NextActionRun) -> list[tuple[str, Callable[[], Any]]]:
    """The steps this run's spec asks for, in order, each with the call that does it."""
    from lab.packs.next_action.graphdata.pull import pull
    from lab.packs.next_action.mapping.pipeline import map_run
    from lab.packs.next_action.model.recommend import stage_recommendations
    from lab.packs.next_action.model.train import train
    from lab.packs.next_action.writeback.review import preview

    calls: dict[str, Callable[[], Any]] = {
        "pull": lambda: pull(run), "frames": lambda: _frames(run), "map": lambda: map_run(run),
        "train": lambda: train(run), "evaluate": lambda: _evaluate(run),
        "recommend": lambda: stage_recommendations(run), "review": lambda: preview(run),
    }
    return [(name, calls[name]) for name in step_names(run.spec)]


def run_all(run: NextActionRun) -> NextActionRun:
    """Run every step that is not done yet, in order. A failure is recorded on the manifest and raised; when every step
    has run, the manifest says done and when."""
    for name, call in steps(run):
        if run.manifest.step(name).status in (StepStatus.DONE, StepStatus.SKIPPED):
            continue
        try:
            call()
        except NotImplementedError as e:
            run.reload()
            run.manifest.fail(name, f"not built yet: {e}")
            run.save()
            raise
        except Exception as e:
            run.reload()
            if run.manifest.step(name).status is not StepStatus.FAILED:
                run.manifest.fail(name, f"{type(e).__name__}: {e}"[:500])
                run.save()
            raise
        finally:
            run.close()
        run.reload()
    run.manifest.status, run.manifest.finished_at = StepStatus.DONE, now_iso()
    run.save()
    return run


_RUNNING: dict[str, threading.Thread] = {}
_RUNNING_LOCK = threading.Lock()


def running() -> str | None:
    """The pack run this process is running now, if any."""
    with _RUNNING_LOCK:
        for rid, thread in list(_RUNNING.items()):
            if thread.is_alive():
                return rid
            _RUNNING.pop(rid)
    return None


def submit(state: Any, spec: NextActionRunSpec, data_dir: Path | None = None) -> NextActionRunOut:
    """Make a run and start it on a background thread; answer at once with its id. The caller polls `next_action_status`.
    Refused with 409 while another pack run is running in this process."""
    from lab.api.errors import ApiError
    from lab.packs.next_action.api.ops import claim

    with _RUNNING_LOCK:
        busy = next((rid for rid, t in _RUNNING.items() if t.is_alive()), None)
        if busy:
            raise ApiError(409, f"next-best-action run {busy} is running; one pack run at a time. Poll next_action_status and "
                                "try again when it is done")
        run = NextActionRun.create(spec, data_dir=data_dir)
        run.manifest.status = StepStatus.RUNNING
        run.save()

        def work() -> None:
            try:
                with claim(run.id):
                    run_all(run)
            except Exception as e:  # noqa: BLE001 (recorded on the manifest by run_all; the thread must not die loudly)
                log.warning("next-best-action run %s stopped: %s", run.id, e)
            finally:
                run.close()

        thread = threading.Thread(target=work, name=f"next-action-{run.id}", daemon=True)
        _RUNNING[run.id] = thread
        thread.start()
    return NextActionRunOut(run_id=run.id, status="queued")
