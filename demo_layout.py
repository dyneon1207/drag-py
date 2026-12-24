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
    parser.add_argument("--output", default="shape-aware.svg")
    parser.add_argument("--png-output", default=None)
    parser.add_argument("--mode", choices=("default", "shape-aware"), default="shape-aware")
    args = parser.parse_args()

    graph = create_graph_from_file(args.input)
    layout = SugiyamaLayout(graph)
    if args.mode == "shape-aware":
        layout.reg_module(ShapeAwareLayering())

    layout.run()
    draw_svg_image(layout, DrawingOptions(), args.output)
    png_output = args.png_output or str(Path(args.output).with_suffix(".png"))
    cairosvg.svg2png(url=args.output, write_to=png_output)
    print(f"input={args.input}")
    print(f"output={args.output}")
    print(f"png_output={png_output}")
    print(f"dimensions={layout.dimensions()}")


if __name__ == "__main__":
    main()
