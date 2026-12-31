"""Export independent contour candidates without running sorting or positioning."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

import cairosvg

from cycle import DfsCycleRemoval
from graph import Subgraph
from graph.ContourRegions import Branch, find_regions, region_hierarchy, select_forest
from layering import LpmLayering
from main import create_graph_from_file


def read_case(source, cycle_removed=False):
    graph = create_graph_from_file(source)
    if not cycle_removed and not graph.g.is_dag():
        raise ValueError("输入含环，请明确指定 --cycle-removed")
    g = Subgraph(graph)
    DfsCycleRemoval().run(g)
    h = LpmLayering().run(g)
    ranks = {g.get_node_attr(v, "label"): k for k, row in enumerate(h.layers) for v in row}
    lines = [(n, *line.split()) for n, line in enumerate(source.read_text(encoding="utf-8-sig").splitlines(), 1)
             if line.strip()]
    if any(len(row) != 4 for row in lines):
        raise ValueError("每行应包含分支编号、起点、终点")
    counts = Counter(line[1] for line in lines)
    edges = [Branch(key if counts[key] == 1 else f"{key}@{n}",
                    int(a.removeprefix("v")), int(b.removeprefix("v")))
             for n, key, a, b in lines]
    if len({e.key for e in edges}) != len(edges):
        raise ValueError("分支编号与行号后缀冲突")
    return ranks, edges


def write_tables(base, ranks, edges, regions, hierarchy):
    with base.with_name(base.name + "-hierarchy.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        out = csv.writer(stream)
        out.writerow(["候选", "包含深度", "直接父数", "直接父区域", "直接子区域",
                      "部分共享分支的区域数", "仅共享端点", "其他共享节点", "节点不相交"])
        for name, row in sorted(hierarchy.items(), key=lambda pair: pair[1]["level"]):
            out.writerow(["R" + name, row["level"], len(row["parents"]), " ".join("R" + k for k in row["parents"]),
                          " ".join("R" + k for k in row["children"]), row["overlap"], row["endpoint"],
                          row["shared"], row["disjoint"]])
    by_key = {e.key: e for e in edges}
    with base.with_suffix(".csv").open("w", newline="", encoding="utf-8-sig") as stream:
        out = csv.writer(stream)
        out.writerow(["起点", "终点", "起层", "止层", "跨层数", "内部实节点数", "区域分支数",
                      "外接数", "内部实节点", "区域分支", "入口分支", "出口分支", "外接分支", "内部节点外接", "端点旁接"])
        for r in regions:
            side = [k for k in r.external if {by_key[k].source, by_key[k].target} & {r.start, r.end}]
            out.writerow([r.start, r.end, ranks[r.start]+1, ranks[r.end]+1, r.span,
                          len(r.interior), len(r.branches), len(r.external),
                          " ".join(map(str, r.interior)), " ".join(r.branches),
                          " ".join(r.incoming), " ".join(r.outgoing), " ".join(r.external),
                          " ".join(k for k in r.external if k not in side), " ".join(side)])
    with base.with_name(base.name + "-edges.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        out = csv.writer(stream)
        out.writerow(["分支", "原起点", "原终点", "分层时反向"])
        for e in edges:
            out.writerow([e.key, e.source, e.target, int(ranks[e.source] > ranks[e.target])])

COLORS = ("#c83428", "#006ea5", "#008369", "#8b48b7")


def write_forest(base, regions, forest):
    groups = {f"{r.start}-{r.end}": r for r in regions}
    with base.with_suffix(".csv").open("w", newline="", encoding="utf-8-sig") as stream:
        out = csv.writer(stream)
        out.writerow(["子网", "深度", "父子网", "直接子网", "跨度", "区域分支数",
                      "内部节点外接数", "端点旁接数", "区域分支", "颜色"])
        for key, row in forest.items():
            r = groups[key]
            out.writerow(["R" + key, row["level"], "R" + row["parent"] if row["parent"] else "",
                          " ".join("R" + k for k in row["children"]), r.span, len(r.branches),
                          row["inner"], row["side"], " ".join(r.branches), row["color"]])

    # Preorder keeps each subtree contiguous, even when it has many levels.
    width = 270 + 28 * max((d["level"] for d in forest.values()), default=1)
    height = 60 + len(forest) * 36
    chart = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
             f'viewBox="0 0 {width} {height}" font-family="Arial,sans-serif">'
             f'<rect width="100%" height="100%" fill="#fafbfd"/>',
             f'<text x="18" y="27" font-size="17" fill="#243651">{base.stem} · {len(forest)}</text>']
    locations = {}
    pending = [k for k in reversed(forest) if forest[k]["parent"] is None]
    while pending:
        key = pending.pop()
        row = forest[key]
        x, y = 28 * row["level"], 54 + 36 * len(locations)
        locations[key] = x, y
        if row["parent"]:
            px, py = locations[row["parent"]]
            chart.append(f'<path d="M{px} {py+8} V{y} H{x-8}" fill="none" stroke="#92a5b4"/>')
        chart.append(f'<circle cx="{x}" cy="{y}" r="7" fill="{row["color"]}"/>'
                     f'<text x="{x+16}" y="{y+5}" font-size="15" fill="#142d47">R({key.replace("-", ", ")})</text>'
                     f'<text x="{width-108}" y="{y+5}" font-size="14" fill="#486176">'
                     f'D{row["level"]} · h={groups[key].span}</text>')
        pending.extend(reversed(row["children"]))
    chart.append("</svg>")
    base.with_name(base.name + "-tree.svg").write_text("".join(chart), encoding="utf8")


def depth_color(level):
    from colorsys import hls_to_rgb
    rgb = hls_to_rgb(((level - 1) * 137.508 + 215) % 360 / 360, .39, .76)
    return "#" + "".join(f"{round(c * 255):02x}" for c in rgb)


def boundary_tables(base, groups, forest, ranks, xy, pairs, paths):
    from graph.ContourBoundaries import boundaries, shared_arc_conflicts

    # Reconstruct the existing dummy positions; a rendered parallel bundle has one track.
    layers = [[] for _ in range(max(ranks.values()) + 1)]
    x = {}
    for v, (cx, _) in xy.items():
        layers[ranks[v]].append(v)
        x[v] = cx
    tracks = {}
    for (a, b), (line, _) in paths.items():
        points = line.get("points").split()
        start, end = sorted((a, b), key=ranks.get)
        if start != a:
            points.reverse()
        if len(points) != ranks[end] - ranks[start] + 1:
            raise ValueError(f"分支 {a}-{b} 的折点数与跨度不符")
        chain = [start]
        for k, token in enumerate(points[1:-1], ranks[start]+1):
            dummy = f"{a}-{b}@{k+1}"
            x[dummy] = float(token.split(",")[0])
            layers[k].append(dummy)
            chain.append(dummy)
        tracks[a, b] = chain + [end]
    for row in layers:
        row.sort(key=x.get)
        if len({x[v] for v in row}) != len(row):
            raise ValueError("同层节点横坐标重合，无法推断顺序")
    details = boundaries(groups, forest, layers, {k: tracks[p] for k, p in pairs.items()})
    planning = {}
    file = base.with_name(base.name + "-boundaries")
    with file.with_suffix(".csv").open("w", encoding="utf-8-sig", newline="") as stream:
        out = csv.writer(stream)
        out.writerow(["子网", "直接父区域", "最近严格祖先", "状态", "漏包总次数", "单层最大漏包数",
                      "夹入外部点的层", "左路实节点", "右路实节点", "左路分支", "右路分支",
                      "继承分支及归属", "待优化侧"])
        for name, row in details.items():
            cost = row["cost"]
            status = "严格双边界" if cost == 0 else "无保序双通路" if cost is None else "内缩通路对"
            def real(side):
                return " ".join(str(v) for v in row[side + "_path"] if v in xy)

            parent = forest[name]["parent"]
            out.writerow(["R"+name, "R"+parent if parent else "", "R"+row["parent"] if row["parent"] else "",
                          status, cost, row["peak"],
                          " ".join(map(str, row["holes"])), real("left"), real("right"),
                          " ".join(row["left"]), " ".join(row["right"]),
                          " ".join(f"{e}:R{p}" for e, p in sorted(row["inherited"].items())),
                          " ".join(row["active"])])
            if row["active"]:
                planning[name] = row
            forest[name]["boundary"] = dict(status=status, cost=cost, holes=row["holes"],
                                             active=row["active"], inherited=row["inherited"])
    file.with_suffix(".json").write_text(json.dumps(planning, indent=2), encoding="utf8")
    conflicts = base.with_name(base.name + "-arc-incompatibility.csv")
    with conflicts.open("w", encoding="utf-8-sig", newline="") as stream:
        out = csv.writer(stream)
        out.writerow(["区域一", "侧一", "区域二", "侧二", "共享段起", "共享段止", "同层点一",
                      "同层点二", "可分离实节点", "共享层段数", "共同节点数"])
        for *pair, cuts, segments, nodes in shared_arc_conflicts(details):
            out.writerow([*pair, " ".join(map(str, cuts)), segments, nodes])
    return details


def annotate(svg, base, ranks, edges, regions, highlights, hierarchy, forest=None):
    """Use SVG coordinates only after topology identification, for display."""
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    root = ET.parse(svg).getroot()
    panel = root.find("{*}g")
    xy = {int(t.text): (float(t.get("x")), float(t.get("y")))
          for t in panel.findall("{*}text")}
    levels = sorted({y for _, y in xy.values()}, reverse=True)
    if xy.keys() != ranks.keys() or any(levels.index(y) != ranks[v] for v, (_, y) in xy.items()):
        raise ValueError("SVG 节点或层号与输入不符")

    def nearest(token):
        x, y = map(float, token.split(","))
        return min(xy, key=lambda v: (xy[v][0]-x)**2 + (xy[v][1]-y)**2)

    pairs = {e.key: (e.source, e.target) for e in edges}
    paths = {}
    for line, arrow in zip(panel, list(panel)[1:]):
        if not line.tag.endswith("}polyline"):
            continue
        points = line.get("points").split()
        pair = nearest(points[0]), nearest(points[-1])
        if pair in paths or not arrow.tag.endswith("}polygon"):
            raise ValueError("无法唯一匹配 SVG 分支")
        paths[pair] = line, arrow
    if paths.keys() != set(pairs.values()):
        raise ValueError("SVG 分支与输入不符")

    groups = {f"{r.start}-{r.end}": r for r in regions}
    palette = {}
    for name, color in zip(highlights, COLORS, strict=False):
        for key in groups[name].branches:
            pair = pairs[key]
            if pair in palette and palette[pair] != color:
                raise ValueError("总览选区共享分支，请分别查看")
            palette[pair] = color
    if forest is not None:
        # Breadth-first order gives each shared line the deepest selected color.
        for name, row in forest.items():
            for key in groups[name].branches:
                palette[pairs[key]] = row["color"]
    for i, (pair, (line, arrow)) in enumerate(paths.items()):
        color = palette.get(pair, "#7e8997")
        line.attrib.update(stroke=color, id=f"p{i}")
        line.set("stroke-width", "10" if pair in palette else "2.5")
        arrow.attrib.update(stroke=color, fill=color, id=f"a{i}")
    for node in panel.findall("{*}circle"):
        node.set("stroke-width", "2")
    text = ET.tostring(root, encoding="unicode")
    base.with_suffix(".svg").write_text(text, encoding="utf8")
    cairosvg.svg2png(bytestring=text.encode(), write_to=str(base.with_suffix(".png")),
                     output_width=1920, output_height=2304)

    index = {pair: i for i, pair in enumerate(paths)}
    def numbers(keys):
        return sorted({index[pairs[key]] for key in keys})
    if forest is not None:
        details = boundary_tables(base, groups, forest, ranks, xy, pairs, paths)
        for name, row in details.items():
            forest[name]["boundary"].update(left=numbers(row["left"]), right=numbers(row["right"]),
                                             shared=numbers(row["inherited"]))
    items = {key: [numbers(r.branches), numbers(r.external), len(r.branches),
                   len(r.external), len(r.interior), r.span] for key, r in groups.items()}
    page = Path(__file__).with_name("contour_regions.html").read_text(encoding="utf8")
    page = page.replace("<!--graph-->", text).replace("/*regions*/", json.dumps(items))
    page = page.replace("/*hierarchy*/", json.dumps(hierarchy))
    page = page.replace("/*forest*/", json.dumps(forest))
    page = page.replace("/*examples*/", json.dumps(dict(zip(highlights, COLORS))))
    base.with_suffix(".html").write_text(page, encoding="utf8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--cycle-removed", action="store_true")
    parser.add_argument("--svg", type=Path)
    parser.add_argument("--highlight", nargs="*", default=[], help="总览选区，如 290-300")
    parser.add_argument("--forest", action="store_true", help="按跨度优先递归选择并按深度着色")
    args = parser.parse_args()
    if args.forest and args.highlight:
        parser.error("--forest 按深度着色，不能同时指定 --highlight")
    ranks, edges = read_case(args.source, args.cycle_removed)
    regions = list(find_regions(ranks, edges))
    base = Path("out", args.source.stem + "-regions")
    base.parent.mkdir(exist_ok=True)
    forest = None
    if args.forest:
        base = base.with_name(args.source.stem + "-forest")
        forest = select_forest(regions, edges)
        for row in forest.values():
            row["color"] = depth_color(row["level"])
        write_forest(base, regions, forest)
        regions = [r for r in regions if f"{r.start}-{r.end}" in forest]
        hierarchy = {}
    else:
        hierarchy = region_hierarchy(regions)
        write_tables(base, ranks, edges, regions, hierarchy)
    if args.svg:
        if len(args.highlight) > len(COLORS):
            parser.error("总览最多同时标注四种颜色")
        annotate(args.svg, base, ranks, edges, regions, args.highlight, hierarchy, forest)
    print(f"{base}: {len(regions)} regions, {sum(not r.external for r in regions)} closed")


if __name__ == "__main__":
    main()
