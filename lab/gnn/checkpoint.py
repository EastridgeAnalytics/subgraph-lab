"""Saved weights with a content hash (page 10, "GNNs").

`save(model, folder, meta, model_file=..., meta_file=...)` writes `folder / model_file`, a `torch.save` of the state dict
and `meta`, and `folder / meta_file`, the same `meta` as JSON with `model_hash` added. `read(folder, model_file=...)`
gives back the state dict and the metadata, and refuses weights that do not hash to the recorded `model_hash`. Building
the model from the metadata is the caller's: this module knows no model class.

The hash is the first 16 hex of a SHA-256 (`lab.common.ids.content_hash`) over every tensor's name, shape, dtype and raw
bytes, in name order. Tensor names are part of it, so moving a module inside a model changes the hash of the same weights.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

MODEL_FILE = "model.pt"
META_FILE = "model.json"


def weights_hash(state_dict: dict[str, Any]) -> str:
    """SHA-256 over every tensor's name, shape, dtype and raw bytes, in name order; 16 hex."""
    from lab.common.ids import content_hash

    parts = []
    for name in sorted(state_dict):
        t = state_dict[name].detach().cpu().contiguous()
        parts.append(f"{name}|{tuple(t.shape)}|{t.dtype}|".encode())
        parts.append(t.numpy().tobytes())
    return content_hash(b"".join(parts))


def save(model: Any, folder: Path, meta: dict[str, Any], *, model_file: str = MODEL_FILE,
         meta_file: str = META_FILE) -> str:
    """Write the weights and the metadata; returns the hash, which is also in both files as `model_hash`."""
    import torch

    folder.mkdir(parents=True, exist_ok=True)
    state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    model_hash = weights_hash(state)
    meta = {**meta, "model_hash": model_hash}
    torch.save({"state_dict": state, "meta": meta}, folder / model_file)
    (folder / meta_file).write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return model_hash


def read(folder: Path, *, model_file: str = MODEL_FILE) -> tuple[dict[str, Any], dict[str, Any]]:
    """(state dict, metadata) from `folder / model_file`. FileNotFoundError when it is missing; ValueError when the
    weights do not hash to the `model_hash` saved with them."""
    import torch

    path = folder / model_file
    if not path.exists():
        raise FileNotFoundError(f"no saved weights at {path}")
    saved = torch.load(path, map_location="cpu", weights_only=False)
    meta, state = saved["meta"], saved["state_dict"]
    if weights_hash(state) != meta["model_hash"]:
        raise ValueError(f"{path} does not hash to {meta['model_hash']}: the file changed after it was saved")
    return state, meta
