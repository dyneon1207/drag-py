"""Minor circular arcs sampled only at existing layer ordinates."""
from math import hypot, sqrt, nextafter

from positioning.CanvasConfig import WIDE_X, WIDE_Y


def height_limit(dx, dy):
    if dy <= 0:
        raise ValueError("expected increasing layer ordinates")
    length = hypot(dx, dy)
    return length * dy / (2 * (length + abs(dx)))


def arc_x(start, end, y, side, height):
    x0, y0 = start
    dx, dy = end[0] - x0, end[1] - y0
    if side not in (-1, 1) or not y0 <= y <= end[1] or not 0 <= height < height_limit(dx, dy):
        raise ValueError("invalid or non-monotone arc")
    t = (y - y0) / dy
    chord = x0 + t * dx
    if not height or t in (0, 1):
        return chord
    length = hypot(dx, dy)
    # Rationalized intersection avoids cancellation near a straight chord.
    q = (length**2 / (8 * height) - height / 2) * dy / length + side * dx * (t - .5)
    v = t * (1 - t) * length**2
    return chord + side * v / (sqrt(q*q + v) + q)


def _inverse(value, target, lo, hi):
    for _ in range(52):
        mid = (lo + hi) / 2
        if value(mid) < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def height_interval(start, end, side, bounds):
    """Intersect inclusive (y, xmin, xmax) constraints. Zero denotes a chord."""
    lo = 0.
    hi = nextafter(height_limit(end[0]-start[0], end[1]-start[1]), 0.)
    for y, a, b in bounds:
        if side == -1:
            a, b = -b, -a
        def value(h):
            return side * arc_x(start, end, y, side, h)
        low, high = value(lo), value(hi)
        if a > b or high < a - 1e-8 or low > b + 1e-8:
            return None
        if low < a:
            lo = _inverse(value, a, lo, hi)
        if high > b:
            hi = _inverse(value, b, lo, hi)
    return lo, hi


def circular_contour(rows, terminals, width, span):
    """Use the existing interface widths as seeds, then replace both sides together."""
    first = 0 if rows[0]["objects"][0] in terminals else 1
    last = len(rows) - (1 if rows[-1]["objects"][0] in terminals else 2)
    if last - first < 2:
        return None
    step = span / (len(rows) - 1)
    bounds = []
    for k in range(first, last + 1):
        r = rows[k]
        a, b = r["b_left"] + r["q"][0]/2, r["b_right"] + r["q"][-1]/2
        bounds.append(((k-first)*step, (r["R"]-a-b)/2, width/2-max(a,b)))
    def endpoint(k, bound):
        y, low, high = bound
        edge, pad, ratio = rows[k].get("contour", (0, 0, 0))
        return max(low, min(high, (width*edge/2-pad)*ratio)), y
    start, end = endpoint(first, bounds[0]), endpoint(last, bounds[-1])
    interval = height_interval(start, end, 1, bounds)
    if not interval or interval[1] <= 0:
        return None
    aspect = WIDE_Y / WIDE_X
    def half_width(h):
        return max(arc_x(start, end, y, 1, h) for y, _, _ in bounds)
    # Leave a relative margin at both the straight and semicircle limits.
    limit = height_limit(end[0]-start[0], end[1])
    lo, hi = max(interval[0], limit*1e-9), min(interval[1], limit*(1-1e-9))
    if lo > hi:
        return None
    height = _inverse(half_width, end[1]/(2*aspect), lo, hi)
    for k, (y, _, _) in enumerate(bounds, first):
        # Scale with vertical center span, including the fixed border correction.
        ratio = arc_x(start, end, y, 1, height) / span
        rows[k]["contour"] = (2*aspect, aspect*width-span, ratio)
    return dict(first_layer=first+1, last_layer=last+1, height=height,
                interval=interval, span=span, endpoints=(start, end))
