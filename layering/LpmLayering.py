# coding: utf-8

from graph import Hierarchy, Subgraph
from .Layering import Layering


class LpmLayering(Layering):
    """Longest-path layers with sources and sinks fixed to endpoint layers."""

    def run(self, g: Subgraph) -> Hierarchy:
        h = Hierarchy(g, -1)
        nodes = list(g.get_all_nodes())
        if not nodes:
            h.layers = []
            return h

        indegree = {u: g.in_degree(u) for u in nodes}
        ready = [u for u in nodes if indegree[u] == 0]
        order = []
        while ready:
            u = ready.pop(0)
            order.append(u)
            for v in g.out_neighbours(u):
                if v not in indegree:
                    continue
                indegree[v] -= 1
                if indegree[v] == 0:
                    ready.append(v)
        if len(order) != len(nodes):
            raise ValueError("LpmLayering requires a DAG")

        ranks = {u: 0 for u in nodes}
        for u in order:
            for v in g.out_neighbours(u):
                if v in ranks:
                    ranks[v] = max(ranks[v], ranks[u] + 1)
        max_rank = max(ranks.values(), default=0)
        for u in nodes:
            if g.out_degree(u) == 0:
                ranks[u] = max_rank

        h.layers = [[] for _ in range(max_rank + 1)]
        for u in nodes:
            rank = ranks[u]
            h.set_rank(u, rank)
            h.layers[rank].append(u)
        h.update_all_nodes_pos()
        return h


__all__ = ["LpmLayering"]
