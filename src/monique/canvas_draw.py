"""Disegno del canvas: sfondo a punti e schede dei monitor (Cairo + Pango)."""

from __future__ import annotations

import math
from typing import Callable

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo

from .canvas_palette import RGBA, Palette
from .models import MonitorConfig
from .ui_text import SEP, format_hz, format_scale, format_size, monitor_title

GRID_PITCH = 24  # passo fisso della griglia a punti, in px
CARD_RADIUS = 10
CHIP_PAD_X = 7
CHIP_PAD_Y = 2
CHIP_GAP = 4

# Punti della stella (viewBox 16x16 del mockup)
_STAR = (
    (8, 1.5), (10, 5.7), (14.6, 6.3), (11.2, 9.5), (12.1, 14.1),
    (8, 11.8), (3.9, 14.1), (4.8, 9.5), (1.4, 6.3), (6, 5.7),
)
_STAR_SIZE = 14

LayoutFactory = Callable[[], Pango.Layout]


def rounded_rect(cr, x: float, y: float, w: float, h: float, r: float) -> None:
    """Draw a rounded rectangle path."""
    r = max(0.0, min(r, w / 2, h / 2))
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def _set(cr, color: RGBA) -> None:
    cr.set_source_rgba(*color)


def draw_background(cr, width: int, height: int, pal: Palette,
                    pan_x: float, pan_y: float) -> None:
    """Fill the canvas and paint the dot grid, offset by the pan."""
    _set(cr, pal.bg)
    cr.paint()
    _set(cr, pal.dot)
    x0 = pan_x % GRID_PITCH
    y0 = pan_y % GRID_PITCH
    y = y0
    while y < height:
        x = x0
        while x < width:
            cr.new_sub_path()
            cr.arc(x, y, 1.1, 0, 2 * math.pi)
            x += GRID_PITCH
        y += GRID_PITCH
    cr.fill()


class _Line:
    """Una riga della scheda: testo, oppure chip con testo."""

    def __init__(self, text: str, size: int, bold: bool, color: RGBA,
                 chip: RGBA | None = None) -> None:
        self.text = text
        self.size = size
        self.bold = bold
        self.color = color
        self.chip = chip


def _measure(make_layout: LayoutFactory, line: _Line, max_w: float):
    layout = make_layout()
    desc = layout.get_context().get_font_description().copy()
    desc.set_absolute_size(line.size * Pango.SCALE)
    desc.set_weight(Pango.Weight.BOLD if line.bold else Pango.Weight.NORMAL)
    layout.set_font_description(desc)
    layout.set_text(line.text, -1)
    pad = CHIP_PAD_X * 2 if line.chip else 0
    layout.set_width(int(max(1.0, max_w - pad) * Pango.SCALE))
    layout.set_ellipsize(Pango.EllipsizeMode.END)
    tw, th = layout.get_pixel_size()
    if line.chip:
        return layout, tw + pad, th + CHIP_PAD_Y * 2
    return layout, tw, th


def _draw_lines(cr, make_layout: LayoutFactory, lines: list[_Line],
                x: float, y: float, w: float, h: float) -> None:
    """Stack the lines vertically centered in the rect, each centered."""
    max_w = w - 16
    if max_w <= 8:
        return
    items = [_measure(make_layout, ln, max_w) for ln in lines]
    total = sum(it[2] for it in items) + CHIP_GAP * (len(items) - 1)
    cy = y + (h - total) / 2
    for line, (layout, lw, lh) in zip(lines, items):
        cx = x + (w - lw) / 2
        if line.chip:
            _set(cr, line.chip)
            rounded_rect(cr, cx, cy, lw, lh, lh / 2)
            cr.fill()
            _set(cr, line.color)
            cr.move_to(cx + CHIP_PAD_X, cy + CHIP_PAD_Y)
        else:
            _set(cr, line.color)
            cr.move_to(cx, cy)
        PangoCairo.show_layout(cr, layout)
        cy += lh + CHIP_GAP


def _alpha(color: RGBA, factor: float) -> RGBA:
    return (color[0], color[1], color[2], color[3] * factor)


def card_lines(m: MonitorConfig, pal: Palette, *, selected: bool,
               narrow: bool, wide_title_size: int, use_port_names: bool) -> list[_Line]:
    """Testi della scheda secondo il tipo: disabilitata, stretta o larga."""
    if not m.enabled:
        return [
            _Line(m.name or "?", 13, True, pal.dis_text),
            _Line("Disabled", 11, True, pal.dis_chip_text, chip=pal.chip),
        ]
    dim = pal.text_dim_sel if selected else pal.text_dim
    chip = pal.chip_sel if selected else pal.chip
    lines: list[_Line]
    if narrow:
        lines = [
            _Line(m.name or "?", 13, True, pal.text),
            _Line(format_size(m), 11, False, dim),
            _Line(format_hz(m.refresh_rate), 11, False, dim),
        ]
    else:
        title = monitor_title(m, use_port_names)
        parts = [] if title == m.name else [m.name]
        parts.append(format_size(m))
        parts.append(format_hz(m.refresh_rate))
        lines = [
            _Line(title, wide_title_size, True, pal.text),
            _Line(SEP.join(p for p in parts if p), 12, False, dim),
        ]
    if m.scale != 1:
        lines.append(_Line(format_scale(m.scale), 11, True, pal.text, chip=chip))
    return lines


def _draw_star(cr, x: float, y: float, color: RGBA) -> None:
    k = _STAR_SIZE / 16
    _set(cr, color)
    for i, (px, py) in enumerate(_STAR):
        if i == 0:
            cr.move_to(x + px * k, y + py * k)
        else:
            cr.line_to(x + px * k, y + py * k)
    cr.close_path()
    cr.fill()


def draw_card(cr, make_layout: LayoutFactory, pal: Palette, m: MonitorConfig,
              x: float, y: float, w: float, h: float, *, selected: bool,
              clamshell: bool, use_port_names: bool) -> None:
    """Draw one monitor card: fill, border, ring when selected, text, star."""
    r = CARD_RADIUS
    if clamshell:
        _set(cr, pal.clamshell)
    elif not m.enabled:
        _set(cr, pal.dis_fill)
    elif selected:
        _set(cr, pal.sel_fill)
    else:
        _set(cr, pal.card)
    rounded_rect(cr, x, y, w, h, r)
    cr.fill()

    if selected and m.enabled:
        # Anello esterno di 4 px, poi bordo di 2 px dentro il riquadro
        _set(cr, pal.sel_ring)
        cr.set_line_width(4)
        rounded_rect(cr, x - 2, y - 2, w + 4, h + 4, r + 2)
        cr.stroke()
        _set(cr, pal.sel_border)
        cr.set_line_width(2)
        rounded_rect(cr, x + 1, y + 1, w - 2, h - 2, r - 1)
        cr.stroke()
    elif not m.enabled:
        _set(cr, pal.dis_border)
        cr.set_line_width(1.5)
        cr.set_dash([5, 4])
        rounded_rect(cr, x + 0.75, y + 0.75, w - 1.5, h - 1.5, r - 0.75)
        cr.stroke()
        cr.set_dash([])
    else:
        _set(cr, pal.card_border)
        cr.set_line_width(1)
        rounded_rect(cr, x + 0.5, y + 0.5, w - 1, h - 1, r - 0.5)
        cr.stroke()

    if w < 44 or h < 30:
        return
    cr.save()
    rounded_rect(cr, x, y, w, h, r)
    cr.clip()
    narrow = w < 170
    title_size = 15 if w >= 260 else 14
    lines = card_lines(
        m, pal, selected=selected, narrow=narrow,
        wide_title_size=title_size, use_port_names=use_port_names,
    )
    _draw_lines(cr, make_layout, lines, x, y, w, h)
    if m.focus_at_startup and w >= 60:
        _draw_star(cr, x + w - 10 - _STAR_SIZE, y + 9, pal.star)
    cr.restore()


__all__ = ["draw_background", "draw_card", "rounded_rect"]
