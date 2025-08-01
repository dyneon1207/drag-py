# coding: utf-8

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
from typing import Optional, Sequence, Union


# Sugiyama布局算法
class SugiyamaLayout:
    g: Graph
    attrs: GraphAttr
    boxes: vertex_map[BoundingBox]
    # original_vertex_count: int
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
        # self.original_vertex_count = self.g.node_count()
        self.boxes = vertex_map(self.g, "boxes", lambda: BoundingBox())
        self.nodes = vertex_map(self.g, "nodes", lambda: NodeAttr())
        self.paths = []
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
            self.positioning_module = FastAndSimplePositioning(
                self.attrs, self.nodes, self.boxes
            )
        if self.routing_module is None:
            self.routing_module = SimpleEdgeRouter(self.attrs, self.nodes, self.paths)

    def run(self):
        # 执行前初始化module,确保module可以正常执行
        self.__init_module_before_run__()

        subgraphs = split_graph(self.g)
        self.init_nodes()

        start: vec2 = vec2()
        for g in subgraphs:
            dim, cross = self.process_subgraph(g, start)
            start.x += dim.x + self.attrs.node_dist
            self.size.x += dim.x + self.attrs.node_dist
            self.size.y = max(self.size.y, dim.y)
        self.size.x -= self.attrs.node_dist
        return cross

    def process_subgraph(self, g: Subgraph, start) -> vec2:
        # 1-去环
        reversed_edges = self.cycle_module.run(g)
        # 2-分层
        h: Hierarchy = self.layering_module.run(g)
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
        # 5-分支路由(也叫做: "绘制")
        self.routing_module.run(h, reversed_edges)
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
