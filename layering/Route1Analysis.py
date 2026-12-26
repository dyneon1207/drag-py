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
    isolated = {u for u in nodes if not g.in_degree(u) and not g.out_degree(u)}
    sources = [u for u in nodes if u in g.original_sources or u in isolated]
    sinks = [u for u in nodes if u in g.original_sinks or u in isolated]
    source_set = set(sources)
    sink_set = set(sinks)
    # Reserve endpoint rows only on sides that have physical endpoints.
    d_s = {u: int(bool(g.original_sources) and u not in source_set) for u in nodes}
    for u in order:
        for v in g.out_neighbours(u):
            if v in d_s:
                d_s[v] = max(d_s[v], d_s[u] + 1)
    d_t = {u: int(bool(g.original_sinks) and u not in sink_set) for u in nodes}
    for u in reversed(order):
        for v in g.out_neighbours(u):
            if v in d_t:
                d_t[u] = max(d_t[u], d_t[v] + 1)
    height = 1 + max((d_s[u] + d_t[u] for u in nodes), default=0)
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
        "minimal_ranks": {u: l_min[u] - 1 for u in nodes},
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


def _graph_of(obj):
    if hasattr(obj, "graph") and callable(getattr(obj, "graph")):
        return obj.graph()
    return obj


def forward_reachable(obj, start) -> set:
    """F(u): nodes forward-reachable from start, including start."""

    g = _graph_of(obj)
    nodes = set(g.get_all_nodes())
    if start not in nodes:
        return set()
    seen = {start}
    stack = [start]
    while stack:
        u = stack.pop()
        for v in g.out_neighbours(u):
            if v in nodes and v not in seen:
                seen.add(v)
                stack.append(v)
    return seen


def backward_reachable(obj, end) -> set:
    """B(v): nodes that can reach end, including end."""

    g = _graph_of(obj)
    nodes = set(g.get_all_nodes())
    if end not in nodes:
        return set()
    seen = {end}
    stack = [end]
    while stack:
        u = stack.pop()
        for v in g.in_neighbours(u):
            if v in nodes and v not in seen:
                seen.add(v)
                stack.append(v)
    return seen


def candidate_region(obj, branch, merge) -> set:
    """R(u, v) = F(u) intersect B(v) on the expanded DAG."""

    g = _graph_of(obj)
    nodes = set(g.get_all_nodes())
    if branch not in nodes or merge not in nodes:
        return set()
    return forward_reachable(g, branch) & backward_reachable(g, merge)


def candidate_regions(obj) -> list:
    """Enumerate stable F(u) intersect B(v) regions with nesting and left/right candidates."""

    g = _graph_of(obj)
    nodes = list(g.get_all_nodes())
    layers = getattr(obj, "layers", None)
    def node_key(u):
        if layers is not None:
            rank = None
            pos = None
            for idx, layer in enumerate(layers):
                if u in layer:
                    rank = idx
                    pos = layer.index(u)
                    break
            return (rank if rank is not None else -1, pos if pos is not None else -1, u)
        return (0, 0, u)

    branches = sorted(
        [u for u in nodes if g.out_degree(u) > 1], key=node_key
    )
    merges = sorted([u for u in nodes if g.in_degree(u) > 1], key=node_key)
    forward_cache = {u: forward_reachable(g, u) for u in branches}
    backward_cache = {v: backward_reachable(g, v) for v in merges}
    records = []
    for u in branches:
        for v in merges:
            if u == v or v not in forward_cache[u]:
                continue
            region = forward_cache[u] & backward_cache[v]
            if len(region) < 2:
                continue
            region_nodes = sorted(region, key=node_key)
            left_candidates = []
            right_candidates = []
            if layers is not None:
                for idx, layer in enumerate(layers):
                    in_layer = [node for node in layer if node in region]
                    if in_layer:
                        left_candidates.append(
                            {"layer": idx, "node": in_layer[0], "position": layer.index(in_layer[0])}
                        )
                        right_candidates.append(
                            {"layer": idx, "node": in_layer[-1], "position": layer.index(in_layer[-1])}
                        )
            else:
                left_candidates.append({"layer": None, "node": region_nodes[0], "position": 0})
                right_candidates.append({"layer": None, "node": region_nodes[-1], "position": 0})
            records.append(
                {
                    "id": f"{u}->{v}",
                    "branch": u,
                    "merge": v,
                    "nodes": region_nodes,
                    "node_count": len(region_nodes),
                    "left_candidates": left_candidates,
                    "right_candidates": right_candidates,
                }
            )
    region_sets = {record["id"]: set(record["nodes"]) for record in records}
    for record in records:
        own = region_sets[record["id"]]
        record["contains"] = sorted(
            other["id"]
            for other in records
            if other["id"] != record["id"] and region_sets[other["id"]] < own
        )
        record["nested_in"] = sorted(
            other["id"]
            for other in records
            if other["id"] != record["id"] and own < region_sets[other["id"]]
        )
    records.sort(key=lambda r: (node_key(r["branch"]), node_key(r["merge"])))
    return records


def _fallback_analysis(reason, sources, sinks, region_nodes):
    return {
        "paths": None,
        "partial_paths": [],
        "candidates": [],
        "left_path": None,
        "right_path": None,
        "status": "no_path",
        "boundary_fallback_reason": reason,
        "soft_penalty": 2.0,
        "source_nodes": list(sources),
        "sink_nodes": list(sinks),
        "region": sorted(region_nodes) if region_nodes is not None else None,
    }


def boundary_path_analysis(
    g,
    source=None,
    sink=None,
    region=None,
    ordering=None,
):
    """Flow-based boundary paths with multi-source/sink, regions, marks and fallback records."""

    g = _graph_of(g)
    all_nodes = list(g.get_all_nodes())
    allowed = set(all_nodes)
    if region is not None:
        allowed &= set(region)
    nodes = [u for u in all_nodes if u in allowed]
    if not nodes:
        return _fallback_analysis("empty_region", [], [], region if region is not None else [])
    local_out = {
        u: [v for v in g.out_neighbours(u) if v in allowed] for u in nodes
    }
    local_in = {
        u: [v for v in g.in_neighbours(u) if v in allowed] for u in nodes
    }
    if source is not None:
        sources = [source] if source in allowed else []
    elif region is None and hasattr(g, "original_sources"):
        sources = sorted(g.original_sources)
    else:
        sources = sorted(
            [u for u in nodes if not local_in[u] and local_out[u]]
        )
    if sink is not None:
        sinks = [sink] if sink in allowed else []
    elif region is None and hasattr(g, "original_sinks"):
        sinks = sorted(g.original_sinks)
    else:
        sinks = sorted(
            [u for u in nodes if not local_out[u] and local_in[u]]
        )
    if not sources or not sinks:
        reason = "no_sources" if not sources else "no_sinks"
        return _fallback_analysis(
            reason, sources, sinks, region if region is not None else None
        )

    cap = {}
    initial = {}
    adjacency = {}

    def add_arc(u, v, capacity):
        for key in ((u, v), (v, u)):
            if key not in cap:
                cap[key] = 0
                initial[key] = 0
                adjacency.setdefault(key[0], set()).add(key[1])
                adjacency.setdefault(key[1], set()).add(key[0])
        cap[(u, v)] += capacity
        initial[(u, v)] += capacity

    super_s = ("S",)
    super_t = ("T",)
    source_set = set(sources)
    sink_set = set(sinks)
    for u in nodes:
        node_capacity = 2 if (u in source_set or u in sink_set) else 1
        add_arc(("in", u), ("out", u), node_capacity)
    for u in nodes:
        for v in local_out[u]:
            add_arc(("out", u), ("in", v), 1)
    for s in sources:
        add_arc(super_s, ("in", s), 2)
    for t in sinks:
        add_arc(("out", t), super_t, 2)

    flow = 0
    while flow < 2:
        parent = {super_s: None}
        queue = [super_s]
        while queue and super_t not in parent:
            u = queue.pop(0)
            for v in sorted(adjacency.get(u, ()), key=str):
                if v not in parent and cap.get((u, v), 0) > 0:
                    parent[v] = u
                    queue.append(v)
        if super_t not in parent:
            break
        path_arcs = []
        v = super_t
        while v != super_s:
            u = parent[v]
            path_arcs.append((u, v))
            v = u
        bottleneck = min(cap[arc] for arc in path_arcs)
        amount = min(bottleneck, 2 - flow)
        for u, v in path_arcs:
            cap[(u, v)] -= amount
            cap[(v, u)] += amount
        flow += amount

    if flow == 0:
        return _fallback_analysis(
            "no_two_vertex_disjoint_paths",
            sources,
            sinks,
            region if region is not None else None,
        )

    remaining = {}
    for u in nodes:
        for v in local_out[u]:
            forward = (("out", u), ("in", v))
            used = initial.get(forward, 0) - cap.get(forward, 0)
            if used > 0:
                remaining[(u, v)] = used
    source_remaining = {}
    for s in sources:
        forward = (super_s, ("in", s))
        source_remaining[s] = initial.get(forward, 0) - cap.get(forward, 0)
    sink_remaining = {}
    for t in sinks:
        forward = (("out", t), super_t)
        sink_remaining[t] = initial.get(forward, 0) - cap.get(forward, 0)

    def order_value(u):
        if ordering is None:
            return u
        return ordering.get(u, u)

    paths = []
    for _ in range(flow):
        available_sources = [
            s for s in sources if source_remaining.get(s, 0) > 0
        ]
        if not available_sources:
            break
        available_sources.sort(key=lambda s: (order_value(s), s))
        start = available_sources[0]
        source_remaining[start] -= 1
        path = [start]
        current = start
        seen = {start}
        while not (
            current in sink_set and sink_remaining.get(current, 0) > 0
        ):
            candidates = [
                v
                for v in local_out[current]
                if remaining.get((current, v), 0) > 0 and v not in seen
            ]
            if not candidates:
                break
            candidates.sort(key=lambda v: (order_value(v), v))
            nxt = candidates[0]
            remaining[(current, nxt)] -= 1
            path.append(nxt)
            current = nxt
            seen.add(nxt)
        if current not in sink_set or sink_remaining.get(current, 0) <= 0:
            break
        sink_remaining[current] -= 1
        paths.append(path)

    if len(paths) < flow:
        return _fallback_analysis(
            "flow_decomposition_failed",
            sources,
            sinks,
            region if region is not None else None,
        )

    def path_sort_key(path):
        values = [order_value(u) for u in path]
        return (sum(values) / max(1, len(values)), tuple(path))

    paths.sort(key=path_sort_key)
    candidates = []
    if len(paths) >= 2:
        candidates = [
            {"path": paths[0], "direction": "left"},
            {"path": paths[1], "direction": "right"},
        ]
        status = "two_paths"
        fallback_reason = None
        soft_penalty = 0.0
        left_path = paths[0]
        right_path = paths[1]
    elif len(paths) == 1:
        candidates = [{"path": paths[0], "direction": "only"}]
        status = "single_path"
        fallback_reason = "only_one_boundary_path"
        soft_penalty = 1.0
        left_path = None
        right_path = None
    else:
        status = "no_path"
        fallback_reason = "no_two_vertex_disjoint_paths"
        soft_penalty = 2.0
        left_path = None
        right_path = None
    return {
        "paths": paths if len(paths) >= 2 else None,
        "partial_paths": paths,
        "candidates": candidates,
        "left_path": left_path,
        "right_path": right_path,
        "status": status,
        "boundary_fallback_reason": fallback_reason,
        "soft_penalty": soft_penalty,
        "source_nodes": sources,
        "sink_nodes": sinks,
        "region": sorted(region) if region is not None else None,
    }


def boundary_paths(
    g,
    source: Optional[vertex_t] = None,
    sink: Optional[vertex_t] = None,
    region=None,
    ordering=None,
) -> Optional[List[List[vertex_t]]]:
    """Backward-compatible wrapper returning two boundary paths when available."""

    analysis = boundary_path_analysis(
        g,
        source=source,
        sink=sink,
        region=region,
        ordering=ordering,
    )
    return analysis["paths"]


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
    "backward_reachable",
    "boundary_path_analysis",
    "boundary_paths",
    "candidate_region",
    "candidate_regions",
    "forward_reachable",
    "layer_capacity_model",
    "layer_intervals",
    "min_guaranteed_gap",
    "section_pressure",
    "solve_fixed_layer_milp",
    "topological_order",
    "vertical_y_bounds",
]
