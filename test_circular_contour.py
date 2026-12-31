from math import hypot

import pytest

from graph.ContourBoundaries import shared_arc_conflicts
from positioning.CircularContour import arc_x, circular_contour, height_interval, height_limit


@pytest.mark.parametrize("dx", [-3, 0, 3])
@pytest.mark.parametrize("side", [-1, 1])
def test_sloped_circle(dx, side):
    start, end = (0, 0), (dx, 8)
    length = hypot(dx, 8)
    radius = length**2/8 + .5
    cx = dx/2 - side*(radius-1)*8/length
    cy = 4 + side*(radius-1)*dx/length
    for y in range(9):
        x = arc_x(start, end, y, side, 1)
        assert hypot(x-cx, y-cy) == pytest.approx(radius)
        assert arc_x(start, end, y, side, 1e-13) == pytest.approx(dx*y/8, abs=1e-12)
    with pytest.raises(ValueError):
        arc_x(start, end, 4, side, height_limit(dx, 8))


def test_intersect_layer_bounds():
    for s in (-1, 1):
        a, b = sorted((s, 3*s))
        args = (0, 0), (0, 10), s
        assert height_interval(*args, [(5, a, b)]) == pytest.approx((1, 3))
        assert height_interval(*args, [(5, a, b), (2, -.1, .1)]) is None


def test_same_circle_after_canvas_growth():
    rows = [dict(objects=[i], q=[10], b_left=5, b_right=5, R=20) for i in range(5)]
    for i in range(1,4):
        rows[i].update(objects=[i, i+10], q=[10,10], R=40)
    arc = circular_contour(rows, {0, 4}, 100, 100)
    assert arc["height"] == pytest.approx(40)
    for i, row in enumerate(rows):
        edge, pad, ratio = row["contour"]
        assert (150*edge/2-pad)*ratio == pytest.approx(arc_x((0,0),(0,160),i*40,1,64))


def test_shared_segment_requires_divergence_and_real_junction():
    def conflicts(path, cost=0):
        return list(shared_arc_conflicts({"A":dict(cost=cost, left_path=[1,"v",2,3,4],
                                                    right_path=path)}))
    assert not conflicts([1,5,2,6,4])
    assert not conflicts([1,"v",2,3,4])
    assert not conflicts([1,"v",2,6,4], 1)
    assert conflicts([1,"v",2,6,4])[0][-3:] == ([2], 2, 4)



def test_infeasible_capacity_leaves_original_contour_intact():
    rows = [dict(objects=[i], q=[10], b_left=5, b_right=5, R=20) for i in range(5)]
    rows[2].update(objects=[2, 20], q=[10, 10], R=140, contour=(1, 10, 1))
    before = [dict(r) for r in rows]
    assert circular_contour(rows, {0, 4}, 100, 100) is None
    assert rows == before
