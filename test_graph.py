# coding: utf-8

from typing import Sequence
from igraph import Graph as Digraph
from graph import Graph, vertex_t


def assert_vertices_equal(g: Graph, expected: Sequence[vertex_t]):
    count = 0
    for u in g.get_all_nodes():
        count += 1
        assert u in expected
    assert count == len(expected)


def assert_neighbours_equal(given: Sequence[vertex_t], expected: Sequence[vertex_t]):
    count = 0
    for u in given:
        count += 1
        assert u in expected
    assert count == len(expected)


def test_empty_graph():
    g = Graph(Digraph(directed=True))
    assert g.node_count() == 0
    assert_vertices_equal(g, [])


def test_adding_nodes():
    g = Graph(Digraph(directed=True))

    a = g.add_node()
    b = g.add_node()
    c = g.add_node()

    assert g.node_count() == 3

    assert_vertices_equal(g, [a, b, c])

    assert_neighbours_equal(g.out_neighbours(a), [])
    assert_neighbours_equal(g.in_neighbours(a), [])
    assert_neighbours_equal(g.out_neighbours(b), [])
    assert_neighbours_equal(g.in_neighbours(b), [])
    assert_neighbours_equal(g.out_neighbours(c), [])
    assert_neighbours_equal(g.in_neighbours(c), [])


def test_adding_edges():
    g = Graph(Digraph(directed=True))
    a = g.add_node()
    b = g.add_node()
    c = g.add_node()
    d = g.add_node()

    g.add_edge(a, c)
    g.add_edge(d, b)
    g.add_edge(d, a)

    assert_neighbours_equal(g.out_neighbours(a), [c])
    assert_neighbours_equal(g.out_neighbours(b), [])
    assert_neighbours_equal(g.out_neighbours(c), [])
    assert_neighbours_equal(g.out_neighbours(d), [b, a])

    assert_neighbours_equal(g.in_neighbours(a), [d])
    assert_neighbours_equal(g.in_neighbours(b), [d])
    assert_neighbours_equal(g.in_neighbours(c), [a])
    assert_neighbours_equal(g.in_neighbours(d), [])


def test_removing_edges():
    g = Graph(Digraph(directed=True))
    a = g.add_node()
    b = g.add_node()
    c = g.add_node()
    d = g.add_node()
    g.add_edge(a, b)
    g.add_edge(a, c)
    g.add_edge(c, d)

    g.remove_edge(a, c)

    assert_neighbours_equal(g.out_neighbours(a), {b})
    assert_neighbours_equal(g.out_neighbours(b), [])
    assert_neighbours_equal(g.out_neighbours(c), [d])
    assert_neighbours_equal(g.out_neighbours(d), [])

    assert_neighbours_equal(g.in_neighbours(a), [])
    assert_neighbours_equal(g.in_neighbours(b), [a])
    assert_neighbours_equal(g.in_neighbours(c), [])
    assert_neighbours_equal(g.in_neighbours(d), [c])
