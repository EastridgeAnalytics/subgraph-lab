"""A run of the fraud example: one pass of the loop, its two stores, its manifest, its recipe. The one object examples,
the API and the tools use. `lab.Run` and `lab.run()` are this class and function while the example is the default pack.

The facade below fixes the function each track provides. A track implements its function under the name given;
the facade never grows a second way to do the same job. The generic half (id, folders, stores, manifest, `table`,
`close`, `current`) is `lab.runs.RunBase`.

| Facade method | Implemented in | Track |
|---|---|---|
| `pull()` | `lab.packs.fraud.roundtrip.pull.pull(run) -> PullResult` | 1b |
| `stage(df, key, kind)` | `lab.packs.fraud.roundtrip.stage.stage(run, df, key, kind) -> int` | 1e |
| `preview_push()` | `lab.packs.fraud.roundtrip.push.preview(run) -> Review` | 1e |
| `apply_push(confirm)` | `lab.packs.fraud.roundtrip.push.apply(run, confirm) -> PushResult` | 1e |
| `to_pyg()` and the rest | `lab.packs.fraud.adapters.<name>(run, ...)` | 1c |
| `first_pass()` | `lab.packs.fraud.slice.first_pass.first_pass(run) -> dict[str, int]` | 2a |
| `search(spec)` | `lab.packs.fraud.slice.search.search_slice(run, spec) -> SliceEstimate` | 2a |
| `score()` | `lab.packs.fraud.scoring.pipeline.score(run) -> dict[str, int]` | 2b, 3a, 3b |
"""
from __future__ import annotations

from pathlib import Path

import polars as pl
import yaml

from lab.api.view import RunView as BaseView
from lab.api.view import read_text
from lab.common.ids import content_hash
from lab.common.ids import run_id as new_run_id
from lab.common.store import run_paths
from lab.contracts.manifest import RunManifest
from lab.packs.fraud.contracts.recipe import Recipe, SearchSpec
from lab.runs import RunBase


class Run(RunBase):
    def __init__(self, run_id: str, data_dir: Path | None = None):
        super().__init__(run_id, data_dir)
        self.recipe = Recipe.load(self.paths.recipe)

    # ---- lifecycle -------------------------------------------------------------------------------------
    @classmethod
    def create(cls, recipe: Recipe | None = None, data_dir: Path | None = None, run_id: str | None = None) -> Run:
        recipe = recipe or Recipe()
        rid = run_id or new_run_id()
        paths = run_paths(rid, data_dir)
        paths.root.mkdir(parents=True, exist_ok=False)
        paths.staged.mkdir()
        paths.artifacts.mkdir()
        paths.recipe.write_text(recipe.dump_yaml(), encoding="utf-8")
        RunManifest(run_id=rid, recipe_hash=content_hash(recipe.model_dump(mode="json"))).save(paths.manifest)
        return cls(rid, data_dir)

    # ---- the tracks' functions ---------------------------------------------------------------------------
    def pull(self):
        from lab.packs.fraud.roundtrip.pull import pull

        return pull(self)

    def first_pass(self):
        from lab.packs.fraud.slice.first_pass import first_pass

        return first_pass(self)

    def search(self, spec: SearchSpec | None = None):
        from lab.packs.fraud.slice.search import search_slice

        return search_slice(self, spec or self.recipe.search)

    def to_pyg(self, **kw):
        from lab.packs.fraud.adapters import to_pyg

        return to_pyg(self, **kw)

    def to_temporal(self, **kw):
        from lab.packs.fraud.adapters import to_temporal

        return to_temporal(self, **kw)

    def to_networkx(self, **kw):
        from lab.packs.fraud.adapters import to_networkx

        return to_networkx(self, **kw)

    def to_series(self, **kw):
        from lab.packs.fraud.adapters import to_series

        return to_series(self, **kw)

    def score(self):
        from lab.packs.fraud.scoring.pipeline import score

        return score(self)

    def stage(self, df: pl.DataFrame, key: str | None = None, kind: str = "account") -> int:
        from lab.packs.fraud.roundtrip.stage import stage

        return stage(self, df, key or self.recipe.graph.account_key, kind)

    def preview_push(self):
        from lab.packs.fraud.roundtrip.push import preview

        return preview(self)

    def apply_push(self, confirm: bool = False):
        from lab.packs.fraud.roundtrip.push import apply

        return apply(self, confirm)

    def push(self, confirm: bool = False):
        """The examples' last line. Without confirm it is the preview: the dry run plus the delta. Only `True` itself
        pushes; any other value but `False` goes to `apply_push`, which refuses it (decision 50)."""
        return self.preview_push() if confirm is False else self.apply_push(confirm)


def run(run_id: str | None = None, data_dir: Path | None = None) -> Run:
    """`lab.run()`: the run named, or LAB_RUN_ID, or the newest."""
    return Run(run_id, data_dir) if run_id else Run.current(data_dir)


class RunView(BaseView):
    """A run as the example's read-only routes see it: `id`, `paths` and `recipe`. It never opens the manifest
    (`lab.api.view` says why)."""

    def __init__(self, run_id: str, data_dir: Path | None = None):
        super().__init__(run_id, data_dir)
        self.recipe = Recipe.model_validate(yaml.safe_load(read_text(self.paths.recipe)) or {})
