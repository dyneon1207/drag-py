# coding: utf-8

from graph import Hierarchy, Subgraph
from lpm import Lpm, OutNeighboursIterator

from .Layering import Layering


class LpmLayering(Layering):
    """Assign layers with the longest-path method used by :class:`Lpm`."""

    def run(self, g: Subgraph) -> Hierarchy:
        h = Hierarchy(g, -1)
        if g.node_count() == 0:
            h.layers = []
            return h

        lpm = Lpm(g)
        lpm.global_seach_longest_path()

        ranks = [lpm.global_layer[u] for u in g.get_all_nodes()]
        min_rank = min(ranks)
        max_rank = max(ranks)
        h.layers = [[] for _ in range(max_rank - min_rank + 1)]

        for u in g.get_all_nodes():
            rank = lpm.global_layer[u] - min_rank
            h.set_rank(u, rank)
            h.layers[rank].append(u)

        h.update_all_nodes_pos()
        return h


__all__ = ["LpmLayering"]
