"""The cluster tree (page 10, "Maps"): the scikit-learn internals it reads are where it expects them, the three tiers hold
their rules on nested data, every row attaches once to the deepest kept node, keys never collide, every node has a short
name, the edge cases give a root only, and the two-fits route stands in when the internals are missing."""
from __future__ import annotations

import logging
from types import SimpleNamespace

import numpy as np
import pytest

from lab.common.ids import group_key
from lab.mapping.cluster import Clusters, cluster
from lab.mapping.tree import (
    CONDENSED,
    CONDENSED_FIELDS,
    EMPTY,
    FINER,
    HEADLINE,
    LINKAGE_FIELDS,
    ROOT,
    ROOT_ONLY,
    TWO_FITS,
    MapTree,
    TreeNode,
    build_tree,
    fine_size,
    node_key,
    node_names,
)

MIN_CLUSTER, MIN_SAMPLES, FINE = 30, 5, 5


def nested(seed: int = 0) -> tuple[np.ndarray, list[str]]:
    """Three far groups of 50 rows, each two near halves of 25 (headline clusters at 30, finer leaves at 5), and a
    stray blob of 8 (noise at 30, a finer leaf at 5)."""
    rng = np.random.default_rng(seed)
    centres = [(0, 0), (0, 4), (30, 0), (30, 4), (60, 0), (60, 4)]
    points = np.vstack([rng.normal(c, 0.3, (25, 2)) for c in centres] + [rng.normal((90, 40), 0.2, (8, 2))])
    return points, [f"m-{i:03d}" for i in range(len(points))]


def tree_of(points, keys, run_id="run-a") -> tuple[MapTree, Clusters]:
    found = cluster(points, min_cluster_size=MIN_CLUSTER, min_samples=MIN_SAMPLES)
    return build_tree(keys, found, run_id=run_id, min_cluster_size=MIN_CLUSTER, fine_min_cluster_size=FINE,
                      min_samples=MIN_SAMPLES, points=points), found


def check_invariants(tree: MapTree, found: Clusters, keys: list[str], run_id: str = "run-a") -> None:
    """What every tree holds, whatever route built it."""
    n = len(keys)
    by_key = {node.key: node for node in tree.nodes}
    assert len(by_key) == len(tree.nodes), "keys are unique"
    root = tree.nodes[0]
    assert root.level == ROOT and root.parent_key is None and root.members == tuple(range(n))
    owned = sorted(r for node in tree.nodes for r in node.own)
    assert owned == list(range(n)), "each row has exactly one HAS_MEMBER"
    kids: dict[str, list] = {}
    for node in tree.nodes[1:]:
        parent = by_key[node.parent_key]
        assert node.level in (HEADLINE, FINER)
        assert parent.level in ((ROOT,) if node.level == HEADLINE else (ROOT, HEADLINE))
        assert set(node.members) < set(parent.members), "a child holds fewer rows than its parent"
        kids.setdefault(parent.key, []).append(node)
    for node in tree.nodes:
        below = set(node.own).union(*(set(k.members) for k in kids.get(node.key, [])))
        assert below == set(node.members), "a node's rows are its own and its children's"
        assert node.key == node_key(run_id, [keys[r] for r in node.members])
        assert node.headline == (node.level == HEADLINE) and (node.label is None) == (node.level != HEADLINE)
    labels = np.asarray(found.labels)
    for node in tree.nodes:
        if node.level == HEADLINE:
            assert set(node.members) == set(np.flatnonzero(labels == node.label).tolist())
    assert sorted(n.label for n in tree.nodes if n.level == HEADLINE) == sorted(set(labels.tolist()) - {-1})
    for row, key in enumerate(tree.leaf):
        holder = by_key[key]
        assert row in holder.own
        deeper = [k for k in kids.get(key, []) if row in k.members]
        assert not deeper, "a row attaches to the deepest kept node that holds it"


# ---- the guard ------------------------------------------------------------------------------------------------------
def test_the_scikit_learn_internals_the_tree_reads_are_there_with_their_row_fields():
    """Fails loudly when scikit-learn moves `_condense_tree` or `_single_linkage_tree_`, or changes their rows: the tree
    would then run on its two-fits route, which this test does not accept as normal."""
    from sklearn.cluster import HDBSCAN

    try:
        from sklearn.cluster._hdbscan._tree import _condense_tree
    except ImportError as e:  # pragma: no cover - the point of the guard
        pytest.fail(f"sklearn.cluster._hdbscan._tree._condense_tree is gone ({e}); lab/mapping/tree.py reads it")
    points, _ = nested()
    model = HDBSCAN(min_cluster_size=MIN_CLUSTER, min_samples=MIN_SAMPLES, copy=True).fit(points)
    linkage = getattr(model, "_single_linkage_tree_", None)
    assert linkage is not None, "HDBSCAN no longer keeps _single_linkage_tree_; lab/mapping/tree.py reads it"
    assert linkage.dtype.names == LINKAGE_FIELDS and len(linkage) == len(points) - 1
    condensed = _condense_tree(linkage, FINE)
    assert condensed.dtype.names == CONDENSED_FIELDS
    assert int(condensed["parent"].min()) == len(points), "the root is numbered after the points"


# ---- the tiers --------------------------------------------------------------------------------------------------------
def test_nested_data_gives_root_headline_and_finer_tiers():
    points, keys = nested()
    tree, found = tree_of(points, keys)
    assert tree.route == CONDENSED and tree.depth == 2
    check_invariants(tree, found, keys)
    counts = tree.level_counts()
    assert counts[ROOT] == 1 and counts[HEADLINE] == 3 and counts[FINER] >= 7
    heads = [n for n in tree.nodes if n.level == HEADLINE]
    for head in heads:
        assert head.size == 50
        assert sum(1 for n in tree.nodes if n.parent_key == head.key) >= 2, "each headline cluster splits below"
    assert tree.fine["nodes"] > counts[ROOT] + counts[HEADLINE] and tree.fine["depth"] >= 2


def test_headline_noise_attaches_to_a_finer_leaf_under_the_root():
    points, keys = nested()
    tree, found = tree_of(points, keys)
    stray = set(range(150, 158))
    assert all(found.labels[r] == -1 for r in stray), "the stray blob is headline noise"
    leaf = next(n for n in tree.nodes if set(n.members) == stray)
    assert leaf.level == FINER and leaf.parent_key == tree.nodes[0].key and set(leaf.own) == stray
    assert {tree.leaf[r] for r in stray} == {leaf.key}


def test_a_headline_node_that_is_a_leaf_has_no_finer_child():
    """Two tight blobs of 40 with nothing inside to split at the finer size: each headline cluster is its own leaf."""
    rng = np.random.default_rng(5)
    points = np.vstack([rng.normal((0, 0), 0.05, (40, 2)), rng.normal((50, 0), 0.05, (40, 2))])
    keys = [f"k{i:02d}" for i in range(80)]
    found = cluster(points, min_cluster_size=30, min_samples=5)
    tree = build_tree(keys, found, run_id="r", min_cluster_size=30, fine_min_cluster_size=30, min_samples=5,
                      points=points)
    check_invariants(tree, found, keys, "r")
    assert tree.level_counts() == {ROOT: 1, HEADLINE: 2, FINER: 0}
    assert all(set(n.own) == set(n.members) for n in tree.nodes if n.level == HEADLINE)


def test_the_tree_is_deterministic_and_names_its_run():
    points, keys = nested()
    a, _ = tree_of(points, keys)
    b, _ = tree_of(points, keys)
    c, _ = tree_of(points, keys, run_id="run-b")
    assert a == b
    assert [n.members for n in a.nodes] == [n.members for n in c.nodes]
    assert not {n.key for n in a.nodes} & {n.key for n in c.nodes}


def test_the_key_tells_a_parent_from_its_child_where_the_old_one_did_not():
    parent, child = ["a", "b", "c", "d"], ["a", "b"]
    assert group_key("r", parent) == group_key("r", child)  # sha1(run | lowest member): the collision
    assert node_key("r", parent) != node_key("r", child)
    assert node_key("r", ["b", "a"]) == node_key("r", ["a", "b"])
    with pytest.raises(ValueError):
        node_key("r", [])


def test_no_lambda_value_is_kept():
    """Lambda values can be infinite (duplicate rows sit at distance 0), so neither a node nor the tree carries one."""
    tree, _ = tree_of(*nested())
    fields = set(MapTree.__dataclass_fields__) | set(type(tree.nodes[0]).__dataclass_fields__)
    assert not {"value", "lambda_val", "lambda", "stability"} & fields


# ---- the names --------------------------------------------------------------------------------------------------------
def test_every_node_has_a_short_name_by_its_place_in_the_tree():
    """The root `All`; a headline cluster `Cluster N`; a finer one under headline N `Cluster N.k`, the largest first;
    the stray blob, a finer leaf of headline noise directly under the root, `Noise cluster 1`."""
    points, keys = nested()
    tree, _ = tree_of(points, keys)
    names = tree.names()
    assert set(names) == {n.key for n in tree.nodes} and len(set(names.values())) == len(names), "one name each, unique"
    root = tree.nodes[0]
    assert names[root.key] == "All"
    for head in (n for n in tree.nodes if n.level == HEADLINE):
        assert names[head.key] == f"Cluster {head.label}"
        kids = sorted((n for n in tree.nodes if n.parent_key == head.key), key=lambda n: (-n.size, n.key))
        assert [names[k.key] for k in kids] == [f"Cluster {head.label}.{i}" for i in range(1, len(kids) + 1)]
        assert [k.size for k in kids] == sorted((k.size for k in kids), reverse=True)
    stray = next(n for n in tree.nodes if set(n.members) == set(range(150, 158)))
    assert names[stray.key] == "Noise cluster 1"
    assert tree.names() == names and tree_of(points, keys)[0].names() == names, "the same tree, the same names"


def test_siblings_count_from_one_the_largest_first_then_by_lowest_row():
    def node(key, parent, level, label, rows):
        return TreeNode(key=key, parent_key=parent, level=level, label=label, members=tuple(rows), own=())

    nodes = [node("r", None, ROOT, None, range(23)), node("h7", "r", HEADLINE, 7, range(12)),
             node("h2", "r", HEADLINE, 2, range(12, 16)),
             node("fa", "h7", FINER, None, (3, 4, 5)), node("fb", "h7", FINER, None, (0, 1, 2)),
             node("fz", "h7", FINER, None, range(6, 11)),
             node("n1", "r", FINER, None, (18, 19)), node("n2", "r", FINER, None, (16, 17)),
             node("n9", "r", FINER, None, (20, 21, 22))]
    assert node_names(nodes) == {
        "r": "All", "h7": "Cluster 7", "h2": "Cluster 2",
        "fz": "Cluster 7.1", "fb": "Cluster 7.2", "fa": "Cluster 7.3",  # 5 first; then the two of 3 by lowest row
        "n9": "Noise cluster 1", "n2": "Noise cluster 2", "n1": "Noise cluster 3",  # under the root: headline noise
    }
    assert node_names([]) == {} and node_names(nodes[:1]) == {"r": "All"}


def test_the_run_never_decides_a_name():
    """A node's key carries the run id. Siblings of the same size must keep their names from one run to the next, so
    the key is no part of the order."""
    points, keys = nested()
    named = []
    for run_id in ("run-a", "run-b", "run-c", "run-d", "run-e", "run-f", "run-g", "run-h"):
        tree, _ = tree_of(points, keys, run_id)
        names = tree.names()
        named.append({node.members: names[node.key] for node in tree.nodes})
    assert all(n == named[0] for n in named[1:])
    tree, _ = tree_of(points, keys)
    by_parent: dict[str | None, list[int]] = {}
    for node in tree.nodes:
        by_parent.setdefault(node.parent_key, []).append(node.size)
    assert any(len(sizes) != len(set(sizes)) for sizes in by_parent.values()), "the data has siblings of one size"


# ---- edge cases -------------------------------------------------------------------------------------------------------
def test_no_rows_give_an_empty_tree_and_one_row_a_root():
    empty = build_tree([], Clusters(np.array([], dtype=int), np.array([])), run_id="r", min_cluster_size=30,
                       fine_min_cluster_size=10, min_samples=5)
    assert empty.route == EMPTY and empty.nodes == [] and empty.leaf == []
    one = build_tree(["x"], cluster(np.zeros((1, 2)), min_cluster_size=30, min_samples=5), run_id="r",
                     min_cluster_size=30, fine_min_cluster_size=10, min_samples=5)
    assert one.route == ROOT_ONLY and len(one.nodes) == 1 and one.leaf == [one.nodes[0].key]


def test_fewer_rows_than_the_headline_minimum_give_the_root_only():
    rng = np.random.default_rng(1)
    points = np.vstack([rng.normal((0, 0), 0.1, (10, 2)), rng.normal((9, 9), 0.1, (10, 2))])
    keys = [f"k{i}" for i in range(20)]
    found = cluster(points, min_cluster_size=30, min_samples=5)
    assert (found.labels == -1).all()
    tree = build_tree(keys, found, run_id="r", min_cluster_size=30, fine_min_cluster_size=5, min_samples=5,
                      points=points)
    assert tree.route == ROOT_ONLY and len(tree.nodes) == 1 and tree.nodes[0].own == tuple(range(20))
    check_invariants(tree, found, keys, "r")


def test_the_finer_minimum_never_exceeds_the_headline_or_the_rows():
    assert fine_size(10, 30, 700) == 10 and fine_size(50, 30, 700) == 30 and fine_size(10, 30, 6) == 6
    assert fine_size(1, 30, 700) == 2 and fine_size(10, 30, 1) == 2


# ---- the two-fits route -----------------------------------------------------------------------------------------------
def test_without_the_single_linkage_tree_two_public_fits_build_the_tiers(caplog):
    points, keys = nested()
    found = cluster(points, min_cluster_size=MIN_CLUSTER, min_samples=MIN_SAMPLES)
    bare = Clusters(found.labels, found.probabilities, model=SimpleNamespace())  # a fit without the internal
    with caplog.at_level(logging.WARNING, logger="lab"):
        tree = build_tree(keys, bare, run_id="run-a", min_cluster_size=MIN_CLUSTER, fine_min_cluster_size=FINE,
                          min_samples=MIN_SAMPLES, points=points)
    assert tree.route == TWO_FITS and "two public fits" in caplog.text and "_single_linkage_tree_" in caplog.text
    check_invariants(tree, found, keys)
    assert tree.level_counts()[HEADLINE] == 3 and tree.level_counts()[FINER] >= 1


def test_without_condense_tree_two_public_fits_build_the_tiers(monkeypatch, caplog):
    import sklearn.cluster._hdbscan._tree as internals

    monkeypatch.delattr(internals, "_condense_tree")
    points, keys = nested()
    with caplog.at_level(logging.WARNING, logger="lab"):
        tree, found = tree_of(points, keys)
    assert tree.route == TWO_FITS and "_condense_tree" in caplog.text
    check_invariants(tree, found, keys)


def test_a_headline_cluster_that_is_no_tree_node_falls_back_and_says_so(caplog):
    points, keys = nested()
    found = cluster(points, min_cluster_size=MIN_CLUSTER, min_samples=MIN_SAMPLES)
    labels = found.labels.copy()
    moved = int(np.flatnonzero(labels == labels[0])[0])
    labels[moved] = next(lab for lab in set(labels.tolist()) - {-1, int(labels[0])})
    odd = Clusters(labels, found.probabilities, model=found.model)
    with caplog.at_level(logging.WARNING, logger="lab"):
        tree = build_tree(keys, odd, run_id="run-a", min_cluster_size=MIN_CLUSTER, fine_min_cluster_size=FINE,
                          min_samples=MIN_SAMPLES, points=points)
    assert tree.route == TWO_FITS and "is no node of the tree" in caplog.text
    check_invariants(tree, odd, keys)
