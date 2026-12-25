# coding: utf-8

"""Route-I experiment runner (I-A .. I-H) built on the existing layout modules."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from crossing import BarycentricHeuristic, CrossingReduction
from graph import GraphAttr
from layering import (
    LpmLayering,
    NetworkSimpleLayering,
    ShapeAwareLayering,
    ShapeAwareLayeringOptions,
    ScyllaLayering,
)
from layout import (
    Route1Config,
    SugiyamaLayout,
    run_small_graph_benchmark as run_small_graph_benchmark_layout,
)
from main import create_graph_from_file
from positioning import CanvasConfig, FastAndSimplePositioning


EXPERIMENT_CANVAS = CanvasConfig.fixed(600.0, 480.0)
EXPERIMENT_FONT_SIZE = 24.0
EXPERIMENT_NODE_SIZE = 15.0
EXPERIMENT_NODE_DIST = 50.0


def experiment_metadata() -> dict:
    return {
        "canvas": EXPERIMENT_CANVAS.to_dict(),
        "font_size": EXPERIMENT_FONT_SIZE,
        "node_size": EXPERIMENT_NODE_SIZE,
        "node_dist": EXPERIMENT_NODE_DIST,
        "crossing_reduction": "BarycentricHeuristic",
        "edge_router": "SimpleEdgeRouter",
        "label_measurement": "cairo",
        "global_optimal_claim": False,
    }


def _experiment_attrs() -> GraphAttr:
    attrs = GraphAttr()
    attrs.node_size = EXPERIMENT_NODE_SIZE
    attrs.node_dist = EXPERIMENT_NODE_DIST
    return attrs


class NoOpCrossing(CrossingReduction):
    def run(self, h):
        return None


class NarrowTargetPositioning(FastAndSimplePositioning):
    def __init__(self, *args, narrow_factor: float = 0.5, **kwargs):
        super().__init__(*args, **kwargs)
        self.narrow_factor = narrow_factor

    def run(self, h, origin):
        dims, cross = super().run(h, origin)
        if self.use_target_widths and self.target_widths:
            self.target_widths = [t * self.narrow_factor for t in self.target_widths]
        return dims, cross


def _layout(
    input_path,
    layering=None,
    crossing=None,
    positioning=None,
    attrs=None,
    canvas_config=None,
):
    canvas = canvas_config or EXPERIMENT_CANVAS
    route1_config = Route1Config(
        canvas=canvas,
        measure_labels=True,
        label_font_size=EXPERIMENT_FONT_SIZE,
    )
    layout = SugiyamaLayout(
        create_graph_from_file(input_path),
        attrs or _experiment_attrs(),
        route1_config=route1_config,
    )
    if layering is not None:
        layout.reg_module(layering)
    if crossing is not None:
        layout.reg_module(crossing)
    if positioning is not None:
        if getattr(positioning, "nodes", None) is None:
            positioning.nodes = layout.nodes
            positioning.boxes = layout.boxes
        positioning.canvas_config = canvas
        layout.reg_module(positioning)
    layout.run()
    return layout


def _summary(layout) -> dict:
    components = getattr(layout, "route1_components", [])
    first = components[0] if components else {}
    return {
        "experiment_metadata": experiment_metadata(),
        "canvas_config": first.get("canvas_config"),
        "original_canvas": first.get("original_canvas"),
        "expanded_canvas": first.get("expanded_canvas"),
        "endpoint_capacity_mode": first.get("endpoint_capacity_mode"),
        "boundary_fallback_reason": first.get("boundary_fallback_reason"),
        "dimensions": {"width": layout.width(), "height": layout.height()},
        "conflict_count": len(layout.conflicts),
        "conflicts": layout.conflicts,
        "components": len(components),
        "layer_count": sum(c["layer_count"] for c in components),
        "topological_layer_count": sum(
            c["topological_layer_count"] for c in components
        ),
        "moved_nodes": sum(len(c["moved_nodes"]) for c in components),
        "dummy_node_count": sum(c["dummy_node_count"] for c in components),
        "ordering_crossing_count": sum(
            c["ordering_crossing_count"] for c in components
        ),
        "geometric_crossing_count": sum(
            c["geometric_crossing_count"] for c in components
        ),
        "capacity_overflow_peak": max(
            (c["capacity_overflow_peak"] for c in components), default=0.0
        ),
        "capacity_overflow_total": sum(
            c["capacity_overflow_total"] for c in components
        ),
        "outer_contour_error": sum(
            c["outer_contour_error"] * max(1, c["layer_count"])
            for c in components
        )
        / max(1, sum(max(1, c["layer_count"]) for c in components)),
        "min_gap_deficit_rate": sum(
            c["min_gap_deficit_rate"] for c in components
        ),
        "overlap_count": sum(c["overlap_count"] for c in components),
        "edge_node_penetration_count": sum(
            c["edge_node_penetration_count"] for c in components
        ),
        "accepted_components": sum(1 for c in components if c["accepted"]),
        "run_time": getattr(layout, "run_time", 0.0),
        "route1_components": components,
    }


def experiment_a(input_path: str) -> dict:
    """I-A strict baseline comparison."""

    modes = {
        "longest-path": LpmLayering(),
        "network-simplex": NetworkSimpleLayering(),
        "scylla": ScyllaLayering(),
        "shape-aware-minimum": ShapeAwareLayering(
            ShapeAwareLayeringOptions(fixed_minimum_height=True)
        ),
    }
    results = {}
    for name, layering in modes.items():
        try:
            results[name] = _summary(_layout(input_path, layering=layering))
        except Exception as error:  # keep other candidates available
            results[name] = {"error": str(error)}
    return results


def experiment_b(input_path: str, **options) -> dict:
    """I-B legal relayer search at fixed minimum height."""

    shape_options = ShapeAwareLayeringOptions(
        fixed_minimum_height=True,
        **{k: v for k, v in options.items() if hasattr(ShapeAwareLayeringOptions(), k)},
    )
    baseline = _summary(_layout(input_path, layering=LpmLayering()))
    relayout = _summary(
        _layout(input_path, layering=ShapeAwareLayering(shape_options))
    )
    return {"longest-path": baseline, "shape-aware-relayer": relayout}


def experiment_c(input_path: str) -> dict:
    """I-C equidistant versus nonuniform vertical spacing."""

    equal = _summary(
        _layout(
            input_path,
            layering=ShapeAwareLayering(
                ShapeAwareLayeringOptions(use_nonuniform_y=False)
            ),
        )
    )
    nonuniform = _summary(
        _layout(
            input_path,
            layering=ShapeAwareLayering(
                ShapeAwareLayeringOptions(use_nonuniform_y=True)
            ),
        )
    )
    return {"equal-spacing": equal, "nonuniform-spacing": nonuniform}


def experiment_d(input_path: str) -> dict:
    """I-D ordering / horizontal coordinate linkage comparison."""

    attrs = GraphAttr()
    baseline = _layout(
        input_path,
        layering=LpmLayering(),
        crossing=NoOpCrossing(),
    )
    ordering_only = _layout(
        input_path,
        layering=LpmLayering(),
        crossing=BarycentricHeuristic(),
    )
    x_only = _layout(
        input_path,
        layering=LpmLayering(),
        crossing=BarycentricHeuristic(),
        positioning=FastAndSimplePositioning(
            attrs, target_aspect_ratio=1.5, max_width_scale=3.0
        ),
    )
    layer_only = _layout(
        input_path,
        layering=ShapeAwareLayering(
            ShapeAwareLayeringOptions(
                use_nonuniform_y=False,
                use_target_widths=False,
                optimize_horizontal=False,
            )
        ),
        crossing=BarycentricHeuristic(),
    )
    joint = _layout(
        input_path, layering=ShapeAwareLayering(ShapeAwareLayeringOptions())
    )
    return {
        "baseline-no-crossing": _summary(baseline),
        "ordering-only": _summary(ordering_only),
        "x-only": _summary(x_only),
        "layer-change": _summary(layer_only),
        "joint": _summary(joint),
    }


def experiment_f(input_path: str) -> dict:
    """I-F fixed spacing / target-width uniform / target-width optimized."""

    configs = {
        "fixed-spacing": ShapeAwareLayeringOptions(
            use_target_widths=False, optimize_horizontal=False
        ),
        "target-uniform": ShapeAwareLayeringOptions(
            use_target_widths=True, optimize_horizontal=False
        ),
        "target-optimized": ShapeAwareLayeringOptions(
            use_target_widths=True, optimize_horizontal=True
        ),
    }
    results = {
        name: _summary(_layout(input_path, layering=ShapeAwareLayering(options)))
        for name, options in configs.items()
    }
    results["contour_error_delta"] = (
        results["target-optimized"]["outer_contour_error"]
        - results["target-uniform"]["outer_contour_error"]
    )
    results["contour_error_delta_vs_fixed"] = (
        results["target-optimized"]["outer_contour_error"]
        - results["fixed-spacing"]["outer_contour_error"]
    )
    return results


def experiment_g(input_path: str, narrow_factor: float = 0.5) -> dict:
    """I-G report horizontal capacity conflicts and compare repair paths."""

    attrs = _experiment_attrs()
    route1_config = Route1Config(
        canvas=EXPERIMENT_CANVAS,
        measure_labels=True,
        label_font_size=EXPERIMENT_FONT_SIZE,
    )
    narrow_layout = SugiyamaLayout(
        create_graph_from_file(input_path), attrs, route1_config=route1_config
    )
    narrow_layout.reg_module(ShapeAwareLayering(ShapeAwareLayeringOptions()))
    narrow_layout.reg_module(
        NarrowTargetPositioning(
            attrs,
            narrow_layout.nodes,
            narrow_layout.boxes,
            target_aspect_ratio=1.5,
            max_width_scale=3.0,
            narrow_factor=narrow_factor,
            canvas_config=EXPERIMENT_CANVAS,
        )
    )
    narrow_layout.run()
    repaired = _layout(input_path, layering=ShapeAwareLayering())
    nonuniform_repair = _layout(
        input_path,
        layering=ShapeAwareLayering(
            ShapeAwareLayeringOptions(use_nonuniform_y=True)
        ),
    )
    return {
        "narrow": _summary(narrow_layout),
        "nonuniform-repair": _summary(nonuniform_repair),
        "widened-repair": _summary(repaired),
        "horizontal_conflicts": [
            c for c in narrow_layout.conflicts if c.get("type") == "horizontal_capacity"
        ],
    }


def experiment_h(input_path: str) -> dict:
    """I-H spacing utilization per layer."""

    layout = _layout(input_path, layering=ShapeAwareLayering())
    layers = []
    for c in layout.route1_components:
        for idx, utilization in enumerate(c["layer_utilization"]):
            layers.append(
                {
                    "layer": idx,
                    "target_width": c["layer_target_widths"][idx]
                    if idx < len(c["layer_target_widths"])
                    else None,
                    "occupied_width": c["layer_occupied_widths"][idx]
                    if idx < len(c["layer_occupied_widths"])
                    else None,
                    "utilization": utilization,
                    "overflow": c["capacity_overflow_per_layer"][idx]
                    if idx < len(c["capacity_overflow_per_layer"])
                    else None,
                }
            )
    values = [item["utilization"] for item in layers]
    return {
        "layers": layers,
        "mean_utilization": sum(values) / max(1, len(values)),
        "min_utilization": min(values, default=0.0),
        "max_utilization": max(values, default=0.0),
    }


def find_counterexamples(records: dict) -> list[dict]:
    """I-E: detect the counterexample patterns described in the plan."""

    found = []
    for name, left in records.items():
        if "error" in left:
            continue
        for other_name, right in records.items():
            if other_name == name or "error" in right:
                continue
            if (
                left["capacity_overflow_total"] > right["capacity_overflow_total"]
                and left["outer_contour_error"] <= right["outer_contour_error"]
            ):
                found.append(
                    {
                        "type": "capacity_improved_without_contour_gain",
                        "from": name,
                        "to": other_name,
                    }
                )
            if (
                left["layer_count"] < right["layer_count"]
                and (
                    left["geometric_crossing_count"]
                    > right["geometric_crossing_count"]
                    or left["min_gap_deficit_rate"]
                    > right["min_gap_deficit_rate"]
                    or left["edge_node_penetration_count"]
                    > right["edge_node_penetration_count"]
                )
            ):
                found.append(
                    {"type": "lower_height_worse_readability", "from": name, "to": other_name}
                )
    return found


def experiment_e(input_path: str) -> list[dict]:
    """I-E: search counterexample patterns across baseline comparisons."""

    return find_counterexamples(experiment_c(input_path))


EXPERIMENTS = {
    "I-A": experiment_a,
    "I-B": experiment_b,
    "I-C": experiment_c,
    "I-D": experiment_d,
    "I-E": experiment_e,
    "I-F": experiment_f,
    "I-G": experiment_g,
    "I-H": experiment_h,
}


def run_experiment(input_path: str, experiment: str) -> dict:
    if experiment not in EXPERIMENTS:
        raise ValueError(f"Unknown experiment: {experiment}")
    return EXPERIMENTS[experiment](input_path)


def archive_experiments(input_path: str, output_path: str = None) -> dict:
    """Run and archive I-A .. I-H under one shared fixed experiment configuration."""

    metadata = experiment_metadata()
    results = {}
    for name in EXPERIMENTS:
        try:
            results[name] = run_experiment(input_path, name)
        except Exception as error:
            results[name] = {
                "error": str(error),
                "failure_stage": "experiment_archive",
                "failure_reason": str(error),
                "fallback_reason": None,
            }
    record = {
        "metadata": metadata,
        "experiments": list(EXPERIMENTS.keys()),
        "results": results,
        "reproducible": True,
    }
    if output_path is not None:
        Path(output_path).write_text(
            json.dumps(record, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
    return record


def run_small_graph_benchmark(input_path: str, width: float = 400.0, **kwargs) -> dict:
    """Small-graph fixed-layer MILP benchmark wrapper for file inputs."""

    graph = create_graph_from_file(input_path)
    return run_small_graph_benchmark_layout(graph, width=width, **kwargs)


small_graph_milp_benchmark = run_small_graph_benchmark


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="data/test.txt")
    parser.add_argument("--experiment", default="I-A")
    parser.add_argument("--output", default="route1-experiment.json")
    args = parser.parse_args()
    result = {
        "input": args.input,
        "experiment": args.experiment,
        "result": run_experiment(args.input, args.experiment),
    }
    Path(args.output).write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"output={args.output}")


if __name__ == "__main__":
    main()
