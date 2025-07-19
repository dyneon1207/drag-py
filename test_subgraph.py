from typing import Sequence, Iterable
from igraph import Graph as Digraph
from graph import Graph, vertex_t
from subgraph import Subgraph, split_graph, vertex_map


def assert_vertices_equal(g: Graph, expected: Sequence[vertex_t]):
    count = 0
    for u in g.get_all_nodes():
        count += 1
        assert (u in expected)
    assert (count == len(expected))


def assert_neighbours_equal(given: Sequence[vertex_t], expected: Sequence[vertex_t]):
    count = 0
    for u in given:
        count += 1
        assert (u in expected)
    assert (count == len(expected))


def assert_has_edge(g: Subgraph, u: vertex_t, v: vertex_t):
    assert (g.has_edge(u, v))


def test_creating_subgraph():
    source = Graph(Digraph(directed=True))
    # source.add_node()
    # source.add_node()
    # source.add_node()
    source.add_edge(0, 1)
    source.add_edge(0, 2)
    g = Subgraph(source, [0, 1, 2])

    assert (g.size() == 3)
    assert (g.size() == 3)
    assert_has_edge(g, 0, 1)
    assert_has_edge(g, 0, 2)


def contains(expected: Sequence[vertex_t], obj: Iterable[vertex_t]) -> bool:
    for x in obj:
        if x not in expected:
            return False

    return True


def test_graph_access():
    source = Graph(Digraph(directed=True))
    # for _ in range(7):
    #     source.add_node()
    source.add_edge(0, 1).add_edge(0, 3).add_edge(0, 5).add_edge(
        3, 5).add_edge(1, 4).add_edge(2, 4).add_edge(4, 6).add_edge(6, 2)
    g = Subgraph(source, [1, 4, 2, 6])

    assert (g.size() == 4)
    assert (contains([1, 2, 4, 6], g.get_all_nodes()))
    assert (contains([1, 2], g.in_neighbours(4)))
    assert (contains([6], g.out_neighbours(4)))
    assert (contains([1, 2, 6], g.neighbours(4)))
    for u in g.get_all_nodes():
        assert (not g.is_dummy_node(u))


def test_graph_modification():
    source = Graph(Digraph(directed=True))
    # for _ in range(5):
    #     source.add_node()
    source.add_edge(2, 0).add_edge(3, 0).add_edge(1, 4)

    g = Subgraph(source, [0, 2, 3])

    u = g.add_dummy_node()
    assert (u == 5)
    assert (g.size() == 4)
    assert (g.is_dummy_node(u))
    assert (contains([], g.neighbours(u)))

    g.add_edge(0, u)
    assert (contains([u], g.out_neighbours(0)))
    assert (contains([0], g.in_neighbours(u)))
    assert (contains([], g.out_neighbours(u)))

    g.remove_edge(3, 0)
    assert (contains([], g.out_neighbours(3)))
    assert (contains([], g.in_neighbours(3)))
    assert (contains([2], g.in_neighbours(0)))


def test_splitting_graph_into_components_connected_graph():
    source = Graph(Digraph(directed=True))
    source.add_edge(1, 0).add_edge(0, 2).add_edge(
        0, 3).add_edge(2, 0).add_edge(3, 1)

    subs = split_graph(source)

    assert (len(subs) == 1)
    assert (contains([0, 1, 2, 3], subs[0].get_all_nodes()))


def compare_components(expected: Sequence[Sequence[vertex_t]], subs: Sequence[Subgraph]) -> bool:
    for g in subs:
        found: bool = False
        for vec in expected:
            found = found or contains(vec, g.get_all_nodes())

        if not found:
            return False

    return True


def test_splitting_graph_into_components_multiple_components():
    source = Graph(Digraph(directed=True))
    # for _ in range(7):
    #     source.add_node()
    source.add_edge(0, 3).add_edge(0, 5).add_edge(
        3, 5).add_edge(1, 4).add_edge(2, 4).add_edge(4, 6).add_edge(6, 2)
    subs = split_graph(source)
    assert (len(subs) == 2)
    assert (compare_components([[1, 2, 4, 6], [0, 3, 5]], subs))


# def test_vertex_map():
#     source = Graph(Digraph(directed=True))
#     # for _ in range(7):
#     #     source.add_node()
#     source.add_edge(0, 3).add_edge(0, 5).add_edge(
#         3, 5).add_edge(1, 4).add_edge(2, 4).add_edge(4, 6).add_edge(6, 2)
#     c = vertex_map(source, 'low', 5)
#     assert (c.at(1) == 5)
#     c.set(1, 100)
#     assert (c.at(1) == source.get_node_attr(1, 'low'))

#     c.add_vertex(7)  # 只能一个一个加
#     assert (c.contains(5) is True)
#     assert (source.get_node_attr(7, 'low') == 5)
#     c.clear('low')
