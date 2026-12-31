"""Fixed-order horizontal positioning and smoothing of single-turn chains."""

from collections import defaultdict
from itertools import pairwise
from math import atan, atan2, degrees, hypot, radians, sin, sqrt, tan
from time import monotonic

from crossing.convexity import EPS, ellipse_factors, envelopes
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


def align_terminal_order(h):
    """Keep single-branch vertical columns in one order across all shared layers."""
    rows = [{"objects": h.layers[k]} for k in (0, -1)]
    _terminal_constraints(h, rows)
    # Two vertical paths can share a real node. Contract all equality constraints.
    column = {}
    members = {}
    for row in rows:
        for group in row.get("terminal_groups", ()):
            if len(group) != 1:
                continue
            path = group[0]
            key = path[0]
            nodes = set(path)
            for other in {column[u] for u in path if u in column}:
                nodes.update(members.pop(other))
            members[key] = nodes
            column.update(dict.fromkeys(nodes, key))

    result = {"columns": len(members), "changed_layers": [], "conflicting_pairs": []}
    # Prefer the order seen on most shared layers. Process the strongest
    # preferences first, without introducing a cycle between columns.
    layers = [[v for v in row if v in column] for row in h.layers]
    votes = defaultdict(int)
    for k, locked in enumerate(layers):
        keys = [column[v] for v in locked]
        if len(set(keys)) != len(keys):
            result["conflict_layer"] = k + 1
            return result
        for i, a in enumerate(keys):
            for b in keys[i + 1:]:
                votes[a, b] += 1
    before = {key: set() for key in members}
    after = {key: set() for key in members}
    for a, b in sorted(votes, key=lambda p: votes.get(p[::-1], 0) - votes[p]):
        if b in before[a]:
            result["conflicting_pairs"].append((b, a))
            continue
        if b in after[a]:
            continue
        left, right = before[a] | {a}, after[b] | {b}
        for v in left:
            after[v].update(right)
        for v in right:
            before[v].update(left)

    n = len(h.layers)
    proposed = {}
    for k, locked in enumerate(layers):
        row = h.layers[k]
        target = sorted(locked, key=lambda v: len(before[column[v]]))
        if target == locked:
            continue
        # Move only the offending nodes. Preserve the relative order of all
        # other objects, including real nodes between the vertical chains.
        updated = row[:]
        for a, b in reversed(list(pairwise(target))):
            if updated.index(a) > updated.index(b):
                updated.remove(a)
                updated.insert(updated.index(b), a)
        protected = h.ellipse_contour and (
            0 < k < n - 1 or row[0] in h.contour_terminals
        )
        if protected and (
            updated[0] != row[0] or updated[-1] != row[-1]
        ):
            result["conflict_layer"] = k + 1
            return result
        proposed[k] = updated
    if proposed:
        for k, updated in proposed.items():
            h.layers[k][:] = updated
        h.update_all_nodes_pos()
        result["changed_layers"] = sorted(k + 1 for k in proposed)
    return result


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
        row["contour"] = (edge, pad, sqrt(ratio**2 + (1 - ratio**2) * (f / edge)**2))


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
        row["contour"] = (ratio,pad,f)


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
        margin = width * ((1 - factor) / 2) if factor < 1 and not row.get("circular") else 0
        solver.Add(x[ids[0]] >= margin + row["b_left"] + q[0] / 2)
        solver.Add(x[ids[-1]] <= width - margin - row["b_right"] - q[-1] / 2)
        if "contour" in row:
            edge, pad, ratio = row["contour"]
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


def _terminal_width_check(demands, factors, limit):
    """Lower bound without convexity or obstacle constraints, for failed layouts."""
    from ortools.linear_solver import pywraplp

    solver = pywraplp.Solver.CreateSolver("GLOP")
    if solver is None:
        return {"status": "solver_unavailable"}
    width, _ = _positioning_model(solver, demands, factors, 0, solver.infinity())
    solver.Minimize(width)
    solver.SetTimeLimit(3000)
    status = solver.Solve()
    if status == solver.INFEASIBLE:
        return {"status": "infeasible"}
    if status != solver.OPTIMAL or not solver.VerifySolution(1e-6, False):
        return {"status": "undetermined"}
    minimum = width.solution_value()
    return {"status": "exceeds_limit" if minimum > limit + EPS else "fits",
            "minimum": minimum, "limit": limit}


def _slot_intervals(rows, factors, limit, widths, reduced=None):
    """Necessary x bounds at the trial width. Unassigned slots keep only free order."""
    columns = [g[0] for d in rows for g in d.get("terminal_groups", ()) if len(g) == 1]
    lo = dict.fromkeys(widths, 0.)
    hi = dict.fromkeys(widths, limit)
    sequences = []
    for k, (row, factor) in enumerate(zip(rows, factors)):
        ids, gap = row["objects"], row["g_min"]
        a, b = ids[0], ids[-1]
        margin = 0 if row.get("circular") else limit * (1 - factor) / 2
        lo[a] = margin + row["b_left"] + widths[a] / 2
        hi[b] = limit - margin - row["b_right"] - widths[b] / 2
        if "contour" in row:
            edge, pad, ratio = row["contour"]
            radius = (limit * edge / 2 - pad) * ratio
            lo[a] = hi[a] = limit / 2 - radius
            lo[b] = hi[b] = limit / 2 + radius
        elif row.get("anchor"):
            hi[a], lo[b] = lo[a], hi[b]
        if reduced and len(reduced[k]["objects"]) < len(ids):
            fixed = reduced[k]["objects"]
            locked = set(fixed)
            sequences.append((fixed, gap))
            ids = [a, *(v for v in ids if v not in locked), b]
        sequences.append((ids, gap))

    # Each pass can propagate through one more shared vertical column.
    for _ in range(min(32, len(columns) + 1)):
        for ids, gap in sequences:
            for a, b in pairwise(ids):
                lo[b] = max(lo[b], lo[a] + gap + (widths[a] + widths[b]) / 2)
            for b, a in pairwise(reversed(ids)):
                hi[a] = min(hi[a], hi[b] - gap - (widths[a] + widths[b]) / 2)
        changed = False
        for path in columns:
            left, right = max(map(lo.get, path)), min(map(hi.get, path))
            for v in path:
                if lo[v] < left or hi[v] > right:
                    lo[v], hi[v] = left, right
                    changed = True
        if not changed:
            break
    return {v: (lo[v], hi[v]) for v in widths}


def _slot_hulls(intervals, chains):
    """Intersect necessary bounds for forced signs, keeping both signs when possible."""
    conflicts = []
    original = intervals.copy()
    for path in chains:
        pos, neg, left, right = envelopes([original[v] for v in path])
        if min(pos, neg) > 1e-6:
            conflicts.append((path[0], path[-1], pos, neg))
        elif max(pos, neg) > 1e-6:
            for i, v in enumerate(path):
                lo, hi = intervals[v]
                intervals[v] = (max(lo, right[i]), hi) if pos > neg else (lo, min(hi, left[i]))
    return conflicts


def _side_events(demands, reduced, chains, coords, widths, intervals):
    """Index common layers and sides forced by fixed order or gap capacity."""
    membership = defaultdict(list)
    for index, path in enumerate(chains):
        for v in path:
            membership[v].append(index)
    columns = {v: group[0][0] for row in demands for group in row.get("terminal_groups", ())
               if len(group) == 1 for v in group[0]}
    events, slots = [], []
    for row, anchors in zip(demands, reduced):
        locked = anchors["objects"]
        fixed = set(locked)
        pos = {u: i for i, u in enumerate(row["objects"])}
        free = {u: i for i, u in enumerate(v for v in pos if v not in fixed)}
        gap = row["g_min"]

        # Pack from each end to bound the free prefix at every column.
        def pack(order, nodes):
            counts = {order[0]: 0}
            i = 0
            for a, b in pairwise(order):
                room = abs(coords[b] - coords[a]) - gap - (widths[a] + widths[b]) / 2
                while i < len(nodes) and widths[nodes[i]] + gap <= room + 1e-6:
                    room -= widths[nodes[i]] + gap
                    i += 1
                counts[b] = i
            return counts

        upper = pack(locked, list(free))
        right = pack(locked[::-1], list(reversed(free)))
        layer, limits = [], {}
        for b in locked[1:-1]:
            low, high = len(free) - right[b], upper[b]
            for v, t in free.items():
                spacing = gap + (widths[b] + widths[v]) / 2
                if intervals[v][0] + spacing > intervals[b][1] + 1e-6:
                    high = min(high, t)
                if intervals[b][0] + spacing > intervals[v][1] + 1e-6:
                    low = max(low, t + 1)
            if low > high:
                return None, None
            limits[b] = (low, high)
        slots.append(limits)
        for b in locked:
            if b not in columns:
                continue
            low, high = limits.get(b, (len(free) - right[b], upper[b]))
            for v in pos:
                if v == b:
                    continue
                t = free.get(v)
                forced = pos[v] < pos[b] if t is None else (
                    True if t < low else False if t >= high else None)
                for index in membership.get(v, ()):
                    layer.append(((columns[b], index), b, v, t, forced))
        events.append(layer)
    return events, slots


def _side_sweep(events, order, pos, slots=None):
    """Reserve forced crossings and allow one horizontal reversal across all columns."""
    future = {}
    costs = {}
    for k in reversed(order):
        for key, _, _, _, forced in events[k]:
            costs[k, key] = future.get(key, (0, 0))
            if forced is not None:
                n = costs[k, key][forced]
                future[key] = (n + forced, n + (not forced))

    history = {}
    # Every column crossing reveals the horizontal direction of the same chain.
    direction = {}
    turned = set()
    for k in order:
        bounds = slots[k].copy() if slots else {}
        for key, b, _, t, forced in events[k]:
            last, used = history.get(key, (None, 0))
            chain = key[1]
            sides = []
            for s in (False, True):
                change = last is not None and last != s
                remaining = costs[k, key][s]
                if (forced is not None and forced != s) or used + change + remaining > 2:
                    continue
                # Crossings of one column alternate directions. Include the
                # approach direction observed at any other column of this chain.
                crossings = change + remaining
                if crossings:
                    first = s if change else not s
                    reversals = crossings - 1 + (direction.get(chain, first) != first)
                    if reversals + (chain in turned) > 1:
                        continue
                sides.append(s)
            if not sides:
                yield k, None
                return
            if t is not None and len(sides) == 1:
                lo, hi = bounds.get(b, (0, float("inf")))
                bounds[b] = (max(lo, t + 1), hi) if sides[0] else (lo, min(hi, t))
        yield k, bounds
        for key, b, v, _, _ in events[k]:
            side = pos[v] < pos[b]
            last, used = history.get(key, (side, 0))
            history[key] = side, used + (side != last)
            if side != last:
                chain = key[1]
                if direction.get(chain, side) != side:
                    turned.add(chain)
                direction[chain] = side


def _fill_terminal_gaps(row, locked, x, width, gap, pos, adj, bounds=None):
    """Place prefixes of the ordered free nodes between consecutive fixed columns."""
    from heapq import heappop, heappush

    fixed = set(locked)
    free = [v for v in row if v not in fixed]
    if not free:
        return row
    prefix = [0.]
    for v in free:
        prefix.append(prefix[-1] + gap + width[v])
    states = {0: (0, 0)}
    trace = []
    for a, b in zip(locked, locked[1:]):
        room = x[b] - x[a] - gap - (width[a] + width[b]) / 2
        if room < -1e-6:
            return None
        # State j means j free nodes precede b. Keep the cheapest preceding
        # state i whose contiguous slice [i:j] still fits this gap.
        heap = []
        next_states = {}
        previous = {}
        delta = 0
        lo, hi = (bounds or {}).get(b, (0, len(free)))
        for j, total in enumerate(prefix):
            if j in states:
                heappush(heap, (states[j], j))
            while heap and total - prefix[heap[0][1]] > room + 1e-6:
                heappop(heap)
            if j:
                # Changing from j-1 to j swaps just b and the next free node.
                v = free[j - 1]
                for near in adj:
                    for u in near[b]:
                        for w in near[v]:
                            delta += (pos[u] < pos[w]) - (pos[u] > pos[w])
            if heap and lo <= j <= hi:
                (cross, move), prev = heap[0]
                next_states[j] = cross + delta, move + abs(j + len(trace) + 1 - pos[b])
                previous[j] = prev
        trace.append(previous)
        states = next_states
    j = len(free)
    if j not in states:
        return None
    new = []
    for b, previous in zip(locked[:0:-1], reversed(trace)):
        new.append(b)
        new.extend(reversed(free[previous[j]:j]))
        j = previous[j]
    return [locked[0], *reversed(new)]


def _chain_slots(row, v, coords, widths, move):
    ids = row["objects"]
    if v in coords:
        return [(ids.index(v), coords[v], coords[v])]
    rest = [u for u in ids if u != v]
    gap = row["g_min"]
    left = {}
    edge = 0
    for i, u in enumerate(rest[:-1], 1):
        if u in coords:
            edge = coords[u] + widths[u] / 2
        else:
            edge += gap + widths[u]
        left[i] = edge + gap + widths[v] / 2
    slots = []
    for i in range(len(rest) - 1, 0, -1):
        u = rest[i]
        if u in coords:
            edge = coords[u] - widths[u] / 2
        else:
            edge -= gap + widths[u]
        right = edge - gap - widths[v] / 2
        if left[i] <= right + 1e-6 and (move or i == ids.index(v)):
            slots.append((i, left[i], max(left[i], right)))
    return slots


def _chain_reinsert(rows, path, rank, coords, widths, limit, deadline):
    """Find a single-convexity x sequence in the union of each layer's slots."""
    from ortools.linear_solver import pywraplp

    options = [_chain_slots(rows[rank[v]], v, coords, widths, 0 < i < len(path) - 1)
               for i, v in enumerate(path)]
    if not all(options):
        return None
    spans = [(slots[-1][1], slots[0][2]) for slots in options]
    pos, neg, _, _ = envelopes(spans)
    if min(pos, neg) > 1e-6:
        return None
    solver = pywraplp.Solver.CreateSolver("SCIP")
    if solver is None:
        return None
    x = [solver.NumVar(lo, hi, "") for lo, hi in spans]
    for v, z, slots in zip(path, x, options):
        old = rows[rank[v]]["objects"].index(v)
        end = slots[-1][2]
        for i, lo, hi in reversed(slots):
            if lo > end + 1e-6:
                side = solver.BoolVar("")
                solver.Add(z <= end + limit * side)
                solver.Add(z >= lo - limit * (1 - side))
            end = max(end, hi)
            if i == old:
                cost = solver.NumVar(0, limit, "")
                solver.Add(cost >= z - hi)
                solver.Add(cost >= lo - z)
                solver.Objective().SetCoefficient(cost, 1)
    sign = solver.BoolVar("")
    for a, b, c in zip(x, x[1:], x[2:]):
        solver.Add(a - 2 * b + c >= -2 * limit * (1 - sign))
        solver.Add(a - 2 * b + c <= 2 * limit * sign)
    ms = int((deadline - monotonic()) * 1000)
    if ms <= 0:
        return None
    solver.SetSolverSpecificParametersAsString("limits/solutions = 1")
    solver.SetTimeLimit(ms)
    if solver.Solve() not in (solver.OPTIMAL, solver.FEASIBLE):
        return None
    if not solver.VerifySolution(1e-5, False):
        return None
    trial = list(rows)
    for v, z, slots in zip(path, x, options):
        k = rank[v]
        ids = list(rows[k]["objects"])
        old = ids.index(v)
        value = z.solution_value()
        valid = [i for i, lo, hi in slots if lo - 1e-5 <= value <= hi + 1e-5]
        if not valid:
            return None
        i = min(valid, key=lambda j: abs(j - old))
        if i != old:
            ids.insert(i, ids.pop(old))
            trial[k] = dict(rows[k], objects=ids, q=[widths[u] for u in ids])
    return trial


def _repair_slot_chains(rows, chains, factors, limit, widths, coords, conflicts, deadline, report):
    """Keep the column coordinates and other nodes' order. Only move virtual interiors."""
    rank = {v: k for k, row in enumerate(rows) for v in row["objects"]}
    report["initial_conflicts"] = len(conflicts)
    moves = report["reinserted"] = []
    bad = {(a, b) for a, b, _, _ in conflicts}
    for path in sorted(chains, key=len, reverse=True):
        if monotonic() >= deadline:
            break
        if (path[0], path[-1]) not in bad:
            continue
        trial = _chain_reinsert(rows, path, rank, coords, widths, limit,
                                min(deadline, monotonic() + 1.5))
        if trial is None:
            continue
        bounds = _slot_intervals(trial, factors, limit, widths)
        remaining = _slot_hulls(bounds, chains)
        if len(remaining) >= len(conflicts):
            continue
        if min(envelopes([bounds[v] for v in path])[:2]) > 1e-6:
            continue
        moves.append((path[0], path[-1], sum(a is not b for a, b in zip(rows, trial))))
        rows, conflicts = trial, remaining
        bad = {(a, b) for a, b, _, _ in conflicts}
        if not bad:
            break
    return rows, conflicts


def _terminal_slots(demands, factors, limit, graph, deadline, chains, info=None):
    """Find shared column positions, then reinsert just those columns in each layer."""
    from ortools.linear_solver import pywraplp

    fixed = {v for row in demands for group in row.get("terminal_groups", ())
             for path in group for v in path}
    widths = {u: q for row in demands for u, q in zip(row["objects"], row["q"])}
    layers = [row["objects"] for row in demands]
    pos = {u: i for layer in layers for i, u in enumerate(layer)}
    reduced = []
    for k, (d, row) in enumerate(zip(demands, layers)):
        if k in (0, len(layers) - 1) or len(row) <= 2:
            reduced.append(d)
        else:
            anchors = [row[0], *(u for u in row[1:-1] if u in fixed), row[-1]]
            reduced.append(dict(d, objects=anchors, q=[widths[u] for u in anchors]))

    solver = pywraplp.Solver.CreateSolver("GLOP")
    if solver is None:
        return None, "solver_unavailable"
    _, x = _positioning_model(solver, reduced, factors, limit, limit)
    # Preserve space for the current occupants where possible. Only this
    # reservation is soft. The final DP and full geometry use the actual gaps.
    for row, d in zip(layers, reduced):
        gap = d["g_min"]
        for a, b in pairwise(d["objects"]):
            if pos[b] == pos[a] + 1:
                continue
            need = gap + (widths[a] + widths[b]) / 2
            need += sum(widths[u] + gap for u in row[pos[a]+1:pos[b]])
            shortage = solver.NumVar(0, solver.infinity(), "")
            solver.Add(x[b] - x[a] + shortage >= need)
            solver.Objective().SetCoefficient(shortage, 1)
    remaining = int((deadline - monotonic()) * 1000)
    if remaining <= 0:
        return None, "time_limit"
    solver.SetTimeLimit(remaining)
    status = solver.Solve()
    if status == solver.INFEASIBLE:
        return None, "column_infeasible"
    if status != solver.OPTIMAL or not solver.VerifySolution(1e-6, False):
        return None, "undetermined"

    coords = {v: var.solution_value() for v, var in x.items()}
    adj = [{u: neighbors(u) for u in pos}
           for neighbors in (graph.out_neighbours, graph.in_neighbours)]
    intervals = _slot_intervals(demands, factors, limit, widths, reduced)
    conflicts = _slot_hulls(intervals, chains)
    if conflicts:
        if info is not None:
            info.update(conflict_count=len(conflicts), conflict_examples=conflicts[:5])
        return None, "interval_conflict"
    events, slots = _side_events(demands, reduced, chains, coords, widths, intervals)
    if events is None:
        return None, "interval_conflict"
    candidate = None
    order = range(len(layers))
    for sweep, neighbors in ((order, adj[1]), (order[::-1], adj[0])):
        sweep_info = {}
        if info is not None:
            name = "forward" if sweep.step > 0 else "reverse"
            info.setdefault("sweeps", {})[name] = sweep_info
        trial = list(candidate or demands)
        pos = {v: i for row in trial for i, v in enumerate(row["objects"])}
        for k, bounds in _side_sweep(events, sweep, pos, slots):
            if monotonic() >= deadline:
                return None, "time_limit"
            if bounds is None:
                status = "side_infeasible"
                sweep_info.update(status=status, layer=k + 1)
                break
            row = trial[k]
            updated = _fill_terminal_gaps(row["objects"], reduced[k]["objects"],
                                          coords, widths, row["g_min"], pos, (neighbors,), bounds)
            if updated is None:
                status = "no_slot"
                sweep_info.update(status=status, layer=k + 1)
                break
            trial[k] = dict(row, objects=updated, q=[widths[v] for v in updated])
            pos.update((v, i) for i, v in enumerate(updated))
        else:
            conflicts = _slot_hulls(_slot_intervals(trial, factors, limit, widths), chains)
            if conflicts and candidate is None:
                trial, conflicts = _repair_slot_chains(
                    trial, chains, factors, limit, widths, coords, conflicts,
                    min(deadline - 1, monotonic() + 8), sweep_info)
            if monotonic() >= deadline:
                return None, "time_limit"
            sweep_info.update(status="interval_conflict" if conflicts else "candidate",
                              conflict_count=len(conflicts))
            if conflicts:
                continue
            candidate = trial
    if candidate is None:
        if conflicts:
            if info is not None:
                info.update(conflict_count=len(conflicts), conflict_examples=conflicts[:5])
            return None, "interval_conflict"
        return None, status
    return candidate, "candidate"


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


def _obstacles(h, nodes, layers=None):
    # Each expanded edge joins adjacent layers. Only the nearest real node
    # on either side of each endpoint can be the first circle hit.
    graph = h.graph()
    for layer in h.layers if layers is None else layers:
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


def _vertical_conflicts(demands, chains):
    """A single-convexity chain can change sides of a vertical line at most twice."""
    pos = {u: (k, i) for k, row in enumerate(demands) for i, u in enumerate(row["objects"])}
    conflicts = []
    for row in demands:
        for group in row.get("terminal_groups", ()):
            if len(group) != 1:
                continue
            column = dict(pos[u] for u in group[0])
            for chain in chains:
                side = None
                runs = []
                for u in chain:
                    k, i = pos[u]
                    if k not in column or i == column[k]:
                        continue
                    if side != (i < column[k]):
                        side = i < column[k]
                        runs.append(k + 1)
                        if len(runs) == 4:
                            conflicts.append((group[0][0], chain[0], chain[-1], runs))
                            break
    return conflicts


def _retry_terminal_slots(h, nodes, demands, chains, factors, available, margin, canvas, info):
    """Try once on private rows. Commit only a fully verified joint solution."""
    from crossing.FastCrossingCounter import count_double_layer_crossings

    deadline = monotonic() + 15
    candidate, status = _terminal_slots(demands, factors, available, h.graph(), deadline, chains, info)
    info["status"] = status
    if candidate is None:
        return None
    layers = [d["objects"] for d in candidate]
    changed = [k+1 for k, row in enumerate(layers) if row != h.layers[k]]
    if not changed:
        info["status"] = "unchanged"
        return None
    info["changed_layers"] = changed
    graph = h.graph()
    info["crossings"] = sum(count_double_layer_crossings(
        a, b, [(u, v) for u in a for v in graph.out_neighbours(u)]
    ) for a, b in pairwise(layers))
    check = _terminal_width_check(candidate, factors, available)
    info["width"] = check
    if check["status"] != "fits":
        info["status"] = check["status"]
        return None

    conflicts = _vertical_conflicts(candidate, chains)
    if conflicts:
        info.update(status="vertical_conflict", conflict_count=len(conflicts),
                    conflict_examples=conflicts[:5])
        return None
    obstacles = list(_obstacles(h, nodes, layers))
    span = None
    if margin is not None:
        from positioning.CanvasConfig import WIDE_X, WIDE_Y
        span = canvas.height + (available - canvas.width) * WIDE_Y / WIDE_X
        step = span / (len(layers) - 1)
        obstacles = [(a, b, v, s, step, r) for a, b, v, s, _, r in obstacles]
    result, signs, joint = joint_positions(
        candidate, chains, factors, available, available, obstacles, deadline
    )
    info["status"] = joint["status"]
    if result is None:
        return None
    for old, new in zip(h.layers, layers):
        old[:] = new
    h.update_all_nodes_pos()
    info["accepted"] = True
    return candidate, obstacles, result, signs, joint, span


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
    arc = None
    request_arc = widescreen_margin is not None and h.ellipse_contour
    if request_arc:
        from positioning.CircularContour import circular_contour
        arc = circular_contour(demands, h.contour_terminals, reference, canvas.height)
        if arc:
            for row in demands:
                row["circular"] = True
    # Use the same layer/slot order as the hull checks for reproducible branching.
    order = {u: i for i, u in enumerate(u for row in h.layers for u in row)}
    chains = sorted((edge.path for edge in long_edges), key=lambda p: (order[p[0]], p[1]))
    initial = {u: nodes[u].pos.x - origin for row in h.layers for u in row}
    before = sum(_extra_turns(initial[u] for u in path) for path in chains)
    obstacles = list(_obstacles(h, nodes))
    started = monotonic()
    # A fixed aspect ratio permits larger feasible starts within the same scale budget.
    retry = widescreen_margin is not None and chains and (h.junction_contour or arc)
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
    if result is None and not arc and h.junction_contour and joint["status"] == "infeasible":
        # Keep the new order but release the optional ellipse if it blocks positioning.
        for row in demands:
            row.pop("contour", None)
        h.junction_contour = h.ellipse_contour = False
        result, signs, joint = joint_positions(
            demands, chains, factors, max(capacity, reference), limit, obstacles,
            started + 90, fallback_deadline=started + 180,
        )
        joint["junction_contour_released"] = True
    report = {"status": "feasible", "chains": len(chains), "zigzags_before": before,
              "capacity_width": capacity, "width_limit": limit, "joint": joint, "circular_contour": arc}
    if request_arc and not arc:
        report["contour_fallback"] = "no_arc_at_reference_size"
    if result is None:
        reason = joint["status"]
        report["status"] = "infeasible" if reason == "capacity_infeasible" else reason
        if reason == "infeasible" and any(row.get("terminal_groups") for row in demands):
            available = limit
            if widescreen_margin is not None:
                available = (reference + 2 * widescreen_margin) * 1.5 - 2 * widescreen_margin
            report["terminal_width"] = _terminal_width_check(demands, factors, available)
            if report["terminal_width"]["status"] == "exceeds_limit":
                info = report["terminal_slots"] = {"accepted": False}
                trial = _retry_terminal_slots(
                    h, nodes, demands, chains, factors, available, widescreen_margin, canvas, info
                )
                if trial is not None:
                    demands, obstacles, result, signs, joint, span = trial
                    report.update(status="feasible", initial_joint=report["joint"], joint=joint,
                                  width_limit=available)
                    if span is not None:
                        _shift_layers(positioning, demands, span - initial_span)
                        initial_span = span
        if result is None:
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
    if arc:
        arc["scale"] = diagnostics["expanded_canvas"]["height"] / canvas.height
        arc["final_height"] = arc["height"] * arc["scale"]
    positioning.target_widths = [selected * f for f in factors]
    if arc:
        for k, row in enumerate(demands):
            ids = row["objects"]
            pad = max(row["b_left"] + row["q"][0]/2, row["b_right"] + row["q"][-1]/2)
            positioning.target_widths[k] = (result[ids[-1]] - result[ids[0]] + 2*pad
                                            if "contour" in row else selected)
    positioning._record_horizontal_diagnostics(
        h, demands, positioning.target_widths, origin + selected / 2, positioning.conflicts,
    )
    return selected, report
