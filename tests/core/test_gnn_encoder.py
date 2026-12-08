"""The heterogeneous encoder (page 10, "GNNs"): the same seed draws the same weights as the same modules made inline in
the same order, so a model that moved its encoding half into the core trains to the same numbers; zero layers is the
plain projection; learned vectors go only where asked; a missing edge type passes no messages."""
from __future__ import annotations

import pytest

pytest.importorskip("torch_geometric")

import torch  # noqa: E402
from torch import nn  # noqa: E402

from lab.gnn.encoder import HeteroEncoder  # noqa: E402

NODE_TYPES = ["Shop", "Item", "Tag"]
EDGE_TYPES = [("Shop", "SELLS", "Item"), ("Item", "rev_SELLS", "Shop"), ("Item", "TAGGED", "Tag"),
              ("Tag", "rev_TAGGED", "Item")]
NUM = {"Shop": 3, "Item": 5, "Tag": 2}
IN = {"Shop": 4, "Item": 1, "Tag": 3}
HIDDEN = 8


class Inline(nn.Module):
    """The same encoder written inline, then a head: how a model held it before the core had one."""

    def __init__(self, layers: int):
        super().__init__()
        from torch_geometric.nn import HeteroConv, SAGEConv

        self.inp = nn.ModuleDict({t: nn.Linear(IN[t], HIDDEN) for t in NODE_TYPES})
        self.ids = nn.ModuleDict({t: nn.Embedding(NUM[t], HIDDEN) for t in NODE_TYPES if t in ("Tag",)})
        for emb in self.ids.values():
            nn.init.normal_(emb.weight, std=0.1)
        self.convs = nn.ModuleList([HeteroConv({e: SAGEConv(HIDDEN, HIDDEN) for e in EDGE_TYPES}, aggr="mean")
                                    for _ in range(layers)])
        self.head = nn.Linear(HIDDEN, 2)


class Composed(nn.Module):
    def __init__(self, layers: int):
        super().__init__()
        self.encoder = HeteroEncoder(NODE_TYPES, EDGE_TYPES, HIDDEN, layers, num_nodes=NUM, in_dims=IN, learned=("Tag",))
        self.head = nn.Linear(HIDDEN, 2)


def graph():
    g = torch.Generator().manual_seed(1)
    x = {t: torch.rand((NUM[t], IN[t]), generator=g) for t in NODE_TYPES}
    sells = torch.tensor([[0, 1, 2, 2], [0, 1, 3, 4]])
    tagged = torch.tensor([[0, 3, 4], [0, 1, 1]])
    edges = {EDGE_TYPES[0]: sells, EDGE_TYPES[1]: sells.flip(0), EDGE_TYPES[2]: tagged, EDGE_TYPES[3]: tagged.flip(0)}
    return x, edges


@pytest.mark.parametrize("layers", [0, 2])
def test_the_same_seed_draws_the_same_weights_as_the_inline_modules(layers):
    torch.manual_seed(42)
    inline = Inline(layers).state_dict()
    torch.manual_seed(42)
    composed = Composed(layers).state_dict()
    renamed = {k.removeprefix("encoder."): v for k, v in composed.items()}
    assert list(renamed) == list(inline) and all(torch.equal(renamed[k], inline[k]) for k in inline)


def test_encode_gives_every_label_a_hidden_vector_and_zero_layers_is_the_projection():
    x, edges = graph()
    torch.manual_seed(0)
    deep = HeteroEncoder(NODE_TYPES, EDGE_TYPES, HIDDEN, 2, num_nodes=NUM, in_dims=IN, learned=("Tag",))
    h = deep.encode(x, edges)
    assert {t: tuple(v.shape) for t, v in h.items()} == {t: (NUM[t], HIDDEN) for t in NODE_TYPES}
    assert torch.equal(deep(x, edges)["Item"], h["Item"])
    flat = HeteroEncoder(NODE_TYPES, EDGE_TYPES, HIDDEN, 0, num_nodes=NUM, in_dims=IN, learned=("Tag",))
    out = flat.encode(x, edges)
    assert torch.allclose(out["Shop"], torch.relu(flat.inp["Shop"](x["Shop"])))
    assert torch.allclose(out["Tag"], torch.relu(flat.inp["Tag"](x["Tag"]) + flat.ids["Tag"].weight))


def test_learned_vectors_only_for_named_labels_with_nodes():
    enc = HeteroEncoder(NODE_TYPES, EDGE_TYPES, HIDDEN, 1, num_nodes={**NUM, "Tag": 0}, in_dims=IN,
                        learned=("Tag", "Item"))
    assert list(enc.ids) == ["Item"] and enc.layers == 1 and enc.hidden == HIDDEN
    assert enc.edge_types == EDGE_TYPES and enc.node_types == NODE_TYPES


def test_a_missing_edge_type_passes_no_messages():
    x, edges = graph()
    torch.manual_seed(0)
    enc = HeteroEncoder(NODE_TYPES, EDGE_TYPES, HIDDEN, 2, num_nodes=NUM, in_dims=IN)
    only_tags = {e: ei for e, ei in edges.items() if "TAGGED" in e[1]}
    h = enc.encode(x, only_tags)
    assert torch.allclose(h["Shop"], torch.relu(enc.inp["Shop"](x["Shop"])))  # no edge reaches a shop
    assert not torch.allclose(h["Item"], torch.relu(enc.inp["Item"](x["Item"])))
