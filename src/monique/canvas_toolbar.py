"""Barra degli strumenti fluttuante sul canvas (zoom, adatta, identifica, rileva)."""

from __future__ import annotations

from typing import Callable

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from .canvas import MonitorCanvas
from .icons import svg_icon


class CanvasToolbar(Gtk.Box):
    """Pillola scura in basso al centro: zoom −, %, zoom +, | adatta, identifica, rileva."""

    __gtype_name__ = "CanvasToolbar"

    def __init__(
        self,
        canvas: MonitorCanvas,
        on_identify: Callable[[], None],
        on_detect: Callable[[], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self._canvas = canvas
        self.add_css_class("osd")
        self.add_css_class("toolbar")
        self.add_css_class("canvas-toolbar")
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.END)
        self.set_margin_bottom(20)

        self._add_button("zoom-out", "Zoom out", canvas.zoom_out)

        self._btn_zoom = Gtk.Button(label="100%")
        self._btn_zoom.add_css_class("flat")
        self._btn_zoom.add_css_class("numeric")
        self._btn_zoom.add_css_class("canvas-toolbar-button")
        self._btn_zoom.add_css_class("canvas-toolbar-zoom")
        self._btn_zoom.set_tooltip_text("Reset zoom")
        self._btn_zoom.connect("clicked", lambda *_: canvas.reset_zoom())
        self.append(self._btn_zoom)

        self._add_button("zoom-in", "Zoom in", canvas.zoom_in)

        sep = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        sep.add_css_class("canvas-toolbar-separator")
        sep.set_valign(Gtk.Align.CENTER)
        self.append(sep)

        self._add_button("fit", "Fit all monitors", canvas.fit)
        self._add_button("identify", "Identify monitors", on_identify)
        self._add_button("detect", "Detect monitors", on_detect)

        canvas.connect("zoom-changed", self._on_zoom_changed)
        self._on_zoom_changed(canvas)

    def _add_button(self, icon: str, tooltip: str, callback: Callable[[], None]) -> None:
        btn = Gtk.Button()
        btn.set_child(svg_icon(icon))
        btn.add_css_class("flat")
        btn.add_css_class("canvas-toolbar-button")
        btn.set_tooltip_text(tooltip)
        btn.update_property([Gtk.AccessibleProperty.LABEL], [tooltip])
        btn.connect("clicked", lambda *_: callback())
        self.append(btn)

    def _on_zoom_changed(self, canvas: MonitorCanvas) -> None:
        self._btn_zoom.set_label(f"{canvas.zoom_percent}%")
