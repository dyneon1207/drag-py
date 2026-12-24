# coding: utf-8

from __future__ import annotations

import math
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from graph import Hierarchy, Subgraph, vertex_t

from .Layering import Layering


Constraint = Tuple[List[str], List[float], float, float, str]


def _make_solver(
    variable_bounds: Dict[str, Tuple[float, float]],
    constraints: Sequence[Constraint],
    objective: Dict[str, float],
):
    """Build the mixed-integer model used by the Scylla layer solver."""

    from ortools.linear_solver import pywraplp

    solver = pywraplp.Solver.CreateSolver("CBC_MIXED_INTEGER_PROGRAMMING")
    if solver is None:
        raise RuntimeError("Cannot create CBC mixed-integer solver")

    variables = {
        name: solver.IntVar(lower, upper, name)
        for name, (lower, upper) in variable_bounds.items()
    }
    for names, coefficients, lower, upper, constraint_name in constraints:
        constraint = solver.Constraint(lower, upper, constraint_name)
        for name, coefficient in zip(names, coefficients):
            constraint.SetCoefficient(variables[name], coefficient)

    objective_function = solver.Objective()
    for name, coefficient in objective.items():
        objective_function.SetCoefficient(variables[name], coefficient)
    objective_function.SetMinimization()
    return solver, variables


def _solve_ranks(
    variable_bounds: Dict[str, Tuple[float, float]],
    constraints: Sequence[Constraint],
    objective: Dict[str, float],
) -> Optional[Dict[str, int]]:
    solver, variables = _make_solver(variable_bounds, constraints, objective)
    solver.SetTimeLimit(2000)
    status = solver.Solve()
    if status not in (solver.OPTIMAL, solver.FEASIBLE):
        return None
    return {name: int(round(variable.solution_value())) for name, variable in variables.items()}


def _longest_path_ranks(g: Subgraph) -> Dict[vertex_t, int]:
    """Return longest-path ranks for a DAG, used to size solver bounds."""

    raw_graph = g.g.g
    if not raw_graph.is_dag():
        raise ValueError("ScyllaLayering requires a directed acyclic graph")

    ranks = {u: 0 for u in g.get_all_nodes()}
    for u in raw_graph.topological_sorting():
        for v in raw_graph.successors(u):
            ranks[v] = max(ranks[v], ranks[u] + 1)
    return ranks


class ScyllaLayering(Layering):
    """Layer a DAG by minimizing total edge span with Scylla constraints.

    ``virtual_edges`` contains directed edges whose span must equal one. Other
    edges have a minimum span of one. The result uses the project's standard
    ``Hierarchy`` representation.
    """

    def __init__(self, virtual_edges: Iterable[Tuple[vertex_t, vertex_t]] = ()):
        self.virtual_edges = set(virtual_edges)

    def run(self, g: Subgraph) -> Hierarchy:
        h = Hierarchy(g, -1)
        if g.node_count() == 0:
            h.layers = []
            return h

        initial_ranks = _longest_path_ranks(g)
        max_rank = max(initial_ranks.values()) + 1
        if max_rank <= 0:
            max_rank = 1

        variable_bounds = {
            f"v_{u}_rank": (0.0, float(max_rank - 1))
            for u in g.get_all_nodes()
        }
        constraints: List[Constraint] = []
        objective: Dict[str, float] = {}

        for edge_id in g.get_all_edges():
            u, v = g.get_edge_uv_tuple(edge_id)
            names = [f"v_{v}_rank", f"v_{u}_rank"]
            lower, upper = (1.0, 1.0) if (u, v) in self.virtual_edges else (1.0, math.inf)
            constraints.append((names, [1.0, -1.0], lower, upper, f"edge_{edge_id}"))
            objective[names[0]] = objective.get(names[0], 0.0) + 1.0
            objective[names[1]] = objective.get(names[1], 0.0) - 1.0

        solution = _solve_ranks(variable_bounds, constraints, objective)
        if solution is None:
            raise RuntimeError("ScyllaLayering could not find a feasible ranking")

        ranks = {
            u: solution[f"v_{u}_rank"] for u in g.get_all_nodes()
        }
        minimum = min(ranks.values())
        ranks = {u: rank - minimum for u, rank in ranks.items()}
        h.layers = [[] for _ in range(max(ranks.values()) + 1)]
        for u in g.get_all_nodes():
            rank = ranks[u]
            h.set_rank(u, rank)
            h.layers[rank].append(u)
        h.update_all_nodes_pos()
        return h


__all__ = ["ScyllaLayering"]
