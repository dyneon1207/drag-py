from typing import List
import math
from typing import Sequence
from svg_f import svg_image
from graph import Graph, EdgeAttr, vertex_t
from layout import SugiyamaLayout
from vec2 import vec2
# class DrawingOptions:
from typing import Dict, Tuple


class DrawingOptions:
    def __init__(self):
        self.labels: Dict[vertex_t, str] = {}
        self.colors: Dict[vertex_t, str] = {}
        self.edge_colors: Dict[Tuple[vertex_t, vertex_t], str] = {}
        self.font_size = 24  # 里面编号的大小
        self.margin = 10
        self.use_labels = True

    @staticmethod
    def from_colors(colors: Dict[vertex_t, str]):
        opts = DrawingOptions()
        opts.colors = colors
        return opts

# ---------------------------------------------------------------------------------------------------
# class vec2:
#     def __init__(self, x, y):
#         self.x = x
#         self.y = y


class Vec2:
    def __init__(self, x: float, y: float):
        self.x = x
        self.y = y


class Vec2:
    def __init__(self, x: float, y: float):
        self.x = x
        self.y = y


class Vec2:
    def __init__(self, x: float, y: float):
        self.x = x
        self.y = y


def adjust_points_for_circles(points: Sequence[vec2], radius: float) -> List[Vec2]:
    if len(points) < 2:
        return points  # 如果点少于两个，直接返回原始列表

    adjusted_points = []
    n = len(points)
    for i in range(n - 1):
        start = points[i]
        end = points[i + 1]
        dx = end.x - start.x
        dy = end.y - start.y
        distance = math.sqrt(dx ** 2 + dy ** 2)
        if distance == 0:  # 避免除以0
            continue  # 相同的点不做处理，继续下一个点
        ux, uy = dx / distance, dy / distance
        if i == 0:  # 处理第一个点
            adjusted_start = Vec2(start.x + ux * radius, start.y + uy * radius)
            adjusted_points.append(adjusted_start)
        if i < n - 2:  # 处理中间点到下一个点的圆心
            adjusted_points.append(end)
        else:  # 处理倒数第二个点到最后一个点的边缘
            adjusted_end = Vec2(end.x - ux * radius, end.y - uy * radius)
            adjusted_points.append(adjusted_end)

    return adjusted_points


# def adjust_points_for_circles(points: Sequence[vec2], radius: float) -> Sequence[vec2]:
#     print('points',points)
#     """调整点，使得折线连接到圆的边缘而不是圆心"""
#     if len(points) < 2:
#         return points  # 如果点少于两个，直接返回原始列表

#     adjusted_points = []
#     for i in range(len(points) - 1):
#         start = points[i]
#         end = points[i + 1]
#         dx = end.x - start.x
#         dy = end.y - start.y
#         distance = math.sqrt(dx ** 2 + dy ** 2)
#         if distance == 0:  # 避免除以0
#             adjusted_points.append(start)
#             continue
#         ux, uy = dx / distance, dy / distance
#         adjusted_start = vec2(start.x + ux * radius, start.y + uy * radius)
#         adjusted_end = vec2(end.x - ux * radius, end.y - uy * radius)
#         adjusted_points.append(adjusted_start)
#         if i == len(points) - 2:  # 最后一对点
#             adjusted_points.append(adjusted_end)

#     return adjusted_points
# -------------------------------------------------------------------------------------------------
def draw_edge(img: svg_image, p: EdgeAttr, opts: DrawingOptions, arrow_size: float):
    # get the color
    color = opts.edge_colors.get((p.u, p.v), "black")

    # draw the lines

    # img.draw_polyline(p.points, color)
    radius = 15
    adjusted_points = adjust_points_for_circles(p.points, radius)
    img.draw_polyline(adjusted_points, color)
# ---------------------------------------------------------------------------------------------
    # print('p.points',[f"{p.x},{p.y}" for p in p.points])
    # print('=-=-=-=-=-===========', p.points[-2], p.points[-1])
    # draw the arrow
    # TODO
    # p.points = [p if p is not None else vec2() for p in p.points]

    img.draw_arrow(p.points[-2],
                   p.points[-1], arrow_size, color)
    if p.bidirectional:
        img.draw_arrow(p.points[1], p.points[0], arrow_size, color)


def draw_svg_image_layout(layout: SugiyamaLayout, opts: DrawingOptions) -> svg_image:
    img = svg_image(layout.dimensions(), opts.margin)

    for node in layout.vertices():
        label = opts.labels.get(node.u, str(node.u))
        color = opts.colors.get(node.u, "black")
        try:
            if int(label) > 188:  # 154
                continue  # 跳过当前循环迭代
        except ValueError:
            pass  # label 不是数字，继续绘制

        img.draw_circle(node.pos, layout.attribs().node_size, color)
        img.draw_text(node.pos, label, opts.font_size, color)

    arrow_size = 0.4 * layout.attribs().node_size
    for path in layout.edges():
        # print('ccccccccccccccccccc', path)
        draw_edge(img, path, opts, arrow_size)

    return img


def draw_svg_image(g: Graph, opts: DrawingOptions) -> svg_image:
    layout = SugiyamaLayout(g, attrs=None)

    return draw_svg_image_layout(layout, opts)


def draw_svg_file(filename, g: Graph, opts: DrawingOptions):
    img = draw_svg_image(g, opts)
    img.save(filename)
