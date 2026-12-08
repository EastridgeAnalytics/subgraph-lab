"""The 2-D layout a viewer reads (page 10, "Maps").

`scale_xy(raw, span)` centres UMAP's 2-D output on 0 and scales both axes alike so the longer side is `span` (2000)
wide: a coordinate layout such as Bloom's puts a node at those numbers, and UMAP's own range (about 0 to 15) would stack
hundreds of nodes on top of each other.

`spread(xy, keys, radius)` then fans out the points that still sit within `radius` of each other, so no two members
share a position. Points closer than `radius`, directly or through a chain of such points, form a spot; each spot is laid
out again on a golden-angle (Vogel) spiral around its members' mean, in key order, scaled so its two nearest points are
`radius` apart. A spot that now comes within `radius` of another merges with it and is laid out again, whole, in the next
round. Deterministic: the same points and keys give the same layout. A radius of 0 changes nothing.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from typing import TYPE_CHECKING

from lab.common.log import get_logger

if TYPE_CHECKING:
    import numpy as np

log = get_logger("mapping.layout")

MAP_SPAN = 2000.0  # the 2-D map is centred on 0 and its longer side is this wide
GOLDEN_ANGLE = math.pi * (3.0 - math.sqrt(5.0))
MAX_ROUNDS = 100  # spots that touch after a fan-out merge and fan out again; this many rounds at most


def scale_xy(raw: np.ndarray, span: float = MAP_SPAN) -> np.ndarray:
    """Centre the box of `raw` on 0 and scale both axes alike so the longer side is `span` wide. Rounded to 3 decimals."""
    import numpy as np

    if len(raw) == 0:
        return raw
    lo, hi = raw.min(axis=0), raw.max(axis=0)
    extent = float((hi - lo).max())
    factor = span / extent if extent > 0 else 1.0
    return np.round((raw - (lo + hi) / 2) * factor, 3)


def spiral(count: int, spacing: float) -> np.ndarray:
    """`count` points on a golden-angle spiral centred on 0 (their mean), the nearest two `spacing` apart."""
    import numpy as np
    from scipy.spatial import cKDTree

    i = np.arange(count, dtype=float)
    unit = np.sqrt(i + 0.5)[:, None] * np.column_stack([np.cos(i * GOLDEN_ANGLE), np.sin(i * GOLDEN_ANGLE)])
    if count < 2:
        return unit * 0.0
    nearest = float(cKDTree(unit).query(unit, k=2)[0][:, 1].min())
    return (unit - unit.mean(axis=0)) * (spacing / nearest)


def _close_pairs(xy: np.ndarray, radius: float) -> list[tuple[int, int]]:
    """Every pair of rows closer than `radius`, sorted."""
    from scipy.spatial import cKDTree

    return sorted(cKDTree(xy).query_pairs(r=radius * (1.0 - 1e-9)))


def spread(xy: np.ndarray, keys: Sequence[str], radius: float) -> np.ndarray:
    """A copy of `xy` with no two rows closer than `radius`.

    A spot only ever grows: two rows that come within `radius` merge their spots, and a spot that grew is laid out
    again whole, around the mean of its members' positions in `xy`. A spot laid out whole has no close pair inside it,
    so every round that finds a close pair merges two spots, and the rounds end. `MAX_ROUNDS` bounds them anyway; running
    out is logged."""
    import numpy as np

    start = np.array(xy, dtype=float, copy=True)
    out = start.copy()
    if len(out) < 2 or radius <= 0:
        return out
    root = list(range(len(out)))

    def find(a: int) -> int:
        while root[a] != a:
            root[a] = root[root[a]]
            a = root[a]
        return a

    for _ in range(MAX_ROUNDS):
        pairs = _close_pairs(out, radius)
        if not pairs:
            return out
        for a, b in pairs:
            ra, rb = find(a), find(b)
            if ra != rb:
                root[max(ra, rb)] = min(ra, rb)
        grown = {find(a) for a, _ in pairs}
        spots: dict[int, list[int]] = {}
        for i in range(len(out)):
            if find(i) in grown:
                spots.setdefault(find(i), []).append(i)
        for rows in spots.values():
            ordered = sorted(rows, key=lambda r: keys[r])
            out[ordered] = start[rows].mean(axis=0) + spiral(len(ordered), radius)
    left = _close_pairs(out, radius)
    if left:
        log.warning("spread: %d pairs still closer than %s after %d rounds", len(left), radius, MAX_ROUNDS)
    return out
