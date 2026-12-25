# coding: utf-8

import importlib
import math
from dataclasses import dataclass
from typing import Callable, Mapping, Optional, Sequence


UNVERIFIED_LABEL_STATUS = "标签未验证"


@dataclass(frozen=True)
class LabelGeometry:
    node: int
    text: str
    width: float
    verified: bool
    font_family: str = "Times"
    font_size: float = 24.0
    rotation: float = 0.0
    source: str = "measured"
    height: float = 0.0


def _load_cairo_backend():
    for name in ("cairo", "cairocffi"):
        try:
            return importlib.import_module(name)
        except Exception:
            continue
    return None


def measure_text_cairo(
    text: str,
    font_family: str = "Times",
    font_size: float = 24.0,
    rotation: float = 0.0,
) -> Optional[float]:
    """Measure rendered text width with the same font settings as SVG output."""

    cairo = _load_cairo_backend()
    if cairo is None:
        return None
    try:
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1, 1)
        context = cairo.Context(surface)
        context.select_font_face(
            str(font_family), cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL
        )
        context.set_font_size(float(font_size))
        extents = context.text_extents(str(text))
        width = float(extents[2] if isinstance(extents, tuple) else extents.width)
        height = float(
            extents[3] if isinstance(extents, tuple) else extents.height
        )
        if rotation:
            radians = math.radians(float(rotation))
            rotated_width = abs(math.cos(radians)) * width + abs(
                math.sin(radians)
            ) * height
            return max(0.0, rotated_width)
        return max(0.0, width)
    except Exception:
        return None


def measure_graph_labels(
    graph,
    font_family: str = "Times",
    font_size: float = 24.0,
    rotation: float = 0.0,
    measure_fn: Optional[Callable[[str, str, float, float], Optional[float]]] = None,
) -> dict[int, LabelGeometry]:
    """Measure every graph node label; failures stay explicitly unverified."""

    geometries: dict[int, LabelGeometry] = {}
    measure = measure_fn or measure_text_cairo
    for u in graph.get_all_nodes():
        try:
            raw_label = graph.get_node_attr(u, "label")
        except Exception:
            raw_label = None
        text = str(u) if raw_label is None else str(raw_label)
        width = None
        try:
            width = measure(text, font_family, font_size, rotation)
        except Exception:
            width = None
        verified = (
            width is not None
            and isinstance(width, (int, float))
            and math.isfinite(float(width))
            and float(width) >= 0.0
        )
        geometries[u] = LabelGeometry(
            node=u,
            text=text,
            width=float(width) if verified else 0.0,
            verified=verified,
            font_family=font_family,
            font_size=font_size,
            rotation=rotation,
            source="measured" if verified else "unverified",
        )
    return geometries


def label_validation_summary(
    geometries: Mapping[int, LabelGeometry],
    nodes: Optional[Sequence[int]] = None,
) -> tuple[str, list[int]]:
    """Return status text and nodes whose labels were not really measured."""

    target_nodes = list(geometries.keys()) if nodes is None else list(nodes)
    unverified = sorted(
        u
        for u in target_nodes
        if u not in geometries or not geometries[u].verified
    )
    status = UNVERIFIED_LABEL_STATUS if unverified else "verified"
    return status, unverified
