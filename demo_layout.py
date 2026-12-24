# coding: utf-8

"""Generate an SVG layout from an edge-list topology file."""

import argparse
from pathlib import Path

import cairosvg

from draw import DrawingOptions, draw_svg_image
from layering import ShapeAwareLayering
from layout import SugiyamaLayout
from main import create_graph_from_file


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="data/test.txt")
    parser.add_argument("--output", default="out/shape-aware.svg")
    parser.add_argument("--png-output", default=None)
    parser.add_argument("--mode", choices=("default", "shape-aware"), default="shape-aware")
    args = parser.parse_args()

    graph = create_graph_from_file(args.input)
    layout = SugiyamaLayout(graph)
    if args.mode == "shape-aware":
        layout.reg_module(ShapeAwareLayering())

    layout.run()
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    draw_svg_image(layout, DrawingOptions(), args.output)
    png_path = Path(args.png_output) if args.png_output else output_path.with_suffix(".png")
    png_path.parent.mkdir(parents=True, exist_ok=True)
    png_output = str(png_path)
    cairosvg.svg2png(url=args.output, write_to=png_output)
    print(f"input={args.input}")
    print(f"output={args.output}")
    print(f"png_output={png_output}")
    print(f"dimensions={layout.dimensions()}")
    print(f"conflicts={len(layout.conflicts)}")
    for conflict in layout.conflicts:
        print(f"conflict={conflict}")


if __name__ == "__main__":
    main()
