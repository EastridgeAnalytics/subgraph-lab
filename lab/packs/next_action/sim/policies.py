"""Policies that ship with the simulator (page 09, "Policies"): the logged agent, the oracle, and a random one. The lookup
table baseline and the learned model are the model track's (`lab.packs.next_action.model`); every policy implements
`choose(view) -> action_id` on an `AgentView` and nothing else.

The data track owns this file. The logged agent's rules and its planted weaknesses are on page 09; the exploration rate is
LAB_NEXT_ACTION_EXPLORATION.

The logged agent is two kinds of agent working the same queue, and which one a conversation got is not in the view. Most
are *standard*: a rule per detected issue, with the planted weaknesses. Three in ten are *thorough*: they look the device up
early and use what they find (the firmware, the family), and they do not make the standard agent's mistakes. That is where
the logs get examples of the right action working in each pattern's context, and of the same actions failing on the devices
they do not fit. A second hidden coin (the `no_power` repeat, P4) is the same kind of thing. Because these are hidden, the
propensity written on each turn is the probability of the action given what the view shows: it is worked out exactly from
the history, over the four hidden configurations (`LoggedPolicy.probabilities`).
"""
from __future__ import annotations

from collections import Counter

from lab.packs.next_action.contracts.sim import AgentView, Decision
from lab.packs.next_action.sim import rng
from lab.packs.next_action.sim.simulator import allowed_actions, state_from_history
from lab.packs.next_action.sim.world import NEWEST

# The standard agent's plan per detected issue, tried in order (page 09). Its weaknesses are planted here.
PLANS: dict[str, tuple[str, ...]] = {
    "restarts": ("article_restart", "factory_reset", "hand_off"),  # P1: never checks firmware
    "drops_network": ("article_network", "factory_reset", "hand_off"),
    "no_power": ("article_restart", "article_restart", "power_check", "hand_off"),  # P4: the same article again
    "app_cant_find": ("ask_clarifying", "ask_clarifying", "ask_clarifying", "article_pairing", "article_network",
                      "hand_off"),  # P3: three questions first
    "av_freeze": ("article_setup", "article_restart", "hand_off"),  # P2 happens upstream: misread as drops_network
    "setup_question": ("ask_clarifying", "ask_clarifying", "article_setup", "hand_off"),  # the decoy: long, succeeds
    "arrived_damaged": ("look_up_device", "start_replacement"),  # P5, done right
    "part_missing": ("article_setup", "look_up_device", "start_replacement"),  # P5, an article first
}
P4_REPEAT_SHARE = 0.7  # how often the logged agent offers the failed article again for "will not power on"
STREAMING = ("camera", "doorbell")

Config = tuple[str, str]  # (standard or thorough, repeat or once)


def configs(thorough_share: float) -> tuple[tuple[Config, float], ...]:
    """The four hidden configurations and their odds: `thorough_share` of conversations (LAB_NEXT_ACTION_THOROUGH_SHARE) go to
    a thorough agent, and the P4 repeat coin is `P4_REPEAT_SHARE`."""
    return tuple(((shift, p4), ps * pp)
                 for shift, ps in (("standard", 1 - thorough_share), ("thorough", thorough_share))
                 for p4, pp in (("repeat", P4_REPEAT_SHARE), ("once", 1 - P4_REPEAT_SHARE)))


def _thorough_plan(view: AgentView) -> list[str] | None:
    """The thorough agent's plan for the detected issue, or None where it works as the standard agent does."""
    issue, dev = view.detected_issue, view.device
    if issue in ("restarts", "drops_network") and dev is None:
        return ["look_up_device"]  # the plan depends on what the lookup shows
    if issue == "restarts":
        old = dev.firmware_version != NEWEST[dev.family]
        return ["look_up_device", *(["firmware_update"] if old else []), "power_check", "article_restart", "hand_off"]
    if issue == "drops_network":
        first = ["article_setup"] if dev.family in STREAMING else []  # a freeze read as a drop is a camera or doorbell's
        return ["look_up_device", *first, "article_network", "factory_reset", "hand_off"]
    if issue == "app_cant_find":
        return ["article_pairing", "article_network", "hand_off"]
    if issue == "no_power":
        return ["power_check", "look_up_device", "start_replacement"]
    if issue == "part_missing":
        return ["look_up_device", "start_replacement"]
    return None


def plan_for(view: AgentView, config: Config) -> list[str]:
    shift, p4 = config
    if shift == "thorough":
        plan = _thorough_plan(view)
        if plan is not None:
            return plan
    plan = list(PLANS.get(view.detected_issue, ("hand_off",)))
    if view.detected_issue == "no_power" and p4 == "once":
        plan.remove("article_restart")
    return plan


def ruled_action(view: AgentView, config: Config) -> str:
    """What an agent of this configuration does at this view, before any exploring."""
    if view.history and view.history[-1].reaction == "helped" and "confirm_resolved" in view.allowed:
        return "confirm_resolved"
    done = Counter(t.action_id for t in view.history)
    seen: Counter[str] = Counter()
    for a in plan_for(view, config):
        seen[a] += 1
        if seen[a] > done[a]:
            if a in view.allowed:
                return a
            if "look_up_device" in view.allowed:  # a step that needs the device: look it up first
                return "look_up_device"
    return "hand_off" if "hand_off" in view.allowed else view.allowed[0]


def _view_at(view: AgentView, step: int) -> AgentView:
    """The view this conversation showed before its `step`-th turn, rebuilt from the final view's history."""
    state = state_from_history(view.history[:step])
    return AgentView(
        conversation_id=view.conversation_id, step=step, detected_issue=view.detected_issue, customer_id=view.customer_id,
        prior_contacts=view.prior_contacts, device=view.device if state.looked_up else None, history=view.history[:step],
        allowed=allowed_actions(state))


class LoggedPolicy:
    """The current strategy being studied: rules with planted weaknesses, plus exploration, so the logs hold actions the
    rules never take. Its draws hash the conversation id and step, so a replay of it is the logged data again."""

    name = "logged"

    def __init__(self, exploration: float, thorough_share: float | None = None):
        from lab.settings import get_settings

        self.exploration = exploration
        self.thorough_share = get_settings().next_action_thorough_share if thorough_share is None else thorough_share
        self.configs = configs(self.thorough_share)

    def config_of(self, conversation_id: str) -> Config:
        """Which hidden configuration took this conversation. Not in the view: a policy never learns it."""
        return rng.weighted(self.configs, conversation_id, "agent")

    def rule(self, view: AgentView) -> str:
        """What this conversation's agent does at this view, before any exploring."""
        return ruled_action(view, self.config_of(view.conversation_id))

    def _eps(self, view: AgentView) -> float:
        fixed = bool(view.history) and view.history[-1].reaction == "helped"
        return 0.0 if fixed else self.exploration  # no exploring once the customer says it works

    def _posterior(self, view: AgentView) -> list[tuple[Config, float]]:
        """The odds of each hidden configuration given the actions so far, as the view shows them."""
        weights = dict(self.configs)
        for t in range(view.step):
            v = _view_at(view, t)
            eps = 0.0 if (t > 0 and view.history[t - 1].reaction == "helped") else self.exploration
            took = view.history[t].action_id
            for c in weights:
                weights[c] *= (1 - eps) * (ruled_action(v, c) == took) + eps / len(v.allowed)
        total = sum(weights.values())
        if total <= 0:  # history no configuration of this agent could have made: fall back to this conversation's own
            return [(self.config_of(view.conversation_id), 1.0)]
        return [(c, w / total) for c, w in weights.items() if w > 0]

    def probabilities(self, view: AgentView) -> dict[str, float]:
        """The probability of each allowed action at this view, over the hidden configurations and the exploring.
        Sums to one."""
        eps, post = self._eps(view), self._posterior(view)
        out = dict.fromkeys(view.allowed, eps / len(view.allowed))
        for c, w in post:
            out[ruled_action(view, c)] += w * (1 - eps)
        return out

    def decide(self, view: AgentView) -> Decision:
        ruled = self.rule(view)
        eps = self._eps(view)
        explore = rng.draw(view.conversation_id, view.step, "explore") < eps
        action = rng.pick(view.allowed, view.conversation_id, view.step, "explore_pick") if explore else ruled
        return Decision(action_id=action, propensity=round(self.probabilities(view)[action], 6),
                        explored=explore and action != ruled)

    def choose(self, view: AgentView) -> str:
        return self.decide(view).action_id


class OraclePolicy:
    """The answer key as a policy: the best path, step by step. Built from `{conversation_id: best_path}`."""

    name = "oracle"

    def __init__(self, best_paths: dict[str, list[str]]):
        self.best_paths = best_paths

    def choose(self, view: AgentView) -> str:
        path = self.best_paths[view.conversation_id]
        if view.step < len(path) and path[view.step] in view.allowed:
            return path[view.step]
        if "confirm_resolved" in view.allowed:
            return "confirm_resolved"
        return "hand_off"


class RandomPolicy:
    """A uniformly random allowed action, from common random numbers. A floor for comparisons."""

    name = "random"

    def choose(self, view: AgentView) -> str:
        return rng.pick(view.allowed, view.conversation_id, view.step, "random")
