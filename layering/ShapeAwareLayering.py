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
from .LpmLayering import LpmLayering
from .NetworkSimpleLayering import NetworkSimpleLayering
from .Route1Analysis import layer_capacity_model
from .Route1Analysis import layer_intervals as compute_layer_intervals
from .Route1Analysis import solve_fixed_layer_milp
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
    target_aspect_ratio: float = 1.5
    max_width_scale: float = 4.0
    fixed_minimum_height: bool = True
    use_fixed_layer_milp: bool = False
    capacity_width: float | None = None
    real_spacing: float = 50.0
    dummy_spacing: float = 15.0
    dummy_budget: int | None = None
    milp_time_limit: float = 10.0
    min_layer_gap: float | None = None
    preferred_gap: float | None = None
    max_gap: float | None = None
    ellipse_eta: float = 0.0
    use_nonuniform_y: bool = True
    optimize_horizontal: bool = True
    use_target_widths: bool = True
    enable_smoothing: bool = True
    smoothing_w1: float = 1.0
    smoothing_w2: float = 1.0
    smoothing_w3: float = 1.0
    smoothing_max_iterations: int = 20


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
        self.baseline = baseline or LpmLayering()
        self.crossing = BarycentricHeuristic()
        self.last_metrics: LayoutMetrics | None = None
        self.iteration_history: list[dict] = []
        self.last_diagnostics: dict = {}

    def run(self, g: Subgraph) -> Hierarchy:
        self.iteration_history = []
        self.last_diagnostics = {}
        if g.node_count() == 0:
            h = Hierarchy(g, -1)
            h.layers = []
            self.last_metrics = calculate_metrics(h, self.options.profile_power)
            return h

        if not self._is_dag(g):
            raise ValueError("ShapeAwareLayering requires a DAG after cycle removal")

        try:
            intervals = compute_layer_intervals(g)
            baseline = self._baseline_hierarchy(g)
            candidates = self._candidate_hierarchies(g, baseline)
            if not candidates:
                raise RuntimeError("No feasible shape-aware layering candidate")
            best_ranks, best_layers, _ = min(candidates, key=lambda item: item[2])
            best = self._make_hierarchy(g, best_ranks)
            best.layers = [list(layer) for layer in best_layers]
            best.update_all_nodes_pos()
            self.last_metrics = calculate_metrics(best, self.options.profile_power)
            minimal_ranks = intervals["minimal_ranks"]
            moved = [
                u
                for u in g.get_all_nodes()
                if minimal_ranks.get(u) != best.get_rank(u)
            ]
            self.last_diagnostics = {
                "topological_layer_count": intervals["height"],
                "layer_count": best.size(),
                "layer_intervals": {
                    "d_s": intervals["d_s"],
                    "d_t": intervals["d_t"],
                    "l_min": intervals["l_min"],
                    "l_max": intervals["l_max"],
                    "slack": intervals["slack"],
                },
                "layer_assignment": {
                    u: best.get_rank(u) + 1 for u in g.get_all_nodes()
                },
                "baseline_ranks": minimal_ranks,
                "moved_nodes": moved,
                "strict_direction_valid": self._valid_ranks(g, best_ranks),
                "fixed_minimum_height": self.options.fixed_minimum_height,
            }
            return best
        except (RuntimeError, ValueError, TypeError):
            if not self.options.fallback_to_network_simplex:
                raise
            fallback = self._baseline_hierarchy(g)
            self.last_metrics = calculate_metrics(fallback, self.options.profile_power)
            try:
                intervals = compute_layer_intervals(g)
                fallback_ranks = {
                    u: fallback.get_rank(u) for u in g.get_all_nodes()
                }
                self.last_diagnostics = {
                    "topological_layer_count": intervals["height"],
                    "layer_count": fallback.size(),
                    "layer_intervals": {
                        "d_s": intervals["d_s"],
                        "d_t": intervals["d_t"],
                        "l_min": intervals["l_min"],
                        "l_max": intervals["l_max"],
                        "slack": intervals["slack"],
                    },
                    "layer_assignment": {
                        u: fallback.get_rank(u) + 1 for u in g.get_all_nodes()
                    },
                    "baseline_ranks": intervals["minimal_ranks"],
                    "moved_nodes": [],
                    "strict_direction_valid": self._valid_ranks(g, fallback_ranks),
                    "fixed_minimum_height": self.options.fixed_minimum_height,
                    "fallback": True,
                }
            except ValueError:
                self.last_diagnostics = {"fallback": True}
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

    def _score(self, h: Hierarchy):
        metrics = calculate_metrics(h, self.options.profile_power)
        base_score = (
            self.options.span_weight * metrics.total_edge_span
            + self.options.height_weight * metrics.height
            + self.options.crossing_weight * metrics.crossing_count
            + self.options.shape_weight * metrics.shape_error
            + self.options.balance_weight * balance_error(
                [len(layer) for layer in h.layers], self.options.profile_power
            )
        )
        if self.options.capacity_width is not None:
            capacity = layer_capacity_model(
                h,
                self.options.real_spacing,
                self.options.dummy_spacing,
                self.options.capacity_width,
            )
            return (
                capacity["max_overflow"],
                capacity["sum_overflow"],
                base_score,
            )
        return base_score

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
        if self.options.fixed_minimum_height:
            maximum_height = minimum_height
        else:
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
            if (
                self.options.use_fixed_layer_milp
                and self.options.capacity_width is not None
            ):
                milp = solve_fixed_layer_milp(
                    g,
                    height,
                    self.options.capacity_width,
                    self.options.real_spacing,
                    self.options.dummy_spacing,
                    self.options.dummy_budget,
                    self.options.milp_time_limit,
                )
                if milp is not None:
                    ranks = milp["ranks"]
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
                neighbor = self._best_rank_neighbor(
                    g, best_ranks, score, height
                )
                if neighbor is None:
                    break
                best_ranks = neighbor
        return candidates

    def _best_rank_neighbor(
        self, g: Subgraph, ranks: Dict[vertex_t, int], current_score: float, height: int
    ) -> Dict[vertex_t, int] | None:
        intervals = compute_layer_intervals(g)
        l_min, l_max = self._rank_bounds(intervals, g, height)
        best = None
        best_score = current_score
        for u in g.get_all_nodes():
            for delta in (-1, 1):
                candidate = dict(ranks)
                candidate[u] += delta
                if (
                    candidate[u] < l_min[u]
                    or candidate[u] > l_max[u]
                    or not self._valid_ranks(g, candidate)
                ):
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
        return self._legalize_ranks(g, candidate, target_height)

    @staticmethod
    def _rank_bounds(
        intervals: dict, g: Subgraph, target_height: int
    ) -> tuple[Dict[vertex_t, int], Dict[vertex_t, int]]:
        """Zero-based legal rank bounds; intakes bottom, exhausts top."""

        source_set = set(intervals["sources"])
        sink_set = set(intervals["sinks"])
        l_min = {}
        l_max = {}
        for u in g.get_all_nodes():
            if u in source_set and u in sink_set:
                lo = 0
                hi = max(0, target_height - 1)
            elif u in source_set:
                lo = hi = 0
            elif u in sink_set:
                lo = hi = max(0, target_height - 1)
            else:
                lo = intervals["d_s"][u]
                hi = target_height - 1 - intervals["d_t"][u]
            l_min[u] = lo
            l_max[u] = hi
        return l_min, l_max

    def _legalize_ranks(
        self, g: Subgraph, ranks: Dict[vertex_t, int], target_height: int
    ) -> Dict[vertex_t, int] | None:
        """Project ranks into l_min(v)<=l_v<=l_max(v) and edge constraints."""

        intervals = compute_layer_intervals(g)
        order = intervals["order"]
        l_min, l_max = self._rank_bounds(intervals, g, target_height)
        if any(l_min[u] > l_max[u] for u in l_min):
            return None
        candidate = {
            u: max(l_min[u], min(l_max[u], ranks.get(u, l_min[u])))
            for u in l_min
        }
        for u in order:
            pred = max(
                (candidate[v] + 1 for v in g.in_neighbours(u) if v in candidate),
                default=l_min[u],
            )
            candidate[u] = max(candidate[u], pred)
        for u in reversed(order):
            succ = min(
                (candidate[v] - 1 for v in g.out_neighbours(u) if v in candidate),
                default=l_max[u],
            )
            candidate[u] = min(candidate[u], succ)
        if any(
            candidate[u] < l_min[u]
            or candidate[u] > l_max[u]
            or candidate[u] < 0
            for u in candidate
        ):
            return None
        if not self._valid_ranks(g, candidate):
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
