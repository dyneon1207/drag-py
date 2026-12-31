# coding: utf-8

"""布局示例入口：读取边列表，运行布局并把结果绘制成 SVG 和 PNG。

使用方式和原 demo_layout.py 相同，只是配置集中到下面的常量中。
后续需要切换测试数据时，修改 INPUT_PATH 即可，例如：
    INPUT_PATH = "data/test.txt"
    INPUT_PATH = "测试数据/jc2.txt"
    INPUT_PATH = "测试数据/jc3.txt"
    INPUT_PATH = "data/1.txt"
"""

import json
import math
from math import ceil
from pathlib import Path

import cairosvg
from igraph import Graph as Digraph

from crossing.convexity import ellipse_factors
from positioning.CanvasConfig import BASE_UNIT, CanvasConfig, WIDE_X, WIDE_Y
from draw import DrawingOptions, draw_svg_image
from draw.svg_draw import draw_ordering
from graph import Graph
from layering import ShapeAwareLayering
from layout import Route1Config, SugiyamaLayout
from positioning.TurnConstrained import has_extra_turns


# ==================== 运行配置（修改这里后运行 pixi run run） ====================
# 测试数据文件；按需取消下一行注释并覆盖默认值。
# 原 main.py 记录的数据说明：
# 1.txt 遗传算法中的一个小图
# 2.txt 流体网络简化的图
# 3.txt 自己画的另一个复杂图
# 4.txt 拓扑数据3的
# 5.txt 拓扑数据4
# 6.txt
INPUT_PATH = "data/test.txt"
# INPUT_PATH = "测试数据/jc2.txt"
# INPUT_PATH = "测试数据/jc3.txt"
# INPUT_PATH = "data/1.txt"

# 输出 SVG 和 PNG 路径（相对仓库根目录），文件名自动跟随 INPUT_PATH 的文件名。
OUTPUT_SVG = f"out/{Path(INPUT_PATH).stem}.svg"
OUTPUT_PNG = f"out/{Path(INPUT_PATH).stem}.png"

# True：使用路线1的 ShapeAwareLayering；False：使用默认布局器。
USE_SHAPE_AWARE = True
# =================================================================================


def create_graph_from_file(filename, drop_isolated=True):
    raw_edges = []
    labeled = False
    with open(filename, "r") as file:
        for line in file:
            parts = line.strip().split()
            if len(parts) < 2:
                continue
            u_token, v_token = (
                (parts[1], parts[2]) if len(parts) >= 3 else (parts[0], parts[1])
            )
            try:
                edges = (int(u_token), int(v_token))
            except ValueError:
                labeled = True
                edges = (u_token, v_token)
            raw_edges.append(edges)

    if not labeled and drop_isolated:
        edges = raw_edges
        active = sorted({u for u, v in edges} | {v for u, v in edges})
        index = {u: i for i, u in enumerate(active)}
        g = Graph(Digraph(directed=True))
        for _ in active:
            g.add_node()
        for i, u in enumerate(active):
            g.set_node_attr(i, "label", u)
        for u, v in edges:
            g.add_edge(index[u], index[v], auto_create_nodes=False)
    elif not labeled:
        g = Graph(Digraph(directed=True))
        for u, v in raw_edges:
            g.add_edge(u, v)
    else:

        def label_key(token):
            text = str(token)
            if text[:1].lower() == "v" and text[1:].isdigit():
                return (0, int(text[1:]))
            return (1, text)

        active = sorted(
            {u for u, v in raw_edges} | {v for u, v in raw_edges}, key=label_key
        )
        index = {u: i for i, u in enumerate(active)}
        g = Graph(Digraph(directed=True))
        for _ in active:
            g.add_node()
        for i, token in enumerate(active):
            text = str(token)
            label = int(text[1:]) if text[:1].lower() == "v" and text[1:].isdigit() else token
            g.set_node_attr(i, "label", label)
        seen = set()
        for u, v in raw_edges:
            if (u, v) in seen:
                continue
            seen.add((u, v))
            g.add_edge(index[u], index[v], auto_create_nodes=False)
    return g


def zigzag_options(layout):
    # Rank changes predict continuity but cannot identify visible reversals.
    opts = DrawingOptions()
    for edge in layout.edges():
        if edge.u != edge.v and has_extra_turns(edge.points):
            key = (edge.u, edge.v)
            opts.edge_colors[key] = "red"
            opts.edge_widths[key] = 6
    return opts


def print_joint_rounds(report):
    rounds = report.get("turn_positioning", {}).get("joint", {}).get("rounds", [])
    for record in rounds:
        print(f"joint_round={record}")


def widescreen_canvas(demands, radius):
    """Reserve margins and node diameters outside the first-to-last layer span."""
    border = 2 * DrawingOptions().margin
    capacity = max(d["R"] / f for d, f in zip(demands, ellipse_factors(len(demands))))
    height = 2 * radius + border + 70 * (len(demands) - 1)
    unit = ceil(max(BASE_UNIT, height / WIDE_Y, (capacity + border) / WIDE_X))
    return CanvasConfig.fixed(WIDE_X * unit - border, WIDE_Y * unit - border - 2 * radius)


def write_arc_diagnostics(graph, components, output_path):
    reports = []

    def label(u):
        return graph.get_node_attr(u, "label")

    def original(pair):
        a, b = pair
        if graph.get_edge(a, b, directed=True) < 0 and graph.get_edge(b, a, directed=True) >= 0:
            a, b = b, a
        return [label(a), label(b)]

    for index, component in enumerate(components):
        tr = component.get("turn_positioning", {}).get("trust_region", {})
        report = tr.get("diagnostics")
        if not report and not tr.get("local"):
            continue
        report = report or {"thresholds": []}
        for group in report["thresholds"]:
            for branch in group["branches"]:
                branch["original_labels"] = original(branch["endpoints"])
                branch["neighbor_labels"] = [label(u) for u in branch["neighbors"]]
                branch["neighboring_labels"] = [original(p) for p in branch["neighboring_chains"]]
        local = tr.get("local")
        if local:
            for move in local["moves"]:
                move["original_labels"] = original(move["endpoints"])
        reports.append(dict(component=index, reweighted_l1=tr.get("reweighted_l1"),
                            local=local, **report))
    path = output_path.with_suffix(".diagnostics.json")
    path.write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"arc_diagnostics={path}")


def main(v2_input=None, cycle_removed=False, mark_zigzags=False, order_only=False, order_seconds=Route1Config.order_seconds):
    # 读取文件创建有向图
    input_path = v2_input or INPUT_PATH
    g = create_graph_from_file(input_path)
    if v2_input:
        mode = "cycle_removed" if cycle_removed else "strict"
        layout = SugiyamaLayout(g, route1_config=Route1Config(
            mode=mode, order_seconds=order_seconds, canvas_for_layers=widescreen_canvas,
            widescreen_margin=DrawingOptions().margin,
        ))
        output_path = Path("out") / f"{Path(input_path).stem}-v2.svg"
    else:
        layout = SugiyamaLayout(g)
        if USE_SHAPE_AWARE:
            layout.reg_module(ShapeAwareLayering())
        output_path = Path(OUTPUT_SVG)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    aspect = WIDE_X / WIDE_Y if v2_input else None
    size = {"output_width": BASE_UNIT * WIDE_X, "output_height": BASE_UNIT * WIDE_Y} if v2_input else {}
    if order_only:
        output_path = output_path.with_stem(output_path.stem + "-order")
        draw_ordering(layout, str(output_path), aspect=aspect)
        png_path = output_path.with_suffix(".png")
        cairosvg.svg2png(url=str(output_path), write_to=str(png_path), **size)
        print(f"output={output_path}\npng_output={png_path}")
        return
    layout.run()

    opts = DrawingOptions()
    if mark_zigzags:
        output_path = output_path.with_stem(output_path.stem + "-zigzags")
        opts = zigzag_options(layout)
        print(f"marked_branches={len(opts.edge_colors)}")
        for u,v in opts.edge_colors:
            print(f"marked_edge={g.get_node_attr(u, 'label')}->{g.get_node_attr(v, 'label')}")
    draw_svg_image(layout, opts, str(output_path), aspect=aspect)

    png_path = Path(OUTPUT_PNG) if OUTPUT_PNG and not v2_input else output_path.with_suffix(".png")
    png_path.parent.mkdir(parents=True, exist_ok=True)
    cairosvg.svg2png(url=str(output_path), write_to=str(png_path), **size)

    print(f"input={input_path}")
    if v2_input:
        print(f"mode=v2/{mode}")
        write_arc_diagnostics(g, layout.route1_components, output_path)
        for report in layout.route1_components:
            print(f"ordering={report['path_ordering']}")
            print(f"turn_positioning={report['turn_positioning']}")
            print_joint_rounds(report)
    else:
        print(f"mode={'shape-aware' if USE_SHAPE_AWARE else 'default'}")
    print(f"output={output_path}")
    print(f"png_output={png_path}")
    print(f"dimensions={layout.dimensions()}")
    print(f"conflicts={len(layout.conflicts)}")
    for conflict in layout.conflicts:
        print(f"conflict={conflict}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--v2", metavar="FILE", help="最长路径分层与通路连续性排序")
    parser.add_argument("--cycle-removed", action="store_true", help="含环输入仅做去环诊断")
    parser.add_argument("--order-seconds", type=float, default=Route1Config.order_seconds,
                        help="V2 每个连通分量的排序搜索时限（秒，默认 %(default)s）")
    drawing = parser.add_mutually_exclusive_group()
    drawing.add_argument("--mark-zigzags", action="store_true", help="按实际折线横坐标标红多次换向的分支")
    drawing.add_argument("--order-only", action="store_true", help="排序后按层内相对序号绘制折线，跳过定位和路由")
    args = parser.parse_args()
    if not math.isfinite(args.order_seconds) or args.order_seconds <= 0:
        parser.error("--order-seconds 必须是有限正数")
    if args.mark_zigzags and not args.v2:
        parser.error("--mark-zigzags 需要指定 --v2 FILE")
    if args.order_only and not args.v2:
        parser.error("--order-only 需要指定 --v2 FILE")
    if args.cycle_removed and not args.v2:
        parser.error("--cycle-removed 需要指定 --v2 FILE")
    main(args.v2, args.cycle_removed, args.mark_zigzags, args.order_only, args.order_seconds)
