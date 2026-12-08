"""HDBSCAN clusters (page 10, "Maps").

`cluster(points, min_cluster_size=..., min_samples=...)` is one `sklearn.cluster.HDBSCAN` fit with
`allow_single_cluster=False`, so the whole set is never one cluster and the cluster tree's root is never a headline
cluster. Label -1 is noise: a row in no cluster, with probability 0. The fitted model rides along on `Clusters.model`,
so the cluster tree (`tree.build_tree`) reads the same fit instead of making another.

Both sizes are clamped to what the rows allow: at least 2 and at most the number of rows for the cluster size, at least
1 and fewer than the rows for the samples. Fewer than 2 rows: no fit, every row noise.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import numpy as np


@dataclass
class Clusters:
    labels: np.ndarray  # [rows], -1 for noise
    probabilities: np.ndarray  # [rows], HDBSCAN's membership strength, 0 for noise
    model: Any = field(default=None, repr=False, compare=False)  # the fitted HDBSCAN, None when there was no fit


def cluster(points: np.ndarray, *, min_cluster_size: int, min_samples: int) -> Clusters:
    import numpy as np
    from sklearn.cluster import HDBSCAN

    n = len(points)
    if n < 2:
        return Clusters(labels=np.full(n, -1), probabilities=np.zeros(n))
    model = HDBSCAN(min_cluster_size=max(2, min(min_cluster_size, n)), min_samples=max(1, min(min_samples, n - 1)),
                    allow_single_cluster=False, copy=True)
    assert model.allow_single_cluster is False  # the tree's root is never a headline cluster
    labels = model.fit_predict(points)
    probs = np.where(labels >= 0, model.probabilities_, 0.0)
    return Clusters(labels=labels.astype(int), probabilities=probs.astype(float), model=model)
