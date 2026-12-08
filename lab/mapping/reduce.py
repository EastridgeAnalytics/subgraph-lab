"""UMAP reductions (page 10, "Maps").

`reduce(vectors, components, neighbors=..., min_dist=..., seed=..., spread=...)` is one seeded UMAP: the same input gives
the same output on the same machine. A map makes two from the same vectors: one to a few dimensions that HDBSCAN
clusters, one to 2 for the picture. Only the 2-D one usually changes `min_dist` and `spread`: a larger `min_dist` with a
larger `spread` keeps near-identical rows from landing on one spot, at no cost to the clusters, which come from the other.

With too few rows for UMAP's spectral start (`components + 2` or fewer), the first columns, centred, stand in.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np


def reduce(vectors: np.ndarray, components: int, *, neighbors: int, min_dist: float, seed: int,
           spread: float = 1.0) -> np.ndarray:
    """An array [rows, components]. `spread` 1.0 is UMAP's own default."""
    import numpy as np
    import umap

    n = len(vectors)
    if n <= components + 2:  # too few rows for a spectral start: the first columns, centred
        out = np.zeros((n, components))
        k = min(components, vectors.shape[1])
        out[:, :k] = vectors[:, :k] - vectors[:, :k].mean(axis=0)
        return out
    model = umap.UMAP(n_components=components, n_neighbors=max(2, min(neighbors, n - 1)), min_dist=min_dist,
                      spread=spread, random_state=seed, n_jobs=1,
                      compatibility_layout=True)  # a fixed random_state runs on one thread anyway
    return np.asarray(model.fit_transform(vectors), dtype=float)
