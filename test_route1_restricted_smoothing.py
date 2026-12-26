# coding: utf-8

import pytest
from igraph import Graph as Digraph

from crossing import BarycentricHeuristic
from graph import Graph, GraphAttr, Subgraph
from layout import Route1Config, SugiyamaLayout
from layering import LpmLayering, ShapeAwareLayering, ShapeAwareLayeringOptions
from layering.Route1Analysis import boundary_path_analysis
from positioning import (
    FastAndSimplePositioning,
    RestrictedSmoothingOptimizer,
    SmoothingConfig,
    project_layer_positions,
    solve_chain_smoothing,
)
from positioning.ChainTargets import build_chain_data
from vec2 import vec2


def make_graph(edges):
    graph = Graph(Digraph(directed=True))
    for edge in edges:
        graph.add_edge(*edge)
    return graph


def test_solve_chain_smoothing_balances_target_curvature_and_displacement():
    config = SmoothingConfig(w1=1.0, w2=0.0, w3=1.0)
    result = solve_chain_smoothing(
        old_xs=[100.0],
        target_xs=[150.0],
        start_x=0.0,
        end_x=200.0,
        config=config,
    )
    assert result == pytest.approx([125.0])

    curvature_only = SmoothingConfig(w1=0.0, w2=1.0, w3=0.0)
    result = solve_chain_smoothing(
        old_xs=[180.0],
        target_xs=[180.0],
        start_x=0.0,
        end_x=200.0,
        config=curvature_only,
    )
    assert result == pytest.approx([100.0])


def test_project_layer_positions_keeps_fixed_real_nodes_and_hard_constraints():
    result = project_layer_positions(
        positions=[100.0, 10.0, 200.0],
        object_widths=[20.0, 10.0, 20.0],
        fixed=[True, False, True],
        min_gap=10.0,
        target_width=400.0,
        center=100.0,
        left_margin=5.0,
        right_margin=5.0,
    )
    assert result[0] == pytest.approx(100.0)
    assert result[2] == pytest.approx(200.0)
    assert result[1] == pytest.approx(125.0)
    assert result[1] - result[0] >= (20.0 + 10.0) / 2 + 10.0 - 1e-6
    assert result[2] - result[1] >= (10.0 + 20.0) / 2 + 10.0 - 1e-6

    with pytest.raises(Exception):
        project_layer_positions(
            positions=[100.0, 110.0],
            object_widths=[20.0, 20.0],
            fixed=[True, True],
            min_gap=10.0,
            target_width=400.0,
            center=100.0,
            left_margin=5.0,
            right_margin=5.0,
        )


def _make_chain_hierarchy():
    graph = make_graph([(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (0, 5)])
    h = LpmLayering().run(Subgraph(graph))
    h.add_dummy_nodes()
    BarycentricHeuristic().run(h)
    return h


def test_restricted_smoothing_moves_only_dummy_nodes_and_keeps_constraints():
    h = _make_chain_hierarchy()
    positioning = FastAndSimplePositioning(GraphAttr, nodes=None, boxes=None)
    positioning.run(h, vec2())
    demands = positioning.layer_demand(h)
    chain_data = build_chain_data(h)
    boundary = boundary_path_analysis(h.graph())
    real_before = {
        u: (positioning.nodes[u].pos.x, positioning.nodes[u].pos.y)
        for u in h.graph().get_all_nodes()
        if not h.graph().is_dummy_node(u)
    }
    order_before = [list(layer) for layer in h.layers]
    dummy_before = {
        u: positioning.nodes[u].pos.x
        for u in h.graph().get_all_nodes()
        if h.graph().is_dummy_node(u)
    }
    target_widths = [max(d["R"] + 200.0, 400.0) for d in demands]

    optimizer = RestrictedSmoothingOptimizer(
        SmoothingConfig(w1=1.0, w2=1.0, w3=1.0, max_iterations=20)
    )
    diagnostics = optimizer.smooth(
        h,
        positioning.nodes,
        demands,
        target_widths,
        center=100.0,
        chain_data=chain_data,
        boundary_analysis=boundary,
        fixed_canvas=True,
        original_canvas={"width": 400.0, "height": 500.0},
        max_width_scale=2.0,
    )

    for u, (x, y) in real_before.items():
        assert positioning.nodes[u].pos.x == pytest.approx(x)
        assert positioning.nodes[u].pos.y == pytest.approx(y)
    assert [list(layer) for layer in h.layers] == order_before
    for layer, demand in zip(h.layers, demands):
        xs = [positioning.nodes[u].pos.x for u in layer]
        for i in range(len(xs) - 1):
            gap = xs[i + 1] - xs[i] - (demand["q"][i] + demand["q"][i + 1]) / 2
            assert gap >= demand["g_min"] - 1e-6
    for key in (
        "smoothing_status",
        "smoothing_iterations",
        "max_curvature_before",
        "max_curvature_after",
        "max_target_deviation",
        "smoothing_fallback_reason",
        "original_canvas",
        "expanded_canvas",
    ):
        assert key in diagnostics
    assert diagnostics["smoothing_iterations"] <= 20
    assert any(
        abs(positioning.nodes[u].pos.x - x) > 1e-6
        for u, x in dummy_before.items()
    )
    assert diagnostics["edges"]
    assert all(edge["iterations"] <= 20 for edge in diagnostics["edges"])


def test_restricted_smoothing_falls_back_when_constraints_infeasible():
    h = _make_chain_hierarchy()
    positioning = FastAndSimplePositioning(GraphAttr, nodes=None, boxes=None)
    positioning.run(h, vec2())
    demands = positioning.layer_demand(h)
    chain_data = build_chain_data(h)
    boundary = boundary_path_analysis(h.graph())
    dummy_before = {
        u: positioning.nodes[u].pos.x
        for u in h.graph().get_all_nodes()
        if h.graph().is_dummy_node(u)
    }
    optimizer = RestrictedSmoothingOptimizer(SmoothingConfig())
    diagnostics = optimizer.smooth(
        h,
        positioning.nodes,
        demands,
        [10.0] * len(demands),
        center=200.0,
        chain_data=chain_data,
        boundary_analysis=boundary,
        fixed_canvas=True,
        original_canvas={"width": 400.0, "height": 500.0},
        max_width_scale=2.0,
    )

    assert diagnostics["smoothing_status"] in ("fallback", "partial_fallback")
    assert diagnostics["smoothing_fallback_reason"]
    for u, x in dummy_before.items():
        assert positioning.nodes[u].pos.x == pytest.approx(x)


def test_smoothing_config_rejects_invalid_values():
    with pytest.raises(ValueError):
        SmoothingConfig(max_iterations=0)
    with pytest.raises(ValueError):
        SmoothingConfig(max_iterations=21)
    with pytest.raises(ValueError):
        SmoothingConfig(w1=-1.0)
    with pytest.raises(ValueError):
        SmoothingConfig(w1=0.0, w2=0.0, w3=0.0)
    with pytest.raises(ValueError):
        FastAndSimplePositioning(GraphAttr, smoothing_w1=-1.0)


def test_restricted_smoothing_expands_horizontal_canvas_once_with_cap():
    h = _make_chain_hierarchy()
    positioning = FastAndSimplePositioning(GraphAttr, nodes=None, boxes=None)
    positioning.run(h, vec2())
    demands = positioning.layer_demand(h)
    chain_data = build_chain_data(h)
    boundary = boundary_path_analysis(h.graph())
    optimizer = RestrictedSmoothingOptimizer(SmoothingConfig())
    diagnostics = optimizer.smooth(
        h,
        positioning.nodes,
        demands,
        [200.0] * len(demands),
        center=100.0,
        chain_data=chain_data,
        boundary_analysis=boundary,
        fixed_canvas=False,
        original_canvas={"width": 200.0, "height": 500.0},
        current_canvas={"width": 200.0, "height": 500.0},
        max_width_scale=2.0,
    )

    assert diagnostics["width_expansion_applied"] is True
    assert diagnostics["expansion_factor"] > 1.0
    assert diagnostics["expanded_canvas"]["width"] <= 400.0 + 1e-6
    assert diagnostics["expanded_canvas"]["height"] == pytest.approx(500.0)
    assert diagnostics["smoothing_status"] == "applied"


def test_route1_layout_reports_smoothing_diagnostics():
    graph = make_graph([(i, i + 1) for i in range(10)] + [(0, 10)])
    layout = SugiyamaLayout(graph, route1_config=Route1Config())
    layout.reg_module(ShapeAwareLayering())
    layout.run()

    report = layout.route1_components[0]
    for key in (
        "smoothing_status",
        "smoothing_iterations",
        "max_curvature_before",
        "max_curvature_after",
        "max_target_deviation",
        "smoothing_fallback_reason",
        "smoothing_original_canvas",
        "smoothing_expanded_canvas",
    ):
        assert key in report
    assert report["smoothing_iterations"] <= 20
    assert report["smoothing_status"] in (
        "applied",
        "partial_fallback",
        "fallback",
        "skipped",
    )
    horizontal = report["horizontal_diagnostics"]
    assert horizontal["smoothing_status"] == report["smoothing_status"]


def test_post_scale_resmoothing_keeps_report_and_cycle_removed_layout_valid():
    graph = make_graph([(i, i + 1) for i in range(10)] + [(0, 10)])
    layout = SugiyamaLayout(
        graph, route1_config=Route1Config(mode="cycle_removed")
    )
    layout.reg_module(ShapeAwareLayering())
    layout.run()

    report = layout.route1_components[0]
    horizontal = report["horizontal_diagnostics"]
    assert report["smoothing_status"] in (
        "applied",
        "partial_fallback",
        "fallback",
        "skipped",
    )
    assert report["smoothing_status"] == horizontal["smoothing_status"]
    assert report["smoothing_iterations"] == horizontal[
        "smoothing_iterations"
    ]
    assert report["max_curvature_before"] == pytest.approx(
        horizontal["max_curvature_before"]
    )
    assert report["max_curvature_after"] == pytest.approx(
        horizontal["max_curvature_after"]
    )


def test_sugiyama_passes_smoothing_options_to_positioning():
    graph = make_graph([(i, i + 1) for i in range(6)] + [(0, 6)])
    layout = SugiyamaLayout(graph, route1_config=Route1Config())
    layout.reg_module(
        ShapeAwareLayering(
            ShapeAwareLayeringOptions(
                enable_smoothing=False,
                smoothing_w1=2.0,
                smoothing_w2=3.0,
                smoothing_w3=4.0,
                smoothing_max_iterations=5,
            )
        )
    )
    layout.run()

    positioning = layout.positioning_module
    assert positioning.enable_smoothing is False
    assert positioning.smoothing_config.w1 == 2.0
    assert positioning.smoothing_config.w2 == 3.0
    assert positioning.smoothing_config.w3 == 4.0
    assert positioning.smoothing_config.max_iterations == 5


def test_jc2_outer_polylines_after_width_scaling():
    from layout.Route1Validation import actual_polyline_crossings
    from main import create_graph_from_file

    layout = SugiyamaLayout(create_graph_from_file("测试数据/jc2.txt"))
    layout.reg_module(ShapeAwareLayering())
    layout.run()
    report = layout.route1_components[0]
    ranks = {layout.g.get_node_attr(u, "label"): rank for u, rank in report["layer_assignment"].items()}
    assert {u for u, rank in ranks.items() if rank == report["layer_count"]} == {9, 130}
    assert all(1 < ranks[u] < report["layer_count"] for u in (41, 173, 179))
    assert report["sink_count"] == 2 and report["sinks_aligned"]
    pos = layout.positioning_module
    paths = [e for e in layout.edges() if len(e.points) > 10]
    left = min(paths, key=lambda e: min(p.x for p in e.points))
    right = max(paths, key=lambda e: max(p.x for p in e.points))
    assert left is not right
    for path, side in ((left, -1), (right, 1)):
        xs = [p.x for p in path.points]
        assert min(xs) >= 0 and max(xs) <= layout.width()
        assert side * (xs[len(xs) // 2] - (xs[0] + xs[-1]) / 2) > 0
        peak = max(abs(a - 2 * b + c) for a, b, c in zip(xs, xs[1:], xs[2:]))
        assert peak <= 2 * layout.attribs().node_dist
        record = next(
            e for e in pos.smoothing_diagnostics["edges"]
            if {e["start"], e["end"]} == {path.u, path.v}
        )
        assert record["status"] == "smoothed"
        assert record["curvature_after"] < record["curvature_before"]

    context = pos._smoothing_contexts[0]
    for layer, demand in zip(context["h"].layers, context["demands"]):
        widths = dict(zip(demand["objects"], demand["q"]))
        for a, b in zip(layer, layer[1:]):
            gap = layout.nodes[b].pos.x - layout.nodes[a].pos.x - (widths[a] + widths[b]) / 2
            assert gap >= demand["g_min"] - 1e-6
    assert actual_polyline_crossings(layout.edges()) <= layout.route1_components[0]["ordering_crossing_count"]
