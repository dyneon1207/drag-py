# coding: utf-8

from __future__ import annotations


class Route1StageError(RuntimeError):
    """Candidate failure tagged with the pipeline stage that failed."""

    def __init__(self, stage: str, reason: str):
        self.stage = stage
        self.reason = reason
        super().__init__(reason)


def _extract_report(candidate):
    if isinstance(candidate, dict):
        if "report" in candidate and isinstance(candidate["report"], dict):
            return candidate["report"]
        if any(
            key in candidate
            for key in ("ordering", "ordering_crossing_count", "layer_assignment")
        ):
            return candidate
        return None
    components = getattr(candidate, "route1_components", None)
    if components:
        return components[0]
    return None


def _gap_deficits(report: dict) -> tuple[float, float]:
    if "max_gap_deficit" in report or "total_gap_deficit" in report:
        return (
            float(report.get("max_gap_deficit", 0.0)),
            float(report.get("total_gap_deficit", 0.0)),
        )
    horizontal = report.get("horizontal_diagnostics") or {}
    gap_values = report.get(
        "layer_gap_values", horizontal.get("layer_gap_values", [])
    )
    gap_minimums = report.get(
        "layer_gap_minimums", horizontal.get("layer_gap_minimums", [])
    )
    max_deficit = 0.0
    total_deficit = 0.0
    for values, minimums in zip(gap_values, gap_minimums):
        for gap, minimum in zip(values, minimums):
            deficit = max(0.0, float(minimum) - float(gap))
            max_deficit = max(max_deficit, deficit)
            total_deficit += deficit
    if not gap_values:
        total_deficit = float(report.get("min_gap_deficit_rate", 0.0))
        max_deficit = total_deficit
    return max_deficit, total_deficit


def objective_submetrics(candidate) -> dict:
    """Extract J1..J7 submetrics from a Route-I candidate report."""

    report = _extract_report(candidate)
    if report is None:
        report = candidate if isinstance(candidate, dict) else {}
    horizontal = report.get("horizontal_diagnostics") or {}
    vertical = report.get("vertical_diagnostics") or {}
    max_gap_deficit, total_gap_deficit = _gap_deficits(report)
    capacity_overflow_peak = report.get("capacity_overflow_peak")
    if capacity_overflow_peak is None:
        capacity_overflow_peak = max(
            report.get("capacity_overflow_per_layer", [0.0]), default=0.0
        )
    strict_direction = bool(report.get("strict_direction_valid", True))
    overlap_count = int(report.get("overlap_count", 0))
    ordering_consistent = bool(report.get("ordering_consistent", True))
    hard_feasible = bool(
        strict_direction
        and overlap_count == 0
        and ordering_consistent
        and max_gap_deficit <= 1e-6
        and total_gap_deficit <= 1e-6
        and float(capacity_overflow_peak) <= 1e-6
    )
    preferred_gap_deviation = report.get("preferred_gap_deviation")
    if preferred_gap_deviation is None:
        preferred_gap_deviation = horizontal.get(
            "preferred_gap_deviation", 0.0
        )
    equal_spacing_deviation = report.get("equal_spacing_deviation")
    if equal_spacing_deviation is None:
        equal_spacing_deviation = vertical.get("total_gap_deviation", 0.0)
    return {
        "J1_hard_feasible": hard_feasible,
        "J1_strict_direction_valid": strict_direction,
        "J1_overlap_count": overlap_count,
        "J1_ordering_consistent": ordering_consistent,
        "J1_capacity_overflow_peak": float(capacity_overflow_peak),
        "J2_max_gap_deficit": max_gap_deficit,
        "J2_total_gap_deficit": total_gap_deficit,
        "J3_geometric_crossing_count": int(
            report.get("geometric_crossing_count", 0)
        ),
        "J3_edge_node_penetration_count": int(
            report.get("edge_node_penetration_count", 0)
        ),
        "J3_edge_node_penetration_sum": float(
            report.get("edge_node_penetration_sum", 0.0)
        ),
        "J4_outer_contour_error": float(
            report.get("outer_contour_error", 0.0)
        ),
        "J4_boundary_continuity": float(
            report.get("boundary_continuity", 0.0)
        ),
        "J5_dummy_chain_curvature": float(
            report.get("dummy_chain_curvature", 0.0)
        ),
        "J5_dummy_chain_target_deviation": float(
            report.get("dummy_chain_target_deviation", 0.0)
        ),
        "J6_preferred_gap_deviation": float(preferred_gap_deviation),
        "J7_reversed_edge_count": int(report.get("reversed_edge_count", 0)),
        "J7_dummy_node_count": int(report.get("dummy_node_count", 0)),
        "J7_equal_spacing_deviation": float(equal_spacing_deviation),
    }


def lexicographic_key(candidate) -> tuple:
    """Unique J1 -> J7 lexicographic key; each level locks before the next."""

    metrics = objective_submetrics(candidate)
    j1 = (
        0
        if metrics["J1_hard_feasible"]
        else 1
        + int(not metrics["J1_strict_direction_valid"])
        + int(metrics["J1_overlap_count"] != 0)
        + int(not metrics["J1_ordering_consistent"])
        + int(metrics["J1_capacity_overflow_peak"] > 1e-6)
        + int(metrics["J2_total_gap_deficit"] > 1e-6)
    )
    return (
        j1,
        (
            metrics["J2_max_gap_deficit"],
            metrics["J2_total_gap_deficit"],
        ),
        (
            metrics["J3_geometric_crossing_count"],
            metrics["J3_edge_node_penetration_count"],
            metrics["J3_edge_node_penetration_sum"],
        ),
        (
            metrics["J4_outer_contour_error"],
            metrics["J4_boundary_continuity"],
        ),
        (
            metrics["J5_dummy_chain_curvature"],
            metrics["J5_dummy_chain_target_deviation"],
        ),
        metrics["J6_preferred_gap_deviation"],
        (
            metrics["J7_reversed_edge_count"],
            metrics["J7_dummy_node_count"],
            metrics["J7_equal_spacing_deviation"],
        ),
    )


def rank_candidates(candidates):
    return sorted(candidates, key=lexicographic_key)


class Route1CandidateManager:
    """Evaluate, score and fall back across Route-I candidates."""

    def __init__(self):
        self.records = []

    def evaluate(
        self,
        candidate_id: str,
        builder,
        stage: str = "build",
        before_order_metrics=None,
    ) -> dict:
        record = {
            "candidate_id": candidate_id,
            "status": "ok",
            "failure_stage": None,
            "failure_reason": None,
            "fallback_reason": None,
            "objective_submetrics_before_order": before_order_metrics,
            "objective_submetrics_after_route": None,
        }
        try:
            result = builder()
            if isinstance(result, dict) and result.get("status") == "failed":
                record.update(result)
                record.setdefault(
                    "objective_submetrics_before_order", before_order_metrics
                )
                record.setdefault("objective_submetrics_after_route", None)
                record.setdefault("fallback_reason", f"candidate {candidate_id} failed")
                self.records.append(record)
                return record
            report = _extract_report(result)
            if report is None:
                raise Route1StageError(
                    "validation", "candidate returned no route1 report"
                )
            if before_order_metrics is None:
                before_order_metrics = report.get(
                    "objective_submetrics_before_order", {}
                )
            report.setdefault(
                "objective_submetrics_before_order", before_order_metrics
            )
            after = objective_submetrics(report)
            report.setdefault("objective_submetrics_after_route", after)
            record.update(
                {
                    "report": report,
                    "objective_submetrics_before_order": report[
                        "objective_submetrics_before_order"
                    ],
                    "objective_submetrics_after_route": report[
                        "objective_submetrics_after_route"
                    ],
                    "lexicographic_key": lexicographic_key(report),
                }
            )
        except Route1StageError as error:
            record.update(
                {
                    "status": "failed",
                    "failure_stage": error.stage,
                    "failure_reason": error.reason,
                    "fallback_reason": (
                        f"candidate {candidate_id} failed at {error.stage}: "
                        f"{error.reason}"
                    ),
                }
            )
        except Exception as error:
            record.update(
                {
                    "status": "failed",
                    "failure_stage": stage,
                    "failure_reason": str(error),
                    "fallback_reason": (
                        f"candidate {candidate_id} failed at {stage}: {error}"
                    ),
                }
            )
        self.records.append(record)
        return record

    def choose(self, candidate_specs) -> dict:
        self.records = []
        evaluated = []
        for spec in candidate_specs:
            evaluated.append(
                self.evaluate(
                    candidate_id=spec["candidate_id"],
                    builder=spec["builder"],
                    stage=spec.get("stage", "build"),
                    before_order_metrics=spec.get("before_order_metrics"),
                )
            )
        successful = [record for record in evaluated if record["status"] == "ok"]
        if not successful:
            return {
                "status": "failed",
                "selected": None,
                "records": evaluated,
                "fallback_reason": "all_candidates_failed",
            }
        best = min(successful, key=lambda record: record["lexicographic_key"])
        fallback_reason = None
        best_index = evaluated.index(best)
        if best_index > 0:
            skipped = [
                record["candidate_id"] for record in evaluated[:best_index]
            ]
            fallback_reason = (
                f"selected {best['candidate_id']} after {', '.join(skipped)}"
            )
            best["fallback_reason"] = fallback_reason
            best["report"]["fallback_reason"] = fallback_reason
        return {
            "status": "ok",
            "selected": best,
            "records": evaluated,
            "fallback_reason": fallback_reason,
        }


def select_candidate(candidate_specs) -> dict:
    return Route1CandidateManager().choose(candidate_specs)


__all__ = [
    "Route1CandidateManager",
    "Route1StageError",
    "lexicographic_key",
    "objective_submetrics",
    "rank_candidates",
    "select_candidate",
]
