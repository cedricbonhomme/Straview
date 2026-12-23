"""A pixel canvas on top of matplotlib.

Charts and wrapped slides are laid out in pixels with the origin at the top
left, and can be saved in any format matplotlib supports.
"""

from __future__ import annotations

import logging
import math
import unicodedata
from collections.abc import Sequence
from pathlib import Path

import matplotlib
from matplotlib import font_manager
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.collections import LineCollection
from matplotlib.figure import Figure
from matplotlib.patches import Circle, PathPatch, Rectangle
from matplotlib.path import Path as Outline

FORMATS = ("png", "svg", "pdf", "jpg", "webp")
_DPI = 100
_PX = 72 / _DPI  # matplotlib sizes text and lines in points
_FONTS = ("Inter", "Helvetica Neue", "Segoe UI", "Roboto", "Arial", "DejaVu Sans")

Point = tuple[float, float]


class NothingToDraw(Exception):
    """The selected activities hold no data for this picture."""


def _available_fonts() -> list[str]:
    installed = {font.name for font in font_manager.fontManager.ttflist}
    return [name for name in _FONTS if name in installed]


# Not every fallback font has every weight; the nearest one is fine.
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
# Activity names are free text: "$" must not start a formula.
matplotlib.rcParams["text.parse_math"] = False
matplotlib.rcParams["font.family"] = _available_fonts()


def plain(text: str) -> str:
    """Drop emoji and control characters, which text fonts cannot draw."""
    kept = (c for c in text if unicodedata.category(c) not in ("So", "Sk", "Cc", "Cf"))
    return " ".join("".join(kept).replace("\ufe0f", "").split())


class Canvas:
    def __init__(self, width: int, height: int, background: str):
        self.width, self.height, self.background = width, height, background
        self.figure = Figure(figsize=(width / _DPI, height / _DPI), dpi=_DPI)
        self._renderer = FigureCanvasAgg(self.figure).get_renderer()
        self.figure.set_facecolor(background)
        self.axes = self.figure.add_axes((0, 0, 1, 1))
        self.axes.set_xlim(0, width)
        self.axes.set_ylim(height, 0)
        self.axes.axis("off")

    def text(
        self,
        x: float,
        y: float,
        text: str,
        size: float,
        color: str,
        weight: str = "normal",
        align: str = "left",
        max_width: float | None = None,
    ) -> float:
        """Draw text on baseline ``y`` and return its width.

        Text wider than ``max_width`` shrinks to 70 %, then is shortened.
        """
        item = self.axes.text(
            x, y, text, fontsize=size * _PX, color=color, weight=weight, ha=align
        )

        def width() -> float:
            return item.get_window_extent(self._renderer).width

        if max_width and width() > max_width:
            scale = max(0.7, 0.99 * max_width / width())
            item.set_fontsize(size * _PX * scale)
            while width() > max_width and len(text) > 1:
                text = text[:-1]
                item.set_text(text.rstrip() + "…")
        return width()

    def paragraph(
        self, x: float, y: float, lines: Sequence[str], size: float, color: str, **style
    ) -> float:
        """Draw lines from baseline ``y`` down and return the last baseline."""
        for index, line in enumerate(lines):
            self.text(x, y + index * size * 1.12, line, size, color, **style)
        return y + (len(lines) - 1) * size * 1.12

    def line(self, points: Sequence[Point], color: str, width: float = 2, **style):
        xs, ys = zip(*points, strict=True)
        self.axes.plot(
            xs,
            ys,
            color=color,
            linewidth=width * _PX,
            solid_capstyle="round",
            solid_joinstyle="round",
            **style,
        )

    def lines(self, paths: Sequence[Sequence[Point]], color: str, width: float):
        self.axes.add_collection(
            LineCollection(
                paths, colors=color, linewidths=width * _PX, capstyle="round"
            )
        )

    def rule(self, x0: float, x1: float, y: float, color: str, width: float = 1):
        self.axes.plot(
            (x0, x1), (y, y), color=color, linewidth=width * _PX, zorder=0.5
        )

    def area(self, points: Sequence[Point], baseline: float, color: str):
        xs, ys = zip(*points, strict=True)
        self.axes.fill_between(
            xs, ys, baseline, color=color, alpha=0.1, linewidth=0, zorder=1
        )

    def rect(self, x: float, y: float, w: float, h: float, color: str):
        self.axes.add_patch(Rectangle((x, y), w, h, facecolor=color, linewidth=0))

    def cell(self, x: float, y: float, size: float, color: str, radius: float):
        """A rounded square."""
        self._rounded(x, y, size, size, color, (radius,) * 4)

    def column(self, x: float, w: float, baseline: float, top: float, color: str):
        """A vertical bar, rounded at its data end only."""
        radius = min(4 + w / 20, w / 2, baseline - top)
        self._rounded(x, top, w, baseline - top, color, (radius, radius, 0, 0))

    def bar(self, x: float, y: float, w: float, h: float, color: str):
        """A horizontal bar, rounded at its data end only."""
        radius = min(4 + h / 20, h / 2, w)
        self._rounded(x, y, w, h, color, (0, radius, radius, 0))

    def _rounded(self, x, y, w, h, color, radii) -> None:
        """Radii run clockwise from the top left corner."""
        if w <= 0 or h <= 0:
            return
        tl, tr, br, bl = radii
        right, bottom = x + w, y + h
        vertices = [
            (x + tl, y), (right - tr, y), (right, y), (right, y + tr),
            (right, bottom - br), (right, bottom), (right - br, bottom),
            (x + bl, bottom), (x, bottom), (x, bottom - bl),
            (x, y + tl), (x, y), (x + tl, y),
        ]  # fmt: skip
        curve = [Outline.LINETO, Outline.CURVE3, Outline.CURVE3]
        outline = Outline(vertices, [Outline.MOVETO, *curve * 4])
        self.axes.add_patch(PathPatch(outline, facecolor=color, linewidth=0))

    def dot(self, x: float, y: float, radius: float, color: str):
        """A marker with a ring in the background colour."""
        self.axes.add_patch(
            Circle((x, y), radius + 2, facecolor=self.background, zorder=4)
        )
        self.axes.add_patch(Circle((x, y), radius, facecolor=color, zorder=5))

    def save(self, path: Path, scale: float = 1) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.figure.savefig(path, dpi=_DPI * scale, facecolor=self.background)
        return path


def project(
    route: Sequence[Point], x: float, y: float, w: float, h: float
) -> list[Point]:
    """Fit a (latitude, longitude) route into a box, keeping its proportions."""
    stretch = math.cos(math.radians(route[0][0]))
    xs = [longitude * stretch for _, longitude in route]
    ys = [-latitude for latitude, _ in route]
    span_x, span_y = max(xs) - min(xs), max(ys) - min(ys)
    scale = min(w / max(span_x, 1e-9), h / max(span_y, 1e-9))
    left = x + (w - span_x * scale) / 2 - min(xs) * scale
    top = y + (h - span_y * scale) / 2 - min(ys) * scale
    return [
        (left + px * scale, top + py * scale) for px, py in zip(xs, ys, strict=True)
    ]


def ticks(maximum: float, target: int = 4) -> list[float]:
    """Round axis values from 0 up to at least ``maximum``."""
    if maximum <= 0:
        return [0, 1]
    rough = maximum / target
    magnitude = 10 ** math.floor(math.log10(rough))
    step = next(m * magnitude for m in (1, 2, 5, 10) if m * magnitude >= rough)
    return [step * index for index in range(math.ceil(maximum / step - 1e-9) + 1)]


def number(value: float) -> str:
    """``1,234``, with one decimal below 10 when it carries information."""
    if abs(value) < 10 and abs(value - round(value)) > 0.05:
        return f"{value:.1f}"
    return f"{value:,.0f}"
