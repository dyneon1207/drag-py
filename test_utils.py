# coding: utf-8

from typing import Sequence
from subgraph import Subgraph
from graph import Graph, vertex_t, UVEdge
from layering import Hierarchy


def make_subgraph(g: Graph) -> Subgraph:
    vec: Sequence[vertex_t] = [i for i in range(g.node_count())]
    return Subgraph(g, vec)


def has_edge(g: Subgraph, e: UVEdge) -> bool:
    for v in g.out_neighbours(e.u):
        if v == e.v:
            return True
    return False


def get_total_edge_length(h: Hierarchy) -> int:
    total: int = 0
    for u in h.g.get_all_nodes():
        for v in h.g.out_neighbours(u):
            total += h.span(u, v)
    return total
