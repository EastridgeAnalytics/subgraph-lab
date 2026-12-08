"""The data path into Relate (page 09): the run store built from the frames holds the graph the contracts describe, it
reads back through Arrow, and the training `HeteroData` never holds a test or holdout conversation."""
from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest

from lab.common.store import open_store
from lab.packs.next_action.contracts.graph import CONVERSATION, NODES, RELS, TURN
from lab.packs.next_action.graphdata.frames import read_graph
from lab.packs.next_action.graphdata.hetero import FIRMWARE_VERSIONS, NEVER_FEATURES, to_hetero
from lab.packs.next_action.graphdata.store import build_store, rel_rows
from lab.packs.next_action.sim.writer import generate, read_frames


@pytest.fixture(scope="module")
def built(tmp_path_factory) -> tuple[Path, Path]:
    root = tmp_path_factory.mktemp("next-action-store")
    generate(root / "frames", "small")
    build_store(root / "frames", root / "store")
    return root / "frames", root / "store"


@pytest.fixture(scope="module")
def graph(built):
    conn = open_store(built[1], read_only=True)
    try:
        return read_graph(conn)
    finally:
        conn.close()


def test_the_store_holds_every_node_and_relationship(built, graph):
    frames, _ = read_frames(built[0])
    for spec in NODES:
        assert graph.nodes[spec.label].height == frames[spec.frame].height, spec.label
    for spec in RELS:
        assert graph.rels[spec.type].height == len(rel_rows(frames, spec)), spec.type
    with pytest.raises(FileExistsError):
        build_store(built[0], built[1])


def test_read_back_keeps_values_and_types(built, graph):
    frames, _ = read_frames(built[0])
    conv = graph.nodes[CONVERSATION]
    assert conv["conversation_id"].to_list() == frames["conversations"]["conversation_id"].to_list()
    assert conv["quality"].dtype == pl.Float64 and conv["turns"].dtype == pl.Int64
    assert set(conv["split"]) == {"train", "test", "holdout"}


def test_the_training_graph_has_training_conversations_only(graph):
    conv = graph.nodes[CONVERSATION]
    train = conv.filter(pl.col("split") == "train")["conversation_id"].to_list()
    h = to_hetero(graph, train)
    assert h.keys[CONVERSATION] == sorted(train)
    held = set(conv.filter(pl.col("split") != "train")["conversation_id"])
    assert not held & set(h.keys[CONVERSATION])
    assert all(t.rsplit("-", 1)[0] in set(train) for t in h.keys[TURN])
    assert h.data[CONVERSATION].x.shape == (len(train), 1)  # nothing about the outcome
    for spec in RELS:
        ei = h.data[spec.start, spec.type, spec.end].edge_index
        if ei.numel():
            assert int(ei[0].max()) < h.data[spec.start].num_nodes and int(ei[1].max()) < h.data[spec.end].num_nodes
    assert "quality" in NEVER_FEATURES and "split" in NEVER_FEATURES


def test_the_tensors_are_the_cores_in_the_contracts_order(graph):
    from lab.gnn.graph import HeteroGraph

    h = to_hetero(graph)
    assert isinstance(h, HeteroGraph)
    node_types, edge_types = h.data.metadata()
    assert list(node_types) == [n.label for n in NODES]
    assert list(edge_types) == [(r.start, r.type, r.end) for r in RELS]


def test_node_features_hold_what_an_agent_could_see(graph):
    conv = graph.nodes[CONVERSATION]
    h = to_hetero(graph, conv.filter(pl.col("split") == "train")["conversation_id"].to_list())
    fw = h.data["Firmware"].x
    assert fw.shape == (graph.nodes["Firmware"].height, len(FIRMWARE_VERSIONS)) and float(fw.sum(dim=1).min()) == 1.0
    turn = h.data[TURN].x
    assert turn.shape[1] == 4 and float(turn[:, 3].min()) > 0  # reaction one-hot, then the step
    index = dict(zip(graph.nodes[TURN]["turn_id"], graph.nodes[TURN]["index"], strict=True))
    assert [round(float(v) * 12) for v in turn[:5, 3]] == [index[k] for k in h.keys[TURN][:5]]
