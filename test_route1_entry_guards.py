# coding: utf-8

import math

import pytest
from igraph import Graph as Digraph

from graph import Graph, GraphAttr
from layout import (
    CanvasConfig,
    Route1Config,
    Route1CycleError,
    SugiyamaLayout,
    binary_search_canvas_height,
)
from layering import ShapeAwareLayering, ShapeAwareLayeringOptions
from positioning import measure_graph_labels
from vec2 import vec2


def make_graph(edges):
    graph = Graph(Digraph(directed=True))
    for edge in edges:
        graph.add_edge(*edge)
    return graph


def graph_edges(graph):
    return sorted((e.source, e.target) for e in graph.g.es)


def test_route1_strict_mode_rejects_cycle_with_diagnostic():
    graph = make_graph([(0, 1), (1, 2), (2, 0)])
    before = graph_edges(graph)
    layout = SugiyamaLayout(graph, route1_config=Route1Config(mode="strict"))

    with pytest.raises(Route1CycleError) as error:
        layout.run()

    diagnostic = error.value.diagnostics
    assert diagnostic["is_dag"] is False
    assert diagnostic["cycle_count"] >= 1
    assert diagnostic["back_edges"] or diagnostic["two_cycles"]
    assert graph_edges(graph) == before
    assert layout.route1_diagnostics["strict_acceptance_eligible"] is False
    assert layout.route1_diagnostics["strict_direction_valid"] is False


def test_route1_cycle_removed_mode_marks_invalid_without_mutating_graph():
    graph = make_graph([(0, 1), (1, 2), (2, 0)])
    before = graph_edges(graph)
    before_nodes = graph.node_count()
    layout = SugiyamaLayout(
        graph, route1_config=Route1Config(mode="cycle_removed")
    )
    layout.run()

    diagnostics = layout.route1_diagnostics
    assert diagnostics["is_dag"] is False
    assert diagnostics["strict_direction_valid"] is False
    assert diagnostics["strict_acceptance_eligible"] is False
    assert diagnostics["cycle_diagnostics"]["cycle_count"] >= 1
    assert graph.node_count() == before_nodes
    assert graph_edges(graph) == before
    report = layout.route1_components[0]
    assert report["strict_direction_valid"] is False
    assert report["accepted"] is False


def test_route1_dag_in_cycle_removed_mode_is_not_strict_acceptance():
    graph = make_graph([(0, 1)])
    layout = SugiyamaLayout(
        graph, route1_config=Route1Config(mode="cycle_removed")
    )
    layout.run()

    assert layout.route1_diagnostics["is_dag"] is True
    assert layout.route1_diagnostics["strict_direction_valid"] is False
    assert layout.route1_diagnostics["strict_acceptance_eligible"] is False
    report = layout.route1_components[0]
    assert report["strict_direction_valid"] is False
    assert report["accepted"] is False


def test_route1_multi_component_is_explicitly_not_evaluable():
    graph = make_graph([(0, 1), (2, 3)])
    layout = SugiyamaLayout(graph, route1_config=Route1Config())
    layout.run()

    diagnostics = layout.route1_diagnostics
    assert diagnostics["component_count"] == 2
    assert diagnostics["non_isolated_component_count"] == 2
    assert diagnostics["global_multicomponent_evaluable"] is False
    assert diagnostics["evaluation_status"] == "not_evaluable"
    assert diagnostics["unevaluable_reason"]
    assert diagnostics["strict_acceptance_eligible"] is False
    assert len(diagnostics["component_canvas_diagnostics"]) == 2


def test_route1_isolated_node_recorded_separately():
    graph = make_graph([(0, 1)])
    graph.add_node()
    layout = SugiyamaLayout(graph, route1_config=Route1Config())
    layout.run()

    diagnostics = layout.route1_diagnostics
    assert diagnostics["global_multicomponent_evaluable"] is True
    assert diagnostics["isolated_nodes"] == [2]
    assert diagnostics["isolated_node_records"] == [
        {"node": 2, "excluded_from_source_sink_alignment": True}
    ]
    assert diagnostics["evaluation_status"] == "evaluated"


def test_route1_fixed_canvas_records_no_expansion():
    graph = make_graph([(0, 1), (0, 2), (1, 3), (2, 3)])
    canvas = CanvasConfig.fixed(400, 300)
    layout = SugiyamaLayout(
        graph,
        route1_config=Route1Config(canvas=canvas),
    )
    layout.reg_module(ShapeAwareLayering())
    layout.run()

    diagnostics = layout.route1_diagnostics
    assert diagnostics["canvas_config"]["mode"] == "fixed"
    assert diagnostics["original_canvas"] == {"width": 400.0, "height": 300.0}
    assert diagnostics["expanded_canvas"] == {"width": 400.0, "height": 300.0}
    assert diagnostics["width_expansion_applied"] is False
    assert diagnostics["width_expansion_trigger_layer"] is None
    assert len(diagnostics["pre_expansion_overflow"]) >= 1
    report = layout.route1_components[0]
    assert report["original_canvas"] == diagnostics["original_canvas"]
    assert report["canvas_config"]["mode"] == "fixed"


def test_route1_fixed_canvas_overflow_is_not_auto_expanded():
    graph = make_graph([(0, i) for i in range(1, 7)] + [(i, 7) for i in range(1, 7)])
    canvas = CanvasConfig.fixed(120, 300)
    layout = SugiyamaLayout(graph, route1_config=Route1Config(canvas=canvas))
    layout.reg_module(ShapeAwareLayering())
    layout.run()

    diagnostics = layout.route1_diagnostics
    assert diagnostics["original_canvas"] == {"width": 120.0, "height": 300.0}
    assert diagnostics["expanded_canvas"] == {"width": 120.0, "height": 300.0}
    assert diagnostics["width_expansion_applied"] is False
    assert max(diagnostics["pre_expansion_overflow"], default=0.0) > 0.0
    assert any(
        conflict.get("type") in ("horizontal_capacity", "capacity_width_infeasible")
        for conflict in layout.conflicts
    )


def test_route1_adaptive_canvas_records_expansion_details():
    graph = make_graph(
        [(0, i) for i in range(1, 9)] + [(i, 9) for i in range(1, 9)]
    )
    layout = SugiyamaLayout(
        graph,
        route1_config=Route1Config(canvas=CanvasConfig.adaptive()),
    )
    layout.reg_module(ShapeAwareLayering())
    layout.run()

    diagnostics = layout.route1_diagnostics
    original = diagnostics["original_canvas"]
    expanded = diagnostics["expanded_canvas"]
    assert diagnostics["canvas_config"]["mode"] == "adaptive"
    assert original["height"] == pytest.approx(expanded["height"])
    assert expanded["width"] > original["width"]
    assert diagnostics["width_expansion_applied"] is True
    assert diagnostics["width_expansion_trigger_layer"] is not None
    assert max(diagnostics["pre_expansion_overflow"]) > 0.0


def test_route1_label_measurement_participates_in_effective_width():
    def measure(text, family, size, rotation):
        return len(text) * size

    short_graph = make_graph([(0, 1)])
    short_graph.set_node_attr(0, "label", "A")
    short_graph.set_node_attr(1, "label", "B")
    long_graph = make_graph([(0, 1)])
    long_graph.set_node_attr(0, "label", "LONG_LABEL_TEXT")
    long_graph.set_node_attr(1, "label", "B")

    short_layout = SugiyamaLayout(
        short_graph,
        route1_config=Route1Config(label_measure_fn=measure),
    )
    short_layout.run()
    long_layout = SugiyamaLayout(
        long_graph,
        route1_config=Route1Config(label_measure_fn=measure),
    )
    long_layout.run()

    short_report = short_layout.route1_components[0]
    long_report = long_layout.route1_components[0]
    assert short_report["labels_verified"] is True
    assert short_report["label_validation_status"] == "verified"
    assert long_report["labels_verified"] is True
    assert max(long_report["layer_required_widths"]) > max(
        short_report["layer_required_widths"]
    )
    assert long_layout.positioning_module.label_geometries[0].width == pytest.approx(
        len("LONG_LABEL_TEXT") * 24.0
    )


def test_route1_missing_label_measurement_is_marked_unverified():
    graph = make_graph([(0, 1)])
    layout = SugiyamaLayout(
        graph,
        route1_config=Route1Config(measure_labels=False),
    )
    layout.run()

    report = layout.route1_components[0]
    assert report["labels_verified"] is False
    assert report["label_validation_status"] == "标签未验证"
    assert set(report["label_unverified_nodes"]) == {0, 1}
    assert layout.route1_diagnostics["label_validation_status"] == "标签未验证"
    assert layout.route1_diagnostics["labels_verified"] is False


def test_default_cairo_label_measurement_is_real():
    graph = make_graph([(0, 1)])
    graph.set_node_attr(0, "label", "VENT_1")

    geometries = measure_graph_labels(graph)

    assert geometries[0].verified is True
    assert geometries[0].source == "measured"
    assert geometries[0].width > 0.0


def test_canvas_config_validation_and_aspect_binary_search():
    with pytest.raises(ValueError):
        CanvasConfig.fixed(100, 0)
    with pytest.raises(ValueError):
        CanvasConfig.aspect(-1.0)
    with pytest.raises(ValueError):
        CanvasConfig(mode="unknown")

    height = binary_search_canvas_height(
        1.5, lambda width, h: h >= 300.0, lower=1.0, upper=1000.0
    )
    assert height == pytest.approx(300.0, abs=1e-6)
    assert binary_search_canvas_height(
        1.5, lambda width, h: False, lower=1.0, upper=100.0
    ) is None


@pytest.mark.parametrize("mode", ["default", "longest_path", "shape"])
def test_original_endpoints_exclude_temporary_dag_endpoints(mode):
    graph = make_graph([(0, 1), (1, 2), (2, 0), (3, 1), (1, 4)])
    config = Route1Config(mode="cycle_removed") if mode != "default" else None
    layout = SugiyamaLayout(graph, route1_config=config)
    if mode == "shape":
        layout.reg_module(ShapeAwareLayering())
    layout.run()
    report = layout.route1_components[0]
    ranks = report["layer_assignment"]
    assert report["source_count"] == report["sink_count"] == 1
    assert report["sources_aligned"] and report["sinks_aligned"]
    assert ranks[3] == 1 and ranks[4] == report["layer_count"]
    assert 1 < ranks[0] < ranks[1] < ranks[2] < ranks[4]
    assert (2, 0) in {(p.u, p.v) for p in layout.edges()}
