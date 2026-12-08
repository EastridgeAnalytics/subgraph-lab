"""Scenarios (page 09, "Scenarios"): who comes to the help agent, about which device, saying what, and the hidden truth
behind it. The data track owns this file.

A scenario is fixed before any policy acts, and every policy replays the same ones. One thing is learned from the logged
agent while the quarter is being made: a customer whose conversation went badly comes back about the same problem. Slots
on the calendar are fixed by the seed (so are the ids, in time order); a "returning" slot is filled, when its time comes,
by a customer whose conversation in the last seven days did not resolve, with the same device and the same hidden cause,
and by a fresh contact when nobody is waiting. The frames then hold the scenarios as they happened, and `scenarios_from_frames`
rebuilds them, so a replay of any other policy runs on the same ones (decision 62).
"""
from __future__ import annotations

from datetime import datetime, timedelta

from lab.packs.next_action.contracts.graph import ISSUES
from lab.packs.next_action.contracts.sim import ConversationRecord, Policy, Scenario
from lab.packs.next_action.sim import rng, truth
from lab.packs.next_action.sim.simulator import simulate
from lab.packs.next_action.sim.world import EPOCH, World, iso
from lab.settings import get_settings

BUG_RESTART_SHARE = truth.BUG_RESTART_SHARE  # a device on the bug firmware comes in about restarts this often (P1)
PRIOR_DAYS = 30  # `prior_contacts` counts a customer's conversations over this many days
# LAB_NEXT_ACTION_GENERAL_MISREAD: besides P2, of the other conversations, how many are read as some other issue.
# LAB_NEXT_ACTION_RETURNING_SHARE: of the calendar's slots, how many are for a customer coming back. Both on page 07.
RETURN_WINDOW_DAYS = 7  # a customer comes back within this many days of their conversation's end
RETURN_GOOD_WEIGHT = 0.06  # how much likelier an unresolved conversation is to be followed than a resolved one
FRESH_GAP_DAYS = 7  # a fresh contact is not from a customer who started a conversation in the last week


def _ts(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def _patience(seed: int, i: int, lo: int, hi: int) -> int:
    """One to four unhelpful steps, the small numbers likelier: most customers are not very patient."""
    return rng.weighted([(v, hi - v + 1.5) for v in range(lo, hi + 1)], seed, "patience", i)


def _detected(seed: int, i: int, stated: str, misread_rate: float, general_misread: float) -> str:
    """What the agent reads. A freeze is read as a network drop `misread_rate` of the time (P2); any other issue is read
    as some other one (never a freeze, which only cameras and doorbells have) `general_misread` of the time
    (LAB_NEXT_ACTION_GENERAL_MISREAD)."""
    if stated == "av_freeze":
        return "drops_network" if rng.draw(seed, "misread", i) < misread_rate else stated
    if rng.draw(seed, "misread_any", i) < general_misread:
        return rng.pick([k for k in ISSUES if k not in (stated, "av_freeze")], seed, "misread_to", i)
    return stated


def is_bad(record: ConversationRecord) -> bool:
    """Not resolved and not a required hand-off: a customer who has reason to come back."""
    return record.outcome in ("asked_for_person", "abandoned") or (record.outcome == "handed_off"
                                                                   and not record.handoff_required)


class _Calendar:
    """The slots, the customers' devices, and who has been seen when."""

    def __init__(self, world: World, n: int, seed: int, days: int, misread_rate: float, patience: tuple[int, int],
                 general_misread: float | None = None):
        self.seed, self.misread, self.patience = seed, misread_rate, patience
        self.general_misread = get_settings().next_action_general_misread if general_misread is None else general_misread
        self.assets = world.asset_rows()
        self.by_customer: dict[str, list[str]] = {}
        for aid, a in sorted(self.assets.items()):
            self.by_customer.setdefault(a["customer_id"], []).append(aid)
        self.customers = sorted(self.by_customer)
        self.slots = sorted((rng.draw(seed, "start", i) * days * 86400, i) for i in range(n))
        self.starts: dict[str, list[datetime]] = {}

    def prior(self, customer_id: str, at: datetime) -> int:
        return sum(1 for t in self.starts.get(customer_id, []) if timedelta(0) < at - t <= timedelta(days=PRIOR_DAYS))

    def fresh_customer(self, i: int, at: datetime) -> str:
        """A customer, uniformly, who has not started a conversation in the last week (so a repeat contact is a sign)."""
        for attempt in range(8):
            cid = rng.pick(self.customers, self.seed, "customer", i, attempt)
            if not any(timedelta(0) < at - t <= timedelta(days=FRESH_GAP_DAYS) for t in self.starts.get(cid, [])):
                return cid
        return cid

    def scenario(self, rank: int, i: int, at: datetime, customer_id: str, *, same: Scenario | None) -> Scenario:
        """The scenario for slot `i`. `same` is the unresolved conversation this customer is coming back about."""
        seed = self.seed
        patience = _patience(seed, i, *self.patience)
        if same is not None:
            a = self.assets[same.asset_id]
            stated, cause = same.stated_issue, same.true_cause
            patience = max(self.patience[0], patience - 1)  # coming back, they are less patient
        else:
            aid = rng.pick(self.by_customer[customer_id], seed, "asset", i)
            a = self.assets[aid]
            if (a["product_id"], a["version"]) == truth.FIRMWARE_BUG and rng.draw(seed, "bug", i) < BUG_RESTART_SHARE:
                stated = "restarts"
            else:
                stated = rng.weighted(truth.ISSUE_WEIGHTS_BY_FAMILY[a["family"]], seed, "issue", i)
            cause = truth.true_cause(stated, a["product_id"], a["version"], rng.draw(seed, "cause", i))
        detected = _detected(seed, i, stated, self.misread, self.general_misread)
        prior = self.prior(customer_id, at)
        self.starts.setdefault(customer_id, []).append(at)
        return Scenario(
            scenario_id=f"CV-{rank:05d}", seed=rng.sub_seed(seed, "scenario", i), customer_id=customer_id,
            asset_id=a["asset_id"], product_id=a["product_id"], family=a["family"], model_code=a["model_code"],
            firmware_id=a["firmware_id"], firmware_version=a["version"], stated_issue=stated, detected_issue=detected,
            true_cause=cause, pattern=truth.pattern(stated, detected, cause), patience=patience, started_at=iso(at),
            prior_contacts=prior,
        )


def make_scenarios(world: World, n: int, *, seed: int, days: int, misread_rate: float, patience: tuple[int, int]
                   ) -> list[Scenario]:
    """`n` fresh scenarios over `days` days from the world's first day, in time order, ids `CV-00001` upward by start
    time. No customer comes back: for that, with a logged agent's outcomes, see `simulate_quarter`."""
    cal = _Calendar(world, n, seed, days, misread_rate, patience)
    out: list[Scenario] = []
    for rank, (offset, i) in enumerate(cal.slots, start=1):
        at = EPOCH + timedelta(seconds=int(offset))
        out.append(cal.scenario(rank, i, at, cal.fresh_customer(i, at), same=None))
    return out


def simulate_quarter(world: World, n: int, *, seed: int, days: int, misread_rate: float, patience: tuple[int, int],
                     policy: Policy, max_turns: int, article_for=None, returning_share: float | None = None,
                     general_misread: float | None = None
                     ) -> tuple[list[Scenario], list[ConversationRecord]]:
    """The quarter as it happened under `policy` (the logged agent): `n` conversations in time order, ids `CV-00001`
    upward by start time, each with its record. A returning slot is filled by a customer whose conversation in the last
    `RETURN_WINDOW_DAYS` days did not resolve (a resolved one only rarely): same device, same stated issue, same hidden
    cause, a little less patience. When nobody is waiting it is a fresh contact. `returning_share` of the slots are
    returning ones (LAB_NEXT_ACTION_RETURNING_SHARE when None). Deterministic for the seed."""
    returning_share = get_settings().next_action_returning_share if returning_share is None else returning_share
    cal = _Calendar(world, n, seed, days, misread_rate, patience, general_misread)
    scenarios: list[Scenario] = []
    records: list[ConversationRecord] = []
    followed: set[int] = set()  # indexes into `scenarios` already followed up
    for rank, (offset, i) in enumerate(cal.slots, start=1):
        at = EPOCH + timedelta(seconds=int(offset))
        parent = None
        if rng.draw(seed, "returning", i) < returning_share:
            pool = [(j, RETURN_GOOD_WEIGHT if not is_bad(records[j]) else 1.0) for j in range(len(records))
                    if j not in followed and timedelta(0) < at - _ts(records[j].ended_at)
                    <= timedelta(days=RETURN_WINDOW_DAYS)]
            if pool:
                parent = rng.weighted(pool, seed, "parent", i)
        if parent is not None:
            followed.add(parent)
            cid = scenarios[parent].customer_id
            bad = is_bad(records[parent])
            s = cal.scenario(rank, i, at, cid, same=scenarios[parent] if bad else None)
        else:
            cid = cal.fresh_customer(i, at)
            s = cal.scenario(rank, i, at, cid, same=None)
        scenarios.append(s)
        records.append(simulate(s, policy, max_turns=max_turns, article_for=article_for))
    return scenarios, records
