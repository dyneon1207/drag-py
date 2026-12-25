# coding: utf-8

import math
from dataclasses import dataclass
from typing import Optional, Sequence

from .CanvasConfig import CanvasConfig


@dataclass(frozen=True)
class SpacingConfig:
    """Route-I horizontal spacing limits."""

    min_gap: float
    preferred_gap: Optional[float] = None
    max_gap: Optional[float] = None

    def __post_init__(self):
        if self.min_gap < 0:
            raise ValueError("min_gap must be non-negative")
        if self.preferred_gap is not None and self.preferred_gap < 0:
            raise ValueError("preferred_gap must be non-negative")
        if self.max_gap is not None and self.max_gap < 0:
            raise ValueError("max_gap must be non-negative")

    def spacing_cap(self) -> Optional[float]:
        caps = [
            value
            for value in (self.preferred_gap, self.max_gap)
            if value is not None
        ]
        return min(caps) if caps else None


def compute_spacing_weights(
    count: int, weights: Optional[Sequence[float]] = None
) -> list[float]:
    """Independent gap weight function: non-negative weights summing to one."""

    if count <= 0:
        return []
    if weights is None:
        return [1.0 / count] * count
    values = [float(value) for value in weights]
    if len(values) != count:
        raise ValueError("weights length must equal gap count")
    if any(value < 0 for value in values):
        raise ValueError("weights must be non-negative")
    total = sum(values)
    if total <= 0:
        raise ValueError("weights sum must be positive")
    return [value / total for value in values]


class TargetEllipseSpacingOptimizer:
    """Allocate horizontal positions within target ellipse layer widths."""

    def __init__(
        self,
        spacing_config: SpacingConfig,
        canvas_config: Optional[CanvasConfig] = None,
        weights: Optional[Sequence[float]] = None,
    ):
        self.spacing_config = spacing_config
        self.canvas_config = canvas_config
        self.weights = weights

    @staticmethod
    def target_width_for_layer(
        y: float, width: float, height: float, eta: float = 0.0
    ) -> float:
        if height <= 0:
            return width
        t = 2.0 * y / height - 1.0
        radicand = min(1.0, max(0.0, 1.0 - t * t))
        return max(0.0, width * math.sqrt(radicand) * (1.0 + eta * t))

    def allocate_layer(
        self,
        layer_index: int,
        target_width: float,
        object_widths: Sequence[float],
        min_gaps: Sequence[float],
        left_margin: float,
        right_margin: float,
        center_x: float,
        objects: Optional[Sequence[int]] = None,
        is_endpoint: bool = False,
    ) -> dict:
        qs = [float(q) for q in object_widths]
        count = len(qs)
        gaps_count = max(0, count - 1)
        if len(min_gaps) != gaps_count:
            raise ValueError("min_gaps length must equal object count minus one")
        min_gap_values = [float(gap) for gap in min_gaps]
        required_width = (
            float(left_margin)
            + float(right_margin)
            + sum(qs)
            + sum(min_gap_values)
        )
        if is_endpoint:
            effective_target = max(float(target_width), required_width)
            overflow = 0.0
        else:
            effective_target = float(target_width)
            overflow = max(0.0, required_width - effective_target)
        overflow_diagnostic = None
        if (not is_endpoint) and overflow > 1e-9:
            overflow_diagnostic = {
                "type": "HORIZONTAL_OVERFLOW",
                "code": "HORIZONTAL_OVERFLOW",
                "layer_index": layer_index,
                "layer": layer_index,
                "overflow": overflow,
                "target_width": float(target_width),
                "required_width": required_width,
                "object_widths": list(qs),
                "minimum_gaps": list(min_gap_values),
            }

        if count <= 1 or overflow > 1e-9:
            gaps = list(min_gap_values)
        else:
            slack = effective_target - required_width
            cap = self.spacing_config.spacing_cap()
            if cap is None or slack <= 1e-9:
                gaps = list(min_gap_values)
            else:
                weights = compute_spacing_weights(gaps_count, self.weights)
                gaps = [
                    min(
                        min_gap_values[i] + weights[i] * slack,
                        max(min_gap_values[i], cap),
                    )
                    for i in range(gaps_count)
                ]

        occupied_width = (
            float(left_margin)
            + float(right_margin)
            + sum(qs)
            + sum(gaps)
        )
        cursor = center_x - occupied_width / 2.0 + float(left_margin)
        positions = []
        for i, q in enumerate(qs):
            positions.append(cursor + q / 2.0)
            if i < len(gaps):
                cursor += q + gaps[i]

        endpoint_capacity = None
        if is_endpoint:
            endpoint_capacity = {
                "layer_index": layer_index,
                "mode": "endpoint_protection",
                "required_width": required_width,
                "target_width": float(target_width),
                "protected_width": effective_target,
                "protected": True,
            }

        return {
            "layer_index": layer_index,
            "objects": list(objects) if objects is not None else list(range(count)),
            "positions": positions,
            "gaps": gaps,
            "target_width": float(target_width),
            "effective_target_width": effective_target,
            "required_width": required_width,
            "occupied_width": occupied_width,
            "slack": effective_target - required_width,
            "utilization": (
                occupied_width / target_width if target_width > 0 else 0.0
            ),
            "overflow": overflow,
            "overflow_diagnostic": overflow_diagnostic,
            "endpoint_capacity": endpoint_capacity,
            "endpoint_protected": bool(is_endpoint),
            "natural_whitespace": occupied_width < effective_target - 1e-9,
        }
