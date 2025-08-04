# coding: utf-8

import pytest
from igraph import Graph as Digraph
from graph import Graph, Hierarchy, Subgraph, vertex_t
from lpm import Lpm, OutNeighboursIterator, DoubleOutNeighboursIterator
from test_utils import make_subgraph  # 根据项目目录调整

def test_actual_degrees_after_coloring():
    g = Graph(Digraph(directed=True))
    g.add_edge(1, 2)
    g.add_edge(2, 4)
    g.add_edge(1, 3)
    g.add_edge(3, 4)

    lpm = Lpm(g) 

    path = [1, 2, 4]
    lpm.color_longest_path(path)

    assert lpm.actualOutDegree(1) == 1
    assert lpm.actualInDegree(4) == 1 

def test_search_longest_path():
    g = Graph(Digraph(directed=True))
    a = g.add_node()
    b = g.add_node()
    c = g.add_node()
    d = g.add_node()
    g.add_edge(a, b)
    g.add_edge(a, c)
    g.add_edge(b, c)
    g.add_edge(b, d)
    g.add_edge(c, d)
    dg = make_subgraph(g)

    lpm = Lpm(dg)

    path = lpm.search_longest_path(a, d, OutNeighboursIterator(dg))

    assert path == [a, b, c, d]

def test_search_longest_path_double():
    g = Graph(Digraph(directed=True))
    a = g.add_node()
    b = g.add_node()
    c = g.add_node()
    d = g.add_node()
    e = g.add_node()
    f = g.add_node()
    i = g.add_node() 
    g.add_edge(a, b)
    g.add_edge(a, c)
    g.add_edge(a, d)
    g.add_edge(b, e)
    g.add_edge(c, e)
    g.add_edge(d, f)
    g.add_edge(e, i)
    g.add_edge(f, i)
    dg = make_subgraph(g)

    lpm = Lpm(dg)

    h = Hierarchy(dg, -1)
    h.layers = [[a], [d, c, b], [e, f], [i]]

    h.update_all_nodes_pos()

    path = lpm.search_longest_path(a, i, DoubleOutNeighboursIterator(dg, h))

    assert path == [a, d, f, i]

def test_analyse_longest_path():
    g = Graph(Digraph(directed=True))
    a = g.add_node()
    b = g.add_node()
    c = g.add_node()
    d = g.add_node()
    e = g.add_node()
    f = g.add_node()
    i = g.add_node()
    g.add_edge(a, b)
    g.add_edge(a, c)
    g.add_edge(a, d)
    g.add_edge(b, e)
    g.add_edge(c, e)
    g.add_edge(d, f)
    g.add_edge(e, i)
    g.add_edge(f, i)
    dg = make_subgraph(g)

    lpm = Lpm(dg)

    path = [a, b, e, i]
    lpm.color_longest_path(path)

    sources = [a]
    targets = [i]

    lpm.analyse_longest_path(path, sources=sources, targets=targets)

    assert targets == [i, e]

    lpm.color_longest_path([a, d, f, i])

    lpm.analyse_longest_path([a, d, f, i], sources=sources, targets=targets)

    assert sources == [a]
    assert targets == [e]

    lpm.color_longest_path([a, b, e])

    lpm.analyse_longest_path([a, b, e], sources=sources, targets=targets)

    assert sources == []
    assert targets == [] 