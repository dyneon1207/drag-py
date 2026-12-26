# coding: utf-8

from graph import Hierarchy, Subgraph
from .Layering import Layering
from .Route1Analysis import layer_intervals


class LpmLayering(Layering):
    """Longest-path layers with sources and sinks fixed to endpoint layers."""

    def run(self, g: Subgraph) -> Hierarchy:
        h = Hierarchy(g, -1)
        nodes = list(g.get_all_nodes())
        if not nodes:
            h.layers = []
            return h

        intervals = layer_intervals(g)
        ranks = intervals["minimal_ranks"]
        max_rank = intervals["height"] - 1
        # Keep DAG leaves as late as possible without occupying a protected row.
        for u in nodes:
            if not g.out_degree(u):
                ranks[u] = intervals["l_max"][u] - 1
        h.layers = [[] for _ in range(max_rank + 1)]
        for u in nodes:
            rank = ranks[u]
            h.set_rank(u, rank)
            h.layers[rank].append(u)
        h.update_all_nodes_pos()
        return h


__all__ = ["LpmLayering"]
