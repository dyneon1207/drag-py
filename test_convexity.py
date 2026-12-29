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


def test_small_obstacle_model_keeps_original_width_optimization():
    rows = [[0, 1], [2]]
    demands = [dict(objects=row, q=[10, 10], g_min=10, b_left=0, b_right=0) for row in rows]
    _, _, info = joint_positions(
        demands, [], [1, 1], 30, 100, [(0, 2, 1, 1, 20, 5)], monotonic() + 10
    )
    assert info["status"] == "optimal"
    assert "decomposition" not in info


def test_fixed_sign_subproblem_logs_obstacle_rounds(monkeypatch):
    from positioning import TurnConstrained

    demands = [dict(objects=[0, 1], q=[10, 10], g_min=10, b_left=0, b_right=0)]
    calls = 0

    def separate(solver, x, result, obstacles):
        nonlocal calls
        calls += 1
        if calls == 1:
            solver.Add(x[0] >= 0)
            return True
        return False

    monkeypatch.setattr(TurnConstrained, "_separate_obstacles", separate)
    info = {"rounds": [], "total_cuts_added": 0}
    result, report = TurnConstrained._fixed_sign_positions(
        demands, [], [1], 30, 100, [object()], {}, info, monotonic() + 10
    )
    assert result is not None and report["status"] == "optimal"
    assert [item["phase"] for item in info["rounds"]] == ["obstacle", "obstacle"]
    assert [item["cuts_added"] for item in info["rounds"]] == [1, 0]
    assert info["total_cuts_added"] == 1


def test_compaction_solver_uses_dual_simplex(monkeypatch):
    from ortools.linear_solver import pywraplp
    from positioning.TurnConstrained import solve_positions

    real_create = pywraplp.Solver.CreateSolver
    parameters = []

    class SolverProxy:
        def __init__(self, solver):
            self.solver = solver

        def __getattr__(self, name):
            return getattr(self.solver, name)

        def SetSolverSpecificParametersAsString(self, value):
            parameters.append(value)
            return self.solver.SetSolverSpecificParametersAsString(value)

    def create_solver(name):
        solver = real_create(name)
        return SolverProxy(solver) if name == "GLOP" else solver

    monkeypatch.setattr(pywraplp.Solver, "CreateSolver", staticmethod(create_solver))
    demands = [dict(objects=[0, 1], q=[10, 10], g_min=10, b_left=0, b_right=0)]
    solve_positions(demands, [], {0: 5, 1: 25}, 100)
    assert any("use_dual_simplex: true" in value for value in parameters)


def test_fixed_sign_feasible_width_is_not_a_lower_bound(monkeypatch):
    from ortools.linear_solver import pywraplp
    from positioning import TurnConstrained

    real_create = pywraplp.Solver.CreateSolver
    parameters = []

    class SolverProxy:
        def __init__(self, solver):
            self.solver = solver

        def __getattr__(self, name):
            return getattr(self.solver, name)

        def Solve(self):
            assert self.solver.Solve() == self.solver.OPTIMAL
            return self.solver.FEASIBLE

        def SetSolverSpecificParametersAsString(self, value):
            parameters.append(value)
            return self.solver.SetSolverSpecificParametersAsString(value)

    def create_solver(name):
        solver = real_create(name)
        return SolverProxy(solver) if name == "GLOP" else solver

    monkeypatch.setattr(pywraplp.Solver, "CreateSolver", staticmethod(create_solver))
    demands = [dict(objects=[0, 1], q=[10, 10], g_min=10, b_left=0, b_right=0)]
    info = {"rounds": [], "total_cuts_added": 0}
    TurnConstrained._fixed_sign_positions(
        demands, [], [1], 30, 100, [], {}, info,
        monotonic() + 10,
    )
    assert info["rounds"][0]["width"] == pytest.approx(30)
    assert info["rounds"][0]["lower_bound"] is None
    assert any("use_dual_simplex: true" in value for value in parameters)


def test_decomposition_excludes_failed_convex_signs(monkeypatch):
    from positioning import TurnConstrained

    factors = ellipse_factors(4)
    rows = [[0, 4], [5, 1], [2, 6], [7, 3]]
    demands = [dict(objects=row, q=[10, 10], g_min=10, b_left=0, b_right=0) for row in rows]
    paths = [[0, 1, 2, 3], [4, 5, 6, 7]]
    capacity = 30 / min(factors)
    original = TurnConstrained._fixed_sign_positions
    calls = []

    def fixed(demands, chains, factors, minimum, limit, obstacles, signs, info, deadline):
        calls.append(signs.copy())
        if len(calls) == 1:
            return None, {"status": "infeasible"}
        return original(demands, chains, factors, minimum, limit, [], signs, info, deadline)

    monkeypatch.setattr(TurnConstrained, "_fixed_sign_positions", fixed)
    result, _, info = TurnConstrained._decomposed_positions(
        demands, paths, factors, capacity, 200, [], monotonic() + 10
    )
    assert result is not None
    assert len(calls) >= 2 and calls[0] != calls[1]
    assert info["candidates"] == len(calls)
    assert info["no_good_cuts"] == len(calls) - 1
    assert {item["phase"] for item in info["rounds"]} == {"master", "obstacle", "joint"}
    master_rounds = [item for item in info["rounds"] if item["phase"] == "master"]
    assert all(item["width"] is None for item in master_rounds)
    assert capacity <= info["lower_bound"] <= info["width"] + 1e-7
    assert info["width"] <= info["initial_width"]


@pytest.mark.parametrize("timeout", [False, True])
def test_decomposition_optimizes_with_verified_upper_bound(monkeypatch, timeout):
    from positioning import TurnConstrained

    demands = [dict(objects=[0, 1], q=[10, 10], g_min=10, b_left=0, b_right=0)]
    seed = {0: 5., 1: 45.}
    monkeypatch.setattr(TurnConstrained, "_fixed_sign_positions",
                        lambda *a: (seed, {"status": "feasible", "width": 50.}))
    optimize = TurnConstrained._optimize_width

    def check(*args, **kwargs):
        assert args[4] == 50
        if timeout:
            return None, None, dict(status="time_limit", rounds=[], total_cuts_added=0)
        return optimize(*args, **kwargs)

    monkeypatch.setattr(TurnConstrained, "_optimize_width", check)
    result, _, info = TurnConstrained._decomposed_positions(
        demands, [], [1], 30, 100, [], monotonic() + 10
    )
    if timeout:
        assert result == seed and info["width"] == 50
        assert info["status"] == "feasible" and info["lower_bound"] is None
    else:
        assert info["width"] == pytest.approx(30)
        assert info["status"] == "optimal"


def test_narrower_candidate_must_pass_obstacle_repair():
    from math import hypot
    from positioning.TurnConstrained import _optimize_width

    demands = [dict(objects=row, q=[10, 10], g_min=10, b_left=0, b_right=0)
               for row in [[0, 1], [3, 2]]]
    result, _, info = _optimize_width(
        demands, [], [1, 1], 30, 50, [(0, 2, 1, 1, 10, 10)], monotonic() + 10,
        incumbent=({0: 5, 1: 45, 2: 25, 3: 5}, {}),
    )
    assert info["lower_bound"] == pytest.approx(30)
    assert 30 < info["width"] < 50
    assert result[1] - result[0] >= hypot(10, result[2] - result[0]) - 1e-7
    assert info["rounds"][-1]["phase"] == "obstacle"
    assert info["rounds"][-1]["cuts_added"] == 0


def test_large_model_with_obstacles_enters_decomposition(monkeypatch):
    from positioning import TurnConstrained

    calls = []

    def decomposed(*args):
        calls.append(args)
        return None, None, {"status": "time_limit", "decomposition": True}

    monkeypatch.setattr(TurnConstrained, "_decomposed_positions", decomposed)
    paths = [[0, i, 2, 3] for i in range(100, 200)]
    _, _, info = joint_positions(
        [], paths, [1], 0, 100, [object()], monotonic() + 10
    )
    assert len(calls) == 1
    assert info["decomposition"] is True


def test_decomposition_timeout_does_not_exclude_signs(monkeypatch):
    from positioning import TurnConstrained

    monkeypatch.setattr(
        TurnConstrained, "_fixed_sign_positions",
        lambda *args: (None, {"status": "time_limit"}),
    )
    _, _, info = TurnConstrained._decomposed_positions(
        [], [], [1], 0, 100, [object()], monotonic() + 10
    )
    assert info["status"] == "time_limit"
    assert info["candidates"] == 1
    assert info["no_good_cuts"] == 0


def test_decomposition_without_signs_can_report_infeasible(monkeypatch):
    from positioning import TurnConstrained

    monkeypatch.setattr(
        TurnConstrained, "_fixed_sign_positions",
        lambda *args: (None, {"status": "infeasible"}),
    )
    _, _, info = TurnConstrained._decomposed_positions(
        [], [], [1], 0, 100, [object()], monotonic() + 10
    )
    assert info["status"] == "infeasible"
    assert info["candidates"] == 1
    assert info["no_good_cuts"] == 0


def test_joint_timeout_triggers_decomposition_fallback(monkeypatch):
    from positioning import TurnConstrained

    demands = [dict(objects=[0, 1], q=[10, 10], g_min=10, b_left=0, b_right=0)]
    calls = []

    def fallback(*args):
        calls.append(args)
        return {0: 5.0}, {}, {
            "status": "feasible", "decomposition": True,
            "rounds": [{"round": 1, "phase": "master", "cuts_added": 3}],
            "total_cuts_added": 3,
        }

    monkeypatch.setattr(TurnConstrained, "_decomposed_positions", fallback)
    result, _, info = joint_positions(
        demands, [], [1], 30, 100, [object()], monotonic() - 1,
        fallback_deadline=monotonic() + 10,
    )
    assert result == {0: 5.0}
    assert len(calls) == 1
    assert info["fallback_reason"] == "joint_time_limit"
    assert info["decomposition"] is True
    assert info["total_cuts_added"] == 3
    assert [item["round"] for item in info["rounds"]] == [1]


def test_joint_positions_logs_each_solver_round(monkeypatch):
    from positioning import TurnConstrained

    rows = [[0, 1], [2]]
    demands = [
        dict(objects=row, q=[10, 10], g_min=10, b_left=0, b_right=0) for row in rows
    ]
    calls = 0

    def separate(solver, x, result, obstacles):
        nonlocal calls
        calls += 1
        if calls == 1:
            solver.Add(x[0] >= 0)
            return True
        return False

    monkeypatch.setattr(TurnConstrained, "_separate_obstacles", separate)
    _, _, info = joint_positions(
        demands, [], [1, 1], 30, 100, [], monotonic() + 10
    )
    rounds = info["rounds"]
    assert [item["round"] for item in rounds] == [1, 2]
    assert all(item["phase"] == "joint" for item in rounds)
    assert [item["cuts_added"] for item in rounds] == [1, 0]
    assert info["total_cuts_added"] == 1
    assert all(item["status"] == "optimal" for item in rounds)
    assert all(item["width"] is not None for item in rounds)
    assert all(item["elapsed_ms"] >= 0 for item in rounds)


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
