"""Read-only radial feasibility probes. Only empty outer covers certify failure."""
from math import hypot
from time import monotonic

from crossing.convexity import ellipse_factors
from positioning.CanvasConfig import WIDE_X, WIDE_Y
from positioning.TrustRegion import (
    BAND, EPS, SAFETY, TURN, Point, _step, _valid, arc_bound, arc_offset,
    evaluate, geometry, initial_sag,
)


def _slots(rows, point, width):
    slots = {}
    for row, factor in zip(rows, ellipse_factors(len(rows))):
        ids, sizes = row["objects"], row["q"]
        margin = width * (1 - factor) / 2
        for i, u in enumerate(ids):
            left = ids[i - 1] if i else None
            right = ids[i + 1] if i + 1 < len(ids) else None
            lo = (point.x[left] + row["g_min"] + sizes[i - 1] / 2
                  if i else margin + row["b_left"])
            hi = (point.x[right] - row["g_min"] - sizes[i + 1] / 2
                  if right is not None else width - margin - row["b_right"])
            if row.get("centered") and (left is None or right is None):
                slots[u] = (point.x[u], point.x[u], left, right)
            else:
                slots[u] = (lo + sizes[i] / 2, hi - sizes[i] / 2, left, right)
    return slots


def _virtual_slots(rows, point, width, movable):
    """Outer x intervals with real nodes frozen and other virtual slots released."""
    result = {}
    for row, factor in zip(rows, ellipse_factors(len(rows))):
        ids, sizes = row["objects"], row["q"]
        margin = width * (1 - factor) / 2
        lo = margin + row["b_left"]
        for u, size in zip(ids, sizes):
            lo += size / 2
            if u not in movable:
                lo = point.x[u]
            result[u] = [lo, width]
            lo += size / 2 + row["g_min"]
        hi = width - margin - row["b_right"]
        for u, size in zip(reversed(ids), reversed(sizes)):
            hi -= size / 2
            if u not in movable:
                hi = point.x[u]
            result[u][1] = hi
            hi -= size / 2 + row["g_min"]
    return result


def _cover(q, n, sign, intervals, threshold, cells=64):
    """Outer cover in relative sag. Coordinates and distances use layer units."""
    length = hypot(q, n)
    step = 2 * arc_bound(q, n) / (length * cells)
    # Zero sag uses distance to the infinite line, separately from the minor arcs.
    zero = all(lo - threshold * length / n <= q * i / n <= hi + threshold * length / n
               for i, lo, hi in intervals)
    ranges = [[0., 0.]] if zero else []
    blocked = set()
    for j in range(cells):
        t = (j + 0.5) * step
        radius = length * (1 + t*t) / (4*t)
        offset = sign * (1 - t*t) / (4*t)
        cx, cy = q / 2 + n * offset, n / 2 - q * offset
        # At fixed chord projection the minor arc ordinate changes by at most
        # the sag change. The whole midpoint circle is a further relaxation.
        tol = threshold + step * length / 4 + EPS
        for i, lo, hi in intervals:
            near = hypot(max(0., lo - cx, cx - hi), i - cy)
            far = hypot(max(abs(lo - cx), abs(hi - cx)), i - cy)
            if near > radius + tol or far < radius - tol:
                blocked.add(i)
                break
        else:
            if ranges and ranges[-1][1] == j * step:
                ranges[-1][1] = (j + 1) * step
            else:
                ranges.append([j * step, (j + 1) * step])
    return ranges, sorted(blocked)


def _single(path, indices, sign, point, d, slots, obstacles, threshold):
    xs = [point.x[u] for u in path]
    n = len(path) - 1
    q = (xs[-1] - xs[0]) / d
    length = hypot(q, n)
    intervals = [(i, (slots[path[i]][0] - xs[0]) / d - EPS,
                  (slots[path[i]][1] - xs[0]) / d + EPS) for i in indices]
    cover, blocked = _cover(q, n, sign, intervals, threshold)
    result = dict(status="unknown" if cover else "infeasible", relative_sag_outer=cover,
                  excluded_at_offsets=blocked)
    if not cover:
        return result
    ratios = [2 * abs(point.sag[path[1]]) / (d * length)]
    for lo, hi in cover:
        ratios.extend(lo + (hi - lo) * j / 16 for j in range(17))
    for ratio in ratios:
        s = sign * length * ratio / 2
        trial = xs.copy()
        for i in indices:
            target = xs[0] + d * (q * i / n + arc_offset(q, n, s, i/n - 0.5)[0])
            lo, hi = slots[path[i]][:2]
            trial[i] = min(hi, max(lo, target))
        if any(sign * (a - 2*b + c) < -EPS for a, b, c in zip(trial, trial[1:], trial[2:])):
            continue
        if any((kind == "turn" and abs(v) > TURN + EPS)
               or (kind == "arc" and abs(v) > threshold + 1e-9)
               for kind, v, _ in geometry(trial, d, s*d, indices)):
            continue
        candidate = Point({**point.x, **dict(zip(path, trial))}, {path[1]: s*d}, point.rho)
        if _valid([(path, indices)], candidate, d, obstacles):
            result.update(status="feasible", witness_ratio=ratio)
            break
    return result

def _joint(rows, paths, signs, obstacles, start, gap, rho0, border, threshold, frozen,
           fixed_scale, deadline):
    """Probe joint slack without changing the accepted layout or the order."""
    def spacing(p):
        return gap + (p.rho - start.rho) * WIDE_Y / (len(rows) - 1)

    def measure(p):
        deviations = {}
        scores, stats = evaluate(paths, p, spacing(p), rho0, deviations=deviations)
        total = sum(max(0., a - threshold) for a in deviations.values())
        return total, deviations, scores, stats

    point = start
    total, deviations, scores, stats = measure(point)
    initial = total
    locks = scores[:2]
    weights = dict.fromkeys(deviations, 1.)
    attempts = accepted = 0
    for radius in (1., 0.25):
        if monotonic() >= deadline or total <= 1e-9:
            break
        attempts += 1
        d = spacing(point)
        step = _step(rows, paths, signs, obstacles, point, d, rho0, border, 3, locks,
                     radius, d, point.rho, deadline, scores, set(), weights=weights,
                     threshold=threshold, frozen=frozen, fixed_scale=fixed_scale)
        if step is None:
            continue
        trial = step[0]
        td = spacing(trial)
        if not _valid(paths, trial, td, obstacles):
            continue
        for path, indices in paths:
            if len(indices) >= 2:
                trial.sag[path[1]] = initial_sag([trial.x[u] for u in path], td,
                                                 signs[path[1]], indices)
        value, errors, trial_scores, metrics = measure(trial)
        if (value < total - 1e-9 and metrics["sharp"] <= stats["sharp"]
                and all(a <= b + 1e-9 for a, b in zip(trial_scores, locks))):
            total, deviations, scores, point = value, errors, trial_scores, trial
            accepted += 1
    return point, deviations, dict(initial=initial, final=total, attempts=attempts,
                                    accepted=accepted, scale=point.rho / rho0,
                                    status="feasible" if total <= 1e-9 else "unknown")


def diagnose(rows, paths, signs, obstacles, point, d, rho0, border, seconds=30):
    started = monotonic()
    slots = _slots(rows, point, WIDE_X * point.rho - border)
    owner = {u: (p[0], p[-1]) for p, _ in paths for u in p[1:-1]}
    real = set(point.x) - owner.keys()
    virtual = _virtual_slots(rows, point, WIDE_X * point.rho - border, set(owner))
    reports = []
    for order, threshold in enumerate((SAFETY, BAND), 1):
        report = dict(threshold=threshold, branches=[], joint={})
        reports.append(report)
        targets = {}
        for path, indices in paths:
            v = path[1]
            if v not in point.sag:
                continue
            terms = geometry([point.x[u] for u in path], d, point.sag[v], indices)
            peak, i = max(zip((abs(a) for k, a, _ in terms if k == "arc"), indices))
            if peak <= threshold + 1e-9:
                continue
            sign = signs[v]
            single = _single(path, indices, sign, point, d, slots, obstacles, threshold)
            reverse = _single(path, indices, -sign, point, d, slots, obstacles, threshold)
            adjacent = {u for j in [i, *single["excluded_at_offsets"]]
                        for u in slots[path[j]][2:] if u is not None}
            entry = dict(endpoints=[path[0], path[-1]], span=len(path)-1, deviation=peak,
                         layer_offset=i, sign=sign, D1=single, opposite_D1=reverse,
                         neighbors=sorted(adjacent & real),
                         neighboring_chains=sorted({owner[u] for u in adjacent if u in owner}))
            q = (point.x[path[-1]] - point.x[path[0]]) / d
            intervals = [(j, (virtual[path[j]][0] - point.x[path[0]]) / d - EPS,
                          (virtual[path[j]][1] - point.x[path[0]]) / d + EPS) for j in indices]
            for direction, key in ((sign, "D2"), (-sign, "opposite_D2")):
                cover, blocked = _cover(q, len(path)-1, direction, intervals, threshold)
                entry[key] = dict(relative_sag_outer=cover, excluded_at_offsets=blocked,
                                  status="unknown" if cover else "infeasible")
            targets[v] = entry
            report["branches"].append(entry)
        if not targets:
            report["status"] = "feasible"
            continue
        deadline = started + order * seconds / 2
        current = point
        for stage in ("D2", "D3", "D4"):
            gap = d + (current.rho - point.rho) * WIDE_Y / (len(rows) - 1)
            current, errors, evidence = _joint(
                rows, paths, signs, obstacles, current, gap, rho0, border, threshold,
                real if stage == "D2" else (), stage != "D4", deadline,
            )
            report["joint"][stage] = evidence
            for v, entry in targets.items():
                probe = entry.setdefault(stage, {"status": "unknown"})
                probe["deviation"] = errors[v]
                if errors[v] <= threshold + 1e-9:
                    probe["status"] = "feasible"
                elif probe["status"] == "infeasible":
                    evidence["status"] = "infeasible"
        report["status"] = report["joint"]["D4"]["status"]
        for entry in targets.values():
            stage = next((k for k in ("D1", "D2", "D3", "D4", "opposite_D1")
                          if entry[k]["status"] == "feasible"), None)
            entry["suggestion"] = stage or "further_probe"
        report["branches"].sort(key=lambda e: -e["deviation"])
    return dict(thresholds=reports, elapsed=monotonic()-started)
