"""Trust-region sequential LP for the V2 widescreen positioning model."""

import itertools
from dataclasses import dataclass
from math import atan, cos, hypot, pi, sin, sqrt
from time import monotonic

from ortools.linear_solver import pywraplp

from crossing.convexity import ellipse_factors
from positioning.CanvasConfig import WIDE_X, WIDE_Y

TURN = pi / 6
BAND = 0.10
WEIGHT_DELTA = 0.01
SAFETY = 0.50
MAX_SAG_RATIO = 0.50
EPS = 1e-7
NAMES = (
    "turn_peak",
    "turn_square",
    "radial_safety",
    "excess_square",
    "direction_peak",
    "radial_square",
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
    return min(MAX_SAG_RATIO * length / 2, 0.5 * n * length / (length + abs(q)))


def _radial(u, v, length, t):
    """Signed distance and implicit derivative denominator in the chord frame.

    t is signed relative sag. Rationalization avoids a singular center at zero.
    A zero denominator marks a projection outside the minor arc.
    """
    a = length * (1 - t * t)
    b = a + 4 * t * v
    if t and 2 * abs(u) * a > length * b:
        return hypot(abs(u) - length / 2, v), 0.0
    norm = hypot(4 * t * u, b)
    num = 4 * t * (u * u + v * v - length * length / 4) + 2 * a * v
    return num / (norm + length * (1 + t * t)), norm


def initial_sag(xs, d, sign, indices):
    """Bounded minimax fit of one minor arc, including both limiting shapes."""
    n = len(xs) - 1
    q = (xs[-1] - xs[0]) / d
    length = hypot(q, n)
    points = []
    for i in indices:
        x = (xs[i] - xs[0]) / d
        points.append(((q * x + n * i) / length - length / 2, (q * i - n * x) / length))

    def error(t):
        return max(abs(_radial(u, v, length, sign * t)[0]) for u, v in points)

    lo, hi = 0.0, 2 * arc_bound(q, n) / length
    best = min((error(lo), lo), (error(hi), hi))
    ratio = (sqrt(5) - 1) / 2
    a, b = hi * (1 - ratio), hi * ratio
    fa, fb = error(a), error(b)
    for _ in range(48):
        best = min(best, (fa, a), (fb, b))
        # Outside the arc sector, endpoint distance can be flat at small sag.
        # On a tie keep the larger-sag interval where the projection may enter.
        if fa < fb:
            hi, b, fb = b, a, fa
            a = hi - ratio * (hi - lo)
            fa = error(a)
        else:
            lo, a, fa = a, b, fb
            b = lo + ratio * (hi - lo)
            fb = error(b)
    return sign * best[1] * length * d / 2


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
    dl = q / length * dq
    t = 2 * s / length
    dt = (2 * ds - t * dl) / length
    yield "sag", t, dt
    ref = {0: (0.0, 0.0), n: (q, dq)}
    for i in indices:
        w, gq, gs = arc_offset(q, n, s, i / n - 0.5)
        ref[i] = (q * i / n + w, (i / n + gq) * dq + gs * ds)
        x = (xs[i] - xs[0]) / d
        delta = (dx[i] - dx[0] - x * dd) / d
        u = (q * x + n * i) / length - length / 2
        v = (q * i - n * x) / length
        r, norm = _radial(u, v, length, t)
        if norm == 0:
            z = x if u < 0 else x - q
            dr = z / r * (delta if u < 0 else delta - dq)
        else:
            du = (q * delta + x * dq - (u + length) * dl) / length
            dv = (i * dq - n * delta - v * dl) / length
            # Differentiate the rationalized circle equation, including t == 0.
            dr = (
                4 * t * u * du + (4 * t * v + length * (1 - t * t)) * dv
                + (v * (1 - t * t) - t * length - r * (1 + t * t)) * dl
                + 2 * (u * u + v * v - length * length / 4 - r * r - length * t * (v + r)) * dt
            ) / norm
        yield "arc", r, dr
        yield "horizontal", x - ref[i][0], delta - ref[i][1]
    for i in range(n):
        if i in ref and i + 1 in ref:
            z = ref[i + 1][0] - ref[i][0]
            dz = ref[i + 1][1] - ref[i][1]
            yield "direction", atan(slopes[i]) - atan(z), changes[i] / (1 + slopes[i]**2) - dz / (1 + z*z)


@dataclass
class Point:
    x: dict
    sag: dict
    rho: float


def evaluate(paths, point, d, rho0, *, deviations=None):
    turns, arcs, peaks, means, lines, sags, arc_means = [], [], [], [], [], [], []
    radial, directions, horizontal = [], [], []
    sharp = 0
    worst_arc = None
    for path, indices in paths:
        jumps, errors, angles, distances = [], [], [], []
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
                        "excess": max(0.0, a - BAND),
                    }
                distances.append(a)
                errors.append(max(0.0, a - BAND))
            elif kind == "jump":
                jumps.append(a)
            elif kind == "direction":
                directions.append(a)
            elif kind == "horizontal":
                horizontal.append(a)
            elif kind == "line":
                lines.append(a)
            else:
                sags.append(a * a)
        sharp += max(angles, default=0.0) > 1e-9
        turns.extend(angles)
        if errors:
            if deviations is not None:
                deviations[path[1]] = max(distances)
            arcs.append(max(errors))
            radial.append(sum(v * v for v in distances) / len(distances))
            arc_means.append(sum(v * v for v in errors) / len(errors))
        if jumps:
            peaks.append(max(jumps))
            means.append(sum(v * v for v in jumps) / len(jumps))
    scores = (
        max(turns, default=0.0),
        sum(v * v for v in turns),
        max(0.0, max(arcs, default=0.0) - (SAFETY - BAND)),
        sum(a * a for a in arcs) / max(1, len(arcs)),
        max(directions, default=0.0),
        sum(radial) / max(1, len(radial)),
        max(peaks, default=0.0),
        sum(means) / max(1, len(means)),
        point.rho / rho0 - 1,
        sum(lines) + sum(sags) / max(1, len(sags)),
    )
    return scores, {
        "sharp": sharp,
        "outside_safety": sum(v > SAFETY - BAND + 1e-9 for v in arcs),
        "direction_degrees": scores[4] * 180 / pi,
        "radial_mse": scores[5],
        "horizontal_peak": max(horizontal, default=0.0),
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
    lp, paths, point, d, dx, dd, sag, rho, rho0, level, radius, locks, peak, protected, weights, threshold,
    focus=None, direction_limit=None,
):
    arc, jump = [lp.NumVar(0, lp.infinity(), "") for _ in range(2)]
    direction = lp.NumVar(0, lp.infinity(), "")
    turns, means, sags, lines, excess, radial = [], [], [], [], [], []
    arc_count = max(1, len(point.sag))
    for path, indices in paths:
        v = path[1]
        jumps = []
        s = point.sag.get(v)
        ds = 0.0
        band = None
        worst = 0.0
        if s is not None:
            a, b = path[0], path[-1]
            q = (point.x[b] - point.x[a]) / d
            n = len(path) - 1
            length = hypot(q, n)
            dl = (q * (dx[b] - dx[a]) + n * n * dd) / length
            ds = length * d / 2 * sag[v] - s + s / (length * d) * dl
            if level >= 3 and (weights is not None or v not in protected):
                band = lp.NumVar(0, lp.infinity(), "")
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
                if weights is None and v in protected:
                    # Leave part of the existing slack for linearization error.
                    bound = BAND - 0.2 * max(0.0, BAND - abs(val))
                    lp.Add(expr <= bound)
                    lp.Add(expr >= -bound)
                elif level >= 2:
                    # Keep the nonlinear trial inside the locked safety band.
                    safe = SAFETY if level == 2 else SAFETY - min(0.01, 0.2 * radius**2)
                    lp.Add(arc >= expr - safe)
                    lp.Add(arc >= -expr - safe)
                    if band is not None:
                        lp.Add(band >= expr - threshold)
                        lp.Add(band >= -expr - threshold)
                        worst = max(worst, abs(val) - BAND)
                if focus is not None:
                    # Local L1 model weighted by the current radial residual.
                    a = lp.NumVar(0, lp.infinity(), "")
                    lp.Add(a >= expr)
                    lp.Add(a >= -expr)
                    excess.append((abs(val) + WEIGHT_DELTA) * a / len(indices))
                if level >= 5:
                    a = lp.NumVar(0, lp.infinity(), "")
                    lp.Add(a >= expr)
                    lp.Add(a >= -expr)
                    radial.append(square(lp, a, abs(val), radius) / len(indices))
            elif kind == "direction" and focus is not None:
                lp.Add(expr <= direction_limit)
                lp.Add(-expr <= direction_limit)
            elif kind == "direction" and level >= 4:
                lp.Add(direction >= expr)
                lp.Add(direction >= -expr)
            elif kind == "jump" and level >= 6:
                lp.Add(jump >= expr)
                lp.Add(jump >= -expr)
                if level >= 7 and locks[6] > 0:
                    a = lp.NumVar(0, lp.infinity(), "")
                    lp.Add(a >= expr)
                    lp.Add(a >= -expr)
                    jumps.append(square(lp, a, abs(val), 4 * radius))
            elif kind in ("line", "sag") and level == 9:
                a = lp.NumVar(0, lp.infinity(), "")
                lp.Add(a >= expr)
                lp.Add(a >= -expr)
                if kind == "line":
                    lines.append(a)
                else:
                    sags.append(square(lp, a, abs(val), radius))
        if band is not None:
            if focus is not None:
                excess.append((2 if v == focus else 1) * (worst + WEIGHT_DELTA) * band)
            elif weights is None:
                excess.append(square(lp, band, worst, radius))
            else:
                excess.append(weights[v] * band)
        if jumps:
            means.append(lp.Sum(jumps) / len(jumps))
    return (
        peak,
        lp.Sum(turns),
        arc,
        lp.Sum(excess) / arc_count,
        direction,
        lp.Sum(radial) / arc_count,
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
    fixed_sag=False,
    *,
    weights=None,
    threshold=BAND,
    frozen=(),
    fixed_scale=False,
    focus=None,
):
    from positioning.TurnConstrained import _row_constraints

    lp = pywraplp.Solver.CreateSolver("GLOP")
    lp.SetSolverSpecificParametersAsString("use_dual_simplex: true")
    r = 0.02 * start * radius
    rho = lp.NumVar(max(rho0, point.rho - r), min(1.5 * rho0, point.rho + r), "")
    if fixed_scale:
        rho.SetBounds(point.rho, point.rho)
    width = WIDE_X * rho - border
    dd = (rho - point.rho) * (WIDE_Y / (len(demands) - 1))
    x = {u: lp.NumVar(0, 1.5 * WIDE_X * rho0, "") for u in point.x}
    for u in frozen:
        x[u].SetBounds(point.x[u], point.x[u])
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
        if u in frozen:
            continue
        local = dx[u] - (rho - point.rho) * (WIDE_X * a / (WIDE_X * point.rho - border))
        steps.append((local, radius * d0 * (0.5 if u in dummy else 0.25)))
    sag = {}
    for path, _ in paths:
        v = path[1]
        sign = signs[v]
        for a, b, c in zip(path, path[1:], path[2:]):
            lp.Add(sign * (x[a] - 2 * x[b] + x[c]) >= 0)
        if v in point.sag:
            a, b = path[0], path[-1]
            q = (point.x[b] - point.x[a]) / d
            n = len(path) - 1
            length = hypot(q, n)
            current = 2 * abs(point.sag[v]) / (d * length)
            sg = lp.NumVar(0, MAX_SAG_RATIO, "")
            sag[v] = sign * sg
            if fixed_sag:
                lp.Add(sg == current)
                if current > 0:
                    reach = n * (1 - current**2) / (2 * current)
                    for side in (-1, 1):
                        lp.Add(side * (x[b] - x[a]) <= reach * (d + dd))
            else:
                steps.append((sg - current, 0.5 * radius / length))
                limit = n / (length + abs(q))
                for side in (-1, 1):
                    delta = (side * (x[b] - x[a]) - abs(q) * (d + dd)) / d
                    lp.Add(sg <= limit - limit / length * delta)
    for delta, bound in steps[1:]:
        lp.Add(delta <= bound)
        lp.Add(delta >= -bound)
    scores = _model_scores(
        lp, paths, point, d, dx, dd, sag, rho, rho0, level, radius, locks, peak, protected,
        weights, threshold, focus, values[4],
    )
    for i, (expr, bound) in enumerate(zip(scores, locks)):
        # Reserve a small fraction of unused tolerance for linearization error.
        current = values[i]
        reserve = 0.2 * max(0.0, bound - current)
        if 0 < i < 8:
            reserve = max(reserve, min(0.005, radius**2) * bound)
        lp.Add(expr <= bound - reserve)
    lp.Minimize(scores[level])
    # Bound the circle clearance on both sides of the current slope by secants.
    # z = horizontal run - old slope * new height; slope change is z/new height.
    dh = WIDE_Y / (len(demands) - 1)
    low = d + (rho.lb() - point.rho) * dh
    high = d + (rho.ub() - point.rho) * dh
    for u, v, w, side, _, size in obstacles:
        if fixed_scale and u in frozen and v in frozen and w in frozen:
            continue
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
    # Do not let a single degenerate LP exhaust the entire optimization budget.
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
            physical = abs(candidate.sag[v]) * height * hypot(q, len(path) - 1) / 2
            candidate.sag[v] = signs[v] * min(physical, bound)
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
    # A zero local linearization error can still leave a second-order residual.
    if level in (4, 5):
        return max(value * 1.05, 1e-5 if level == 4 else 1e-9)
    return value * 1.05 if level < 8 else value


def _reweight(demands, paths, signs, obstacles, point, spacing, rho0, border, locks,
              deadline, refit, sharp_limit):
    """Search with weighted L1, retain the best true (count, squared excess)."""
    deviations = {}
    values, stats = evaluate(paths, point, spacing(point), rho0, deviations=deviations)
    start = monotonic()
    count = stats["arcs_outside_band"]
    report = dict(delta=WEIGHT_DELTA, initial=count, attempts=0, accepted=0,
                  reason="iteration_limit")
    best = point, values, stats
    radius = 1.0
    for _ in range(20):
        if not count or radius < 0.005 or monotonic() >= deadline:
            report["reason"] = "zero" if not count else ("timeout" if monotonic() >= deadline else "stalled")
            break
        excess = {v: max(0., a - BAND) for v, a in deviations.items()}
        weights = {v: 1 / (a + WEIGHT_DELTA) for v, a in excess.items()}
        report["attempts"] += 1
        d = spacing(point)
        # Aim slightly inside the band to absorb linearization error at its edge.
        target = BAND - min(0.003, radius**2 * 0.1)
        step = _step(demands, paths, signs, obstacles, point, d, rho0, border, 3,
                     locks, radius, d, point.rho, deadline, values, set(),
                     weights=weights, threshold=target)
        if step is None or not _valid(paths, step[0], spacing(step[0]), obstacles):
            radius *= 0.5
            continue
        trial = step[0]
        refit(trial)
        after = {}
        scores, metrics = evaluate(paths, trial, spacing(trial), rho0, deviations=after)
        new_count = metrics["arcs_outside_band"]
        gain = sum(weights[v] * (excess[v] - max(0., a - BAND)) for v, a in after.items())
        if (new_count > count or metrics["sharp"] > sharp_limit
                or any(a > b + 1e-9 for a, b in zip(scores, locks))
                or (new_count == count and gain <= 1e-7)):
            radius *= 0.5
            continue
        report["accepted"] += 1
        if (new_count, scores[3]) < (count, best[1][3]):
            best = trial, scores, metrics
        point, values, deviations, count = trial, scores, after, new_count
        radius = min(1., 1.4 * radius)
    report.update(final=best[2]["arcs_outside_band"], elapsed=monotonic() - start)
    return (*best, report)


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
        if "contour" in row or row.get("anchor")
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
    point = Point(initial, {}, start_rho)
    for p, indices in paths:
        xs = [point.x[u] for u in p]
        signs.setdefault(p[1], 1 if xs[0] + xs[-1] >= 2 * xs[1] else -1)

    def refit(candidate):
        for p, indices in paths:
            if len(indices) >= 2:
                candidate.sag[p[1]] = initial_sag(
                    [candidate.x[u] for u in p], spacing(candidate), signs[p[1]], indices
                )

    refit(baseline)
    refit(point)
    base_stats = evaluate(paths, baseline, spacing(baseline), rho0)[1]
    sharp_limit = base_stats["sharp"]
    arc_limit = base_stats["arcs_outside_band"]
    values, stats = evaluate(paths, point, spacing(point), rho0)
    rejected_start = stats["sharp"] > sharp_limit or stats["arcs_outside_band"] > arc_limit
    if rejected_start:
        point = baseline
        values, stats = evaluate(paths, point, spacing(point), rho0)
    # Preserve the soft contour from pre-smoothing where no ellipse was anchored.
    demands = [dict(row) for row in demands]
    for row in demands[1:-1]:
        ids = row["objects"]
        if len(ids) > 1 and "contour" not in row and not row.get("anchor"):
            row["min_span_fraction"] = (point.x[ids[-1]] - point.x[ids[0]]) / width
    protected = set()
    for p, indices in paths:
        if p[1] not in point.sag:
            continue
        terms = geometry([point.x[u] for u in p], spacing(point), point.sag[p[1]], indices)
        if all(abs(value) <= BAND + 1e-9 for kind, value, _ in terms if kind == "arc"):
            protected.add(p[1])

    count_limit = arc_limit
    records, locks = [], []
    info = {
        "status": "completed",
        "metric": "radial",
        "base_stats": base_stats,
        "initial": values,
        "initial_stats": stats,
        "limit": sharp_limit,
        "arc_limit": arc_limit,
        "pre_smoothing_rejected": rejected_start,
        "stages": records,
    }
    # Alternate fixed relative sag coordinate steps and independent minimax fits.
    warm_level = next((i for i in range(4) if values[i] > 1e-10), None)
    schedule = list(enumerate(NAMES))
    if point.sag and warm_level is not None:
        schedule.insert(0, (warm_level, "alternating"))
    for level, name in schedule:
        warm = name == "alternating"
        active_locks = list(values[:level]) if warm else locks
        if not warm and level == 3 and stats["arcs_outside_band"]:
            point, values, stats, info["reweighted_l1"] = _reweight(
                demands, paths, signs, obstacles, point, spacing, rho0, border,
                locks, deadline, refit, sharp_limit,
            )
            count_limit = stats["arcs_outside_band"]
            # Preserve the count, not the identities of the branches within the band.
            protected.clear()
        stage_start = monotonic()
        radius = 1.0
        small = rejected = 0
        d0, start = spacing(point), point.rho
        rec = {"name": name, "attempts": 0, "accepted": 0, "reason": "iteration_limit"}
        if warm:
            info["alternating"] = rec
        else:
            records.append(rec)
        for _ in range(4 if warm else 30):
            if values[level] <= (1e-18 if level in (1, 3, 5, 7) else 1e-10):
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
                active_locks,
                radius,
                d0,
                start,
                deadline,
                values,
                protected,
                warm,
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
                    if warm or level <= 2:
                        refit(trial)
                    scores, metrics = evaluate(paths, trial, spacing(trial), rho0)
                    actual = values[level] - scores[level]
                    ratio = actual / gain
                    reason = "insufficient_gain"
                    if metrics["sharp"] > sharp_limit:
                        reason = "sharp_count"
                    elif metrics["arcs_outside_band"] > count_limit:
                        reason = "arc_count"
                        if not warm and level >= 3:
                            # Retry with a local guard after an unrestricted swap failed.
                            deviations = {}
                            evaluate(paths, point, spacing(point), rho0, deviations=deviations)
                            protected = {v for v, a in deviations.items() if a <= BAND + 1e-9}
                    elif any(v > bound + 1e-9 for v, bound in zip(scores, active_locks)):
                        reason = "locked"
                    elif level > 3 and info.get("local", {}).get("accepted") and (
                        scores[5] > info["local"]["final"][5] + 1e-9
                        or metrics["outside_safety"] > info["local"]["outside_safety"]
                    ):
                        reason = "local_quality"
                    elif ratio >= 0.1:
                        accepted = True
                        rejected = 0
                        rec["accepted"] += 1
                        small = small + 1 if actual < 1e-4 * values[level] else 0
                        point, values, stats = trial, scores, metrics
                        if not warm and level >= 3:
                            count_limit = min(count_limit, stats["arcs_outside_band"])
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
        if warm:
            rec["scores"] = values
            rec["stats"] = stats
            continue
        if level == 3 and stats["arcs_outside_band"] and rec["reason"] in (
            "stalled", "stationary_model", "iteration_limit"
        ):
            from positioning.ChainNeighborhood import coordinate

            point, values, stats, info["local"] = coordinate(
                demands, paths, signs, obstacles, point, spacing, rho0, border, locks,
                min(deadline, monotonic() + min(60., seconds * 0.30)),
            )
            if info["local"]["accepted"]:
                count_limit = min(count_limit, stats["arcs_outside_band"])
                deviations = {}
                evaluate(paths, point, spacing(point), rho0, deviations=deviations)
                protected = {v for v, a in deviations.items() if a <= BAND + 1e-9}
                rec["value"] = values[level]
        if level < len(NAMES) - 1:
            locks.append(lock(level, values[level]))
            rec["limit"] = locks[-1]
    info.update(
        count_limit=count_limit,
        final=values,
        final_stats=stats,
        scale=point.rho / rho0,
        elapsed=seconds + monotonic() - deadline,
    )
    # A minimax objective leaves slack on noncritical arcs. Diagnose the geometry
    # independently without changing the accepted sag or its straightness cost.
    fit = Point(point.x, {}, point.rho)
    refit(fit)
    _, fitted = evaluate(paths, fit, spacing(fit), rho0)
    info["refitted_arcs"] = {
        key: fitted[key]
        for key in (
            "arcs", "arcs_outside_band", "worst_arc", "arc_mean", "outside_safety",
            "direction_degrees", "radial_mse", "horizontal_peak",
        )
    }
    if fitted["arcs_outside_band"] and seconds > 0 and all("q" in row for row in demands):
        from positioning.ArcDiagnostics import diagnose

        info["diagnostics"] = diagnose(demands, paths, signs, obstacles, fit, spacing(fit), rho0, border)
    info["objectives"] = NAMES
    info["outer_size"] = (WIDE_X * point.rho, WIDE_Y * point.rho)
    info["layer_gap"] = spacing(point)
    return point.x, WIDE_X * point.rho - border, spacing(point) * count, info
