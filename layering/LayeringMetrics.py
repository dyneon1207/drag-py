# coding: utf-8

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from graph import Hierarchy, vertex_t


@dataclass(frozen=True)
class LayoutMetrics:
    """Comparable quality metrics for a layered graph."""

    height: int
    width: float
    aspect_ratio: float
    total_edge_span: float
    long_edge_count: int
    dummy_node_count: int
    crossing_count: int
    shape_error: float


def target_layer_profile(height: int, power: float = 1.0) -> Sequence[float]:
    """Return an unscaled ellipse-like target profile for ``height`` layers."""

    if height <= 0:
        return []
    if height == 1:
        return [1.0]

    profile = []
    for layer in range(height):
        t = 2.0 * layer / (height - 1) - 1.0
        profile.append(max(0.0, 1.0 - t * t) ** (0.5 * power))
    return profile


def shape_error(widths: Sequence[float], power: float = 1.0) -> float:
    """Measure normalized L1 error against a scaled ellipse-like profile."""

    if not widths:
        return 0.0
    profile = target_layer_profile(len(widths), power)
    profile_sum = sum(profile)
    if profile_sum == 0:
        return 0.0
    scale = sum(widths) / profile_sum
    error = sum(abs(width - scale * target) for width, target in zip(widths, profile))
    return error / max(1, sum(widths))


def layer_widths(h: Hierarchy, nodes=None, boxes=None) -> Sequence[float]:
    """Return node-count or geometric width for each layer."""

    if nodes is None or boxes is None:
        return [float(len(layer)) for layer in h.layers]
    widths = []
    for layer in h.layers:
        bounds = []
        for u in layer:
            box = boxes[u]
            left = nodes[u].pos.x - box.center.x
            bounds.append((left, left + box.size.x))
        widths.append(
            max((right for _, right in bounds), default=0.0)
            - min((left for left, _ in bounds), default=0.0)
        )
    return widths


def balance_error(widths: Sequence[int], power: float = 1.0) -> float:
    """Measure adjacent layer-width changes against the target profile."""

    if len(widths) < 2:
        return 0.0
    profile = target_layer_profile(len(widths), power)
    profile_deltas = [profile[i + 1] - profile[i] for i in range(len(profile) - 1)]
    profile_sum = sum(profile)
    scale = sum(widths) / profile_sum if profile_sum else 0.0
    error = sum(
        abs((widths[i + 1] - widths[i]) - scale * delta)
        for i, delta in enumerate(profile_deltas)
    )
    return error / max(1, sum(widths))


def calculate_metrics(h: Hierarchy, power: float = 1.0, nodes=None, boxes=None) -> LayoutMetrics:
    """Calculate structural and shape metrics for a hierarchy."""

    widths = [len(layer) for layer in h.layers]
    graph_nodes = set(h.graph().get_all_nodes())
    spans = []
    for edge_id in h.graph().get_all_edges():
        edge = h.graph().get_edge_uv_tuple(edge_id)
        if edge is None:
            continue
        u, v = edge
        if u not in graph_nodes or v not in graph_nodes:
            continue
        spans.append(h.span(u, v))

    height = h.size()
    if nodes is None:
        width = float(max(widths, default=0))
    elif boxes is not None:
        bounds = []
        for u in h.graph().get_all_nodes():
            box = boxes[u]
            left = nodes[u].pos.x - box.center.x
            bounds.append((left, left + box.size.x))
        width = max((right for _, right in bounds), default=0.0) - min(
            (left for left, _ in bounds), default=0.0
        )
    else:
        bounds = []
        for u in h.graph().get_all_nodes():
            node = nodes[u]
            bounds.append((node.pos.x - node.size, node.pos.x + node.size))
        width = max((right for _, right in bounds), default=0.0) - min(
            (left for left, _ in bounds), default=0.0
        )
    aspect_ratio = width / height if height else 0.0
    total_edge_span = float(sum(spans))
    long_edge_count = sum(span > 1 for span in spans)
    dummy_node_count = sum(max(0, span - 1) for span in spans)
    crossing_count = h.count_crossings() if height > 1 else 0

    metric_widths = layer_widths(h, nodes, boxes)
    return LayoutMetrics(
        height=height,
        width=width,
        aspect_ratio=aspect_ratio,
        total_edge_span=total_edge_span,
        long_edge_count=long_edge_count,
        dummy_node_count=dummy_node_count,
        crossing_count=crossing_count,
        shape_error=shape_error(metric_widths, power),
    )


__all__ = [
    "LayoutMetrics",
    "balance_error",
    "calculate_metrics",
    "layer_widths",
    "shape_error",
    "target_layer_profile",
]
