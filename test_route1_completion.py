# coding: utf-8

from igraph import Graph as Digraph

from graph import Graph, GraphAttr, Hierarchy, Subgraph
from layering import (
    LpmLayering,
    ShapeAwareLayering,
    boundary_paths,
    layer_intervals,
    min_guaranteed_gap,
    section_pressure,
    solve_fixed_layer_milp,
)
from layout import SugiyamaLayout
from positioning import FastAndSimplePositioning
from vec2 import vec2


def make_graph(edges):
    graph = Graph(Digraph(directed=True))
    for edge in edges:
        graph.add_edge(*edge)
    return graph


def test_layer_intervals_expose_legal_range_and_slack():
    graph = make_graph(
        [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 4)]
    )
    intervals = layer_intervals(Subgraph(graph))

    assert intervals["height"] == 5
    assert intervals["l_min"][5] == 2
    assert intervals["l_max"][5] == 4
    assert intervals["slack"][5] == 2
    assert all(
        h.get_rank(v) >= h.get_rank(u) + 1
        for h in [ShapeAwareLayering().run(Subgraph(graph))]
        for u in h.graph().get_all_nodes()
        for v in h.graph().out_neighbours(u)
    )


def test_shape_aware_fixed_minimum_height_keeps_minimum_layers():
    graph = make_graph(
        [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 4)]
    )
    layering = ShapeAwareLayering()
    h = layering.run(Subgraph(graph))

    assert h.size() == 5
    assert layering.last_diagnostics["topological_layer_count"] == 5
    assert layering.last_diagnostics["strict_direction_valid"]


def test_fixed_layer_milp_returns_strict_assignment():
    graph = make_graph(
        [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 4)]
    )
    result = solve_fixed_layer_milp(
        Subgraph(graph), 5, 400, real_spacing=50, dummy_spacing=15
    )

    assert result is not None
    ranks = result["ranks"]
    for u in graph.get_all_nodes():
        for v in graph.out_neighbours(u):
            assert ranks[v] >= ranks[u] + 1
    assert result["overflow_max"] >= 0

    slack_result = solve_fixed_layer_milp(
        Subgraph(make_graph([(0, 1), (0, 2), (1, 3), (2, 3)])),
        4,
        400,
        real_spacing=50,
        dummy_spacing=15,
    )
    assert slack_result is not None


def test_capacity_model_counts_only_edges_passing_through_layer():
    from layering import layer_capacity_model

    graph = make_graph([(0, 1), (1, 2), (0, 2)])
    h = ShapeAwareLayering().run(Subgraph(graph))
    model = layer_capacity_model(h, 50, 15, width=300)

    assert model["d"][1] == 1
    assert model["d"][0] == 0 and model["d"][2] == 0


def test_section_pressure_counts_edges_crossing_each_cut():
    graph = make_graph([(0, 1), (1, 2), (0, 2)])
    h = LpmLayering().run(Subgraph(graph))

    assert section_pressure(h)[1] == 2
    assert section_pressure(h)[2] == 2


def test_boundary_paths_find_two_internally_disjoint_paths():
    graph = make_graph([(0, 1), (0, 2), (1, 3), (2, 3)])
    paths = boundary_paths(Subgraph(graph))

    assert paths is not None
    assert len(paths) == 2
    assert set(paths[0][1:-1]).isdisjoint(paths[1][1:-1])


def test_nonuniform_y_fixes_equal_spacing_capacity_overload():
    graph = make_graph(
        [(0, 1), (0, 2), (0, 3)]
        + [(u, v) for u in (1, 2, 3) for v in (4, 5, 6)]
        + [(4, 7), (5, 7), (6, 7)]
    )
    h = ShapeAwareLayering().run(Subgraph(graph))
    positioning = FastAndSimplePositioning(GraphAttr)

    equal_ys = positioning.nonuniform_layer_y(h, 250, 330, 80)
    equal_diag = dict(positioning.vertical_diagnostics)
    nonuniform_conflicts = list(positioning.conflicts)
    positioning.conflicts = []
    ys = positioning.nonuniform_layer_y(h, 250, 330, 80)

    assert nonuniform_conflicts == []
    assert positioning.vertical_diagnostics["feasible"]
    assert positioning.vertical_diagnostics["equal_spacing_feasible"] is False
    assert any(
        o > 0 for o in equal_diag["equal_spacing_overflow_per_layer"]
    )
    assert all(ys[i + 1] - ys[i] >= 80 - 1e-6 for i in range(len(ys) - 1))
    assert ys[0] == 0.0 and ys[-1] == 330.0
    assert equal_ys[0] == 0.0 and equal_ys[-1] == 330.0
    assert min_guaranteed_gap(
        [d["R"] for d in positioning.layer_demand(h)], 250, 330
    ) >= 80 - 1e-6


def test_default_flow_reports_horizontal_capacity_conflict():
    chain = [(i, i + 1) for i in range(9)]
    extras = [(0, 10), (10, 9), (0, 11), (11, 9), (0, 12), (12, 9)]
    graph = make_graph(chain + extras)
    h = ShapeAwareLayering().run(Subgraph(graph))
    layers = [[0], [1, 10, 11, 12]] + [[i] for i in range(2, 10)]
    h.layers = [list(layer) for layer in layers]
    for rank, layer in enumerate(h.layers):
        for u in layer:
            h.set_rank(u, rank)
    h.update_all_nodes_pos()
    h.add_dummy_nodes()
    positioning = FastAndSimplePositioning(
        GraphAttr,
        target_aspect_ratio=1.5,
        max_width_scale=1.0,
        use_nonuniform_y=False,
    )
    dims, _ = positioning.run(h, vec2())
    positioning.conflicts = []
    positioning.apply_target_layer_widths(h, positioning.target_widths, dims.x / 2)

    assert any(
        c["type"] == "horizontal_capacity" and c["layer"] == 1
        for c in positioning.conflicts
    )
    assert positioning.horizontal_diagnostics["horizontal_adjustment_status"] == (
        "overflow"
    )


def test_preferred_gap_stops_stretching():
    graph = make_graph([(0, 1), (0, 2), (1, 3), (2, 3)])
    h = ShapeAwareLayering().run(Subgraph(graph))
    positioning = FastAndSimplePositioning(
        GraphAttr,
        target_aspect_ratio=1.5,
        max_width_scale=3.0,
        preferred_gap=70.0,
        optimize_horizontal=True,
    )
    dims, _ = positioning.run(h, vec2())
    positioning.conflicts = []
    positioning.apply_target_layer_widths(h, positioning.target_widths, dims.x / 2)

    assert not positioning.conflicts
    gaps = positioning.horizontal_diagnostics["layer_gap_values"][1]
    assert all(gap <= 70.0 + 1e-6 for gap in gaps)


def test_layout_route1_report_has_full_metrics():
    layout = SugiyamaLayout(
        make_graph([(0, 1), (0, 2), (1, 3), (2, 3)])
    )
    layout.reg_module(ShapeAwareLayering())
    layout.run()

    assert layout.route1_components
    report = layout.route1_components[0]
    required = [
        "layer_assignment",
        "layer_y",
        "layer_gaps",
        "capacity_overflow_peak",
        "capacity_overflow_total",
        "layer_target_widths",
        "layer_required_widths",
        "layer_occupied_widths",
        "layer_utilization",
        "layer_gap_values",
        "left_boundary_deviation",
        "right_boundary_deviation",
        "section_pressure",
        "boundary_paths",
        "strict_direction_valid",
        "overlap_count",
        "geometric_crossing_count",
        "outer_contour_error",
        "acceptance",
        "run_time",
    ]
    for key in required:
        assert key in report
    assert report["strict_direction_valid"]
    assert report["overlap_count"] == 0
    assert report["run_time"] is not None and report["run_time"] >= 0


def test_multiple_sources_and_sinks_share_endpoint_lines():
    graph = make_graph([(0, 2), (2, 3), (3, 5), (2, 4), (1, 5)])
    sub = Subgraph(graph)
    intervals = layer_intervals(sub)

    assert intervals["sources"] == [1, 0] or set(intervals["sources"]) == {0, 1}
    assert set(intervals["sinks"]) == {4, 5}
    for u in (0, 1):
        assert intervals["l_min"][u] == intervals["l_max"][u] == 1
    for u in (4, 5):
        assert intervals["l_min"][u] == intervals["l_max"][u] == intervals["height"]

    h = ShapeAwareLayering().run(Subgraph(graph))
    assert {h.get_rank(0), h.get_rank(1)} == {0}
    assert {h.get_rank(4), h.get_rank(5)} == {h.size() - 1}

    milp = solve_fixed_layer_milp(
        Subgraph(graph), 4, 400, real_spacing=50, dummy_spacing=15
    )
    assert milp is not None
    assert {milp["ranks"][0], milp["ranks"][1]} == {0}
    assert {milp["ranks"][4], milp["ranks"][5]} == {3}

    layout = SugiyamaLayout(make_graph([(0, 2), (2, 3), (3, 5), (2, 4), (1, 5)]))
    layout.reg_module(ShapeAwareLayering())
    layout.run()
    report = layout.route1_components[0]
    assert report["sources_aligned"]
    assert report["sinks_aligned"]
    assert report["acceptance"]["sources_aligned"]
    assert report["acceptance"]["sinks_aligned"]


def test_create_graph_from_file_accepts_labeled_edge_format(tmp_path):
    from main import create_graph_from_file

    path = tmp_path / "edges.txt"
    path.write_text("e1 v1 v2\ne2 v2 v3\ne3 v1 v2\n", encoding="utf-8")
    graph = create_graph_from_file(str(path))

    assert graph.node_count() == 3
    assert len(graph.get_all_edges()) == 2
    assert [graph.get_node_attr(u, "label") for u in graph.get_all_nodes()] == [
        1,
        2,
        3,
    ]


def test_route1_validation_flags_reversed_cycle_edges():
    layout = SugiyamaLayout(make_graph([(0, 1), (1, 0)]))
    layout.reg_module(ShapeAwareLayering())
    layout.run()

    report = layout.route1_components[0]
    assert report["rank_direction_valid"]
    assert report["strict_direction_valid"] is False
    assert report["acceptance"]["strict_direction"] is False


def test_route1_experiment_runner_smoke(tmp_path):
    from route1_experiments import run_experiment

    path = tmp_path / "edges.txt"
    path.write_text("1 2\n1 3\n2 4\n3 4\n", encoding="utf-8")

    assert set(run_experiment(str(path), "I-C")) == {
        "equal-spacing",
        "nonuniform-spacing",
    }
    f_result = run_experiment(str(path), "I-F")
    assert "fixed-spacing" in f_result
    assert "target-optimized" in f_result
    assert "contour_error_delta" in f_result
    g_result = run_experiment(str(path), "I-G")
    assert "horizontal_conflicts" in g_result
    h_result = run_experiment(str(path), "I-H")
    assert "layers" in h_result and "mean_utilization" in h_result
