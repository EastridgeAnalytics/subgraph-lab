"""What the core's routes and the packs' routes and tools share. Each is thin: check, call the lab's own function, shape
the answer.

The core keeps the shell: the run id check, the lab's state, opening a run of the default pack (`lab.packs.default_hook`),
the manifests, resume, run status, and the person's door to the push. A pack's own work is in its `api/ops.py` (the
fraud example's in `lab.packs.fraud.api.ops`); nothing here is a second version of any of it. Routes and tools both
come through here, so a person and an agent get the same answer and the same refusal.

Rules kept here:
- A run id is checked against the id pattern before it touches a path.
- Work that writes to a run (`push`, a review, a disposition, a search, `score`) claims the run with
  `worker.exclusive` first, and only then reads its manifest, so it never runs beside the worker or another
  request on the same run. Work that only reads takes a `RunView`, which never opens the manifest (`view.py`).
- `push` refuses without `confirm=True` before it opens anything. `apply` refuses again, as its first act.
- `push` is a person's door: the REST route, which the app and `python -m lab push` call. The `apply_push` tool is
  `request_push`, which by default records that an agent asked and sends nothing (decision 54).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from lab.api.connection import ConnectionState
from lab.api.errors import ApiError, BadRunId, NotFound
from lab.api.relate_server import RelateServer
from lab.api.view import read_manifest
from lab.api.worker import Worker
from lab.common.store import list_runs, run_paths
from lab.contracts.api import PushResult, RunStarted
from lab.contracts.manifest import RunManifest, StepStatus, now_iso
from lab.packs import default_hook

RUN_ID = re.compile(r"^run-\d{8}T\d{6}Z-[0-9a-z]{1,16}$")  # lab.common.ids.run_id: run-20261112T214500Z-1a2b3c


@dataclass
class LabState:
    """What one running lab holds: the worker, the Relate server it supervises, and the session's connection."""

    worker: Worker
    relate: RelateServer | None = None
    connection: ConnectionState = field(default_factory=ConnectionState)


# ---- runs ------------------------------------------------------------------------------------------------------
def check_run_id(run_id: str) -> str:
    """The id if it has the shape of a run id, else a 400. Nothing else touches a path before this."""
    if not RUN_ID.fullmatch(run_id or ""):
        raise BadRunId("a run id looks like run-20261112T214500Z-1a2b3c")
    return run_id


def load_run(run_id: str):
    """The run with its manifest, for work that writes to it: the default pack's `Run`. Claim it (`worker.exclusive`)
    before calling this."""
    check_run_id(run_id)
    run_class = default_hook("run", "Run")
    try:
        return run_class(run_id)
    except FileNotFoundError as e:
        raise NotFound(f"no run {run_id}") from e
    except (OSError, ValueError) as e:  # a manifest or recipe on disk that cannot be read is the lab's problem
        raise ApiError(500, f"run {run_id} cannot be read: {type(e).__name__}: {str(e)[:200]}") from e


def view_run(run_id: str):
    """The run as a read-only route needs it, the default pack's `RunView`: no manifest is opened."""
    check_run_id(run_id)
    view_class = default_hook("run", "RunView")
    try:
        return view_class(run_id)
    except FileNotFoundError as e:
        raise NotFound(f"no run {run_id}") from e
    except (OSError, ValueError) as e:
        raise ApiError(500, f"run {run_id} cannot be read: {type(e).__name__}: {str(e)[:200]}") from e


def load_manifest(run_id: str) -> RunManifest:
    """The manifest as saved, read so that it never blocks the worker's next save."""
    check_run_id(run_id)
    path = run_paths(run_id).manifest
    if not path.exists():
        raise NotFound(f"no run {run_id}")
    try:
        return read_manifest(path)
    except (OSError, ValueError) as e:
        raise ApiError(500, f"the manifest of {run_id} cannot be read: {type(e).__name__}: {str(e)[:200]}") from e


def list_manifests() -> list[RunManifest]:
    out = []
    for run_id in list_runs():  # newest first
        try:
            out.append(load_manifest(run_id))
        except Exception:  # noqa: BLE001 (a run that cannot be read is left out of the list, not the whole list)
            continue
    return out


def resume_run(state: LabState, run_id: str) -> RunStarted:
    view_run(run_id)
    state.worker.submit(run_id)  # already queued or running is fine: it carries on either way
    return RunStarted(run_id=run_id)


# ---- the push ----------------------------------------------------------------------------------------------------
def push(state: LabState, run_id: str, confirm: bool) -> PushResult:
    """`apply(run, confirm)`, the lab's only writer to the master graph. Without `confirm` it refuses first, writes nothing."""
    from lab.roundtrip.push import PushNotConfirmed

    if confirm is not True:
        raise PushNotConfirmed(
            f"push of {run_id} not confirmed: the push needs confirm=true after a person has seen the review. "
            "Nothing was sent."
        )
    check_run_id(run_id)
    with state.worker.exclusive(run_id):
        run = load_run(run_id)
        try:
            require_fresh_review(run)
            return run.apply_push(confirm=True)
        finally:
            run.close()


def request_push(state: LabState, run_id: str, confirm: bool) -> PushResult:
    """The `apply_push` tool (decision 54): an agent asks for the push, and a person confirms it in the app or with
    `python -m lab push RUN_ID --confirm`, both through `push`. With LAB_PERSON_CONFIRMS off it is `push` itself.

    It refuses as `push` does and in the same order: no confirm (before anything is opened), a bad or missing run, a run
    busy elsewhere, no review newer than the last thing staged (decision 37). Then it records the time on the manifest
    as `push_requested_at` and sends nothing to the master graph."""
    from lab.settings import get_settings

    if confirm is not True or not get_settings().person_confirms:
        return push(state, run_id, confirm)  # the same refusal without a confirm; with the setting off, the push
    check_run_id(run_id)
    with state.worker.exclusive(run_id):
        run = load_run(run_id)
        try:
            require_fresh_review(run)
            run.manifest.push_requested_at = now_iso()
            run.save()
        finally:
            run.close()
    return PushResult(
        run_id=run_id, pushed=False, waiting_for_person=True, entities=[],
        message=(f"Nothing was sent. The push of {run_id} waits for a person to confirm it: Review and push in the app "
                 f"(/review?run={run_id}), or `python -m lab push {run_id} --confirm`."),
    )


def require_fresh_review(run) -> None:
    """Decision 37 (A2): a push follows a review someone has seen, and nothing was staged after it."""
    from lab.contracts.manifest import StepStatus

    review, stage = run.manifest.step("review"), run.manifest.step("stage")
    if review.status is not StepStatus.DONE or not review.finished_at:
        raise ApiError(409, "open the review first: a push follows a dry run someone has seen. Nothing was sent.")
    if stage.finished_at and stage.finished_at > review.finished_at:
        raise ApiError(409, "something was staged after the review: open the review again before pushing. "
                            "Nothing was sent.")


# ---- the run's status --------------------------------------------------------------------------------------------
def run_status(run_id: str, wait_seconds: int = 0) -> RunManifest:
    """The manifest: what `run_status` returns while an agent waits on egress or score. With `wait_seconds`, it holds
    the answer until the run is no longer queued or running, or the time is up."""
    import time

    check_run_id(run_id)
    path = run_paths(run_id).manifest
    if not path.exists():
        raise NotFound(f"no run {run_id}")
    end = time.monotonic() + wait_seconds
    manifest = read_manifest(path)
    while manifest.status in (StepStatus.PENDING, StepStatus.RUNNING) and time.monotonic() < end:
        time.sleep(1.0)
        manifest = read_manifest(path)
    return manifest
