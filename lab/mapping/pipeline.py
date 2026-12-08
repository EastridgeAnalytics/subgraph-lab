"""One map from one set of vectors (page 10, "Maps").

`map_points(ids, vectors, run_id=..., ...)` does, in order: a UMAP to `components` dimensions that HDBSCAN clusters; a
separate UMAP to 2 for the picture, with its own `xy_min_dist` and `xy_spread`; one HDBSCAN fit; the 2-D output scaled
to `span` and fanned out so no two rows sit within `spread_radius` (then scaled to `span` again, when anything moved);
and the cluster tree from the same fit. The clusters come from the many-dimensional reduction, never from the picture.

The `MapResult` holds the ids, both reductions, the final 2-D positions, the headline labels and probabilities, and the
tree. `points_frame()` and `tree_frame()` are its two tables, the generic columns of `map_points.parquet` and
`map_tree.parquet`; an example adds its own summary columns to the tree table before writing it.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

import polars as pl

from lab.mapping.layout import MAP_SPAN

if TYPE_CHECKING:
    import numpy as np

    from lab.mapping.cluster import Clusters
    from lab.mapping.tree import MapTree

POINTS_FILE = "map_points.parquet"
TREE_FILE = "map_tree.parquet"
POINTS_SCHEMA = {"member_key": pl.String, "x": pl.Float64, "y": pl.Float64, "cluster": pl.Int64,
                 "cluster_key": pl.String, "leaf_key": pl.String, "prob": pl.Float64}
TREE_SCHEMA = {"cluster_key": pl.String, "parent_key": pl.String, "level": pl.Int64, "headline": pl.Boolean,
               "label": pl.Int64, "name": pl.String, "size": pl.Int64, "x": pl.Float64, "y": pl.Float64,
               "member_keys": pl.List(pl.String)}


@dataclass
class MapResult:
    ids: list[str]
    reduced: np.ndarray  # [rows, components]: what HDBSCAN clustered
    xy_raw: np.ndarray  # [rows, 2]: UMAP's own 2-D output
    xy: np.ndarray  # [rows, 2]: scaled to the span and spread
    clusters: Clusters  # the headline labels (-1 noise) and probabilities
    tree: MapTree

    def cluster_keys(self) -> list[str | None]:
        """Per row, its headline cluster's tree key, or None for headline noise."""
        heads = self.tree.headline_keys()
        return [heads.get(int(lab)) for lab in self.clusters.labels]

    def points_frame(self) -> pl.DataFrame:
        """One row per mapped row: `member_key`, `x`, `y`, `cluster`, `cluster_key`, `leaf_key`, `prob`."""
        return pl.DataFrame({
            "member_key": self.ids, "x": [float(v) for v in self.xy[:, 0]] if len(self.ids) else [],
            "y": [float(v) for v in self.xy[:, 1]] if len(self.ids) else [],
            "cluster": [int(v) for v in self.clusters.labels], "cluster_key": self.cluster_keys(),
            "leaf_key": list(self.tree.leaf), "prob": [float(v) for v in self.clusters.probabilities],
        }, schema=POINTS_SCHEMA)

    def tree_frame(self) -> pl.DataFrame:
        """One row per kept tree node: `cluster_key`, `parent_key`, `level`, `headline`, `label`, `name` (`All`,
        `Cluster 3`, `Cluster 3.2`, `Noise cluster 1`: `tree.node_names`), `size` (the full membership), `x` and `y`
        (its centroid), `member_keys` (the rows attached to it directly, sorted)."""
        rows = []
        names = self.tree.names()
        for node in self.tree.nodes:
            pick = list(node.members)
            rows.append({
                "cluster_key": node.key, "parent_key": node.parent_key, "level": node.level, "headline": node.headline,
                "label": node.label, "name": names[node.key], "size": node.size, "x": float(self.xy[pick, 0].mean()),
                "y": float(self.xy[pick, 1].mean()), "member_keys": sorted(self.ids[r] for r in node.own),
            })
        return pl.DataFrame(rows, schema=TREE_SCHEMA)


def map_points(ids: Sequence[str], vectors: np.ndarray, *, run_id: str, components: int, neighbors: int,
               min_dist: float, seed: int, min_cluster_size: int, min_samples: int, fine_min_cluster_size: int,
               xy_min_dist: float, xy_spread: float, spread_radius: float, span: float = MAP_SPAN) -> MapResult:
    """The map of `vectors` (one row per id, ids unique). Seeded throughout: the same input gives the same map on the
    same machine. `run_id` goes into the tree's keys only."""
    import numpy as np

    from lab.mapping.cluster import cluster
    from lab.mapping.layout import scale_xy, spread
    from lab.mapping.reduce import reduce
    from lab.mapping.tree import build_tree

    ids = list(ids)
    if len(set(ids)) != len(ids):
        raise ValueError("map_points needs unique ids")
    vectors = np.asarray(vectors, dtype=float)
    if len(vectors) != len(ids):
        raise ValueError(f"{len(ids)} ids for {len(vectors)} vectors")
    reduced = reduce(vectors, components, neighbors=neighbors, min_dist=min_dist, seed=seed)
    raw = reduce(vectors, 2, neighbors=neighbors, min_dist=xy_min_dist, seed=seed, spread=xy_spread)
    found = cluster(reduced, min_cluster_size=min_cluster_size, min_samples=min_samples)
    xy = scale_xy(raw, span)
    fanned = spread(xy, ids, spread_radius)
    if not np.array_equal(fanned, xy):
        xy = scale_xy(fanned, span)
    tree = build_tree(ids, found, run_id=run_id, min_cluster_size=min_cluster_size,
                      fine_min_cluster_size=fine_min_cluster_size, min_samples=min_samples, points=reduced)
    return MapResult(ids=ids, reduced=reduced, xy_raw=raw, xy=xy, clusters=found, tree=tree)
