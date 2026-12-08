"""A run's steps, one after another, stopping before the push (page 00, "The loop"): the generic loop.

A pack says which steps a run wants and what each one does, and calls `run_steps`; the worker reaches the default pack's
`pipeline.resume` through `lab.packs`. The loop carries on from the first wanted step that is not done, records a
failure on the manifest and raises it, and marks the steps the run does not want as skipped. The push is never a step:
it waits for a person, through the pack's `apply_push(confirm=True)`.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from lab.contracts.manifest import StepStatus


def run_steps(run: Any, wanted: Sequence[str], do: Callable[[Any, str], object], steps: Sequence[str], *,
              until: str | None = None, before: Callable[[Any, str], object] | None = None,
              skipped_note: str) -> Any:
    """Run every step of `wanted` that is not done, in order, with `do(run, step)`, stopping after `until` when it is
    given (decision 38). `before(run, step)`, when given, runs first, outside the failure record. Then every step of
    `steps` that `wanted` leaves out and that is still pending is skipped with `skipped_note`, and the run is done:
    what was asked for is done, and the push waits for a person."""
    todo = list(wanted)
    if until is not None and until in todo:
        todo = todo[: todo.index(until) + 1]
    for step in todo:
        run.reload()
        if run.manifest.step(step).status is StepStatus.DONE:
            continue
        if before is not None:
            before(run, step)
        try:
            do(run, step)
        except Exception as e:
            run.reload()
            if run.manifest.step(step).status is not StepStatus.FAILED:
                run.manifest.fail(step, f"{type(e).__name__}: {e}"[:500])
                run.save()
            raise
    for step in steps:
        if step not in wanted and run.manifest.step(step).status is StepStatus.PENDING:
            run.manifest.step(step).status = StepStatus.SKIPPED
            run.manifest.step(step).note = skipped_note
    run.manifest.status = StepStatus.DONE  # what was asked for is done; the push waits for a person
    run.save()
    return run
