"""The simulator's contracts (page 09, "The simulator"): a scenario, what an agent may see, a policy, and a conversation's
record and scorecard.

The rule these models keep: a `Policy` sees an `AgentView` and nothing else. The view never holds the true cause, the
customer's patience, the planted pattern or the outcome. The logged agent, the learned model, the lookup-table baseline
and the oracle all implement `choose(view) -> action_id`; the oracle is built from the answer key, which is how it knows
the best path without the view carrying it.

`simulate(scenario, policy) -> ConversationRecord` is deterministic for a scenario. Every random draw is a hash of
(scenario seed, step, action, purpose), so two policies that take the same action at the same step get the same reaction:
common random numbers, which is what makes a replay a paired comparison (decision 62).
"""
from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

import yaml
from pydantic import BaseModel, Field, model_validator

from lab.packs.next_action.contracts.graph import Outcome, Pattern, Reaction


class Scenario(BaseModel):
    """One conversation before any policy acts: who, which device, what they say, and the hidden truth."""

    scenario_id: str  # the conversation id
    seed: int  # the scenario's own seed; every draw in it hashes from this
    customer_id: str
    asset_id: str
    product_id: str
    family: str
    model_code: str
    firmware_id: str
    firmware_version: str
    stated_issue: str  # what the customer says
    detected_issue: str  # what the agent reads; usually the stated issue
    true_cause: str  # hidden
    pattern: Pattern  # hidden: which planted pattern this scenario exposes
    patience: int  # hidden: unhelpful steps the customer tolerates
    started_at: str  # UTC ISO-8601
    prior_contacts: int = 0  # the customer's conversations in the 30 days before this one; an agent can see it


class DeviceView(BaseModel):
    """The device, as the agent sees it once it has looked it up."""

    product_id: str
    family: str
    model_code: str
    firmware_version: str


class ViewTurn(BaseModel):
    action_id: str
    reaction: Reaction  # the customer's coarse reaction, which any agent sees


class AgentView(BaseModel):
    """Everything a policy may use at one decision point, and nothing else."""

    conversation_id: str
    step: int  # turns taken so far; 0 at the first decision
    detected_issue: str
    customer_id: str
    prior_contacts: int = 0
    device: DeviceView | None = None  # None until look_up_device has run
    history: list[ViewTurn] = Field(default_factory=list)
    allowed: list[str]  # the action mask: the actions whose preconditions hold now

    @model_validator(mode="after")
    def _step_is_history(self) -> AgentView:
        if self.step != len(self.history):
            raise ValueError(f"step {self.step} does not match {len(self.history)} turns of history")
        if not self.allowed:
            raise ValueError("an agent view needs at least one allowed action")
        return self


class Decision(BaseModel):
    """A choice with what an off-policy estimate needs: the probability the policy gave it, and whether it explored."""

    action_id: str
    propensity: float = Field(1.0, ge=0.0, le=1.0)
    explored: bool = False


@runtime_checkable
class Policy(Protocol):
    """`choose(view)` returns one of `view.allowed`. A policy may also define `decide(view) -> Decision`; the simulator
    uses it when present, so the logged agent's propensities reach the turns frame."""

    name: str

    def choose(self, view: AgentView) -> str: ...


class TurnRecord(BaseModel):
    index: int  # 1-based
    action_id: str
    article_id: str | None = None
    reaction: Reaction
    at: str  # UTC ISO-8601
    propensity: float = 1.0
    explored: bool = False


class ConversationRecord(BaseModel):
    """What one policy did in one scenario, and how it ended."""

    conversation_id: str
    policy: str
    turns: list[TurnRecord]
    outcome: Outcome
    handoff_required: bool  # the person who took a hand-off found that policy required it
    ended_at: str


class Scorecard(BaseModel):
    """One conversation's scorecard row (the `scorecard` frame). `right_first_action`, `path_efficiency` and
    `quality_oracle` need the answer key and stay out of the graph (decision 63)."""

    conversation_id: str
    policy: str
    outcome: Outcome
    defeat: bool  # asked for a person, or a hand-off that policy did not require
    handoff_required: bool
    turns: int
    clarifying_questions: int
    repeated_actions: int
    right_first_action: bool
    path_efficiency: float  # best-path length over actual length, 0 when unresolved and not a required hand-off
    quality: float  # 0-100 from what a help desk can see
    quality_oracle: float  # 0-100, quality plus the answer-key parts
    csat: int | None  # 1-5, from the customers who answer the survey
    repeat_contact_7d: bool


class ScorecardWeights(BaseModel):
    """How the scorecard adds up. The shipped numbers are a starting point; the owner sets them
    (`lab/packs/next_action/scorecard.yaml`, or LAB_NEXT_ACTION_SCORECARD_FILE)."""

    outcome_value: dict[str, float]  # resolved, handed_off_required, handed_off_not_required, abandoned, asked_for_person
    free_turns: int
    turn_penalty: float
    free_questions: int
    question_penalty: float
    repeat_penalty: float
    oracle_quality_weight: float
    oracle_first_action_weight: float
    oracle_efficiency_weight: float
    survey_bias: dict[str, float]  # response-rate multiplier per outcome, so survey bias is visible

    @model_validator(mode="after")
    def _complete(self) -> ScorecardWeights:
        need = {"resolved", "handed_off_required", "handed_off_not_required", "abandoned", "asked_for_person"}
        missing = need - set(self.outcome_value)
        if missing:
            raise ValueError(f"outcome_value lacks {sorted(missing)}")
        total = self.oracle_quality_weight + self.oracle_first_action_weight + self.oracle_efficiency_weight
        if abs(total - 1.0) > 1e-9:
            raise ValueError(f"the three oracle weights add up to {total}, not 1")
        return self

    @classmethod
    def load(cls, path: Path | None = None) -> ScorecardWeights:
        from lab.settings import get_settings

        p = path or get_settings().next_action_scorecard_file or Path(__file__).resolve().parent.parent / "scorecard.yaml"
        return cls.model_validate(yaml.safe_load(Path(p).read_text(encoding="utf-8")))
