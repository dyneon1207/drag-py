# coding: utf-8

from typing import Sequence
from igraph import Graph as Digraph
from graph import Graph, Subgraph, vertex_t
from cycle import DfsCycleRemoval


def check_acyclic_(g: Subgraph, marks: Sequence[int], u: vertex_t):
    marks[u] = -1
    for v in g.out_neighbours(u):
        if marks[v] == -1:
            print("aaaaaaaaaaa", marks[v], u, v)

            return False
        if marks[v] == 0 and not check_acyclic_(g, marks, v):
            print("bbbbbbbbbbb", marks[v], u, v)
            return False
    marks[u] = 1
    return True


def check_acyclic(g: Subgraph):
    # TODO
    marks = [0] * g.node_count()
    for u in range(g.node_count()):
        if marks[u] == 0 and not check_acyclic_(g, marks, u):
            return False

    return True


def check_edge_count(g: Subgraph, count: int):

    for u in range(g.node_count()):
        for v in g.out_neighbours(u):
            count -= 1

    return count == 0


def make_subgraph(g: Graph):
    vec: Sequence[vertex_t] = []
    for i in range(g.node_count()):
        vec.append(i)
    return Subgraph(g, vec)


def test_one_cycle():
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 1).add_edge(1, 0)
    g = make_subgraph(source)

    dfsremoval = DfsCycleRemoval()
    r = dfsremoval.run(g)
    print(r)
    assert check_acyclic(g)


def test_long_cycle():
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 1).add_edge(1, 2).add_edge(2, 3).add_edge(3, 4).add_edge(4, 0)
    g = make_subgraph(source)
    dfsremoval = DfsCycleRemoval()
    dfsremoval.run(g)
    assert check_acyclic(g)


def test_two_cycles_with_shared_edge():
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 1).add_edge(1, 2).add_edge(2, 0).add_edge(1, 3).add_edge(3, 0)
    g = make_subgraph(source)

    dfsremoval = DfsCycleRemoval()
    r = dfsremoval.run(g)
    print(r)

    assert check_acyclic(g)


def test_two_cycles_without_shared_edge():
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 1).add_edge(1, 2).add_edge(2, 0).add_edge(0, 3).add_edge(
        3, 4
    ).add_edge(4, 0)
    g = make_subgraph(source)

    dfsremoval = DfsCycleRemoval()
    dfsremoval.run(g)

    assert check_acyclic(g)
