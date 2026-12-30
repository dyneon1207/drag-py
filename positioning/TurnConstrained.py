"""Fixed-order horizontal positioning and smoothing of single-turn chains."""

from collections import defaultdict
from itertools import pairwise
from math import atan, atan2, degrees, hypot, radians, sin, sqrt, tan
from time import monotonic

from crossing.convexity import EPS, ellipse_factors
from vec2 import cross, distance, dot, vec2


_DECOMPOSITION_MIN_CHOICES = 100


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


def _terminal_constraints(h, demands):
    """Center physical terminal rows and align their one-branch paths."""
    graph = h.graph()
    for row, terminals, adjacent in (
        (demands[0], graph.original_sources, graph.out_neighbours),
        (demands[-1], graph.original_sinks, graph.in_neighbours),
    ):
        if not terminals:
            continue
        row["centered"] = True
        groups = defaultdict(list)
        for u in row["objects"]:
            neighbors = adjacent(u)
            if u not in terminals or u in h.contour_terminals or len(neighbors) != 1:
                continue
            path = [u, neighbors[0]]
            while graph.is_dummy_node(path[-1]):
                path.append(adjacent(path[-1])[0])
            groups[path[-1]].append(path)
        row["terminal_groups"] = list(groups.values())


def _boundary_path(h, excluded, reverse, start=None, end=None, *, inner=None):
    """Find a continuous inner-layer path with the least displacement from one side."""
    paths = {}
    for k, layer in enumerate(h.layers[1:-1] if inner is None else inner, 1):
        current = {}
        for slot, u in enumerate(reversed(layer) if reverse else layer):
            if u in excluded or (k == 1 and start is not None and u != start):
                continue
            if k == 1:
                current[u] = slot, (u,)
                continue
            prev = min((paths[v] for v in h.graph().in_neighbours(u) if v in paths),
                       default=None)
            if prev is not None:
                current[u] = prev[0] + slot, prev[1] + (u,)
        paths = current
    if end is not None:
        return paths[end][1] if end in paths else ()
    return min(paths.values())[1] if paths else ()


def _terminal_contour(h, demands):
    """Trace both outer terminal chains, including their real endpoints."""
    pairs = []
    for row in (demands[0], demands[-1]):
        paths = {group[0][0]: group[0] for group in row.get("terminal_groups", ())
                 if len(group) == 1 and len(group[0]) > 2}
        a, b = row["objects"][0], row["objects"][-1]
        pairs.append((paths[a], paths[b]) if a != b and a in paths and b in paths else None)
    if not any(pairs):
        return None
    starts, ends = [(pair[0][1], pair[1][1]) if pair else (None, None) for pair in pairs]
    left = _boundary_path(h, set(), False, starts[0], ends[0])
    right = _boundary_path(h, set(left), True, starts[1], ends[1])
    if not left or not right:
        return None
    rows = [[a] + [v for v in row if v not in (a, b)] + [b]
            for a, b, row in zip(left, right, h.layers[1:-1])]
    rows = [h.layers[0][:], *rows, h.layers[-1][:]]
    terminals = set()
    for pair, k, neighbor in zip(pairs, (0, -1), (1, -2)):
        if pair:
            terminals.update(path[0] for path in pair)
        else:
            slots = {u: i for i, u in enumerate(rows[neighbor])}
            targets = {p[0]: p[1] for group in demands[k].get("terminal_groups", ()) for p in group}
            rows[k].sort(key=lambda u: slots.get(targets.get(u), h.get_pos(u)))
    return rows, terminals


def _ellipse_centers(demands, terminals, factors, capacity):
    # Truncate the same ellipse at the terminal row to leave space between endpoints.
    edge = factors[1]
    pad = max(max(r["b_left"] + r["q"][0] / 2, r["b_right"] + r["q"][-1] / 2)
              for r in demands)
    span = max(r["R"] - r["b_left"] - r["b_right"] - (r["q"][0] + r["q"][-1]) / 2
               for r in (demands[0], demands[-1]) if r["objects"][0] in terminals)
    ratio = span / max(span + demands[0]["g_min"], capacity * edge - 2 * pad, EPS)
    for i, (row, f) in enumerate(zip(demands, factors)):
        if i in (0, len(demands) - 1):
            if row["objects"][0] not in terminals:
                continue
            f = 0
        row["ellipse"] = (edge, pad, sqrt(ratio**2 + (1 - ratio**2) * (f / edge)**2))


def _width_limits(demands, factors, canvas):
    capacity = max(d["R"] / f for d, f in zip(demands, factors))
    fixed = canvas is not None and canvas.mode == "fixed"
    reference = canvas.width if fixed else capacity
    scale = canvas.max_width_scale if canvas and canvas.max_width_scale is not None else 2.0
    return capacity, reference, reference if fixed else reference * scale


def _junction_contour(h, demands):
    """Terminate the two contours at the sole neighbor of a single terminal."""
    first = 2 if len(h.layers[1]) == 1 else 1
    stop = len(h.layers) - (2 if len(h.layers[-2]) == 1 else 1)
    inner = h.layers[first:stop]
    if len(inner) < 3 or any(len(row) < 2 for row in inner):
        return False
    # A common endpoint must be connected to both sides and centered by its terminal.
    for k in (1, -2):
        if len(h.layers[k]) == 1:
            end = demands[0 if k == 1 else -1]
            if not end.get("terminal_groups") or h.graph().is_dummy_node(h.layers[k][0]):
                return False
    blocked = {v for row in (demands[0], demands[-1])
               for group in row.get("terminal_groups", ()) for p in group if len(p)>2
               for v in p[1:]}
    left = _boundary_path(h, blocked, False, inner=inner)
    right = _boundary_path(h, blocked.union(left), True, inner=inner)
    if not left or not right:
        return False
    for row, a, b in zip(inner, left, right):
        row[:] = [a] + [v for v in row if v not in (a,b)] + [b]
    for k, adj in ((0, 1), (-1, -2)):
        slots = {u:i for i,u in enumerate(h.layers[adj])}
        targets = {p[0]:p[1] for group in demands[k].get("terminal_groups", ()) for p in group}
        h.layers[k].sort(key=lambda u: slots.get(targets.get(u),h.get_pos(u)))
    h.update_all_nodes_pos()
    h.junction_contour = True
    return True


def _junction_ellipse(demands):
    first = 2 if len(demands[1]["objects"]) == 1 else 1
    stop = len(demands) - (2 if len(demands[-2]["objects"]) == 1 else 1)
    inner = demands[first:stop]
    local = ellipse_factors(len(inner)+2)[1:-1]
    outer = ellipse_factors(len(demands))[first:stop]
    ratio = min(1., min(a/b for a,b in zip(outer,local)))
    pad = max(max(r["b_left"]+r["q"][0]/2, r["b_right"]+r["q"][-1]/2)/f
              for r,f in zip(inner,local))
    for row,f in zip(inner,local):
        row["ellipse"] = (ratio,pad,f)


def arrange_contour(positioning, h, chains):
    """Prefer terminal-to-terminal contours before moving obstructing vertical branches."""
    from ortools.linear_solver import pywraplp

    if h.size() < 5:
        return False
    demands = positioning.layer_demand(h)
    _terminal_constraints(h, demands)
    if any(len(row) < 2 for row in h.layers[1:-1]):
        return _junction_contour(h, demands)
    candidate = _terminal_contour(h, demands)
    if candidate:
        rows, terminals = candidate
        for layer, row in zip(h.layers, rows):
            layer[:] = row
        h.update_all_nodes_pos()
        h.contour_terminals = terminals
        return True
    middle = h.layers[h.size() // 2]
    floating = set()
    for row in (demands[0], demands[-1]):
        for group in row.get("terminal_groups", ()):
            if len(group) != 1:
                continue
            path = group[0]
            if middle[0] in path[1:-1] or middle[-1] in path[1:-1]:
                floating.update(u for u in path[1:] if 0 < h.get_rank(u) < h.size() - 1)
    if not floating:
        return False
    left = _boundary_path(h, floating, False)
    right = _boundary_path(h, floating.union(left), True)
    if not left or not right:
        return False
    factors = ellipse_factors(len(demands))
    capacity, reference, limit = _width_limits(demands, factors, positioning.canvas_config)
    if capacity > limit + EPS:
        return False
    for row, a, b in zip(demands[1:-1], left, right):
        ids = row["objects"]
        widths = dict(zip(ids, row["q"]))
        row["objects"] = [a] + [u for u in ids if u not in (a, b)] + [b]
        row["q"] = [widths[u] for u in row["objects"]]
        row["floating"] = floating
    _anchor_contour(demands)
    solver = pywraplp.Solver.CreateSolver("SCIP")
    if solver is None:
        return False
    width, x, _ = _convex_master_model(solver, demands, chains, factors, reference, limit)
    for row in demands[1:-1]:
        ids = row["objects"]
        q = dict(zip(ids, row["q"]))
        for u in floating.intersection(ids):
            for v in ids:
                if u == v or (v in floating and v < u):
                    continue
                gap = row["g_min"] + (q[u] + q[v]) / 2
                if v == ids[0]:
                    solver.Add(x[u] >= x[v] + gap)
                elif v == ids[-1]:
                    solver.Add(x[u] <= x[v] - gap)
                else:
                    side = solver.BoolVar("")
                    solver.Add(x[u] - x[v] >= gap - (limit + gap) * side)
                    solver.Add(x[v] - x[u] >= gap - (limit + gap) * (1 - side))
    # Discourage slots that force a sharp corner on an adjacent chain.
    peak = solver.NumVar(0, 2 * limit, "")
    for path in chains:
        for a, b, c in zip(path, path[1:], path[2:]):
            bend = x[a] - 2 * x[b] + x[c]
            solver.Add(peak >= bend)
            solver.Add(peak >= -bend)
    solver.Minimize(width + peak)
    solver.SetTimeLimit(15000)
    if solver.Solve() not in (solver.OPTIMAL, solver.FEASIBLE) or not solver.VerifySolution(1e-6, False):
        return False
    for layer in h.layers[1:-1]:
        layer.sort(key=lambda u: x[u].solution_value())
    h.update_all_nodes_pos()
    return True


def _anchor_contour(demands):
    # A vertical terminal can already fix a boundary node's x through centering.
    vertical = {v for row in (demands[0], demands[-1])
                for group in row.get("terminal_groups", ()) if len(group) == 1
                for v in group[0]}
    for row in demands[1:-1]:
        ids = row["objects"]
        row["anchor"] = ids[0] not in vertical and ids[-1] not in vertical


def _row_constraints(solver, x, demands, width, factors):
    for row, factor in zip(demands, factors):
        ids, q = row["objects"], row["q"]
        if row.get("floating"):
            ids, q = zip(*((v, size) for v, size in zip(ids, q) if v not in row["floating"]))
        if not ids:
            continue
        margin = width * ((1 - factor) / 2) if factor < 1 else 0
        solver.Add(x[ids[0]] >= margin + row["b_left"] + q[0] / 2)
        solver.Add(x[ids[-1]] <= width - margin - row["b_right"] - q[-1] / 2)
        if "ellipse" in row:
            edge, pad, ratio = row["ellipse"]
            radius = (width * (edge / 2) - pad) * ratio
            solver.Add(x[ids[0]] == width * 0.5 - radius)
            solver.Add(x[ids[-1]] == width * 0.5 + radius)
        elif row.get("anchor"):
            solver.Add(x[ids[0]] == margin + row["b_left"] + q[0] / 2)
            solver.Add(x[ids[-1]] == width - margin - row["b_right"] - q[-1] / 2)
        for i, (a, b) in enumerate(pairwise(ids)):
            solver.Add(x[b] - x[a] >= row["g_min"] + (q[i] + q[i + 1]) / 2)
        if row.get("centered"):
            solver.Add(x[ids[0]] + x[ids[-1]] == width)
        for group in row.get("terminal_groups", ()):
            if len(group) == 1:
                path = group[0]
                for v in path[1:]:
                    solver.Add(x[v] == x[path[0]])
            else:
                # Distinct terminals sharing one neighbor cannot occupy the same column.
                solver.Add(x[group[0][0]] + x[group[-1][0]] == 2 * x[group[0][-1]])
                for path in group:
                    for a, b, c in zip(path, path[1:], path[2:]):
                        solver.Add(x[a] + x[c] == 2 * x[b])


def _positioning_model(solver, demands, factors, minimum, limit):
    width = solver.NumVar(min(minimum, limit), limit, "width")
    x = {u: solver.NumVar(0, limit, "") for d in demands for u in d["objects"]}
    _row_constraints(solver, x, demands, width, factors)
    return width, x


def _convex_master_model(solver, demands, chains, factors, minimum, limit):
    width, x = _positioning_model(solver, demands, factors, minimum, limit)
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
    return width, x, choices


def _solve_record(info, phase, started):
    record = {
        "round": len(info["rounds"]) + 1,
        "phase": phase,
        "status": None,
        "elapsed_ms": round((monotonic() - started) * 1000, 3),
        "width": None,
        "lower_bound": None,
        "cuts_added": 0,
    }
    info["rounds"].append(record)
    return record


def _fixed_sign_positions(demands, chains, factors, minimum, limit, obstacles,
                           signs, info, deadline):
    """Solve the continuous positioning and obstacle model for fixed convex signs."""
    from ortools.linear_solver import pywraplp

    solver = pywraplp.Solver.CreateSolver("GLOP")
    if solver is None:
        return None, {"status": "solver_unavailable"}
    # Dual simplex avoids GLOP's ABNORMAL status on degenerate obstacle cuts.
    solver.SetSolverSpecificParametersAsString(
        "use_dual_simplex: true use_preprocessing: false"
    )
    width, x = _positioning_model(solver, demands, factors, minimum, limit)
    for path in chains:
        if path[1] not in signs:
            continue
        sign = signs[path[1]]
        for a, b, c in zip(path, path[1:], path[2:]):
            solver.Add(sign * (x[a] - 2 * x[b] + x[c]) >= 0)
    solver.Minimize(width)
    while True:
        remaining = int((deadline - monotonic()) * 1000)
        if remaining <= 0:
            return None, {"status": "time_limit"}
        solver.SetTimeLimit(remaining)
        started = monotonic()
        status = solver.Solve()
        record = _solve_record(info, "obstacle", started)
        if status not in (solver.OPTIMAL, solver.FEASIBLE):
            reason = {solver.INFEASIBLE: "infeasible", solver.NOT_SOLVED: "time_limit"}
            record["status"] = reason.get(status, "solver_error")
            return None, {"status": record["status"]}
        record["status"] = "optimal" if status == solver.OPTIMAL else "feasible"
        if not solver.VerifySolution(1e-6, False):
            record["status"] = "numerical_error"
            return None, {"status": "numerical_error"}
        record["width"] = width.solution_value()
        if status == solver.OPTIMAL:
            record["lower_bound"] = record["width"]
        result = {u: v.solution_value() for u, v in x.items()}
        constraints = solver.NumConstraints()
        added = _separate_obstacles(solver, x, result, obstacles)
        record["cuts_added"] = solver.NumConstraints() - constraints
        info["total_cuts_added"] += record["cuts_added"]
        if not added:
            return result, {"status": record["status"], "width": record["width"]}


def _decomposed_positions(demands, chains, factors, minimum, limit, obstacles, deadline):
    """Choose convex signs in a master problem and check fixed signs in an LP."""
    from ortools.linear_solver import pywraplp

    solver = pywraplp.Solver.CreateSolver("SCIP")
    if solver is None:
        return None, None, {"status": "solver_unavailable"}
    solver.SetSolverSpecificParametersAsString("numerics/feastol = 1e-8")
    _, _, choices = _convex_master_model(
        solver, demands, chains, factors, minimum, limit
    )
    # Find a verified incumbent before spending the remaining budget on width.
    solver.Minimize(0)
    info = {
        "rounds": [], "binary_choices": len(choices), "total_cuts_added": 0,
        "decomposition": True, "candidates": 0, "no_good_cuts": 0,
        "lower_bound": None,
    }
    while True:
        remaining = int((deadline - monotonic()) * 1000)
        if remaining <= 0:
            return None, None, dict(info, status="time_limit")
        solver.SetTimeLimit(remaining)
        started = monotonic()
        status = solver.Solve()
        record = _solve_record(info, "master", started)
        if status not in (solver.OPTIMAL, solver.FEASIBLE):
            reason = {solver.INFEASIBLE: "infeasible", solver.NOT_SOLVED: "time_limit"}
            record["status"] = reason.get(status, "solver_error")
            return None, None, dict(info, status=record["status"])
        record["status"] = "optimal" if status == solver.OPTIMAL else "feasible"
        if not solver.VerifySolution(1e-6, False):
            record["status"] = "numerical_error"
            return None, None, dict(info, status="numerical_error")
        signs = {v: 1 if var.solution_value() > 0.5 else -1 for v, var in choices.items()}
        info["candidates"] += 1
        result, report = _fixed_sign_positions(
            demands, chains, factors, minimum, limit, obstacles, signs, info, deadline
        )
        if result is not None:
            upper = report["width"]
            info["initial_width"] = upper
            if upper <= minimum + EPS:
                return result, signs, dict(info, status="optimal", width=upper, lower_bound=minimum)
            better, directions, optimization = _optimize_width(
                demands, chains, factors, minimum, upper, obstacles, deadline,
                incumbent=(result, signs),
            )
            for item in optimization["rounds"]:
                item["round"] = len(info["rounds"]) + 1
                info["rounds"].append(item)
            info["total_cuts_added"] += optimization["total_cuts_added"]
            info["optimization_status"] = optimization["status"]
            info["lower_bound"] = optimization.get("lower_bound")
            if better is not None and optimization["width"] <= upper:
                return better, directions, dict(info, status=optimization["status"],
                                                width=optimization["width"])
            return result, signs, dict(info, status="feasible", width=upper)
        if report["status"] != "infeasible":
            return None, None, dict(info, status=report["status"])
        if not choices:
            return None, None, dict(info, status="infeasible")
        # Exclude the complete failed assignment, not just one chain's sign.
        terms = [
            1 - var if var.solution_value() > 0.5 else var
            for var in choices.values()
        ]
        solver.Add(solver.Sum(terms) >= 1)
        info["no_good_cuts"] += 1


def _decompose_after_timeout(demands, chains, factors, minimum, limit, obstacles,
                              fallback_deadline, info):
    if fallback_deadline is None:
        return None, None, dict(info, status="time_limit")
    result, signs, fallback = _decomposed_positions(
        demands, chains, factors, minimum, limit, obstacles, fallback_deadline
    )
    original_cuts = info.get("total_cuts_added", 0)
    combined = dict(info)
    combined.update({key: value for key, value in fallback.items() if key != "rounds"})
    combined["rounds"] = info.get("rounds", []) + fallback.get("rounds", [])
    for number, record in enumerate(combined["rounds"], 1):
        record["round"] = number
    combined["total_cuts_added"] = original_cuts + fallback.get("total_cuts_added", 0)
    combined["fallback_reason"] = "joint_time_limit"
    return result, signs, combined


def joint_positions(demands, chains, factors, minimum, limit, obstacles, deadline,
                     *, fallback_deadline=None):
    """Choose a single sign per long edge and a common ellipse width, without reordering."""
    if minimum > limit + EPS:
        return None, None, {"status": "capacity_infeasible"}
    sign_choices = sum(len(path) >= 4 for path in chains)
    if obstacles and sign_choices >= _DECOMPOSITION_MIN_CHOICES:
        return _decomposed_positions(demands, chains, factors, minimum, limit, obstacles, deadline)
    return _optimize_width(demands, chains, factors, minimum, limit, obstacles, deadline,
                           fallback_deadline=fallback_deadline)


def _optimize_width(demands, chains, factors, minimum, limit, obstacles, deadline,
                    *, fallback_deadline=None, incumbent=None):
    from ortools.linear_solver import pywraplp

    solver = pywraplp.Solver.CreateSolver("SCIP")
    if solver is None:
        return None, None, {"status": "solver_unavailable", "rounds": [], "total_cuts_added": 0}
    solver.SetSolverSpecificParametersAsString("numerics/feastol = 1e-8")
    width, x, choices = _convex_master_model(
        solver, demands, chains, factors, minimum, limit
    )
    solver.Minimize(width)
    if incumbent is not None:
        coords, signs = incumbent
        solver.SetHint([width, *x.values(), *choices.values()],
                       [limit, *(coords[u] for u in x), *(int(signs[v] > 0) for v in choices)])
    info = {"rounds": [], "binary_choices": len(choices), "total_cuts_added": 0}
    while True:
        remaining = int((deadline - monotonic()) * 1000)
        if remaining <= 0:
            return _decompose_after_timeout(
                demands, chains, factors, minimum, limit, obstacles,
                fallback_deadline, dict(info, status="time_limit"),
            )
        # Reserve time to repair a narrower assignment with the continuous obstacle LP.
        reserve = min(3000, remaining // 5) if incumbent is not None else 0
        solver.SetTimeLimit(remaining - reserve)
        started = monotonic()
        status = solver.Solve()
        record = _solve_record(info, "joint", started)
        if status not in (solver.OPTIMAL, solver.FEASIBLE):
            reason = {solver.INFEASIBLE: "infeasible", solver.NOT_SOLVED: "time_limit"}
            record["status"] = reason.get(status, "solver_error")
            if record["status"] == "time_limit":
                return _decompose_after_timeout(
                    demands, chains, factors, minimum, limit, obstacles,
                    fallback_deadline, info,
                )
            return None, None, dict(info, status=record["status"])
        record["status"] = "optimal" if status == solver.OPTIMAL else "feasible"
        if not solver.VerifySolution(1e-6, False):
            record["status"] = "numerical_error"
            return None, None, dict(info, status="numerical_error")
        if record["round"] == 1 and status == solver.OPTIMAL:
            info["convex_width"] = width.solution_value()
        record["width"] = width.solution_value()
        record["lower_bound"] = solver.Objective().BestBound()
        info["lower_bound"] = record["lower_bound"]
        signs = {v: 1 if var.solution_value() > 0.5 else -1 for v, var in choices.items()}
        result = {u: v.solution_value() for u, v in x.items()}
        constraints = solver.NumConstraints()
        added = _separate_obstacles(solver, x, result, obstacles)
        record["cuts_added"] = solver.NumConstraints() - constraints
        info["total_cuts_added"] += record["cuts_added"]
        if added:
            if incumbent is not None:
                repaired, report = _fixed_sign_positions(
                    demands, chains, factors, minimum, limit, obstacles, signs, info, deadline
                )
                if repaired is not None and report["width"] < limit - EPS:
                    return repaired, signs, dict(info, status="feasible", width=report["width"])
            continue
        return result, signs, dict(info, status=record["status"],
                                   width=record["width"], lower_bound=record["lower_bound"])


def solve_positions(demands, chains, initial, width_limit, obstacles=(), signs=None, *,
                    smooth_step=None, deadline=None):
    """Find a feasible turn pattern and minimize movement and bends within it."""
    from ortools.linear_solver import pywraplp

    solver = pywraplp.Solver.CreateSolver("GLOP")
    if solver is None:
        return None, "solver_unavailable"
    # Use the same stable dual-simplex path for compaction and smoothing.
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

    # With fixed width, maximizing the occupied span minimizes both ellipse margins.
    if signs is not None and not any(row.get("anchor") for row in demands):
        for row in demands[1:-1]:
            ids = row["objects"]
            if len(ids) > 1:
                solver.Objective().SetCoefficient(x[ids[0]], 10)
                solver.Objective().SetCoefficient(x[ids[-1]], -10)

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


def _shift_layers(positioning, demands, delta):
    for k, row in enumerate(demands):
        dy = delta * (1 - k / (len(demands) - 1))
        for u in row["objects"]:
            positioning.nodes[u].pos.y += dy
            if positioning.boxes is not None:
                positioning.boxes[u].center.y += dy


def position_chains(positioning, h, long_edges, origin, width, *, widescreen_margin=None):
    nodes = positioning.nodes
    canvas = positioning.canvas_config
    diagnostics = positioning.canvas_diagnostics
    demands = positioning.layer_demand(h)
    _terminal_constraints(h, demands)
    factors = ellipse_factors(len(demands))
    capacity, reference, limit = _width_limits(demands, factors, canvas)
    if h.junction_contour:
        _junction_ellipse(demands)
    elif h.contour_terminals:
        _ellipse_centers(demands, h.contour_terminals, factors, capacity)
    elif h.ellipse_contour:
        _anchor_contour(demands)
    # Use the same layer/slot order as the hull checks for reproducible branching.
    order = {u: i for i, u in enumerate(u for row in h.layers for u in row)}
    chains = sorted((edge.path for edge in long_edges), key=lambda p: (order[p[0]], p[1]))
    initial = {u: nodes[u].pos.x - origin for row in h.layers for u in row}
    before = sum(_extra_turns(initial[u] for u in path) for path in chains)
    obstacles = list(_obstacles(h, nodes))
    started = monotonic()
    # A fixed aspect ratio permits larger feasible starts within the same scale budget.
    retry = widescreen_margin is not None and chains and h.junction_contour
    initial_span = canvas.height if widescreen_margin is not None else None
    result, signs, joint = joint_positions(
        demands, chains, factors, max(capacity, reference), limit, obstacles,
        started + (15 if retry else 90), fallback_deadline=started + (15 if retry else 180),
    )
    if retry and result is None and joint["status"] in ("time_limit", "infeasible"):
        from positioning.CanvasConfig import WIDE_X, WIDE_Y

        attempts = [(reference, joint["status"])]
        for scale, seconds in ((1.25, 45), (1.5, 90)):
            extra = (reference + 2 * widescreen_margin) * (scale - 1)
            span = canvas.height + extra * WIDE_Y / WIDE_X
            step = span / (len(demands) - 1)
            checks = [(a, b, v, side, step, r) for a, b, v, side, _, r in obstacles]
            result, signs, joint = joint_positions(
                demands, chains, factors, reference + extra, reference + extra,
                checks, started + seconds,
            )
            attempts.append((reference + extra, joint["status"]))
            if result is not None:
                obstacles = checks
                initial_span = span
                _shift_layers(positioning, demands, span - canvas.height)
                break
        joint["scale_attempts"] = attempts
    if result is None and h.junction_contour and joint["status"] == "infeasible":
        # Keep the new order but release the optional ellipse if it blocks positioning.
        for row in demands:
            row.pop("ellipse", None)
        h.junction_contour = h.ellipse_contour = False
        result, signs, joint = joint_positions(
            demands, chains, factors, max(capacity, reference), limit, obstacles,
            started + 90, fallback_deadline=started + 180,
        )
        joint["junction_contour_released"] = True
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
    base = result
    # A slow compaction must not consume the V2 pre-smoothing budget.
    if widescreen_margin is not None and chains:
        deadline = monotonic() + 40
    result = _refine(args, nodes, result, report, deadline)
    if widescreen_margin is not None and chains:
        from positioning.TrustRegion import optimize

        result, selected, span, refinement = optimize(
            demands, chains, signs, obstacles, result, base, selected, initial_span,
            2 * widescreen_margin, reference_width=reference,
        )
        report["trust_region"] = refinement
        report["height_change"] = span - canvas.height
        diagnostics["expanded_canvas"]["height"] = span
        step = span / (len(demands) - 1)
        positioning.layer_y = [k * step for k in range(len(demands))]
        positioning.vertical_diagnostics.update(
            layer_y=positioning.layer_y, layer_gaps=[step] * (len(demands) - 1),
            selected_target_width=selected,
        )
        _shift_layers(positioning, demands, span - initial_span)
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
