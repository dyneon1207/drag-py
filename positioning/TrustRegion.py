"""Trust-region sequential LP for the V2 widescreen positioning model."""

import itertools
from dataclasses import dataclass
from math import atan, cos, hypot, pi, sin, sqrt
from time import monotonic

from ortools.linear_solver import pywraplp

from crossing.convexity import ellipse_factors
from positioning.CanvasConfig import WIDE_X, WIDE_Y

TURN = pi / 6
EPS = 1e-7
NAMES = (
    "turn_peak",
    "turn_square",
    "arc_peak",
    "curvature_peak",
    "curvature_mean",
    "expansion",
    "straight",
)


def arc_offset(q, n, s, t):
    """Horizontal offset from chord in layer units, and derivatives in q and s."""
    length = hypot(q, n)
    k = t * t - 0.25
    b = 2 * t * q * s - n * (length / 4 - s * s / length)
    c = s * k * length**2
    root = sqrt(max(0.0, b * b - 4 * s * c))
    # Rationalized root stays finite through s == 0.
    w = 2 * c / (root - b)
    gq = (2 * t * s - n * q / length * (0.25 + (s / length) ** 2)) * w + 2 * k * q * s
    gs = w * w + (2 * t * q + 2 * n * s / length) * w + k * length**2
    return w, gq / root, gs / root


def arc_bound(q, n):
    length = hypot(q, n)
    return min(0.5 * length * (1 - 1e-8), 0.5 * n * length / (length + abs(q)))


def initial_sag(xs, d, sign, indices):
    """Minimax fit by monotonicity of the signed offset at every interior layer."""
    n = len(xs) - 1
    q = (xs[-1] - xs[0]) / d
    low, high = 0.0, arc_bound(q, n)
    for _ in range(32):
        mid = (high + low) / 2
        errors = [
            sign * ((xs[i] - xs[0]) / d - q * i / n - arc_offset(q, n, sign * mid, i / n - 0.5)[0])
            for i in indices
        ]
        if min(errors) + max(errors) > 0:
            high = mid
        else:
            low = mid
    return sign * low * d


def geometry(xs, d, sag, indices, dx=None, dd=0.0, ds=0.0):
    """Yield (kind, value, directional differential) for actual or LP coordinates."""
    n = len(xs) - 1
    if dx is None:
        dx = [0.0] * len(xs)
    slopes = [(b - a) / d for a, b in itertools.pairwise(xs)]
    changes = [(dx[i + 1] - dx[i] - p * dd) / d for i, p in enumerate(slopes)]
    last = None
    for i in range(1, n):
        a, b = slopes[i - 1 : i + 1]
        da, db = changes[i - 1 : i + 1]
        phi = atan(b) - atan(a)
        dp = db / (1 + b * b) - da / (1 + a * a)
        yield "turn", phi, dp
        if i not in indices:
            last = None
            continue
        c = a + b
        chord = hypot(2, c)
        k = 2 * sin(phi) / chord
        dk = 2 * cos(phi) / chord * dp - k * c / (chord * chord) * (da + db)
        if last is not None:
            yield "jump", k - last[0], dk - last[1]
        last = k, dk
    q = (xs[-1] - xs[0]) / d
    dq = (dx[-1] - dx[0] - q * dd) / d
    length = hypot(q, n)
    if n == 2 and indices:
        h = (slopes[0] - slopes[1]) / length
        yield "line", h, (changes[0] - changes[1]) / length - h * q / (length * length) * dq
    if sag is None:
        return
    s = sag / d
    ds = (ds - s * dd) / d
    yield "sag", s / length, ds / length - s * q / length**3 * dq
    for i in indices:
        w, gq, gs = arc_offset(q, n, s, i / n - 0.5)
        offset = (xs[i] - xs[0]) / d
        dr = (dx[i] - dx[0] - offset * dd) / d - (i / n + gq) * dq - gs * ds
        yield "arc", offset - i / n * q - w, dr


@dataclass
class Point:
    x: dict
    sag: dict
    rho: float


def evaluate(paths, point, d, rho0):
    turns, arcs, peaks, means, lines, sags, arc_means = [], [], [], [], [], [], []
    sharp = 0
    worst_arc = None
    for path, indices in paths:
        jumps, errors, angles = [], [], []
        for kind, value, _ in geometry(
            [point.x[u] for u in path], d, point.sag.get(path[1]), indices
        ):
            a = abs(value)
            if kind == "turn":
                angles.append(max(0.0, a - TURN))
            elif kind == "arc":
                if worst_arc is None or a > worst_arc["deviation"]:
                    worst_arc = {
                        "endpoints": [path[0], path[-1]],
                        "layer_offset": indices[len(errors)],
                        "deviation": a,
                        "excess": max(0.0, a - 0.1),
                    }
                errors.append(max(0.0, a - 0.1))
            elif kind == "jump":
                jumps.append(a)
            elif kind == "line":
                lines.append(a)
            else:
                sags.append(a * a)
        sharp += max(angles, default=0.0) > 1e-9
        turns.extend(angles)
        if errors:
            arcs.append(max(errors))
            arc_means.append(sum(v * v for v in errors) / len(errors))
        if jumps:
            peaks.append(max(jumps))
            means.append(sum(v * v for v in jumps) / len(jumps))
    scores = (
        max(turns, default=0.0),
        sum(v * v for v in turns),
        max(arcs, default=0.0),
        max(peaks, default=0.0),
        sum(means) / max(1, len(means)),
        point.rho / rho0 - 1,
        sum(lines) + sum(sags) / max(1, len(sags)),
    )
    return scores, {
        "sharp": sharp,
        "over_30": sum(v > 1e-9 for v in turns),
        "arc_mean": sum(arc_means) / max(1, len(arc_means)),
        "arcs": len(sags),
        "arcs_outside_band": sum(v > 1e-9 for v in arcs),
        "worst_arc": worst_arc,
        "curvature_chains": len(means),
        "singles": len(lines),
    }


def square(solver, residual, current, span):
    """Convex secants with the current value as a knot. residual is nonnegative."""
    cost = solver.NumVar(0, solver.infinity(), "")
    knots = sorted(
        {
            0.0,
            current,
            *(max(0.0, current + span * t) for t in (-1.0, -0.25, 0.05, 0.2, 0.5, 0.75, 1.0)),
        }
    )
    for a, b in itertools.pairwise(knots):
        solver.Add(cost >= (a + b) * residual - a * b)
    solver.Add(residual <= knots[-1])
    return cost


def _model_scores(
    lp, paths, point, d, dx, dd, sag, rho, rho0, level, radius, locks, peak, protected
):
    arc, jump = [lp.NumVar(0, lp.infinity(), "") for _ in range(2)]
    turns, means, sags, lines = [], [], [], []
    for path, indices in paths:
        v = path[1]
        jumps = []
        s = point.sag.get(v)
        ds = sag[v] - s if s is not None else 0.0
        for kind, val, change in geometry(
            [point.x[u] for u in path], d, s, indices, [dx[u] for u in path], dd, ds
        ):
            expr = val + change
            if kind == "turn":
                lp.Add(peak >= expr - TURN)
                lp.Add(peak >= -expr - TURN)
                if level >= 1 and locks[0] > 0:
                    a = lp.NumVar(0, lp.infinity(), "")
                    lp.Add(a >= expr - TURN)
                    lp.Add(a >= -expr - TURN)
                    turns.append(square(lp, a, max(0.0, abs(val) - TURN), 2 * radius))
            elif kind == "arc":
                if v in protected:
                    # Leave part of the existing slack for linearization error.
                    bound = 0.1 - 0.2 * max(0.0, 0.1 - abs(val))
                    lp.Add(expr <= bound)
                    lp.Add(expr >= -bound)
                elif level >= 2:
                    lp.Add(arc >= expr - 0.1)
                    lp.Add(arc >= -expr - 0.1)
            elif kind == "jump" and level >= 3:
                lp.Add(jump >= expr)
                lp.Add(jump >= -expr)
                if level >= 4 and locks[3] > 0:
                    a = lp.NumVar(0, lp.infinity(), "")
                    lp.Add(a >= expr)
                    lp.Add(a >= -expr)
                    jumps.append(square(lp, a, abs(val), 4 * radius))
            elif kind in ("line", "sag") and level == 6:
                a = lp.NumVar(0, lp.infinity(), "")
                lp.Add(a >= expr)
                lp.Add(a >= -expr)
                if kind == "line":
                    lines.append(a)
                else:
                    sags.append(square(lp, a, abs(val), radius))
        if jumps:
            means.append(lp.Sum(jumps) / len(jumps))
    return (
        peak,
        lp.Sum(turns),
        arc,
        jump,
        lp.Sum(means) / max(1, len(means)),
        rho / rho0 - 1,
        lp.Sum(lines) + lp.Sum(sags) / max(1, len(sags)),
    )


def _step(
    demands,
    paths,
    signs,
    obstacles,
    point,
    d,
    rho0,
    border,
    level,
    locks,
    radius,
    d0,
    start,
    deadline,
    values,
    protected,
):
    from positioning.TurnConstrained import _row_constraints

    lp = pywraplp.Solver.CreateSolver("GLOP")
    lp.SetSolverSpecificParametersAsString("use_dual_simplex: true")
    r = 0.02 * start * radius
    rho = lp.NumVar(max(rho0, point.rho - r), min(1.5 * rho0, point.rho + r), "")
    width = WIDE_X * rho - border
    dd = (rho - point.rho) * (WIDE_Y / (len(demands) - 1))
    x = {u: lp.NumVar(0, 1.5 * WIDE_X * rho0, "") for u in point.x}
    _row_constraints(lp, x, demands, width, ellipse_factors(len(demands)))
    for row in demands[1:-1]:
        if "min_span_fraction" in row:
            ids = row["objects"]
            lp.Add(x[ids[-1]] - x[ids[0]] >= row["min_span_fraction"] * width)
    peak = lp.NumVar(0, lp.infinity(), "")
    if not locks or not locks[0]:
        # A supporting plane of the perspective turn bound keeps 30° feasible.
        for p, _ in paths:
            for a, b, c in zip(p, p[1:], p[2:]):
                m = (point.x[c] - point.x[a]) / (2 * d)
                norm = hypot(m, 2)
                cap = (8 / norm - 2 * sqrt(3)) * (d + dd) + m / norm * (x[c] - x[a])
                lp.Add(signs[p[1]] * (x[a] - 2 * x[b] + x[c]) <= cap + (4 + m * m) * d * peak)
    dummy = {v for p, _ in paths for v in p[1:-1]}
    dx = {v: x[v] - a for v, a in point.x.items()}
    steps = [(rho - point.rho, r)]
    for u, a in point.x.items():
        local = dx[u] - (rho - point.rho) * (WIDE_X * a / (WIDE_X * point.rho - border))
        steps.append((local, radius * d0 * (0.5 if u in dummy else 0.25)))
    sag = {}
    for path, _ in paths:
        v = path[1]
        sign = signs[v]
        for a, b, c in zip(path, path[1:], path[2:]):
            lp.Add(sign * (x[a] - 2 * x[b] + x[c]) >= 0)
        if v in point.sag:
            sg = lp.NumVar(0, lp.infinity(), "")
            sag[v] = sign * sg
            steps.append((sag[v] - point.sag[v], 0.25 * d0 * radius))
            # Linearize the monotone arc bound on both sides of a vertical chord.
            a, b = path[0], path[-1]
            q = point.x[b] - point.x[a]
            n = len(path) - 1
            length = hypot(q, n * d)
            limit = arc_bound(q / d, n) * d
            derivative = -0.5 * (n * d) ** 3 / (length * (length + abs(q)) ** 2)
            for side in (-1, 1):
                lp.Add(
                    sg
                    <= (limit - derivative * abs(q)) * (1 + dd / d)
                    + derivative * side * (x[b] - x[a])
                )
    for delta, bound in steps[1:]:
        lp.Add(delta <= bound)
        lp.Add(delta >= -bound)
    scores = _model_scores(
        lp, paths, point, d, dx, dd, sag, rho, rho0, level, radius, locks, peak, protected
    )
    for i, (expr, bound) in enumerate(zip(scores, locks)):
        # Reserve a small fraction of unused tolerance for linearization error.
        current = values[i]
        reserve = 0.2 * max(0.0, bound - current)
        if 0 < i < 5:
            reserve = max(reserve, min(0.005, radius**2) * bound)
        lp.Add(expr <= bound - reserve)
    lp.Minimize(scores[level])
    # Bound the circle clearance on both sides of the current slope by secants.
    # z = horizontal run - old slope * new height; slope change is z/new height.
    dh = WIDE_Y / (len(demands) - 1)
    low = d + (rho.lb() - point.rho) * dh
    high = d + (rho.ub() - point.rho) * dh
    for u, v, w, side, _, size in obstacles:
        slope = side * (point.x[v] - point.x[u]) / d
        extent = radius * d0 + abs(slope) * r * abs(WIDE_X * d / (WIDE_X * point.rho - border) - dh)
        reach = extent / low
        if slope + reach <= 0:
            continue
        f = hypot(1, max(0.0, slope))
        z = side * (x[v] - x[u]) - slope * (d + dd)
        gap = side * (x[w] - x[u])
        for delta, denom in ((-reach, high), (reach, low)):
            rate = (hypot(1, max(0.0, slope + delta)) - f) / delta
            lp.Add(gap >= size * f + (size * rate / denom) * z)
    if monotonic() >= deadline:
        return None
    # Do not let a single degenerate LP exhaust the entire seven-stage budget.
    lp.SetTimeLimit(min(5000, max(1, int(1000 * (deadline - monotonic())))))
    status = lp.Solve()
    if status != lp.OPTIMAL or not lp.VerifySolution(1e-6, False):
        return None
    coords = {v: var.solution_value() for v, var in x.items()}
    candidate = Point(coords, {v: a.solution_value() for v, a in sag.items()}, rho.solution_value())
    # Project only the auxiliary reference arcs onto their exact legal domain.
    height = d + dd.solution_value()
    for path, _ in paths:
        v = path[1]
        if v in sag:
            q = (coords[path[-1]] - coords[path[0]]) / height
            bound = height * arc_bound(q, len(path) - 1)
            candidate.sag[v] = signs[v] * min(abs(candidate.sag[v]), bound)
    hit = any(abs(e.solution_value()) >= 0.99 * b for e, b in steps)
    return candidate, lp.Objective().Value(), hit


def _valid(paths, point, d, obstacles):
    x = point.x
    for path, _ in paths:
        if path[1] in point.sag:
            q = (x[path[-1]] - x[path[0]]) / d
            if abs(point.sag[path[1]]) > d * arc_bound(q, len(path) - 1) + EPS:
                return False
        direction = changes = 0
        for u, v in itertools.pairwise(path):
            delta = x[v] - x[u]
            if abs(delta) > EPS:
                changes += direction * delta < 0
                direction = delta
        if changes > 1:
            return False
    for u, v, w, side, _, size in obstacles:
        slope = side * (x[v] - x[u]) / d
        if slope > 0 and side * (x[w] - x[u]) < size * hypot(1, slope) - EPS:
            return False
    return True


def lock(level, value):
    if level == 0:
        return value + pi / 360 if value > 1e-9 else 0.0
    return value * 1.05 if level < 5 else value


def optimize(demands, chains, signs, obstacles, initial, base, width, height, border, seconds=120, *,
             reference_width=None):
    deadline = monotonic() + seconds
    count = len(demands) - 1
    start_rho = (width + border) / WIDE_X
    rho0 = start_rho if reference_width is None else (reference_width + border) / WIDE_X

    def spacing(p):
        return (height + WIDE_Y * (p.rho - start_rho)) / count

    boundary = {
        u
        for row in demands
        if "ellipse" in row or row.get("anchor")
        for u in (row["objects"][0], row["objects"][-1])
    }
    fixed = {
        v
        for row in demands
        for group in row.get("terminal_groups", ())
        for chain in group
        for v in chain[1:-1]
    }
    excluded = boundary | fixed
    paths = [(p, [i for i in range(1, len(p) - 1) if p[i] not in excluded]) for p in chains]
    signs = dict(signs)
    baseline = Point(base, {}, start_rho)
    sharp_limit = evaluate(paths, baseline, spacing(baseline), rho0)[1]["sharp"]
    point = Point(initial, {}, start_rho)
    rejected_start = evaluate(paths, point, spacing(point), rho0)[1]["sharp"] > sharp_limit
    if rejected_start:
        point = baseline
    # Preserve the soft contour from pre-smoothing where no ellipse was anchored.
    demands = [dict(row) for row in demands]
    for row in demands[1:-1]:
        ids = row["objects"]
        if len(ids) > 1 and "ellipse" not in row and not row.get("anchor"):
            row["min_span_fraction"] = (point.x[ids[-1]] - point.x[ids[0]]) / width
    for p, indices in paths:
        xs = [point.x[u] for u in p]
        signs.setdefault(p[1], 1 if xs[0] + xs[-1] >= 2 * xs[1] else -1)
        if len(indices) >= 2:
            point.sag[p[1]] = initial_sag(xs, spacing(point), signs[p[1]], indices)
    protected = set()
    for p, indices in paths:
        if p[1] not in point.sag:
            continue
        terms = geometry([point.x[u] for u in p], spacing(point), point.sag[p[1]], indices)
        if all(abs(value) <= 0.1 + 1e-9 for kind, value, _ in terms if kind == "arc"):
            protected.add(p[1])
    values, stats = evaluate(paths, point, spacing(point), rho0)
    arc_limit = stats["arcs_outside_band"]
    records, locks = [], []
    info = {
        "status": "completed",
        "initial": values,
        "initial_stats": stats,
        "limit": sharp_limit,
        "arc_limit": arc_limit,
        "pre_smoothing_rejected": rejected_start,
        "stages": records,
    }
    for level, name in enumerate(NAMES):
        stage_start = monotonic()
        radius = 1.0
        small = rejected = 0
        d0, start = spacing(point), point.rho
        rec = {"name": name, "attempts": 0, "accepted": 0, "reason": "iteration_limit"}
        records.append(rec)
        for _ in range(30):
            if values[level] <= (1e-18 if level in (1, 4) else 1e-10):
                rec["reason"] = "zero"
                break
            if monotonic() >= deadline:
                rec["reason"] = "timeout"
                break
            rec["attempts"] += 1
            step = _step(
                demands,
                paths,
                signs,
                obstacles,
                point,
                spacing(point),
                rho0,
                border,
                level,
                locks,
                radius,
                d0,
                start,
                deadline,
                values,
                protected,
            )
            accepted = False
            reason = "lp_failure"
            if step is not None:
                trial, predicted, hit = step
                gain = values[level] - predicted
                if -1e-10 <= gain <= 1e-12:
                    rec["reason"] = "stationary_model"
                    break
                reason = "geometry"
                if gain > 0 and _valid(paths, trial, spacing(trial), obstacles):
                    # The peak alone leaves the other sag variables underdetermined.
                    if level < 6:
                        for p, indices in paths:
                            v = p[1]
                            if v in trial.sag:
                                trial.sag[v] = initial_sag(
                                    [trial.x[u] for u in p], spacing(trial), signs[v], indices
                                )
                    scores, metrics = evaluate(paths, trial, spacing(trial), rho0)
                    actual = values[level] - scores[level]
                    ratio = actual / gain
                    reason = "insufficient_gain"
                    if metrics["sharp"] > sharp_limit:
                        reason = "sharp_count"
                    elif metrics["arcs_outside_band"] > arc_limit:
                        reason = "arc_count"
                    elif any(v > bound + 1e-9 for v, bound in zip(scores, locks)):
                        reason = "locked"
                    elif ratio >= 0.1:
                        accepted = True
                        rejected = 0
                        rec["accepted"] += 1
                        small = small + 1 if actual < 1e-4 * values[level] else 0
                        point, values, stats = trial, scores, metrics
                        if ratio < 0.25:
                            radius *= 0.5
                        elif ratio >= 0.75 and hit:
                            radius *= 1.5
            if not accepted:
                rec[reason] = rec.get(reason, 0) + 1
                small = 0
                rejected += 1
                radius *= 0.5
            if small >= 3 or rejected >= 8 or radius < 0.001:
                rec["reason"] = "stalled"
                break
        rec["value"] = values[level]
        rec["elapsed"] = monotonic() - stage_start
        if monotonic() >= deadline:
            rec["reason"] = info["status"] = "timeout"
            break
        if level < 6:
            locks.append(lock(level, values[level]))
            rec["limit"] = locks[-1]
    info.update(
        final=values,
        final_stats=stats,
        scale=point.rho / rho0,
        elapsed=seconds + monotonic() - deadline,
    )
    # A minimax objective leaves slack on noncritical arcs. Diagnose the geometry
    # independently without changing the accepted sag or its level-seven cost.
    fit = Point(point.x, {}, point.rho)
    for path, indices in paths:
        v = path[1]
        if v in point.sag:
            fit.sag[v] = initial_sag([point.x[u] for u in path], spacing(point), signs[v], indices)
    _, fitted = evaluate(paths, fit, spacing(fit), rho0)
    info["refitted_arcs"] = {
        key: fitted[key] for key in ("arcs", "arcs_outside_band", "worst_arc", "arc_mean")
    }
    info["objectives"] = NAMES
    info["outer_size"] = (WIDE_X * point.rho, WIDE_Y * point.rho)
    info["layer_gap"] = spacing(point)
    return point.x, WIDE_X * point.rho - border, spacing(point) * count, info
