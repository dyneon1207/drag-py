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
from layering import Layering, NetworkSimpleLayering
from crossing import BarycentricHeuristic, CrossingReduction
from positioning import FastAndSimplePositioning, Positioning, BoundingBox
from router import SimpleEdgeRouter, EdgeRouter
from layering import calculate_metrics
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

    def __init__(self, g: Graph, attrs: GraphAttr = None):
        self.g = g
        self.original_vertex_count = self.g.node_count()
        self.boxes = vertex_map(self.g, "boxes", lambda: BoundingBox())
        self.nodes = vertex_map(self.g, "nodes", lambda: NodeAttr())
        self.paths = []
        self.layout_metrics = []
        self.conflicts = []
        self.route1_components = []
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
            self.layering_module = NetworkSimpleLayering()
        if self.crossing_module is None:
            self.crossing_module = BarycentricHeuristic()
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
                use_nonuniform_y=getattr(options, "use_nonuniform_y", True),
                optimize_horizontal=getattr(options, "optimize_horizontal", True),
                use_target_widths=getattr(options, "use_target_widths", True),
            )
        if self.routing_module is None:
            self.routing_module = SimpleEdgeRouter(self.attrs, self.nodes, self.paths)

    def run(self):
        # 执行前初始化module,确保module可以正常执行
        run_start = time.perf_counter()
        self.__init_module_before_run__()

        subgraphs = split_graph(self.g)
        self.init_nodes()
        self.layout_metrics = []
        self.route1_components = []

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
        self.run_time = time.perf_counter() - run_start
        return cross

    def _adapt_shape_aware_width(self):
        if getattr(self.positioning_module, "target_widths", None):
            return  # 9.3-9.5 已在定位阶段按目标椭圆宽度分配
        options = getattr(self.layering_module, "options", None)
        if options is None or options.width_scale is not None:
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
        factor = max(1.0, options.target_aspect_ratio * self.size.y / content_width)
        # 长图允许横向间距放大到纵向层间距的 3 倍，仍受 max_width_scale 约束
        spacing_cap = max(1.0, 3 * self.attrs.layer_dist / self.attrs.node_dist)
        factor = min(factor, options.max_width_scale, spacing_cap)
        if factor <= 1.0:
            return
        for node in self.nodes:
            node.pos.x = (node.pos.x - minimum) * factor + self.attrs.node_size
        for path in self.paths:
            for point in path.points:
                point.x = (point.x - minimum) * factor + self.attrs.node_size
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
        self.size.x = max(self.size.x, content_width * factor)

    def process_subgraph(self, g: Subgraph, start) -> vec2:
        component_start = time.perf_counter()
        # 1-去环
        reversed_edges = self.cycle_module.run(g)
        # 2-分层
        h: Hierarchy = self.layering_module.run(g)
        structural_metrics = calculate_metrics(h)
        # 添加虚拟节点
        long_edges, t_nodes = h.add_dummy_nodes()
        # 同步更新反向边
        self.update_reversed_edges(reversed_edges, long_edges)
        # 所有节点添加boxes和nodes属性
        self.update_dummy_nodes()
        # total_elements = sum(len(sublist) for sublist in h.layers)
        # 3-交叉最小化
        self.crossing_module.run(h)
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
