# coding: utf-8

from igraph import Graph as Digraph
import pytest

from graph import Graph, GraphAttr, Hierarchy, NodeAttr, Subgraph
from layout import SugiyamaLayout
from layering import (
    ShapeAwareLayering,
    ShapeAwareLayeringOptions,
    calculate_metrics,
    layer_widths,
)
from positioning import FastAndSimplePositioning
from vec2 import vec2


def make_graph() -> Subgraph:
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 1).add_edge(0, 2).add_edge(1, 3).add_edge(2, 3)
    return Subgraph(source)


def test_shape_aware_layering_keeps_edges_forward():
    h = ShapeAwareLayering().run(make_graph())
    g = h.graph()

    for u in g.get_all_nodes():
        for v in g.out_neighbours(u):
            assert h.get_rank(v) >= h.get_rank(u) + 1


def test_shape_aware_layering_keeps_hierarchy_attributes_in_sync():
    layering = ShapeAwareLayering()
    h = layering.run(make_graph())

    for layer_index, layer in enumerate(h.layers):
        for position, u in enumerate(layer):
            assert h.get_rank(u) == layer_index
            assert h.get_pos(u) == position

    metrics = calculate_metrics(h)
    assert metrics.height == 3
    assert metrics.dummy_node_count == 0
    assert layering.iteration_history


def test_shape_aware_layering_handles_disconnected_sources():
    source = Graph(Digraph(directed=True))
    source.add_node()
    source.add_node()

    h = ShapeAwareLayering().run(Subgraph(source))

    assert h.layers == [[0, 1]]


def test_shape_aware_layering_rejects_cycles():
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 1).add_edge(1, 0)

    with pytest.raises(ValueError, match="DAG"):
        ShapeAwareLayering().run(Subgraph(source))


def test_shape_aware_layering_falls_back_when_baseline_fails():
    class FailingLayering:
        def run(self, _):
            raise RuntimeError("baseline failed")

    h = ShapeAwareLayering(baseline=FailingLayering()).run(make_graph())

    for u in h.graph().get_all_nodes():
        for v in h.graph().out_neighbours(u):
            assert h.get_rank(v) >= h.get_rank(u) + 1


def test_shape_aware_layering_can_disable_baseline_fallback():
    class FailingLayering:
        def run(self, _):
            raise RuntimeError("baseline failed")

    options = ShapeAwareLayeringOptions(fallback_to_network_simplex=False)
    with pytest.raises(RuntimeError, match="baseline failed"):
        ShapeAwareLayering(options=options, baseline=FailingLayering()).run(
            make_graph()
        )


def test_shape_aware_metrics_can_use_geometric_width():
    h = ShapeAwareLayering().run(make_graph())
    nodes = {}
    for u in h.graph().get_all_nodes():
        node = NodeAttr()
        node.pos = vec2(u * 100, 0)
        node.size = 10
        nodes[u] = node

    metrics = calculate_metrics(h, nodes=nodes)

    assert metrics.width == 320


def test_shape_aware_metrics_can_use_bounding_box_width():
    h = ShapeAwareLayering().run(make_graph())
    nodes = {}
    boxes = {}
    for u in h.graph().get_all_nodes():
        node = NodeAttr()
        node.pos = vec2(u * 100, 0)
        nodes[u] = node
        box = type("Box", (), {})()
        box.center = vec2(10, 0)
        box.size = vec2(40, 0)
        boxes[u] = box

    metrics = calculate_metrics(h, nodes=nodes, boxes=boxes)

    assert metrics.width == 340


def test_positioning_keeps_dummy_nodes_zero_sized():
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 1)
    g = Subgraph(source)
    h = Hierarchy(g, -1)
    h.layers = [[0], [], [1]]
    h.set_rank(0, 0)
    h.set_rank(1, 2)
    h.update_all_nodes_pos()
    _, dummy_nodes = h.add_dummy_nodes()

    positioning = FastAndSimplePositioning(GraphAttr, nodes=None, boxes=None)
    positioning.init_layout_objects(h)

    assert len(dummy_nodes) == 1
    dummy = dummy_nodes[0]
    assert positioning.nodes[dummy].size == 0
    assert positioning.boxes[dummy].size.x == 0


def test_shape_aware_target_widths_respect_layer_minimums():
    h = ShapeAwareLayering().run(make_graph())
    widths = ShapeAwareLayering().target_layer_widths(h, 15, 50)

    assert len(widths) == h.size()
    for width, layer in zip(widths, h.layers):
        assert width >= 30 * len(layer) + 50 * max(0, len(layer) - 1)


def test_shape_aware_width_scale_expands_coordinates():
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 1)
    layout = SugiyamaLayout(source)
    layout.reg_module(
        ShapeAwareLayering(ShapeAwareLayeringOptions(width_scale=2.0))
    )
    layout.run()

    assert layout.width() > 0


def test_shape_aware_compacts_empty_layers_without_breaking_edges():
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 1)
    layering = ShapeAwareLayering()
    ranks = layering._compact_ranks(Subgraph(source), {0: 0, 1: 2})

    assert ranks == {0: 0, 1: 1}


def test_positioning_applies_target_widths_in_layer_order():
    h = ShapeAwareLayering().run(make_graph())
    positioning = FastAndSimplePositioning(
        GraphAttr, nodes=None, boxes=None, preferred_gap=1000.0
    )
    positioning.run(h, vec2())
    before = [u for u in h.layers[1]]
    positioning.apply_target_layer_widths(h, [100, 300, 100], 150)

    assert before == sorted(before, key=lambda u: positioning.nodes[u].pos.x)
    demand = positioning.layer_demand(h)[1]
    assert layer_widths(h, positioning.nodes, positioning.boxes)[1] >= (
        300 - demand["b_left"] - demand["b_right"] - 1e-6
    )


def test_layout_places_edge_target_above_source():
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 1)

    layout = SugiyamaLayout(source)
    layout.run()

    assert layout.nodes[0].pos.y > layout.nodes[1].pos.y
