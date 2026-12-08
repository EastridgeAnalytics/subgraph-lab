"""The 2-D layout (page 10, "Maps"): scaling centres and keeps the aspect; the fan-out leaves no two rows within the
radius, is deterministic and follows the keys, not the row order, and leaves lone rows where they were."""
from __future__ import annotations

import numpy as np
import pytest
from scipy.spatial.distance import pdist

from lab.mapping.layout import MAP_SPAN, scale_xy, spiral, spread


def test_scale_xy_centres_and_keeps_the_aspect():
    raw = np.array([[0.0, 0.0], [10.0, 5.0], [4.0, 2.0]])
    out = scale_xy(raw, 2000.0)
    assert out[:, 0].min() == -1000 and out[:, 0].max() == 1000 and out[:, 1].max() - out[:, 1].min() == 1000
    assert out[1, 0] / out[1, 1] == pytest.approx(2.0)
    assert MAP_SPAN == 2000.0 and scale_xy(np.zeros((0, 2))).shape == (0, 2)


def test_the_spiral_puts_its_nearest_two_points_the_spacing_apart():
    for count in (2, 3, 7, 40):
        pts = spiral(count, 5.0)
        assert pdist(pts).min() == pytest.approx(5.0)
    assert spiral(1, 5.0).tolist() == [[0.0, 0.0]]


def stacked() -> tuple[np.ndarray, list[str]]:
    """Five rows on one spot, three within 2 units of each other, two far apart and alone."""
    xy = np.array([[0.0, 0.0]] * 5 + [[100.0, 100.0], [101.0, 100.0], [100.0, 101.5], [500.0, 0.0], [-500.0, 0.0]])
    return xy, [f"k{i}" for i in range(len(xy))]


def test_spread_leaves_no_two_rows_within_the_radius_and_lone_rows_alone():
    xy, keys = stacked()
    out = spread(xy, keys, 6.0)
    assert pdist(out).min() >= 6.0 * (1 - 1e-9)
    assert out[8].tolist() == [500.0, 0.0] and out[9].tolist() == [-500.0, 0.0]
    assert np.allclose(out[:5].mean(axis=0), [0.0, 0.0]) and np.allclose(out[5:8].mean(axis=0), xy[5:8].mean(axis=0))


def test_spread_is_deterministic_and_follows_the_keys_not_the_row_order():
    xy, keys = stacked()
    out = spread(xy, keys, 6.0)
    assert np.array_equal(out, spread(xy, keys, 6.0))
    order = np.random.default_rng(0).permutation(len(xy))
    shuffled = spread(xy[order], [keys[i] for i in order], 6.0)
    assert np.allclose(shuffled, out[order])


def test_spots_that_touch_after_a_fan_out_merge():
    """Two stacks 8 apart: each fans out into the other, so they end as one spot with nothing within the radius."""
    xy = np.array([[0.0, 0.0]] * 6 + [[8.0, 0.0]] * 6)
    out = spread(xy, [f"k{i:02d}" for i in range(12)], 6.0)
    assert pdist(out).min() >= 6.0 * (1 - 1e-9)


def test_a_radius_of_zero_changes_nothing():
    xy, keys = stacked()
    assert np.array_equal(spread(xy, keys, 0.0), xy)
    assert spread(xy[:1], keys[:1], 6.0).tolist() == xy[:1].tolist()
