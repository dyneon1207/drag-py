# coding: utf-8

"""Write comparable metrics for the default and shape-aware layouts."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from layout import SugiyamaLayout
from main import create_graph_from_file
from layering import ShapeAwareLayering


def run_layout(input_path: str, mode: str) -> dict:
    layout = SugiyamaLayout(create_graph_from_file(input_path))
    if mode == "shape-aware":
        layout.reg_module(ShapeAwareLayering())
    layout.run()
    metrics = [asdict(item) for item in layout.layout_metrics]
    history = getattr(layout.layering_module, "iteration_history", [])
    route1 = getattr(layout, "route1_components", [])
    return {
        "mode": mode,
        "components": len(metrics),
        "dimensions": {"width": layout.width(), "height": layout.height()},
        "metrics": metrics,
        "iterations": len(history),
        "conflicts": layout.conflicts,
        "route1_components": route1,
        "totals": {
            "conflict_count": len(layout.conflicts),
            "height": max((item["height"] for item in metrics), default=0),
            "total_layers": sum(item["height"] for item in metrics),
            "total_edge_span": sum(item["total_edge_span"] for item in metrics),
            "long_edge_count": sum(item["long_edge_count"] for item in metrics),
            "dummy_node_count": sum(item["dummy_node_count"] for item in metrics),
            "crossing_count": sum(item["crossing_count"] for item in metrics),
            "capacity_overflow_peak": max(
                (item["capacity_overflow_peak"] for item in route1), default=0.0
            ),
            "capacity_overflow_total": sum(
                item["capacity_overflow_total"] for item in route1
            ),
            "shape_error": sum(
                item["shape_error"] * item["layer_count"] for item in route1
            )
            / max(1, sum(item["layer_count"] for item in route1)),
            "min_gap_deficit_rate": sum(
                item["min_gap_deficit_rate"] for item in route1
            ),
            "geometric_crossing_count": sum(
                item["geometric_crossing_count"] for item in route1
            ),
            "overlap_count": sum(item["overlap_count"] for item in route1),
            "edge_node_penetration_count": sum(
                item["edge_node_penetration_count"] for item in route1
            ),
            "accepted_components": sum(
                1 for item in route1 if item["accepted"]
            ),
            "run_time": getattr(layout, "run_time", 0.0),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="data/test.txt")
    parser.add_argument("--output", default="layout-metrics.json")
    args = parser.parse_args()
    report = {
        "input": args.input,
        "layouts": {
            mode: run_layout(args.input, mode) for mode in ("default", "shape-aware")
        },
    }
    Path(args.output).write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"output={args.output}")


if __name__ == "__main__":
    main()
