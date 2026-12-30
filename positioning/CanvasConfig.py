# coding: utf-8

from dataclasses import dataclass
from typing import Callable, Optional


WIDE_X, WIDE_Y = 5, 6
BASE_UNIT = 3840 // WIDE_X


@dataclass(frozen=True)
class CanvasConfig:
    """Route-I canvas mode: fixed evaluation, aspect search or adaptive output."""

    mode: str = "adaptive"
    width: Optional[float] = None
    height: Optional[float] = None
    aspect_ratio: Optional[float] = None
    max_width_scale: Optional[float] = None

    def __post_init__(self):
        if self.mode not in ("fixed", "aspect", "adaptive"):
            raise ValueError(
                "CanvasConfig.mode must be 'fixed', 'aspect' or 'adaptive'"
            )
        if self.width is not None and self.width <= 0:
            raise ValueError("CanvasConfig.width must be positive")
        if self.height is not None and self.height <= 0:
            raise ValueError("CanvasConfig.height must be positive")
        if self.mode == "fixed":
            if self.width is None or self.height is None:
                raise ValueError("fixed canvas requires width and height")
        elif self.mode == "aspect":
            if self.aspect_ratio is None or self.aspect_ratio <= 0:
                raise ValueError("aspect canvas requires a positive aspect_ratio")
        else:
            if self.width is not None or self.height is not None:
                raise ValueError(
                    "adaptive canvas must not fix width or height"
                )

    @classmethod
    def fixed(cls, width: float, height: float) -> "CanvasConfig":
        return cls(mode="fixed", width=float(width), height=float(height))

    @classmethod
    def aspect(cls, aspect_ratio: float) -> "CanvasConfig":
        return cls(mode="aspect", aspect_ratio=float(aspect_ratio))

    @classmethod
    def adaptive(
        cls, max_width_scale: Optional[float] = None
    ) -> "CanvasConfig":
        return cls(mode="adaptive", max_width_scale=max_width_scale)

    def to_dict(self) -> dict:
        return {
            "mode": self.mode,
            "width": self.width,
            "height": self.height,
            "aspect_ratio": self.aspect_ratio,
            "max_width_scale": self.max_width_scale,
        }


def binary_search_canvas_height(
    aspect_ratio: float,
    is_feasible: Callable[[float, float], bool],
    lower: float = 1e-3,
    upper: float = 1e4,
    iterations: int = 60,
) -> Optional[float]:
    """Search the minimum feasible height at a fixed width/height aspect ratio."""

    if aspect_ratio <= 0:
        raise ValueError("aspect_ratio must be positive")
    if lower <= 0 or upper <= lower:
        raise ValueError("search bounds must satisfy 0 < lower < upper")
    if not is_feasible(aspect_ratio * upper, upper):
        return None
    low, high = float(lower), float(upper)
    for _ in range(iterations):
        mid = (low + high) / 2.0
        if is_feasible(aspect_ratio * mid, mid):
            high = mid
        else:
            low = mid
    return high
