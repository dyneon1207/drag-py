# coding: utf-8

import math
from typing import Optional, Sequence
from stl4py import nth_element
from vec2 import vec2
from graph import Hierarchy, vertex_t, vertex_map, edge_set, NodeAttr, GraphAttr
from layering.Route1Analysis import (
    boundary_path_analysis,
    layer_capacity_model,
    min_guaranteed_gap,
    vertical_y_bounds,
)
from crossing.FastCrossingCounter import count_hierarchy_crossings
from .CanvasConfig import CanvasConfig
from .ChainTargets import (
    arc_x,
    build_chain_data,
    compute_chain_targets,
    linear_x,
)
from .RestrictedSmoothing import (
    RestrictedSmoothingOptimizer,
    SmoothingConfig,
)
from .TargetEllipseSpacingOptimizer import (
    SpacingConfig,
    TargetEllipseSpacingOptimizer,
)
from .LabelGeometry import (
    LabelGeometry,
    UNVERIFIED_LABEL_STATUS,
    label_validation_summary,
)
from .Positioning import Positioning
from .BoundingBox import BoundingBox


class Orient:
    upper_left = 0
    lower_left = 1
    upper_right = 2
    lower_right = 3


class FastAndSimplePositioning(Positioning):

    nodes: vertex_map[NodeAttr]
    boxes: vertex_map[BoundingBox]

    def __init__(
        self,
        attr: GraphAttr,
        nodes: vertex_map[NodeAttr] = None,
        boxes: vertex_map = None,
        target_aspect_ratio: float = None,
        max_width_scale: float = None,
        min_layer_gap: float = None,
        preferred_gap: float = None,
        max_gap: float = None,
        ellipse_eta: float = 0.0,
        label_reserve: float = None,
        arrow_reserve: float = None,
        use_nonuniform_y: bool = True,
        optimize_horizontal: bool = True,
        use_target_widths: bool = True,
        label_geometries: Optional[dict[int, LabelGeometry]] = None,
        canvas_config: Optional[CanvasConfig] = None,
        real_spacing: Optional[float] = None,
        dummy_spacing: Optional[float] = None,
        enable_smoothing: bool = True,
        smoothing_w1: float = 1.0,
        smoothing_w2: float = 1.0,
        smoothing_w3: float = 1.0,
        smoothing_max_iterations: int = 20,
    ):
        self.attr = attr
        self.nodes = nodes
        self.boxes = boxes
        self.target_aspect_ratio = target_aspect_ratio
        self.max_width_scale = max_width_scale
        self.min_layer_gap = min_layer_gap if min_layer_gap is not None else attr.layer_dist
        self.preferred_gap = preferred_gap
        self.max_gap = max_gap
        self.ellipse_eta = ellipse_eta
        self.label_reserve = label_reserve
        self.arrow_reserve = arrow_reserve
        self.use_nonuniform_y = use_nonuniform_y
        self.optimize_horizontal = optimize_horizontal
        self.use_target_widths = use_target_widths
        self.label_geometries = label_geometries or {}
        self.canvas_config = canvas_config
        self.real_spacing = (
            real_spacing if real_spacing is not None else attr.node_dist
        )
        self.dummy_spacing = (
            dummy_spacing if dummy_spacing is not None else attr.node_size
        )
        self.enable_smoothing = enable_smoothing
        self.smoothing_config = SmoothingConfig(
            w1=smoothing_w1,
            w2=smoothing_w2,
            w3=smoothing_w3,
            max_iterations=smoothing_max_iterations,
        )
        self.smoothing_diagnostics = {}
        self._smoothing_contexts = []
        self.label_validation_status = UNVERIFIED_LABEL_STATUS
        self.label_unverified_nodes = []
        self.canvas_diagnostics = {}
        self.horizontal_overflow_diagnostics = []
        self.conflicts = []
        self.layer_y = []
        self.target_widths = []
        self.vertical_diagnostics = {}
        self.horizontal_diagnostics = {}

    def init(self, h: Hierarchy):
        # TODO 初始值如何定的呢
        g = h.graph()
        self.conflicting = edge_set(g, "conflicting", lambda: [])
        self.medians = vertex_map(g, "medians", lambda: [-1, -1, -1, -1])
        self.root = vertex_map(g, "root", lambda: [-1, -1, -1, -1])
        self.align = vertex_map(g, "align", lambda: [-1, -1, -1, -1])
        self.sink = vertex_map(g, "sink", lambda: [-1, -1, -1, -1])
        self.shift = vertex_map(g, "shift", lambda: [0.0, 0.0, 0.0, 0.0])
        self.x_ = vertex_map[Optional[float]](g, "x_", lambda: [None, None, None, None])
        # self.boxes = vertex_map(g, 'boxes', lambda: BoundingBox())
        self.max = [-1000000.0, -1000000.0, -1000000.0, -1000000.0]
        self.min = [1000000.0, 1000000.0, 1000000.0, 1000000.0]
        for u in g.get_all_nodes():
            for j in range(4):
                self.root[u][j] = u
                self.align[u][j] = u
                self.sink[u][j] = u
                self.shift[u][j] = 0.0

    def _sync_label_validation(self, h: Hierarchy):
        real_nodes = [
            u for u in h.graph().get_all_nodes() if not h.graph().is_dummy_node(u)
        ]
        geometries = self.label_geometries or {}
        status, unverified = label_validation_summary(geometries, real_nodes)
        self.label_validation_status = status
        self.label_unverified_nodes = unverified

    def _label_width_for(self, u: int, fallback: float) -> float:
        geometry = (self.label_geometries or {}).get(u)
        if geometry is not None and geometry.verified:
            return float(geometry.width)
        return fallback

    def layer_demand(self, h: Hierarchy) -> Sequence[dict]:
        """9.3: minimum readable width R_k for real and dummy objects in each layer."""

        radius = self.attr.node_size
        node_width = 2 * radius
        label_reserve = (
            self.label_reserve if self.label_reserve is not None else node_width
        )
        arrow_reserve = (
            self.arrow_reserve if self.arrow_reserve is not None else radius
        )
        gap_min = self.attr.node_dist
        border = self.attr.node_dist / 2
        g = h.graph()
        self._sync_label_validation(h)

        demands = []
        for layer in h.layers:
            ordered = sorted(layer, key=lambda u: h.get_pos(u))
            objects = [
                max(
                    node_width,
                    self._label_width_for(u, label_reserve),
                    arrow_reserve,
                )
                if not g.is_dummy_node(u)
                else arrow_reserve
                for u in ordered
            ]
            r_k = 2 * border + sum(objects) + gap_min * max(0, len(objects) - 1)
            demands.append(
                {
                    "b_left": border,
                    "b_right": border,
                    "objects": ordered,
                    "q": objects,
                    "g_min": gap_min,
                    "R": r_k,
                }
            )
        return demands

    @staticmethod
    def ellipse_target_width(
        y: float, width: float, height: float, eta: float = 0.0
    ) -> float:
        """9.2: standard or egg-shaped ellipse target width at y."""

        if height <= 0:
            return width
        t = 2.0 * y / height - 1.0
        radicand = max(0.0, 1.0 - t * t)
        return max(0.0, width * math.sqrt(radicand) * (1.0 + eta * t))

    @staticmethod
    def layer_target_widths(
        y_positions: Sequence[float],
        width: float,
        height: float,
        minimums: Sequence[float] = None,
        eta: float = 0.0,
    ) -> Sequence[float]:
        """9.2: ellipse target width A_k at each layer y_k.

        ``minimums`` is only applied when explicitly supplied; the default
        keeps raw A_k so horizontal capacity conflicts are not masked.
        """

        values = [
            FastAndSimplePositioning.ellipse_target_width(y, width, height, eta)
            for y in y_positions
        ]
        if minimums is None:
            return values
        return [max(a_k, r_k) for a_k, r_k in zip(values, minimums)]

    @staticmethod
    def _solve_vertical_rhythm(
        count: int,
        height: float,
        a: Sequence[float],
        b: Sequence[float],
        gap_lo: float,
        gap_hi: float,
        equal_step: float,
    ) -> Optional[Sequence[float]]:
        """A.9 second stage: min sum |g_k - g_bar| under box/gap constraints."""

        try:
            from ortools.linear_solver import pywraplp

            solver = pywraplp.Solver.CreateSolver("GLOP")
        except Exception:
            solver = None
        if solver is not None:
            y = [solver.NumVar(a[k], b[k], f"y_{k}") for k in range(count)]
            solver.Add(y[0] == 0.0)
            solver.Add(y[-1] == height)
            deviation = []
            for k in range(count - 1):
                gap = y[k + 1] - y[k]
                solver.Add(gap >= gap_lo)
                solver.Add(gap <= gap_hi)
                d = solver.NumVar(0.0, solver.infinity(), f"d_{k}")
                solver.Add(d >= gap - equal_step)
                solver.Add(d >= equal_step - gap)
                deviation.append(d)
            solver.Minimize(sum(deviation))
            if solver.Solve() in (
                pywraplp.Solver.OPTIMAL,
                pywraplp.Solver.FEASIBLE,
            ):
                return [float(var.solution_value()) for var in y]

        # Fallback: clamp equal spacing into [a_k, b_k] then propagate gaps.
        ys = [min(b[k], max(a[k], k * equal_step)) for k in range(count)]
        for k in range(count - 2, -1, -1):
            ys[k] = min(ys[k], ys[k + 1] - gap_lo)
        for k in range(1, count):
            ys[k] = max(ys[k], ys[k - 1] + gap_lo)
        return ys if all(a[k] <= ys[k] <= b[k] for k in range(count)) else None

    @staticmethod
    def _vertical_feasible(
        count: int,
        height: float,
        a: Sequence[float],
        b: Sequence[float],
        gap_lo: float,
        gap_hi: float,
    ) -> bool:
        lo = a[0]
        hi = a[0]
        for k in range(1, count - 1):
            lo = max(a[k], lo + gap_lo)
            hi = min(b[k], hi + gap_hi)
            if lo > hi + 1e-7:
                return False
        return (
            lo + gap_lo <= height + 1e-7
            and height <= hi + gap_hi + 1e-7
        )

    def screen_vertical_with_d_k(
        self, h: Hierarchy, width: float, height: float
    ) -> dict:
        """Initial vertical screening with approximate capacity D_k."""

        g = h.graph()
        count = h.size()
        model = layer_capacity_model(
            h, self.real_spacing, self.dummy_spacing, width
        )
        dense = [float(value) for value in model["D"]]
        if count > 1:
            equal_ys = [k * height / (count - 1) for k in range(count)]
        else:
            equal_ys = [0.0]
        ellipse = [
            self.ellipse_target_width(y, width, height, self.ellipse_eta)
            for y in equal_ys
        ]
        overflow = [
            0.0
            if k in (0, count - 1)
            else max(0.0, dense[k] - ellipse[k])
            for k in range(count)
        ]
        bounds = vertical_y_bounds(dense, width, height) if count else []
        feasible = bounds is not None and all(
            value <= 1e-6 for value in overflow
        )
        record = {
            "n": list(model["n"]),
            "d": list(model["d"]),
            "D_k": dense,
            "A_k": ellipse,
            "overflow": overflow,
            "bounds": bounds,
            "feasible": feasible,
            "real_spacing": self.real_spacing,
            "dummy_spacing": self.dummy_spacing,
        }
        self.vertical_diagnostics["d_k_screening"] = record
        self.vertical_diagnostics["d_k_screening_values"] = list(dense)
        return record

    def nonuniform_layer_y(
        self, h: Hierarchy, width: float, height: float, gap_min: float
    ) -> Sequence[float]:
        """4.3 + A.8/A.9: feasible nonuniform y minimizing gap deviation."""

        count = h.size()
        self.vertical_diagnostics = {}
        self.screen_vertical_with_d_k(h, width, height)
        if count <= 1:
            self.vertical_diagnostics.update(
                {
                    "feasible": True,
                    "equal_spacing_feasible": True,
                    "layer_y": [0.0],
                    "layer_gaps": [],
                    "capacity_overflow_per_layer": [0.0],
                }
            )
            return [0.0]
        if height < (count - 1) * gap_min:
            self.conflicts.append(
                {
                    "type": "height_infeasible",
                    "height": height,
                    "min_required": (count - 1) * gap_min,
                    "min_guaranteed_gap": 0.0,
                }
            )
            self.vertical_diagnostics.update(
                {
                    "feasible": False,
                    "equal_spacing_feasible": False,
                    "layer_y": [k * gap_min for k in range(count)],
                    "layer_gaps": [gap_min] * (count - 1),
                    "capacity_overflow_per_layer": [0.0] * count,
                }
            )
            return [k * gap_min for k in range(count)]

        demands = self.layer_demand(h)
        minimums = [demand["R"] for demand in demands]
        equal_step = height / (count - 1)
        equal_ys = [k * equal_step for k in range(count)]
        bounds = vertical_y_bounds(minimums, width, height)
        guaranteed_gap = min_guaranteed_gap(minimums, width, height)
        if bounds is None:
            # Some layer needs more width than the ellipse can provide.
            infeasible_layers = [
                k
                for k in range(1, count - 1)
                if width <= 0 or minimums[k] > width + 1e-9
            ]
            for k in infeasible_layers:
                self.conflicts.append(
                    {
                        "type": "capacity_width_infeasible",
                        "layer": k,
                        "R_k": minimums[k],
                        "width": width,
                    }
                )
            self.vertical_diagnostics.update(
                {
                    "feasible": False,
                    "equal_spacing_feasible": False,
                    "layer_y": list(equal_ys),
                    "layer_gaps": [equal_step] * (count - 1),
                    "capacity_overflow_per_layer": [
                        0.0
                        if k in (0, count - 1)
                        else max(0.0, minimums[k] - width)
                        for k in range(count)
                    ],
                    "min_guaranteed_gap": guaranteed_gap,
                }
            )
            return equal_ys
        a, b = bounds

        if guaranteed_gap is None or guaranteed_gap < gap_min - 1e-7:
            self.conflicts.append(
                {
                    "type": "height_infeasible",
                    "height": height,
                    "min_required": (count - 1) * gap_min,
                    "min_guaranteed_gap": guaranteed_gap,
                }
            )
            self.vertical_diagnostics.update(
                {
                    "feasible": False,
                    "equal_spacing_feasible": False,
                    "layer_y": list(equal_ys),
                    "layer_gaps": [equal_step] * (count - 1),
                    "capacity_overflow_per_layer": [
                        0.0
                        if k in (0, count - 1)
                        else max(
                            0.0,
                            minimums[k]
                            - self.ellipse_target_width(
                                equal_ys[k], width, height, self.ellipse_eta
                            ),
                        )
                        for k in range(count)
                    ],
                    "min_guaranteed_gap": guaranteed_gap,
                }
            )
            return equal_ys

        low_delta = 0.0
        high_delta = max(equal_step - gap_min, height)
        if self._vertical_feasible(
            count, height, a, b, max(gap_min, equal_step - high_delta),
            equal_step + high_delta,
        ):
            for _ in range(60):
                mid = (low_delta + high_delta) / 2.0
                if self._vertical_feasible(
                    count,
                    height,
                    a,
                    b,
                    max(gap_min, equal_step - mid),
                    equal_step + mid,
                ):
                    high_delta = mid
                else:
                    low_delta = mid
            gap_lo = max(gap_min, equal_step - high_delta)
            gap_hi = equal_step + high_delta
            ys = self._solve_vertical_rhythm(
                count, height, a, b, gap_lo, gap_hi, equal_step
            )
            if ys is None:
                ys = list(equal_ys)
        else:
            ys = list(equal_ys)
            self.conflicts.append(
                {
                    "type": "height_infeasible",
                    "height": height,
                    "min_required": (count - 1) * gap_min,
                    "min_guaranteed_gap": guaranteed_gap,
                }
            )

        ys = list(ys)
        ys[0] = 0.0
        ys[-1] = height
        gaps = [ys[k + 1] - ys[k] for k in range(count - 1)]
        eq_overflows = [
            0.0
            if k in (0, count - 1)
            else max(
                0.0,
                minimums[k]
                - self.ellipse_target_width(equal_ys[k], width, height, self.ellipse_eta),
            )
            for k in range(count)
        ]
        overflows = [
            0.0
            if k in (0, count - 1)
            else max(
                0.0,
                minimums[k]
                - self.ellipse_target_width(ys[k], width, height, self.ellipse_eta),
            )
            for k in range(count)
        ]
        self.vertical_diagnostics.update(
            {
                "feasible": all(o <= 1e-6 for o in overflows),
                "equal_spacing_feasible": all(o <= 1e-6 for o in eq_overflows),
                "equal_spacing_baseline": list(equal_ys),
                "layer_y": list(ys),
                "layer_gaps": gaps,
                "max_gap_deviation": max(
                    (abs(g - equal_step) for g in gaps), default=0.0
                ),
                "total_gap_deviation": sum(abs(g - equal_step) for g in gaps),
                "min_guaranteed_gap": guaranteed_gap,
                "capacity_overflow_per_layer": overflows,
                "equal_spacing_overflow_per_layer": eq_overflows,
            }
        )
        return ys

    def run(self, h: Hierarchy, origin: vec2) -> vec2:
        self.init_layout_objects(h)
        self.init(h)
        self._sync_label_validation(h)

        self.init_medians(h)
        # print(self.medians)
        self.mark_conflicts(h)
        # print('---------------------', self.nodes)
        for i in range(4):
            self.vertical_align(h, i)  # i 对应枚举中的值
            self.horizontal_compaction(h, i)
        # print('---------------------', self.nodes)
        min_width_layout = 0  # 相当于 min_width_layout = Orient.upper_left
        for i in range(4):
            if (
                self.max[min_width_layout] - self.min[min_width_layout]
                > self.max[i] - self.min[i]
            ):
                min_width_layout = i

        shift = [0.0, 0.0, 0.0, 0.0]
        for i in range(4):
            if self.left(i):
                shift[i] = self.min[min_width_layout] - self.min[i]
                # self.shift[i] = min[min_width_layout] - min[i]
            else:
                shift[i] = self.min[min_width_layout] - self.max[i]
                # self.shift[i] = min[min_width_layout] - max[i]

        radius = self.attr.node_size
        step = 2 * radius + self.attr.layer_dist
        span = max(0.0, (h.size() - 1) * step)
        layer_centers = [radius + k * step for k in range(h.size())]
        self.conflicts = []
        self.layer_y = []
        self.target_widths = []
        self.vertical_diagnostics = {}
        self.horizontal_diagnostics = {}
        self.smoothing_diagnostics = {}
        self.canvas_diagnostics = {}

        canvas = self.canvas_config
        fixed_canvas = canvas is not None and canvas.mode == "fixed"
        effective_aspect = (
            canvas.aspect_ratio
            if canvas is not None and canvas.mode == "aspect"
            else self.target_aspect_ratio
        )

        def _overflow_list(minimums, raw_targets, count):
            return [
                0.0
                if k in (0, count - 1)
                else max(0.0, minimums[k] - raw_targets[k])
                for k in range(count)
            ]

        if fixed_canvas and h.size() > 1:
            span = float(canvas.height)
            width = float(canvas.width)
            demands = self.layer_demand(h)
            minimums = [d["R"] for d in demands]
            count = h.size()
            self.conflicts = []
            if self.use_nonuniform_y:
                ys = self.nonuniform_layer_y(
                    h, width, span, self.min_layer_gap
                )
                self.layer_y = list(ys)
                raw_targets = self.layer_target_widths(
                    self.layer_y, width, span, eta=self.ellipse_eta
                )
                self.vertical_diagnostics["selected_target_width"] = width
                self.vertical_diagnostics["feedback_widened"] = False
                self.vertical_diagnostics["canvas_mode"] = "fixed"
            else:
                equal_step = span / (count - 1)
                self.layer_y = [k * equal_step for k in range(count)]
                raw_targets = self.layer_target_widths(
                    self.layer_y, width, span, eta=self.ellipse_eta
                )
                gaps = [equal_step] * (count - 1)
                overflows = _overflow_list(minimums, raw_targets, count)
                self.vertical_diagnostics = {}
                self.screen_vertical_with_d_k(h, width, span)
                self.vertical_diagnostics.update(
                    {
                        "feasible": all(o <= 1e-6 for o in overflows),
                        "equal_spacing_feasible": all(
                            o <= 1e-6 for o in overflows
                        ),
                        "equal_spacing_baseline": list(self.layer_y),
                        "layer_y": list(self.layer_y),
                        "layer_gaps": gaps,
                        "max_gap_deviation": 0.0,
                        "total_gap_deviation": 0.0,
                        "capacity_overflow_per_layer": overflows,
                        "selected_target_width": width,
                        "feedback_widened": False,
                        "canvas_mode": "fixed",
                    }
                )
            targets = list(raw_targets)
            if targets:
                targets[0] = max(targets[0], demands[0]["R"])
                targets[-1] = max(targets[-1], demands[-1]["R"])
            self.target_widths = targets
            layer_centers = [radius + y for y in self.layer_y]
            self.canvas_diagnostics = {
                "canvas_config": canvas.to_dict(),
                "original_canvas": {"width": width, "height": span},
                "expanded_canvas": {"width": width, "height": span},
                "width_expansion_applied": False,
                "width_expansion_trigger_layer": None,
                "pre_expansion_overflow": _overflow_list(
                    minimums, raw_targets, count
                ),
            }
        elif fixed_canvas and h.size() <= 1:
            span = float(canvas.height)
            width = float(canvas.width)
            self.canvas_diagnostics = {
                "canvas_config": canvas.to_dict(),
                "original_canvas": {"width": width, "height": span},
                "expanded_canvas": {"width": width, "height": span},
                "width_expansion_applied": False,
                "width_expansion_trigger_layer": None,
                "pre_expansion_overflow": [],
            }
        elif effective_aspect is not None and h.size() > 1:
            demands = self.layer_demand(h)
            natural_width = max((demand["R"] for demand in demands), default=2 * radius)
            max_scale = max(1.0, self.max_width_scale or 1.0)
            # 9.7：未指定 preferred_gap 时按目标宽高比自适应扩宽，仅受最大倍率约束；
            # 指定 preferred_gap 时保持 1.5 倍起始，由间距上限自然截断。
            base_scale = 1.5 if self.preferred_gap is not None else max_scale
            base_scale = min(base_scale, max_scale)
            initial_width = min(
                effective_aspect * span, base_scale * natural_width
            )
            upper_width = max(initial_width, max_scale * natural_width)
            if abs(upper_width - initial_width) <= 1e-9:
                candidate_widths = [initial_width]
            else:
                candidate_widths = [initial_width]
                candidate_widths.extend(
                    initial_width + (upper_width - initial_width) * f
                    for f in (0.25, 0.5, 0.75)
                )
                candidate_widths.append(upper_width)

            minimums = [d["R"] for d in demands]
            first_overflow = None
            if self.use_nonuniform_y:
                chosen = None
                for attempt_idx, candidate_width in enumerate(candidate_widths):
                    self.conflicts = []
                    ys = self.nonuniform_layer_y(
                        h, candidate_width, span, self.min_layer_gap
                    )
                    raw_targets = self.layer_target_widths(
                        ys, candidate_width, span, eta=self.ellipse_eta
                    )
                    internal_overflow = [
                        max(0.0, minimums[k] - raw_targets[k])
                        for k in range(1, h.size() - 1)
                    ]
                    if attempt_idx == 0:
                        first_overflow = _overflow_list(
                            minimums, raw_targets, h.size()
                        )
                    feasible = not any(
                        c.get("type")
                        in ("height_infeasible", "capacity_width_infeasible")
                        for c in self.conflicts
                    ) and all(o <= 1e-6 for o in internal_overflow)
                    if feasible:
                        chosen = (candidate_width, ys, raw_targets, attempt_idx)
                        break
                    chosen = (candidate_width, ys, raw_targets, attempt_idx)

                selected_width, self.layer_y, raw_targets, attempt_idx = chosen
                self.vertical_diagnostics["selected_target_width"] = selected_width
                self.vertical_diagnostics["feedback_widened"] = attempt_idx > 0
            else:
                count = h.size()
                equal_step = span / (count - 1)
                self.layer_y = [k * equal_step for k in range(count)]
                raw_targets = self.layer_target_widths(
                    self.layer_y, initial_width, span, eta=self.ellipse_eta
                )
                gaps = [equal_step] * (count - 1)
                overflows = _overflow_list(minimums, raw_targets, count)
                first_overflow = list(overflows)
                selected_width = initial_width
                self.vertical_diagnostics = {}
                self.screen_vertical_with_d_k(
                    h, initial_width, span
                )
                self.vertical_diagnostics.update(
                    {
                        "feasible": all(o <= 1e-6 for o in overflows),
                        "equal_spacing_feasible": all(
                            o <= 1e-6 for o in overflows
                        ),
                        "equal_spacing_baseline": list(self.layer_y),
                        "layer_y": list(self.layer_y),
                        "layer_gaps": gaps,
                        "max_gap_deviation": 0.0,
                        "total_gap_deviation": 0.0,
                        "capacity_overflow_per_layer": overflows,
                        "selected_target_width": initial_width,
                        "feedback_widened": False,
                    }
                )
            # Endpoint layers are fixed at y=0,H by 4.3/A.8; keep them usable.
            targets = list(raw_targets)
            if targets:
                targets[0] = max(targets[0], demands[0]["R"])
                targets[-1] = max(targets[-1], demands[-1]["R"])
            self.target_widths = targets
            layer_centers = [radius + y for y in self.layer_y]
            pre_overflow = first_overflow or [0.0] * h.size()
            expanded = selected_width > initial_width + 1e-6
            trigger_layer = None
            if expanded and any(value > 1e-6 for value in pre_overflow):
                trigger_layer = max(
                    range(len(pre_overflow)),
                    key=lambda k: (pre_overflow[k], -k),
                )
            self.canvas_diagnostics = {
                "canvas_config": (
                    canvas.to_dict()
                    if canvas is not None
                    else CanvasConfig.adaptive().to_dict()
                ),
                "original_canvas": {
                    "width": initial_width,
                    "height": span,
                },
                "expanded_canvas": {
                    "width": selected_width,
                    "height": span,
                },
                "width_expansion_applied": expanded,
                "width_expansion_trigger_layer": trigger_layer,
                "pre_expansion_overflow": list(pre_overflow),
            }

        vals: Sequence[float] = []
        for l, y in enumerate(layer_centers):
            for u in h.layers[l]:
                vals = [
                    self.x_[u][0] + shift[0],
                    self.x_[u][1] + shift[1],
                    self.x_[u][2] + shift[2],
                    self.x_[u][3] + shift[3],
                ]
                vals.sort()
                self.nodes[u].pos = vec2((vals[1] + vals[2]) / 2, y)
        height = layer_centers[-1] + radius if layer_centers else 0.0
        width = self.normalize(h, origin.x)
        if not self.canvas_diagnostics:
            canvas = self.canvas_config
            self.canvas_diagnostics = {
                "canvas_config": (
                    canvas.to_dict()
                    if canvas is not None
                    else CanvasConfig.adaptive().to_dict()
                ),
                "original_canvas": {"width": width, "height": span},
                "expanded_canvas": {"width": width, "height": span},
                "width_expansion_applied": False,
                "width_expansion_trigger_layer": None,
                "pre_expansion_overflow": [],
            }

        # Rank zero is the bottom layer. SVG y coordinates grow downward.
        bottom = origin.y + height
        for u in h.graph().get_all_nodes():
            self.nodes[u].pos.y = origin.y + bottom - self.nodes[u].pos.y
            if self.boxes is not None:
                self.boxes[u].center.y = origin.y + bottom - self.boxes[u].center.y

        cross_edge = self.cross_edge_earn(h)
        # for i in range(len(h.layers)-1):
        #     upper = h.layers[i]
        #     # lower = h.layers[layer]
        #     for i in range(len(upper) - 1):
        #         for u in h.g.out_neighbours(upper[i]):
        #             j = h.get_pos(u)
        #             for s in range(i + 1, len(upper)):
        #                 for v in h.g.out_neighbours(upper[s]):
        #                     t = h.get_pos(v)
        #                     if (s > i and t < j) or (s < i and t > j):
        #                         cross_edge.append(upper[i])
        #                         cross_edge.append(u)
        #                         cross_edge.append(upper[s])
        #                         cross_edge.append(v)
        # print('=====================',
        #       upper[i], u, upper[s], v)
        # print(h.g.out_neighbours(55))
        # print(cross_edge)
        # print(cross_edge[::2])  # 奇数位
        # cross_edge[1::2]  # 偶数位
        # 里面的数字不能超过真实的节点的个数，超过的在奇数位的找它的上一个入节点，直到这个节点是真实的节点
        # 在偶数位的找它的下一个出节点，直到这个这个节点是真实的，并将找到的真实节点替换掉虚拟节点

        # 每四个数据为一组看他们的奇数位是否为源点，如果都为源点，任选前两个或后两个数据组成的边删掉，
        #  如果一个为源点另一个不是，就把为源点的及它相邻的偶数位数据组成的边删掉
        # 若两个都不是源点那任选前两个或后两个数据组成的边删掉 或者是 其组成的边暂且不动

        # print(self.nodes[1].pos)
        # print(vec2(width, y - self.attr.layer_dist))            ####坐标点的总宽度
        # for i in g.get_all_nodes():
        # print(self.nodes[0].pos)
        # print(self.nodes[1].pos)
        # print(self.nodes[2].pos)
        # print(self.nodes[3].pos)

        return vec2(width, height), cross_edge

    def init_layout_objects(self, h: Hierarchy):
        """Create default node and box maps for standalone use."""

        g = h.graph()
        if self.nodes is None:
            self.nodes = vertex_map(g, "positioning_nodes", lambda: NodeAttr())
        if self.boxes is None:
            self.boxes = vertex_map(g, "positioning_boxes", lambda: BoundingBox())

        for u in g.get_all_nodes():
            node = self.nodes[u]
            is_dummy = g.is_dummy_node(u)
            if node.u < 0:
                node.u = u
            if node.size <= 0 and not is_dummy:
                node.size = self.attr.node_size

            box = self.boxes[u]
            if box.size.x <= 0 and not is_dummy:
                box.size.x = 2 * node.size
            if box.size.y <= 0 and not is_dummy:
                box.size.y = 2 * node.size
            if not is_dummy and box.center.x == 0 and box.center.y == 0:
                box.center.x = node.size
                box.center.y = node.size

    @staticmethod
    def _segment_node_penetration(a: vec2, b: vec2, centers, radius: float) -> float:
        dx, dy = b.x - a.x, b.y - a.y
        length2 = dx * dx + dy * dy
        score = 0.0
        for c in centers:
            if length2 == 0:
                d = math.hypot(c.x - a.x, c.y - a.y)
            else:
                t = max(0.0, min(1.0, ((c.x - a.x) * dx + (c.y - a.y) * dy) / length2))
                d = math.hypot(c.x - (a.x + t * dx), c.y - (a.y + t * dy))
            if d < radius:
                score += radius - d
        return score

    def spacing_cap(self) -> Optional[float]:
        caps = [
            value
            for value in (self.preferred_gap, self.max_gap)
            if value is not None
        ]
        return min(caps) if caps else None

    def effective_layer_width(self, demand: dict, a_k: float) -> float:
        """Cap the usable width when preferred/max gap is reached (9.7)."""

        ordered = demand["objects"]
        if len(ordered) <= 1:
            return min(a_k, demand["R"])
        cap = self.spacing_cap()
        if cap is None:
            # A_k is an upper bound, not a fill target: keep natural whitespace.
            return min(a_k, demand["R"])
        target_gap = max(demand["g_min"], cap)
        required = (
            demand["b_left"]
            + demand["b_right"]
            + sum(demand["q"])
            + target_gap * (len(ordered) - 1)
        )
        return min(a_k, required)

    def _record_horizontal_diagnostics(
        self,
        h: Hierarchy,
        demands: Sequence[dict],
        target_widths: Sequence[float],
        center: float,
        conflicts: Sequence[dict],
    ) -> None:
        """9.9/8.9: per-layer target, required, occupied width and gaps."""

        current = self.layer_demand(h)
        q_by_node = {
            u: q
            for demand in current
            for u, q in zip(demand["objects"], demand["q"])
        }
        targets = []
        required = []
        occupied_widths = []
        utilization = []
        gap_values = []
        gap_minimums = []
        overflows = []
        left_deviation = []
        right_deviation = []
        deficit_total = 0.0
        gap_total = 0
        preferred_deviation = 0.0
        layer_count = len(current)
        endpoint_indices = {0, layer_count - 1} if layer_count else set()
        endpoint_layers = []
        for idx, (demand, layer) in enumerate(zip(current, h.layers)):
            ordered = demand["objects"]
            qs = [q_by_node[u] for u in ordered]
            a_k = float(target_widths[idx])
            is_endpoint = idx in endpoint_indices
            effective_a = max(a_k, demand["R"]) if is_endpoint else a_k
            if is_endpoint:
                endpoint_layers.append(
                    {
                        "layer_index": idx,
                        "mode": "endpoint_protection",
                        "required_width": demand["R"],
                        "target_width": a_k,
                        "protected_width": effective_a,
                        "protected": True,
                    }
                )
            targets.append(a_k)
            required.append(demand["R"])
            overflows.append(
                0.0 if is_endpoint else max(0.0, demand["R"] - a_k)
            )
            xs = [self.nodes[u].pos.x for u in ordered]
            if xs:
                left = min(x - q / 2 for x, q in zip(xs, qs))
                right = max(x + q / 2 for x, q in zip(xs, qs))
                occupied = right - left
                target_left = center - effective_a / 2 + demand["b_left"]
                target_right = center + effective_a / 2 - demand["b_right"]
                left_deviation.append(left - target_left)
                right_deviation.append(right - target_right)
            else:
                occupied = 0.0
                left_deviation.append(0.0)
                right_deviation.append(0.0)
            occupied_widths.append(occupied)
            utilization.append(occupied / effective_a if effective_a > 0 else 0.0)
            gaps = [
                xs[i + 1] - xs[i] - (qs[i] + qs[i + 1]) / 2
                for i in range(len(xs) - 1)
            ]
            gap_values.append(gaps)
            gap_minimums.append([demand["g_min"]] * len(gaps))
            for gap in gaps:
                gap_total += 1
                if gap < demand["g_min"] - 1e-6:
                    deficit_total += demand["g_min"] - gap
                if self.preferred_gap is not None:
                    preferred_deviation += abs(gap - self.preferred_gap)
        overflowed = any(o > 1e-6 for o in overflows)
        self.horizontal_diagnostics = {
            "layer_target_widths": targets,
            "layer_required_widths": required,
            "layer_occupied_widths": occupied_widths,
            "layer_utilization": utilization,
            "layer_gap_values": gap_values,
            "layer_gap_minimums": gap_minimums,
            "layer_overflow_values": overflows,
            "layer_left_boundary_deviation": left_deviation,
            "layer_right_boundary_deviation": right_deviation,
            "min_gap_deficit_rate": deficit_total / max(1, gap_total),
            "preferred_gap_deviation": preferred_deviation,
            "horizontal_adjustment_status": (
                "overflow" if overflowed else "feasible"
            ),
            "horizontal_adjustment_status_code": (
                "HORIZONTAL_OVERFLOW" if overflowed else None
            ),
            "horizontal_overflow_diagnostics": list(
                getattr(self, "horizontal_overflow_diagnostics", [])
            ),
            "endpoint_capacity_mode": "endpoint_protection",
            "endpoint_capacity": {
                "mode": "endpoint_protection",
                "layers": endpoint_layers,
                "feasible": all(
                    layer["protected_width"]
                    >= layer["required_width"] - 1e-9
                    for layer in endpoint_layers
                ),
            },
            "horizontal_adjustment_applied": True,
            "conflict_count": len(conflicts),
            "smoothing_status": (self.smoothing_diagnostics or {}).get(
                "smoothing_status", "skipped"
            ),
            "smoothing_iterations": (self.smoothing_diagnostics or {}).get(
                "smoothing_iterations", 0
            ),
            "max_curvature_before": (self.smoothing_diagnostics or {}).get(
                "max_curvature_before", 0.0
            ),
            "max_curvature_after": (self.smoothing_diagnostics or {}).get(
                "max_curvature_after", 0.0
            ),
            "max_target_deviation": (self.smoothing_diagnostics or {}).get(
                "max_target_deviation", 0.0
            ),
            "smoothing_fallback_reason": (
                self.smoothing_diagnostics or {}
            ).get("smoothing_fallback_reason"),
            "smoothing_original_canvas": (self.smoothing_diagnostics or {}).get(
                "original_canvas"
            ),
            "smoothing_expanded_canvas": (self.smoothing_diagnostics or {}).get(
                "expanded_canvas"
            ),
            "smoothing_diagnostics": dict(self.smoothing_diagnostics or {}),
        }

    def lexicographic_optimize(
        self,
        h: Hierarchy,
        demands: Sequence[dict],
        target_widths: Sequence[float],
        center: float,
    ) -> None:
        """9.7: hard-constrained horizontal projection without reordering."""

        g = h.graph()
        radius = self.attr.node_size
        min_gap = self.attr.node_dist
        real_nodes = {u for u in g.get_all_nodes() if not g.is_dummy_node(u)}
        q_by_node = {
            u: q
            for demand in demands
            for u, q in zip(demand["objects"], demand["q"])
        }
        effective_widths = [
            self.effective_layer_width(demand, float(target))
            for demand, target in zip(demands, target_widths)
        ]
        self.boundary_analysis_diagnostics = boundary_path_analysis(g)
        chain_data = build_chain_data(h)

        def chain_targets_now():
            return compute_chain_targets(
                h,
                self.nodes,
                center,
                chain_data=chain_data,
                boundary_analysis=self.boundary_analysis_diagnostics,
            )

        def project_layer(layer_idx: int, targets: dict):
            layer = h.layers[layer_idx]
            if not layer:
                return
            demand = demands[layer_idx]
            qs = [q_by_node[u] for u in layer]
            offsets = [0.0] * len(layer)
            for i in range(1, len(layer)):
                offsets[i] = (
                    offsets[i - 1]
                    + demand["g_min"]
                    + (qs[i - 1] + qs[i]) / 2
                )
            a_k = float(effective_widths[layer_idx])
            lo = (
                center
                - a_k / 2
                + demand["b_left"]
                + qs[0] / 2
            )
            hi = (
                center
                + a_k / 2
                - demand["b_right"]
                - qs[-1] / 2
                - offsets[-1]
            )
            if hi < lo - 1e-9:
                # A_k < R_k: keep centered minimum spacing, report conflict upstream.
                occupied = (
                    demand["b_left"]
                    + demand["b_right"]
                    + sum(qs)
                    + demand["g_min"] * (len(qs) - 1)
                )
                cursor = center - occupied / 2 + demand["b_left"]
                for u, q in zip(layer, qs):
                    self.nodes[u].pos.x = cursor + q / 2
                    cursor += q + demand["g_min"]
                return

            ys = []
            weights = []
            for u, offset in zip(layer, offsets):
                target = targets.get(u, self.nodes[u].pos.x)
                y = target - offset
                ys.append(min(hi, max(lo, y)))
                weights.append(4.0 if u in real_nodes else 1.0)
            blocks = []
            for y, w in zip(ys, weights):
                blocks.append([y * w, w, 1])
                while len(blocks) >= 2 and (
                    blocks[-2][0] / blocks[-2][1]
                    > blocks[-1][0] / blocks[-1][1]
                ):
                    right = blocks.pop()
                    left = blocks.pop()
                    blocks.append(
                        [
                            left[0] + right[0],
                            left[1] + right[1],
                            left[2] + right[2],
                        ]
                    )
            idx = 0
            for weighted_sum, weight, count in blocks:
                z = weighted_sum / weight
                for _ in range(count):
                    self.nodes[layer[idx]].pos.x = z + offsets[idx]
                    idx += 1

        def project_all():
            targets_info = chain_targets_now()
            self.chain_target_diagnostics = targets_info
            targets = targets_info["targets"]
            for layer_idx in range(h.size()):
                project_layer(layer_idx, targets)

        def score():
            """9.7 lexicographic tuple (hard, gap, ellipse, edges, boundary, pref)."""

            penetration = 0.0
            detour = 0.0
            curvature = 0.0
            pos = {u: self.nodes[u].pos for u in g.get_all_nodes()}
            targets_info = chain_targets_now()
            for data, info in zip(chain_data, targets_info["chains"]):
                chain = data["chain"]
                start, end = chain[0], chain[-1]
                u_x = pos[start].x
                v_x = pos[end].x
                bulge = info["bulge"]
                kind = info["kind"]
                for segment in data["segments"]:
                    penetration += self._segment_node_penetration(
                        pos[segment["a"]],
                        pos[segment["b"]],
                        [pos[r] for r in segment["centers"]],
                        radius,
                    )
                dummies = chain[1:-1]
                xs = [u_x] + [pos[d].x for d in dummies] + [v_x]
                for dummy in dummies:
                    t = data["t_values"][dummy]
                    if kind == "boundary_arc":
                        expected = arc_x(u_x, v_x, t, bulge)
                    else:
                        expected = linear_x(u_x, v_x, t)
                    detour += abs(pos[dummy].x - expected)
                for i in range(1, len(xs) - 1):
                    curvature += abs(xs[i + 1] - 2 * xs[i] + xs[i - 1])
            crossings = count_hierarchy_crossings(h)

            gap_deficit = 0.0
            fill_error = 0.0
            boundary_continuity = 0.0
            preferred_deviation = 0.0
            previous_extents = None
            for layer_idx, layer in enumerate(h.layers):
                if not layer:
                    previous_extents = None
                    continue
                qs = [q_by_node[u] for u in layer]
                xs = [pos[u].x for u in layer]
                gaps = [
                    xs[i + 1] - xs[i] - (qs[i] + qs[i + 1]) / 2
                    for i in range(len(xs) - 1)
                ]
                for gap in gaps:
                    gap_deficit += max(0.0, min_gap - gap)
                    if self.preferred_gap is not None:
                        preferred_deviation += abs(gap - self.preferred_gap)
                left = min(x - q / 2 for x, q in zip(xs, qs))
                right = max(x + q / 2 for x, q in zip(xs, qs))
                target_inner = max(
                    0.0,
                    effective_widths[layer_idx]
                    - demands[layer_idx]["b_left"]
                    - demands[layer_idx]["b_right"],
                )
                fill_error += abs(target_inner - (right - left))
                extents = (left, right)
                if previous_extents is not None:
                    boundary_continuity += abs(
                        extents[0] - previous_extents[0]
                    ) + abs(extents[1] - previous_extents[1])
                previous_extents = extents

            return (
                round(penetration, 4),
                round(gap_deficit, 4),
                round(fill_error, 1),
                int(crossings),
                round(detour + 2.0 * curvature, 2),
                round(boundary_continuity, 2),
                round(preferred_deviation, 2),
            )

        for _ in range(4):
            project_all()

        for demand, layer in zip(demands, h.layers):
            demand["objects"] = list(layer)
            demand["q"] = [q_by_node[u] for u in layer]
        h.update_all_nodes_pos()

    def _smoothing_usable_widths(
        self,
        demands: Sequence[dict],
        target_widths: Sequence[float],
    ) -> list[float]:
        layer_count = len(target_widths)
        usable_widths = []
        for idx, (demand, target) in enumerate(
            zip(demands, target_widths)
        ):
            a_k = float(target)
            if idx in (0, layer_count - 1):
                usable_widths.append(max(a_k, demand["R"]))
            elif self.spacing_cap() is not None:
                usable_widths.append(self.effective_layer_width(demand, a_k))
            else:
                # A_k is the usable space bound, not a fill target.
                usable_widths.append(a_k)
        return usable_widths

    def apply_restricted_smoothing(
        self,
        h: Hierarchy,
        demands: Sequence[dict],
        target_widths: Sequence[float],
        center: float,
    ):
        """9.7.1: smooth virtual-node x coordinates after horizontal optimization."""

        if not self.enable_smoothing:
            original_canvas = (
                self.canvas_diagnostics.get("original_canvas")
                or self.canvas_diagnostics.get("expanded_canvas")
            )
            expanded_canvas = self.canvas_diagnostics.get("expanded_canvas")
            self.smoothing_diagnostics = {
                "smoothing_status": "skipped",
                "smoothing_iterations": 0,
                "max_curvature_before": 0.0,
                "max_curvature_after": 0.0,
                "max_target_deviation": 0.0,
                "smoothing_fallback_reason": None,
                "original_canvas": dict(original_canvas or {}),
                "expanded_canvas": dict(expanded_canvas or {}),
                "width_expansion_applied": False,
                "expansion_factor": 1.0,
                "expanded_layer_widths": [
                    float(value) for value in target_widths
                ],
                "edges": [],
            }
            return self.smoothing_diagnostics

        usable_widths = self._smoothing_usable_widths(
            demands, target_widths
        )
        optimizer = RestrictedSmoothingOptimizer(self.smoothing_config)
        fixed_canvas = (
            self.canvas_config is not None
            and self.canvas_config.mode == "fixed"
        )
        diagnostics = optimizer.smooth(
            h,
            self.nodes,
            demands,
            target_widths,
            center,
            boundary_analysis=getattr(
                self, "boundary_analysis_diagnostics", None
            ),
            fixed_canvas=fixed_canvas,
            original_canvas=self.canvas_diagnostics.get("original_canvas"),
            current_canvas=self.canvas_diagnostics.get("expanded_canvas"),
            max_width_scale=self.max_width_scale,
            layer_widths=usable_widths,
        )
        self.smoothing_diagnostics = diagnostics
        if self._smoothing_contexts:
            self._smoothing_contexts[-1]["diagnostics"] = diagnostics
        expansion_factor = float(
            diagnostics.get("expansion_factor", 1.0) or 1.0
        )
        if (
            expansion_factor > 1.0 + 1e-9
            and self._smoothing_contexts
        ):
            context = self._smoothing_contexts[-1]
            context["target_widths"] = [
                float(value) * expansion_factor
                for value in context["target_widths"]
            ]
        if diagnostics.get("width_expansion_applied"):
            self.canvas_diagnostics = dict(self.canvas_diagnostics or {})
            self.canvas_diagnostics["original_canvas"] = diagnostics[
                "original_canvas"
            ]
            self.canvas_diagnostics["expanded_canvas"] = diagnostics[
                "expanded_canvas"
            ]
            self.canvas_diagnostics["width_expansion_applied"] = True
            if self.canvas_diagnostics.get("width_expansion_trigger_layer") is None:
                self.canvas_diagnostics["width_expansion_trigger_layer"] = (
                    diagnostics.get("width_expansion_trigger_layer")
                )
        return diagnostics

    def resmooth_after_width_scaling(
        self,
        minimum: float,
        factor: float,
        node_size: float,
        paths=None,
        original_canvas=None,
        current_canvas=None,
    ):
        """Reapply 9.7.1 smoothing after post-layout horizontal scaling."""

        contexts = getattr(self, "_smoothing_contexts", None) or []
        if (
            not contexts
            or not self.enable_smoothing
            or factor <= 1.0 + 1e-9
        ):
            return None
        last_diagnostics = None
        for context in contexts:
            h = context["h"]
            demands = context["demands"]
            center = (float(context["center"]) - float(minimum)) * float(
                factor
            ) + float(node_size)
            target_widths = [
                float(value) * float(factor)
                for value in context["target_widths"]
            ]
            usable_widths = self._smoothing_usable_widths(
                demands, target_widths
            )
            optimizer = RestrictedSmoothingOptimizer(self.smoothing_config)
            diagnostics = optimizer.smooth(
                h,
                self.nodes,
                demands,
                target_widths,
                center,
                boundary_analysis=getattr(
                    self, "boundary_analysis_diagnostics", None
                ),
                fixed_canvas=True,
                original_canvas=(
                    original_canvas
                    if original_canvas is not None
                    else self.canvas_diagnostics.get("original_canvas")
                ),
                current_canvas=(
                    current_canvas
                    if current_canvas is not None
                    else self.canvas_diagnostics.get("expanded_canvas")
                ),
                max_width_scale=self.max_width_scale,
                layer_widths=usable_widths,
            )
            self.smoothing_diagnostics = diagnostics
            context["diagnostics"] = diagnostics
            last_diagnostics = diagnostics
            if paths:
                chain_data = build_chain_data(h)
                g = h.graph()
                pair_to_dummies = {}
                for data in chain_data:
                    dummies = [
                        u for u in data["chain"] if g.is_dummy_node(u)
                    ]
                    if dummies:
                        pair_to_dummies[
                            (data["start"], data["end"])
                        ] = dummies
                for path in paths:
                    dummies = pair_to_dummies.get((path.u, path.v))
                    if dummies is None:
                        dummies = pair_to_dummies.get((path.v, path.u))
                        if dummies is not None:
                            dummies = list(reversed(dummies))
                    if not dummies:
                        continue
                    points = path.points
                    if len(points) == len(dummies) + 2:
                        for idx, dummy in enumerate(dummies, start=1):
                            points[idx].x = self.nodes[dummy].pos.x
                    else:
                        y_to_dummy = {
                            round(self.nodes[dummy].pos.y, 6): dummy
                            for dummy in dummies
                        }
                        for idx in range(1, len(points) - 1):
                            dummy = y_to_dummy.get(
                                round(points[idx].y, 6)
                            )
                            if dummy is not None:
                                points[idx].x = self.nodes[dummy].pos.x
        if last_diagnostics is not None and self.horizontal_diagnostics:
            diagnostics = last_diagnostics
            self.horizontal_diagnostics.update(
                {
                    "smoothing_status": diagnostics.get(
                        "smoothing_status", "skipped"
                    ),
                    "smoothing_iterations": diagnostics.get(
                        "smoothing_iterations", 0
                    ),
                    "max_curvature_before": diagnostics.get(
                        "max_curvature_before", 0.0
                    ),
                    "max_curvature_after": diagnostics.get(
                        "max_curvature_after", 0.0
                    ),
                    "max_target_deviation": diagnostics.get(
                        "max_target_deviation", 0.0
                    ),
                    "smoothing_fallback_reason": diagnostics.get(
                        "smoothing_fallback_reason"
                    ),
                    "smoothing_original_canvas": diagnostics.get(
                        "original_canvas"
                    ),
                    "smoothing_expanded_canvas": diagnostics.get(
                        "expanded_canvas"
                    ),
                    "smoothing_diagnostics": dict(diagnostics),
                }
            )
        return last_diagnostics

    def apply_target_layer_widths(
        self,
        h: Hierarchy,
        target_widths: Sequence[float],
        center: float,
        origin_x: float = 0.0,
    ) -> float:
        """9.4-9.5: allocate S_k across all objects inside A_k, then optimize ports."""

        g = h.graph()
        demands = self.layer_demand(h)
        target_widths = [float(value) for value in target_widths]
        self._smoothing_contexts.append(
            {
                "h": h,
                "demands": demands,
                "target_widths": list(target_widths),
                "center": float(center),
            }
        )
        optimizer = TargetEllipseSpacingOptimizer(
            SpacingConfig(
                min_gap=self.attr.node_dist,
                preferred_gap=self.preferred_gap,
                max_gap=self.max_gap,
            ),
            canvas_config=self.canvas_config,
        )
        layer_conflicts = []
        self.horizontal_overflow_diagnostics = []
        layer_count = len(h.layers)
        for idx, (layer, target) in enumerate(zip(h.layers, target_widths)):
            demand = demands[idx]
            ordered = demand["objects"]
            qs = demand["q"]
            if not ordered:
                continue
            a_k = float(target)
            is_endpoint = idx in (0, layer_count - 1)
            min_gaps = [demand["g_min"]] * max(0, len(qs) - 1)
            result = optimizer.allocate_layer(
                layer_index=idx,
                target_width=a_k,
                object_widths=qs,
                min_gaps=min_gaps,
                left_margin=demand["b_left"],
                right_margin=demand["b_right"],
                center_x=center,
                objects=ordered,
                is_endpoint=is_endpoint,
            )
            for u, x in zip(ordered, result["positions"]):
                self.nodes[u].pos.x = x
            diagnostic = result["overflow_diagnostic"]
            if diagnostic is not None:
                conflict = {
                    "type": "horizontal_capacity",
                    "category": "horizontal_capacity",
                    "code": "HORIZONTAL_OVERFLOW",
                    "diagnostic": "HORIZONTAL_OVERFLOW",
                    "status": "HORIZONTAL_OVERFLOW",
                    "layer": idx,
                    "layer_index": idx,
                    "A_k": a_k,
                    "R_k": demand["R"],
                    "target_width": a_k,
                    "required_width": demand["R"],
                    "overflow": result["overflow"],
                    "object_widths": list(qs),
                    "minimum_gaps": list(min_gaps),
                }
                self.conflicts.append(conflict)
                layer_conflicts.append(conflict)
                self.horizontal_overflow_diagnostics.append(
                    {
                        **diagnostic,
                        "layer": idx,
                        "A_k": a_k,
                        "R_k": demand["R"],
                    }
                )

        if self.optimize_horizontal:
            self.lexicographic_optimize(h, demands, target_widths, center)
            self.apply_restricted_smoothing(
                h, demands, target_widths, center
            )
        self._record_horizontal_diagnostics(
            h, demands, target_widths, center, layer_conflicts
        )

        lefts = [
            self.nodes[u].pos.x - self.boxes[u].center.x
            for u in g.get_all_nodes()
        ]
        shift = origin_x - min(lefts, default=origin_x)
        if shift:
            self._smoothing_contexts[-1]["center"] += shift
            for u in g.get_all_nodes():
                self.nodes[u].pos.x += shift

        bounds = []
        for u in g.get_all_nodes():
            box = self.boxes[u]
            left = self.nodes[u].pos.x - box.center.x
            bounds.append((left, left + box.size.x))
        return max((right for _, right in bounds), default=origin_x) - min(
            (left for left, _ in bounds), default=origin_x
        )

    def scale_x(self, h: Hierarchy, factor: float, center: float) -> float:
        """Scale all x coordinates around a component center."""

        for u in h.graph().get_all_nodes():
            self.nodes[u].pos.x = center + (self.nodes[u].pos.x - center) * factor
        bounds = []
        for u in h.graph().get_all_nodes():
            box = self.boxes[u]
            left = self.nodes[u].pos.x - box.center.x
            bounds.append((left, left + box.size.x))
        return max((right for _, right in bounds), default=center) - min(
            (left for left, _ in bounds), default=center
        )

    def cross_edge_earn(self, h: Hierarchy):
        cross_edge = []
        for i in range(len(h.layers) - 1):
            upper = h.layers[i]
            # lower = h.layers[layer]
            for i in range(len(upper) - 1):
                for u in h.g.out_neighbours(upper[i]):
                    j = h.get_pos(u)
                    for s in range(i + 1, len(upper)):
                        for v in h.g.out_neighbours(upper[s]):
                            t = h.get_pos(v)
                            if (s > i and t < j) or (s < i and t > j):
                                cross_edge.append(upper[i])
                                cross_edge.append(u)
                                cross_edge.append(upper[s])
                                cross_edge.append(v)
                                # print('=========================',
                                #       upper[i], u, upper[s], v)
        # print("存在虚拟节点时的交叉边", cross_edge)
        # ---------------------------------------------------------
        real_nodes = {
            u for u in h.g.get_all_nodes() if not h.g.is_dummy_node(u)
        }
        for i in range(len(cross_edge)):

            if cross_edge[i] not in real_nodes:  # 如果节点是虚拟的

                if i % 2 == 0:
                    j = h.g.in_neighbours(cross_edge[i])

                    while j and j[0] not in real_nodes:
                        j = h.g.in_neighbours(j[0])
                    if j:
                        cross_edge[i] = j[0]  # 找到上一个真实节点并替换掉虚拟节点
                else:
                    j = h.g.out_neighbours(cross_edge[i])
                    while j and j[0] not in real_nodes:
                        j = h.g.out_neighbours(j[0])
                    if j:
                        cross_edge[i] = j[0]  # 找到下一个真实节点并替换掉虚拟节点

        return cross_edge

    def horizontal_compaction(self, h: Hierarchy, dir: int):
        g = h.graph()
        # TODO
        # sink = self.sink[dir]
        # root = self.root[dir]
        # shift = self.shift[dir]
        # x_ = self.x_[dir]
        # TODO
        for u in g.get_all_nodes():
            # print(u, self.root[u])
            if self.root[u][dir] == u:
                self.place_block(h, u, dir)
        for i in self.idx_range(h.size(), self.up(dir)):
            layer = h.layers[i]
            for u in layer:
                self.x_[u][dir] = (
                    self.x_[self.root[u][dir]][dir]
                    + self.shift[self.sink[self.root[u][dir]][dir]][dir]
                )

                if self.x_[u][dir] > self.max[dir]:
                    self.max[dir] = self.x_[u][dir]
                if self.x_[u][dir] < self.min[dir]:
                    self.min[dir] = self.x_[u][dir]

    def normalize(self, h: Hierarchy, start: float) -> float:
        minimum = 1000000
        maximum = -1000000
        g = h.graph()
        for u in g.get_all_nodes():
            if (
                self.nodes[u].pos.x + self.boxes[u].size.x - self.boxes[u].center.x
                > maximum
            ):
                maximum = (
                    self.nodes[u].pos.x + self.boxes[u].size.x - self.boxes[u].center.x
                )

            if self.nodes[u].pos.x - self.boxes[u].center.x < minimum:
                minimum = self.nodes[u].pos.x - self.boxes[u].center.x

        for u in g.get_all_nodes():
            self.nodes[u].pos.x = start + self.nodes[u].pos.x - minimum

        return maximum - minimum

    def init_medians(self, h: Hierarchy):
        g = h.graph()
        neighbours: Sequence[int] = []
        for u in g.get_all_nodes():
            # TODO
            neighbours.extend(g.out_neighbours(u))

            left, right = self.median(h, u, neighbours)

            self.medians[u][Orient.lower_left] = left
            self.medians[u][Orient.lower_right] = right

            neighbours.clear()

            neighbours.extend(g.in_neighbours(u))
            left, right = self.median(h, u, neighbours)
            self.medians[u][Orient.upper_left] = left
            self.medians[u][Orient.upper_right] = right
            neighbours.clear()

    # -> Tuple[vertex_t, vertex_t]:
    def median(self, h: Hierarchy, u: vertex_t, neigh: Sequence[vertex_t]):
        count: int = len(neigh)
        # print(count)  # 长度从一开始，但标签从零开始
        # TODO
        # m: int = math.floor(count / 2)  # 向下取整
        m = count // 2
        if count == 0:
            return u, u
        nth_element(neigh, m, first=0, last=count, key=lambda v: h.get_pos(v))
        right = neigh[m]
        if count % 2 == 1:
            return right, right
        nth_element(neigh, m - 1, first=0, last=count, key=lambda v: h.get_pos(v))

        return neigh[m - 1], right

    def is_inner(self, h: Hierarchy, u: vertex_t) -> bool:
        g = h.graph()
        if g.out_degree(u) != 1 or not g.is_dummy_node(u):
            return False
        out_neighbours = g.out_neighbours(u)
        if out_neighbours:
            first_out_neighbour = out_neighbours[0]
            return g.is_dummy_node(first_out_neighbour)
        return False

    def inner_pos(self, h: Hierarchy, u: vertex_t) -> int:
        g = h.graph()

        out_neighbours = g.out_neighbours(u)
        if out_neighbours:
            first_out_neighbour = out_neighbours[0]
        return h.get_pos(first_out_neighbour)

    def mark_conflicts(self, h: Hierarchy):
        g = h.graph()
        if h.size() < 4:
            return
        for i in range(1, h.size() - 2):
            last_pos: int = 0
            p: int = 0
            for j in range(len(h.layers[i])):
                lay = h.layers[i]
                u = lay[j]
                if j == len(h.layers[i]) - 1 or self.is_inner(h, u):
                    curr_pos = len(h.layers[i + 1])
                    if self.is_inner(h, u):
                        curr_pos = self.inner_pos(h, u)
                    while p <= j:
                        pth = h.layers[i][p]
                        for v in g.out_neighbours(pth):
                            if h.get_pos(v) < last_pos or h.get_pos(v) > curr_pos:
                                self.conflicting.insert(pth, v)
                        p += 1
                    last_pos = curr_pos

    def vertical_align(self, h: Hierarchy, dir: int):  # 直接传枚举的值
        # TODO align = this->align[dir]
        g = h.graph()

        # align = g.get_node_attr()[dir]
        # align = self.align[dir]
        # root = self.root[dir]

        for l in self.idx_range(h.size(), not self.up(dir)):
            layer = h.layers[l]
            m_pos: int = 0 if self.left(dir) else g.node_count()
            d: int = 1 if self.left(dir) else -1

            for k in self.idx_range(len(layer), not self.left(dir)):
                u: vertex_t = layer[k]

                # for m in [g.get_node_array_attr(u,"medians", dir), self.medians[self.invert_horizontal(dir)][u]]:
                for m in [
                    self.medians[u][dir],
                    self.medians[u][self.invert_horizontal(dir)],
                ]:

                    if (
                        m != u
                        and self.align[u][dir] == u
                        and not self.is_conflicting(u, m, dir)
                        and d * h.get_pos(m) >= d * m_pos
                    ):
                        self.align[m][dir] = u
                        self.root[u][dir] = self.root[m][dir]
                        self.align[u][dir] = self.root[m][dir]

                        m_pos = h.get_pos(m) + d

    def place_block(self, h: Hierarchy, u: vertex_t, type: int):
        if self.x_[u][type] is not None:
            return

        self.x_[u][type] = 0
        d = 1
        if self.left(type):
            d = -1
        w: vertex_t = u
        # TODO
        while True:
            if not self.is_last_idx(
                h.get_pos(w), len(h.get_layer(w)), not self.left(type)
            ):
                v: vertex_t = h.get_layer(w)[h.get_pos(w) + d]
                rv: vertex_t = self.root[v][type]
                # TODO
                self.place_block(h, rv, type)
                if self.sink[u][type] == u:
                    self.sink[u][type] = self.sink[rv][type]
                if self.sink[u][type] != self.sink[rv][type]:
                    new_shift: float = (
                        self.shift[self.sink[rv][type]][type]
                        + self.x_[rv][type]
                        - self.x_[u][type]
                        - d
                        * (
                            self.node_dist(v, w)
                            if self.left(type)
                            else self.node_dist(w, v)
                        )
                    )
                    # new_shift: float = shift[sink[rv]] + x[rv] - x[u] - d * (self.node_dist(v, w) if self.left(type) else self.node_dist(w, v))
                    self.shift[self.sink[u][type]][type] = (
                        max(self.shift[self.sink[u][type]][type], new_shift)
                        if not self.left(type)
                        else min(self.shift[self.sink[u][type]][type], new_shift)
                    )
                else:
                    new_x: float = self.x_[rv][type] - d * (
                        self.node_dist(v, w)
                        if self.left(type)
                        else self.node_dist(w, v)
                    )
                    self.x_[u][type] = (
                        min(self.x_[u][type], new_x)
                        if not self.left(type)
                        else max(self.x_[u][type], new_x)
                    )

            w = self.align[w][type]
            # print(w)
            if w == u:
                break

    def left(self, dir: int) -> bool:
        return dir == Orient.upper_left or dir == Orient.lower_left

    def up(self, dir: int) -> bool:
        return dir == Orient.upper_left or dir == Orient.upper_right

    def is_conflicting(self, u: vertex_t, med: vertex_t, dir: int) -> bool:
        return (self.up(dir) and self.conflicting.contains(med, u)) or (
            not self.up(dir) and self.conflicting.contains(u, med)
        )

    def node_dist(self, u: vertex_t, v: vertex_t) -> float:
        return (
            self.boxes[u].size.x
            - self.boxes[u].center.x
            + self.boxes[v].center.x
            + self.attr.node_dist
        )
        # return self.boxes[u].size.x - self.boxes[u].center.x + self.boxes[v].center.x + self.attr.node_dist

    def idx_range(self, size: int, desc: bool) -> range:
        if desc:
            return range(size - 1, -1, -1)
        else:
            return range(0, size, 1)

    # Is i one of the endpoints of the interval <0, size - 1>
    def is_last_idx(self, i: int, size: int, desc: bool) -> bool:
        if desc:
            return i == size - 1
        else:
            return i == 0

    def invert_horizontal(self, dir: int) -> int:
        if dir == Orient.upper_left:
            return Orient.upper_right
        elif dir == Orient.upper_right:
            return Orient.upper_left
        elif dir == Orient.lower_left:
            return Orient.lower_right
        elif dir == Orient.lower_right:
            return Orient.lower_left
        else:
            assert False
            return Orient.upper_left
