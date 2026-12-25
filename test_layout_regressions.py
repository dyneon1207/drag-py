# coding: utf-8

import math

import pytest
from igraph import Graph as Digraph

from graph import Graph
from layout import SugiyamaLayout
from layering import ShapeAwareLayering, ShapeAwareLayeringOptions
from draw import DrawingOptions, draw_svg_image
from draw.SvgImage import SvgImage
from draw.svg_draw import draw_edge
from main import create_graph_from_file
from vec2 import vec2


def make_graph(edges):
    graph = Graph(Digraph(directed=True))
    for edge in edges:
        graph.add_edge(*edge)
    return graph


def test_long_edge_path_keeps_original_endpoints():
    layout = SugiyamaLayout(
        make_graph([(0, 1), (1, 2), (0, 2)])
    )
    layout.run()

    path = next(path for path in layout.edges() if (path.u, path.v) == (0, 2))
    assert len(path.points) >= 3
    assert path.points[0].y > path.points[-1].y


def test_two_cycle_preserves_bidirectional_path_metadata():
    layout = SugiyamaLayout(make_graph([(0, 1), (1, 0)]))
    layout.run()

    assert len(layout.edges()) == 1
    path = layout.edges()[0]
    assert path.bidirectional
    assert {path.u, path.v} == {0, 1}


def test_self_loop_emits_loop_path():
    layout = SugiyamaLayout(make_graph([(0, 0)]))
    layout.run()

    assert len(layout.edges()) == 1
    path = layout.edges()[0]
    assert (path.u, path.v) == (0, 0)
    assert len(path.points) == 4


def test_arrow_tip_uses_path_endpoint():
    layout = SugiyamaLayout(make_graph([(0, 1)]))
    layout.run()
    image = SvgImage(layout.dimensions())

    draw_edge(image, layout.edges()[0], DrawingOptions(), 15)

    endpoint = layout.edges()[0].points[-1]
    assert f"{endpoint.x},{endpoint.y}" in image.m_data[-1]


def test_shape_aware_layout_adapts_to_target_aspect_ratio():
    layout = SugiyamaLayout(make_graph([(0, 1)]))
    layout.reg_module(ShapeAwareLayering(ShapeAwareLayeringOptions(target_aspect_ratio=1.5)))
    layout.run()

    scale = ShapeAwareLayeringOptions().max_width_scale
    assert layout.width() >= 2 * layout.attribs().node_size
    assert layout.width() <= 30 * scale
    assert layout.conflicts == []


def test_draw_svg_image_draws_all_real_nodes_on_top(tmp_path):
    graph = make_graph([(i, i + 1) for i in range(160)] + [(0, 160)])
    real_nodes = graph.node_count()
    layout = SugiyamaLayout(graph)
    layout.run()
    output = tmp_path / "out.svg"

    draw_svg_image(layout, DrawingOptions(), str(output))

    svg = output.read_text(encoding="utf-8")
    assert svg.count("<circle") == real_nodes
    assert layout.g.node_count() > real_nodes
    assert svg.rfind("<circle") > svg.rfind("<polyline")


def test_svg_image_handles_none_and_add_image():
    image = SvgImage(vec2(100, 100))
    image.draw_polyline([None, None])
    assert image.m_data == []

    image.add_image(SvgImage(vec2(50, 50)))
    assert image.m_size.x == 150
    assert image.m_size.y == 100


def test_arrow_ports_rest_on_circle_after_shape_aware_scaling():
    layout = SugiyamaLayout(make_graph([(0, 1), (1, 2), (0, 2)]))
    layout.reg_module(ShapeAwareLayering())
    layout.run()

    radius = layout.attribs().node_size
    positions = {node.u: node.pos for node in layout.vertices()}
    for path in layout.edges():
        for point, u, other in (
            (path.points[0], path.u, path.points[1]),
            (path.points[-1], path.v, path.points[-2]),
        ):
            center = positions[u]
            assert abs(math.hypot(point.x - center.x, point.y - center.y) - radius) < 1e-6


def test_dummy_nodes_share_layer_allocation():
    layout = SugiyamaLayout(
        make_graph([(i, i + 1) for i in range(10)] + [(0, 10)])
    )
    layout.reg_module(ShapeAwareLayering())
    layout.run()

    dummy = [n.pos.x for n in layout.vertices() if n.u >= layout.original_vertex_count]
    assert dummy
    assert min(dummy) >= 0 and max(dummy) <= layout.width()
    by_y = {}
    for n in layout.vertices():
        by_y.setdefault(round(n.pos.y, 6), []).append(n.pos.x)
    min_gap = layout.attribs().node_dist
    for xs in by_y.values():
        xs.sort()
        for a, b in zip(xs, xs[1:]):
            assert b - a >= min_gap - 1e-6


def test_isolated_nodes_stacked_compactly():
    graph = make_graph([(0, 1)])
    for _ in range(20):
        graph.add_node()
    layout = SugiyamaLayout(graph)
    layout.reg_module(ShapeAwareLayering())
    layout.run()

    isolated = [n.pos for n in layout.vertices() if n.u >= 2]
    assert len(isolated) == 20
    assert len({round(pos.x, 6) for pos in isolated}) == 1
    assert layout.width() < 20 * (2 * layout.attribs().node_size + layout.attribs().node_dist)

    radius = layout.attribs().node_size
    gap = layout.attribs().node_dist
    ys = sorted(pos.y for pos in isolated)
    assert all(ys[i + 1] - ys[i] - 2 * radius >= gap - 1e-6 for i in range(len(ys) - 1))
    main_right = max(n.pos.x for n in layout.vertices() if n.u < 2)
    assert isolated[0].x - main_right - 2 * radius >= gap - 1e-6


def test_shape_aware_width_tracks_content_without_stale_margin():
    layout = SugiyamaLayout(make_graph([(0, 1), (1, 2), (0, 2)]))
    layout.reg_module(ShapeAwareLayering())
    layout.run()

    right = max(n.pos.x for n in layout.vertices()) + layout.attribs().node_size
    assert right <= layout.width() <= right + 2 * layout.attribs().node_dist


def test_shape_aware_default_target_aspect_ratio():
    options = ShapeAwareLayeringOptions()
    assert options.target_aspect_ratio == 1.5

    layout = SugiyamaLayout(make_graph([(0, 1), (1, 2), (0, 2)]))
    layout.reg_module(ShapeAwareLayering())
    layout.run()
    positioning = layout.positioning_module
    natural_width = max(positioning.horizontal_diagnostics["layer_required_widths"])
    selected = positioning.vertical_diagnostics["selected_target_width"]
    assert selected > 1.5 * natural_width
    assert selected <= options.max_width_scale * natural_width + 1e-6


def test_shape_aware_max_width_scale_caps_expansion():
    options = ShapeAwareLayeringOptions()
    assert options.max_width_scale == 3.0

    layout = SugiyamaLayout(make_graph([(0, 1), (1, 2), (0, 2)]))
    layout.reg_module(ShapeAwareLayering(ShapeAwareLayeringOptions(target_aspect_ratio=1.5)))
    layout.run()
    radius = layout.attribs().node_size
    positioning = layout.positioning_module
    natural_width = max(positioning.horizontal_diagnostics["layer_required_widths"])
    selected = positioning.vertical_diagnostics["selected_target_width"]
    assert layout.width() > 2 * radius * 2.0
    assert selected <= options.max_width_scale * natural_width + 1e-6


def test_create_graph_from_file_drops_isolated_nodes_and_keeps_labels(tmp_path):
    path = tmp_path / "edges.txt"
    path.write_text("1 5\n5 9\n", encoding="utf-8")

    graph = create_graph_from_file(str(path))

    assert graph.node_count() == 3
    assert len(graph.get_all_edges()) == 2
    assert [graph.get_node_attr(u, "label") for u in graph.get_all_nodes()] == [1, 5, 9]


def test_create_graph_from_file_keeps_isolated_nodes_when_disabled(tmp_path):
    path = tmp_path / "edges.txt"
    path.write_text("1 5\n5 9\n", encoding="utf-8")

    graph = create_graph_from_file(str(path), drop_isolated=False)

    assert graph.node_count() == 10
    assert len(graph.get_all_edges()) == 2
    isolated = [u for u in graph.get_all_nodes() if graph.in_degree(u) + graph.out_degree(u) == 0]
    assert isolated == [0, 2, 3, 4, 6, 7, 8]
    with pytest.raises(KeyError):
        graph.get_node_attr(1, "label")


def test_layer_demand_includes_reserves_and_min_gaps():
    from graph import GraphAttr, Subgraph
    from positioning import FastAndSimplePositioning

    graph = make_graph([(0, 1), (1, 2), (0, 2)])
    h = ShapeAwareLayering().run(Subgraph(graph))
    positioning = FastAndSimplePositioning(GraphAttr, nodes=None, boxes=None)
    positioning.run(h, vec2())

    demands = positioning.layer_demand(h)
    radius = GraphAttr.node_size
    border = GraphAttr.node_dist / 2
    for demand, layer in zip(demands, h.layers):
        expected_q = [
            2 * radius if not h.graph().is_dummy_node(u) else radius
            for u in sorted(layer, key=lambda u: h.get_pos(u))
        ]
        assert demand["q"] == expected_q
        assert demand["R"] == (
            2 * border
            + sum(expected_q)
            + GraphAttr.node_dist * max(0, len(expected_q) - 1)
        )


def test_target_width_allocation_respects_min_gap_and_reports_conflicts():
    from graph import GraphAttr, Subgraph
    from positioning import FastAndSimplePositioning

    graph = make_graph([(0, 1), (1, 3), (2, 3), (0, 2)])
    h = ShapeAwareLayering().run(Subgraph(graph))
    positioning = FastAndSimplePositioning(GraphAttr, nodes=None, boxes=None)
    positioning.run(h, vec2())
    demand = positioning.layer_demand(h)[1]

    positioning.conflicts = []
    positioning.apply_target_layer_widths(
        h, [demand["R"], demand["R"] + 100, demand["R"]], 150
    )
    assert not [c for c in positioning.conflicts if c["type"] == "horizontal_capacity"]
    xs = sorted(positioning.nodes[u].pos.x for u in h.layers[1] if not h.graph().is_dummy_node(u))
    assert abs((xs[1] - xs[0]) - (demand["q"][0] + demand["g_min"] + 100)) < 1e-6

    positioning.conflicts = []
    positioning.apply_target_layer_widths(h, [100, 10, 100], 150)
    assert any(
        c["type"] == "horizontal_capacity" and c["layer"] == 1
        for c in positioning.conflicts
    )
    xs = sorted(positioning.nodes[u].pos.x for u in h.layers[1] if not h.graph().is_dummy_node(u))
    assert xs[1] - xs[0] >= demand["g_min"] - 1e-6


def test_nonuniform_layer_y_bounds_and_infeasibility():
    from graph import GraphAttr, Subgraph
    from positioning import FastAndSimplePositioning

    graph = make_graph([(i, i + 1) for i in range(6)])
    h = ShapeAwareLayering().run(Subgraph(graph))
    positioning = FastAndSimplePositioning(GraphAttr, nodes=None, boxes=None)

    ys = positioning.nonuniform_layer_y(h, 400, 500, 80)
    assert ys[0] == 0.0 and ys[-1] == 500.0
    assert all(ys[i + 1] - ys[i] >= 80 - 1e-6 for i in range(len(ys) - 1))

    positioning.conflicts = []
    ys = positioning.nonuniform_layer_y(h, 400, 100, 80)
    assert any(c["type"] == "height_infeasible" for c in positioning.conflicts)
    assert all(ys[i + 1] - ys[i] >= 80 - 1e-6 for i in range(len(ys) - 1))


def test_lexicographic_optimize_preserves_hard_constraints():
    from graph import GraphAttr, Subgraph
    from positioning import FastAndSimplePositioning

    graph = make_graph([(i, i + 1) for i in range(8)] + [(0, 8)])
    h = ShapeAwareLayering().run(Subgraph(graph))
    positioning = FastAndSimplePositioning(GraphAttr, nodes=None, boxes=None)
    positioning.run(h, vec2())
    demands = positioning.layer_demand(h)

    positioning.apply_target_layer_widths(
        h, [demand["R"] for demand in demands], 100
    )

    for demand in demands:
        ordered = demand["objects"]
        qs = demand["q"]
        for i in range(len(ordered) - 1):
            gap = (
                positioning.nodes[ordered[i + 1]].pos.x
                - positioning.nodes[ordered[i]].pos.x
                - (qs[i] + qs[i + 1]) / 2
            )
            assert gap >= demand["g_min"] - 1e-6


def test_lexicographic_optimize_reorders_virtual_nodes_only():
    from graph import GraphAttr, Subgraph
    from crossing import BarycentricHeuristic
    from positioning import FastAndSimplePositioning

    graph = make_graph(
        [(0, 1), (1, 2), (1, 5), (2, 3), (3, 4), (3, 6), (4, 5), (5, 6)]
    )
    h = ShapeAwareLayering().run(Subgraph(graph))
    h.add_dummy_nodes()
    BarycentricHeuristic().run(h)
    original = [list(layer) for layer in h.layers]
    positioning = FastAndSimplePositioning(
        GraphAttr, target_aspect_ratio=1.5, max_width_scale=3.0
    )
    dimensions, _ = positioning.run(h, vec2())
    positioning.apply_target_layer_widths(
        h, positioning.target_widths, dimensions.x / 2
    )

    assert any(before != after for before, after in zip(original, h.layers))
    for before, after in zip(original, h.layers):
        assert [u for u in before if not h.graph().is_dummy_node(u)] == [
            u for u in after if not h.graph().is_dummy_node(u)
        ]


def test_dummy_chain_arc_smoothness():
    layout = SugiyamaLayout(
        make_graph([(i, i + 1) for i in range(10)] + [(0, 10)])
    )
    layout.reg_module(ShapeAwareLayering())
    layout.run()

    path = next(e for e in layout.edges() if (e.u, e.v) == (0, 10))
    xs = [p.x for p in path.points]
    assert len(xs) >= 5
    curvature = max(
        abs(xs[i + 1] - 2 * xs[i] + xs[i - 1]) for i in range(1, len(xs) - 1)
    )
    assert curvature <= 2 * layout.attribs().node_dist


def test_router_paths_have_no_short_vertical_doglegs():
    layout = SugiyamaLayout(
        make_graph([(i, i + 1) for i in range(10)] + [(0, 10)])
    )
    layout.reg_module(ShapeAwareLayering())
    layout.run()

    radius = layout.attribs().node_size
    for path in layout.edges():
        for a, b in zip(path.points, path.points[1:]):
            assert not (abs(a.x - b.x) < 1e-6 and 0 < abs(a.y - b.y) <= radius)


def test_report_includes_layout_conflicts(tmp_path):
    from report_layout import run_layout

    path = tmp_path / "edges.txt"
    path.write_text("1 5\n5 9\n", encoding="utf-8")

    report = run_layout(str(path), "shape-aware")

    assert "conflicts" in report
    assert report["totals"]["conflict_count"] == len(report["conflicts"])
