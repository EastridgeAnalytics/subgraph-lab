"""The saved model (page 09, "Learning", step 4): weights and what is needed to use them again.

`folder / 'next_action_model.pt'` holds the state dict (with the node vectors of the training graph the model keeps, so a
decision point is scored without the run store) and the metadata: the model's configuration (node and edge types, hidden
size, layers, node counts, input sizes, the action order) and the vocabulary (the node keys per label, each customer's
registered devices, the firmware ids). `next_action_model.json` beside it holds the same metadata and the model hash: the first
16 hex of the SHA-256 of the weights (`lab.common.ids.content_hash` over every tensor, in name order, as raw bytes). A
recommendation names the hash it came from.

The saving, the reading and the hash are the core's `lab.gnn.checkpoint` (page 10); this module names the files and builds
`NextActionGNN` from the configuration. A file saved before the encoder moved into the core names the encoder's weights
`inp.`, `ids.` and `convs.`; `load` reads them as `encoder.inp.` and so on, after checking the hash they were saved with.

The model track owns this file.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

MODEL_FILE = "next_action_model.pt"
META_FILE = "next_action_model.json"
ENCODER_PARTS = ("inp.", "ids.", "convs.")  # the encoder's weights, as a file saved before the move names them


def save(model: Any, folder: Path, meta: dict[str, Any]) -> str:
    """Write the weights and the metadata. Returns the model hash. `meta['config']` is what `NextActionGNN` is built from."""
    from lab.gnn import checkpoint

    return checkpoint.save(model, folder, meta, model_file=MODEL_FILE, meta_file=META_FILE)


def load(folder: Path) -> tuple[Any, dict[str, Any]]:
    """The model, ready to score, and its metadata. Refuses weights whose hash is not the one recorded."""
    from lab.gnn import checkpoint
    from lab.packs.next_action.model.gnn import NextActionGNN

    path = folder / MODEL_FILE
    if not path.exists():
        raise FileNotFoundError(f"no trained next-best-action model at {path}")
    state, meta = checkpoint.read(folder, model_file=MODEL_FILE)
    state = {f"encoder.{k}" if k.startswith(ENCODER_PARTS) else k: v for k, v in state.items()}
    c = meta["config"]
    model = NextActionGNN((c["node_types"], [tuple(e) for e in c["edge_types"]]), c["hidden"], c["layers"], c["n_actions"],
                   num_nodes=c["num_nodes"], in_dims=c["in_dims"], action_order=c["action_order"],
                   dropout=c.get("dropout", 0.0))
    model.load_state_dict(state)
    model.eval()
    return model, meta
