#!/usr/bin/env python3
"""Convert a drawn matplotlib figure into native, editable PowerPoint shapes.

Every visible artist becomes a PowerPoint object at the position matplotlib
rendered it: text becomes a text box, lines and patches become freeforms or
native rectangles and ovals, scatter markers become small shapes, and arrows
become lines with arrowheads. Each axes is grouped so a panel can be moved as
one unit. The slide has the figure's physical size, so a PDF exported from the
slide reproduces the figure at print size.
"""

from __future__ import annotations

import re
from typing import Iterable

import matplotlib as mpl
import numpy as np
from lxml import etree
from matplotlib.axis import Tick
from matplotlib.collections import LineCollection, PathCollection
from matplotlib.lines import Line2D
from matplotlib.patches import Circle, Ellipse, FancyArrowPatch, FancyBboxPatch, Patch, Rectangle
from matplotlib.spines import Spine
from matplotlib.text import Text
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

EMU_PER_INCH = 914400


class _Converter:
    def __init__(self, fig, slide):
        self.fig = fig
        self.renderer = fig.canvas.get_renderer()
        self.dpi = fig.dpi
        self.height_px = fig.get_figheight() * self.dpi
        self.slide = slide

    # ---------------------------------------------------------------- units
    def emu(self, x_px: float, y_px: float) -> tuple[int, int]:
        """Display pixels (origin bottom-left) to slide EMU (origin top-left)."""
        return (int(round(x_px / self.dpi * EMU_PER_INCH)),
                int(round((self.height_px - y_px) / self.dpi * EMU_PER_INCH)))

    def px_to_emu(self, length_px: float) -> int:
        return int(round(length_px / self.dpi * EMU_PER_INCH))

    # ---------------------------------------------------------------- styling
    @staticmethod
    def _rgba(color) -> tuple[RGBColor, float] | None:
        if color is None:
            return None
        rgba = mpl.colors.to_rgba(color)
        if rgba[3] == 0:
            return None
        rgb = RGBColor(*(int(round(c * 255)) for c in rgba[:3]))
        return rgb, rgba[3]

    @staticmethod
    def _set_alpha(color_format_elm, alpha: float) -> None:
        if alpha >= 0.999:
            return
        srgb = color_format_elm.find(qn("a:srgbClr"))
        if srgb is not None:
            node = etree.SubElement(srgb, qn("a:alpha"))
            node.set("val", str(int(round(alpha * 100000))))

    def _fill(self, shape, color, alpha_override: float | None = None) -> None:
        spec = self._rgba(color)
        if spec is None:
            shape.fill.background()
            return
        rgb, alpha = spec
        if alpha_override is not None:
            alpha *= alpha_override
        shape.fill.solid()
        shape.fill.fore_color.rgb = rgb
        self._set_alpha(shape.fill._xPr.find(qn("a:solidFill")), alpha)

    def _line(self, shape, color, width_pt: float, linestyle="-", alpha_override: float | None = None) -> None:
        spec = self._rgba(color)
        if spec is None or width_pt <= 0:
            shape.line.fill.background()
            return
        rgb, alpha = spec
        if alpha_override is not None:
            alpha *= alpha_override
        shape.line.color.rgb = rgb
        shape.line.width = Pt(width_pt)
        ln = shape.line._get_or_add_ln()
        self._set_alpha(ln.find(qn("a:solidFill")), alpha)
        dash = {"--": MSO_LINE_DASH_STYLE.DASH, "dashed": MSO_LINE_DASH_STYLE.DASH,
                ":": MSO_LINE_DASH_STYLE.ROUND_DOT, "dotted": MSO_LINE_DASH_STYLE.ROUND_DOT,
                "-.": MSO_LINE_DASH_STYLE.DASH_DOT, "dashdot": MSO_LINE_DASH_STYLE.DASH_DOT}.get(linestyle)
        if dash is not None:
            shape.line.dash_style = dash
        for tag, val in (("cap", "rnd"),):
            ln.set(tag, val)

    def _hatch(self, shape, p: Patch) -> None:
        """Replace a solid fill with a diagonal pattern fill for hatched patches."""
        sp_pr = shape._element.spPr
        for tag in ("a:solidFill", "a:noFill"):
            node = sp_pr.find(qn(tag))
            if node is not None:
                sp_pr.remove(node)
        hatch_color = mpl.rcParams["hatch.color"] if p._hatch_color is None else p._hatch_color
        if hatch_color == "edge":
            hatch_color = p.get_edgecolor()
        hatch_rgb, _ = self._rgba(hatch_color) or (RGBColor(0x66, 0x74, 0x7C), 1)
        face = self._rgba(p.get_facecolor())
        patt = etree.Element(qn("a:pattFill"))
        patt.set("prst", "wdUpDiag")
        fg = etree.SubElement(patt, qn("a:fgClr"))
        etree.SubElement(fg, qn("a:srgbClr")).set("val", str(hatch_rgb))
        bg = etree.SubElement(patt, qn("a:bgClr"))
        etree.SubElement(bg, qn("a:srgbClr")).set("val", str(face[0]) if face else "FFFFFF")
        geom = sp_pr.find(qn("a:prstGeom"))
        geom.addnext(patt)

    @staticmethod
    def _arrowhead(shape, end: str = "tail") -> None:
        ln = shape.line._get_or_add_ln()
        node = etree.SubElement(ln, qn(f"a:{end}End"))
        node.set("type", "triangle")
        node.set("w", "med")
        node.set("len", "med")

    @staticmethod
    def _linestyle(artist) -> str:
        ls = artist.get_linestyle()
        if isinstance(ls, tuple):  # (offset, dash sequence) from patches
            seq = ls[1]
            if not seq:
                return "-"
            return ":" if seq[0] <= 1.5 else "--"
        return ls

    @staticmethod
    def _plain(shape) -> None:
        """Drop the theme style reference so no inherited shadow or effect is drawn."""
        style = shape._element.find(qn("p:style"))
        if style is not None:
            shape._element.remove(style)

    # ---------------------------------------------------------------- shapes
    def polyline(self, container, pts_px: np.ndarray, *, closed: bool, face=None, edge=None,
                 width_pt=0.0, linestyle="-", alpha=None, name=None):
        pts = [self.emu(x, y) for x, y in pts_px]
        if len(pts) < 2:
            return None
        builder = container.build_freeform(pts[0][0], pts[0][1], scale=1.0)
        builder.add_line_segments(pts[1:], close=closed)
        shape = builder.convert_to_shape()
        self._plain(shape)
        if closed:
            self._fill(shape, face, alpha)
        else:
            shape.fill.background()
        self._line(shape, edge, width_pt, linestyle, alpha)
        if name:
            shape.name = name
        return shape

    def box_shape(self, container, kind, bbox_px, *, face, edge, width_pt, linestyle="-", alpha=None, adjust=None):
        (x0, y0), (x1, y1) = bbox_px
        left, top = self.emu(x0, y1)
        w, h = self.px_to_emu(x1 - x0), self.px_to_emu(y1 - y0)
        shape = container.add_shape(kind, left, top, max(w, 1), max(h, 1))
        if adjust is not None and len(shape.adjustments):
            shape.adjustments[0] = adjust
        self._fill(shape, face, alpha)
        self._line(shape, edge, width_pt, linestyle, alpha)
        self._plain(shape)
        if shape.has_text_frame:
            shape.text_frame.text = ""
        return shape

    # ---------------------------------------------------------------- text
    _SUB = re.compile(r"\$_\{?([^}$]+)\}?\$")

    def text(self, container, t: Text) -> None:
        raw = t.get_text()
        if not raw or not raw.strip() or not t.get_visible():
            return
        bbox = t.get_window_extent(self.renderer)
        if bbox.width <= 0 or bbox.height <= 0:
            return
        rotation = t.get_rotation() % 360
        cx, cy = (bbox.x0 + bbox.x1) / 2, (bbox.y0 + bbox.y1) / 2
        w_px, h_px = bbox.width, bbox.height
        if rotation in (90, 270):
            w_px, h_px = h_px, w_px
        # Slack so font metrics in PowerPoint never clip; keep the aligned edge fixed.
        pad = 0.04 * self.dpi
        ha = getattr(t, "_multialignment", None) or t.get_horizontalalignment()
        if rotation in (90, 270) or ha == "center":
            x_left = cx - w_px / 2 - pad
        elif ha == "right":
            x_left = cx - w_px / 2 - 2 * pad
        else:
            x_left = cx - w_px / 2
        w_px += 2 * pad
        left, top = self.emu(x_left, cy + h_px / 2)
        box = container.add_textbox(left, top, self.px_to_emu(w_px), self.px_to_emu(h_px))
        if rotation in (90, 270):
            box.rotation = 360 - rotation
        tf = box.text_frame
        tf.word_wrap = False
        tf.auto_size = None
        for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
            setattr(tf, side, 0)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        align = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}[
            getattr(t, "_multialignment", None) or t.get_horizontalalignment()]
        rgb, _ = self._rgba(t.get_color()) or (RGBColor(0, 0, 0), 1)
        size = t.get_fontsize()
        bold = str(t.get_fontweight()) in ("bold", "700", "heavy", "semibold", "600")
        italic = t.get_fontstyle() in ("italic", "oblique")
        source_line_spacing = getattr(t, "_linespacing", 1.2)
        line_spacing = (
            1.2
            if source_line_spacing in (None, "normal")
            else float(source_line_spacing)
        )
        for i, line in enumerate(raw.split("\n")):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            para.alignment = align
            para.line_spacing = line_spacing * 0.87
            pos = 0
            for m in list(self._SUB.finditer(line)) + [None]:
                seg = line[pos:m.start()] if m else line[pos:]
                for piece, sub in ((seg, False), ((m.group(1) if m else ""), True)):
                    if not piece:
                        continue
                    run = para.add_run()
                    run.text = piece.replace("$", "")
                    run.font.size = Pt(size)
                    run.font.bold = bold
                    run.font.italic = italic
                    run.font.name = "Arial"
                    run.font.color.rgb = rgb
                    if sub:
                        run.font._rPr.set("baseline", "-25000")
                if m:
                    pos = m.end()
        box.name = f"text: {raw[:40]}"

    # ---------------------------------------------------------------- artists
    def line2d(self, container, line: Line2D) -> None:
        xy = line.get_xydata()
        if xy is None or len(xy) == 0:
            return
        pts = line.get_transform().transform(np.asarray(xy, float))
        ls = self._linestyle(line)
        if ls not in ("None", "none", " ", "") and line.get_linewidth() > 0 and len(pts) >= 2:
            self.polyline(container, pts, closed=False, edge=line.get_color(),
                          width_pt=line.get_linewidth(), linestyle=ls, alpha=line.get_alpha())
        marker = line._marker
        if marker.get_marker() not in (None, "None", "none", "", " ") and line.get_markersize() > 0:
            unit = marker.get_path().transformed(marker.get_transform())
            size_px = line.get_markersize() * self.dpi / 72
            for x, y in pts:
                for poly in unit.to_polygons(closed_only=False):
                    shape_pts = poly * size_px + (x, y)
                    closed = len(shape_pts) > 2 and np.allclose(shape_pts[0], shape_pts[-1])
                    if closed and marker.is_filled():
                        self.polyline(container, shape_pts[:-1], closed=True, face=line.get_markerfacecolor(),
                                      edge=line.get_markeredgecolor(), width_pt=line.get_markeredgewidth())
                    else:
                        self.polyline(container, shape_pts, closed=False, edge=line.get_markeredgecolor(),
                                      width_pt=line.get_markeredgewidth())

    def tick(self, container, tick: Tick, axis_name: str) -> None:
        if not tick.get_visible():
            return
        for gl in (tick.gridline,):
            if gl.get_visible():
                self.line2d(container, gl)
        mark = tick.tick1line
        if mark.get_visible() and mark.get_markersize() > 0:
            (x, y), = mark.get_transform().transform(mark.get_xydata()[:1])
            length = mark.get_markersize() * self.dpi / 72
            out = tick._tickdir in ("out", "inout")
            sign = -1 if out else 1
            if axis_name == "x":
                seg = np.array([[x, y], [x, y + sign * length]])
            else:
                seg = np.array([[x, y], [x + sign * length, y]])
            self.polyline(container, seg, closed=False, edge=mark.get_color(),
                          width_pt=mark.get_markeredgewidth())
        if tick.label1.get_visible():
            self.text(container, tick.label1)

    def patch(self, container, p: Patch) -> None:
        face, edge = p.get_facecolor(), p.get_edgecolor()
        lw = p.get_linewidth() if p.get_edgecolor()[3] > 0 else 0
        ls = self._linestyle(p)
        alpha = None
        if isinstance(p, FancyArrowPatch):
            self.arrow(container, p)
            return
        if isinstance(p, (Circle, Ellipse)):
            ext = p.get_window_extent(self.renderer)
            self.box_shape(container, MSO_SHAPE.OVAL, ((ext.x0, ext.y0), (ext.x1, ext.y1)),
                           face=face, edge=edge, width_pt=lw, linestyle=ls, alpha=alpha)
            return
        if isinstance(p, Rectangle) and p.get_angle() == 0:
            ext = p.get_window_extent(self.renderer)
            shape = self.box_shape(container, MSO_SHAPE.RECTANGLE, ((ext.x0, ext.y0), (ext.x1, ext.y1)),
                                   face=face, edge=edge, width_pt=lw, linestyle=ls, alpha=alpha)
            if p.get_hatch():
                self._hatch(shape, p)
            return
        if isinstance(p, FancyBboxPatch):
            ext = p.get_window_extent(self.renderer)
            style = p.get_boxstyle()
            radius_px = getattr(style, "rounding_size", None)
            adjust = 0.08
            if radius_px:
                r = p.get_transform().transform([[0, 0], [radius_px, 0]])
                adjust = min(0.5, abs(r[1][0] - r[0][0]) / max(1.0, min(ext.width, ext.height)))
            self.box_shape(container, MSO_SHAPE.ROUNDED_RECTANGLE, ((ext.x0, ext.y0), (ext.x1, ext.y1)),
                           face=face, edge=edge, width_pt=lw, linestyle=ls, alpha=alpha, adjust=adjust)
            return
        path = p.get_transform().transform_path(p.get_path())
        for poly in path.to_polygons(closed_only=False):
            closed = len(poly) > 2 and np.allclose(poly[0], poly[-1])
            filled = p.get_fill() and face[3] > 0
            self.polyline(container, poly[:-1] if closed else poly, closed=closed and filled,
                          face=face, edge=edge, width_pt=lw, linestyle=ls, alpha=alpha)

    def arrow(self, container, a: FancyArrowPatch) -> None:
        path = a.get_transform().transform_path(a.get_path())
        polys = path.to_polygons(closed_only=False)
        shafts = [q for q in polys if not (len(q) > 2 and np.allclose(q[0], q[-1]))]
        if not shafts:
            return
        shaft = max(shafts, key=len)
        shape = self.polyline(container, shaft, closed=False, edge=a.get_edgecolor(),
                              width_pt=a.get_linewidth())
        if shape is not None and any(len(q) > 2 and np.allclose(q[0], q[-1]) for q in polys):
            self._arrowhead(shape)

    def path_collection(self, container, col: PathCollection) -> None:
        offsets = col.get_offset_transform().transform(col.get_offsets())
        paths, transforms = col.get_paths(), col.get_transforms()
        faces, edges = col.get_facecolors(), col.get_edgecolors()
        widths = col.get_linewidths()
        for i, off in enumerate(offsets):
            path = paths[i % len(paths)]
            mat = transforms[i % len(transforms)] if len(transforms) else np.eye(3)
            face = faces[i % len(faces)] if len(faces) else None
            edge = edges[i % len(edges)] if len(edges) else None
            lw = widths[i % len(widths)] if len(widths) else 0
            for poly in path.to_polygons(closed_only=False):
                # Collection transforms already map marker units to display pixels.
                pts = poly @ mat[:2, :2].T + mat[:2, 2] + off
                closed = len(pts) > 2 and np.allclose(pts[0], pts[-1])
                if closed and face is not None and face[3] > 0:
                    self.polyline(container, pts[:-1], closed=True, face=face,
                                  edge=edge if lw > 0 else None, width_pt=lw)
                else:
                    self.polyline(container, pts, closed=False, edge=edge if lw > 0 else face, width_pt=max(lw, 1.0))

    def line_collection(self, container, col: LineCollection) -> None:
        colors, widths = col.get_colors(), col.get_linewidths()
        for i, seg in enumerate(col.get_segments()):
            pts = col.get_transform().transform(seg)
            self.polyline(container, pts, closed=False, edge=colors[i % len(colors)],
                          width_pt=widths[i % len(widths)])

    # ---------------------------------------------------------------- traversal
    def walk(self, container, artist) -> None:
        if not artist.get_visible():
            return
        if isinstance(artist, Text):
            box = artist.get_bbox_patch()
            if box is not None and box.get_visible() and artist.get_text().strip():
                self.patch(container, box)  # background box drawn behind the text
            self.text(container, artist)
        elif isinstance(artist, Spine):
            if artist.get_visible() and artist.get_linewidth() > 0:
                pts = artist.get_transform().transform(artist.get_path().vertices)
                self.polyline(container, pts, closed=False, edge=artist.get_edgecolor(),
                              width_pt=artist.get_linewidth())
        elif isinstance(artist, Line2D):
            self.line2d(container, artist)
        elif isinstance(artist, Patch):
            self.patch(container, artist)
        elif isinstance(artist, PathCollection):
            self.path_collection(container, artist)
        elif isinstance(artist, LineCollection):
            self.line_collection(container, artist)
        elif isinstance(artist, mpl.axis.Axis):
            name = "x" if isinstance(artist, mpl.axis.XAxis) else "y"
            for tick in artist.get_major_ticks():
                loc = tick.get_loc()
                lo, hi = sorted(artist.get_view_interval())
                if lo - 1e-9 <= loc <= hi + 1e-9:
                    self.tick(container, tick, name)
            if artist.label.get_visible():
                self.text(container, artist.label)
        else:
            for child in sorted(artist.get_children(), key=lambda a: a.get_zorder()):
                self.walk(container, child)

    def axes(self, ax, name: str) -> None:
        group = self.slide.shapes.add_group_shape()
        group.name = name
        bg = ax.patch
        children = [c for c in ax.get_children() if c is not bg]
        for child in sorted(children, key=lambda a: a.get_zorder()):
            self.walk(group.shapes, child)
        if len(group.shapes) == 0:
            group._element.getparent().remove(group._element)


def figure_to_slide(fig, slide) -> None:
    fig.canvas.draw()
    conv = _Converter(fig, slide)
    for i, ax in enumerate(fig.axes):
        conv.axes(ax, f"panel {i + 1}")
    for artist in sorted(list(fig.patches) + list(fig.lines) + list(fig.texts), key=lambda a: a.get_zorder()):
        conv.walk(slide.shapes, artist)


def figure_to_pptx(fig, path) -> None:
    prs = Presentation()
    prs.slide_width = Emu(int(round(fig.get_figwidth() * EMU_PER_INCH)))
    prs.slide_height = Emu(int(round(fig.get_figheight() * EMU_PER_INCH)))
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    figure_to_slide(fig, slide)
    prs.save(path)
