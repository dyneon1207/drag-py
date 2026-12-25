# coding: utf-8

"""Route-I analysis helpers: layer intervals, section pressure, contour paths and MILP."""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from graph import Hierarchy, Subgraph, vertex_t


def topological_order(g: Subgraph) -> Sequence[vertex_t]:
    """Return a topological order or raise ValueError on directed cycles."""

    nodes = list(g.get_all_nodes())
    indegree = {u: sum(v in nodes for v in g.in_neighbours(u)) for u in nodes}
    ready = [u for u in nodes if indegree[u] == 0]
    order: List[vertex_t] = []
    while ready:
        u = ready.pop(0)
        order.append(u)
        for v in g.out_neighbours(u):
            if v not in indegree:
                continue
            indegree[v] -= 1
            if indegree[v] == 0:
                ready.append(v)
    if len(order) != len(nodes):
        raise ValueError("Route-I model requires a DAG")
    return order


def layer_intervals(g: Subgraph) -> dict:
    """4.1-4.2: d_s, d_t, l_min, l_max, slack and minimum topological height.

    Layer numbers follow the document (1..h).  ``minimal_ranks`` uses the
    codebase's zero-based ranks.
    """

    order = topological_order(g)
    nodes = list(g.get_all_nodes())
    sources = [u for u in nodes if g.in_degree(u) == 0]
    sinks = [u for u in nodes if g.out_degree(u) == 0]
    d_s = {u: 0 for u in nodes}
    for u in order:
        for v in g.out_neighbours(u):
            if v in d_s:
                d_s[v] = max(d_s[v], d_s[u] + 1)
    d_t = {u: 0 for u in nodes}
    for u in reversed(order):
        for v in g.out_neighbours(u):
            if v in d_t:
                d_t[u] = max(d_t[u], d_t[v] + 1)
    height = max(d_s.values(), default=0) + 1
    source_set = set(sources)
    sink_set = set(sinks)
    l_min = {}
    l_max = {}
    for u in nodes:
        if u in source_set and u in sink_set:
            lo = 1
            hi = height if height > 1 else 1
        elif u in source_set:
            lo = hi = 1
        elif u in sink_set:
            lo = hi = height
        else:
            lo = 1 + d_s[u]
            hi = height - d_t[u]
        l_min[u] = lo
        l_max[u] = hi
    return {
        "height": height,
        "order": order,
        "sources": sources,
        "sinks": sinks,
        "d_s": d_s,
        "d_t": d_t,
        "l_min": l_min,
        "l_max": l_max,
        "slack": {u: l_max[u] - l_min[u] for u in nodes},
        "minimal_ranks": {u: d_s[u] for u in nodes},
    }


def section_pressure(h: Hierarchy) -> Sequence[int]:
    """A.11: number of branches crossing each cut between layer k-1 and k.

    Index 0 is the boundary before the first layer (always 0); indices 1..h-1
    count edges whose endpoints lie on opposite sides of the cut.
    """

    if h.size() <= 1:
        return [0] * h.size()
    g = h.graph()
    pressure = [0] * h.size()
    for k in range(1, h.size()):
        count = 0
        for u in g.get_all_nodes():
            ru = h.get_rank(u)
            for v in g.out_neighbours(u):
                rv = h.get_rank(v)
                if ru < k <= rv:
                    count += 1
        pressure[k] = count
    return pressure


def _add_flow_edge(cap, adj, u, v, capacity):
    if (u, v) not in cap:
        cap[(u, v)] = 0
        cap[(v, u)] = 0
        adj.setdefault(u, set()).add(v)
        adj.setdefault(v, set()).add(u)
    cap[(u, v)] += capacity


def boundary_paths(
    g: Subgraph,
    source: Optional[vertex_t] = None,
    sink: Optional[vertex_t] = None,
) -> Optional[List[List[vertex_t]]]:
    """A.10: find two vertex-disjoint (internal) source-to-sink paths.

    Uses a two-unit max flow on a node-split graph.  Returns ``None`` when no
    pair exists or when the graph has multiple sources/sinks and no explicit
    endpoints were supplied.
    """

    nodes = list(g.get_all_nodes())
    if not nodes:
        return None
    sources = [u for u in nodes if g.in_degree(u) == 0]
    sinks = [u for u in nodes if g.out_degree(u) == 0]
    if source is None:
        if len(sources) != 1:
            return None
        source = sources[0]
    if sink is None:
        if len(sinks) != 1:
            return None
        sink = sinks[0]
    if source == sink:
        return None

    cap: Dict[Tuple, int] = {}
    adj: Dict[Tuple, set] = {}
    super_s = ("S",)
    super_t = ("T",)
    for u in nodes:
        capacity = 2 if u in (source, sink) else 1
        _add_flow_edge(cap, adj, ("in", u), ("out", u), capacity)
    for u in nodes:
        for v in g.out_neighbours(u):
            if v in nodes:
                _add_flow_edge(cap, adj, ("out", u), ("in", v), 1)
    _add_flow_edge(cap, adj, super_s, ("in", source), 2)
    _add_flow_edge(cap, adj, ("out", sink), super_t, 2)

    flow = 0
    while flow < 2:
        parent = {super_s: None}
        queue = [super_s]
        while queue and super_t not in parent:
            u = queue.pop(0)
            for v in adj.get(u, ()):
                if v not in parent and cap[(u, v)] > 0:
                    parent[v] = u
                    queue.append(v)
        if super_t not in parent:
            break
        # Bottleneck is 1 on every augmenting path after the first unit.
        v = super_t
        while v != super_s:
            u = parent[v]
            amount = 1 if cap[(u, v)] >= 1 else 0
            if amount == 0:
                break
            cap[(u, v)] -= amount
            cap[(v, u)] += amount
            v = u
        else:
            flow += 1
            continue
        break
    if flow < 2:
        return None

    # Decompose positive flow into two source-sink paths.
    remaining: Dict[Tuple, int] = {}
    for u in nodes:
        for v in g.out_neighbours(u):
            edge = (("out", u), ("in", v))
            used = cap.get((edge[1], edge[0]), 0) - cap.get(
                (("out", u), ("in", v)), 0
            )
            # initial capacity for each original edge was 1
            if used > 0:
                remaining[(u, v)] = used
    paths: List[List[vertex_t]] = []
    for _ in range(2):
        path = [source]
        current = source
        seen = {source}
        while current != sink:
            nxt = None
            for v in g.out_neighbours(current):
                if remaining.get((current, v), 0) > 0 and v not in seen:
                    nxt = v
                    break
            if nxt is None:
                return None
            remaining[(current, nxt)] -= 1
            path.append(nxt)
            seen.add(nxt)
            current = nxt
        paths.append(path)
    return paths


def layer_capacity_model(
    h: Hierarchy,
    real_spacing: float,
    dummy_spacing: float,
    width: Optional[float] = None,
) -> dict:
    """A.5 capacity approximation D_k = s_r(n_k-1) + s_d d_k."""

    count = h.size()
    g = h.graph()
    n = [sum(1 for u in layer if not g.is_dummy_node(u)) for layer in h.layers]
    d = [
        sum(1 for u in layer if g.is_dummy_node(u))
        for layer in h.layers
    ]
    for k in range(1, count):
        crossing = 0
        for u in g.get_all_nodes():
            ru = h.get_rank(u)
            for v in g.out_neighbours(u):
                if ru < k < h.get_rank(v):
                    crossing += 1
        d[k] = max(d[k], crossing)
    demands = [real_spacing * max(0, value - 1) + dummy_spacing * d[k] for k, value in enumerate(n)]
    if width is None:
        targets = [None] * count
        overflows = [0.0] * count
    else:
        targets = [
            width
            * math.sqrt(
                max(
                    0.0,
                    1.0
                    - (2.0 * k / (count - 1) - 1.0) ** 2
                    if count > 1
                    else 0.0,
                )
            )
            for k in range(count)
        ]
        overflows = [
            0.0
            if k in (0, count - 1)
            else max(0.0, demands[k] - targets[k])
            for k in range(count)
        ]
    return {
        "n": n,
        "d": d,
        "D": demands,
        "A": targets,
        "overflow": overflows,
        "max_overflow": max(overflows, default=0.0),
        "sum_overflow": sum(overflows),
    }


def vertical_y_bounds(
    required_widths: Sequence[float], width: float, height: float
) -> Optional[Tuple[List[float], List[float]]]:
    """A.8: per-layer allowed y interval ``[a_k, b_k]``.

    Endpoint layers are fixed at y=0 and y=H.  Returns ``None`` when an
    internal layer needs more width than the ellipse can ever provide.
    """

    count = len(required_widths)
    if count == 0:
        return [], []
    if count == 1:
        return [0.0], [height]
    a = [0.0] * count
    b = [height] * count
    for k in range(1, count - 1):
        d_k = required_widths[k]
        if width <= 0 or d_k > width + 1e-9:
            return None
        ratio = max(0.0, min(1.0, d_k / width))
        span = math.sqrt(max(0.0, 1.0 - ratio * ratio))
        a[k] = height * (1.0 - span) / 2.0
        b[k] = height * (1.0 + span) / 2.0
    a[0] = b[0] = 0.0
    a[-1] = b[-1] = height
    return a, b


def min_guaranteed_gap(
    required_widths: Sequence[float], width: float, height: float
) -> Optional[float]:
    """A.8: ``g*(L; W, H) = min_{i<j} (b_j - a_i) / (j - i)``."""

    bounds = vertical_y_bounds(required_widths, width, height)
    if bounds is None:
        return None
    a, b = bounds
    count = len(a)
    if count <= 1:
        return math.inf
    gap = math.inf
    for i in range(count):
        for j in range(i + 1, count):
            gap = min(gap, (b[j] - a[i]) / (j - i))
    return gap


def solve_fixed_layer_milp(
    g: Subgraph,
    height: int,
    width: float,
    real_spacing: float,
    dummy_spacing: float,
    dummy_budget: Optional[int] = None,
    time_limit: float = 10.0,
):
    """A.6: fixed-height MILP with layer capacity and dummy-node budget.

    Returns a dict with ``ranks`` and objective values, or ``None`` when the
    solver is unavailable or no feasible assignment exists.
    """

    try:
        from ortools.linear_solver import pywraplp
    except ImportError:
        return None
    if height <= 0:
        return None
    order = topological_order(g)
    nodes = list(g.get_all_nodes())
    intervals = layer_intervals(g)
    source_set = set(intervals["sources"])
    sink_set = set(intervals["sinks"])
    l_min = {}
    l_max = {}
    for u in nodes:
        if u in source_set and u in sink_set:
            lo = 1
            hi = height if height > 1 else 1
        elif u in source_set:
            lo = hi = 1
        elif u in sink_set:
            lo = hi = height
        else:
            lo = 1 + intervals["d_s"][u]
            hi = height - intervals["d_t"][u]
        l_min[u] = lo
        l_max[u] = hi
    if height < intervals["height"]:
        return None

    solver = pywraplp.Solver.CreateSolver("SCIP")
    if solver is None:
        return None
    solver.SetTimeLimit(int(time_limit * 1000))
    x = {
        (u, k): solver.BoolVar(f"x_{u}_{k}")
        for u in nodes
        for k in range(1, height + 1)
    }
    for u in nodes:
        solver.Add(sum(x[(u, k)] for k in range(1, height + 1)) == 1)
        lo = max(l_min[u], 1)
        hi = min(l_max[u], height)
        for k in range(1, height + 1):
            if k < lo or k > hi:
                solver.Add(x[(u, k)] == 0)
    for u in nodes:
        for v in g.out_neighbours(u):
            if v not in l_min:
                continue
            lu = sum(k * x[(u, k)] for k in range(1, height + 1))
            lv = sum(k * x[(v, k)] for k in range(1, height + 1))
            solver.Add(lv - lu >= 1)

    overflows = []
    overflow_max = solver.NumVar(0.0, solver.infinity(), "overflow_max")
    total_dummy = solver.NumVar(0.0, solver.infinity(), "total_dummy")
    for k in range(2, height):  # internal layers only (A.6)
        n_k = sum(x[(u, k)] for u in nodes)
        d_k = solver.NumVar(0.0, solver.infinity(), f"d_{k}")
        dummy_expr = sum(
            sum(x[(u, j)] for j in range(1, k))
            - sum(x[(v, j)] for j in range(1, k + 1))
            for u in nodes
            for v in g.out_neighbours(u)
            if v in l_min
        )
        solver.Add(d_k == dummy_expr)
        d_expr = real_spacing * (n_k - 1) + dummy_spacing * d_k
        phi = math.sqrt(max(0.0, 1.0 - (2.0 * (k - 1) / (height - 1) - 1.0) ** 2))
        o_k = solver.NumVar(0.0, solver.infinity(), f"o_{k}")
        solver.Add(o_k >= d_expr - width * phi)
        overflows.append(o_k)
        solver.Add(overflow_max >= o_k)
        solver.Add(total_dummy >= 0)

    dummy_expr_total = sum(
        sum(k * x[(v, k)] for k in range(1, height + 1))
        - sum(k * x[(u, k)] for k in range(1, height + 1))
        - 1
        for u in nodes
        for v in g.out_neighbours(u)
        if v in l_min
    )
    dummy_total = solver.NumVar(0.0, solver.infinity(), "dummy_total")
    solver.Add(dummy_total >= dummy_expr_total)
    if dummy_budget is not None:
        solver.Add(dummy_total <= dummy_budget)

    if not overflows:
        solver.Minimize(dummy_total)
        status = solver.Solve()
        if status not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
            return None
        overflow_max_value = 0.0
        overflow_sum_value = 0.0
    else:
        solver.Minimize(overflow_max)
        status = solver.Solve()
        if status not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
            return None
        overflow_max_value = overflow_max.solution_value()
        solver.Add(overflow_max <= overflow_max_value + 1e-6)
        solver.Minimize(sum(overflows))
        status = solver.Solve()
        if status not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
            return None
        overflow_sum_value = sum(o.solution_value() for o in overflows)
        solver.Add(sum(overflows) <= overflow_sum_value + 1e-6)
        solver.Minimize(dummy_total)
        status = solver.Solve()
        if status not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
            return None

    ranks = {}
    for u in nodes:
        chosen = max(
            range(1, height + 1), key=lambda k: x[(u, k)].solution_value()
        )
        ranks[u] = chosen - 1
    if not all(
        ranks[v] >= ranks[u] + 1
        for u in nodes
        for v in g.out_neighbours(u)
        if v in ranks
    ):
        return None
    return {
        "ranks": ranks,
        "height": height,
        "overflow_max": overflow_max_value,
        "overflow_sum": overflow_sum_value,
        "dummy_count": dummy_total.solution_value(),
    }


__all__ = [
    "boundary_paths",
    "layer_capacity_model",
    "layer_intervals",
    "min_guaranteed_gap",
    "section_pressure",
    "solve_fixed_layer_milp",
    "topological_order",
    "vertical_y_bounds",
]
