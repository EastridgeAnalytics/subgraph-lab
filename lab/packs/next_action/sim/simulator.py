"""The simulator (page 09, "The simulator"): one scenario, one policy, turn by turn, to an ending.

`simulate(scenario, policy)` asks the policy for an action with an `AgentView`, applies it, draws the customer's reaction,
and stops when the conversation ends. `replay(scenarios, policy)` is the same for many scenarios; with common random
numbers (`rng`) two replays pair up conversation by conversation (decision 62).

The data track owns this file. What stays fixed: the signatures, the action mask's rules, and that every draw comes from
`rng.draw(scenario.seed, step, action, purpose)`.

The customer model. The action that fixes the true cause works when its preconditions hold (the device
looked up, the questions asked). A clarifying question is neutral the first time (the first two for a setup question)
and unhelpful after. Repeating an action, or one that does not fit the cause, is unhelpful; it costs one step of patience, or two for
a customer who already knows they need a replacement (damaged, a part missing). When unhelpful steps exceed
the customer's patience, the customer asks for a person or leaves. A hand-off or a replacement ends the conversation,
and policy requires it only when the true cause needs a replacement.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from lab.packs.next_action.contracts.graph import ACTION_BY_ID, ACTION_IDS
from lab.packs.next_action.contracts.sim import (
    AgentView,
    ConversationRecord,
    Decision,
    DeviceView,
    Policy,
    Scenario,
    TurnRecord,
    ViewTurn,
)
from lab.packs.next_action.sim import rng, truth
from lab.packs.next_action.sim.world import iso

MAX_QUESTIONS = 3
ASK_FOR_PERSON_SHARE = 0.6  # of the customers who run out of patience, how many ask for a person; the rest leave


@dataclass
class State:
    scenario: Scenario
    looked_up: bool = False
    fixed: bool = False
    questions: int = 0
    unhelpful: int = 0
    taken: list[str] = field(default_factory=list)
    history: list[ViewTurn] = field(default_factory=list)


def mask(looked_up: bool, fixed: bool, questions: int) -> list[str]:
    """The action mask from the three facts it depends on. Once the customer says it works, only confirming or handing
    off; before that, never confirming, nothing that needs the device before it is looked up, one lookup, at most three
    clarifying questions."""
    if fixed:
        return ["confirm_resolved", "hand_off"]
    out = []
    for a in ACTION_IDS:
        spec = ACTION_BY_ID[a]
        if a == "confirm_resolved":
            continue
        if a == "look_up_device" and looked_up:
            continue
        if spec.needs_lookup and not looked_up:
            continue
        if a == "ask_clarifying" and questions >= MAX_QUESTIONS:
            continue
        out.append(a)
    return out


def allowed_actions(state: State) -> list[str]:
    """The action mask now (`mask` over the state)."""
    return mask(state.looked_up, state.fixed, state.questions)


def state_from_history(history: Iterable[ViewTurn], scenario: Scenario | None = None) -> State:
    """The state after `history`, rebuilt from what a view shows: the device looked up, the questions asked, whether the
    customer said it works, the actions taken. This is the one place outside `simulate` that knows how a turn changes the
    state, so a logged conversation's view at any step (the model's decision points, the logged agent's propensities)
    gets the mask `simulate` applied. With the `scenario`, the unhelpful count is charged as `simulate` charges it;
    without one (a view never has it), each unhelpful turn counts one and the scenario stays empty."""
    state = State(scenario=scenario)  # type: ignore[arg-type]  # the mask never reads the scenario
    cost = truth.unhelpful_cost(scenario.true_cause) if scenario is not None else 1
    for t in history:
        if t.action_id == "look_up_device":
            state.looked_up = True
        elif t.action_id == "ask_clarifying":
            state.questions += 1
        if t.reaction == "helped" and t.action_id != "confirm_resolved":
            state.fixed = True
        if t.reaction == "unhelpful":
            state.unhelpful += cost
        state.taken.append(t.action_id)
        state.history.append(t)
    return state


def allowed_from_history(history: Iterable[ViewTurn]) -> list[str]:
    """The action mask after `history` (`allowed_actions` over `state_from_history`)."""
    return allowed_actions(state_from_history(history))


def view_of(state: State) -> AgentView:
    """What a policy may see now: never the true cause, the patience, the pattern or the outcome."""
    s = state.scenario
    device = (DeviceView(product_id=s.product_id, family=s.family, model_code=s.model_code,
                         firmware_version=s.firmware_version) if state.looked_up else None)
    return AgentView(conversation_id=s.scenario_id, step=len(state.history), detected_issue=s.detected_issue,
                     customer_id=s.customer_id, prior_contacts=s.prior_contacts, device=device,
                     history=list(state.history), allowed=allowed_actions(state))


def react(state: State, action: str) -> str:
    """The customer's reaction to `action` at this step, and the state updated. Deterministic for the scenario."""
    s = state.scenario
    cause = s.true_cause
    if action == "look_up_device":
        state.looked_up = True
        return "neutral"
    if action == "ask_clarifying":
        state.questions += 1
        free = max(1, truth.QUESTIONS_NEEDED.get(cause, 0))
        return "neutral" if state.questions <= free else "unhelpful"
    if action in state.taken:
        return "unhelpful"
    fix = truth.FIX[cause]
    ready = state.questions >= truth.QUESTIONS_NEEDED.get(cause, 0) and (fix not in truth.NEEDS_LOOKUP or state.looked_up)
    if action == fix and ready:
        state.fixed = True
        return "helped"
    return "unhelpful"


def _decide(policy: Policy, view: AgentView) -> Decision:
    decide = getattr(policy, "decide", None)
    d = decide(view) if callable(decide) else Decision(action_id=policy.choose(view))
    if d.action_id not in view.allowed:
        raise ValueError(f"policy {policy.name!r} chose {d.action_id!r} at step {view.step} of {view.conversation_id}, "
                         f"which the view does not allow ({view.allowed})")
    return d


def simulate(scenario: Scenario, policy: Policy, *, max_turns: int, article_for=None) -> ConversationRecord:
    """Run `policy` on `scenario` to an ending. `article_for(topic, family_or_None)` names the article an article action
    offers; without it the turn carries no article."""
    state = State(scenario=scenario)
    t = datetime.fromisoformat(scenario.started_at.replace("Z", "+00:00"))
    turns: list[TurnRecord] = []
    outcome, required = "abandoned", False
    for step in range(max_turns):
        d = _decide(policy, view_of(state))
        a = d.action_id
        t += timedelta(seconds=30 + int(rng.draw(scenario.seed, step, a, "time") * 120))
        spec = ACTION_BY_ID[a]
        article = (article_for(spec.article_topic, scenario.family if state.looked_up else None)
                   if article_for is not None and spec.article_topic else None)
        if a in ("hand_off", "start_replacement"):
            reaction = "neutral"
        elif a == "confirm_resolved":
            reaction = "helped"
        else:
            reaction = react(state, a)
        state.taken.append(a)
        state.history.append(ViewTurn(action_id=a, reaction=reaction))
        turns.append(TurnRecord(index=step + 1, action_id=a, article_id=article, reaction=reaction, at=iso(t),
                                propensity=d.propensity, explored=d.explored))
        if a == "confirm_resolved":
            outcome = "resolved"
            break
        if a in ("hand_off", "start_replacement"):
            outcome, required = "handed_off", truth.handoff_required(scenario.true_cause)
            break
        if reaction == "unhelpful":
            state.unhelpful += truth.unhelpful_cost(scenario.true_cause)
            if state.unhelpful > scenario.patience:
                share = rng.draw(scenario.seed, step, a, "leave")
                outcome = "asked_for_person" if share < ASK_FOR_PERSON_SHARE else "abandoned"
                break
    return ConversationRecord(conversation_id=scenario.scenario_id, policy=policy.name, turns=turns, outcome=outcome,
                              handoff_required=required, ended_at=iso(t))


def replay(scenarios: Iterable[Scenario], policy: Policy, *, max_turns: int, article_for=None) -> list[ConversationRecord]:
    """`simulate` for each scenario, in order. Two replays of the same scenarios pair up by conversation id, and where
    the two policies act alike the customer reacts alike (common random numbers)."""
    return [simulate(s, policy, max_turns=max_turns, article_for=article_for) for s in scenarios]
