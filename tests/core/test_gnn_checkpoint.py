"""Saved weights (page 10, "GNNs"): the hash is written beside the weights, a file changed afterwards is refused, and
tensor names are part of the hash."""
from __future__ import annotations

import json

import pytest

torch = pytest.importorskip("torch")

from lab.gnn import checkpoint  # noqa: E402


def model():
    torch.manual_seed(0)
    return torch.nn.Sequential(torch.nn.Linear(3, 4), torch.nn.ReLU(), torch.nn.Linear(4, 1))


def test_save_and_read_round_trip_with_the_hash_in_both_files(tmp_path):
    m = model()
    h = checkpoint.save(m, tmp_path, {"kind": "test"}, model_file="w.pt", meta_file="w.json")
    assert len(h) == 16 and json.loads((tmp_path / "w.json").read_text(encoding="utf-8")) == {"kind": "test",
                                                                                               "model_hash": h}
    state, meta = checkpoint.read(tmp_path, model_file="w.pt")
    assert meta["model_hash"] == h == checkpoint.weights_hash(m.state_dict())
    assert all(torch.equal(state[k], v) for k, v in m.state_dict().items())
    assert checkpoint.save(m, tmp_path / "again", {"kind": "test"}) == h  # same weights, same hash
    assert (tmp_path / "again" / checkpoint.MODEL_FILE).exists() and (tmp_path / "again" / checkpoint.META_FILE).exists()


def test_a_changed_file_is_refused_and_a_missing_one_says_where(tmp_path):
    checkpoint.save(model(), tmp_path, {})
    blob = torch.load(tmp_path / checkpoint.MODEL_FILE, weights_only=False)
    blob["state_dict"]["2.bias"] += 1.0
    torch.save(blob, tmp_path / checkpoint.MODEL_FILE)
    with pytest.raises(ValueError, match="does not hash"):
        checkpoint.read(tmp_path)
    with pytest.raises(FileNotFoundError, match="no saved weights"):
        checkpoint.read(tmp_path / "nowhere")


def test_tensor_names_are_part_of_the_hash():
    state = model().state_dict()
    moved = {f"encoder.{k}": v for k, v in state.items()}
    assert checkpoint.weights_hash(moved) != checkpoint.weights_hash(state)
