# coding: utf-8

import pytest
from igraph import Graph as Digraph

from graph import Graph, GraphAttr, Subgraph
from layout import Route1Config, SugiyamaLayout
from layering import ShapeAwareLayering
from positioning import CanvasConfig, FastAndSimplePositioning
from vec2 import vec2


def make_graph(edges):
    graph = Graph(Digraph(directed=True))
    for edge in edges:
        graph.add_edge(*edge)
    return graph


def test_parent_acceptance_four_node_angle_network():
    graph = make_graph([(0, 1), (1, 2), (2, 3), (1, 3)])
    original_edges = [
        (u, v)
        for u in graph.get_all_nodes()
        for v in graph.out_neighbours(u)
    ]
    layout = SugiyamaLayout(
        graph,
        route1_config=Route1Config(canvas=CanvasConfig.fixed(400, 320)),
    )
    layout.reg_module(ShapeAwareLayering())
    layout.run()
    report = layout.route1_components[0]

    assert report["strict_direction_valid"] is True
    assert report["layer_count"] == 4
    assert report["layer_assignment"] == {0: 1, 1: 2, 2: 3, 3: 4}
    for u, v in original_edges:
        assert report["layer_assignment"][v] >= report["layer_assignment"][u] + 1
    assert report["layer_assignment"][3] - report["layer_assignment"][1] >= 1


def test_parent_acceptance_two_parallel_paths_legal_relayering():
    graph = make_graph(
        [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 4)]
    )
    original_edges = [
        (u, v)
        for u in graph.get_all_nodes()
        for v in graph.out_neighbours(u)
    ]
    layout = SugiyamaLayout(
        graph,
        route1_config=Route1Config(canvas=CanvasConfig.fixed(400, 320)),
    )
    layout.reg_module(ShapeAwareLayering())
    layout.run()
    report = layout.route1_components[0]

    assignment = report["layer_assignment"]
    assert report["strict_direction_valid"] is True
    assert report["layer_count"] == 5
    assert assignment[0] == 1
    assert assignment[1] == 2
    assert assignment[2] == 3
    assert assignment[3] == 4
    assert assignment[4] == 5
    assert 2 <= assignment[5] <= 4
    for u, v in original_edges:
        assert assignment[v] >= assignment[u] + 1
    assert report["layer_target_widths"]
    assert report["layer_required_widths"]


def test_parent_acceptance_seven_layer_network():
    graph = make_graph(
        [(i, i + 1) for i in range(6)] + [(0, 7), (7, 6)]
    )
    layout = SugiyamaLayout(
        graph,
        route1_config=Route1Config(canvas=CanvasConfig.fixed(400, 500)),
    )
    layout.reg_module(ShapeAwareLayering())
    layout.run()
    report = layout.route1_components[0]

    assert report["strict_direction_valid"] is True
    assert report["layer_count"] == 7
    assert report["topological_layer_count"] == 7
    assert report["failure_stage"] is None
    assert len(report["layer_target_widths"]) == 7
    assert len(report["layer_required_widths"]) == 7
    assert report["dummy_node_count"] >= 1
    assert report["capacity_overflow_peak"] >= 0.0


def test_parent_acceptance_nonuniform_gap_feasible_while_equal_spacing_fails():
    graph = make_graph(
        [(0, 1), (0, 2), (0, 3)]
        + [(u, v) for u in (1, 2, 3) for v in (4, 5, 6)]
        + [(4, 7), (5, 7), (6, 7)]
    )
    h = ShapeAwareLayering().run(Subgraph(graph))
    positioning = FastAndSimplePositioning(GraphAttr)
    equal_ys = positioning.nonuniform_layer_y(h, 250, 330, 80)
    equal_diag = dict(positioning.vertical_diagnostics)
    positioning.conflicts = []
    ys = positioning.nonuniform_layer_y(h, 250, 330, 80)

    assert positioning.conflicts == []
    assert positioning.vertical_diagnostics["feasible"] is True
    assert equal_diag["equal_spacing_feasible"] is False
    assert any(o > 0 for o in equal_diag["equal_spacing_overflow_per_layer"])
    assert all(ys[i + 1] - ys[i] >= 80 - 1e-6 for i in range(len(ys) - 1))
    assert ys[0] == 0.0 and ys[-1] == 330.0
    assert equal_ys[0] == 0.0 and equal_ys[-1] == 330.0

    layout = SugiyamaLayout(
        graph,
        route1_config=Route1Config(canvas=CanvasConfig.fixed(250, 330)),
    )
    layout.reg_module(ShapeAwareLayering())
    layout.run()
    report = layout.route1_components[0]
    assert report["strict_direction_valid"] is True
    assert report["vertical_diagnostics"]["feasible"] is True
    assert report["vertical_diagnostics"]["equal_spacing_feasible"] is False
    assert report["equal_spacing_baseline"]
    assert report["layer_gaps"]
    assert all(
        gap >= 80 - 1e-6 for gap in report["layer_gaps"]
    )
