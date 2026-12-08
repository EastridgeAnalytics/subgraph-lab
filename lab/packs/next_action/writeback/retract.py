"""Retract a pack run from the master graph, over Bolt (page 09, "What goes back"): the lab's write-back engine's
retract with the pack's spec.

`retract(run, confirm=True)` undoes one run's writes and nothing else, in the engine's order: the run's `NextActionRun`
first (so a run half taken back never looks whole); the `RECOMMENDED` relationships whose `next_action_run_id` is the
run; the run's `MapCluster` and `ReplayStep` nodes, `DETACH DELETE`, which takes `SPLITS_INTO`, `HAS_MEMBER`,
`HAS_REPLAY_STEP`, `REPLAY_NEXT` and `REPLAY_CHOSE` with them; then every `map_*` and `next_action_*` property from the
conversations the run stamped. It never deletes a customer node or a customer relationship, and refuses unless
`confirm is True`, before it opens a connection.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from lab.packs.next_action.run import NextActionRun
    from lab.writeback.retract import RetractResult


def retract(run: NextActionRun, confirm: bool = False) -> RetractResult:
    from lab.packs.next_action.writeback.spec import next_action_spec
    from lab.writeback import retract as engine

    return engine.retract(run, next_action_spec(run), confirm)


__all__ = ["retract"]
