"""One map from one set of vectors (page 10, "Maps"): `map_points` returns the frozen artifact columns, spreads the
picture, keeps the span, ties every row to the tree; Node2Vec over a heterogeneous graph is seeded; and the core's map
and GNN code imports no pack and names no example."""
from __future__ import annotations

import ast
from pathlib import Path

import numpy as np
import polars as pl
import pytest
from scipy.spatial.distance import pdist

from lab.mapping.layout import MAP_SPAN
from lab.mapping.pipeline import POINTS_SCHEMA, TREE_SCHEMA, map_points
from lab.mapping.tree import CONDENSED, HEADLINE

REPO = Path(__file__).resolve().parents[2]
CORE = ("lab/mapping", "lab/gnn")
# What `test_import_direction.py` keeps out of the core (the packs, the model examples), and the map and GNN code's own
# layering: they never reach the contracts, the API or the round trip. `lab.adapters`, `lab.runs` and `lab.pipeline` are
# core since the fraud move; the map and GNN code needs none of them.
OUT_OF_BOUNDS = ("lab.packs", "examples", "lab.contracts", "lab.api", "lab.roundtrip")
EXAMPLE_WORDS = ("next_action", "next-action", "conversation", "fraud", "payment", "customer", "turn_id", "help desk",
                 "help-desk", "account_id", "planted")

ARGS = {"components": 5, "neighbors": 15, "min_dist": 0.1, "seed": 42, "min_cluster_size": 20, "min_samples": 5,
        "fine_min_cluster_size": 8, "xy_min_dist": 0.5, "xy_spread": 1.0, "spread_radius": 6.0}


@pytest.fixture(scope="module")
def blobs() -> tuple[list[str], np.ndarray]:
    """Three groups of 50 in 12 dimensions, each with an exact duplicate row per pair (rows that would stack)."""
    rng = np.random.default_rng(7)
    groups = [rng.normal(c, 0.4, (25, 12)) for c in (0.0, 4.0, 8.0)]
    vectors = np.vstack([np.repeat(g, 2, axis=0) for g in groups])
    return [f"row-{i:03d}" for i in range(len(vectors))], vectors


@pytest.fixture(scope="module")
def mapped(blobs):
    ids, vectors = blobs
    return map_points(ids, vectors, run_id="run-m", **ARGS)


def test_the_points_table_has_the_frozen_columns_and_ties_every_row_to_the_tree(mapped, blobs):
    points = mapped.points_frame()
    assert points.schema == pl.Schema(POINTS_SCHEMA)
    assert points["member_key"].to_list() == blobs[0]
    tree_keys = {n.key for n in mapped.tree.nodes}
    assert set(points["leaf_key"]) <= tree_keys and points["leaf_key"].null_count() == 0
    noise = points.filter(pl.col("cluster") == -1)
    assert noise["cluster_key"].null_count() == noise.height and (noise["prob"] == 0).all()
    clustered = points.filter(pl.col("cluster") >= 0)
    heads = mapped.tree.headline_keys()
    assert clustered["cluster_key"].to_list() == [heads[c] for c in clustered["cluster"]]


def test_the_tree_table_has_the_frozen_columns_and_each_member_once(mapped, blobs):
    tree = mapped.tree_frame()
    assert tree.schema == pl.Schema(TREE_SCHEMA)
    assert mapped.tree.route == CONDENSED and tree["level"].to_list()[0] == 0 and tree["parent_key"][0] is None
    members = tree["member_keys"].explode().drop_nulls()
    assert sorted(members.to_list()) == sorted(blobs[0]), "each member has exactly one HAS_MEMBER"
    assert set(tree["parent_key"].drop_nulls()) <= set(tree["cluster_key"])
    root = tree.row(0, named=True)
    assert root["size"] == len(blobs[0]) and root["headline"] is False and root["label"] is None
    heads = tree.filter(pl.col("headline"))
    assert heads.height == mapped.tree.level_counts()[HEADLINE] >= 3
    assert sorted(heads["label"]) == sorted(set(mapped.clusters.labels.tolist()) - {-1})
    assert root["name"] == "All" and heads["name"].to_list() == [f"Cluster {lab}" for lab in heads["label"]]
    assert tree["name"].null_count() == 0 and tree["name"].n_unique() == tree.height
    assert dict(zip(tree["cluster_key"], tree["name"], strict=True)) == mapped.tree.names()


def test_the_picture_is_spread_and_keeps_its_span(mapped):
    xy = mapped.xy
    span = float((xy.max(axis=0) - xy.min(axis=0)).max())
    assert span == pytest.approx(MAP_SPAN, abs=0.01)
    assert pdist(xy).min() >= ARGS["spread_radius"] * 0.99, "no two rows share a spot"
    assert np.allclose((xy.max(axis=0) + xy.min(axis=0)) / 2, 0.0, atol=0.01)


def test_the_clusters_come_from_the_many_dimensional_reduction(mapped, blobs):
    from lab.mapping.cluster import cluster

    again = cluster(mapped.reduced, min_cluster_size=ARGS["min_cluster_size"], min_samples=ARGS["min_samples"])
    assert np.array_equal(again.labels, mapped.clusters.labels) and mapped.reduced.shape == (len(blobs[0]), 5)


def test_the_map_is_deterministic(mapped, blobs):
    ids, vectors = blobs
    again = map_points(ids, vectors, run_id="run-m", **ARGS)
    assert again.points_frame().equals(mapped.points_frame()) and again.tree_frame().equals(mapped.tree_frame())


def test_map_points_refuses_repeated_ids_and_a_count_mismatch(blobs):
    ids, vectors = blobs
    with pytest.raises(ValueError, match="unique"):
        map_points([ids[0]] * len(ids), vectors, run_id="r", **ARGS)
    with pytest.raises(ValueError, match="ids for"):
        map_points(ids[:-1], vectors, run_id="r", **ARGS)


def test_node2vec_over_a_heterogeneous_graph_is_seeded_and_reads_only_edges():
    from lab.gnn.graph import to_hetero
    from lab.mapping.embed import homogeneous_edges, node_embeddings

    nodes = {"A": pl.DataFrame({"id": ["a1", "a2", "a3"], "noise": [1.0, 2.0, 3.0]}),
             "B": pl.DataFrame({"id": ["b1", "b2"]})}
    rels = {("A", "LINKS", "B"): pl.DataFrame({"start": ["a1", "a2", "a3"], "end": ["b1", "b1", "b2"]})}
    graph = to_hetero(nodes, rels, key_of={"A": "id", "B": "id"})
    edges, offset, total = homogeneous_edges(graph)
    assert offset == {"A": 0, "B": 3} and total == 5 and edges.shape == (2, 6)
    assert {(int(a), int(b)) for a, b in edges.t()} >= {(0, 3), (3, 0), (2, 4), (4, 2)}
    one = node_embeddings(graph, 4, seed=3, epochs=1)
    assert one["A"].shape == (3, 4) and one["B"].shape == (2, 4)
    assert all(np.array_equal(one[k], node_embeddings(graph, 4, seed=3, epochs=1)[k]) for k in one)
    other = to_hetero({**nodes, "A": nodes["A"].with_columns(pl.col("noise") * 100)}, rels, key_of={"A": "id", "B": "id"})
    assert np.array_equal(node_embeddings(other, 4, seed=3, epochs=1)["A"], one["A"]), "a property never reaches it"


# ---- the boundary -----------------------------------------------------------------------------------------------------
def core_modules() -> list[Path]:
    found = sorted(p for folder in CORE for p in (REPO / folder).glob("*.py"))
    assert len(found) >= 10, f"expected the map and GNN modules under {CORE}, found {len(found)}"
    return found


@pytest.mark.parametrize("path", core_modules(), ids=lambda p: p.relative_to(REPO).as_posix())
def test_the_core_map_and_gnn_code_imports_no_pack_and_names_no_example(path):
    source = path.read_text(encoding="utf-8")
    imported = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path.name}: a relative import"
            imported += [node.module or "", *(f"{node.module}.{a.name}" for a in node.names)]
    crossing = [m for m in imported if any(m == b or m.startswith(b + ".") for b in OUT_OF_BOUNDS)]
    assert not crossing, f"{path.name} imports {crossing}"
    words = [w for w in EXAMPLE_WORDS if w in source.lower()]
    assert not words, f"{path.name} names an example: {words}"
