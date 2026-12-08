"""Node embeddings over any heterogeneous graph (page 10, "Maps").

`embed(graph, dim, seed, epochs)` is the lab's one Node2Vec training loop, PyTorch Geometric's own Node2Vec example
adapted (page 03): seeded, CPU only, returning one vector per node. The loop lives here and nowhere else;
`examples/node2vec` runs it on a slice.

`node_embeddings(graph, dim, seed)` makes a heterogeneous graph homogeneous (every label's nodes in one index space, every
edge in both directions) and runs `embed` on it. Node2Vec reads the edges only: no node property reaches the vectors, so
a property a map must not be told cannot leak through them. A caller that wants some nodes left out of the walks builds
the graph without them.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np
    import torch

    from lab.gnn.graph import HeteroGraph

EPOCHS = 5  # a few; PyG's example trains 100 on Cora. Time on the 1M seed: to measure


def embed(graph, dim: int, seed: int, epochs: int = EPOCHS) -> torch.Tensor:
    """One `dim`-wide embedding per node of `graph` (anything with `data.edge_index` and `data.num_nodes`), in node
    index order.

    Same seed, same graph, same run on the same machine gives the same embeddings (random walks are drawn from the
    torch generator that `torch.manual_seed` sets).
    """
    import torch
    from torch_geometric.nn import Node2Vec

    torch.manual_seed(seed)
    model = Node2Vec(
        graph.data.edge_index,
        embedding_dim=dim,
        walk_length=10,  # PyG: 20
        context_size=5,  # PyG: 10
        walks_per_node=5,  # PyG: 10
        num_negative_samples=1,
        p=1.0,
        q=1.0,
        sparse=True,
        num_nodes=graph.data.num_nodes,
    )
    loader = model.loader(batch_size=32, shuffle=True, num_workers=0)  # PyG: 128; num_workers=0: seeded, and Windows
    optimizer = torch.optim.SparseAdam(list(model.parameters()), lr=0.1)  # PyG: 0.01

    model.train()
    for _ in range(epochs):
        for pos_rw, neg_rw in loader:
            optimizer.zero_grad()
            loss = model.loss(pos_rw, neg_rw)
            loss.backward()
            optimizer.step()
    model.eval()
    with torch.no_grad():
        return model().detach().clone()


def homogeneous_edges(graph: HeteroGraph):
    """(edge_index over all nodes, the offset of each label's first node, the number of nodes). Labels are in
    `graph.keys` order; both directions of every edge are present."""
    import torch

    offset: dict[str, int] = {}
    total = 0
    for label, keys in graph.keys.items():
        offset[label], total = total, total + len(keys)
    parts = []
    for (start, _type, end), store in graph.data.edge_items():
        ei = store.edge_index
        if ei.numel():
            parts.append(torch.stack([ei[0] + offset[start], ei[1] + offset[end]]))
    both = torch.cat(parts, dim=1) if parts else torch.empty((2, 0), dtype=torch.long)
    return torch.cat([both, both.flip(0)], dim=1), offset, total


def node_embeddings(graph: HeteroGraph, dim: int, seed: int, epochs: int | None = None) -> dict[str, np.ndarray]:
    """label -> an array [nodes of that label, dim], rows in `graph.keys[label]` order. Same seed, same graph, same
    machine: the same numbers. `epochs` None is `EPOCHS`."""
    from types import SimpleNamespace

    edge_index, offset, total = homogeneous_edges(graph)
    flat = SimpleNamespace(data=SimpleNamespace(edge_index=edge_index, num_nodes=total))
    z = embed(flat, dim, seed, EPOCHS if epochs is None else epochs).numpy()
    return {label: z[offset[label]: offset[label] + len(keys)] for label, keys in graph.keys.items()}
