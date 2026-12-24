# coding: utf-8

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Sequence

from graph import Hierarchy, Subgraph, vertex_t

from .Layering import Layering
from .LayeringMetrics import (
    LayoutMetrics,
    balance_error,
    calculate_metrics,
    target_layer_profile,
)
from .NetworkSimpleLayering import NetworkSimpleLayering
from crossing import BarycentricHeuristic


@dataclass(frozen=True)
class ShapeAwareLayeringOptions:
    shape_weight: float = 0.2
    balance_weight: float = 0.1
    span_weight: float = 1.0
    height_weight: float = 0.2
    crossing_weight: float = 0.5
    max_iterations: int = 5
    candidate_layer_slack: int = 2
    max_candidate_layers: int | None = None
    fallback_to_network_simplex: bool = True
    profile_power: float = 1.0
    width_scale: float | None = None
    target_aspect_ratio: float = 0.2
    max_width_scale: float = 4.0


class ShapeAwareLayering(Layering):
    """Choose a fixed-direction layering with an ellipse-like width profile.

    The first implementation evaluates feasible rank candidates generated from
    a Network Simplex baseline. It never relaxes the strict DAG constraint.
    """

    def __init__(
        self,
        options: ShapeAwareLayeringOptions | None = None,
        baseline: Layering | None = None,
    ):
        self.options = options or ShapeAwareLayeringOptions()
        self.baseline = baseline or NetworkSimpleLayering()
        self.crossing = BarycentricHeuristic()
        self.last_metrics: LayoutMetrics | None = None
        self.iteration_history: list[dict] = []

    def run(self, g: Subgraph) -> Hierarchy:
        self.iteration_history = []
        if g.node_count() == 0:
            h = Hierarchy(g, -1)
            h.layers = []
            self.last_metrics = calculate_metrics(h, self.options.profile_power)
            return h

        if not self._is_dag(g):
            raise ValueError("ShapeAwareLayering requires a DAG after cycle removal")

        try:
            baseline = self._baseline_hierarchy(g)
            candidates = self._candidate_hierarchies(g, baseline)
            if not candidates:
                raise RuntimeError("No feasible shape-aware layering candidate")
            best_ranks, best_layers, _ = min(candidates, key=lambda item: item[2])
            best = self._make_hierarchy(g, best_ranks)
            best.layers = [list(layer) for layer in best_layers]
            best.update_all_nodes_pos()
            self.last_metrics = calculate_metrics(best, self.options.profile_power)
            return best
        except (RuntimeError, ValueError, TypeError):
            if not self.options.fallback_to_network_simplex:
                raise
            fallback = self._baseline_hierarchy(g)
            self.last_metrics = calculate_metrics(fallback, self.options.profile_power)
            return fallback

    def _baseline_hierarchy(self, g: Subgraph) -> Hierarchy:
        try:
            return self.baseline.run(g)
        except Exception:
            if not self.options.fallback_to_network_simplex:
                raise
            ranks = {u: 0 for u in g.get_all_nodes()}
            for u in self._topological_order(g):
                for v in g.out_neighbours(u):
                    if v in ranks:
                        ranks[v] = max(ranks[v], ranks[u] + 1)
            return self._make_hierarchy(g, ranks)

    def _score(self, h: Hierarchy) -> float:
        metrics = calculate_metrics(h, self.options.profile_power)
        return (
            self.options.span_weight * metrics.total_edge_span
            + self.options.height_weight * metrics.height
            + self.options.crossing_weight * metrics.crossing_count
            + self.options.shape_weight * metrics.shape_error
            + self.options.balance_weight * balance_error(
                [len(layer) for layer in h.layers], self.options.profile_power
            )
        )

    def target_layer_widths(
        self, h: Hierarchy, node_size: float, node_dist: float
    ) -> Sequence[float]:
        """Build feasible geometric widths from the configured profile."""

        profile = target_layer_profile(h.size(), self.options.profile_power)
        minimums = [
            sum(
                0.0 if h.graph().is_dummy_node(u) else 2 * node_size
                for u in layer
            )
            + node_dist
            * max(0, sum(1 for u in layer if not h.graph().is_dummy_node(u)) - 1)
            for layer in h.layers
        ]
        scale = (
            sum(minimums) / sum(profile)
            if profile and sum(profile)
            else max(minimums, default=0.0)
        )
        return [
            max(minimum, scale * target)
            for minimum, target in zip(minimums, profile)
        ]

    def _candidate_hierarchies(
        self, g: Subgraph, baseline: Hierarchy
    ) -> Sequence[tuple[Dict[vertex_t, int], Sequence[Sequence[vertex_t]], float]]:
        baseline_ranks = {u: baseline.get_rank(u) for u in g.get_all_nodes()}
        baseline_height = baseline.size()
        minimum_height = self._longest_path_height(g)
        maximum_height = max(
            minimum_height,
            baseline_height + max(0, self.options.candidate_layer_slack),
        )
        if self.options.max_candidate_layers is not None:
            maximum_height = min(
                maximum_height, max(minimum_height, self.options.max_candidate_layers)
            )

        candidates = []
        for height in range(minimum_height, maximum_height + 1):
            ranks = self._rescale_ranks(g, baseline_ranks, baseline_height, height)
            if ranks is None:
                continue
            best_ranks = dict(ranks)
            for _ in range(max(1, self.options.max_iterations)):
                candidate = self._make_hierarchy(g, best_ranks)
                self._optimize_order(candidate)
                score = self._score(candidate)
                candidates.append(
                    (
                        dict(best_ranks),
                        [list(layer) for layer in candidate.layers],
                        score,
                    )
                )
                self.iteration_history.append(
                    {"ranks": dict(best_ranks), "score": score}
                )
                neighbor = self._best_rank_neighbor(g, best_ranks, score)
                if neighbor is None:
                    break
                best_ranks = neighbor
        return candidates

    def _best_rank_neighbor(
        self, g: Subgraph, ranks: Dict[vertex_t, int], current_score: float
    ) -> Dict[vertex_t, int] | None:
        best = None
        best_score = current_score
        for u in g.get_all_nodes():
            for delta in (-1, 1):
                candidate = dict(ranks)
                candidate[u] += delta
                if candidate[u] < 0 or not self._valid_ranks(g, candidate):
                    continue
                candidate = self._compact_ranks(g, candidate)
                score = self._score(self._make_hierarchy(g, candidate))
                if score < best_score:
                    best, best_score = candidate, score
        return best

    @staticmethod
    def _valid_ranks(g: Subgraph, ranks: Dict[vertex_t, int]) -> bool:
        return all(
            ranks[v] >= ranks[u] + 1
            for u in g.get_all_nodes()
            for v in g.out_neighbours(u)
            if v in ranks
        )

    @staticmethod
    def _compact_ranks(g: Subgraph, ranks: Dict[vertex_t, int]) -> Dict[vertex_t, int]:
        used = sorted(set(ranks.values()))
        mapping = {rank: index for index, rank in enumerate(used)}
        compacted = {u: mapping[rank] for u, rank in ranks.items()}
        return compacted if ShapeAwareLayering._valid_ranks(g, compacted) else ranks

    def _optimize_order(self, h: Hierarchy):
        """Apply bounded crossing reduction while keeping every rank fixed."""

        previous = None
        for _ in range(max(0, self.options.max_iterations)):
            current = h.count_crossings()
            if previous is not None and current >= previous:
                break
            previous = current
            self.crossing.run(h)

    def _rescale_ranks(
        self,
        g: Subgraph,
        baseline_ranks: Dict[vertex_t, int],
        baseline_height: int,
        target_height: int,
    ) -> Dict[vertex_t, int] | None:
        if target_height <= 0:
            return None
        if baseline_height <= 1:
            candidate = {u: 0 for u in g.get_all_nodes()}
        else:
            scale = (target_height - 1) / (baseline_height - 1)
            candidate = {
                u: round(baseline_ranks[u] * scale) for u in g.get_all_nodes()
            }

        for u in self._topological_order(g):
            predecessor_rank = max(
                (candidate[v] + 1 for v in g.in_neighbours(u) if v in candidate),
                default=0,
            )
            candidate[u] = max(candidate[u], predecessor_rank)

        if max(candidate.values(), default=0) >= target_height:
            return None
        return candidate

    def _make_hierarchy(
        self, g: Subgraph, ranks: Dict[vertex_t, int]
    ) -> Hierarchy:
        h = Hierarchy(g, -1)
        h.layers = [[] for _ in range(max(ranks.values(), default=-1) + 1)]
        for u in g.get_all_nodes():
            rank = ranks[u]
            h.set_rank(u, rank)
            h.layers[rank].append(u)
        h.update_all_nodes_pos()
        return h

    @staticmethod
    def _is_dag(g: Subgraph) -> bool:
        try:
            ShapeAwareLayering._topological_order(g)
        except ValueError:
            return False
        return True

    @staticmethod
    def _topological_order(g: Subgraph) -> Sequence[vertex_t]:
        nodes = list(g.get_all_nodes())
        indegree = {u: sum(v in nodes for v in g.in_neighbours(u)) for u in nodes}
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
            raise ValueError("ShapeAwareLayering requires a DAG")
        return order

    @classmethod
    def _longest_path_height(cls, g: Subgraph) -> int:
        order = cls._topological_order(g)
        ranks = {u: 0 for u in g.get_all_nodes()}
        for u in order:
            for v in g.out_neighbours(u):
                if v in ranks:
                    ranks[v] = max(ranks[v], ranks[u] + 1)
        return max(ranks.values(), default=0) + 1


__all__ = ["ShapeAwareLayering", "ShapeAwareLayeringOptions"]
