"""The generator (page 09, "The frames"): the world, the scenarios, the logged agent's conversations, the scorecards, the
answer key and the splits, written as the Parquet frames in `contracts/frames.py`, plus `generator.json`.

    python -m lab.packs.next_action generate --size small --out data/next_action/seed

The data track owns this file. The boundary the other tracks code against is the frames this writes: their names,
columns, types and keys (`frame_errors` checks them), and that the same seed and size give byte-identical files
(decision 62).
"""
from __future__ import annotations

import hashlib
import json
from bisect import bisect_right
from datetime import datetime, timedelta
from pathlib import Path

import polars as pl

from lab.packs.next_action.contracts.frames import FRAME_ORDER, FRAMES, META_FILE, GeneratorMeta, frame_errors
from lab.packs.next_action.contracts.sim import ConversationRecord, Scenario, ScorecardWeights
from lab.packs.next_action.sim import truth
from lab.packs.next_action.sim.policies import LoggedPolicy
from lab.packs.next_action.sim.scenarios import simulate_quarter
from lab.packs.next_action.sim.scorecard import score
from lab.packs.next_action.sim.splits import assign_splits
from lab.packs.next_action.sim.world import build_world
from lab.settings import Settings, get_settings

VERSION = "1.0.0"
SIMULATOR = "next-action-sim"
SMALL = (80, 120)  # customers, conversations: the `small` size, for tests


def sizes(size: str, settings: Settings) -> tuple[int, int]:
    """(customers, conversations) for a size name: `small`, or `default` from LAB_NEXT_ACTION_CUSTOMERS and LAB_NEXT_ACTION_CONVERSATIONS."""
    if size == "small":
        return SMALL
    if size == "default":
        return settings.next_action_customers, settings.next_action_conversations
    raise ValueError(f"size must be 'small' or 'default', not {size!r}")


def _ts(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def repeat_contacts(scenarios: list[Scenario], records: list[ConversationRecord], days: int) -> dict[str, bool]:
    """Whether the same customer comes back within `days` days of a conversation's end."""
    starts: dict[str, list[datetime]] = {}
    for s in scenarios:
        starts.setdefault(s.customer_id, []).append(_ts(s.started_at))
    out = {}
    by_id = {s.scenario_id: s for s in scenarios}
    for r in records:
        mine = starts[by_id[r.conversation_id].customer_id]
        end = _ts(r.ended_at)
        i = bisect_right(mine, end)
        out[r.conversation_id] = i < len(mine) and mine[i] - end <= timedelta(days=days)
    return out


def build_frames(size: str = "small", seed: int | None = None, settings: Settings | None = None) -> dict[str, pl.DataFrame]:
    """Every frame for one seed and size, in memory, each sorted by its key and checked against its contract."""
    s = settings or get_settings()
    seed = s.next_action_seed if seed is None else seed
    n_customers, n_conversations = sizes(size, s)
    world = build_world(seed, n_customers)
    scenarios, records = simulate_quarter(
        world, n_conversations, seed=seed, days=s.next_action_days, misread_rate=s.next_action_misread_rate,
        patience=(s.next_action_patience_min, s.next_action_patience_max),
        policy=LoggedPolicy(s.next_action_exploration, thorough_share=s.next_action_thorough_share),
        max_turns=s.next_action_max_turns, article_for=world.article_for, returning_share=s.next_action_returning_share,
        general_misread=s.next_action_general_misread)
    weights = ScorecardWeights.load()
    best = {sc.scenario_id: truth.best_path(sc.true_cause) for sc in scenarios}
    splits = assign_splits(scenarios, test_share=s.next_action_test_share, holdout=s.next_action_holdout)
    split_of = dict(zip(splits["conversation_id"], splits["split"], strict=True))
    repeat = repeat_contacts(scenarios, records, s.next_action_repeat_days)
    cards = [score(r, sc, best[sc.scenario_id], weights, survey_rate=s.next_action_survey_rate,
                   repeat_contact_7d=repeat[sc.scenario_id]) for r, sc in zip(records, scenarios, strict=True)]

    conversations, turns, answers = [], [], []
    for sc, r, c in zip(scenarios, records, cards, strict=True):
        conversations.append({
            "conversation_id": sc.scenario_id, "customer_id": sc.customer_id, "asset_id": sc.asset_id,
            "stated_issue": sc.stated_issue, "detected_issue": sc.detected_issue, "started_at": sc.started_at,
            "ended_at": r.ended_at, "outcome": r.outcome, "handoff_required": r.handoff_required, "defeat": c.defeat,
            "turns": c.turns, "clarifying_questions": c.clarifying_questions, "repeated_actions": c.repeated_actions,
            "quality": c.quality, "csat": c.csat, "repeat_contact_7d": c.repeat_contact_7d,
            "split": split_of[sc.scenario_id], "policy": r.policy,
        })
        prev = None
        for t in r.turns:
            tid = f"{sc.scenario_id}-{t.index:02d}"
            turns.append({"turn_id": tid, "conversation_id": sc.scenario_id, "index": t.index, "prev_turn_id": prev,
                          "action_id": t.action_id, "article_id": t.article_id, "reaction": t.reaction, "at": t.at,
                          "propensity": t.propensity, "explored": t.explored})
            prev = tid
        path = best[sc.scenario_id]
        answers.append({"conversation_id": sc.scenario_id, "true_cause": sc.true_cause, "pattern": sc.pattern,
                        "best_path": path, "best_path_len": len(path), "patience": sc.patience,
                        "detected_correct": sc.detected_issue == sc.stated_issue, "seed": sc.seed})

    def frame(name: str, rows: list[dict]) -> pl.DataFrame:
        return pl.DataFrame(rows, schema=FRAMES[name].polars_schema(), orient="row").sort(FRAMES[name].key)

    frames = {
        "customers": world.customers, "products": world.products, "firmware": world.firmware, "assets": world.assets,
        "issues": world.issues, "actions": world.actions, "articles": world.articles,
        "conversations": frame("conversations", conversations), "turns": frame("turns", turns),
        "answer_key": frame("answer_key", answers),
        "scorecard": frame("scorecard", [c.model_dump() for c in cards]), "splits": splits,
    }
    errors = [e for name in FRAME_ORDER for e in frame_errors(name, frames[name])]
    if errors:
        raise ValueError("the generator broke its own frame contract: " + "; ".join(errors))
    return frames


def fingerprint_of(folder: Path) -> str:
    """The SHA-256 of a generator folder's frame files in `FRAME_ORDER`: what `generator.json` records as the seed's identity."""
    digest = hashlib.sha256()
    for name in FRAME_ORDER:
        digest.update((Path(folder) / f"{name}.parquet").read_bytes())
    return digest.hexdigest()


def generate(out: Path, size: str = "small", seed: int | None = None, settings: Settings | None = None) -> GeneratorMeta:
    """Write every frame to `out` as `<name>.parquet` and `generator.json`. Same seed and size, same bytes."""
    s = settings or get_settings()
    seed = s.next_action_seed if seed is None else seed
    frames = build_frames(size, seed, s)
    out.mkdir(parents=True, exist_ok=True)
    for name in FRAME_ORDER:
        frames[name].write_parquet(out / f"{name}.parquet", compression="zstd", statistics=False)
    meta = GeneratorMeta(version=VERSION, simulator=SIMULATOR, seed=seed, size=size,
                         counts={name: frames[name].height for name in FRAME_ORDER}, fingerprint=fingerprint_of(out))
    (out / META_FILE).write_text(json.dumps(meta.model_dump(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return meta


def scenarios_from_frames(frames: dict[str, pl.DataFrame], conversation_ids: list[str] | None = None
                          ) -> list[Scenario]:
    """The scenarios behind logged conversations, rebuilt from the frames and the answer key, in conversation id order.
    This is the simulator's side: a replay needs the hidden truth. A policy never sees a `Scenario`, only its view."""
    c = (frames["conversations"].join(frames["answer_key"], on="conversation_id")
         .join(frames["assets"].select("asset_id", "product_id", "firmware_id"), on="asset_id")
         .join(frames["products"].select("product_id", "family", "model_code"), on="product_id")
         .join(frames["firmware"].select("firmware_id", "version"), on="firmware_id"))
    if conversation_ids is not None:
        c = c.filter(pl.col("conversation_id").is_in(list(conversation_ids)))
    starts = frames["conversations"].select("customer_id", "started_at").sort("started_at")
    by_customer: dict[str, list[datetime]] = {}
    for cid, t in starts.iter_rows():
        by_customer.setdefault(cid, []).append(_ts(t))
    out = []
    for r in c.sort("conversation_id").to_dicts():
        t = _ts(r["started_at"])
        prior = sum(1 for p in by_customer[r["customer_id"]] if timedelta(0) < t - p <= timedelta(days=30))
        out.append(Scenario(
            scenario_id=r["conversation_id"], seed=r["seed"], customer_id=r["customer_id"], asset_id=r["asset_id"],
            product_id=r["product_id"], family=r["family"], model_code=r["model_code"], firmware_id=r["firmware_id"],
            firmware_version=r["version"], stated_issue=r["stated_issue"], detected_issue=r["detected_issue"],
            true_cause=r["true_cause"], pattern=r["pattern"], patience=r["patience"], started_at=r["started_at"],
            prior_contacts=prior,
        ))
    return out


def read_frames(folder: Path) -> tuple[dict[str, pl.DataFrame], GeneratorMeta]:
    """The frames and `generator.json` from a generator folder, each checked against its contract."""
    meta = GeneratorMeta.model_validate_json((folder / META_FILE).read_text(encoding="utf-8"))
    frames = {name: pl.read_parquet(folder / f"{name}.parquet") for name in FRAME_ORDER}
    errors = [e for name in FRAME_ORDER for e in frame_errors(name, frames[name])]
    if errors:
        raise ValueError(f"{folder} breaks the frame contract: " + "; ".join(errors))
    return frames, meta
