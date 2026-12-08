"""The cluster tree (page 10, "Maps"): HDBSCAN's headline clusters with a root above them and finer clusters below.

`build_tree(keys, clusters, run_id=..., min_cluster_size=..., fine_min_cluster_size=..., min_samples=..., points=...)`
reads the same HDBSCAN fit that gave the headline labels (`Clusters.model`) and condenses its single-linkage tree again
at a finer minimum, `fine = max(2, min(fine_min_cluster_size, min_cluster_size, rows))`, with scikit-learn's
`_condense_tree`. A condensed row with `cluster_size` above 1 gives a node's parent; a row of size 1 gives a point's home,
the node it falls out of. A node's full membership is its own points and its children's. Three tiers are kept, so a
hierarchical layout shows a tree, not a long chain:

| Level | Nodes | Parent |
|---|---|---|
| 0 | the root: every row | none |
| 1 | the headline clusters: the node whose full membership is a headline label's rows | the root |
| 2 | the leaves of the finer tree (nodes with no cluster children) | the nearest headline ancestor, else the root |

A headline node that is itself a leaf has no level-2 child. Each row attaches to the deepest kept node that holds it: a
level-2 leaf, else its headline cluster, else the root. So headline noise (label -1, no headline key) still attaches to a
level-2 leaf when one holds it. A node's key is `node_key`: sha1(run_id | lowest member key of its full membership |
size), unique within a nested family (the run id and lowest member alone give a parent and its child the same key). Lambda
values are never kept: they can be infinite.

`node_names` gives every kept node a short name: the root `All`; a headline cluster `Cluster N`, N its label; a level-2
node under headline N `Cluster N.k`; a level-2 node directly under the root (its rows are all headline noise)
`Noise cluster k`. k counts from 1 among siblings, the largest first, then by lowest row. A key is no part of the
order: it carries the run id, and the same map must give the same names in every run.

`_condense_tree` and `_single_linkage_tree_` are scikit-learn internals (decision 74 pins scikit-learn 1.9 for them), and a
test fails loudly if either goes or changes its row fields. When either is missing at run time, or a headline label is
no exact node of the finer tree, the tiers come from two public fits instead (headline at `min_cluster_size`, finer at
`fine`, same `min_samples`; their clusters are nested or disjoint, and a finer cluster that is neither is left out), and
the log says so. Fewer than 2 rows, or fewer than `min_cluster_size`: the root only.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from lab.common.ids import sha1_hex
from lab.common.log import get_logger

if TYPE_CHECKING:
    import numpy as np

    from lab.mapping.cluster import Clusters

log = get_logger("mapping.tree")

ROOT, HEADLINE, FINER = 0, 1, 2  # the levels
CONDENSED_FIELDS = ("parent", "child", "value", "cluster_size")  # a row of `_condense_tree`'s output
LINKAGE_FIELDS = ("left_node", "right_node", "value", "cluster_size")  # a row of `HDBSCAN._single_linkage_tree_`
CONDENSED, TWO_FITS, ROOT_ONLY, EMPTY = "condensed tree", "two fits", "root only", "empty"  # how a tree was built
ROOT_NAME, HEADLINE_NAME, NOISE_NAME = "All", "Cluster", "Noise cluster"  # the stems of `node_names`


@dataclass(frozen=True)
class TreeNode:
    key: str
    parent_key: str | None
    level: int  # ROOT, HEADLINE or FINER
    label: int | None  # the headline label on level 1, else None
    members: tuple[int, ...]  # row positions of the full membership, ascending
    own: tuple[int, ...]  # row positions attached to this node directly (it is the deepest kept node holding them)

    @property
    def headline(self) -> bool:
        return self.level == HEADLINE

    @property
    def size(self) -> int:
        return len(self.members)


@dataclass
class MapTree:
    nodes: list[TreeNode]  # the root, the headline nodes by label, then the level-2 nodes grouped by parent
    leaf: list[str]  # per row: the key of the node it attaches to
    route: str  # CONDENSED, TWO_FITS, ROOT_ONLY or EMPTY
    fine_min_cluster_size: int
    fine: dict[str, int] = field(default_factory=dict)  # the finer tree as scikit-learn condensed it: nodes, depth, leaves

    def level_counts(self) -> dict[int, int]:
        out = {ROOT: 0, HEADLINE: 0, FINER: 0}
        for n in self.nodes:
            out[n.level] += 1
        return out

    @property
    def depth(self) -> int:
        """The deepest level kept: 0, 1 or 2 (-1 for an empty tree)."""
        return max((n.level for n in self.nodes), default=-1)

    def headline_keys(self) -> dict[int, str]:
        """headline label -> its node key."""
        return {n.label: n.key for n in self.nodes if n.level == HEADLINE}

    def names(self) -> dict[str, str]:
        """node key -> its short name (`node_names`)."""
        return node_names(self.nodes)


def node_names(nodes: Sequence[TreeNode]) -> dict[str, str]:
    """node key -> a short name: `All` for the root, `Cluster N` for headline label N, `Cluster N.k` for the k-th
    level-2 node under it, `Noise cluster k` for the k-th level-2 node directly under the root. Siblings count from 1,
    the largest first, then by lowest row (`members`), so the same map gives the same names in every run. The key
    comes last and only orders nodes with the same rows: it carries the run id."""
    by_key = {n.key: n for n in nodes}
    names: dict[str, str] = {}
    finer: dict[str | None, list[TreeNode]] = {}
    for n in nodes:
        if n.level == ROOT:
            names[n.key] = ROOT_NAME
        elif n.level == HEADLINE:
            names[n.key] = f"{HEADLINE_NAME} {n.label}"
        else:
            finer.setdefault(n.parent_key, []).append(n)
    for parent, siblings in finer.items():
        up = by_key.get(parent) if parent is not None else None
        stem = f"{HEADLINE_NAME} {up.label}." if up is not None and up.level == HEADLINE else f"{NOISE_NAME} "
        for k, n in enumerate(sorted(siblings, key=lambda s: (-s.size, s.members, s.key)), start=1):
            names[n.key] = f"{stem}{k}"
    return names


class _NoCondensedTree(Exception):
    """The finer tree cannot be read from the fit; the two public fits stand in."""


def node_key(run_id: str, member_keys: Sequence[str]) -> str:
    """sha1(run_id | lowest member key | size): the key of a tree node from its full membership."""
    if not member_keys:
        raise ValueError("a tree node needs at least one member")
    return sha1_hex(f"{run_id}|{min(member_keys)}|{len(member_keys)}")


def fine_size(fine_min_cluster_size: int, min_cluster_size: int, rows: int) -> int:
    """The finer tree's minimum cluster size: never above the headline's or the rows, never below 2."""
    return max(2, min(fine_min_cluster_size, min_cluster_size, rows))


def build_tree(keys: Sequence[str], clusters: Clusters, *, run_id: str, min_cluster_size: int,
               fine_min_cluster_size: int, min_samples: int, points: np.ndarray | None = None) -> MapTree:
    """The three-tier tree over `keys` (one per row, in the rows' order). `points` is what HDBSCAN clustered; only the
    two-fits route reads it."""
    import numpy as np

    n = len(keys)
    fine = fine_size(fine_min_cluster_size, max(2, min(min_cluster_size, n)), n)
    if n == 0:
        return MapTree(nodes=[], leaf=[], route=EMPTY, fine_min_cluster_size=fine)
    labels = np.asarray(clusters.labels)
    if n < 2 or n < min_cluster_size:
        return _assemble(keys, labels, run_id, {}, [], [None] * n, ROOT_ONLY, fine, {})
    headline = {int(lab): frozenset(np.flatnonzero(labels == lab).tolist())
                for lab in sorted(set(labels.tolist()) - {-1})}
    try:
        finer, attach, stats = _from_condensed(clusters.model, n, fine, headline)
        route = CONDENSED
    except _NoCondensedTree as e:
        log.warning("cluster tree: %s; building the tiers from two public fits instead", e)
        finer, attach, stats = _from_two_fits(points, n, fine, min_samples, headline)
        route = TWO_FITS
    return _assemble(keys, labels, run_id, headline, finer, attach, route, fine, stats)


def _from_condensed(model: Any, n: int, fine: int, headline: dict[int, frozenset[int]]
                    ) -> tuple[list[tuple[int | None, frozenset[int]]], list[int | None], dict[str, int]]:
    """(level-2 nodes as (headline label or None, members), per row the level-2 node it falls in or None, the finer
    tree's size) from the fit's single-linkage tree condensed at `fine`."""
    if model is None:
        raise _NoCondensedTree("there was no HDBSCAN fit to read")
    try:
        from sklearn.cluster._hdbscan._tree import _condense_tree
    except ImportError as e:
        raise _NoCondensedTree(f"scikit-learn has no _condense_tree ({e})") from e
    linkage = getattr(model, "_single_linkage_tree_", None)
    if linkage is None:
        raise _NoCondensedTree("the fitted HDBSCAN has no _single_linkage_tree_")
    if not set(LINKAGE_FIELDS) <= set(linkage.dtype.names or ()):
        raise _NoCondensedTree(f"_single_linkage_tree_ rows are {linkage.dtype.names}, not {LINKAGE_FIELDS}")
    if len(linkage) != n - 1:
        raise _NoCondensedTree(f"the single-linkage tree has {len(linkage)} merges for {n} rows")
    condensed = _condense_tree(linkage, fine)
    if not set(CONDENSED_FIELDS) <= set(condensed.dtype.names or ()):
        raise _NoCondensedTree(f"_condense_tree rows are {condensed.dtype.names}, not {CONDENSED_FIELDS}")

    parent_of: dict[int, int] = {}
    home: dict[int, int] = {}
    for p, c, size in zip(condensed["parent"].tolist(), condensed["child"].tolist(),
                          condensed["cluster_size"].tolist(), strict=True):
        if size > 1:
            parent_of[c] = p
        else:
            home[c] = p
    root = n  # scikit-learn numbers the points 0..n-1 and the root n
    kids: dict[int, list[int]] = {}
    for c, p in parent_of.items():
        kids.setdefault(p, []).append(c)
    order = [root]  # breadth first from the root, so every child comes after its parent
    for node in order:
        order.extend(sorted(kids.get(node, ())))
    own: dict[int, list[int]] = {}
    for point, node in home.items():
        own.setdefault(node, []).append(point)
    members: dict[int, frozenset[int]] = {}
    for node in reversed(order):
        found = set(own.get(node, ()))
        for k in kids.get(node, ()):
            found |= members[k]
        members[node] = frozenset(found)
    depth = {root: 0}
    for node in order[1:]:
        depth[node] = depth[parent_of[node]] + 1
    leaves = [node for node in order if not kids.get(node)]
    stats = {"nodes": len(order), "depth": max(depth.values()), "leaves": len(leaves)}

    by_members = {m: node for node, m in members.items()}
    head_node: dict[int, int] = {}
    for lab, rows in headline.items():
        node = by_members.get(rows)
        if node is None:
            raise _NoCondensedTree(f"headline cluster {lab} ({len(rows)} rows) is no node of the tree condensed at {fine}")
        head_node[node] = lab
    finer: list[tuple[int | None, frozenset[int]]] = []
    index: dict[int, int] = {}
    for leaf in leaves:
        if leaf == root or leaf in head_node:
            continue
        up = parent_of[leaf]
        while up != root and up not in head_node:
            up = parent_of[up]
        index[leaf] = len(finer)
        finer.append((head_node.get(up), members[leaf]))
    attach = [index.get(home[i]) if i in home else None for i in range(n)]
    return finer, attach, stats


def _from_two_fits(points: np.ndarray | None, n: int, fine: int, min_samples: int, headline: dict[int, frozenset[int]]
                   ) -> tuple[list[tuple[int | None, frozenset[int]]], list[int | None], dict[str, int]]:
    """The finer tier from a second public HDBSCAN fit at `fine`: each finer cluster under the headline cluster that
    holds it, under the root when it meets none, left out when it is a headline cluster or straddles one."""
    import numpy as np
    from sklearn.cluster import HDBSCAN

    if points is None:
        log.warning("cluster tree: no points for the finer fit; the tree keeps the root and the headline clusters")
        return [], [None] * n, {}
    labels = HDBSCAN(min_cluster_size=fine, min_samples=max(1, min(min_samples, n - 1)), allow_single_cluster=False,
                     copy=True).fit_predict(points)
    heads = set(headline.values())
    finer: list[tuple[int | None, frozenset[int]]] = []
    index: dict[int, int] = {}
    for lab in sorted(set(labels.tolist()) - {-1}):
        rows = frozenset(np.flatnonzero(labels == lab).tolist())
        if rows in heads:
            continue
        holders = [h for h, hr in headline.items() if rows <= hr]
        if not holders and any(rows & hr for hr in heads):
            log.warning("cluster tree: finer cluster %d (%d rows) straddles a headline cluster; left out", lab, len(rows))
            continue
        index[lab] = len(finer)
        finer.append((holders[0] if holders else None, rows))
    attach = [index.get(int(labels[i])) for i in range(n)]
    return finer, attach, {"clusters": len(set(labels.tolist()) - {-1})}


def _assemble(keys: Sequence[str], labels: np.ndarray, run_id: str, headline: dict[int, frozenset[int]],
              finer: list[tuple[int | None, frozenset[int]]], attach: list[int | None], route: str, fine: int,
              stats: dict[str, int]) -> MapTree:
    """The kept nodes with their keys, parents and directly attached rows."""
    n = len(keys)
    head_labels = sorted(headline)
    head_pos = {lab: 1 + j for j, lab in enumerate(head_labels)}
    order = sorted(range(len(finer)), key=lambda i: (head_pos.get(finer[i][0], 0), min(keys[r] for r in finer[i][1])))
    finer_pos = {i: 1 + len(head_labels) + j for j, i in enumerate(order)}
    tiers: list[tuple[int, int | None, int | None, frozenset[int] | range]] = [(ROOT, None, None, range(n))]
    tiers += [(HEADLINE, lab, 0, headline[lab]) for lab in head_labels]
    tiers += [(FINER, None, head_pos.get(finer[i][0], 0), finer[i][1]) for i in order]
    own: list[list[int]] = [[] for _ in tiers]
    at: list[int] = []
    for row in range(n):
        if attach[row] is not None:
            pos = finer_pos[attach[row]]
        elif int(labels[row]) in head_pos:
            pos = head_pos[int(labels[row])]
        else:
            pos = 0
        own[pos].append(row)
        at.append(pos)
    node_keys = [node_key(run_id, [keys[r] for r in rows]) for _, _, _, rows in tiers]
    if len(set(node_keys)) != len(node_keys):
        raise RuntimeError("two cluster tree nodes have the same key: their memberships are not nested")
    nodes = [TreeNode(key=node_keys[i], parent_key=None if parent is None else node_keys[parent], level=level,
                      label=label, members=tuple(sorted(rows)), own=tuple(own[i]))
             for i, (level, label, parent, rows) in enumerate(tiers)]
    return MapTree(nodes=nodes, leaf=[node_keys[p] for p in at], route=route, fine_min_cluster_size=fine, fine=stats)
