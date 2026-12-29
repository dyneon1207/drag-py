# coding: utf-8

from vec2 import vec2
from typing import Sequence


class SvgImage:
    def __init__(self, size: vec2, margin: float = 0):
        self.m_size = size
        self.m_margin = margin
        self.m_data = []

    def draw_polyline(self, points: Sequence[vec2], color: str = "black", width: float = 1):
        if any(p is None for p in points):
            return
        points_str = " ".join([f"{p.x},{p.y}" for p in points])
        style = '' if width == 1 else f' stroke-width="{width}" stroke-linejoin="round"'
        self.m_data.append(
            f'<polyline points="{points_str}" stroke="{color}"{style} fill="none" />'
        )

    def draw_circle(self, center: vec2, r: float, color: str = "black"):
        cx, cy = center.x, center.y
        self.m_data.append(
            f'<circle cx="{cx}" cy="{cy}" r="{r}" stroke="{color}" stroke-width="1" fill="white" />'
        )

    def draw_text(self, pos: vec2, text: str, size: float, color: str = "black"):
        x, y = pos.x, pos.y
        self.m_data.append(
            f'<text x="{x}" y="{y}" fill="{color}" dominant-baseline="middle" text-anchor="middle" font-size="{size}" font-family="Times,serif">{text}</text>'
        )

    def draw_polygon(self, points: Sequence[vec2], color: str = "black"):
        points_str = " ".join([f"{p.x},{p.y}" for p in points])
        self.m_data.append(
            f'<polygon points="{points_str}" stroke="{color}" fill="{color}" />'
        )

    def draw_arrow(self, from_: vec2, to: vec2, size: float, color: str = "black"):
        direction = to - from_
        if direction.magnitude() == 0:
            return

        direction = direction.normalized()
        backward = -direction
        base = to + size * backward
        side = size * 0.5 * direction.rotate(90)
        self.draw_polygon([to, base + side, base - side], color)

    def add_image(self, img: "SvgImage"):
        self.m_data.append(
            f"<g transform='translate({self.m_size.x + img.m_margin}, {img.m_margin})'>"
        )
        self.m_data.extend(img.m_data)
        self.m_data.append("</g>")
        self.m_size = vec2(
            self.m_size.x + img.m_size.x + 2 * img.m_margin,
            max(self.m_size.y, img.m_size.y + 2 * img.m_margin),
        )

    def save(self, filename: str, *, aspect=None):
        with open(filename, "w") as file:
            w = self.m_size.x + 2 * self.m_margin
            h = self.m_size.y + 2 * self.m_margin

            dx = dy = self.m_margin
            if aspect:
                # Center multiple components or a diagnostic grid without stretching.
                outer_w, outer_h = max(w, h * aspect), max(h, w / aspect)
                dx += (outer_w - w) / 2
                dy += (outer_h - h) / 2
                w, h = outer_w, outer_h

            file.write("<svg xmlns='http://www.w3.org/2000/svg'\n")
            # \t 转义字符，表示一个制表符（tab）
            file.write(f"\twidth='{w}pt' height='{h}pt'\n")
            file.write(f"\tviewBox='0 0 {w} {h}'>\n")

            # draw a background polygon
            file.write("<polygon fill='white' stroke='transparent' ")
            file.write(f"points='0,0 0,{h} {w},{h} {w},0'/>\n")

            file.write(f"<g transform='translate({dx}, {dy})'>\n")
            file.write("\n".join(self.m_data))
            file.write("\n")
            file.write("</g>\n")
            file.write("</svg>\n")


class svg_file:
    def __init__(self, filename: str):
        self.m_file = open(filename, "w")
        self.m_file.write("<svg xmlns='http://www.w3.org/2000/svg'>\n")
        self.m_size = vec2()

    def __del__(self):
        self.m_file.write("</svg>\n")
        self.m_file.close()

    def add_image(self, img: SvgImage):
        self.m_file.write(
            f"<g transform='translate({self.m_size.x + img.m_margin}, {img.m_margin})'>\n"
        )
        self.m_file.write("\n".join(img.m_data))
        self.m_file.write("</g>\n")
        self.m_size = vec2(
            self.m_size.x + img.m_size.x + 2 * img.m_margin,
            max(self.m_size.y, img.m_size.y + 2 * img.m_margin),
        )
