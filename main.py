# coding: utf-8

"""布局示例入口：读取边列表，运行布局并把结果绘制成 SVG 和 PNG。

使用方式和原 demo_layout.py 相同，只是配置集中到下面的常量中。
后续需要切换测试数据时，修改 INPUT_PATH 即可，例如：
    INPUT_PATH = "data/test.txt"
    INPUT_PATH = "测试数据/jc2.txt"
    INPUT_PATH = "测试数据/jc3.txt"
    INPUT_PATH = "data/1.txt"
"""

from pathlib import Path

import cairosvg
from igraph import Graph as Digraph

from draw import DrawingOptions, draw_svg_image
from graph import Graph
from layering import ShapeAwareLayering
from layout import SugiyamaLayout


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


def main():
    # 读取文件创建有向图
    g = create_graph_from_file(INPUT_PATH)
    layout = SugiyamaLayout(g)
    if USE_SHAPE_AWARE:
        layout.reg_module(ShapeAwareLayering())
    layout.run()

    output_path = Path(OUTPUT_SVG)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    draw_svg_image(layout, DrawingOptions(), str(output_path))

    png_path = Path(OUTPUT_PNG) if OUTPUT_PNG else output_path.with_suffix(".png")
    png_path.parent.mkdir(parents=True, exist_ok=True)
    cairosvg.svg2png(url=str(output_path), write_to=str(png_path))

    print(f"input={INPUT_PATH}")
    print(f"mode={'shape-aware' if USE_SHAPE_AWARE else 'default'}")
    print(f"output={output_path}")
    print(f"png_output={png_path}")
    print(f"dimensions={layout.dimensions()}")
    print(f"conflicts={len(layout.conflicts)}")
    for conflict in layout.conflicts:
        print(f"conflict={conflict}")


if __name__ == "__main__":
    main()
