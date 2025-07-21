# coding: utf-8

from graph import Graph, EdgeAttr, NodeAttr, GraphAttr
from vec2 import vec2
from cycle import DfsRemoval, RevEdges
from layering import NetworkSimpleLayering, Hierarchy, LongEdge
from crossing import BarycentricHeuristic
from positioning import FastAndSimplePositioning, BoundingBox
from router import Router
from subgraph import vertex_map, split_graph, Subgraph
from typing import Sequence


class SugiyamaLayout:
    nodes: vertex_map[NodeAttr]
    paths: Sequence[EdgeAttr]
    size: vec2

    def __init__(self, g: Graph, attrs: GraphAttr = None):
        self.g = g
        self.original_vertex_count = self.g.size()
        self.boxes = vertex_map(self.g, "boxes", lambda: BoundingBox())
        self.nodes = vertex_map(self.g, "nodes", lambda: NodeAttr())
        self.paths = []
        self.size = vec2()
        if attrs is None:
            self.attrs = GraphAttr()
        else:
            self.attrs = attrs
        self.cycle_module = DfsRemoval()
        self.layering_module = NetworkSimpleLayering()
        self.crossing_module = BarycentricHeuristic()
        self.positioning_module = FastAndSimplePositioning(
            self.attrs, self.nodes, self.boxes
        )
        self.routing_module = Router(self.attrs, self.nodes, self.paths)
        c = self.build()
        print("将虚拟节点去掉的交叉边", c)

        # B = {}
        # A = []
        # for i in g.get_all_nodes():
        #     for j in g.out_neighbours(i):
        #         A.append((i, j))
        #         # B[i] = A
        # print('所有的节点', A)

        # for i in g.get_all_nodes():
        #     print('qqqqqqqqqqqqqqqqqqqqqqqqqqqq',i)
        #     print('ooooooooooooooooooooooooooooo',i,g.out_neighbours(i))
        # print('-==-===============================', self.paths[5].points)
        # for i in range(len(self.routing_module.links)):
        #     if self.routing_module.links[i].points[0] is None:
        #         self.routing_module.links[i].points[0] = vec2()
        #     elif self.routing_module.links[i].points[1] is None:
        #         self.routing_module.links[i].points[1] = vec2()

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

    def build(self):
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
        reversed_edges = self.cycle_module.run(g)
        h: Hierarchy = self.layering_module.run(g)

        long_edges, t_nodes = h.add_dummy_nodes()
        self.update_reversed_edges(reversed_edges, long_edges)
        self.update_dummy_nodes()
        print(
            "+++++++++++++++++++++++++++++++(有虚拟)未进行节点排序之前的分层", h.layers
        )
        total_elements = sum(len(sublist) for sublist in h.layers)
        print(total_elements)
        self.crossing_module.run(h)
        self.enlarge_loop_boxes(reversed_edges)
        dimensions, cross = self.positioning_module.run(h, start)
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
        # self.nodes.update(lambda: NodeAttr())
        # self.boxes.update()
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
