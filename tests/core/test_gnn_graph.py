"""Heterogeneous graph tensors (page 10, "GNNs"): labels and edge types go in the caller's order, the caller's feature
function is the only source of features, and a relationship to a node that is not there is left out."""
from __future__ import annotations

import polars as pl
import pytest

pytest.importorskip("torch_geometric")

import torch  # noqa: E402

from lab.gnn.graph import HeteroGraph, constant_features, to_hetero  # noqa: E402

NODES = {
    "Shop": pl.DataFrame({"shop_id": ["s2", "s1"], "kind": ["big", "small"]}),
    "Item": pl.DataFrame({"item_id": ["i1", "i2", "i3"]}),
    "Tag": pl.DataFrame({"tag_id": ["t1"]}),
}
KEYS = {"Shop": "shop_id", "Item": "item_id", "Tag": "tag_id"}
RELS = {
    ("Shop", "SELLS", "Item"): pl.DataFrame({"start": ["s1", "s2", "s2", "s9"], "end": ["i1", "i2", "i3", "i1"]}),
    ("Item", "TAGGED", "Tag"): pl.DataFrame({"start": ["i3"], "end": ["t1"]}),
    ("Tag", "NAMES", "Shop"): pl.DataFrame({"start": [], "end": []}, schema={"start": pl.String, "end": pl.String}),
}


def test_labels_and_edge_types_keep_the_callers_order_and_keys():
    g = to_hetero(NODES, RELS, key_of=KEYS)
    assert isinstance(g, HeteroGraph)
    node_types, edge_types = g.data.metadata()
    assert list(node_types) == ["Shop", "Item", "Tag"] and list(edge_types) == list(RELS)
    assert g.keys == {"Shop": ["s2", "s1"], "Item": ["i1", "i2", "i3"], "Tag": ["t1"]}
    assert g.index("Shop") == {"s2": 0, "s1": 1}
    assert [g.data[t].num_nodes for t in node_types] == [2, 3, 1]


def test_a_relationship_to_a_missing_node_is_left_out_and_empty_types_stay():
    g = to_hetero(NODES, RELS, key_of=KEYS)
    sells = g.data["Shop", "SELLS", "Item"].edge_index
    assert sells.tolist() == [[1, 0, 0], [0, 1, 2]]  # s9 is not a shop here
    assert g.data["Item", "TAGGED", "Tag"].edge_index.tolist() == [[2], [0]]
    assert g.data["Tag", "NAMES", "Shop"].edge_index.shape == (2, 0)


def test_features_come_only_from_the_callers_function():
    seen = []

    def features(label, frame):
        seen.append((label, frame.columns))
        return torch.full((frame.height, 2), float(len(label)))

    g = to_hetero(NODES, RELS, key_of=KEYS, features=features)
    assert [s[0] for s in seen] == ["Shop", "Item", "Tag"] and seen[0][1] == ["shop_id", "kind"]
    assert g.data["Shop"].x.tolist() == [[4.0, 4.0], [4.0, 4.0]]
    plain = to_hetero(NODES, RELS, key_of=KEYS)
    assert torch.equal(plain.data["Item"].x, constant_features("Item", NODES["Item"]))
    assert plain.data["Item"].x.shape == (3, 1)


def test_filtering_a_label_filters_its_edges():
    fewer = {**NODES, "Item": NODES["Item"].filter(pl.col("item_id") != "i2")}
    g = to_hetero(fewer, RELS, key_of=KEYS)
    assert g.keys["Item"] == ["i1", "i3"]
    assert g.data["Shop", "SELLS", "Item"].edge_index.tolist() == [[1, 0], [0, 1]]
