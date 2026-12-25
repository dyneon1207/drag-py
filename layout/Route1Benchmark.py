# coding: utf-8

from graph import Graph, Subgraph
from layering.Route1Analysis import layer_intervals, solve_fixed_layer_milp


def run_small_graph_benchmark(
    graph,
    width: float = 400.0,
    real_spacing: float = 50.0,
    dummy_spacing: float = 15.0,
    time_limit: float = 5.0,
    height=None,
) -> dict:
    """Reproducible small-graph fixed-layer MILP benchmark (not global optimum)."""

    subgraph = Subgraph(graph) if isinstance(graph, Graph) else graph
    intervals = layer_intervals(subgraph)
    target_height = intervals["height"] if height is None else int(height)
    result = solve_fixed_layer_milp(
        subgraph,
        target_height,
        width,
        real_spacing,
        dummy_spacing,
        time_limit=time_limit,
    )
    return {
        "algorithm": "fixed_layer_milp_small_graph",
        "scope": "small_graph_only",
        "height": target_height,
        "width": width,
        "real_spacing": real_spacing,
        "dummy_spacing": dummy_spacing,
        "solved": result is not None,
        "result": result,
        "global_optimal_claim": False,
        "limitations": [
            "small-graph fixed-layer MILP benchmark only",
            "does not seek a unified multi-objective MILP/MIQP global optimum for large graphs",
        ],
        "reproducible": True,
    }


small_graph_milp_benchmark = run_small_graph_benchmark


__all__ = ["run_small_graph_benchmark", "small_graph_milp_benchmark"]
