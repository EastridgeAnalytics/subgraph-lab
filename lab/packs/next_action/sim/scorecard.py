"""The scorecard (page 09, "The scorecard"): one row per conversation, from its record, its scenario and the answer key.

`quality` uses only what a help desk can see, and goes into the graph. `quality_oracle`, `right_first_action` and
`path_efficiency` need the answer key and stay in Parquet (decision 63). The weights are the owner's
(`ScorecardWeights`, `lab/packs/next_action/scorecard.yaml`). STUB: the data track owns this file; the columns are the contract.
"""
from __future__ import annotations

from lab.packs.next_action.contracts.sim import ConversationRecord, Scenario, Scorecard, ScorecardWeights
from lab.packs.next_action.sim import rng


def outcome_key(record: ConversationRecord) -> str:
    if record.outcome == "handed_off":
        return "handed_off_required" if record.handoff_required else "handed_off_not_required"
    return record.outcome


def is_defeat(record: ConversationRecord) -> bool:
    """Asked for a person, or a hand-off that policy did not require. A required hand-off is not defeat."""
    return record.outcome == "asked_for_person" or (record.outcome == "handed_off" and not record.handoff_required)


def counts(record: ConversationRecord) -> tuple[int, int, int]:
    """Turns, clarifying questions, and repeated actions (an action other than a question taken a second time)."""
    actions = [t.action_id for t in record.turns]
    questions = actions.count("ask_clarifying")
    repeats = sum(1 for i, a in enumerate(actions) if a != "ask_clarifying" and a in actions[:i])
    return len(actions), questions, repeats


def quality(record: ConversationRecord, w: ScorecardWeights) -> float:
    turns, questions, repeats = counts(record)
    value = (w.outcome_value[outcome_key(record)]
             - w.turn_penalty * max(0, turns - w.free_turns)
             - w.question_penalty * max(0, questions - w.free_questions)
             - w.repeat_penalty * repeats)
    return round(100 * min(1.0, max(0.0, value)), 4)


def score(record: ConversationRecord, scenario: Scenario, best_path: list[str], w: ScorecardWeights, *,
          survey_rate: float, repeat_contact_7d: bool) -> Scorecard:
    turns, questions, repeats = counts(record)
    q = quality(record, w)
    good_end = record.outcome == "resolved" or (record.outcome == "handed_off" and record.handoff_required)
    efficiency = round(min(1.0, len(best_path) / turns), 4) if good_end and turns else 0.0
    first = bool(record.turns) and record.turns[0].action_id == best_path[0]
    oracle = round(w.oracle_quality_weight * q + 100 * (w.oracle_first_action_weight * first
                                                        + w.oracle_efficiency_weight * efficiency), 4)
    bias = w.survey_bias.get(record.outcome, 1.0)
    answers = rng.draw(scenario.seed, "survey") < survey_rate * bias
    csat = None
    if answers:
        noise = (rng.draw(scenario.seed, "csat") - 0.5) * 1.4
        csat = int(min(5, max(1, round(1 + 4 * q / 100 + noise))))
    return Scorecard(
        conversation_id=record.conversation_id, policy=record.policy, outcome=record.outcome, defeat=is_defeat(record),
        handoff_required=record.handoff_required, turns=turns, clarifying_questions=questions,
        repeated_actions=repeats, right_first_action=first, path_efficiency=efficiency, quality=q,
        quality_oracle=oracle, csat=csat, repeat_contact_7d=repeat_contact_7d,
    )
