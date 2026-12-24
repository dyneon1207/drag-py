# coding: utf-8

import math
from igraph import Graph as Digraph
from graph import Graph, Subgraph, Hierarchy, vertex_t
from layering import LpmLayering, NetworkSimpleLayering, ScyllaLayering
from test_utils import make_subgraph, get_total_edge_length
import pytest


def check_hierarchy(h: Hierarchy):
    g = h.graph()
    layer_idx: int = 0
    for layer in h.layers:
        pos_in_layer: int = 0
        for u in layer:
            assert h.get_rank(u) == layer_idx
            assert h.get_pos(u) == pos_in_layer

            for v in g.in_neighbours(u):
                assert g.get_node_attr(v, "rank") < layer_idx

            for v in g.out_neighbours(u):
                assert g.get_node_attr(v, "rank") > layer_idx

            pos_in_layer += 1
        layer_idx += 1


def _bruteforce_layering(g: Subgraph, vertex_idx: int) -> int:
    if vertex_idx == g.node_count():
        total_length: int = 0
        for u in g.get_all_nodes():
            for v in g.out_neighbours(u):
                assert g.get_node_attr(v, "rank") > g.get_node_attr(u, "rank")
                total_length += g.get_node_attr(v, "rank") - g.get_node_attr(u, "rank")

        return total_length

    u: vertex_t = g.get_node(vertex_idx)

    best_total_length = math.inf

    start_rank: int = 0
    for v in g.in_neighbours(u):
        start_rank = max(start_rank, g.get_node_attr(v, "rank") + 1)

    end_rank: int = g.node_count()
    for v in g.out_neighbours(u):
        if g.get_node_attr(v, "rank") != -1:
            end_rank = min(end_rank, g.get_node_attr(v, "rank"))

    for rank in range(start_rank, end_rank):
        g.set_node_attr(u, "rank", rank)
        best_total_length = min(
            best_total_length, _bruteforce_layering(g, vertex_idx + 1)
        )

    g.set_node_attr(u, "rank", -1)
    g.set_node_attr(u, "rank", -1)

    return best_total_length


def bruteforce_layering(g: Subgraph) -> int:
    if g.node_count() == 0:
        return 0

    g.set_all_nodes_attr("rank", -1)
    return _bruteforce_layering(g, 0)


@pytest.mark.skip(reason="公用函数, 无需测试")
def test_layering(source: Graph, optimal_length: int = -1):
    g = make_subgraph(source)
    layering_module = NetworkSimpleLayering()
    h = layering_module.run(g)
    check_hierarchy(h)

    if optimal_length != -1:
        length = get_total_edge_length(h)
        assert length == optimal_length


def test_layering_empty_graph():
    source = Graph(Digraph(directed=True))
    test_layering(source, 0)


def test_basic_layering_original():
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 1).add_edge(1, 2).add_edge(3, 2)
    test_layering(source, 3)


def test_basic_layering_reversed():
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 1).add_edge(1, 2).add_edge(3, 2)
    rev = source.reverse()
    test_layering(rev, 3)


def test_layering_requiring_network_simplex_original():
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 1).add_edge(0, 5).add_edge(0, 6).add_edge(1, 2).add_edge(
        2, 3
    ).add_edge(3, 4).add_edge(5, 7).add_edge(6, 7).add_edge(7, 4)
    test_layering(source, 10)


def test_layering_requiring_network_simplex_reversed():
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 1).add_edge(0, 5).add_edge(0, 6).add_edge(1, 2).add_edge(
        2, 3
    ).add_edge(3, 4).add_edge(5, 7).add_edge(6, 7).add_edge(7, 4)
    rev = source.reverse()
    test_layering(rev, 10)


def test_layering_stuff():
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 1).add_edge(0, 2).add_edge(0, 6).add_edge(1, 6).add_edge(
        1, 3
    ).add_edge(6, 4).add_edge(6, 3).add_edge(5, 4)
    g = make_subgraph(source)

    layering = NetworkSimpleLayering()
    h = layering.run(g)
    check_hierarchy(h)


def test_scylla_layering():
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 1).add_edge(1, 2).add_edge(0, 2)

    h = ScyllaLayering().run(make_subgraph(source))

    check_hierarchy(h)
    assert h.span(0, 1) == 1
    assert h.span(1, 2) == 1
    assert h.span(0, 2) == 2

@pytest.mark.skip(reason="公用函数, 无需测试")
def test_layering_lpm(source: Graph, optimal_length: int = -1):
    g = make_subgraph(source)
    h = LpmLayering().run(g)
    check_hierarchy(h)

    if optimal_length != -1:
        length = get_total_edge_length(h)
        assert length == optimal_length


# def test_layering_empty_graph_lpm():
#     source = Graph(Digraph(directed=True))
#     test_layering_lpm(source, 0)


def test_basic_layering_original_lpm():
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 1).add_edge(1, 2).add_edge(0, 3).add_edge(3, 2)
    test_layering_lpm(source, 4)


def test_basic_layering_reversed_lpm():
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 1).add_edge(1, 2).add_edge(0, 3).add_edge(3, 2)
    rev = source.reverse()
    test_layering_lpm(rev, 4)


def test_layering_lpm_original():
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 1).add_edge(0, 5).add_edge(0, 6).add_edge(1, 2).add_edge(
        2, 3
    ).add_edge(3, 4).add_edge(5, 7).add_edge(6, 7).add_edge(7, 4)
    test_layering_lpm(source, 10)


# def test_layering_lpm_reversed():
#     source = Graph(Digraph(directed=True))
#     source.add_edge(0, 1).add_edge(0, 5).add_edge(0, 6).add_edge(1, 2).add_edge(
#         2, 3
#     ).add_edge(3, 4).add_edge(5, 7).add_edge(6, 7).add_edge(7, 4)
#     rev = source.reverse()
#     test_layering_lpm(rev, 10)


def test_layering_stuff_lpm():
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 1).add_edge(0, 2).add_edge(0, 6).add_edge(1, 6).add_edge(
        1, 3
    ).add_edge(6, 4).add_edge(6, 3).add_edge(5, 4).add_edge(3, 4).add_edge(2, 4).add_edge(0,5)
    g = make_subgraph(source)

    h = LpmLayering().run(g)
    check_hierarchy(h)
