from itertools import combinations, combinations_with_replacement, product
from time import monotonic

import pytest

from crossing.convexity import convex_conflict, ellipse_factors, envelopes, propagate
from positioning.TurnConstrained import joint_positions


def test_hull_matches_all_chord_bounds():
    def gap(intervals):
        return max([0] + [
            intervals[j][0] - ((k - j) * intervals[i][1] + (j - i) * intervals[k][1]) / (k - i)
            for i, j, k in combinations(range(len(intervals)), 3)
        ])

    for row in product(combinations_with_replacement(range(3), 2), repeat=4):
        left, right, *_ = envelopes(row)
        assert left == pytest.approx(gap(row))
        assert right == pytest.approx(gap([(-b, -a) for a, b in row]))
        assert convex_conflict(row[::-1]) == pytest.approx(min(left, right))


def test_monotone_s_bend_is_not_convex_but_can_fit_wider_intervals():
    assert convex_conflict([(x, x) for x in (0, 1, 4, 5)]) > 0
    assert convex_conflict([(0, 0), (1, 2), (3, 4), (5, 5)]) == 0


def test_forced_opposite_bends_compete_for_same_gap():
    layers = [[0, 4], [1, 5], [6, 2], [7, 3]]
    paths = [[0, 1, 2, 3], [4, 5, 6, 7]]
    bounds = dict(enumerate([(0, 0), (0, 10), (20, 20), (20, 20),
                             (20, 20), (5, 15), (0, 0), (0, 0)]))
    assert all(convex_conflict([bounds[u] for u in path]) == 0 for path in paths)
    info = propagate(layers, paths, bounds)
    assert info == dict(status="conflict", rounds=1, layers=[2], chains=[(0, 3), (4, 7)])


def test_joint_model_requires_expansion_even_when_each_layer_fits():
    factors = ellipse_factors(4)
    assert factors == pytest.approx([1, 8**0.5 / 3, 8**0.5 / 3, 1])
    rows = [[0, 4], [5, 1], [2, 6], [7, 3]]
    demands = [dict(objects=row, q=[10, 10], g_min=10, b_left=0, b_right=0) for row in rows]
    paths = [[0, 1, 2, 3], [4, 5, 6, 7]]
    capacity = 30 / min(factors)
    args = demands, paths, factors, capacity
    deadline = monotonic() + 10
    assert joint_positions(*args, capacity, [], deadline)[2]["status"] == "infeasible"
    result, signs, info = joint_positions(*args, 200, [], deadline)
    assert info["status"] == "optimal"
    assert capacity < info["width"] <= 200
    for path in paths:
        for a, b, c in zip(path, path[1:], path[2:]):
            assert signs[path[1]] * (result[a] - 2 * result[b] + result[c]) >= -1e-6
    for (a, b), f in zip(rows, factors):
        margin = info["width"] * (1 - f) / 2
        assert result[a] >= margin + 5 - 1e-6
        assert result[b] <= info["width"] - margin - 5 + 1e-6
        assert result[b] - result[a] >= 20 - 1e-6
    assert joint_positions(*args, 200, [], 0)[2]["status"] == "time_limit"
