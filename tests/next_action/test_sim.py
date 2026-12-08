"""The wave-0 stub of the simulator and generator (page 09): deterministic, inside its contracts, and honest about
what a policy can see. The data track replaces the stub's insides and keeps these tests passing."""
from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest

from lab.packs.next_action.__main__ import main as cli
from lab.packs.next_action.contracts.frames import FRAME_ORDER, META_FILE
from lab.packs.next_action.contracts.sim import AgentView, Policy
from lab.packs.next_action.sim import truth
from lab.packs.next_action.sim.policies import LoggedPolicy, OraclePolicy, RandomPolicy
from lab.packs.next_action.sim.simulator import replay, simulate
from lab.packs.next_action.sim.writer import build_frames, generate, read_frames, scenarios_from_frames
from lab.settings import get_settings


@pytest.fixture(scope="module")
def small(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("next-action") / "small"
    generate(out, "small")
    return out


def test_generate_writes_every_frame_and_they_validate(small):
    frames, meta = read_frames(small)  # raises on any contract break
    assert set(frames) == set(FRAME_ORDER) and meta.simulator == "next-action-sim"
    assert meta.counts["conversations"] == 120 and frames["turns"].height == meta.counts["turns"]
    assert set(frames["splits"]["split"]) == {"train", "test", "holdout"}
    assert frames["splits"].filter(pl.col("split") == "holdout").height == get_settings().next_action_holdout


def test_same_seed_same_bytes(small, tmp_path):
    again = tmp_path / "again"
    assert cli(["generate", "--size", "small", "--out", str(again)]) == 0
    for name in [*(f"{n}.parquet" for n in FRAME_ORDER), META_FILE]:
        assert (small / name).read_bytes() == (again / name).read_bytes(), name


def test_another_seed_other_data():
    a, b = build_frames("small", seed=1), build_frames("small", seed=2)
    assert not a["conversations"].equals(b["conversations"])


def test_replaying_the_logged_agent_gives_the_logs_back(small):
    """Common random numbers: the logged policy replayed on the scenarios rebuilt from the frames makes the same turns."""
    frames, _ = read_frames(small)
    s = get_settings()
    scenarios = scenarios_from_frames(frames)
    records = replay(scenarios, LoggedPolicy(s.next_action_exploration), max_turns=s.next_action_max_turns)
    logged = frames["turns"].group_by("conversation_id", maintain_order=True).agg(pl.col("action_id"))
    want = dict(zip(logged["conversation_id"].to_list(), logged["action_id"].to_list(), strict=True))
    for r in records:
        assert [t.action_id for t in r.turns] == want[r.conversation_id], r.conversation_id
    outcomes = dict(zip(frames["conversations"]["conversation_id"], frames["conversations"]["outcome"], strict=True))
    assert all(outcomes[r.conversation_id] == r.outcome for r in records)


def test_the_oracle_always_ends_well_and_p1_hides_a_firmware_bug(small):
    frames, _ = read_frames(small)
    s = get_settings()
    scenarios = scenarios_from_frames(frames)
    best = dict(zip(frames["answer_key"]["conversation_id"], frames["answer_key"]["best_path"], strict=True))
    for r in replay(scenarios, OraclePolicy(best), max_turns=s.next_action_max_turns):
        assert r.outcome == "resolved" or (r.outcome == "handed_off" and r.handoff_required), r.conversation_id
    p1 = [sc for sc in scenarios if sc.pattern == "P1"]
    assert p1, "the small seed plants at least one firmware blind spot"
    assert all(sc.true_cause == "firmware_bug" and best[sc.scenario_id][1] == "firmware_update" for sc in p1)
    convs = frames["conversations"].join(frames["answer_key"], on="conversation_id")
    assert convs.filter(pl.col("pattern") == "P1")["defeat"].mean() > convs.filter(pl.col("pattern") == "none")["defeat"].mean()


def test_policies_see_only_the_view_and_only_choose_allowed_actions(small):
    frames, _ = read_frames(small)
    scenarios = scenarios_from_frames(frames)[:30]
    seen: list[AgentView] = []

    class Spy:
        name = "spy"

        def choose(self, view: AgentView) -> str:
            seen.append(view)
            return RandomPolicy().choose(view)

    assert isinstance(Spy(), Policy) and isinstance(LoggedPolicy(0.1), Policy)
    for sc in scenarios:
        simulate(sc, Spy(), max_turns=12)
    assert seen and all(v.allowed for v in seen)
    first = [v for v in seen if v.step == 0]
    assert all(v.device is None and "confirm_resolved" not in v.allowed for v in first)

    class Bad:
        name = "bad"

        def choose(self, view: AgentView) -> str:
            return "confirm_resolved"

    with pytest.raises(ValueError, match="does not allow"):
        simulate(scenarios[0], Bad(), max_turns=12)


def test_best_paths_follow_the_rules():
    assert truth.best_path("firmware_bug") == ["look_up_device", "firmware_update", "confirm_resolved"]
    assert truth.best_path("transit_damage") == ["look_up_device", "start_replacement"]
    assert truth.best_path("how_to") == ["ask_clarifying", "ask_clarifying", "article_setup", "confirm_resolved"]
    assert truth.handoff_required("missing_part") and not truth.handoff_required("weak_signal")


def test_the_state_rebuilt_from_a_history_is_the_one_simulate_kept(small):
    """`state_from_history` is the simulator's one rebuild of the state from what a view shows: at every step of every
    conversation, under the logged agent and a random one, it gives the mask `simulate` applied, and with the scenario
    the unhelpful count `simulate` charged."""
    from lab.packs.next_action.sim import simulator as sim

    frames, _ = read_frames(small)
    checked = 0
    for policy in (LoggedPolicy(get_settings().next_action_exploration), RandomPolicy()):
        for scenario in scenarios_from_frames(frames):
            seen: list[AgentView] = []

            class Spy:
                name = policy.name

                def choose(self, view, _p=policy, _seen=seen):
                    _seen.append(view)
                    return _p.choose(view)

            record = simulate(scenario, Spy(), max_turns=get_settings().next_action_max_turns)
            for view in seen:
                assert view.allowed == sim.allowed_from_history(view.history), (scenario.scenario_id, view.step)
                checked += 1
            unhelpful = [t for t in record.turns if t.reaction == "unhelpful"]
            state = sim.state_from_history(seen[-1].history, scenario)
            assert state.unhelpful == (len(unhelpful) - (record.turns[-1].reaction == "unhelpful")) * \
                truth.unhelpful_cost(scenario.true_cause)
    assert checked > 200
