"""What the pack's routes and MCP tools do (page 09, "Routes and tools"). Each is thin: check, call the track's function,
shape the answer. A person and an agent get the same answer and the same refusal, as in `lab.api.ops`.

Rules kept here, as the lab keeps them:
- A run id is checked against the lab's id pattern (`lab.api.ops.check_run_id`) before it touches a path.
- Work that writes to a run claims it first (`claim`), and a second writer is refused, not queued.
- The push refuses without the JSON boolean `true` before anything is opened (decision 50), and needs a review newer than
  the last thing staged (`lab.api.ops.require_fresh_review`, decision 37). The tool asks; a person confirms (decision 54).
- A step a track has not built yet answers 501 "not built yet"; a missing map library answers 503 with the install
  command. Neither is ever a 500.

The director owns this file; each function delegates to the track that owns the work.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, TypeVar

from lab.api.errors import ApiError, NotFound
from lab.api.ops import check_run_id, require_fresh_review
from lab.contracts.api import PushResult
from lab.contracts.manifest import StepStatus
from lab.packs.next_action.contracts.api import (
    NextActionMapIn,
    NextActionMapOut,
    NextActionRecommendIn,
    NextActionRecommendOut,
    NextActionReview,
    NextActionRunIn,
    NextActionRunOut,
)
from lab.packs.next_action.contracts.manifest import NextActionManifest
from lab.packs.next_action.run import NextActionRun, list_next_action_runs

T = TypeVar("T")
EXTRA = ("sklearn", "umap")
_HELD: set[str] = set()
_LOCK = threading.Lock()


class NotBuilt(ApiError):
    def __init__(self, detail: str):
        super().__init__(501, f"not built yet: {detail}")


class ExtraMissing(ApiError):
    def __init__(self, module: str):
        super().__init__(503, f"the next-best-action pack needs the map libraries ({module} is missing): "
                              "run `uv sync`")


def built[T](call: Callable[[], T]) -> T:
    """Run a track's function; a stub's NotImplementedError is a 501, a missing map library a 503."""
    try:
        return call()
    except NotImplementedError as e:
        raise NotBuilt(str(e) or "this step") from e
    except ModuleNotFoundError as e:
        if (e.name or "").split(".")[0] in EXTRA:
            raise ExtraMissing(e.name or "a module") from e
        raise


@contextmanager
def claim(run_id: str) -> Iterator[None]:
    """One writer per pack run. A second is refused with 409, never queued behind the first."""
    with _LOCK:
        if run_id in _HELD:
            raise ApiError(409, f"next-best-action run {run_id} is in use; try again when it is done")
        _HELD.add(run_id)
    try:
        yield
    finally:
        with _LOCK:
            _HELD.discard(run_id)


def load_run(run_id: str) -> NextActionRun:
    check_run_id(run_id)
    try:
        return NextActionRun(run_id)
    except FileNotFoundError as e:
        raise NotFound(f"no next-best-action run {run_id}") from e


def newest_with(step: str) -> NextActionRun:
    for rid in list_next_action_runs():
        run = NextActionRun(rid)
        if run.manifest.step(step).status is StepStatus.DONE:
            return run
    raise NotFound(f"no next-best-action run has finished its {step} step yet")


# ---- the tools and routes ------------------------------------------------------------------------------------------
def start(state: Any, request: NextActionRunIn) -> NextActionRunOut:
    from lab.packs.next_action.pipeline import submit

    return built(lambda: submit(state, request.spec))


def status(run_id: str, wait_seconds: int = 0) -> NextActionManifest:
    run = load_run(run_id)
    end = time.monotonic() + wait_seconds
    while run.manifest.status is StepStatus.RUNNING and time.monotonic() < end:
        time.sleep(0.5)
        run.reload()
    return run.manifest


def map_out(request: NextActionMapIn) -> NextActionMapOut:
    from lab.packs.next_action.mapping.pipeline import map_out as track

    run = load_run(request.run_id) if request.run_id else newest_with("map")
    return built(lambda: track(run))


def recommend(request: NextActionRecommendIn) -> NextActionRecommendOut:
    from lab.packs.next_action.model.recommend import recommend as track

    run = load_run(request.run_id) if request.run_id else newest_with("train")
    return built(lambda: track(run, request))


def review(run_id: str) -> NextActionReview:
    from lab.packs.next_action.writeback.review import preview

    run = load_run(run_id)
    with claim(run_id):
        try:
            return built(lambda: preview(run))
        finally:
            run.close()


def push(run_id: str, confirm: bool) -> PushResult:
    """A person's door: the REST route and `python -m lab.packs.next_action push RUN_ID --confirm`."""
    from lab.packs.next_action.writeback.push import apply

    if confirm is not True:
        raise ApiError(400, f"push of {run_id} not confirmed: the push needs confirm=true after a person has seen the "
                            "review. Nothing was sent.")
    run = load_run(run_id)
    with claim(run_id):
        try:
            require_fresh_review(run)
            return built(lambda: apply(run, True))
        finally:
            run.close()


def request_push(run_id: str, confirm: bool) -> PushResult:
    """The `next_action_apply_push` tool (decision 54): asks, and a person confirms; with LAB_PERSON_CONFIRMS off it pushes."""
    from lab.packs.next_action.writeback.push import request
    from lab.settings import get_settings

    if confirm is not True or not get_settings().person_confirms:
        return push(run_id, confirm)
    run = load_run(run_id)
    with claim(run_id):
        try:
            require_fresh_review(run)
            return built(lambda: request(run, True))
        finally:
            run.close()


# ---- the screen's reads (api/screen.py): no claim, nothing written --------------------------------------------------
def runs_list():
    from lab.packs.next_action.api import screen

    return screen.runs_list()


def map_points(run_id: str):
    from lab.packs.next_action.api import screen

    return built(lambda: screen.map_points(load_run(run_id)))


def map_tree(run_id: str):
    from lab.packs.next_action.api import screen

    return built(lambda: screen.map_tree(load_run(run_id)))


def conversations(run_id: str, split: str):
    from lab.packs.next_action.api import screen

    return built(lambda: screen.conversations(load_run(run_id), split))


def conversation(run_id: str, conversation_id: str):
    from lab.packs.next_action.api import screen

    return built(lambda: screen.conversation(load_run(run_id), conversation_id))


def slice_estimate(request):
    from lab.packs.next_action.api import slice as na_slice

    return built(lambda: na_slice.estimate(request))
