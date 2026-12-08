"""A pack run: its folder, its two Relate stores, its manifest (page 09, "One run").

`NextActionRun` is the pack's counterpart of `lab.runs.Run`, built on the same generic parts: `lab.common.ids.run_id` for the
id (the same shape, so `lab.api.ops.check_run_id` accepts it), `lab.common.store.RunPaths` for the folder layout,
`lab.common.store.open_store` for Relate, and the lab's `RunManifest` (as `NextActionManifest`). It lives under
`LAB_DATA_DIR/next_action/runs/`, so the lab's own run list, worker and screens never see it (decision 57).

Implemented in wave 0; the director owns it.
"""
from __future__ import annotations

import threading
from pathlib import Path

from lab.common.ids import content_hash
from lab.common.ids import run_id as new_run_id
from lab.common.store import RunPaths, open_store
from lab.packs.next_action.contracts.manifest import NextActionManifest, NextActionRunSpec
from lab.settings import get_settings

SPEC_FILE = "spec.json"
_OPEN: dict[tuple[int, str], object] = {}  # one writable connection per (thread, store), as in lab.runs


def runs_root(data_dir: Path | None = None) -> Path:
    return Path(data_dir or get_settings().data_dir) / "next_action" / "runs"


def list_next_action_runs(data_dir: Path | None = None) -> list[str]:
    """Pack run ids, newest first."""
    root = runs_root(data_dir)
    if not root.exists():
        return []
    return sorted((p.name for p in root.iterdir() if (p / "manifest.json").exists()), reverse=True)


class NextActionRun:
    def __init__(self, run_id: str, data_dir: Path | None = None):
        self.id = run_id
        self.paths = RunPaths(run_id=run_id, root=runs_root(data_dir) / run_id)
        if not self.paths.manifest.exists():
            raise FileNotFoundError(f"no next-best-action run {run_id} under {self.paths.root.parent}")
        self.manifest = NextActionManifest.load(self.paths.manifest)
        self.spec = NextActionRunSpec.model_validate_json((self.paths.root / SPEC_FILE).read_text(encoding="utf-8"))

    @classmethod
    def create(cls, spec: NextActionRunSpec | None = None, data_dir: Path | None = None, run_id: str | None = None) -> NextActionRun:
        spec = spec or NextActionRunSpec()
        if spec.source == "frames" and not spec.frames_dir:
            raise ValueError("a run from frames needs frames_dir")
        answers = get_settings().next_action_answers
        if spec.source == "neo4j" and not spec.frames_dir and answers:  # LAB_NEXT_ACTION_ANSWERS: the default --answers
            spec = spec.model_copy(update={"frames_dir": str(answers)})
        rid = run_id or new_run_id()
        paths = RunPaths(run_id=rid, root=runs_root(data_dir) / rid)
        paths.root.mkdir(parents=True, exist_ok=False)
        paths.staged.mkdir()
        paths.artifacts.mkdir()
        (paths.root / SPEC_FILE).write_text(spec.model_dump_json(indent=2), encoding="utf-8")
        s = get_settings()
        params = {k: v for k, v in s.model_dump().items() if k.startswith("next_action_") and isinstance(v, int | float | str)}
        NextActionManifest(run_id=rid, recipe_hash=content_hash(spec.model_dump(mode="json")), params=params).save(paths.manifest)
        return cls(rid, data_dir)

    def save(self) -> None:
        self.manifest.save(self.paths.manifest)

    def reload(self) -> None:
        self.manifest = NextActionManifest.load(self.paths.manifest)

    def store(self, read_only: bool = False):
        """The run store, which `relate pull` (or `build_store`) filled."""
        return self._open(self.paths.store, read_only)

    def push_store(self):
        """The push store: keys, next_action_* properties and the pack's own nodes and relationships only."""
        return self._open(self.paths.push_store, False)

    def _open(self, path: Path, read_only: bool):
        if read_only:
            return open_store(path, read_only=True)
        key = (threading.get_ident(), str(path.resolve()))
        if key not in _OPEN:
            _OPEN[key] = open_store(path)
        return _OPEN[key]

    def close(self) -> None:
        """Close this thread's connections to the run's two stores, so `relate` can open them."""
        for path in (self.paths.store, self.paths.push_store):
            conn = _OPEN.pop((threading.get_ident(), str(path.resolve())), None)
            if conn is not None:
                conn.close()
