"""The pack's push (page 09, "What goes back"; decisions 54 and 60): the lab's write-back engine with the pack's spec.

`apply(run, confirm)` refuses unless `confirm is True`, as its first act, before anything is opened. Then the engine:
nothing staged is a 409, a push needs a review newer than the last thing staged (decision 37), the dry run again; rows
relate would skip, a customer key the master graph lacks or a key of the pack's own another run holds stop it before
anything is sent; the pack's own constraints on the master graph (`MapCluster.cluster_key`, `ReplayStep.step_key`,
`NextActionRun.run_id`, IF NOT EXISTS, nothing on a customer label); `relate push --labels` over what the push store
holds; then `NextActionRun` as its own push, last. A push that stops records what landed and a second apply resumes.
Only when the Query API cannot be reached does the same write go over Bolt, recorded with its reason.

`request(run, confirm)` is what the `next_action_apply_push` tool calls: with LAB_PERSON_CONFIRMS on (the default) it
records `push_requested_at` and sends nothing; a person confirms with the pack's push route or
`python -m lab.packs.next_action push RUN_ID --confirm`. With the setting off it is `apply`.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from lab.writeback import WritebackNotConfirmed

if TYPE_CHECKING:
    from lab.contracts.api import PushResult
    from lab.packs.next_action.run import NextActionRun

NextActionPushNotConfirmed = WritebackNotConfirmed  # 400: nothing was sent, or nothing was touched


def apply(run: NextActionRun, confirm: bool = False) -> PushResult:
    from lab.packs.next_action.writeback.spec import next_action_spec
    from lab.writeback import push

    return push.apply(run, next_action_spec(run), confirm)  # the spec is plain values; the engine refuses first


def request(run: NextActionRun, confirm: bool = False) -> PushResult:
    from lab.packs.next_action.writeback.spec import next_action_spec
    from lab.writeback import push

    return push.request(run, next_action_spec(run), confirm)


__all__ = ["NextActionPushNotConfirmed", "apply", "request"]
