import math

import pytest
from ortools.linear_solver import pywraplp

from positioning.TrustRegion import (
    Point,
    arc_offset,
    evaluate,
    geometry,
    initial_sag,
    lock,
    optimize,
    square,
)


@pytest.mark.parametrize("sag", [0.0, 1e-9, -12.0, 20.0])
@pytest.mark.parametrize("xs", [[12.0, 30.0, 45.0, 88.0], [0.0, 7.0, 27.0]])
def test_geometry_directional_derivatives(sag, xs):
    dx = [1.2, -0.3, -2.7, 0.5][: len(xs)]
    indices = list(range(1, len(xs) - 1))

    def at(t):
        return list(
            geometry(
                [x + t * v for x, v in zip(xs, dx)],
                70 + t * 0.2,
                sag - t * 0.8,
                indices,
                dx,
                0.2,
                -0.8,
            )
        )

    h = 1e-5
    for (_, _, deriv), (_, plus, _), (_, minus, _) in zip(at(0), at(h), at(-h)):
        assert deriv == pytest.approx((plus - minus) / (2 * h), abs=1e-8)


def test_arc_through_zero_and_sloping_chord():
    assert arc_offset(3.0, 4, 0.0, 0.0)[0] == 0
    xs = [10 * i + 40 * arc_offset(1, 4, 0.25, i / 4 - 0.5)[0] for i in range(5)]
    assert initial_sag(xs, 40, 1, [1, 2, 3]) == pytest.approx(10.0)
    result, stats = evaluate(
        [([0, 1, 2, 3, 4], [1, 2, 3])], Point(dict(enumerate(xs)), {1: 10}, 768), 40, 768
    )
    assert result[2:5] == pytest.approx([0, 0, 0], abs=1e-9)
    assert stats["arcs"] == 1


def test_square_piecewise_and_locks():
    lp = pywraplp.Solver.CreateSolver("GLOP")
    x = lp.NumVar(0.3, 0.3, "")
    lp.Minimize(square(lp, x, 0.3, 0.4))
    assert lp.Solve() == lp.OPTIMAL
    assert lp.Objective().Value() == pytest.approx(0.09)
    assert lock(0, 0) == 0
    assert lock(0, 0.2) == pytest.approx(0.2 + math.pi / 360)
    assert lock(4, 0.2) == pytest.approx(0.21)
    assert lock(5, 0.2) == 0.2


def test_sharp_counts_chains_and_excludes_contour():
    scores, stats = evaluate(
        [([0, 1, 2, 3], [])], Point({0: 100.0, 1: 0.0, 2: 0.0, 3: 100.0}, {}, 768), 70, 768
    )
    assert stats["sharp"] == 1 and stats["over_30"] == 2
    assert scores[2:] == (0.0,) * 5


def test_full_optimization_and_timeout():
    rows = [{"objects": [i], "q": [10], "b_left": 5, "b_right": 5, "g_min": 5} for i in range(4)]
    x = {0: 1900.0, 1: 1790.0, 2: 1790.0, 3: 1900.0}
    args = rows, [[0, 1, 2, 3]], {1: 1}, [], x, x, 3820.0, 4558.0, 20.0
    assert optimize(*args, seconds=0)[3]["status"] == "timeout"
    _changed, w, h, info = optimize(*args)
    assert info["status"] == "completed"
    assert (w + 20) / (h + 50) == pytest.approx(5 / 6)
    assert len(info["stages"]) == 7
    fit = info["refitted_arcs"]
    assert fit["arcs"] == 1
    assert fit["worst_arc"]["excess"] <= info["final"][2] + 1e-7
    assert info["final"][2] < info["initial"][2] or info["final"][6] < info["initial"][6]


def test_zero_lock_rejects_sharp_trial_and_preserves_baseline(monkeypatch):
    from positioning import TrustRegion as tr

    rows = [{"objects": [i]} for i in range(3)]
    base = {0: 100.0, 1: 98.0, 2: 100.0}
    sharp = {0: 1000.0, 1: 20.0, 2: 1000.0}
    calls = []

    def forced_step(*args):
        calls.append(args[10])
        return Point(sharp, {}, 768.0), 0.0, True

    monkeypatch.setattr(tr, "_step", forced_step)
    x, _, _, info = optimize(rows, [[0, 1, 2]], {}, [], sharp, base, 3820.0, 4558.0, 20.0)
    assert info["pre_smoothing_rejected"]
    assert x == base
    assert info["stages"][0]["reason"] == "zero"
    assert info["stages"][-1]["sharp_count"] == 8
    assert calls == [0.5**i for i in range(8)]


def test_allow_identity_exchange_with_constant_count():
    paths = [([0, 1, 2], [1]), ([3, 4, 5], [1])]
    for i in (1, 4):
        x = dict.fromkeys(range(6), 120.0)
        x[i] = 0.0
        assert evaluate(paths, Point(x, {}, 768), 70, 768)[1]["sharp"] == 1


def test_zero_angle_limit_and_residual_scaling():
    path = [([0, 1, 2, 3], [1, 2])]
    scores = []
    for scale in (1.0, 3.0):
        x = {i: scale * value for i, value in enumerate((0.0, 0.0, 7.0, 19.0))}
        values, _ = evaluate(path, Point(x, {1: 3.0 * scale}, 768), 70 * scale, 768)
        scores.append(values)
    assert scores[0] == pytest.approx(scores[1])
    assert scores[0][0:2] == (0.0, 0.0)


def test_upper_arc_bound_at_horizontal_tangent():
    from positioning.TrustRegion import arc_bound

    q, n = 3.0, 4
    assert arc_bound(q, n) == pytest.approx(1.25)
    for sign in (1, -1):
        w, gq, gs = arc_offset(q, n, sign * arc_bound(q, n), -0.25)
        assert math.isfinite(gq) and math.isfinite(gs)
        assert w * sign < 0


def test_arc_report_uses_actual_deviation_and_layer_offset():
    point = Point({0: 0.0, 1: -1.0, 2: -20.0, 3: 0.0}, {1: 0.0}, 768.0)
    values, stats = evaluate([([0, 1, 2, 3], [1, 2])], point, 100.0, 768.0)
    assert values[2] == pytest.approx(0.1)
    assert stats["arcs_outside_band"] == 1
    assert stats["worst_arc"]["layer_offset"] == 2
    assert stats["worst_arc"]["endpoints"] == [0, 3]
    assert stats["arc_mean"] == pytest.approx(0.005)


def test_unanchored_rows_keep_relative_span_after_expansion():
    rows = [
        {"objects": ids, "q": [10] * len(ids), "b_left": 5, "b_right": 5, "g_min": 5}
        for ids in ([0], [1, 3], [2])
    ]
    x = {0: 1910.0, 1: 650.0, 2: 1910.0, 3: 3170.0}
    result, width, span, info = optimize(rows, [[0, 1, 2]], {}, [], x, x, 3820.0, 4558.0, 20.0)
    assert info["final"][0] <= info["initial"][0]
    assert (result[3] - result[1]) / width >= (x[3] - x[1]) / 3820.0 - 1e-8
    assert "min_span_fraction" not in rows[1]
    assert (width + 20) / (span + 50) == pytest.approx(5 / 6)
    for score, stage in zip(info["final"], info["stages"][:-1], strict=False):
        assert score <= stage["limit"] + 1e-9


def test_single_node_line_residual_and_fixed_contour():
    xs = [0.0, 50.0, 200.0]
    value = list(geometry(xs, 100.0, None, [1]))[-1]
    assert value[0] == "line"
    assert abs(value[1]) == pytest.approx(1 / math.sqrt(8))
    assert [kind for kind, _, _ in geometry(xs, 100.0, None, [])] == ["turn"]


def test_arc_band_cannot_be_traded_for_straightness(monkeypatch):
    from positioning import TrustRegion as tr

    rows = [{"objects": [i]} for i in range(4)]
    x = {0: 1900.0, 1: 1650.0, 2: 1650.0, 3: 1900.0}

    def flatten(*args):
        return Point(x, {1: 0.0}, 768.0), 0.0, True

    monkeypatch.setattr(tr, "_step", flatten)
    _, _, _, info = optimize(rows, [[0, 1, 2, 3]], {1: 1}, [], x, x, 3820.0, 4558.0, 20.0)
    assert info["arc_limit"] == 0
    assert info["stages"][-1]["arc_count"] == 8
    assert info["final_stats"]["arcs_outside_band"] == 0
    assert info["refitted_arcs"]["arcs_outside_band"] == 0


def test_expanded_start_keeps_original_scale_reference():
    rows = [{"objects": [i]} for i in range(3)]
    x = {0: 1900.0, 1: 700.0, 2: 1900.0}
    _, width, span, info = optimize(
        rows, [[0, 1, 2]], {}, [], x, x, 4780.0, 5710.0, 20.0,
        seconds=0, reference_width=3820.0,
    )
    assert (width, span) == (4780.0, 5710.0)
    assert info["scale"] == 1.25
    assert info["layer_gap"] == 2855.0
    assert info["initial"][5] == pytest.approx(0.25)
