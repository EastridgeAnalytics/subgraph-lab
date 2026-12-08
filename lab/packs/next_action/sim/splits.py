"""Train, test and the walk-through holdout (page 09, "Splits"). By conversation, in time order: the earliest
`1 - LAB_NEXT_ACTION_TEST_SHARE` train, the rest test, and from the test period a named holdout of LAB_NEXT_ACTION_HOLDOUT conversations
chosen so that every planted pattern appears. Test and holdout conversations are never in the training graph.
The data track owns this file; the `splits` frame is the contract.
"""
from __future__ import annotations

import polars as pl

from lab.packs.next_action.contracts.frames import FRAMES
from lab.packs.next_action.contracts.sim import Scenario

PATTERN_ORDER = ("P1", "P2", "P3", "P4", "P5", "decoy")


def assign_splits(scenarios: list[Scenario], *, test_share: float, holdout: int) -> pl.DataFrame:
    """The `splits` frame. `scenarios` are in time order (as `make_scenarios` returns them)."""
    n = len(scenarios)
    cut = n - max(1, round(n * test_share))
    later = scenarios[cut:]
    chosen: list[Scenario] = []
    for _ in range(2):  # the two latest conversations of each pattern, so a walk-through can compare a pair
        for p in PATTERN_ORDER:
            hit = next((s for s in reversed(later) if s.pattern == p and s not in chosen), None)
            if hit is not None and len(chosen) < holdout:
                chosen.append(hit)
    for s in reversed(later):  # then the latest others
        if len(chosen) >= min(holdout, len(later)):
            break
        if s not in chosen:
            chosen.append(s)
    names = {s.scenario_id: f"H{i:02d}-{s.pattern}" for i, s in
             enumerate(sorted(chosen, key=lambda s: s.scenario_id), start=1)}
    rows = []
    for rank, s in enumerate(scenarios, start=1):
        split = "holdout" if s.scenario_id in names else ("test" if rank > cut else "train")
        rows.append({"conversation_id": s.scenario_id, "split": split, "holdout_name": names.get(s.scenario_id),
                     "time_rank": rank})
    return pl.DataFrame(rows, schema=FRAMES["splits"].polars_schema(), orient="row").sort("conversation_id")
