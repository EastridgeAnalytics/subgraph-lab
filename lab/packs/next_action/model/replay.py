"""Paired replay (page 09, "Learning", step 6): two policies on the same scenarios, conversation by conversation.

Page 09: "`sim.simulator.replay` runs each policy on the same scenarios with common random numbers, so where two policies
act alike the customer reacts alike, and every difference in a pair is the policies'. A pair's row holds both scorecards
and their difference. The scenarios come from `sim.writer.scenarios_from_frames` with the answer key: the simulator's
side, never the model's."

Best-path agreement: of the decision points where the conversation so far follows the best path, the share where the
policy's next action is the best path's next action. The first decision is always on the path, so this includes the
right first action; once a policy leaves the path its later decisions are not counted.

Each row keeps the replayed path itself: the actions, and the customer's reaction to each (`reactions`), so
`replay_steps` can give `artifacts/replay.parquet` its one row per replayed step (the frozen columns: `conversation_id`,
`split`, `step` from 1, `action_id`, `reaction`, `outcome`, `defeat`, `quality`).

The model track owns this file.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

import polars as pl

if TYPE_CHECKING:
    from lab.packs.next_action.contracts.sim import ConversationRecord, Policy, Scenario, ScorecardWeights

ROW_SCHEMA = {
    "conversation_id": pl.String, "pattern": pl.String, "outcome": pl.String, "defeat": pl.Boolean,
    "resolved": pl.Boolean, "abandoned": pl.Boolean, "good_end": pl.Boolean, "quality": pl.Float64,
    "quality_oracle": pl.Float64, "turns": pl.Int64, "right_first_action": pl.Boolean, "on_path_points": pl.Int64,
    "on_path_matches": pl.Int64, "actions": pl.List(pl.String), "reactions": pl.List(pl.String),
}
STEP_SCHEMA = {"conversation_id": pl.String, "split": pl.String, "step": pl.Int64, "action_id": pl.String,
               "reaction": pl.String, "outcome": pl.String, "defeat": pl.Boolean, "quality": pl.Float64}


def on_path(actions: list[str], best: list[str]) -> tuple[int, int]:
    """(decision points on the best path, of which the policy took the best path's next action)."""
    points = matches = 0
    for t, a in enumerate(actions):
        if t >= len(best) or actions[:t] != best[:t]:
            break
        points += 1
        matches += int(a == best[t])
    return points, matches


def score_rows(scenarios: list[Scenario], records: list[ConversationRecord], best_paths: dict[str, list[str]],
               weights: ScorecardWeights) -> list[dict[str, Any]]:
    from lab.packs.next_action.sim.scorecard import score

    rows = []
    for sc, r in zip(scenarios, records, strict=True):
        best = best_paths[sc.scenario_id]
        card = score(r, sc, best, weights, survey_rate=0.0, repeat_contact_7d=False)
        actions = [t.action_id for t in r.turns]
        reactions = [t.reaction for t in r.turns]
        points, matches = on_path(actions, best)
        rows.append({
            "conversation_id": sc.scenario_id, "pattern": sc.pattern, "outcome": card.outcome, "defeat": card.defeat,
            "resolved": card.outcome == "resolved", "abandoned": card.outcome == "abandoned",
            "good_end": card.outcome == "resolved" or (card.outcome == "handed_off" and card.handoff_required),
            "quality": card.quality, "quality_oracle": card.quality_oracle, "turns": card.turns,
            "right_first_action": card.right_first_action, "on_path_points": points, "on_path_matches": matches,
            "actions": actions, "reactions": reactions,
        })
    return rows


def run_policy(scenarios: list[Scenario], policy: Policy, *, max_turns: int,
               best_paths: dict[str, list[str]] | None = None, weights: ScorecardWeights | None = None) -> pl.DataFrame:
    """One policy on the scenarios: one scored row per scenario, in scenario order."""
    from lab.packs.next_action.contracts.sim import ScorecardWeights
    from lab.packs.next_action.sim import truth
    from lab.packs.next_action.sim.simulator import replay

    best_paths = best_paths or {sc.scenario_id: truth.best_path(sc.true_cause) for sc in scenarios}
    records = replay(scenarios, policy, max_turns=max_turns)
    rows = score_rows(scenarios, records, best_paths, weights or ScorecardWeights.load())
    return pl.DataFrame(rows, schema=ROW_SCHEMA, orient="row")


def replay_steps(df: pl.DataFrame, split: str) -> pl.DataFrame:
    """One policy's scored rows (`run_policy`) as one row per replayed step: the frozen columns of
    `artifacts/replay.parquet`, the conversation's outcome, defeat and quality repeated on each of its steps."""
    out = []
    for r in df.select("conversation_id", "actions", "reactions", "outcome", "defeat", "quality").to_dicts():
        for i, (action, reaction) in enumerate(zip(r["actions"], r["reactions"], strict=True), start=1):
            out.append({"conversation_id": r["conversation_id"], "split": split, "step": i, "action_id": action,
                        "reaction": reaction, "outcome": r["outcome"], "defeat": r["defeat"], "quality": r["quality"]})
    return pl.DataFrame(out, schema=STEP_SCHEMA, orient="row")


def pair(a: pl.DataFrame, b: pl.DataFrame, a_name: str = "a", b_name: str = "b") -> pl.DataFrame:
    """Two policies' rows side by side, with the differences b minus a."""
    keep = ["conversation_id", "pattern", "outcome", "defeat", "quality", "quality_oracle", "turns"]
    left = a.select(keep).rename({c: f"{a_name}_{c}" for c in keep[2:]})
    right = b.select(keep).rename({c: f"{b_name}_{c}" for c in keep[2:]}).drop("pattern")
    out = left.join(right, on="conversation_id", how="inner", maintain_order="left")
    return out.with_columns(
        (pl.col(f"{b_name}_quality") - pl.col(f"{a_name}_quality")).alias("diff_quality"),
        (pl.col(f"{b_name}_defeat").cast(pl.Int64) - pl.col(f"{a_name}_defeat").cast(pl.Int64)).alias("diff_defeat"),
        (pl.col(f"{b_name}_turns") - pl.col(f"{a_name}_turns")).alias("diff_turns"),
    )


def paired(scenarios: list[Scenario], a: Policy, b: Policy, *, max_turns: int) -> pl.DataFrame:
    """One row per scenario: conversation_id, pattern, then each policy's outcome, defeat, quality, quality_oracle,
    turns, and the differences b minus a."""
    ra = run_policy(scenarios, a, max_turns=max_turns)
    rb = run_policy(scenarios, b, max_turns=max_turns)
    return pair(ra, rb, "a", "b")
