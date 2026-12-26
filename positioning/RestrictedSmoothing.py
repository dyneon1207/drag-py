# coding: utf-8

import math
from dataclasses import dataclass
from typing import Optional, Sequence

from .ChainTargets import build_chain_data, compute_chain_targets


@dataclass(frozen=True)
class SmoothingConfig:
    """Route-I 9.7.1 restricted virtual-node smoothing parameters."""

    w1: float = 1.0
    w2: float = 1.0
    w3: float = 1.0
    max_iterations: int = 20
    tolerance: float = 1e-6

    def __post_init__(self):
        if self.w1 < 0 or self.w2 < 0 or self.w3 < 0:
            raise ValueError("smoothing weights must be non-negative")
        if self.w1 + self.w2 + self.w3 <= 0:
            raise ValueError("at least one smoothing weight must be positive")
        if isinstance(self.max_iterations, bool) or not isinstance(
            self.max_iterations, int
        ):
            raise ValueError("smoothing max_iterations must be an integer")
        if self.max_iterations <= 0 or self.max_iterations > 20:
            raise ValueError("smoothing max_iterations must be between 1 and 20")
        if self.tolerance <= 0:
            raise ValueError("smoothing tolerance must be positive")


class SmoothingInfeasible(RuntimeError):
    """Raised when a layer or virtual chain cannot satisfy hard constraints."""

    def __init__(self, reason: str, layer: Optional[int] = None):
        self.reason = reason
        self.layer = layer
        super().__init__(reason)


def _second_differences(xs: Sequence[float]) -> list[float]:
    return [
        float(xs[i + 1] - 2.0 * xs[i] + xs[i - 1])
        for i in range(1, len(xs) - 1)
    ]


def _max_abs_curvature(xs: Sequence[float]) -> float:
    diffs = _second_differences(xs)
    return max((abs(value) for value in diffs), default=0.0)


def _solve_linear_system(matrix, rhs):
    n = len(rhs)
    if n == 0:
        return []
    augmented = [list(matrix[i]) + [float(rhs[i])] for i in range(n)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda row: abs(augmented[row][col]))
        if abs(augmented[pivot][col]) < 1e-12:
            raise SmoothingInfeasible("singular_linear_system")
        if pivot != col:
            augmented[col], augmented[pivot] = augmented[pivot], augmented[col]
        pivot_value = augmented[col][col]
        for row in range(col + 1, n):
            value = augmented[row][col]
            if abs(value) < 1e-18:
                continue
            factor = value / pivot_value
            for k in range(col, n + 1):
                augmented[row][k] -= factor * augmented[col][k]
    result = [0.0] * n
    for i in range(n - 1, -1, -1):
        total = augmented[i][n] - sum(
            augmented[i][j] * result[j] for j in range(i + 1, n)
        )
        result[i] = total / augmented[i][i]
    return result


def solve_chain_smoothing(
    old_xs: Sequence[float],
    target_xs: Sequence[float],
    start_x: float,
    end_x: float,
    config: Optional[SmoothingConfig] = None,
) -> list[float]:
    """Solve the unconstrained per-long-edge quadratic smoothing objective."""

    config = config or SmoothingConfig()
    old = [float(value) for value in old_xs]
    target = [float(value) for value in target_xs]
    m = len(old)
    if len(target) != m:
        raise ValueError("old_xs and target_xs must have the same length")
    if m == 0:
        return []

    hessian = [[0.0] * m for _ in range(m)]
    rhs = [0.0] * m
    for i in range(m):
        hessian[i][i] += config.w1 + config.w3
        rhs[i] += config.w1 * target[i] + config.w3 * old[i]

    if config.w2 > 0:
        diff_matrix = [[0.0] * m for _ in range(m)]
        constant = [0.0] * m
        for row in range(m):
            if row == 0:
                constant[row] += float(start_x)
            else:
                diff_matrix[row][row - 1] += 1.0
            diff_matrix[row][row] += -2.0
            if row == m - 1:
                constant[row] += float(end_x)
            else:
                diff_matrix[row][row + 1] += 1.0
        for i in range(m):
            for j in range(m):
                value = sum(
                    diff_matrix[row][i] * diff_matrix[row][j]
                    for row in range(m)
                )
                hessian[i][j] += config.w2 * value
            rhs[i] -= config.w2 * sum(
                diff_matrix[row][i] * constant[row] for row in range(m)
            )

    return _solve_linear_system(hessian, rhs)


def _isotonic_non_decreasing(values: Sequence[float]) -> list[float]:
    blocks = []
    for value in values:
        blocks.append([float(value), 1])
        while len(blocks) >= 2 and (
            blocks[-2][0] / blocks[-2][1]
            > blocks[-1][0] / blocks[-1][1] + 1e-12
        ):
            right = blocks.pop()
            left = blocks.pop()
            blocks.append([left[0] + right[0], left[1] + right[1]])
    result = []
    for total, count in blocks:
        result.extend([total / count] * count)
    return result


def project_layer_positions(
    positions: Sequence[float],
    object_widths: Sequence[float],
    fixed: Sequence[bool],
    min_gap: float,
    target_width: float,
    center: float,
    left_margin: float = 0.0,
    right_margin: float = 0.0,
) -> list[float]:
    """Project one layer while keeping fixed anchors and ordering constraints."""

    xs = [float(value) for value in positions]
    qs = [float(value) for value in object_widths]
    flags = [bool(value) for value in fixed]
    n = len(xs)
    if not (len(qs) == n and len(flags) == n):
        raise ValueError("positions, object_widths and fixed must align")
    if n == 0:
        return []

    offsets = [0.0] * n
    for i in range(1, n):
        offsets[i] = (
            offsets[i - 1]
            + (qs[i - 1] + qs[i]) / 2.0
            + float(min_gap)
        )
    z = [xs[i] - offsets[i] for i in range(n)]
    z_lower = (
        float(center)
        - float(target_width) / 2.0
        + float(left_margin)
        + qs[0] / 2.0
    )
    z_upper = (
        float(center)
        + float(target_width) / 2.0
        - float(right_margin)
        - qs[-1] / 2.0
        - offsets[-1]
    )
    if z_lower > z_upper + 1e-9:
        raise SmoothingInfeasible("layer_canvas_infeasible")

    fixed_indices = [i for i, flag in enumerate(flags) if flag]
    for idx in fixed_indices:
        if z[idx] < z_lower - 1e-9 or z[idx] > z_upper + 1e-9:
            raise SmoothingInfeasible("fixed_node_outside_canvas")
    for left, right in zip(fixed_indices, fixed_indices[1:]):
        if z[left] > z[right] + 1e-9:
            raise SmoothingInfeasible("fixed_anchor_gap_infeasible")

    projected_z = list(z)
    index = 0
    while index < n:
        if flags[index]:
            index += 1
            continue
        start = index
        while index < n and not flags[index]:
            index += 1
        end = index - 1
        lower = z_lower
        if start > 0:
            lower = max(lower, projected_z[start - 1])
        upper = z_upper
        if end < n - 1:
            upper = min(upper, z[end + 1])
        if lower > upper + 1e-9:
            raise SmoothingInfeasible("fixed_anchor_gap_infeasible")
        values = _isotonic_non_decreasing(
            [z[i] for i in range(start, end + 1)]
        )
        values = [min(upper, max(lower, value)) for value in values]
        for offset, value in enumerate(values):
            projected_z[start + offset] = value

    return [projected_z[i] + offsets[i] for i in range(n)]


def _segment_penetration(
    ax: float,
    ay: float,
    bx: float,
    by: float,
    centers,
    radius_by_center,
) -> float:
    dx = bx - ax
    dy = by - ay
    length2 = dx * dx + dy * dy
    score = 0.0
    for node, cx, cy in centers:
        if length2 == 0:
            distance = math.hypot(cx - ax, cy - ay)
        else:
            t = max(
                0.0,
                min(1.0, ((cx - ax) * dx + (cy - ay) * dy) / length2),
            )
            distance = math.hypot(
                cx - (ax + t * dx), cy - (ay + t * dy)
            )
        radius = radius_by_center.get(node, 0.0)
        if distance < radius - 1e-9:
            score += radius - distance
    return score


class RestrictedSmoothingOptimizer:
    """9.7.1: smooth only virtual-node x coordinates after horizontal layout."""

    def __init__(self, config: Optional[SmoothingConfig] = None):
        self.config = config or SmoothingConfig()

    def smooth(
        self,
        h,
        nodes,
        demands,
        target_widths,
        center: float,
        chain_data=None,
        boundary_analysis=None,
        fixed_canvas: bool = False,
        original_canvas=None,
        current_canvas=None,
        max_width_scale=None,
        layer_widths=None,
    ) -> dict:
        g = h.graph()
        all_nodes = list(g.get_all_nodes())
        old_x = {u: float(nodes[u].pos.x) for u in all_nodes}
        old_y = {u: float(nodes[u].pos.y) for u in all_nodes}
        q_by_node = {
            u: float(q)
            for demand in demands
            for u, q in zip(demand["objects"], demand["q"])
        }
        for u in all_nodes:
            if u not in q_by_node:
                q_by_node[u] = 0.0 if g.is_dummy_node(u) else 20.0
        radius_by_center = {
            u: max(q_by_node[u] / 2.0, float(getattr(nodes[u], "size", 0.0)))
            for u in all_nodes
            if not g.is_dummy_node(u)
        }
        effective_widths = [
            float(value)
            for value in (
                layer_widths if layer_widths is not None else target_widths
            )
        ]
        if len(effective_widths) != len(h.layers):
            raise ValueError("layer widths must match hierarchy layers")

        chain_data = chain_data if chain_data is not None else build_chain_data(h)
        target_info = compute_chain_targets(
            h,
            nodes,
            center,
            chain_data=chain_data,
            boundary_analysis=boundary_analysis,
        )
        chain_infos = target_info["chains"]
        chain_dummies = []
        chain_targets = []
        chain_old_full = []
        chain_old_dummy = []
        for data, info in zip(chain_data, chain_infos):
            chain = list(data["chain"])
            dummies = [u for u in chain if g.is_dummy_node(u)]
            chain_dummies.append(dummies)
            chain_old_full.append([old_x[u] for u in chain])
            chain_old_dummy.append([old_x[u] for u in dummies])
            targets = [float(info["targets"].get(u, old_x[u])) for u in dummies]
            # A visible outer chain may not belong to the two topological paths.
            # Fit its existing outward bow, including chains with aligned endpoints.
            if len(dummies) >= 3 and old_y[chain[-1]] != old_y[chain[0]]:
                for side, index in ((-1, 0), (1, -1)):
                    outer_count = sum(
                        h.layers[h.get_rank(u)][index] == u for u in dummies
                    )
                    if outer_count * 2 <= len(dummies):
                        continue
                    a, b = chain[0], chain[-1]
                    ts = [(old_y[u] - old_y[a]) / (old_y[b] - old_y[a]) for u in dummies]
                    chord = [old_x[a] + t * (old_x[b] - old_x[a]) for t in ts]
                    basis = [4 * t * (1 - t) for t in ts]
                    norm = sum(v * v for v in basis)
                    sag = sum(
                        (old_x[u] - x) * v for u, x, v in zip(dummies, chord, basis)
                    ) / max(norm, 1e-12)
                    if side * sag > 0:
                        targets = [x + sag * v for x, v in zip(chord, basis)]
                        break
            chain_targets.append(targets)

        attempted = [i for i, dummies in enumerate(chain_dummies) if dummies]
        chain_layers = [
            {h.get_rank(node) for node in chain_dummies[i]}
            for i in range(len(chain_data))
        ]
        curvature_before = max(
            (_max_abs_curvature(values) for values in chain_old_full),
            default=0.0,
        )

        base_original_canvas = dict(
            original_canvas
            or {
                "width": max(effective_widths, default=0.0),
                "height": 0.0,
            }
        )
        base_current_canvas = dict(current_canvas or base_original_canvas)
        expanded_canvas = dict(base_current_canvas)
        expansion_factor = 1.0
        width_expansion_applied = False
        trigger_layer = None
        expanded_widths = list(effective_widths)
        projection_calls = 0
        chain_iterations = {}
        fallback_reasons = {}

        def project_all(candidate_map):
            dummy_values = {}
            for chain_idx, xs in candidate_map.items():
                for node, value in zip(chain_dummies[chain_idx], xs):
                    dummy_values[node] = float(value)
            projected = {}
            for layer_idx, layer in enumerate(h.layers):
                if not layer:
                    continue
                demand = demands[layer_idx]
                qs = [q_by_node[u] for u in layer]
                positions = [
                    (
                        old_x[u]
                        if not g.is_dummy_node(u)
                        else dummy_values.get(u, old_x[u])
                    )
                    for u in layer
                ]
                fixed = [
                    (not g.is_dummy_node(u)) or (u not in dummy_values)
                    for u in layer
                ]
                width = expanded_widths[layer_idx]
                left_margin, right_margin = demand["b_left"], demand["b_right"]
                # After scaling, an ellipse can extend beyond the rendered canvas.
                if fixed_canvas and current_canvas and current_canvas.get("width"):
                    left_margin = max(left_margin, width / 2 - center)
                    right_margin = max(right_margin, center + width / 2 - current_canvas["width"])
                try:
                    values = project_layer_positions(
                        positions=positions,
                        object_widths=qs,
                        fixed=fixed,
                        min_gap=demand["g_min"],
                        target_width=width,
                        center=center,
                        left_margin=left_margin,
                        right_margin=right_margin,
                    )
                except SmoothingInfeasible as exc:
                    raise SmoothingInfeasible(exc.reason, layer_idx) from exc
                for node, value in zip(layer, values):
                    if g.is_dummy_node(node):
                        dummy_values[node] = float(value)
            for chain_idx in candidate_map:
                projected[chain_idx] = [
                    dummy_values[node] for node in chain_dummies[chain_idx]
                ]
            return projected

        def budgeted_project(candidate_map):
            nonlocal projection_calls
            if projection_calls >= self.config.max_iterations:
                raise SmoothingInfeasible("max_iterations_exceeded")
            projection_calls += 1
            for chain_idx in candidate_map:
                chain_iterations[chain_idx] = (
                    chain_iterations.get(chain_idx, 0) + 1
                )
            return project_all(candidate_map)

        def required_width_for_layer(layer_idx):
            layer = h.layers[layer_idx]
            if not layer:
                return 0.0
            demand = demands[layer_idx]
            qs = [q_by_node[u] for u in layer]
            xs = [old_x[u] for u in layer]
            left_need = max(
                center
                + demand["b_left"]
                - (x - q / 2.0)
                for x, q in zip(xs, qs)
            )
            right_need = max(
                x + q / 2.0 - center + demand["b_right"]
                for x, q in zip(xs, qs)
            )
            return max(2.0 * left_need, 2.0 * right_need, demand["R"])

        def expand_if_needed(exc):
            nonlocal expanded_widths, expanded_canvas, expansion_factor
            nonlocal width_expansion_applied, trigger_layer
            if fixed_canvas or exc.reason not in (
                "layer_canvas_infeasible",
                "fixed_node_outside_canvas",
            ):
                return None
            max_scale = max(1.0, float(max_width_scale or 1.0))
            base_width = float(base_original_canvas.get("width") or 0.0)
            current_width = float(base_current_canvas.get("width") or 0.0)
            if base_width <= 0 or current_width <= 0 or max_scale <= 1.0:
                return None
            ratios = []
            for layer_idx in range(len(h.layers)):
                width = expanded_widths[layer_idx]
                required = required_width_for_layer(layer_idx)
                if width > 1e-12:
                    ratios.append((required / width, layer_idx))
            if not ratios:
                return None
            needed_factor, trigger = max(ratios)
            max_factor = (base_width * max_scale) / current_width
            factor = min(max(1.0, needed_factor), max(1.0, max_factor))
            if factor <= 1.0 + 1e-9:
                return None
            expansion_factor = factor
            expanded_widths = [width * factor for width in expanded_widths]
            expanded_canvas = {
                "width": current_width * factor,
                "height": base_current_canvas.get(
                    "height", base_original_canvas.get("height", 0.0)
                ),
            }
            width_expansion_applied = True
            trigger_layer = trigger
            return trigger

        def drop_infeasible_chains(candidate_map, exc):
            if exc.reason == "max_iterations_exceeded":
                affected = list(candidate_map)
            elif exc.layer is None:
                affected = list(candidate_map)
            else:
                affected = [
                    chain_idx
                    for chain_idx in candidate_map
                    if exc.layer in chain_layers[chain_idx]
                ]
                if not affected:
                    affected = list(candidate_map)
            reason = (
                f"{exc.reason} at layer {exc.layer}"
                if exc.layer is not None
                else exc.reason
            )
            for chain_idx in affected:
                fallback_reasons[chain_idx] = reason
            return {
                chain_idx: xs
                for chain_idx, xs in candidate_map.items()
                if chain_idx not in affected
            }

        expansion_attempted = False

        def project_with_fallback(candidate_map):
            nonlocal expansion_attempted
            candidate_map = dict(candidate_map)
            while candidate_map:
                try:
                    return budgeted_project(candidate_map)
                except SmoothingInfeasible as exc:
                    if exc.reason == "max_iterations_exceeded":
                        for chain_idx in candidate_map:
                            fallback_reasons[chain_idx] = exc.reason
                        return {}
                    if (
                        not expansion_attempted
                        and exc.reason
                        in (
                            "layer_canvas_infeasible",
                            "fixed_node_outside_canvas",
                        )
                    ):
                        expansion_attempted = True
                        if expand_if_needed(exc) is not None:
                            continue
                    candidate_map = drop_infeasible_chains(
                        candidate_map, exc
                    )
            return {}

        def mark_penetrations(candidate_map):
            while candidate_map:
                xs_by_node = {u: old_x[u] for u in all_nodes}
                ys_by_node = {u: old_y[u] for u in all_nodes}
                for chain_idx, xs in candidate_map.items():
                    for node, value in zip(chain_dummies[chain_idx], xs):
                        xs_by_node[node] = value
                removed = []
                for chain_idx in list(candidate_map):
                    data = chain_data[chain_idx]
                    penetration = 0.0
                    for segment in data["segments"]:
                        a, b = segment["a"], segment["b"]
                        centers = [
                            (c, xs_by_node[c], ys_by_node[c])
                            for c in segment["centers"]
                        ]
                        penetration += _segment_penetration(
                            xs_by_node[a],
                            ys_by_node[a],
                            xs_by_node[b],
                            ys_by_node[b],
                            centers,
                            radius_by_center,
                        )
                    if penetration > 1e-6:
                        removed.append(chain_idx)
                if not removed:
                    break
                for chain_idx in removed:
                    fallback_reasons[chain_idx] = "node_or_label_penetration"
                candidate_map = {
                    chain_idx: xs
                    for chain_idx, xs in candidate_map.items()
                    if chain_idx not in removed
                }
                if candidate_map:
                    candidate_map = project_with_fallback(candidate_map)
            return candidate_map

        candidate_map = {}
        for chain_idx in attempted:
            try:
                candidate_map[chain_idx] = solve_chain_smoothing(
                    chain_old_dummy[chain_idx],
                    chain_targets[chain_idx],
                    old_x[chain_data[chain_idx]["chain"][0]],
                    old_x[chain_data[chain_idx]["chain"][-1]],
                    self.config,
                )
            except SmoothingInfeasible as exc:
                fallback_reasons[chain_idx] = exc.reason

        if candidate_map:
            candidate_map = project_with_fallback(candidate_map)

        # Projection can reintroduce corners. Minimize the constrained objective
        # between projections, reserving calls for whole-chain fallback.
        previous = candidate_map
        cfg = self.config
        while candidate_map and projection_calls < cfg.max_iterations - 3:
            trial = {}
            momentum = (projection_calls - 1) / (projection_calls + 2)
            for idx, xs in candidate_map.items():
                ys = [x + momentum * (x - prev) for x, prev in zip(xs, previous[idx])]
                full = chain_old_full[idx]
                d2 = [0.0, *_second_differences([full[0], *ys, full[-1]]), 0.0]
                # Normalize the bending penalty by the chain's lowest frequency.
                span = len(xs) + 1
                bend = cfg.w2 * max(1.0, (span / math.pi) ** 4)
                step = 1.0 / (cfg.w1 + cfg.w3 + 16 * bend)
                trial[idx] = [
                    y - step * (
                        cfg.w1 * (y - chain_targets[idx][j])
                        + cfg.w3 * (y - chain_old_dummy[idx][j])
                        + bend * (d2[j] - 2 * d2[j + 1] + d2[j + 2])
                    )
                    for j, y in enumerate(ys)
                ]
            previous = candidate_map
            candidate_map = project_with_fallback(trial)
            if all(
                abs(x - prev) <= cfg.tolerance
                for idx, xs in candidate_map.items()
                for x, prev in zip(xs, previous[idx])
            ):
                break
        if candidate_map:
            candidate_map = mark_penetrations(candidate_map)
        iterations = projection_calls

        final_x = dict(old_x)
        for chain_idx, xs in candidate_map.items():
            for node, value in zip(chain_dummies[chain_idx], xs):
                final_x[node] = float(value)
        for u in all_nodes:
            if g.is_dummy_node(u):
                nodes[u].pos.x = final_x[u]
        if hasattr(h, "update_all_nodes_pos"):
            h.update_all_nodes_pos()

        edge_records = []
        max_curvature_after = 0.0
        max_target_deviation = 0.0
        for chain_idx, data in enumerate(chain_data):
            chain = list(data["chain"])
            dummies = chain_dummies[chain_idx]
            if not dummies:
                continue
            xs = [
                final_x[node]
                for node in dummies
            ]
            full = [old_x[chain[0]]] + xs + [old_x[chain[-1]]]
            after_curv = _max_abs_curvature(full)
            before_curv = _max_abs_curvature(chain_old_full[chain_idx])
            deviation = max(
                (
                    abs(x - target)
                    for x, target in zip(xs, chain_targets[chain_idx])
                ),
                default=0.0,
            )
            max_curvature_after = max(
                max_curvature_after, after_curv
            )
            max_target_deviation = max(
                max_target_deviation, deviation
            )
            reason = fallback_reasons.get(chain_idx)
            if chain_idx not in attempted:
                status = "skipped"
            elif reason:
                status = "fallback"
            else:
                status = "smoothed"
            edge_records.append(
                {
                    "start": chain[0],
                    "end": chain[-1],
                    "status": status,
                    "fallback_reason": reason,
                    "curvature_before": before_curv,
                    "curvature_after": after_curv,
                    "max_target_deviation": deviation,
                    "iterations": int(chain_iterations.get(chain_idx, 0)),
                    "dummy_count": len(dummies),
                }
            )

        fallback_count = sum(
            1 for chain_idx in attempted if chain_idx in fallback_reasons
        )
        if not attempted:
            status = "skipped"
        elif fallback_count == 0:
            status = "applied"
        elif fallback_count == len(attempted):
            status = "fallback"
        else:
            status = "partial_fallback"
        fallback_reason = None
        if fallback_reasons:
            fallback_reason = "; ".join(
                f"edge {chain_data[idx]['start']}->{chain_data[idx]['end']}: "
                f"{reason}"
                for idx, reason in sorted(fallback_reasons.items())
            )
        return {
            "smoothing_status": status,
            "smoothing_iterations": int(iterations),
            "max_curvature_before": float(curvature_before),
            "max_curvature_after": float(max_curvature_after),
            "max_target_deviation": float(max_target_deviation),
            "smoothing_fallback_reason": fallback_reason,
            "original_canvas": dict(base_original_canvas),
            "expanded_canvas": dict(expanded_canvas),
            "width_expansion_applied": bool(width_expansion_applied),
            "expansion_factor": float(expansion_factor),
            "width_expansion_trigger_layer": trigger_layer,
            "max_width_scale": max_width_scale,
            "expanded_layer_widths": list(expanded_widths),
            "edges": edge_records,
        }


__all__ = [
    "RestrictedSmoothingOptimizer",
    "SmoothingConfig",
    "SmoothingInfeasible",
    "project_layer_positions",
    "solve_chain_smoothing",
]
