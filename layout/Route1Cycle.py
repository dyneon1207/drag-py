# coding: utf-8

from __future__ import annotations


class Route1CycleError(ValueError):
    """Raised when strict Route-I entry guards reject a cyclic input."""

    def __init__(self, diagnostics: dict):
        self.diagnostics = dict(diagnostics)
        summary = (
            f"Route-I strict mode requires a DAG: "
            f"{diagnostics.get('cycle_count', 0)} cycle(s) detected"
        )
        super().__init__(summary)

    @property
    def cycle_diagnostics(self) -> dict:
        return self.diagnostics


def diagnose_cycles(graph) -> dict:
    """Detect directed cycles without mutating the graph."""

    nodes = list(graph.get_all_nodes())
    adjacency = {
        u: list(dict.fromkeys(graph.out_neighbours(u))) for u in nodes
    }
    state: dict[int, int] = {u: 0 for u in nodes}
    self_loops: list[int] = []
    two_cycles: list[dict] = []
    back_edges: list[list[int]] = []

    def visit(u: int):
        state[u] = 1
        for v in adjacency.get(u, []):
            if u == v:
                self_loops.append(u)
                continue
            if state.get(v) == 1:
                if u in adjacency.get(v, []):
                    pair = {u, v}
                    if not any(
                        set(entry["nodes"]) == pair for entry in two_cycles
                    ):
                        two_cycles.append(
                            {
                                "nodes": sorted(pair),
                                "edges": [[u, v], [v, u]],
                            }
                        )
                else:
                    back_edges.append([u, v])
            elif state.get(v) == 0:
                visit(v)
        state[u] = 2

    for u in nodes:
        if state[u] == 0:
            visit(u)

    back_edges = sorted(back_edges)
    self_loops = sorted(self_loops)
    cycle_count = len(self_loops) + len(two_cycles) + len(back_edges)
    return {
        "is_dag": cycle_count == 0,
        "has_cycle": cycle_count > 0,
        "cycle_count": cycle_count,
        "self_loops": self_loops,
        "two_cycles": two_cycles,
        "back_edges": back_edges,
    }
