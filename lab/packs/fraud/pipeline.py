"""One run of the fraud example, step by step, stopping before the push (page 00, "The loop").

`run_recipe(recipe)` creates a run and runs it; `resume(run)` carries on from the first step that is not done, on the
core's loop (`lab.pipeline.run_steps`). The API runs these in a worker thread and the app follows the manifest. The push
is never a step here: it waits for a person, through `apply_push(confirm=True)`.

| Step | Runs when | Calls |
|---|---|---|
| pull | the run store does not exist yet | `run.pull()` |
| first_pass | the recipe searches, or lists node2vec | `run.first_pass()` |
| slice | the recipe has a search | `run.search()` |
| models | the recipe lists tgn or lpformer | `examples.<model>.run_model(run, keys)` for each it lists, tgn first |
| score | always | `run.score()` (factors, policy, communities, summaries, staging) |
| review | always | `run.preview_push()` |

The models step counts each model's accounts (`tgn_accounts`, `lpformer_accounts`). A model that did not run over
its size cap counts 0, and the sentence it wrote to `artifacts/models/<model>.skipped` is the step's note.
"""
from __future__ import annotations

import importlib
from pathlib import Path

from lab.common.log import get_logger
from lab.packs.fraud.contracts.recipe import Recipe
from lab.packs.fraud.run import Run
from lab.pipeline import run_steps

log = get_logger("pipeline")

STEPS = ("pull", "first_pass", "slice", "models", "score", "review")
TRAINED = ("tgn", "lpformer")  # the models the models step trains, in `ModelName`'s order


def wanted(run: Run) -> list[str]:
    """The steps this run's recipe asks for, in order."""
    r = run.recipe
    steps = ["pull"]
    if r.search or "node2vec" in r.models:
        steps.append("first_pass")
    if r.search:
        steps.append("slice")
    if any(m in r.models for m in TRAINED):
        steps.append("models")
    steps += ["score", "review"]
    return steps


def _models(run: Run) -> dict[str, int]:
    from lab.packs.fraud.slice.search import current_slice

    run.manifest.start("models")
    run.save()
    keys = current_slice(run)
    counts: dict[str, int] = {}
    notes: list[str] = []
    for name in TRAINED:
        if name not in run.recipe.models:
            continue
        module = importlib.import_module(f"examples.{name}")
        counts[f"{name}_accounts"] = int(module.run_model(run, keys))
        skipped = run.paths.artifacts / "models" / f"{name}.skipped"
        if skipped.exists():  # the model did not run, and its sentence says why
            notes.append(skipped.read_text(encoding="utf-8").strip())
    run.manifest.finish("models", counts, note=" ".join(notes) or None)
    run.save()
    return counts


def _do(run: Run, step: str) -> None:
    log.info("run %s: %s", run.id, step)
    if step == "pull":
        run.pull()
    elif step == "first_pass":
        run.first_pass()
    elif step == "slice":
        run.search()
    elif step == "models":
        _models(run)
    elif step == "score":
        run.score()
    elif step == "review":
        run.preview_push()


def _before(run: Run, step: str) -> None:
    if step == "pull" and run.paths.store.exists():
        from lab.roundtrip.pull import reset_store

        reset_store(run)  # a pull that did not finish leaves a store a second pull would refuse


def resume(run: Run, until: str | None = None) -> Run:
    """Run every wanted step that is not done, in order, stopping after `until` when it is given (decision 38: the
    agent's `egress` and `score` ask for part of the loop). A failure is on the manifest; it is raised too."""
    return run_steps(run, wanted(run), _do, STEPS, until=until, before=_before,
                     skipped_note="the recipe does not ask for it")


def run_recipe(recipe: Recipe, data_dir: Path | None = None, run_id: str | None = None) -> Run:
    """Create a run for `recipe` and run it up to the review."""
    run = Run.create(recipe, data_dir=data_dir, run_id=run_id)
    return resume(run)


def run_file(recipe_file: str | None = None) -> Run:
    """`python -m lab run [--recipe FILE]`: the recipe in FILE, or the default recipe, run up to the review."""
    recipe = Recipe.load(Path(recipe_file)) if recipe_file else Recipe()
    return run_recipe(recipe)
