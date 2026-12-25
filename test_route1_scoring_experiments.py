# coding: utf-8

import json

import pytest
from igraph import Graph as Digraph

from graph import Graph, GraphAttr
from layout import (
    Route1CandidateManager,
    Route1Config,
    Route1StageError,
    SugiyamaLayout,
    lexicographic_key,
    objective_submetrics,
    rank_candidates,
    run_small_graph_benchmark,
)
from layering import ShapeAwareLayering
from positioning import CanvasConfig


def make_graph(edges):
    graph = Graph(Digraph(directed=True))
    for edge in edges:
        graph.add_edge(*edge)
    return graph


def metric_report(**overrides):
    report = {
        "strict_direction_valid": True,
        "overlap_count": 0,
        "ordering_consistent": True,
        "max_gap_deficit": 0.0,
        "total_gap_deficit": 0.0,
        "capacity_overflow_peak": 0.0,
        "geometric_crossing_count": 0,
        "edge_node_penetration_count": 0,
        "edge_node_penetration_sum": 0.0,
        "outer_contour_error": 0.0,
        "boundary_continuity": 0.0,
        "dummy_chain_curvature": 0.0,
        "dummy_chain_target_deviation": 0.0,
        "preferred_gap_deviation": 0.0,
        "reversed_edge_count": 0,
        "dummy_node_count": 0,
        "equal_spacing_deviation": 0.0,
    }
    report.update(overrides)
    return report


def test_lexicographic_key_locks_j1_to_j7_in_order():
    feasible = metric_report()
    assert lexicographic_key(feasible) < lexicographic_key(
        metric_report(strict_direction_valid=False)
    )
    assert lexicographic_key(feasible) < lexicographic_key(
        metric_report(overlap_count=1)
    )
    assert lexicographic_key(feasible) < lexicographic_key(
        metric_report(capacity_overflow_peak=0.1)
    )
    assert lexicographic_key(feasible) < lexicographic_key(
        metric_report(max_gap_deficit=1.0)
    )
    assert lexicographic_key(metric_report(max_gap_deficit=4, total_gap_deficit=20)) < (
        lexicographic_key(metric_report(max_gap_deficit=5, total_gap_deficit=10))
    )
    assert lexicographic_key(metric_report(max_gap_deficit=4, total_gap_deficit=10)) < (
        lexicographic_key(metric_report(max_gap_deficit=4, total_gap_deficit=20))
    )
    assert lexicographic_key(feasible) < lexicographic_key(
        metric_report(geometric_crossing_count=1)
    )
    assert lexicographic_key(feasible) < lexicographic_key(
        metric_report(edge_node_penetration_count=1)
    )
    assert lexicographic_key(feasible) < lexicographic_key(
        metric_report(outer_contour_error=0.1)
    )
    assert lexicographic_key(feasible) < lexicographic_key(
        metric_report(boundary_continuity=0.1)
    )
    assert lexicographic_key(feasible) < lexicographic_key(
        metric_report(dummy_chain_curvature=0.1)
    )
    assert lexicographic_key(feasible) < lexicographic_key(
        metric_report(dummy_chain_target_deviation=0.1)
    )
    assert lexicographic_key(feasible) < lexicographic_key(
        metric_report(preferred_gap_deviation=0.1)
    )
    assert lexicographic_key(feasible) < lexicographic_key(
        metric_report(reversed_edge_count=1)
    )
    assert lexicographic_key(feasible) < lexicographic_key(
        metric_report(dummy_node_count=1)
    )
    assert lexicographic_key(feasible) < lexicographic_key(
        metric_report(equal_spacing_deviation=0.1)
    )


def test_objective_submetrics_and_rank_candidates_follow_actual_geometry():
    layout = SugiyamaLayout(
        make_graph([(0, 1), (0, 2), (1, 3), (2, 3)]),
        route1_config=Route1Config(
            canvas=CanvasConfig.fixed(400, 300)
        ),
    )
    layout.reg_module(ShapeAwareLayering())
    layout.run()
    report = layout.route1_components[0]
    submetrics = objective_submetrics(report)
    assert submetrics["J1_hard_feasible"] is True
    for key in (
        "J2_max_gap_deficit",
        "J2_total_gap_deficit",
        "J3_geometric_crossing_count",
        "J4_outer_contour_error",
        "J5_dummy_chain_curvature",
        "J6_preferred_gap_deviation",
        "J7_dummy_node_count",
    ):
        assert key in submetrics
    assert report["objective_submetrics_after_route"] == submetrics
    assert report["objective_submetrics_before_order"]

    better = metric_report(outer_contour_error=0.1)
    worse = metric_report(
        outer_contour_error=0.5, geometric_crossing_count=5
    )
    ranked = rank_candidates([worse, better])
    assert ranked[0] is better


def test_candidate_manager_records_failure_stage_fallback_and_submetrics():
    graph = make_graph([(0, 1), (0, 2), (1, 3), (2, 3)])

    def failing_builder():
        raise Route1StageError("horizontal", "HORIZONTAL_OVERFLOW")

    def good_builder():
        layout = SugiyamaLayout(
            graph,
            route1_config=Route1Config(canvas=CanvasConfig.fixed(400, 300)),
        )
        layout.reg_module(ShapeAwareLayering())
        layout.run()
        return layout

    manager = Route1CandidateManager()
    result = manager.choose(
        [
            {
                "candidate_id": "primary",
                "builder": failing_builder,
                "before_order_metrics": {"ordering_crossing_count": 2},
            },
            {"candidate_id": "fallback", "builder": good_builder},
        ]
    )
    assert result["status"] == "ok"
    assert result["selected"]["candidate_id"] == "fallback"
    assert result["fallback_reason"]
    failed = result["records"][0]
    assert failed["status"] == "failed"
    assert failed["failure_stage"] == "horizontal"
    assert failed["failure_reason"] == "HORIZONTAL_OVERFLOW"
    assert "fallback_reason" in failed
    assert failed["objective_submetrics_before_order"] == {
        "ordering_crossing_count": 2
    }
    assert "objective_submetrics_after_route" in failed
    selected_report = result["selected"]["report"]
    assert selected_report["fallback_reason"]
    assert selected_report["objective_submetrics_before_order"]
    assert selected_report["objective_submetrics_after_route"]

    all_failed = manager.choose(
        [{"candidate_id": "only", "builder": failing_builder}]
    )
    assert all_failed["status"] == "failed"
    assert all_failed["fallback_reason"]


def test_route1_result_contains_full_field_contract():
    layout = SugiyamaLayout(
        make_graph([(0, 1), (0, 2), (1, 3), (2, 3)]),
        route1_config=Route1Config(
            canvas=CanvasConfig.fixed(400, 300)
        ),
    )
    layout.reg_module(ShapeAwareLayering())
    layout.run()
    report = layout.route1_components[0]
    required = [
        "canvas_config",
        "layer_assignments",
        "vertical_coordinates",
        "layer_ordering",
        "layer_target_widths",
        "layer_required_widths",
        "layer_occupied_widths",
        "layer_utilization",
        "layer_gap_values",
        "layer_gap_minimums",
        "layer_overflow_values",
        "d_k_screening_values",
        "endpoint_capacity",
        "endpoint_capacity_mode",
        "horizontal_adjustment_applied",
        "horizontal_adjustment_status",
        "boundary_candidates",
        "boundary_fallback_reason",
        "original_canvas",
        "expanded_canvas",
        "width_expansion_trigger_layer",
        "pre_expansion_overflow",
        "failure_stage",
        "failure_reason",
        "fallback_reason",
        "objective_submetrics_before_order",
        "objective_submetrics_after_route",
    ]
    for key in required:
        assert key in report, key
    assert report["layer_assignments"] == report["layer_assignment"]
    assert report["layer_ordering"] == report["ordering"]


def test_experiment_archive_uses_same_canvas_metrics_and_is_reproducible(tmp_path):
    from route1_experiments import archive_experiments

    path = tmp_path / "edges.txt"
    path.write_text("1 2\n1 3\n2 4\n3 4\n", encoding="utf-8")
    archive = archive_experiments(str(path))

    metadata = archive["metadata"]
    assert metadata["canvas"]["mode"] == "fixed"
    assert metadata["font_size"] == 24.0
    assert metadata["node_size"] == 15.0
    assert metadata["crossing_reduction"] == "BarycentricHeuristic"
    assert metadata["edge_router"] == "SimpleEdgeRouter"
    assert metadata["global_optimal_claim"] is False
    for name in ("I-A", "I-B", "I-C", "I-D", "I-E", "I-F", "I-G", "I-H"):
        assert name in archive["results"]
    json.dumps(archive, ensure_ascii=False)

    out = tmp_path / "archive.json"
    archive2 = archive_experiments(str(path), str(out))
    assert out.exists()
    loaded = json.loads(out.read_text(encoding="utf-8"))
    assert loaded["metadata"] == archive2["metadata"]
    assert set(loaded["results"]) == set(archive["results"])


def test_small_graph_benchmark_reproducible_and_declares_limit(tmp_path):
    graph = make_graph([(0, 1), (0, 2), (1, 3), (2, 3), (0, 3)])
    first = run_small_graph_benchmark(graph, width=400.0)
    second = run_small_graph_benchmark(graph, width=400.0)

    assert first["solved"] is True
    assert first["height"] == 3
    assert first["result"]["ranks"] == second["result"]["ranks"]
    assert first["result"]["overflow_max"] == pytest.approx(
        second["result"]["overflow_max"]
    )
    assert first["global_optimal_claim"] is False
    assert any("not" in text.lower() and "global" in text.lower() for text in first["limitations"])
    assert first["reproducible"] is True

    from route1_experiments import run_small_graph_benchmark as run_from_path

    path = tmp_path / "edges.txt"
    path.write_text("1 2\n1 3\n2 4\n3 4\n", encoding="utf-8")
    from_file = run_from_path(str(path), width=400.0)
    assert from_file["solved"] is True
    assert from_file["global_optimal_claim"] is False
