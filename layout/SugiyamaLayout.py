# coding: utf-8

from dataclasses import replace
import math
import time

from graph import (
    Graph,
    EdgeAttr,
    NodeAttr,
    GraphAttr,
    vertex_map,
    split_graph,
    Subgraph,
    Hierarchy,
    LongEdge,
)
from router.SimpleEdgeRouter import SimpleEdgeRouter
from vec2 import vec2
from cycle import CycleRemoval, DfsCycleRemoval, RevEdges
from layering import Layering, LpmLayering, NetworkSimpleLayering
from crossing import (
    BarycentricHeuristic,
    PathAwareOrdering,
    CrossingReduction,
    count_hierarchy_crossings,
)
from positioning import (
    FastAndSimplePositioning,
    Positioning,
    BoundingBox,
    label_validation_summary,
    measure_graph_labels,
)
from router import SimpleEdgeRouter, EdgeRouter
from positioning.TurnConstrained import align_terminal_order, arrange_contour, has_extra_turns, polyline_quality, position_chains
from layering import calculate_metrics
from .Route1Config import (
    Route1Config,
    ROUTE1_MODE_CYCLE_REMOVED,
    ROUTE1_MODE_STRICT,
)
from .Route1Cycle import Route1CycleError, diagnose_cycles
from .Route1Scoring import objective_submetrics as compute_objective_submetrics
from .Route1Validation import validate_route1_layout
from typing import Optional, Sequence, Union


# Sugiyama布局算法
class SugiyamaLayout:
    g: Graph
    attrs: GraphAttr
    boxes: vertex_map[BoundingBox]
    original_vertex_count: int
    nodes: vertex_map[NodeAttr]
    paths: Sequence[EdgeAttr]
    size: vec2
    cycle_module: Optional[CycleRemoval]
    layering_module: Optional[Layering]
    crossing_module: Optional[CrossingReduction]
    positioning_module: Optional[Positioning]
    routing_module: Optional[EdgeRouter]

    def __init__(
        self,
        g: Graph,
        attrs: GraphAttr = None,
        route1_config: Optional[Route1Config] = None,
    ):
        self.g = g
        self.original_vertex_count = self.g.node_count()
        self.boxes = vertex_map(self.g, "boxes", lambda: BoundingBox())
        self.nodes = vertex_map(self.g, "nodes", lambda: NodeAttr())
        self.paths = []
        self.layout_metrics = []
        self.conflicts = []
        self.route1_components = []
        self.route1_config = route1_config
        self.route1_diagnostics = {}
        self.label_geometries = {}
        self.run_time = 0.0
        self.size = vec2()
        if attrs is None:
            self.attrs = GraphAttr()
        else:
            self.attrs = attrs
        # 所有module默认为None
        # 在run()中会初始化
        self.cycle_module = None
        self.layering_module = None
        self.crossing_module = None
        self.positioning_module = None
        self.routing_module = None

    def reg_module(
        self,
        module: Union[
            CycleRemoval, Layering, CrossingReduction, Positioning, EdgeRouter
        ],
    ):
        if isinstance(module, CycleRemoval):
            self.cycle_module = module
        elif isinstance(module, Layering):
            self.layering_module = module
        elif isinstance(module, CrossingReduction):
            self.crossing_module = module
        elif isinstance(module, Positioning):
            self.positioning_module = module
        elif isinstance(module, EdgeRouter):
            self.routing_module = module

    def attribs(self):
        return self.attrs

    def vertices(self):
        return self.nodes

    def edges(self):
        return self.paths

    def width(self):
        return self.size.x

    def height(self):
        return self.size.y

    def dimensions(self):
        return self.size

    def __init_module_before_run__(self):
        if self.cycle_module is None:
            self.cycle_module = DfsCycleRemoval()
        if self.layering_module is None:
            self.layering_module = (
                LpmLayering()
                if self.route1_config is not None
                else NetworkSimpleLayering()
            )
        if self.crossing_module is None:
            self.crossing_module = (
                PathAwareOrdering() if isinstance(self.layering_module, LpmLayering)
                else BarycentricHeuristic()
            )
        if self.positioning_module is None:
            options = getattr(self.layering_module, "options", None)
            self.positioning_module = FastAndSimplePositioning(
                self.attrs,
                self.nodes,
                self.boxes,
                target_aspect_ratio=getattr(options, "target_aspect_ratio", None),
                max_width_scale=getattr(options, "max_width_scale", None),
                min_layer_gap=getattr(options, "min_layer_gap", None),
                preferred_gap=getattr(options, "preferred_gap", None),
                max_gap=getattr(options, "max_gap", None),
                ellipse_eta=getattr(options, "ellipse_eta", 0.0),
                use_nonuniform_y=getattr(
                    options, "use_nonuniform_y", not isinstance(self.layering_module, LpmLayering)
                ),
                optimize_horizontal=getattr(options, "optimize_horizontal", True),
                use_target_widths=getattr(options, "use_target_widths", True),
                real_spacing=getattr(options, "real_spacing", None),
                dummy_spacing=getattr(options, "dummy_spacing", None),
                enable_smoothing=getattr(options, "enable_smoothing", True),
                smoothing_w1=getattr(options, "smoothing_w1", 1.0),
                smoothing_w2=getattr(options, "smoothing_w2", 1.0),
                smoothing_w3=getattr(options, "smoothing_w3", 1.0),
                smoothing_max_iterations=getattr(
                    options, "smoothing_max_iterations", 20
                ),
                canvas_config=(
                    self.route1_config.canvas
                    if self.route1_config is not None
                    else None
                ),
            )
        if self.routing_module is None:
            self.routing_module = SimpleEdgeRouter(self.attrs, self.nodes, self.paths)

    def run(self, *, order_only=None):
        """If supplied, order_only consumes each sorted hierarchy before positioning."""
        # 执行前初始化module,确保module可以正常执行
        run_start = time.perf_counter()
        self.__init_module_before_run__()
        smoothing_contexts = getattr(
            self.positioning_module, "_smoothing_contexts", None
        )
        if smoothing_contexts is not None:
            smoothing_contexts.clear()

        route1_config = self.route1_config
        cycle_diagnostics = None
        original_edges = None
        isolated_nodes = []
        component_count = 0
        non_isolated_count = 0
        if route1_config is not None:
            cycle_diagnostics = diagnose_cycles(self.g)
            self.route1_diagnostics = {
                "mode": route1_config.mode,
                "is_dag": cycle_diagnostics["is_dag"],
                "cycle_diagnostics": cycle_diagnostics,
                "strict_direction_valid": False,
                "strict_acceptance_eligible": False,
                "global_multicomponent_evaluable": True,
                "evaluation_status": "pending",
                "unevaluable_reason": None,
                "label_validation_status": "标签未验证",
                "labels_verified": False,
                "label_unverified_nodes": [],
            }
            if (
                route1_config.mode == ROUTE1_MODE_STRICT
                and not cycle_diagnostics["is_dag"]
            ):
                self.route1_diagnostics["unevaluable_reason"] = (
                    "cyclic input rejected in strict Route-I mode"
                )
                self.route1_diagnostics["evaluation_status"] = "rejected_cycle"
                raise Route1CycleError(cycle_diagnostics)
            if route1_config.mode == ROUTE1_MODE_CYCLE_REMOVED or order_only is not None:
                original_edges = [
                    (edge.source, edge.target, dict(edge.attributes()))
                    for edge in self.g.g.es
                ]
            if route1_config.measure_labels:
                self.label_geometries = measure_graph_labels(
                    self.g,
                    font_family=route1_config.label_font_family,
                    font_size=route1_config.label_font_size,
                    rotation=route1_config.label_rotation,
                    measure_fn=route1_config.label_measure_fn,
                )
            else:
                self.label_geometries = {}
            setattr(
                self.positioning_module,
                "label_geometries",
                self.label_geometries,
            )
            setattr(
                self.positioning_module,
                "canvas_config",
                route1_config.canvas,
            )

        subgraphs = split_graph(self.g)
        if route1_config is not None:
            isolated_set = {
                u
                for u in self.g.get_all_nodes()
                if self.g.in_degree(u) == 0 and self.g.out_degree(u) == 0
            }
            isolated_nodes = sorted(isolated_set)
            component_count = len(subgraphs)
            non_isolated_count = sum(
                1
                for subgraph in subgraphs
                if any(
                    u not in isolated_set
                    for u in subgraph.get_all_nodes()
                )
            )
        self.init_nodes()
        self.layout_metrics = []
        self.route1_components = []

        if order_only is not None:
            try:
                for g in subgraphs:
                    h, rev, long_edges, _, _ = self._order_subgraph(g)
                    order_only(h, rev, long_edges)
            finally:
                if original_edges is not None:
                    self._restore_original_edges(original_edges)
            self.run_time = time.perf_counter() - run_start
            return

        start: vec2 = vec2()
        isolated_x = None
        isolated_y = 0.0
        cross = 0
        for g in subgraphs:
            if g.node_count() == 1:
                u = next(iter(g.get_all_nodes()))
                if isolated_x is None:
                    content_right = max(
                        max((n.pos.x for n in self.nodes), default=0.0),
                        max((p.x for e in self.paths for p in e.points), default=0.0),
                    )
                    isolated_x = content_right + 2 * self.attrs.node_size + self.attrs.node_dist
                dim, cross = self.process_subgraph(g, vec2(isolated_x, 0))
                self.nodes[u].pos.y += isolated_y
                self.boxes[u].center.y += isolated_y
                isolated_y += dim.y + self.attrs.node_dist
                self.size.x = max(self.size.x, isolated_x + dim.x)
                self.size.y = max(self.size.y, isolated_y)
            else:
                dim, cross = self.process_subgraph(g, start)
                start.x += dim.x + self.attrs.node_dist
                self.size.x += dim.x + self.attrs.node_dist
                self.size.y = max(self.size.y, dim.y)
        if isolated_x is None:
            self.size.x -= self.attrs.node_dist
        self._adapt_shape_aware_width()
        if original_edges is not None:
            self._restore_original_edges(original_edges)
        if route1_config is not None:
            self._finalize_route1_diagnostics(
                cycle_diagnostics,
                isolated_nodes,
                component_count,
                non_isolated_count,
            )
        self.run_time = time.perf_counter() - run_start
        return cross

    def _restore_original_edges(self, original_edges):
        original_count = self.original_vertex_count
        dummy_vertex_ids = [
            v.index
            for v in self.g.g.vs
            if v.index >= original_count
        ]
        if dummy_vertex_ids:
            self.g.g.delete_vertices(dummy_vertex_ids)
        edge_ids = list(range(self.g.g.ecount()))
        if edge_ids:
            self.g.g.delete_edges(edge_ids)
        for u, v, attrs in original_edges:
            edge = self.g.g.add_edge(u, v)
            for key, value in attrs.items():
                self.g.g.es[edge.index][key] = value

    def _finalize_route1_diagnostics(
        self,
        cycle_diagnostics,
        isolated_nodes,
        component_count,
        non_isolated_count,
    ):
        config = self.route1_config
        if config is None:
            return
        reports = self.route1_components
        first_report = reports[0] if reports else {}
        real_nodes = [
            u for u in self.g.get_all_nodes() if u < self.original_vertex_count
        ]
        label_status, unverified_nodes = label_validation_summary(
            self.label_geometries, real_nodes
        )
        multi_evaluable = non_isolated_count <= 1
        strict_direction_valid = bool(reports) and all(
            report.get("strict_direction_valid") for report in reports
        )
        if config.mode == ROUTE1_MODE_CYCLE_REMOVED:
            strict_direction_valid = False
        strict_acceptance_eligible = bool(
            config.mode == ROUTE1_MODE_STRICT
            and cycle_diagnostics is not None
            and cycle_diagnostics.get("is_dag")
            and multi_evaluable
            and strict_direction_valid
        )
        if not multi_evaluable:
            evaluation_status = "not_evaluable"
            unevaluable_reason = (
                "multiple non-isolated connected components require a unified "
                "global canvas and layer coordinate system; per-component "
                "layout is diagnostic only"
            )
        elif config.mode == ROUTE1_MODE_CYCLE_REMOVED:
            evaluation_status = "diagnostic"
            unevaluable_reason = None
        else:
            evaluation_status = "evaluated"
            unevaluable_reason = None
        component_canvas_diagnostics = [
            {
                "component": index,
                "canvas_config": report.get("canvas_config"),
                "original_canvas": report.get("original_canvas"),
                "expanded_canvas": report.get("expanded_canvas"),
                "width_expansion_applied": report.get(
                    "width_expansion_applied", False
                ),
                "width_expansion_trigger_layer": report.get(
                    "width_expansion_trigger_layer"
                ),
                "pre_expansion_overflow": report.get(
                    "pre_expansion_overflow", []
                ),
            }
            for index, report in enumerate(reports)
        ]
        self.route1_diagnostics.update(
            {
                "mode": config.mode,
                "is_dag": bool(
                    cycle_diagnostics and cycle_diagnostics.get("is_dag")
                ),
                "cycle_diagnostics": cycle_diagnostics,
                "strict_direction_valid": bool(strict_direction_valid),
                "strict_acceptance_eligible": strict_acceptance_eligible,
                "global_multicomponent_evaluable": multi_evaluable,
                "evaluation_status": evaluation_status,
                "unevaluable_reason": unevaluable_reason,
                "component_count": component_count,
                "non_isolated_component_count": non_isolated_count,
                "isolated_nodes": isolated_nodes,
                "isolated_node_records": [
                    {
                        "node": u,
                        "excluded_from_source_sink_alignment": True,
                    }
                    for u in isolated_nodes
                ],
                "label_validation_status": label_status,
                "labels_verified": label_status == "verified",
                "label_unverified_nodes": unverified_nodes,
                "canvas_config": first_report.get("canvas_config"),
                "original_canvas": first_report.get("original_canvas"),
                "expanded_canvas": first_report.get("expanded_canvas"),
                "width_expansion_applied": first_report.get(
                    "width_expansion_applied", False
                ),
                "width_expansion_trigger_layer": first_report.get(
                    "width_expansion_trigger_layer"
                ),
                "pre_expansion_overflow": first_report.get(
                    "pre_expansion_overflow", []
                ),
                "component_canvas_diagnostics": component_canvas_diagnostics,
            }
        )

    def _adapt_shape_aware_width(self):
        if (
            self.route1_config is not None
            and self.route1_config.canvas.mode == "fixed"
        ):
            return
        options = getattr(self.layering_module, "options", None)
        if options is None or getattr(options, "width_scale", None) is not None:
            return
        target_aspect_ratio = getattr(options, "target_aspect_ratio", None)
        if target_aspect_ratio is None:
            return
        if self.size.x <= 0 or self.size.y <= 0:
            return
        coordinates = [node.pos.x for node in self.nodes]
        coordinates.extend(
            point.x for path in self.paths for point in path.points
        )
        if not coordinates:
            return
        minimum = min(coordinates)
        maximum = max(coordinates)
        content_width = maximum - minimum + 2 * self.attrs.node_size
        if content_width <= 0:
            return
        factor = max(1.0, target_aspect_ratio * self.size.y / content_width)
        # 长图允许横向间距放大到纵向层间距的 3 倍，仍受 max_width_scale 约束
        spacing_cap = max(1.0, 3 * self.attrs.layer_dist / self.attrs.node_dist)
        factor = min(factor, options.max_width_scale, spacing_cap)
        if factor <= 1.0:
            return
        original_width = self.size.x
        for node in self.nodes:
            node.pos.x = (node.pos.x - minimum) * factor + self.attrs.node_size
        for path in self.paths:
            for point in path.points:
                point.x = (point.x - minimum) * factor + self.attrs.node_size
        self.size.x = max(self.size.x, content_width * factor)
        scaled_original_canvas = {
            "width": original_width,
            "height": self.size.y,
        }
        scaled_expanded_canvas = {
            "width": self.size.x,
            "height": self.size.y,
        }
        resmooth = getattr(
            self.positioning_module,
            "resmooth_after_width_scaling",
            None,
        )
        if callable(resmooth):
            resmooth(
                minimum,
                factor,
                self.attrs.node_size,
                self.paths,
                original_canvas=scaled_original_canvas,
                current_canvas=scaled_expanded_canvas,
            )
        # x scaling moves pre-routed ports off circle boundaries; re-anchor them
        radius = self.attrs.node_size
        for path in self.paths:
            if len(path.points) < 2:
                continue
            for point, node_u, other in (
                (path.points[0], path.u, path.points[1]),
                (path.points[-1], path.v, path.points[-2]),
            ):
                center = self.nodes[node_u].pos
                dx, dy = other.x - center.x, other.y - center.y
                length = math.hypot(dx, dy)
                if length > radius:
                    point.x = center.x + radius * dx / length
                    point.y = center.y + radius * dy / length
        self.width_scaling_diagnostics = {
            "applied": True,
            "factor": factor,
            "target_aspect_ratio": target_aspect_ratio,
            "original_canvas": scaled_original_canvas,
            "expanded_canvas": scaled_expanded_canvas,
        }
        canvas_diagnostics = dict(
            getattr(self.positioning_module, "canvas_diagnostics", {}) or {}
        )
        if canvas_diagnostics:
            canvas_diagnostics["original_canvas"] = (
                canvas_diagnostics.get("original_canvas")
                or self.width_scaling_diagnostics["original_canvas"]
            )
            canvas_diagnostics["expanded_canvas"] = self.width_scaling_diagnostics[
                "expanded_canvas"
            ]
            canvas_diagnostics["width_expansion_applied"] = True
            occupied = (
                (
                    getattr(
                        self.positioning_module,
                        "horizontal_diagnostics",
                        {},
                    )
                    or {}
                ).get("layer_occupied_widths", [])
            )
            if occupied:
                canvas_diagnostics["width_expansion_trigger_layer"] = max(
                    range(len(occupied)), key=lambda idx: occupied[idx]
                )
            self.positioning_module.canvas_diagnostics = canvas_diagnostics
        for report in self.route1_components:
            report["original_canvas"] = (
                report.get("original_canvas")
                or self.width_scaling_diagnostics["original_canvas"]
            )
            report["expanded_canvas"] = self.width_scaling_diagnostics[
                "expanded_canvas"
            ]
            report["width_expansion_applied"] = True
            if "width_expansion_trigger_layer" in canvas_diagnostics:
                report["width_expansion_trigger_layer"] = canvas_diagnostics[
                    "width_expansion_trigger_layer"
                ]
        self._sync_smoothing_report_fields()

    def _sync_smoothing_report_fields(self):
        smoothing = (
            getattr(self.positioning_module, "smoothing_diagnostics", {})
            or {}
        )
        contexts = (
            getattr(self.positioning_module, "_smoothing_contexts", [])
            or []
        )
        for index, report in enumerate(self.route1_components):
            diagnostics = (
                contexts[index].get("diagnostics")
                if index < len(contexts)
                else None
            )
            if not diagnostics:
                diagnostics = smoothing
            if not diagnostics:
                continue
            fields = {
                "smoothing_status": diagnostics.get(
                    "smoothing_status", "skipped"
                ),
                "smoothing_iterations": diagnostics.get(
                    "smoothing_iterations", 0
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
            if diagnostics.get("smoothing_status", "skipped") == "skipped":
                for key in (
                    "max_curvature_before",
                    "max_curvature_after",
                    "max_target_deviation",
                ):
                    if key in report:
                        fields[key] = report[key]
            else:
                fields.update(
                    {
                        "max_curvature_before": diagnostics.get(
                            "max_curvature_before", 0.0
                        ),
                        "max_curvature_after": diagnostics.get(
                            "max_curvature_after", 0.0
                        ),
                        "max_target_deviation": diagnostics.get(
                            "max_target_deviation", 0.0
                        ),
                    }
                )
            report.update(fields)
            horizontal = report.get("horizontal_diagnostics")
            if isinstance(horizontal, dict):
                horizontal.update(fields)
                horizontal["smoothing_diagnostics"] = dict(diagnostics)

    def _uses_path_ordering(self):
        return (
            isinstance(self.crossing_module, PathAwareOrdering)
            and isinstance(self.positioning_module, FastAndSimplePositioning)
        )

    def _order_subgraph(self, g: Subgraph):
        # 1-去环
        reversed_edges = self.cycle_module.run(g)
        # 2-分层
        h: Hierarchy = self.layering_module.run(g)
        # Legacy layerers may mix temporary DAG leaves with physical endpoints.
        if (g.original_sources and set(h.layers[0]) != g.original_sources) or (
            g.original_sinks and set(h.layers[-1]) != g.original_sinks
        ):
            ordered = [u for layer in h.layers for u in layer]
            endpoints = g.original_sources | g.original_sinks
            inner = [[u for u in layer if u not in endpoints] for layer in h.layers]
            h.layers = [layer for layer in inner if layer]
            if g.original_sources:
                h.layers.insert(0, [u for u in ordered if u in g.original_sources])
            if g.original_sinks:
                h.layers.append([u for u in ordered if u in g.original_sinks])
            for rank, layer in enumerate(h.layers):
                for u in layer:
                    h.set_rank(u, rank)
            h.update_all_nodes_pos()
        structural_metrics = calculate_metrics(h)
        # 添加虚拟节点
        h.reversed_branches = {
            (u, v) for u in g.get_all_nodes() for v in reversed_edges.reversed.data[u]
        }
        long_edges, t_nodes = h.add_dummy_nodes()
        # 同步更新反向边
        self.update_reversed_edges(reversed_edges, long_edges)
        # 所有节点添加boxes和nodes属性
        self.update_dummy_nodes()
        before_order_metrics = {
            "ordering_crossing_count": count_hierarchy_crossings(h),
            "dummy_node_count": sum(
                1 for u in h.graph().get_all_nodes() if h.graph().is_dummy_node(u)
            ),
            "layer_count": h.size(),
            "reversed_edge_count": sum(
                len(values)
                for values in reversed_edges.reversed.data.values()
                if values
            ),
            "collapsed_edge_count": sum(
                len(values)
                for values in reversed_edges.collapsed.data.values()
                if values
            ),
            "loop_count": len(reversed_edges.loops),
        }
        # total_elements = sum(len(sublist) for sublist in h.layers)
        # 3-交叉最小化
        if self._uses_path_ordering():
            demands = self.positioning_module.layer_demand(h)
            canvas = self.positioning_module.canvas_config
            if self.route1_config and self.route1_config.canvas_for_layers:
                canvas = self.route1_config.canvas_for_layers(demands, self.attrs.node_size)
                self.positioning_module.canvas_config = canvas
            self.crossing_module.run(
                h, demands, getattr(canvas, "width", None),
                seconds=self.route1_config.order_seconds if self.route1_config else Route1Config.order_seconds,
                align_terminals=align_terminal_order if isinstance(self.layering_module, LpmLayering) else None,
                contour=(lambda hierarchy, chains: arrange_contour(self.positioning_module, hierarchy, chains))
                if isinstance(self.layering_module, LpmLayering) else None,
            )
        else:
            self.crossing_module.run(h)
        return h, reversed_edges, long_edges, structural_metrics, before_order_metrics

    def process_subgraph(self, g: Subgraph, start) -> vec2:
        component_start = time.perf_counter()
        h, reversed_edges, long_edges, structural_metrics, before_order_metrics = (
            self._order_subgraph(g)
        )
        self.enlarge_loop_boxes(reversed_edges)
        # 4-节点定位
        dimensions, cross = self.positioning_module.run(h, start)
        target_widths = getattr(self.positioning_module, "target_widths", None)
        apply_widths = getattr(self.positioning_module, "apply_target_layer_widths", None)
        use_target_widths = getattr(self.positioning_module, "use_target_widths", True)
        if not use_target_widths:
            target_widths = []
        if not target_widths:
            layering_widths = getattr(self.layering_module, "target_layer_widths", None)
            if layering_widths is not None and use_target_widths:
                target_widths = layering_widths(
                    h, self.attrs.node_size, self.attrs.node_dist
                )
        if target_widths and apply_widths is not None:
            apply_widths(
                h, target_widths, start.x + dimensions.x / 2, origin_x=start.x
            )
            scale_x = getattr(self.positioning_module, "scale_x", None)
            width_scale = getattr(getattr(self.layering_module, "options", None), "width_scale", None)
            if scale_x is not None and width_scale is not None and width_scale > 1.0:
                scale_x(h, width_scale, start.x + dimensions.x / 2)
            right = max(
                (self.nodes[u].pos.x for u in h.graph().get_all_nodes()),
                default=start.x,
            ) + self.attrs.node_size
            dimensions = vec2(max(0.0, right - start.x), dimensions.y)
        turn_report = None
        if self._uses_path_ordering() and isinstance(self.layering_module, LpmLayering):
            dimensions.x, turn_report = position_chains(
                self.positioning_module, h, long_edges, start.x, dimensions.x,
                widescreen_margin=getattr(self.route1_config, "widescreen_margin", None),
            )
            dimensions.y += turn_report.get("height_change", 0.)
            if turn_report.get("terminal_slots", {}).get("accepted"):
                from crossing.path_ordering import PathOrdering
                search = PathOrdering(h, self.positioning_module.layer_demand(h),
                                      turn_report["width_limit"])
                self.crossing_module.best_score = search.score()
                self.crossing_module.record_order(h, search)
        self.conflicts.extend(getattr(self.positioning_module, "conflicts", []))
        geometric_metrics = calculate_metrics(
            h, nodes=self.nodes, boxes=self.boxes
        )
        structural_metrics = replace(
            structural_metrics,
            width=geometric_metrics.width,
            aspect_ratio=(
                geometric_metrics.width / structural_metrics.height
                if structural_metrics.height
                else 0.0
            ),
            crossing_count=geometric_metrics.crossing_count,
        )
        self.layout_metrics.append(structural_metrics)
        # 5-分支路由(也叫做: "绘制")
        self.routing_module.run(h, reversed_edges)
        component_nodes = set(h.graph().get_all_nodes())
        component_paths = [
            path
            for path in self.paths
            if path.u in component_nodes or path.v in component_nodes
        ]
        report = validate_route1_layout(
            h,
            self.nodes,
            self.boxes,
            component_paths,
            positioning=self.positioning_module,
            attr=self.attrs,
            layering=self.layering_module,
            run_time=time.perf_counter() - component_start,
            rev_edges=reversed_edges,
        )
        if (
            self.route1_config is not None
            and self.route1_config.mode == ROUTE1_MODE_CYCLE_REMOVED
        ):
            report["strict_direction_valid"] = False
            report["acceptance"]["strict_direction"] = False
            report["accepted"] = all(report["acceptance"].values())
        if turn_report is not None:
            turn_report["after_routing"] = polyline_quality(
                p.points for p in component_paths if p.u != p.v
            )
            turn_report["zigzags_after"] = sum(
                has_extra_turns(p.points) for p in component_paths if p.u != p.v
            )
            report["turn_positioning"] = turn_report
            report["acceptance"]["no_extra_turns"] = turn_report["zigzags_after"] == 0
            report["acceptance"]["turn_positioning"] = turn_report["status"] == "feasible"
            report["accepted"] = all(report["acceptance"].values())
        ordering = self.crossing_module
        if isinstance(ordering, PathAwareOrdering):
            report["path_ordering"] = {
                "iterations": ordering.iterations,
                "chain_moves": ordering.chain_moves,
                "serial_moves": ordering.serial_moves,
                "vnd_passes": ordering.vnd_passes,
                "wide_moves": ordering.wide_moves,
                "endpoint_moves": ordering.endpoint_moves,
                "feedback_rounds": ordering.feedback_rounds,
                "feedback_moves": ordering.feedback_moves,
                "feedback_chains": ordering.feedback_chains,
                "initial": ordering.initial_score.report(),
                "best": ordering.best_score.report(),
                "score_fields": ("crossings", "convex_conflict", "infeasible_chains", "change"),
                "geometry": ordering.geometry,
                "zigzag_branches": ordering.zigzag_branches,
                "reversed_branches": sorted((v, u) for u, v in h.reversed_branches),
            }
        report["objective_submetrics_before_order"] = before_order_metrics
        report["objective_submetrics_after_route"] = compute_objective_submetrics(
            report
        )
        self.route1_components.append(report)
        return dimensions, cross

    def update_dummy_nodes(self):
        # TODO
        self.boxes.update(lambda: BoundingBox())
        self.nodes.update(lambda: NodeAttr())
        for u in self.g.get_all_nodes():
            self.nodes[u].u = u
            self.nodes[u].size = 0

    def enlarge_loop_boxes(self, r: RevEdges):
        for u in r.loops:
            #  多测试一下  在5.py中
            # TODO
            self.boxes[u].size.x += self.attrs.loop_size

    def init_nodes(self):
        for u in self.g.get_all_nodes():
            self.nodes[u].u = u
            self.nodes[u].size = self.attrs.node_size
            self.boxes[u].size.x = 2 * self.nodes[u].size
            self.boxes[u].size.y = 2 * self.nodes[u].size
            self.boxes[u].center.x = self.nodes[u].size
            self.boxes[u].center.y = self.nodes[u].size

    def update_reversed_edges(
        self, reversed_edges: RevEdges, long_edges: Sequence[LongEdge]
    ):
        for elem in long_edges:
            if reversed_edges.reversed.remove(elem.orig.u, elem.orig.v):
                reversed_edges.reversed.insert(elem.path[0], elem.path[1])
            elif reversed_edges.collapsed.remove(elem.orig.u, elem.orig.v):
                reversed_edges.collapsed.insert(elem.path[0], elem.path[1])
