"""Fixed-order horizontal positioning and smoothing of single-turn chains."""

from itertools import pairwise
from math import atan, atan2, degrees, hypot, radians, sin, tan
from time import monotonic

from crossing.convexity import EPS, ellipse_factors
from vec2 import cross, distance, dot, vec2


def polyline_quality(lines):
    """Measure turns and variation of signed circumcircle curvature within each edge."""
    maximum = variation = largest_jump = 0.0
    sharp = 0
    for points in lines:
        previous = None
        for a, b, c in zip(points, points[1:], points[2:]):
            u, v = b - a, c - b
            angle = atan2(cross(u, v), dot(u, v))
            turn = abs(degrees(angle))
            maximum = max(maximum, turn)
            sharp += turn > 45 + 1e-7
            chord = distance(a, c)
            curvature = 2 * sin(angle) / chord if chord else 0.0
            if previous is not None:
                jump = abs(curvature - previous)
                largest_jump = max(largest_jump, jump)
                variation += jump
            previous = curvature
    return {
        "max_turn_deg": maximum,
        "over_45_deg": sharp,
        "curvature_variation": variation,
        "max_curvature_jump": largest_jump,
    }


def _visible_chains(chains, nodes, xs):
    for path in chains:
        points = [vec2(xs[u], nodes[u].pos.y) for u in path]
        for end, other in ((0, 1), (-1, -2)):
            delta = points[other] - points[end]
            radius = nodes[path[end]].size
            if delta.magnitude() > radius:
                points[end] += radius * delta.normalized()
        yield points


def _extra_turns(xs):
    direction = 0
    turned = False
    for a, b in pairwise(xs):
        dx = b - a
        if abs(dx) <= 1e-7:
            continue
        if direction * dx < 0:
            if turned:
                return True
            turned = True
        direction = dx
    return False


def has_extra_turns(points):
    """Ignore vertical segments and allow one natural horizontal reversal."""
    return _extra_turns(p.x for p in points)


def _turn_choices(path, result):
    # Total wrong-way travel differs by the signed height above the endpoint mean.
    middle = (result[path[0]] + result[path[-1]]) / 2
    return iter(sorted(
        ((sign, t) for sign in (1, -1) for t in range(len(path) - 1)),
        key=lambda choice: choice[0] * (middle - result[path[choice[1]]]),
    ))


def _separate_obstacles(solver, x, result, obstacles):
    added = False
    for u, v, neighbor, side, height, radius in obstacles:
        slope = side * (result[v] - result[u]) / height
        if slope <= 0:
            continue
        length = hypot(1, slope)
        if side * (result[neighbor] - result[u]) < radius * length - 1e-7:
            # Supporting line of radius * sqrt(1 + slope**2) at the current slope.
            dx = side * (x[v] - x[u]) / height
            solver.Add(side * (x[neighbor] - x[u]) >= radius * (1 + slope * dx) / length)
            added = True
    return added


def _soft_turn_limits(solver, x, result, chains, height, limited, peak):
    """Penalize excess above a 30 degree target without ruling out steep straight runs."""
    target = radians(30)
    added = False
    for path in chains:
        for a, b, c in zip(path, path[1:], path[2:]):
            if b in limited:
                continue
            left = (result[b] - result[a]) / height
            right = (result[c] - result[b]) / height
            if abs(atan(right) - atan(left)) <= target + 1e-7:
                continue
            # Tangent lower bound on the permitted slope difference at the mean slope.
            mean = (left + right) / 2
            r = hypot(mean, 1 / sin(target))
            cap = (2 * height * (1 / (sin(target)**2 * r) - 1 / tan(target))
                   + mean / r * (x[c] - x[a]))
            excess = solver.NumVar(0, solver.infinity(), "")
            solver.Objective().SetCoefficient(excess, 120)
            solver.Add(peak >= excess)
            bend = x[a] - 2 * x[b] + x[c]
            solver.Add(bend <= cap + excess)
            solver.Add(-bend <= cap + excess)
            limited.add(b)
            added = True
    return added


def _row_constraints(solver, x, demands, width, factors):
    for row, factor in zip(demands, factors):
        ids, q = row["objects"], row["q"]
        if not ids:
            continue
        margin = width * ((1 - factor) / 2) if factor < 1 else 0
        solver.Add(x[ids[0]] >= margin + row["b_left"] + q[0] / 2)
        solver.Add(x[ids[-1]] <= width - margin - row["b_right"] - q[-1] / 2)
        for i, (a, b) in enumerate(pairwise(ids)):
            solver.Add(x[b] - x[a] >= row["g_min"] + (q[i] + q[i + 1]) / 2)


def joint_positions(demands, chains, factors, minimum, limit, obstacles, deadline):
    """Choose a single sign per long edge and a common ellipse width, without reordering."""
    from ortools.linear_solver import pywraplp

    if minimum > limit + EPS:
        return None, None, {"status": "capacity_infeasible"}
    solver = pywraplp.Solver.CreateSolver("SCIP")
    if solver is None:
        return None, None, {"status": "solver_unavailable"}
    solver.SetSolverSpecificParametersAsString("numerics/feastol = 1e-8")
    width = solver.NumVar(min(minimum, limit), limit, "width")
    x = {u: solver.NumVar(0, limit, "") for d in demands for u in d["objects"]}
    _row_constraints(solver, x, demands, width, factors)
    choices = {}
    for path in chains:
        if len(path) < 4:
            continue
        sign = solver.BoolVar("")
        choices[path[1]] = sign
        for a, b, c in zip(path, path[1:], path[2:]):
            bend = x[a] - 2 * x[b] + x[c]
            solver.Add(bend >= -2 * limit * (1 - sign))
            solver.Add(bend <= 2 * limit * sign)
    solver.Minimize(width)
    info = {}
    while True:
        remaining = int((deadline - monotonic()) * 1000)
        if remaining <= 0:
            return None, None, dict(info, status="time_limit")
        solver.SetTimeLimit(remaining)
        status = solver.Solve()
        if status not in (solver.OPTIMAL, solver.FEASIBLE):
            reason = {solver.INFEASIBLE: "infeasible", solver.NOT_SOLVED: "time_limit"}
            return None, None, dict(info, status=reason.get(status, "solver_error"))
        if not solver.VerifySolution(1e-6, False):
            return None, None, dict(info, status="numerical_error")
        if not info and status == solver.OPTIMAL:
            info["convex_width"] = width.solution_value()
        result = {u: v.solution_value() for u, v in x.items()}
        if _separate_obstacles(solver, x, result, obstacles):
            continue
        signs = {v: 1 if var.solution_value() > 0.5 else -1 for v, var in choices.items()}
        return result, signs, dict(info, status="optimal" if status == solver.OPTIMAL else "feasible",
                                   width=width.solution_value(), lower_bound=solver.Objective().BestBound())


def solve_positions(demands, chains, initial, width_limit, obstacles=(), signs=None, *,
                    smooth_step=None, deadline=None):
    """Find a feasible turn pattern and minimize movement and bends within it."""
    from ortools.linear_solver import pywraplp

    solver = pywraplp.Solver.CreateSolver("GLOP")
    if solver is None:
        return None, "solver_unavailable"
    if smooth_step:
        solver.SetSolverSpecificParametersAsString(
            "use_dual_simplex: true use_preprocessing: false"
        )
    infinity = solver.infinity()
    x = {u: solver.NumVar(0, width_limit, "") for u in initial}
    factors = ellipse_factors(len(demands)) if signs is not None else [1] * len(demands)
    _row_constraints(solver, x, demands, width_limit, factors)

    def absolute(expr):
        cost = solver.NumVar(0, solver.infinity(), "")
        solver.Add(cost >= expr)
        solver.Add(cost >= -expr)
        return cost

    movement = [absolute(x[u] - initial[u]) for u in x]
    bends, peaks, changes = [], [], []
    for path in chains:
        second = [x[a] - 2 * x[b] + x[c] for a, b, c in zip(path, path[1:], path[2:])]
        if signs and path[1] in signs:
            for value in second:
                solver.Add(signs[path[1]] * value >= 0)
        costs = [absolute(value) for value in second]
        bends.extend(costs)
        if smooth_step:
            peak = solver.NumVar(0, infinity, "")
            for cost in costs:
                solver.Add(peak >= cost)
            peaks.append(peak)
            changes.extend(absolute(b - a) for a, b in pairwise(second))
    if smooth_step:
        # Equal layer gaps make third differences a linear proxy for curvature changes.
        limited = set()
        fixed = set()
        worst = solver.NumVar(0, infinity, "")
        solver.Minimize(solver.Sum(movement) + 12 * solver.Sum(bends)
                        + 50 * solver.Sum(peaks) + 35 * solver.Sum(changes) + 1500 * worst)
    else:
        solver.Minimize(solver.Sum(movement) + 4 * solver.Sum(bends))

    # Only branch on a chain if its relaxed solution actually turns twice.
    stack = []
    if deadline is None:
        deadline = monotonic() + 20
    while True:
        remaining = int(1000 * (deadline - monotonic()))
        if remaining <= 0:
            return None, "time_limit"
        solver.SetTimeLimit(remaining)
        status = solver.Solve()
        if status in (solver.OPTIMAL, solver.FEASIBLE):
            result = {u: round(v.solution_value(), 9) for u, v in x.items()}
            if _separate_obstacles(solver, x, result, obstacles):
                continue
            violations = [p for p in chains if _extra_turns(result[u] for u in p)]
            if not violations:
                if smooth_step and _soft_turn_limits(
                    solver, x, result, chains, smooth_step, limited, worst
                ):
                    continue
                if not solver.VerifySolution(1e-6, False):
                    return None, "numerical_error"
                return result, "feasible"
            if smooth_step:
                # The feasible first pass is retained if these joint choices conflict.
                for path in violations:
                    if path[1] in fixed:
                        return None, "numerical_error"
                    fixed.add(path[1])
                    sign, t = next(_turn_choices(path, result))
                    for i, (a, b) in enumerate(pairwise(path)):
                        solver.Add((sign if i < t else -sign) * (x[b] - x[a]) >= 0)
                continue
            bad = violations[0]
            if any(bad is path for path, _, _ in stack):
                return None, "numerical_error"
            steps = [solver.Add(x[b] - x[a] >= 0) for a, b in pairwise(bad)]
            stack.append((bad, steps, _turn_choices(bad, result)))
        elif status == solver.INFEASIBLE and smooth_step:
            return None, "pattern_conflict"
        elif status != solver.INFEASIBLE:
            return None, "time_limit" if status == solver.NOT_SOLVED else "solver_error"

        while stack:
            _, steps, choices = stack[-1]
            choice = next(choices, None)
            if choice is not None:
                sign, t = choice
                for i, step in enumerate(steps):
                    right = (i < t) == (sign > 0)
                    step.SetBounds(0 if right else -infinity, infinity if right else 0)
                break
            for step in steps:
                step.SetBounds(-infinity, infinity)
            stack.pop()
        else:
            return None, "infeasible"


def _obstacles(h, nodes):
    # Each expanded edge joins adjacent layers. Only the nearest real node
    # on either side of each endpoint can be the first circle hit.
    graph = h.graph()
    for layer in h.layers:
        for side in (-1, 1):
            neighbor = None
            for u in layer[::-side]:
                if neighbor is not None:
                    for v in graph.neighbours(u):
                        height = abs(nodes[v].pos.y - nodes[u].pos.y)
                        if height:
                            yield u, v, neighbor, side, height, nodes[neighbor].size
                if not graph.is_dummy_node(u):
                    neighbor = u


def _refine(args, nodes, result, report, deadline):
    _, chains, *_ = args
    baseline = polyline_quality(_visible_chains(chains, nodes, result))
    report.update(before_smoothing=baseline, smoothing="skipped")
    if baseline["max_turn_deg"] <= 1e-7:
        return result
    step = abs(nodes[chains[0][1]].pos.y - nodes[chains[0][0]].pos.y)
    if not step or any(
        abs(abs(nodes[b].pos.y - nodes[a].pos.y) - step) > 1e-7
        for path in chains for a, b in pairwise(path)
    ):
        return result
    candidate, reason = solve_positions(*args, smooth_step=step, deadline=deadline)
    if candidate is None:
        report["smoothing"] = reason
        return result
    quality = polyline_quality(_visible_chains(chains, nodes, candidate))
    if (all(quality[k] <= baseline[k] + 1e-9 for k in baseline)
            and any(quality[k] < baseline[k] - 1e-9 for k in baseline)):
        report["smoothing"] = "applied"
        return candidate
    report["smoothing"] = "no_improvement"
    return result


def position_chains(positioning, h, long_edges, origin, width):
    nodes = positioning.nodes
    canvas = positioning.canvas_config
    diagnostics = positioning.canvas_diagnostics
    demands = positioning.layer_demand(h)
    factors = ellipse_factors(len(demands))
    capacity = max(d["R"] / f for d, f in zip(demands, factors))
    fixed = canvas is not None and canvas.mode == "fixed"
    reference = canvas.width if fixed else capacity
    scale = canvas.max_width_scale if canvas and canvas.max_width_scale is not None else 2.0
    limit = reference if fixed else reference * scale
    # Use the same layer/slot order as the hull checks for reproducible branching.
    order = {u: i for i, u in enumerate(u for row in h.layers for u in row)}
    chains = sorted((edge.path for edge in long_edges), key=lambda p: (order[p[0]], p[1]))
    initial = {u: nodes[u].pos.x - origin for row in h.layers for u in row}
    before = sum(_extra_turns(initial[u] for u in path) for path in chains)
    obstacles = list(_obstacles(h, nodes))
    result, signs, joint = joint_positions(
        demands, chains, factors, max(capacity, reference), limit, obstacles, monotonic() + 90
    )
    report = {"status": "feasible", "chains": len(chains), "zigzags_before": before,
              "capacity_width": capacity, "width_limit": limit, "joint": joint}
    if result is None:
        reason = joint["status"]
        report["status"] = "infeasible" if reason == "capacity_infeasible" else reason
        positioning.conflicts.append({"type": "turn_positioning", "status": reason})
        return width, report
    selected = joint["width"]
    # Keep the existing compact layout as the movement reference, centered in the ellipse.
    centered = {u: value + (selected - width) / 2 for u, value in initial.items()}
    args = demands, chains, centered, selected, obstacles, signs
    deadline = monotonic() + 20
    compact, status = solve_positions(*args, deadline=deadline)
    if compact is not None:
        result = compact
    report["compaction"] = status
    result = _refine(args, nodes, result, report, deadline)
    for u, value in result.items():
        nodes[u].pos.x = origin + value
    diagnostics["original_canvas"]["width"] = reference
    diagnostics["expanded_canvas"]["width"] = selected
    diagnostics["width_expansion_applied"] = selected > reference + EPS
    positioning.target_widths = [selected * f for f in factors]
    positioning._record_horizontal_diagnostics(
        h, demands, positioning.target_widths, origin + selected / 2, positioning.conflicts,
    )
    return selected, report
