"""Single-chain convex envelopes and necessary bounds shared by adjacent chains."""

from itertools import pairwise
from math import sqrt


EPS = 1e-7


def ellipse_factors(count):
    return [
        1.0 if k in (0, count - 1) else sqrt(1 - (2 * k / (count - 1) - 1) ** 2)
        for k in range(count)
    ]


def lower_hull(values):
    """Largest convex sequence below the given upper bounds, on equal layers."""
    hull = []
    for i, y in enumerate(values):
        while len(hull) >= 2:
            a, b = hull[-2], hull[-1]
            if (values[b] - values[a]) * (i - b) < (y - values[b]) * (b - a):
                break
            hull.pop()
        hull.append(i)
    result = list(values)
    for a, b in pairwise(hull):
        for i in range(a + 1, b):
            result[i] = ((b - i) * values[a] + (i - a) * values[b]) / (b - a)
    return result


def envelopes(intervals):
    lower, upper = zip(*intervals)
    left = lower_hull(upper)
    right = [-v for v in lower_hull([-x for x in lower])]
    return (max(0.0, max(a - b for a, b in zip(lower, left))),
            max(0.0, max(a - b for a, b in zip(right, upper))), left, right)


def convex_conflict(intervals):
    if len(intervals) <= 3 and all(a <= b for a, b in intervals):
        return 0.0
    positive, negative, _, _ = envelopes(intervals)
    gap = min(positive, negative)
    return gap if gap > EPS else 0.0


def propagate(layers, paths, bounds, limit=32):
    """Only tighten bounds implied by a forced sign. Stability is not feasibility."""
    rank = {u: k + 1 for k, row in enumerate(layers) for u in row}
    lower = {u: a for u, (a, _) in bounds.items()}
    upper = {u: b for u, (_, b) in bounds.items()}
    for iteration in range(1, limit + 1):
        lo, hi = lower.copy(), upper.copy()
        bad, levels = [], set()
        for path in paths:
            pos, neg, left, right = envelopes([(lo[u], hi[u]) for u in path])
            if min(pos, neg) > EPS:
                bad.append((path[0], path[-1]))
                levels.update(rank[u] for i, u in enumerate(path)
                              if lo[u] > left[i] + EPS or hi[u] < right[i] - EPS)
            elif pos > EPS:
                for u, value in zip(path, right):
                    lower[u] = max(lower[u], value)
            elif neg > EPS:
                for u, value in zip(path, left):
                    upper[u] = min(upper[u], value)
        for row in layers:
            # Differences of the original left-packed centers are minimum separations.
            for a, b in pairwise(row):
                lower[b] = max(lower[b], lower[a] + (bounds[b][0] - bounds[a][0]))
            for b, a in pairwise(reversed(row)):
                upper[a] = min(upper[a], upper[b] - (bounds[b][0] - bounds[a][0]))
        empty = {u for u in rank if lower[u] > upper[u] + EPS}
        if empty or bad:
            levels.update(rank[u] for u in empty)
            bad.extend((p[0], p[-1]) for p in paths if empty.intersection(p))
            return dict(status="conflict", rounds=iteration, layers=sorted(levels),
                        chains=sorted(set(bad)))
        if all(lower[u] <= lo[u] + EPS and upper[u] >= hi[u] - EPS for u in rank):
            return dict(status="stable", rounds=iteration)
    return dict(status="round_limit", rounds=limit)
