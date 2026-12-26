# coding: utf-8

"""A.14 / 9.9 / 12: geometric validation and Route-I report records."""

from __future__ import annotations

import math
from typing import Optional, Sequence

from graph import GraphAttr, Hierarchy, NodeAttr, vertex_map
from layering.Route1Analysis import boundary_path_analysis, section_pressure
from crossing.FastCrossingCounter import count_hierarchy_crossings
from .Route1Scoring import objective_submetrics as compute_objective_submetrics


def _orientation(a, b, c) -> float:
    return (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)


def _proper_intersection(a, b, c, d) -> bool:
    o1 = _orientation(a, b, c)
    o2 = _orientation(a, b, d)
    o3 = _orientation(c, d, a)
    o4 = _orientation(c, d, b)
    eps = 1e-7
    return (
        ((o1 > eps and o2 < -eps) or (o1 < -eps and o2 > eps))
        and ((o3 > eps and o4 < -eps) or (o3 < -eps and o4 > eps))
    )


def _segment_point_distance(a, b, c) -> float:
    dx, dy = b.x - a.x, b.y - a.y
    length2 = dx * dx + dy * dy
    if length2 == 0:
        return math.hypot(c.x - a.x, c.y - a.y)
    t = max(0.0, min(1.0, ((c.x - a.x) * dx + (c.y - a.y) * dy) / length2))
    return math.hypot(c.x - (a.x + t * dx), c.y - (a.y + t * dy))


def _point_distance(u, v) -> float:
    return math.hypot(u.x - v.x, u.y - v.y)


def actual_polyline_crossings(paths: Sequence) -> int:
    """Count proper geometric intersections between routed polylines."""

    segments = []
    for p_idx, path in enumerate(paths):
        points = path.points
        for i in range(len(points) - 1):
            segments.append((p_idx, points[i], points[i + 1]))
    crossings = 0
    for i in range(len(segments)):
        pi, a, b = segments[i]
        for j in range(i + 1, len(segments)):
            pj, c, d = segments[j]
            if pi == pj:
                continue
            if _proper_intersection(a, b, c, d):
                crossings += 1
    return crossings


def validate_route1_layout(
    h: Hierarchy,
    nodes: vertex_map[NodeAttr],
    boxes,
    paths: Sequence,
    positioning=None,
    attr: Optional[GraphAttr] = None,
    layering=None,
    run_time: Optional[float] = None,
    rev_edges=None,
) -> dict:
    """Collect A.14 acceptance checks and Route-I report fields."""

    attr = attr or GraphAttr()
    g = h.graph()
    all_nodes = list(g.get_all_nodes())
    real_nodes = [u for u in all_nodes if not g.is_dummy_node(u)]
    radius = attr.node_size

    rank_direction_valid = all(
        h.get_rank(v) >= h.get_rank(u) + 1
        for u in all_nodes
        for v in g.out_neighbours(u)
    )
    reversed_count = 0
    collapsed_count = 0
    loop_count = 0
    if rev_edges is not None:
        reversed_count = sum(
            len(values) for values in rev_edges.reversed.data.values() if values
        )
        collapsed_count = sum(
            len(values) for values in rev_edges.collapsed.data.values() if values
        )
        loop_count = len(rev_edges.loops)
    strict_direction = (
        rank_direction_valid
        and reversed_count == 0
        and collapsed_count == 0
        and loop_count == 0
    )

    overlaps = 0
    for i in range(len(real_nodes)):
        u = real_nodes[i]
        ru = nodes[u].size if nodes[u].size > 0 else radius
        for j in range(i + 1, len(real_nodes)):
            v = real_nodes[j]
            rv = nodes[v].size if nodes[v].size > 0 else radius
            if _point_distance(nodes[u].pos, nodes[v].pos) < ru + rv - 1e-6:
                overlaps += 1

    penetration_count = 0
    penetration_sum = 0.0
    for path in paths:
        endpoints = {path.u, path.v}
        for a, b in zip(path.points, path.points[1:]):
            for u in real_nodes:
                if u in endpoints:
                    continue
                ru = nodes[u].size if nodes[u].size > 0 else radius
                distance = _segment_point_distance(a, b, nodes[u].pos)
                if distance < ru - 1e-6:
                    penetration_count += 1
                    penetration_sum += ru - distance

    geometric_crossings = actual_polyline_crossings(paths)

    # Per-layer widths and gap checks use the same object widths as positioning.
    demands = positioning.layer_demand(h) if positioning is not None else None
    layer_widths = []
    layer_occupied = []
    layer_min_gap = float("inf")
    gap_deficit = 0.0
    max_gap_deficit = 0.0
    gap_count = 0
    boundary_continuity = 0.0
    previous = None
    target_widths = list(getattr(positioning, "target_widths", []) or [])
    for layer_idx, layer in enumerate(h.layers):
        if not layer:
            layer_widths.append(0.0)
            layer_occupied.append(0.0)
            previous = None
            continue
        if demands is not None:
            demand = demands[layer_idx]
            q_by_node = dict(zip(demand["objects"], demand["q"]))
            g_min = demand["g_min"]
        else:
            q_by_node = {
                u: (0.0 if g.is_dummy_node(u) else 2 * radius) for u in layer
            }
            g_min = attr.node_dist
        ordered = sorted(layer, key=lambda u: nodes[u].pos.x)
        qs = [q_by_node[u] for u in ordered]
        xs = [nodes[u].pos.x for u in ordered]
        left = min(x - q / 2 for x, q in zip(xs, qs))
        right = max(x + q / 2 for x, q in zip(xs, qs))
        layer_occupied.append(right - left)
        layer_widths.append(right - left)
        for i in range(len(xs) - 1):
            gap = xs[i + 1] - xs[i] - (qs[i] + qs[i + 1]) / 2
            layer_min_gap = min(layer_min_gap, gap)
            gap_count += 1
            if gap < g_min - 1e-6:
                deficit = g_min - gap
                gap_deficit += deficit
                max_gap_deficit = max(max_gap_deficit, deficit)
        if previous is not None:
            boundary_continuity += abs(left - previous[0]) + abs(
                right - previous[1]
            )
        previous = (left, right)

    contour_error = 0.0
    if target_widths and len(target_widths) == len(layer_occupied):
        denom = max(1.0, sum(target_widths))
        contour_error = (
            sum(
                abs(occupied - target)
                for occupied, target in zip(layer_occupied, target_widths)
            )
            / denom
        )

    horizontal = getattr(positioning, "horizontal_diagnostics", {}) or {}
    vertical = getattr(positioning, "vertical_diagnostics", {}) or {}
    diagnostics = getattr(layering, "last_diagnostics", {}) or {}
    overflow_values = horizontal.get(
        "layer_overflow_values", vertical.get("capacity_overflow_per_layer", [])
    )
    overflow_peak = max(overflow_values, default=0.0)
    overflow_sum = sum(overflow_values)

    ordering_for_boundaries = {
        u: h.get_pos(u) / max(1, len(h.get_layer(u)) - 1)
        for u in all_nodes
    }
    contour_analysis = boundary_path_analysis(
        g, ordering=ordering_for_boundaries
    )
    contour_paths = contour_analysis["paths"]
    isolated_set = {
        u
        for u in real_nodes
        if g.in_degree(u) == 0 and g.out_degree(u) == 0
    }
    isolated_nodes = sorted(isolated_set)
    source_nodes = sorted(g.original_sources)
    sink_nodes = sorted(g.original_sinks)
    canvas_diagnostics = getattr(positioning, "canvas_diagnostics", {}) or {}
    if positioning is not None:
        label_validation_status = getattr(
            positioning, "label_validation_status", "标签未验证"
        )
        label_unverified_nodes = list(
            getattr(positioning, "label_unverified_nodes", [])
        )
    else:
        label_validation_status = "标签未验证"
        label_unverified_nodes = list(real_nodes)

    def _aligned(nodes_list):
        ys = [nodes[u].pos.y for u in nodes_list]
        return not ys or max(ys) - min(ys) <= 1e-6

    sources_aligned = _aligned(source_nodes) and (
        not source_nodes or set(h.layers[0]) - isolated_set == g.original_sources
    )
    sinks_aligned = _aligned(sink_nodes) and (
        not sink_nodes or set(h.layers[-1]) - isolated_set == g.original_sinks
    )
    layer_assignment = {
        u: h.get_rank(u) + 1 for u in all_nodes if not g.is_dummy_node(u)
    }
    layer_ordering = [list(layer) for layer in h.layers]
    layer_y = list(getattr(positioning, "layer_y", []) or [])
    ordering_consistent = all(
        h.get_rank(u) == layer_idx and h.get_pos(u) == position
        for layer_idx, layer in enumerate(h.layers)
        for position, u in enumerate(layer)
    ) and all(
        0 <= h.get_rank(u) < len(h.layers) for u in all_nodes
    )
    chain_diagnostics = (
        getattr(positioning, "chain_target_diagnostics", {}) or {}
    )
    dummy_chain_curvature = 0.0
    dummy_chain_max_curvature = 0.0
    dummy_chain_target_deviation = 0.0
    dummy_chain_max_target_deviation = 0.0
    for info in chain_diagnostics.get("chains", []):
        chain = info.get("chain", [])
        xs = [nodes[u].pos.x for u in chain]
        for i in range(1, len(xs) - 1):
            value = abs(xs[i + 1] - 2 * xs[i] + xs[i - 1])
            dummy_chain_curvature += value
            dummy_chain_max_curvature = max(
                dummy_chain_max_curvature, value
            )
        for dummy, target in (info.get("targets") or {}).items():
            deviation = abs(nodes[dummy].pos.x - target)
            dummy_chain_target_deviation += deviation
            dummy_chain_max_target_deviation = max(
                dummy_chain_max_target_deviation, deviation
            )
    smoothing = getattr(positioning, "smoothing_diagnostics", {}) or {}
    failure_stage = None
    failure_reason = None
    fallback_reason = None
    if overflow_peak > 1e-6:
        failure_stage = "horizontal_capacity_check"
        failure_reason = (
            "HORIZONTAL_OVERFLOW"
            if horizontal.get("horizontal_adjustment_status_code")
            == "HORIZONTAL_OVERFLOW"
            else "capacity_overflow"
        )
        fallback_reason = "horizontal_capacity_overflow"
    elif (
        overlaps
        or penetration_count
        or not strict_direction
        or not ordering_consistent
    ):
        failure_stage = "geometry_validation"
        reasons = []
        if overlaps:
            reasons.append(f"overlap_count={overlaps}")
        if penetration_count:
            reasons.append(f"penetration_count={penetration_count}")
        if not strict_direction:
            reasons.append("strict_direction_invalid")
        if not ordering_consistent:
            reasons.append("ordering_inconsistent")
        failure_reason = ",".join(reasons)
        fallback_reason = "geometry_validation_failed"
    acceptance = {
        "strict_direction": strict_direction,
        "no_node_overlap": overlaps == 0,
        "no_edge_node_penetration": penetration_count == 0,
        "min_gap_satisfied": gap_deficit <= 1e-6,
        "capacity_feasible": overflow_peak <= 1e-6,
        "sources_aligned": sources_aligned,
        "sinks_aligned": sinks_aligned,
    }
    result = {
        "topological_layer_count": diagnostics.get(
            "topological_layer_count", h.size()
        ),
        "layer_count": h.size(),
        "layer_assignment": layer_assignment,
        "layer_assignments": dict(layer_assignment),
        "ordering": layer_ordering,
        "layer_ordering": [list(layer) for layer in layer_ordering],
        "layer_y": layer_y,
        "vertical_coordinates": list(layer_y),
        "y_coordinates": list(layer_y),
        "layer_gaps": vertical.get("layer_gaps", []),
        "equal_spacing_baseline": vertical.get("equal_spacing_baseline", []),
        "capacity_overflow_peak": overflow_peak,
        "capacity_overflow_total": overflow_sum,
        "capacity_overflow_per_layer": list(overflow_values),
        "d_k_screening_values": vertical.get("d_k_screening_values", []),
        "d_k_screening": vertical.get("d_k_screening", {}),
        "endpoint_capacity": horizontal.get("endpoint_capacity"),
        "endpoint_capacity_mode": horizontal.get(
            "endpoint_capacity_mode", "endpoint_protection"
        ),
        "horizontal_overflow_diagnostics": horizontal.get(
            "horizontal_overflow_diagnostics", []
        ),
        "layer_target_widths": horizontal.get(
            "layer_target_widths", target_widths
        ),
        "layer_required_widths": horizontal.get(
            "layer_required_widths",
            [demand["R"] for demand in demands] if demands is not None else [],
        ),
        "layer_occupied_widths": horizontal.get(
            "layer_occupied_widths", layer_occupied
        ),
        "layer_utilization": horizontal.get("layer_utilization", []),
        "layer_gap_values": horizontal.get("layer_gap_values", []),
        "layer_gap_minimums": horizontal.get("layer_gap_minimums", []),
        "layer_overflow_values": horizontal.get(
            "layer_overflow_values", list(overflow_values)
        ),
        "layer_min_gap": 0.0 if layer_min_gap == float("inf") else layer_min_gap,
        "min_gap_deficit_rate": gap_deficit / max(1, gap_count),
        "max_gap_deficit": max_gap_deficit,
        "total_gap_deficit": gap_deficit,
        "left_boundary_deviation": horizontal.get(
            "layer_left_boundary_deviation", []
        ),
        "right_boundary_deviation": horizontal.get(
            "layer_right_boundary_deviation", []
        ),
        "boundary_continuity": boundary_continuity,
        "outer_contour_error": contour_error,
        "shape_error": contour_error,
        "dummy_chain_curvature": dummy_chain_curvature,
        "dummy_chain_target_deviation": dummy_chain_target_deviation,
        "preferred_gap_deviation": horizontal.get(
            "preferred_gap_deviation", 0.0
        ),
        "equal_spacing_deviation": vertical.get("total_gap_deviation", 0.0),
        "ordering_consistent": ordering_consistent,
        "horizontal_adjustment_applied": horizontal.get(
            "horizontal_adjustment_applied", False
        ),
        "horizontal_adjustment_status": horizontal.get(
            "horizontal_adjustment_status"
        ),
        "smoothing_status": smoothing.get("smoothing_status", "skipped"),
        "smoothing_iterations": smoothing.get("smoothing_iterations", 0),
        "max_curvature_before": (
            dummy_chain_max_curvature
            if smoothing.get("smoothing_status", "skipped") == "skipped"
            else smoothing.get(
                "max_curvature_before", dummy_chain_max_curvature
            )
        ),
        "max_curvature_after": (
            dummy_chain_max_curvature
            if smoothing.get("smoothing_status", "skipped") == "skipped"
            else smoothing.get(
                "max_curvature_after", dummy_chain_max_curvature
            )
        ),
        "max_target_deviation": (
            dummy_chain_max_target_deviation
            if smoothing.get("smoothing_status", "skipped") == "skipped"
            else smoothing.get(
                "max_target_deviation",
                dummy_chain_max_target_deviation,
            )
        ),
        "smoothing_fallback_reason": smoothing.get(
            "smoothing_fallback_reason"
        ),
        "smoothing_original_canvas": smoothing.get("original_canvas"),
        "smoothing_expanded_canvas": smoothing.get("expanded_canvas"),
        "smoothing_diagnostics": smoothing,
        "section_pressure": list(section_pressure(h)),
        "boundary_paths": contour_paths,
        "boundary_candidates": contour_analysis["candidates"],
        "boundary_status": contour_analysis["status"],
        "boundary_fallback_reason": contour_analysis["boundary_fallback_reason"],
        "boundary_soft_penalty": contour_analysis["soft_penalty"],
        "dummy_node_count": sum(1 for u in all_nodes if g.is_dummy_node(u)),
        "moved_nodes": diagnostics.get("moved_nodes", []),
        "strict_direction_valid": strict_direction,
        "rank_direction_valid": rank_direction_valid,
        "reversed_edge_count": reversed_count,
        "collapsed_edge_count": collapsed_count,
        "loop_count": loop_count,
        "source_count": len(source_nodes),
        "sink_count": len(sink_nodes),
        "sources_aligned": sources_aligned,
        "sinks_aligned": sinks_aligned,
        "overlap_count": overlaps,
        "edge_node_penetration_count": penetration_count,
        "edge_node_penetration_sum": penetration_sum,
        "geometric_crossing_count": geometric_crossings,
        "ordering_crossing_count": count_hierarchy_crossings(h),
        "horizontal_diagnostics": horizontal,
        "vertical_diagnostics": vertical,
        "isolated_nodes": isolated_nodes,
        "isolated_node_records": [
            {
                "node": u,
                "excluded_from_source_sink_alignment": True,
            }
            for u in isolated_nodes
        ],
        "canvas_config": canvas_diagnostics.get("canvas_config"),
        "original_canvas": canvas_diagnostics.get("original_canvas"),
        "expanded_canvas": canvas_diagnostics.get("expanded_canvas"),
        "width_expansion_applied": canvas_diagnostics.get(
            "width_expansion_applied", False
        ),
        "width_expansion_trigger_layer": canvas_diagnostics.get(
            "width_expansion_trigger_layer"
        ),
        "pre_expansion_overflow": canvas_diagnostics.get(
            "pre_expansion_overflow", []
        ),
        "label_validation_status": label_validation_status,
        "labels_verified": label_validation_status == "verified",
        "label_unverified_nodes": label_unverified_nodes,
        "failure_stage": failure_stage,
        "failure_reason": failure_reason,
        "fallback_reason": fallback_reason,
        "objective_submetrics_before_order": {},
        "objective_submetrics_after_route": {},
        "acceptance": acceptance,
        "accepted": all(acceptance.values()),
        "run_time": run_time,
    }
    result["objective_submetrics_after_route"] = compute_objective_submetrics(
        result
    )
    return result


__all__ = [
    "actual_polyline_crossings",
    "validate_route1_layout",
]
