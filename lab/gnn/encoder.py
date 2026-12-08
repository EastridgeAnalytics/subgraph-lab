"""A heterogeneous GraphSAGE encoder (page 10, "GNNs"): one vector per node of every label.

`HeteroEncoder(node_types, edge_types, hidden, layers, num_nodes=..., in_dims=..., learned=...)`:

- each label's features are projected to `hidden` (`inp`, one `nn.Linear` per label);
- a label named in `learned` also gets a learned vector per node (`ids`, an `nn.Embedding` started at a normal with
  standard deviation 0.1), added to the projection. Nodes that many others share, a catalogue, are what it is for: such a
  vector belongs to the shared node, not to any one of the nodes that point at it;
- a ReLU, then `layers` rounds of a `HeteroConv` holding one `SAGEConv(hidden, hidden)` per edge type, averaged across
  edge types, each round's ReLU output added to the vectors it read (residual). A label no edge type reaches keeps its
  vectors.

With `layers` 0 there is no message passing: every vector is the node's own projection and learned vector, which is the
plain-MLP baseline an example sets beside the GNN to say what the graph adds.

The modules are created in the order `inp`, `ids`, `convs`, labels in `node_types` order and edge types in `edge_types`
order, so a model that builds this encoder first, then its own head, draws the same initial weights from the same seed
as one that created the same modules inline.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

import torch
from torch import nn


class HeteroEncoder(nn.Module):
    """`encode(x_dict, edge_index_dict) -> {label: [nodes, hidden]}`. `edge_index_dict` may hold fewer edge types than
    the encoder was built with (a training step that masks some edges out); a missing type passes no messages."""

    def __init__(self, node_types: Sequence[str], edge_types: Sequence[Sequence[str]], hidden: int, layers: int, *,
                 num_nodes: Mapping[str, int], in_dims: Mapping[str, int], learned: Iterable[str] = ()):
        super().__init__()
        from torch_geometric.nn import HeteroConv, SAGEConv

        learned = set(learned)
        self.node_types = list(node_types)
        self.edge_types = [tuple(e) for e in edge_types]
        self.hidden, self.layers = hidden, layers
        self.inp = nn.ModuleDict({t: nn.Linear(in_dims[t], hidden) for t in self.node_types})
        self.ids = nn.ModuleDict({t: nn.Embedding(num_nodes[t], hidden) for t in self.node_types
                                  if t in learned and num_nodes[t] > 0})
        for emb in self.ids.values():
            nn.init.normal_(emb.weight, std=0.1)
        self.convs = nn.ModuleList([
            HeteroConv({e: SAGEConv(hidden, hidden) for e in self.edge_types}, aggr="mean") for _ in range(layers)
        ])

    def encode(self, x_dict: Mapping[str, torch.Tensor], edge_index_dict: Mapping[tuple, torch.Tensor]
               ) -> dict[str, torch.Tensor]:
        h = {}
        for t in self.node_types:
            v = self.inp[t](x_dict[t])
            if t in self.ids:
                v = v + self.ids[t].weight
            h[t] = torch.relu(v)
        for conv in self.convs:
            out = conv(h, {e: edge_index_dict[e] for e in self.edge_types if e in edge_index_dict})
            h = {t: h[t] + torch.relu(out[t]) if t in out else h[t] for t in self.node_types}
        return h

    def forward(self, x_dict: Mapping[str, torch.Tensor], edge_index_dict: Mapping[tuple, torch.Tensor]
                ) -> dict[str, torch.Tensor]:
        return self.encode(x_dict, edge_index_dict)
