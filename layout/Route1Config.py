# coding: utf-8

from dataclasses import dataclass, field
from math import isfinite
from typing import Callable, Optional

from positioning.CanvasConfig import CanvasConfig


ROUTE1_MODE_STRICT = "strict"
ROUTE1_MODE_CYCLE_REMOVED = "cycle_removed"


@dataclass
class Route1Config:
    """Explicit Route-I entry configuration; default layout stays unchanged."""

    mode: str = ROUTE1_MODE_STRICT
    canvas: CanvasConfig = field(default_factory=CanvasConfig.adaptive)
    measure_labels: bool = True
    label_font_family: str = "Times"
    label_font_size: float = 24.0
    label_rotation: float = 0.0
    label_measure_fn: Optional[
        Callable[[str, str, float, float], Optional[float]]
    ] = None

    widescreen_margin: Optional[float] = None
    canvas_for_layers: Optional[Callable[[list, float], CanvasConfig]] = None
    order_seconds: float = 120.0

    def __post_init__(self):
        if not isfinite(self.order_seconds) or self.order_seconds <= 0:
            raise ValueError("order_seconds must be finite and positive")
        if self.mode not in (
            ROUTE1_MODE_STRICT,
            ROUTE1_MODE_CYCLE_REMOVED,
        ):
            raise ValueError(
                "Route1Config.mode must be 'strict' or 'cycle_removed'"
            )
        if self.canvas is None:
            self.canvas = CanvasConfig.adaptive()
        if self.label_font_size <= 0:
            raise ValueError("label_font_size must be positive")

    @property
    def is_strict(self) -> bool:
        return self.mode == ROUTE1_MODE_STRICT
