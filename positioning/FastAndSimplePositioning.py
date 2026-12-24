# coding: utf-8

import math
from typing import Optional, Sequence
from stl4py import nth_element
from vec2 import vec2
from graph import Hierarchy, vertex_t, vertex_map, edge_set, NodeAttr, GraphAttr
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
    ):
        self.attr = attr
        self.nodes = nodes
        self.boxes = boxes
        self.target_aspect_ratio = target_aspect_ratio
        self.max_width_scale = max_width_scale
        self.min_layer_gap = min_layer_gap if min_layer_gap is not None else attr.layer_dist
        self.conflicts = []
        self.layer_y = []
        self.target_widths = []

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

    def layer_demand(self, h: Hierarchy) -> Sequence[dict]:
        """9.3: minimum readable width R_k for real and dummy objects in each layer."""

        radius = self.attr.node_size
        node_width = 2 * radius
        label_reserve = node_width
        arrow_reserve = radius
        gap_min = self.attr.node_dist
        border = self.attr.node_dist / 2
        g = h.graph()

        demands = []
        for layer in h.layers:
            ordered = sorted(layer, key=lambda u: h.get_pos(u))
            objects = [
                max(node_width, label_reserve, arrow_reserve)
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
    def layer_target_widths(
        y_positions: Sequence[float],
        width: float,
        height: float,
        minimums: Sequence[float] = None,
    ) -> Sequence[float]:
        """9.2: ellipse target width A_k at each layer y_k, clamped to R_k."""

        if height <= 0:
            values = [width] * len(y_positions)
        else:
            values = [
                width * math.sqrt(max(0.0, 1.0 - (2.0 * y / height - 1.0) ** 2))
                for y in y_positions
            ]
        if minimums is None:
            return values
        return [max(a_k, r_k) for a_k, r_k in zip(values, minimums)]

    def nonuniform_layer_y(
        self, h: Hierarchy, width: float, height: float, gap_min: float
    ) -> Sequence[float]:
        """4.3: choose y_k with y_1=0, y_h=H, gaps>=g0 and R_k<=A_k."""

        count = h.size()
        if count <= 1:
            return [0.0]
        if height < (count - 1) * gap_min:
            self.conflicts.append(
                {
                    "type": "height_infeasible",
                    "height": height,
                    "min_required": (count - 1) * gap_min,
                }
            )
            return [k * gap_min for k in range(count)]

        demands = self.layer_demand(h)
        equal_step = height / (count - 1)
        ys = [k * equal_step for k in range(count)]

        minimums = [demand["R"] for demand in demands]

        def overflows(positions):
            targets = self.layer_target_widths(positions, width, height, minimums)
            return [max(0.0, demands[k]["R"] - targets[k]) for k in range(count)]

        for _ in range(count):
            over = overflows(ys)
            k = max(range(count), key=lambda i: over[i])
            if over[k] <= 1e-6 or k == 0 or k == count - 1:
                break
            ratio = demands[k]["R"] / width if width > 0 else 1.0
            span = math.sqrt(max(0.0, 1.0 - min(1.0, ratio) ** 2))
            low = height * (1.0 - span) / 2.0
            high = height * (1.0 + span) / 2.0
            target = min(max(ys[k], low), high)
            upper = ys[k + 1] - ys[k] - gap_min
            lower = ys[k] - ys[k - 1] - gap_min
            delta = max(-lower, min(upper, (target - ys[k]) * 0.5))
            if abs(delta) <= 1e-6:
                break
            ys[k] += delta

        return ys

    def run(self, h: Hierarchy, origin: vec2) -> vec2:
        self.init_layout_objects(h)
        self.init(h)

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
        if self.target_aspect_ratio is not None and h.size() > 1:
            demands = self.layer_demand(h)
            natural_width = max((demand["R"] for demand in demands), default=2 * radius)
            # 9.7：间距达到偏好后停止继续拉伸，上限仍受 max_width_scale 约束
            scale = min(1.5, self.max_width_scale or 1.0)
            target_width = min(
                self.target_aspect_ratio * span, scale * natural_width
            )
            demands = self.layer_demand(h)
            self.layer_y = self.nonuniform_layer_y(
                h, target_width, span, self.min_layer_gap
            )
            self.target_widths = self.layer_target_widths(
                self.layer_y, target_width, span, [d["R"] for d in demands]
            )
            layer_centers = [radius + y for y in self.layer_y]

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

    def lexicographic_optimize(
        self,
        h: Hierarchy,
        demands: Sequence[dict],
        target_widths: Sequence[float],
        center: float,
    ) -> None:
        """9.7: hard-constrained projection plus virtual-node layer order search."""

        g = h.graph()
        radius = self.attr.node_size
        min_gap = self.attr.node_dist
        real_nodes = {u for u in g.get_all_nodes() if not g.is_dummy_node(u)}
        real_by_layer = [
            [u for u in layer if not g.is_dummy_node(u)] for layer in h.layers
        ]
        q_by_node = {
            u: q
            for demand in demands
            for u, q in zip(demand["objects"], demand["q"])
        }
        chains = []
        for u in g.get_all_nodes():
            if g.is_dummy_node(u):
                continue
            for v in g.out_neighbours(u):
                chain = [u]
                cur = u
                while g.is_dummy_node(v):
                    chain.append(v)
                    cur = v
                    v = next(iter(g.out_neighbours(cur)))
                chain.append(v)
                if len(chain) > 2:
                    chains.append(chain)
        chain_segments = []
        for chain in chains:
            start, end = chain[0], chain[-1]
            span = h.get_rank(end) - h.get_rank(start)
            segments = []
            for i in range(len(chain) - 1):
                lo_rank = min(h.get_rank(chain[i]), h.get_rank(chain[i + 1]))
                hi_rank = max(h.get_rank(chain[i]), h.get_rank(chain[i + 1]))
                centers = [
                    r
                    for rk in range(lo_rank, hi_rank + 1)
                    for r in real_by_layer[rk]
                    if r not in (start, end)
                ]
                segments.append((chain[i], chain[i + 1], centers))
            t_values = [
                (h.get_rank(d) - h.get_rank(start)) / span for d in chain[1:-1]
            ]
            chain_segments.append((chain, span, segments, t_values))

        bulges = []
        for chain, span, segments, t_values in chain_segments:
            u_x = self.nodes[chain[0]].pos.x
            v_x = self.nodes[chain[-1]].pos.x
            outward = 1.0 if (u_x + v_x) / 2 >= center else -1.0
            bulges.append(outward * 0.15 * abs(v_x - u_x))

        def arc_x(u_x, v_x, t, bulge):
            mid = (u_x + v_x) / 2
            ctrl = mid + bulge
            return (1 - t) ** 2 * u_x + 2 * t * (1 - t) * ctrl + t**2 * v_x

        def arc_targets():
            targets = {}
            for c_idx, (chain, span, segments, t_values) in enumerate(
                chain_segments
            ):
                u_x = self.nodes[chain[0]].pos.x
                v_x = self.nodes[chain[-1]].pos.x
                for dummy, t in zip(chain[1:-1], t_values):
                    targets[dummy] = arc_x(u_x, v_x, t, bulges[c_idx])
            return targets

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
            a_k = float(target_widths[layer_idx])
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
            if len(layer) > 1:
                # 9.7 优先级3：两侧对象继续贴合目标椭圆宽度，弧线目标只作内侧修正
                boundary_weight = 8.0
                w0 = weights[0]
                weights[0] = w0 + boundary_weight
                ys[0] = (ys[0] * w0 + lo * boundary_weight) / weights[0]
                wn = weights[-1]
                weights[-1] = wn + boundary_weight
                ys[-1] = (ys[-1] * wn + hi * boundary_weight) / weights[-1]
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
            targets = arc_targets()
            for layer_idx in range(h.size()):
                project_layer(layer_idx, targets)

        crossing_weight = 16.0 * min_gap

        def score() -> float:
            penetration = 0.0
            detour = 0.0
            curvature = 0.0
            pos = {u: self.nodes[u].pos for u in g.get_all_nodes()}
            for c_idx, (chain, span, segments, t_values) in enumerate(
                chain_segments
            ):
                start, end = chain[0], chain[-1]
                u_x = pos[start].x
                v_x = pos[end].x
                bulge = bulges[c_idx]
                for a_id, b_id, centers in segments:
                    penetration += self._segment_node_penetration(
                        pos[a_id],
                        pos[b_id],
                        [pos[r] for r in centers],
                        radius,
                    )
                xs = [u_x] + [pos[d].x for d in chain[1:-1]] + [v_x]
                for i, t in enumerate(t_values):
                    detour += abs(xs[i + 1] - arc_x(u_x, v_x, t, bulge))
                for i in range(1, len(xs) - 1):
                    curvature += abs(xs[i + 1] - 2 * xs[i] + xs[i - 1])
            crossings = h.count_crossings()
            return (
                10.0 * penetration
                + detour
                + 2.0 * curvature
                + crossing_weight * crossings
            )

        for _ in range(4):
            project_all()

        for _ in range(2):
            best_score = score()
            accepted = False
            for layer_idx in range(h.size()):
                layer = h.layers[layer_idx]
                i = 0
                while i < len(layer) - 1:
                    if layer[i] in real_nodes and layer[i + 1] in real_nodes:
                        i += 1
                        continue
                    old_order = list(layer)
                    old_x = {u: self.nodes[u].pos.x for u in layer}
                    layer[i], layer[i + 1] = layer[i + 1], layer[i]
                    h.update_all_nodes_pos()
                    project_layer(layer_idx, arc_targets())
                    candidate = score()
                    if candidate < best_score - 1e-6:
                        best_score = candidate
                        accepted = True
                    else:
                        h.layers[layer_idx] = old_order
                        layer = old_order
                        for u, x in old_x.items():
                            self.nodes[u].pos.x = x
                        h.update_all_nodes_pos()
                    i += 1
            for _ in range(2):
                project_all()
            if not accepted:
                break

        for demand, layer in zip(demands, h.layers):
            demand["objects"] = list(layer)
            demand["q"] = [q_by_node[u] for u in layer]
        h.update_all_nodes_pos()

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
        for idx, (layer, target) in enumerate(zip(h.layers, target_widths)):
            demand = demands[idx]
            ordered = demand["objects"]
            qs = demand["q"]
            if not ordered:
                continue
            a_k = float(target)
            s_k = a_k - demand["R"]
            if s_k < 0:
                self.conflicts.append(
                    {
                        "type": "horizontal_capacity",
                        "layer": idx,
                        "A_k": a_k,
                        "R_k": demand["R"],
                        "overflow": -s_k,
                    }
                )
                s_k = 0.0
            gap = demand["g_min"] + (s_k / (len(ordered) - 1) if len(ordered) > 1 else 0.0)
            occupied = (
                demand["b_left"]
                + demand["b_right"]
                + sum(qs)
                + gap * max(0, len(qs) - 1)
            )
            x = center - occupied / 2 + demand["b_left"]
            for u, q in zip(ordered, qs):
                self.nodes[u].pos.x = x + q / 2
                x += q + gap

        self.lexicographic_optimize(h, demands, target_widths, center)

        lefts = [
            self.nodes[u].pos.x - self.boxes[u].center.x
            for u in g.get_all_nodes()
        ]
        shift = origin_x - min(lefts, default=origin_x)
        if shift:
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
        # DOTO
        real_nodes = list(range(187))  # 真实节点的范围是0到99
        # real_nodes = list(range(28))
        for i in range(len(cross_edge)):

            if cross_edge[i] not in real_nodes:  # 如果节点是虚拟的

                if i % 2 == 0:  # 如果节点在奇数位
                    j = h.g.in_neighbours(cross_edge[i])

                    while j[0] not in real_nodes:
                        j = h.g.in_neighbours(j[0])
                    cross_edge[i] = j[0]  # 找到上一个真实节点并替换掉虚拟节点
                else:  # 如果节点在偶数位
                    j = h.g.out_neighbours(cross_edge[i])
                    while j[0] not in real_nodes:
                        j = h.g.out_neighbours(j[0])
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
