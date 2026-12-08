"""Evaluation (page 09, "Learning", step 7): how much better, measured where training never looked.

Page 09: "On the test conversations and on the named holdout, replay four policies (logged, lookup, learned, oracle) and
report per policy: defeat rate, resolved rate, mean quality, mean quality_oracle, right first action, mean turns; and per
planted pattern, the learned policy's defeat rate against the logged agent's. Plus an inverse-propensity estimate of the
learned policy's return on the test logs, which needs no simulator. Every number goes on the manifest's `evaluation` and
into `run.paths.artifacts / 'evaluation.json'`, tagged with the run. None is a claim until a run has made it."

Beside the four, `rule`: the logged agent's rules without its 12% exploration, so a gain that is only "stop exploring"
shows as such; and `mlp`: the same value model with no message passing (`gnn`, layers 0), so the table says what the graph
adds. Every policy meets the same scenarios with the same random numbers (decision 62). The test split carries the
number, with a paired bootstrap interval; the holdout of 15 is a walk-through, not a statistic.

Only this module and `replay` read the answer key, through the simulator's scenarios. The model never does.

The learned policy's replayed path on every test and holdout conversation goes to `artifacts/replay.parquet`, one row per
replayed step (`replay.replay_steps`, the frozen columns): what the screen shows beside the logged path, and what the
write-back stages as each conversation's `ReplayStep` chain. A run with no answer key has no replay and no such file.

    python -m lab.packs.next_action.model.evaluate RUN_ID [--frames DIR]

The model track owns this file.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import polars as pl

from lab.packs.next_action.writeback.tables import REPLAY_FILE

if TYPE_CHECKING:
    from lab.packs.next_action.run import NextActionRun

POLICIES = ("logged", "rule", "lookup", "mlp", "learned", "oracle")
PATTERNS = ("P1", "P2", "P3", "P4", "P5", "decoy", "none")
SPLITS = ("test", "holdout")
EVALUATION_FILE = "evaluation.json"
REPLAYED = "learned"  # the one policy whose replayed path is kept, in REPLAY_FILE (the frozen columns)
BOOTSTRAP = 2000
HOLDOUT_NOTE = "15 conversations: a walk-through, not a statistic; the test split carries the number"


class _Named:
    """A policy under another name."""

    def __init__(self, policy, name: str):
        self.policy, self.name = policy, name

    def choose(self, view):
        return self.policy.choose(view)


def metrics(df: pl.DataFrame) -> dict[str, float]:
    n = df.height
    if n == 0:
        return {"n": 0}
    points = int(df["on_path_points"].sum())
    return {
        "n": n,
        "resolved_rate": round(float(df["resolved"].mean()), 4),
        "defeat_rate": round(float(df["defeat"].mean()), 4),
        "abandoned_rate": round(float(df["abandoned"].mean()), 4),
        "good_end_rate": round(float(df["good_end"].mean()), 4),
        "mean_turns": round(float(df["turns"].mean()), 4),
        "mean_quality": round(float(df["quality"].mean()), 4),
        "mean_quality_oracle": round(float(df["quality_oracle"].mean()), 4),
        "right_first_action": round(float(df["right_first_action"].mean()), 4),
        "best_path_agreement": round(int(df["on_path_matches"].sum()) / points, 4) if points else 0.0,
        "on_path_points": points,
    }


def by_pattern(df: pl.DataFrame) -> dict[str, dict[str, float]]:
    out = {}
    for p in PATTERNS:
        sub = df.filter(pl.col("pattern") == p)
        if sub.height:
            out[p] = {"n": sub.height, "defeat_rate": round(float(sub["defeat"].mean()), 4),
                      "resolved_rate": round(float(sub["resolved"].mean()), 4),
                      "mean_quality": round(float(sub["quality"].mean()), 4)}
    return out


def paired_counts(a: pl.DataFrame, b: pl.DataFrame) -> dict[str, int]:
    """Scenarios where b's quality is higher, the same, lower than a's."""
    d = (b["quality"] - a["quality"]).to_numpy()
    return {"better": int((d > 1e-9).sum()), "same": int((abs(d) <= 1e-9).sum()), "worse": int((d < -1e-9).sum())}


def bootstrap(a: pl.DataFrame, b: pl.DataFrame, seed: int, n: int = BOOTSTRAP) -> dict[str, list[float] | float]:
    """Paired bootstrap of b minus a over scenarios: the mean difference in defeat rate and in quality, 95% interval."""
    import numpy as np

    dd = b["defeat"].cast(pl.Float64).to_numpy() - a["defeat"].cast(pl.Float64).to_numpy()
    dq = b["quality"].to_numpy() - a["quality"].to_numpy()
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(dd), size=(n, len(dd)))
    bd, bq = dd[idx].mean(axis=1), dq[idx].mean(axis=1)
    return {"defeat_rate_diff": round(float(dd.mean()), 4),
            "defeat_rate_diff_95": [round(float(np.quantile(bd, 0.025)), 4), round(float(np.quantile(bd, 0.975)), 4)],
            "quality_diff": round(float(dq.mean()), 4),
            "quality_diff_95": [round(float(np.quantile(bq, 0.025)), 4), round(float(np.quantile(bq, 0.975)), 4)],
            "resamples": n}


def ips(points, choices: list[str]) -> dict[str, float]:
    """Inverse-propensity estimate of a deterministic policy's return on logged conversations: a conversation counts
    with weight prod(1 / propensity) when the policy agrees with every logged action, else 0. Return: quality / 100."""
    f = points.frame.with_columns(pl.Series("choice", choices))
    per = (f.with_columns((pl.col("choice") == pl.col("action_id")).alias("agree"))
           .group_by("conversation_id", maintain_order=True)
           .agg(pl.col("agree").all(), (1.0 / pl.col("propensity")).product().alias("w"),
                pl.col("reward").last().alias("r_last"), pl.len().alias("n")))
    # the last decision's reward is quality/100 undiscounted
    w = per.select(pl.when(pl.col("agree")).then(pl.col("w")).otherwise(0.0)).to_series()
    r = per["r_last"]
    n = per.height
    total = float(w.sum())
    return {"conversations": n, "agreeing": int(per["agree"].sum()),
            "ips": round(float((w * r).sum()) / n, 4) if n else 0.0,
            "wis": round(float((w * r).sum()) / total, 4) if total else 0.0,
            "logged_mean": round(float(r.mean()), 4) if n else 0.0}


def evaluate(run: NextActionRun, frames_dir=None) -> dict[str, float]:
    """Metrics by name, for example `holdout.learned.defeat_rate`. The scenarios need the answer key: `frames_dir` is
    the generator folder the run's data came from (the run spec's, when it has one)."""
    from lab.common.ids import iso_utc
    from lab.packs.next_action.model.baseline import LookupPolicy
    from lab.packs.next_action.model.dataset import decision_points
    from lab.packs.next_action.model.recommend import load_policy, run_graph
    from lab.packs.next_action.model.replay import replay_steps, run_policy
    from lab.packs.next_action.model.train import MLP_FOLDER
    from lab.packs.next_action.sim.policies import LoggedPolicy, OraclePolicy
    from lab.packs.next_action.sim.writer import read_frames, scenarios_from_frames
    from lab.settings import get_settings

    s = get_settings()
    folder = frames_dir or run.spec.frames_dir
    if not folder:
        raise ValueError(f"run {run.id} has no generator folder to evaluate against: give --frames")
    t0 = time.perf_counter()
    run.manifest.start("evaluate")
    run.save()
    frames, gen = read_frames(Path(folder))
    graph = run_graph(run)
    split_of = dict(graph.nodes["Conversation"].select("conversation_id", "split").iter_rows())
    gen_split = dict(frames["splits"].select("conversation_id", "split").iter_rows())
    if split_of != gen_split:
        raise ValueError(f"{folder} is not the data run {run.id} was built from: the conversations or splits differ")
    best = {cid: list(p) for cid, p in frames["answer_key"].select("conversation_id", "best_path").iter_rows()}
    holdout_name = dict(frames["splits"].select("conversation_id", "holdout_name").iter_rows())

    train_points = decision_points(graph, "train")
    learned = load_policy(run.paths.artifacts, "learned")
    policies: dict[str, Any] = {
        "logged": LoggedPolicy(s.next_action_exploration),
        "rule": _Named(LoggedPolicy(0.0), "rule"),  # the logged agent's rules without its exploration
        "lookup": LookupPolicy.fit(train_points),
        "learned": learned,
        "oracle": OraclePolicy(best),
    }
    if (run.paths.artifacts / MLP_FOLDER).exists():
        policies["mlp"] = load_policy(run.paths.artifacts / MLP_FOLDER, "mlp")
    meta = learned.meta
    out: dict[str, Any] = {
        "run_id": run.id, "evaluated_at": iso_utc(), "model_hash": learned.model_hash,
        "mlp_hash": policies["mlp"].model_hash if "mlp" in policies else None,
        "seed": s.next_action_seed, "data": {"frames_dir": str(folder), "simulator": gen.simulator, "size": gen.size,
                                     "generator_seed": gen.seed, "fingerprint": gen.fingerprint},
        "sizes": {**{k: sum(1 for v in split_of.values() if v == k) for k in ("train", "test", "holdout")},
                  "train_decision_points": train_points.frame.height},
        "training": {"epochs": meta["epochs"], "seconds": meta["seconds"], "seconds_per_epoch": meta["seconds_per_epoch"],
                     "hidden": meta["config"]["hidden"], "layers": meta["config"]["layers"],
                     "learning_rate": meta["learning_rate"], "target": meta["target"],
                     "final_loss": meta["loss"][-1] if meta["loss"] else None,
                     "mlp_seconds": policies["mlp"].meta["seconds"] if "mlp" in policies else None},
        "max_turns": s.next_action_max_turns, "policies": [p for p in POLICIES if p in policies],
        "metrics": {}, "patterns": {}, "paired": {}, "interval": {}, "ips": {}, "holdout_note": HOLDOUT_NOTE,
        "holdout_walkthrough": [],
    }
    rows: dict[str, dict[str, pl.DataFrame]] = {}
    for split in SPLITS:
        ids = sorted(c for c, v in split_of.items() if v == split)
        scenarios = scenarios_from_frames(frames, ids)
        rows[split] = {name: run_policy(scenarios, p, max_turns=s.next_action_max_turns, best_paths=best)
                       for name, p in policies.items()}
        out["metrics"][split] = {name: metrics(df) for name, df in rows[split].items()}
        out["patterns"][split] = {name: by_pattern(df) for name, df in rows[split].items()}
        out["paired"][split] = {f"{name}_vs_logged": paired_counts(rows[split]["logged"], df)
                                for name, df in rows[split].items() if name != "logged"}
    test = rows["test"]
    for name in ("learned", "mlp", "lookup"):
        if name in test:
            out["interval"][f"test.{name}_vs_logged"] = bootstrap(test["logged"], test[name], s.next_action_seed)
    if "mlp" in test:
        out["interval"]["test.learned_vs_mlp"] = bootstrap(test["mlp"], test["learned"], s.next_action_seed)
    out["interval"]["test.learned_vs_lookup"] = bootstrap(test["lookup"], test["learned"], s.next_action_seed)

    test_points = decision_points(graph, "test")
    for name in ("learned", "mlp", "lookup"):
        if name in policies:
            out["ips"][name] = ips(test_points, [policies[name].choose(v) for v in test_points.views])

    h = rows["holdout"]
    for i, cid in enumerate(h["logged"]["conversation_id"].to_list()):
        out["holdout_walkthrough"].append({
            "conversation_id": cid, "name": holdout_name.get(cid), "pattern": h["logged"]["pattern"][i],
            "best_path": best[cid],
            **{name: {"outcome": df["outcome"][i], "quality": df["quality"][i], "actions": df["actions"][i].to_list()}
               for name, df in h.items()},
        })
    out["seconds"] = round(time.perf_counter() - t0, 2)

    steps = pl.concat([replay_steps(rows[split][REPLAYED], split) for split in SPLITS])
    steps.write_parquet(run.paths.artifacts / REPLAY_FILE)
    flat = flatten(out)
    (run.paths.artifacts / EVALUATION_FILE).write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    run.reload()
    run.manifest.evaluation = flat
    run.manifest.finish("evaluate", {"test": out["sizes"]["test"], "holdout": out["sizes"]["holdout"],
                                     "policies": len(policies), "replay_steps": steps.height},
                        note=f"replayed in the simulator; {HOLDOUT_NOTE}")
    run.manifest.relate["evaluate"] = "none: the simulator replays the held-out scenarios"
    run.save()
    return flat


def flatten(ev: dict[str, Any]) -> dict[str, float]:
    """The manifest's `evaluation`: numbers only, named `split.policy.metric`."""
    flat: dict[str, float] = {}
    for split, per in ev["metrics"].items():
        for name, m in per.items():
            for k, v in m.items():
                flat[f"{split}.{name}.{k}"] = float(v)
    for split, per in ev["patterns"].items():
        for name, pats in per.items():
            for p, m in pats.items():
                flat[f"{split}.{name}.pattern.{p}.defeat_rate"] = float(m["defeat_rate"])
    for split, per in ev["paired"].items():
        for name, c in per.items():
            for k, v in c.items():
                flat[f"{split}.{name}.{k}"] = float(v)
    for name, b in ev["interval"].items():
        flat[f"{name}.defeat_rate_diff"] = b["defeat_rate_diff"]
        flat[f"{name}.defeat_rate_diff_lo"], flat[f"{name}.defeat_rate_diff_hi"] = b["defeat_rate_diff_95"]
        flat[f"{name}.quality_diff"] = b["quality_diff"]
        flat[f"{name}.quality_diff_lo"], flat[f"{name}.quality_diff_hi"] = b["quality_diff_95"]
    for name, m in ev["ips"].items():
        for k, v in m.items():
            flat[f"test.ips.{name}.{k}"] = float(v)
    flat["training.seconds"] = float(ev["training"]["seconds"])
    return flat


def load_evaluation(run: NextActionRun) -> dict[str, Any]:
    return json.loads((run.paths.artifacts / EVALUATION_FILE).read_text(encoding="utf-8"))


def table(ev: dict[str, Any]) -> str:
    """The evaluation as a compact text table."""
    cols = ("resolved_rate", "defeat_rate", "abandoned_rate", "mean_turns", "mean_quality", "best_path_agreement")
    heads = ("resolved", "defeat", "abandoned", "turns", "quality", "best-path")
    lines = [f"run {ev['run_id']} · model {ev['model_hash']} · seed {ev['seed']} · data {ev['data']['simulator']} "
             f"{ev['data']['size']} seed {ev['data']['generator_seed']} · train {ev['sizes']['train']} conversations "
             f"({ev['sizes']['train_decision_points']} decision points), test {ev['sizes']['test']}, holdout "
             f"{ev['sizes']['holdout']}",
             f"training {ev['training']['epochs']} epochs in {ev['training']['seconds']:.1f} s "
             f"({ev['training']['seconds_per_epoch']:.3f} s per epoch)"]
    for split in SPLITS:
        lines.append("")
        lines.append(f"{split} (n={ev['metrics'][split]['logged']['n']})"
                     + (f" — {ev['holdout_note']}" if split == "holdout" else ""))
        lines.append(f"  {'policy':<8}" + "".join(f"{h:>11}" for h in heads) + f"{'vs logged b/s/w':>18}")
        for name in ev["policies"]:
            m = ev["metrics"][split][name]
            pc = ev["paired"][split].get(f"{name}_vs_logged")
            tail = f"{pc['better']:>6}/{pc['same']}/{pc['worse']}" if pc else ""
            lines.append(f"  {name:<8}" + "".join(f"{m[c]:>11.3f}" if c != "mean_quality" else f"{m[c]:>11.1f}"
                                                  for c in cols) + f"{tail:>18}")
        lines.append("  defeat rate per planted pattern (n):")
        pats = ev["patterns"][split]
        for p in PATTERNS:
            if p in pats.get("logged", {}):
                lines.append(f"    {p:<6} n={pats['logged'][p]['n']:<4}" + "".join(
                    f"{name}={pats[name][p]['defeat_rate']:.2f}  " for name in ev["policies"]))
    lines.append("")
    for name, b in ev["interval"].items():
        lines.append(f"{name}: defeat {b['defeat_rate_diff']:+.3f} [{b['defeat_rate_diff_95'][0]:+.3f}, "
                     f"{b['defeat_rate_diff_95'][1]:+.3f}], quality {b['quality_diff']:+.2f} "
                     f"[{b['quality_diff_95'][0]:+.2f}, {b['quality_diff_95'][1]:+.2f}] (paired bootstrap, 95%)")
    for name, m in ev["ips"].items():
        lines.append(f"test IPS {name}: {m['ips']:.3f} (WIS {m['wis']:.3f}; agrees with {m['agreeing']} of "
                     f"{m['conversations']} logged conversations; logged mean {m['logged_mean']:.3f})")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    import os

    os.environ.setdefault("DO_NOT_TRACK", "1")
    p = argparse.ArgumentParser(prog="python -m lab.packs.next_action.model.evaluate",
                                description="evaluate a trained next-best-action run by paired replay")
    p.add_argument("run_id", metavar="RUN_ID")
    p.add_argument("--frames", default=None, help="the generator folder; default the run spec's")
    a = p.parse_args(argv)
    from lab.packs.next_action.run import NextActionRun

    run = NextActionRun(a.run_id)
    try:
        evaluate(run, a.frames)
    finally:
        run.close()
    print(table(load_evaluation(run)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
