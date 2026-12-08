"""What the engine needs from a run, the errors it raises, and the checks every door shares.

`WritebackRun` is all the engine asks of a run: an id, its folder (the push store and the staged copies), a manifest
whose steps it records and saves, the push store's writable connection, and a way to close it so `relate` can open the
store. The lab's `Run` and the next-best-action pack's run both fit.

Every error subclasses a base in `lab.common.errors`, so `lab.api.errors.as_api_error` answers it with one status and
imports nothing from here:

| Error | Base | Status |
|---|---|---|
| `WritebackNotConfirmed`, `WritebackRetractNotConfirmed` | `NotConfirmed` (through the round trip's `PushNotConfirmed`) | 400 |
| `NothingStaged` | `NothingStaged` (a `RunNotReady`) | 409 |
| `ReviewNeeded` | `RunNotReady` | 409 |
| `StagedError` (the round trip's) | `InvalidStaged` | 422 |
| `WritebackError` | `UpstreamFailed` (through the round trip's `PushError`) | 502 |
"""
from __future__ import annotations

from typing import Any, Protocol

from lab.common.errors import NothingStaged as CoreNothingStaged
from lab.common.errors import RunNotReady
from lab.common.store import RunPaths
from lab.contracts.manifest import StepStatus
from lab.roundtrip.push import PushError, PushNotConfirmed
from lab.roundtrip.retract import RetractNotConfirmed


class WritebackRun(Protocol):
    """A run as the write-back engine sees it."""

    id: str
    paths: RunPaths  # `push_store` and `staged` are read
    manifest: Any  # a `lab.contracts.manifest.RunManifest`, or a subclass; a `relate: dict` on it is filled when present

    def push_store(self) -> Any:
        """The push store's writable connection, opened on first use."""

    def close(self) -> None:
        """Close the run's connections, so `relate` can open the push store."""

    def save(self) -> None:
        """Write the manifest."""


class WritebackError(PushError):
    """A review or a push stopped before it could say anything more useful (502)."""


class NothingStaged(WritebackError, CoreNothingStaged):
    """There is nothing in the push store to review or push (409)."""


class ReviewNeeded(RunNotReady):
    """A push, or an agent's request for one, came without a review newer than the last thing staged (409, decision
    37). Nothing was sent."""


class WritebackNotConfirmed(PushNotConfirmed):
    """`apply` or `request` without `confirm=True`. Nothing was touched (400)."""


class WritebackRetractNotConfirmed(WritebackNotConfirmed, RetractNotConfirmed):
    """`retract` without `confirm=True`. Nothing was touched (400)."""


def require_fresh_review(run: WritebackRun) -> None:
    """Decision 37: a push follows a review someone has seen, and nothing was staged after it."""
    review, stage = run.manifest.step("review"), run.manifest.step("stage")
    if review.status is not StepStatus.DONE or not review.finished_at:
        raise ReviewNeeded(f"open the review of {run.id} first: a push follows a dry run someone has seen. "
                           "Nothing was sent.")
    if stage.finished_at and stage.finished_at > review.finished_at:
        raise ReviewNeeded(f"something was staged in {run.id} after the review: open the review again before pushing. "
                           "Nothing was sent.")


__all__ = ["NothingStaged", "ReviewNeeded", "WritebackError", "WritebackNotConfirmed", "WritebackRetractNotConfirmed",
           "WritebackRun", "require_fresh_review"]
