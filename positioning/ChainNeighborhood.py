"""Fixed-order variable-neighborhood search for residual arc conflicts."""
from time import monotonic

from positioning.ArcDiagnostics import _cover, _virtual_slots
from positioning.CanvasConfig import WIDE_X
from positioning.TrustRegion import BAND, EPS, SAFETY, _step, _valid, evaluate, initial_sag


def neighborhoods(rows, paths, target):
    """Expand from one chain to adjacent chains, then endpoints and incident chains."""
    owner = {u: p for p, _ in paths for u in p[1:-1]}
    movable = set(target[1:-1])
    yield movable.copy()
    adjacent = set()
    for row in rows:
        ids = row["objects"]
        for i, u in enumerate(ids):
            if u in movable:
                adjacent.update(ids[max(0, i-1):i+2])
    endpoints = {target[0], target[-1]}
    for u in adjacent:
        if u in owner:
            p = owner[u]
            movable.update(p[1:-1])
            endpoints.update((p[0], p[-1]))
        else:
            endpoints.add(u)
    yield movable.copy()
    movable.update(endpoints)
    for p, _ in paths:
        if p[0] in endpoints or p[-1] in endpoints:
            movable.update(p[1:-1])
    yield movable


def _priorities(rows, paths, signs, point, d, border, errors):
    dummy = {v for p, _ in paths for v in p[1:-1]}
    slots = _virtual_slots(rows, point, WIDE_X * point.rho - border, dummy)
    targets = []
    for path, indices in paths:
        v = path[1]
        if errors.get(v, 0.) <= BAND + 1e-9:
            continue
        a = point.x[path[0]]
        q = (point.x[path[-1]] - a) / d
        bounds = [(i, (slots[path[i]][0] - a) / d - EPS,
                   (slots[path[i]][1] - a) / d + EPS) for i in indices]
        severe = errors[v] > SAFETY + 1e-9
        cover, _ = _cover(q, len(path)-1, signs[v], bounds, SAFETY if severe else BAND)
        targets.append((not severe, bool(cover), -errors[v], path))
    return [p for _, _, _, p in sorted(targets)]


def _improves(scores, metrics, values, stats, locks):
    # A local gain must survive whole-graph checks at the actual fitted geometry.
    if (metrics["sharp"] > stats["sharp"] or metrics["outside_safety"] > stats["outside_safety"]
            or metrics["arcs_outside_band"] > stats["arcs_outside_band"]
            or any(a > b + 1e-9 for a, b in zip(scores, locks))
            or any(scores[i] > values[i] + 1e-9 for i in (2, 3, 4, 5))):
        return False
    return (metrics["arcs_outside_band"] < stats["arcs_outside_band"]
            or metrics["outside_safety"] < stats["outside_safety"]
            or any(scores[i] < values[i] - 1e-8 for i in (2, 3, 5)))


def coordinate(rows, paths, signs, obstacles, point, spacing, rho0, border, locks, deadline):
    start = monotonic()
    errors = {}
    values, stats = evaluate(paths, point, spacing(point), rho0, deviations=errors)
    report = dict(initial=values, initial_count=stats["arcs_outside_band"],
                  attempts=[0]*4, gains=[0]*4, accepted=0, moves=[], reason="exhausted")
    endpoints = {p[1]: [p[0], p[-1]] for p, _ in paths}
    targets = []
    if start < deadline:
        targets = _priorities(rows, paths, signs, point, spacing(point), border, errors)
    # Use one global fallback per pass. The first three neighborhoods keep scale fixed.
    for radius in (0.6, 0.15, 0.04):
        for target in targets + [None]:
            if monotonic() >= deadline or not stats["arcs_outside_band"]:
                break
            if target is not None and errors[target[1]] <= BAND + 1e-9:
                continue
            if target is None:
                focus = max(errors, key=errors.get)
                scopes = [(3, set(point.x))]
            else:
                focus = target[1]
                scopes = enumerate(neighborhoods(rows, paths, target))
            previous = set()
            for level, movable in scopes:
                if monotonic() >= deadline or errors[focus] <= BAND + 1e-9:
                    break
                if movable == previous:
                    continue
                previous = movable
                frozen = point.x.keys() - movable
                active = [(p, idx) for p, idx in paths if not movable.isdisjoint(p)]
                protected = {v for v, a in errors.items() if a <= BAND + 1e-9}
                d = spacing(point)
                report["attempts"][level] += 1
                step = _step(rows, active, signs, obstacles, point, d, rho0, border, 3,
                             locks, radius, d, point.rho, deadline, values, protected,
                             frozen=frozen, fixed_scale=level < 3, focus=focus)
                if step is None:
                    continue
                trial = step[0]
                td = spacing(trial)
                trial.sag = point.sag.copy()
                for p, indices in active:
                    if p[1] in trial.sag:
                        trial.sag[p[1]] = initial_sag(
                            [trial.x[u] for u in p], td, signs[p[1]], indices
                        )
                if not _valid(paths, trial, td, obstacles):
                    continue
                after = {}
                scores, metrics = evaluate(paths, trial, td, rho0, deviations=after)
                if monotonic() >= deadline or not _improves(scores, metrics, values, stats, locks):
                    continue
                report["moves"].append(dict(endpoints=endpoints[focus], level=level+1, nodes=len(movable),
                                            before=errors[focus], after=after[focus]))
                report["accepted"] += 1
                report["gains"][level] += 1
                point, values, stats, errors = trial, scores, metrics, after
    if monotonic() >= deadline:
        report["reason"] = "timeout"
    elif not stats["arcs_outside_band"]:
        report["reason"] = "zero"
    report.update(final=values, final_count=stats["arcs_outside_band"],
                  outside_safety=stats["outside_safety"], elapsed=monotonic()-start)
    return point, values, stats, report
