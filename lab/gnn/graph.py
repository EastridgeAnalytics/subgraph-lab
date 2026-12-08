"""Node frames and relationship frames as a PyTorch Geometric `HeteroData` (page 10, "GNNs").

`to_hetero(nodes, rels, key_of=..., features=...)` takes one Polars frame per label (its nodes, already filtered to the
ones the caller wants), one frame per relationship type (its `start` and `end` columns hold the end nodes' keys), the key
column of each label, and a function that turns a label's frame into its feature tensor. It returns a `HeteroGraph`: the
`HeteroData` and the node keys per label in index order.

Labels go into the `HeteroData` in the order of `nodes` and edge types in the order of `rels`. A model made from
`data.metadata()` creates its modules in that order, so the same order and the same seed give the same initial weights.
A relationship whose start or end is not among the nodes is left out, so filtering a label's frame filters its edges.
Edges are directed as given; add the reverse ones with `torch_geometric.transforms.ToUndirected` where a model wants them.

What becomes a feature is the caller's rule, never this module's: it sees only what `features` returns.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

import polars as pl

if TYPE_CHECKING:
    import torch
    from torch_geometric.data import HeteroData

EdgeType = tuple[str, str, str]  # (start label, relationship type, end label)
Features = Callable[[str, pl.DataFrame], "torch.Tensor"]


@dataclass
class HeteroGraph:
    data: HeteroData
    keys: dict[str, list[str]]  # label -> node keys in index order

    def index(self, label: str) -> dict[str, int]:
        """key -> index of one label's nodes."""
        return {k: i for i, k in enumerate(self.keys[label])}


def constant_features(label: str, frame: pl.DataFrame) -> torch.Tensor:
    """One feature, 1.0, per node: a label whose nodes say nothing of their own."""
    import torch

    return torch.ones((frame.height, 1), dtype=torch.float32)


def to_hetero(nodes: Mapping[str, pl.DataFrame], rels: Mapping[EdgeType, pl.DataFrame], *, key_of: Mapping[str, str],
              features: Features = constant_features) -> HeteroGraph:
    """The frames as `HeteroData`: `data[label].x = features(label, frame)` and `num_nodes`, then
    `data[start, type, end].edge_index` for every relationship frame whose two labels are in `nodes`."""
    import torch
    from torch_geometric.data import HeteroData

    data = HeteroData()
    keys: dict[str, list[str]] = {}
    for label, frame in nodes.items():
        keys[label] = frame[key_of[label]].to_list()
        data[label].x = features(label, frame)
        data[label].num_nodes = frame.height
    for (start, rel_type, end), frame in rels.items():
        s_idx = {k: i for i, k in enumerate(keys[start])}
        e_idx = {k: i for i, k in enumerate(keys[end])}
        pairs = [(s_idx[a], e_idx[b]) for a, b in frame.select("start", "end").iter_rows()
                 if a in s_idx and b in e_idx]
        edge_index = (torch.tensor(pairs, dtype=torch.long).t().contiguous() if pairs
                      else torch.empty((2, 0), dtype=torch.long))
        data[start, rel_type, end].edge_index = edge_index
    return HeteroGraph(data=data, keys=keys)
