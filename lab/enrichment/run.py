"""One General Enrichment run on disk (`LAB_DATA_DIR/enrichment/runs/<run_id>/`), implementing `WritebackRun`."""
from __future__ import annotations

import threading
from pathlib import Path

from lab.common.ids import content_hash
from lab.common.ids import run_id as new_run_id
from lab.common.store import RunPaths, open_store
from lab.enrichment.contracts import EnrichManifest, EnrichRunRequest
from lab.settings import get_settings
from lab.writeback.spec import PropertyTarget, RunMarker, WritebackSpec

REQUEST_FILE = "request.json"
_OPEN: dict[tuple[int, str], object] = {}


def runs_root(data_dir: Path | None = None) -> Path:
    return Path(data_dir or get_settings().data_dir) / "enrichment" / "runs"


def list_enrichment_runs(data_dir: Path | None = None) -> list[str]:
    root = runs_root(data_dir)
    if not root.exists():
        return []
    return sorted((p.name for p in root.iterdir() if (p / "manifest.json").exists()), reverse=True)


def writeback_spec(
    label_keys: dict[str, str],
    prefix: str,
    algorithms: list[str],
    mode: str,
    weight_property: str | None = None,
) -> WritebackSpec:
    """Build a dynamic, strictly checked WritebackSpec for the discovered keyed labels in this enrichment run."""
    targets = tuple(
        PropertyTarget(
            kind=f"enrich_{label.lower()}",
            label=label,
            key=key_prop,
            prefix=prefix,
        )
        for label, key_prop in sorted(label_keys.items())
    )
    marker_props: dict[str, object] = {
        "prefix": prefix,
        "mode": mode,
        "algorithms": list(algorithms),
        "labels": sorted(label_keys.keys()),
    }
    if weight_property:
        marker_props["weight_property"] = weight_property
    return WritebackSpec(
        name="enrichment",
        targets=targets,
        marker=RunMarker(
            label="EnrichmentRun",
            key="run_id",
            properties=marker_props,
        ),
        confirm_hint="confirm on the General enrichment Review and push screen for {run_id}",
    )


class EnrichmentRun:
    def __init__(self, run_id: str, data_dir: Path | None = None):
        self.id = run_id
        self.paths = RunPaths(run_id=run_id, root=runs_root(data_dir) / run_id)
        if not self.paths.manifest.exists():
            raise FileNotFoundError(f"no enrichment run {run_id} under {self.paths.root.parent}")
        self.manifest = EnrichManifest.load(self.paths.manifest)
        self.request = EnrichRunRequest.model_validate_json((self.paths.root / REQUEST_FILE).read_text(encoding="utf-8"))

    @classmethod
    def create(cls, request: EnrichRunRequest, data_dir: Path | None = None, run_id: str | None = None) -> EnrichmentRun:
        rid = run_id or new_run_id()
        paths = RunPaths(run_id=rid, root=runs_root(data_dir) / rid)
        paths.root.mkdir(parents=True, exist_ok=False)
        paths.staged.mkdir()
        paths.artifacts.mkdir()
        (paths.root / REQUEST_FILE).write_text(request.model_dump_json(indent=2), encoding="utf-8")
        EnrichManifest(
            run_id=rid,
            recipe_hash=content_hash(request.model_dump(mode="json")),
            prefix=request.prefix,
            mode=request.slice.mode,
            algorithms=list(request.algorithms),
            weight_property=request.weight_property,
        ).save(paths.manifest)
        return cls(rid, data_dir)

    def spec(self) -> WritebackSpec:
        return writeback_spec(
            label_keys=self.manifest.label_keys,
            prefix=self.manifest.prefix,
            algorithms=self.manifest.algorithms,
            mode=self.manifest.mode,
            weight_property=self.manifest.weight_property,
        )

    def save(self) -> None:
        self.manifest.save(self.paths.manifest)

    def reload(self) -> None:
        self.manifest = EnrichManifest.load(self.paths.manifest)

    def store(self, read_only: bool = False):
        return self._open(self.paths.store, read_only)

    def push_store(self):
        return self._open(self.paths.push_store, False)

    def _open(self, path: Path, read_only: bool):
        if read_only:
            return open_store(path, read_only=True)
        key = (threading.get_ident(), str(path.resolve()))
        if key not in _OPEN:
            _OPEN[key] = open_store(path)
        return _OPEN[key]

    def close(self) -> None:
        for path in (self.paths.store, self.paths.push_store):
            conn = _OPEN.pop((threading.get_ident(), str(path.resolve())), None)
            if conn is not None:
                conn.close()
