# coding: utf-8

from vec2 import vec2
from typing import Sequence, cast
from graph import EdgeAttr, NodeAttr
from layout import SugiyamaLayout
import math
from xml.sax.saxutils import escape
from crossing.path_ordering import _relative
from .DrawingOptions import DrawingOptions
from .SvgImage import SvgImage


def adjust_points_for_circles(points: Sequence[vec2], radius: float):
    if len(points) < 2:
        return points  # 如果点少于两个，直接返回原始列表

    adjusted_points = []
    n = len(points)
    for i in range(n - 1):
        start = points[i]
        end = points[i + 1]
        dx = end.x - start.x
        dy = end.y - start.y
        distance = math.sqrt(dx**2 + dy**2)
        if distance == 0:  # 避免除以0
            continue  # 相同的点不做处理，继续下一个点
        ux, uy = dx / distance, dy / distance
        if i == 0:  # 处理第一个点
            adjusted_start = vec2(start.x + ux * radius, start.y + uy * radius)
            adjusted_points.append(adjusted_start)
        if i < n - 2:  # 处理中间点到下一个点的圆心
            adjusted_points.append(end)
        else:  # 处理倒数第二个点到最后一个点的边缘
            adjusted_end = vec2(end.x - ux * radius, end.y - uy * radius)
            adjusted_points.append(adjusted_end)

    return adjusted_points


# -------------------------------------------------------------------------------------------------


def draw_edge(img: SvgImage, p: EdgeAttr, opts: DrawingOptions, arrow_size: float):
    # get the color
    color = opts.edge_colors.get((p.u, p.v), "black")
    print("绘制分支:", p.u, p.v, " ".join([str(p) for p in p.points]))

    # draw the lines
    img.draw_polyline(p.points, color, opts.edge_widths.get((p.u, p.v), 1))
    # HACK 张志龙的改动
    # radius = 15  # 这里要跟随图内节点的半径
    # adjusted_points = adjust_points_for_circles(p.points, radius)
    # img.draw_polyline(adjusted_points, color)

    # ---------------------------------------------------------------------------------------------
    # print('p.points',[f"{p.x},{p.y}" for p in p.points])
    # print('=-=-=-=-=-===========', p.points[-2], p.points[-1])
    # draw the arrow
    # TODO
    # p.points = [p if p is not None else vec2() for p in p.points]

    img.draw_arrow(p.points[-2], p.points[-1], arrow_size, color)
    if p.bidirectional:
        img.draw_arrow(p.points[1], p.points[0], arrow_size, color)


def draw_ordering(layout: SugiyamaLayout, filename: str, *, aspect=None):
    """Draw normalized order slots on a temporary grid, without assigning node positions."""
    image = SvgImage(vec2())

    def draw_component(h, rev, long_edges):
        graph = h.graph()
        span = 96 * (max(map(len, h.layers)) - 1)
        panel = SvgImage(vec2(span + 140, 100 * h.size()), 12)
        positions = {}
        for k, row in enumerate(h.layers):
            y = 100 * (h.size() - k) - 50
            panel.draw_text(vec2(26, y), f"L{k+1}", 19, "#60758a")
            for i, u in enumerate(row):
                positions[u] = vec2(96 + span * _relative(i, len(row)), y)

        chains = {(e.path[0], e.path[1]): e.path for e in long_edges}
        for u in positions:
            if graph.is_dummy_node(u):
                continue
            for v in graph.out_neighbours(u):
                path = chains.get((u, v), (u, v))
                points = adjust_points_for_circles([positions[w] for w in path], 23)
                color = "#344960"
                if rev.reversed.contains(u, v):
                    points.reverse()
                    color = "#c65b16"
                panel.draw_polyline(points, color, 2)
                panel.draw_arrow(points[-2], points[-1], 12, color)
                if rev.collapsed.contains(u, v):
                    panel.draw_arrow(points[1], points[0], 12, color)

        for u, point in positions.items():
            if graph.is_dummy_node(u):
                panel.draw_circle(point, 4, "#007fc5")
                continue
            try:
                label = graph.get_node_attr(u, "label")
            except KeyError:
                label = None
            panel.draw_circle(point, 23, "#142a40")
            panel.draw_text(point, escape(str(u if label is None else label)), 19, "#142a40")
        image.add_image(panel)
        print(f"layers={h.size()} crossings={h.count_crossings()} long_edges={len(long_edges)}")

    layout.run(order_only=draw_component)
    image.save(filename, aspect=aspect)


def draw_svg_image(layout: SugiyamaLayout, opts: DrawingOptions, filename: str, *, aspect=None):
    img = SvgImage(layout.dimensions(), opts.margin)
    node_count = layout.original_vertex_count

    arrow_size = 1 * layout.attribs().node_size
    for path in layout.edges():
        # print('ccccccccccccccccccc', path)
        draw_edge(img, path, opts, arrow_size)

    for o in layout.vertices():
        node = cast(NodeAttr, o)
        if node.u >= node_count:
            continue  # 虚拟节点不绘制
        try:
            original_id = layout.g.get_node_attr(node.u, "label")
        except KeyError:
            original_id = None
        default_label = str(original_id) if original_id is not None else str(node.u)
        label = opts.labels.get(node.u, default_label)
        color = opts.colors.get(node.u, "black")

        # print('绘制节点:', node.u, node.pos)
        img.draw_circle(node.pos, layout.attribs().node_size, color)
        img.draw_text(node.pos, label, opts.font_size, color)

    # 保存svg文件
    img.save(filename, aspect=aspect)
