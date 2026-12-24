# coding: utf-8

import math
from typing import Sequence, Optional
from graph import (
    UVEdge,
    vertex_t,
    NodeAttr,
    EdgeAttr,
    GraphAttr,
    vertex_map,
    Subgraph,
    Hierarchy,
)
from cycle import RevEdges
from .EdgeRouter import EdgeRouter
from vec2 import vec2, to_degrees, dot, distance, to_radians
from utils import sgn


class SimpleEdgeRouter(EdgeRouter):

    loop_height: float
    min_shift: float

    attr: GraphAttr
    nodes: vertex_map[NodeAttr]  # node -> NodeAttr  path -> EdgeAttr
    links: Sequence[EdgeAttr]

    # vertex_map< std::array< float, 4 > > angles;
    # vertex_map< std::array< float, 4 > > bound;
    # vertex_map< std::array< float, 4> > shifts;
    def __init__(
        self,
        attr: GraphAttr,
        nodes: vertex_map[NodeAttr] = None,
        paths: Sequence[EdgeAttr] = None,
    ):
        self.attr = attr
        self.nodes = nodes
        self.links = paths

    def run(self, h: Hierarchy, rev: RevEdges):

        g = h.graph()
        for u in rev.loops:
            self.make_loop_square(g, u)

        for u in g.get_all_nodes():
            for v in g.out_neighbours(u):
                if not g.is_dummy_node(u):
                    self.make_path(h, rev, u, v)

    def centered_angle(self, e: UVEdge) -> float:
        dir_ = self.pos(e.v) - self.pos(e.u)
        return to_degrees(math.atan(abs(dir_.x) / abs(dir_.y)))

    def angle(self, v_from: vec2, v_to: vec2) -> float:
        dir_ = v_to - v_from
        return to_degrees(math.atan(abs(dir_.x) / abs(dir_.y)))

    def pos(self, u: vertex_t) -> vec2:
        return self.nodes[u].pos

    def get_directions_vec2(self, v: vec2) -> vec2:
        return vec2(sgn(v.x), sgn(v.y))

    def get_directions_UVEdge(self, e: UVEdge) -> vec2:
        return self.get_directions_vec2(self.pos(e.v) - self.pos(e.u))  # 重名

    def get_xdir(self, e: UVEdge) -> int:
        return sgn(self.pos(e.v).x - self.pos(e.u).x)

    # finds next vertex in the desired direction which is not a dummy vertex
    def next_non_dummy(self, h: Hierarchy, u: vertex_t, d: int) -> Optional[vertex_t]:
        g = h.graph()
        i: int = h.get_pos(u) + d
        while h.valid_pos(h.get_rank(u), i) and g.is_dummy_node(h.get_layer(u)[i]):
            i += d
        if h.valid_pos(h.get_rank(u), i):
            return h.get_layer(u)[i]
        return None

    def next_vertex(self, h: Hierarchy, u: vertex_t, d: int) -> Optional[vertex_t]:
        if d == -1 and h.has_prev(u):
            return h.prev(u)
        if d == 1 and h.has_next(u):
            return h.next(u)

        return None

    def make_path(self, h: Hierarchy, rev: RevEdges, u: vertex_t, v: vertex_t):
        g = h.graph()
        path: EdgeAttr = EdgeAttr(u, v)
        orig = UVEdge(u, v)
        ps = self.calculate_port_shifted(u, self.nodes[v].pos - self.nodes[u].pos)
        if ps is not None:
            path.points.append(ps)

        while g.is_dummy_node(v):
            # 定位阶段已按最小净距与曲率优化虚拟节点，不再插入 ±s 竖直折返
            pos = self.nodes[v].pos
            path.points.append(vec2(pos.x, pos.y))
            n = self.next(g, v)
            u = v
            v = n

        ps = self.calculate_port_shifted(v, self.nodes[u].pos - self.nodes[v].pos)
        if ps is not None:
            path.points.append(ps)
        path.v = v
        # print('分支', u, v, self.nodes[u].pos, self.nodes[v].pos, "make path:", path.points,self.calculate_port_shifted(
        #     v, self.nodes[u].pos - self.nodes[v].pos))

        # TODO
        if rev.reversed.contains(orig.u, orig.v):
            self.reverse(path)
        elif rev.collapsed.contains(orig.u, orig.v):
            path.bidirectional = True
        # TODO
        self.links.append(path)

    def reverse(self, path: EdgeAttr):
        path.u, path.v = path.v, path.u
        for i in range(len(path.points) // 2):
            path.points[i], path.points[len(path.points) - i - 1] = (
                path.points[len(path.points) - i - 1],
                path.points[i],
            )

    # https://stackoverflow.com/questions/1073336/circle-line-segment-collision-detection-algorithm
    def edge_intersects(
        self, v_from: vec2, v_to: vec2, center: vec2, r: float
    ) -> Optional[vec2]:
        d = v_to - v_from
        f = v_from - center

        a = dot(d, d)
        b = 2 * dot(f, d)
        c = dot(f, f) - r * r
        discriminant: float = b * b - 4 * a * c
        # print(discriminant)
        if discriminant < 0:
            return None
        discriminant = math.sqrt(discriminant)
        # TODO
        # if 2*a == 0:
        #     return None
        # else:
        t1: float = (-b - discriminant) / (2 * a)
        t2: float = (-b + discriminant) / (2 * a)
        # print(t1, t2)

        if t1 >= 0 and t1 <= 1:
            return v_from + t1 * d

        if t2 >= 0 and t2 <= 1:
            return v_from + t2 * d
        return None

    # http://geomalgorithms.com/a02-_lines.html

    def line_point_dist(self, v_from: vec2, v_to: vec2, p: vec2) -> float:
        v = v_to - v_from
        w = p - v_from
        c1: float = dot(w, v)
        c2: float = dot(v, v)
        t: float = c1 / c2

        x = v_from + t * v
        return distance(p, x)

    def make_loop_square(self, g: Subgraph, u: vertex_t):
        path = EdgeAttr(u, u)
        # TODO
        path.points = [vec2()] * 4
        path.points[0] = self.angle_point(self.attr.loop_angle, u, vec2(1, -1))
        path.points[3] = self.angle_point(self.attr.loop_angle, u, vec2(1, 1))

        path.points[1] = vec2(
            self.pos(u).x + self.attr.node_size + self.attr.loop_size / 2,
            path.points[0].y,
        )
        path.points[2] = vec2(
            self.pos(u).x + self.attr.node_size + self.attr.loop_size / 2,
            path.points[3].y,
        )
        self.links.append(path)

    def angle_point(self, angle: float, u: vertex_t, dirs: vec2) -> vec2:
        x = dirs.x * self.attr.node_size * math.sin(to_radians(angle))
        y = dirs.y * self.attr.node_size * math.cos(to_radians(angle))
        return self.pos(u) + vec2(x, y)

    # TODO 找出哪里用到了 next

    def next(self, g: Subgraph, u: vertex_t) -> vertex_t:
        return next(iter(g.out_neighbours(u)))

    def prev(self, g: Subgraph, u: vertex_t) -> vertex_t:
        return next(iter(g.in_neighbours(u)))

    def calculate_port_shifted(self, u: vertex_t, dir: vec2) -> vec2:
        center = self.nodes[u].pos
        return self.edge_intersects(center, center + dir, center, self.nodes[u].size)

    def calculate_port_centered(self, u: vertex_t, dir: vec2) -> vec2:
        return self.nodes[u].pos + self.nodes[u].size * dir.normalized()

    def calculate_port_single(self, u: vertex_t, dir: vec2) -> vec2:
        return self.nodes[u].pos + vec2(0, sgn(dir.y) * self.nodes[u].size)

    def calculate_port_arctan(self, u: vertex_t, dir: vec2) -> vec2:
        angle: float = (1 / 2) * math.atan(dir.x / 256)
        x: float = self.nodes[u].size * math.sin(angle)
        y: float = self.nodes[u].size * math.cos(angle)
        return self.nodes[u].pos + vec2(x, sgn(dir.y) * y)
