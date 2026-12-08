"""A run's generic half: its id, its folder, its two stores and its manifest. Every pack's run builds on it.

`RunBase` is what `lab.roundtrip` needs of a run (`lab.common.store.RunLike`) plus the table adapter. It knows nothing of
any use case: a pack's run class adds its own spec and its own steps (the fraud example's `Run`, with its recipe and the
facade the model examples call, is `lab.packs.fraud.run.Run`). `lab.Run` and `lab.run()` are the default pack's
(`lab.packs.default_hook`), looked up when first used.
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

import polars as pl

from lab.common.arrow import query_frame
from lab.common.store import RunPaths, list_runs, open_store, run_paths
from lab.contracts.manifest import RunManifest

# One writable connection per (thread, store path). Relate connections are thread-affine (DB-API threadsafety 1) and a
# store has one writer at a time, so a thread must close its stores before another thread opens them.
_OPEN: dict[tuple[int, str], object] = {}


class RunBase:
    def __init__(self, run_id: str, data_dir: Path | None = None):
        self.id = run_id
        self.paths: RunPaths = run_paths(run_id, data_dir)
        if not self.paths.manifest.exists():
            raise FileNotFoundError(f"no run {run_id} under {self.paths.root.parent}")
        self.manifest = RunManifest.load(self.paths.manifest)

    # ---- lifecycle -------------------------------------------------------------------------------------
    @classmethod
    def current(cls, data_dir: Path | None = None):
        """LAB_RUN_ID if set, else the newest run."""
        rid = os.environ.get("LAB_RUN_ID")
        if rid:
            return cls(rid, data_dir)
        runs = list_runs(data_dir)
        if not runs:
            raise FileNotFoundError("no runs yet; start one from the app, the API, or Run.create()")
        return cls(runs[0], data_dir)

    def save(self) -> None:
        self.manifest.save(self.paths.manifest)

    def reload(self) -> None:
        self.manifest = RunManifest.load(self.paths.manifest)

    # ---- stores ----------------------------------------------------------------------------------------
    def store(self, read_only: bool = False):
        """The run store (what `relate pull` filled). Writable by the lab only."""
        return self._open(self.paths.store, read_only)

    def push_store(self):
        """The push store (decision 22)."""
        return self._open(self.paths.push_store, False)

    def _open(self, path: Path, read_only: bool):
        if read_only:
            return open_store(path, read_only=True)
        key = (threading.get_ident(), str(path.resolve()))
        if key not in _OPEN:
            _OPEN[key] = open_store(path)
        return _OPEN[key]

    def close(self) -> None:
        """Close this thread's connections to the run's two stores."""
        for path in (self.paths.store, self.paths.push_store):
            conn = _OPEN.pop((threading.get_ident(), str(path.resolve())), None)
            if conn is not None:
                conn.close()

    def table(self, query: str, params: dict | None = None) -> pl.DataFrame:
        """Any Cypher on the run store, as a Polars frame through Arrow. The table adapter."""
        return query_frame(self.store(), query, params)
