"""The pack's review (page 09, "What goes back"): the dry run a person reads before anything is sent.

`preview(run)` is the lab's write-back engine's review (`lab.writeback.review.preview`) with the pack's spec:
`relate push --dry-run --json` (and the text form) over the labels the push store holds, and then, over Bolt and read
only, every customer key in the push store the master graph lacks (`Conversation`, `Turn`, `Action`; one stops the push,
decision 60), every key of the pack's own nodes another run holds, which of its own constraints the master graph lacks,
and the plan's created and updated counts. It records the `review` step and writes nothing anywhere else. It answers in
the pack's own shape, `NextActionReview`; `staged` is keyed by kind (`contracts/staged.py`).

A run with nothing staged is refused with 409 "map the run first", as it always has been.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from lab.writeback import NothingStaged as EngineNothingStaged
from lab.writeback import WritebackError

if TYPE_CHECKING:
    from lab.packs.next_action.contracts.api import NextActionReview
    from lab.packs.next_action.run import NextActionRun

NextActionReviewError = WritebackError  # a review or a push that stopped (502), as the engine says it


class NothingStaged(EngineNothingStaged):
    """There is nothing in the push store to review or push (409): map the run first."""


def require_staged(run: NextActionRun) -> dict[str, int]:
    """The staged counts by kind, or `NothingStaged` ("map the run first") when the push store holds nothing."""
    from lab.packs.next_action.writeback.spec import next_action_spec
    from lab.writeback.stage import staged_counts

    if not run.paths.push_store.exists():
        raise NothingStaged(f"nothing is staged for {run.id}: map the run first")
    try:
        counts = staged_counts(run, next_action_spec(run))
    finally:
        run.close()
    if not any(counts.values()):
        raise NothingStaged(f"nothing is staged for {run.id}: map the run first")
    return counts


def preview(run: NextActionRun) -> NextActionReview:
    from lab.packs.next_action.contracts.api import NextActionReview
    from lab.packs.next_action.writeback.spec import next_action_spec
    from lab.writeback import review

    require_staged(run)
    r = review.preview(run, next_action_spec(run))
    return NextActionReview(run_id=r.run_id, plan=r.plan, plan_text=r.plan_text, staged=r.staged,
                            missing_on_master=r.missing_on_master, push_requested_at=r.push_requested_at)


__all__ = ["NextActionReviewError", "NothingStaged", "preview", "require_staged"]
