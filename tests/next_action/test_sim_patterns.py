"""The simulator at the `default` size (page 09, "The simulator"): every planted pattern is real in the data, in the
walk-through holdout, and learnable from what an agent can see; the logged agent's propensities are the probabilities the
view implies; a customer whose conversation went badly comes back; nothing hidden reaches a view or the graph."""
from __future__ import annotations

import time
from pathlib import Path

import polars as pl
import pytest

from lab.packs.next_action.contracts.frames import FRAME_ORDER, META_FILE
from lab.packs.next_action.contracts.graph import NODES, PATTERNS
from lab.packs.next_action.contracts.sim import AgentView
from lab.packs.next_action.sim.policies import LoggedPolicy, OraclePolicy
from lab.packs.next_action.sim.scorecard import is_defeat
from lab.packs.next_action.sim.simulator import replay, simulate
from lab.packs.next_action.sim.writer import build_frames, generate, read_frames, scenarios_from_frames
from lab.settings import get_settings

PLANTED = ("P1", "P2", "P3", "P4", "P5", "decoy")


@pytest.fixture(scope="module")
def default(tmp_path_factory) -> tuple[Path, dict[str, pl.DataFrame]]:
    out = tmp_path_factory.mktemp("next-action") / "default"
    started = time.perf_counter()
    meta = generate(out, "default")
    seconds = time.perf_counter() - started
    assert seconds < 60, f"generate --size default took {seconds:.1f} s; the brief says under a minute"
    frames, _ = read_frames(out)
    assert (meta.counts["customers"], meta.counts["conversations"]) == (400, 700)
    return out, frames


def test_default_is_byte_identical_for_a_seed(default, tmp_path):
    again = tmp_path / "again"
    generate(again, "default")
    for name in [*(f"{n}.parquet" for n in FRAME_ORDER), META_FILE]:
        assert (default[0] / name).read_bytes() == (again / name).read_bytes(), name


def test_every_planted_pattern_is_real_at_default_and_in_the_holdout(default):
    frames = default[1]
    tagged = frames["answer_key"].join(frames["splits"], on="conversation_id")
    counts = dict(frames["answer_key"].group_by("pattern").len().iter_rows())
    assert all(counts.get(p, 0) >= 20 for p in PLANTED), counts
    holdout = tagged.filter(pl.col("split") == "holdout")
    assert holdout.height == get_settings().next_action_holdout
    assert set(PLANTED) <= set(holdout["pattern"]), sorted(set(PLANTED) - set(holdout["pattern"]))
    assert all(name.endswith(p) for name, p in zip(holdout["holdout_name"], holdout["pattern"], strict=True))
    assert not set(tagged.filter(pl.col("split") == "train")["pattern"]) - set(PATTERNS)


@pytest.mark.parametrize("size", ["small", "default"])
@pytest.mark.parametrize("seed", [1, 2, 3, 7, 11])
def test_the_holdout_holds_every_pattern_the_test_period_has(size, seed):
    frames = build_frames(size, seed)
    tagged = frames["answer_key"].join(frames["splits"], on="conversation_id")
    test = set(tagged.filter(pl.col("split") != "train")["pattern"]) & set(PLANTED)
    held = set(tagged.filter(pl.col("split") == "holdout")["pattern"])
    assert test <= held, (size, seed, sorted(test - held))
    if size == "default":
        assert set(PLANTED) <= held


def test_the_planted_weaknesses_show_in_the_outcomes(default):
    c = default[1]["conversations"].join(default[1]["answer_key"], on="conversation_id")
    by = {p: g for (p,), g in c.group_by("pattern")}
    none_defeat = by["none"]["defeat"].mean()
    for p in ("P1", "P2"):  # the firmware bug and the misread are the clear failures
        assert by[p]["defeat"].mean() > 2 * none_defeat, p
        assert (by[p]["outcome"] == "resolved").mean() < 0.4, p
    for p in ("P3", "P4"):  # the questions and the repeat cost quality and some customers
        assert by[p]["quality"].mean() < by["none"]["quality"].mean() - 5, p
    damaged = by["P5"].filter(pl.col("stated_issue") == "arrived_damaged")["defeat"].mean()  # exploring costs a few
    missing = by["P5"].filter(pl.col("stated_issue") == "part_missing")["defeat"].mean()
    assert damaged < 0.12 and missing > damaged + 0.1, (damaged, missing)  # the early hand-off is right; the article first is not
    assert by["decoy"]["turns"].mean() > by["none"]["turns"].mean()  # long
    assert (by["decoy"]["outcome"] == "resolved").mean() > 0.85 and by["decoy"]["defeat"].mean() < 0.1  # and it succeeds


def _helped_by(turns: pl.DataFrame, cid: str, actions: tuple[str, ...]) -> bool:
    t = turns.filter(pl.col("conversation_id") == cid)
    return t.filter(pl.col("action_id").is_in(actions) & (pl.col("reaction") == "helped")).height > 0


def test_each_weakness_is_learnable_from_the_logs(default):
    """For every pattern, enough logged conversations took the best action at the decisive step and it worked, and (for the
    firmware bug) the same action on the devices it does not fit did not. Counts: `report` in the director's note."""
    frames = default[1]
    turns = frames["turns"]
    c = frames["conversations"].join(frames["answer_key"], on="conversation_id")
    taken = {k[0]: g["action_id"].to_list() for k, g in turns.sort("index").group_by("conversation_id")}
    worked = {p: [] for p in ("P1", "P2", "P3", "P4", "P5")}
    for r in c.iter_rows(named=True):
        cid, p, a = r["conversation_id"], r["pattern"], taken[r["conversation_id"]]
        if p == "P1" and _helped_by(turns, cid, ("firmware_update",)):
            worked[p].append(cid)
        elif p == "P2" and _helped_by(turns, cid, ("article_setup", "article_restart")):
            worked[p].append(cid)
        elif p == "P3" and "ask_clarifying" not in a and _helped_by(turns, cid, ("article_pairing", "article_network")):
            worked[p].append(cid)
        elif p == "P4" and a[0] in ("power_check", "start_replacement") and r["outcome"] != "asked_for_person":
            worked[p].append(cid)
        elif p == "P5" and "start_replacement" in a[:2]:
            worked[p].append(cid)
    floor = {"P1": 10, "P2": 5, "P3": 15, "P4": 15, "P5": 30}
    for p, ids in worked.items():
        assert len(ids) >= floor[p], (p, len(ids))
    ok = c.filter(pl.col("conversation_id").is_in(worked["P1"]))
    assert set(ok["outcome"]) == {"resolved"}
    # the firmware update is wrong on every device but the camera on 2.1.0, and the logs show that too
    fw = turns.filter(pl.col("action_id") == "firmware_update").join(
        c.select("conversation_id", "pattern"), on="conversation_id")
    off = fw.filter(pl.col("pattern") != "P1")
    assert off.height >= 8 and off.filter(pl.col("reaction") == "helped").height == 0


def test_the_view_after_a_lookup_ties_the_firmware_bug_to_a_family_and_a_version(default):
    scenarios = scenarios_from_frames(default[1])
    bug = [s for s in scenarios if s.true_cause == "firmware_bug"]
    assert bug and {(s.family, s.firmware_version) for s in bug} == {("camera", "2.1.0")}
    others = [s for s in scenarios if (s.family, s.firmware_version) == ("camera", "2.1.0") and s.stated_issue != "restarts"]
    assert others and all(s.true_cause != "firmware_bug" for s in others)

    class Look:
        name = "look"

        def choose(self, view: AgentView) -> str:
            return "look_up_device" if view.device is None else "hand_off"

    seen: list[AgentView] = []

    class Spy(Look):
        def choose(self, view: AgentView) -> str:
            seen.append(view)
            return super().choose(view)

    simulate(bug[0], Spy(), max_turns=6)
    shown = [v.device for v in seen if v.device is not None]
    assert shown and (shown[0].family, shown[0].firmware_version) == ("camera", "2.1.0")


def test_the_oracle_ends_well_on_every_default_scenario_and_beats_the_logs(default):
    frames, s = default[1], get_settings()
    scenarios = scenarios_from_frames(frames)
    best = dict(zip(frames["answer_key"]["conversation_id"], frames["answer_key"]["best_path"], strict=True))
    records = replay(scenarios, OraclePolicy(best), max_turns=s.next_action_max_turns)
    assert all(r.outcome == "resolved" or (r.outcome == "handed_off" and r.handoff_required) for r in records)
    assert not any(is_defeat(r) for r in records)
    assert sum(len(r.turns) for r in records) / len(records) < frames["conversations"]["turns"].mean()


def test_a_conversation_that_went_badly_brings_the_customer_back(default):
    c = default[1]["conversations"]
    bad = (c["outcome"].is_in(["asked_for_person", "abandoned"])) | ((c["outcome"] == "handed_off") & ~c["handoff_required"])
    bad_rate = c.filter(bad)["repeat_contact_7d"].mean()
    good_rate = c.filter(~bad)["repeat_contact_7d"].mean()
    assert bad_rate > 0.3 and good_rate < 0.1 and bad_rate > 5 * good_rate, (bad_rate, good_rate)
    # a returning customer has the same device and the same problem; the agent can see that they came before
    scenarios = {s.scenario_id: s for s in scenarios_from_frames(default[1])}
    assert any(s.prior_contacts > 0 for s in scenarios.values())
    again = [s for s in scenarios.values() if s.prior_contacts > 0]
    same_asset = sum(1 for s in again if any(o.asset_id == s.asset_id and o.started_at < s.started_at
                                             for o in scenarios.values() if o.customer_id == s.customer_id))
    assert same_asset / len(again) > 0.4


def test_the_logged_propensities_are_the_probabilities_the_view_implies(default):
    frames, s = default[1], get_settings()
    scenarios = scenarios_from_frames(frames)[:150]
    policy = LoggedPolicy(s.next_action_exploration)
    checked = 0

    class Check:
        name = "logged"

        def decide(self, view: AgentView):
            nonlocal checked
            probs = policy.probabilities(view)
            assert sum(probs.values()) == pytest.approx(1.0) and set(probs) == set(view.allowed)
            d = policy.decide(view)
            assert d.propensity == pytest.approx(probs[d.action_id], abs=1e-6) and 0 < d.propensity <= 1
            checked += 1
            return d

        def choose(self, view: AgentView) -> str:
            return self.decide(view).action_id

    for sc in scenarios:
        simulate(sc, Check(), max_turns=s.next_action_max_turns)
    assert checked > 300
    # honest in aggregate: at the first step of a "restarts" conversation every view is alike, so the share who got each
    # action is that action's propensity
    first = (frames["turns"].filter(pl.col("index") == 1)
             .join(frames["conversations"].select("conversation_id", "detected_issue"), on="conversation_id")
             .filter(pl.col("detected_issue") == "restarts"))
    shares = first.group_by("action_id").agg((pl.len() / first.height).alias("share"), pl.col("propensity").mean())
    assert shares.height >= 2
    for _action, share, propensity in shares.iter_rows():
        assert abs(share - propensity) < 0.1, shares
    explored = frames["turns"].filter(pl.col("explored"))
    assert 0.03 < explored.height / frames["turns"].height < 0.12
    assert frames["turns"]["propensity"].min() > 0


def test_nothing_hidden_reaches_a_view_or_the_graph(default):
    hidden = {"true_cause", "pattern", "best_path", "best_path_len", "patience", "detected_correct", "stated_issue"}
    assert not hidden & set(AgentView.model_fields)
    in_graph = {p for n in NODES for p in n.props}
    assert not hidden & in_graph
    assert not {"right_first_action", "path_efficiency", "quality_oracle"} & in_graph
    frames, s = default[1], get_settings()
    seen: list[AgentView] = []

    class Spy:
        name = "spy"

        def choose(self, view: AgentView) -> str:
            seen.append(view)
            return view.allowed[0]

    for sc in scenarios_from_frames(frames)[:60]:
        simulate(sc, Spy(), max_turns=s.next_action_max_turns)
        dumped = seen[-1].model_dump_json()
        assert sc.true_cause not in dumped and f'"{sc.pattern}"' not in dumped and "patience" not in dumped
    assert seen
