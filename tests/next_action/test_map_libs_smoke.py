"""The map libraries (decision 74): scikit-learn's HDBSCAN and UMAP import and run, seeded."""
from __future__ import annotations

import numpy as np
import umap
from sklearn import cluster


def test_hdbscan_and_umap_on_fifty_points():
    rng = np.random.default_rng(7)
    points = np.vstack([rng.normal(0, 0.3, (25, 8)), rng.normal(4, 0.3, (25, 8))])
    labels = cluster.HDBSCAN(min_cluster_size=5).fit_predict(points)
    assert len(set(labels) - {-1}) == 2
    a = umap.UMAP(n_components=2, n_neighbors=10, random_state=7).fit_transform(points)
    b = umap.UMAP(n_components=2, n_neighbors=10, random_state=7).fit_transform(points)
    assert a.shape == (50, 2) and np.allclose(a, b)
