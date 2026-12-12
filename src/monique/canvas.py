"""Monitor arrangement canvas using Gtk.DrawingArea + Cairo."""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, GObject, Adw

from .canvas_draw import draw_background, draw_card
from .canvas_palette import DEFAULT_ACCENT, Palette, canvas_palette
from .models import MonitorConfig, PositionMode


# Snap distance in canvas pixels
SNAP_DISTANCE = 12
# Minimum scale factor for zoom
MIN_ZOOM = 0.05
MAX_ZOOM = 3.0
# Margine attorno ai monitor quando si adatta la vista
FIT_MARGIN = 80
# Fattore dei pulsanti zoom (la rotella usa 1.15)
ZOOM_STEP = 1.25


class MonitorCanvas(Gtk.DrawingArea):
    """Canvas widget for arranging monitors with drag-and-drop."""

    __gtype_name__ = "MonitorCanvas"

    __gsignals__ = {
        "monitor-selected": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        "monitor-moved": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        "monitor-double-clicked": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        "zoom-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self) -> None:
        super().__init__()
        self._monitors: list[MonitorConfig] = []
        self._use_description: bool = True
        self._clamshell_indices: set[int] = set()
        self._selected: int = -1
        self._zoom: float = 0.15
        self._pan_x: float = 0.0
        self._pan_y: float = 0.0
        self._fit_pending: bool = False
        self._last_percent: int = -1

        # Tema: palette ricalcolata al cambio di scuro/chiaro e di accento
        self._palette: Palette = canvas_palette(False)
        self._style = Adw.StyleManager.get_default()
        self._style.connect("notify::dark", self._on_theme_changed)
        if self._has_accent():
            self._style.connect("notify::accent-color-rgba", self._on_theme_changed)
        self._on_theme_changed()

        # Drag state
        self._dragging: bool = False
        self._drag_start_x: float = 0
        self._drag_start_y: float = 0
        self._drag_orig_mx: int = 0
        self._drag_orig_my: int = 0

        # Pan state
        self._panning: bool = False
        self._pan_start_x: float = 0
        self._pan_start_y: float = 0
        self._pan_orig_px: float = 0
        self._pan_orig_py: float = 0

        self.set_draw_func(self._draw)
        self.connect("resize", self._on_resize)
        self.set_hexpand(True)
        self.set_vexpand(True)

        # Click gesture for selection
        click = Gtk.GestureClick()
        click.set_button(1)
        click.connect("pressed", self._on_click_pressed)
        self.add_controller(click)

        # Middle-click for panning
        mid_click = Gtk.GestureClick()
        mid_click.set_button(2)
        mid_click.connect("pressed", self._on_mid_pressed)
        self.add_controller(mid_click)

        # Drag gesture for moving monitors
        drag = Gtk.GestureDrag()
        drag.set_button(1)
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        drag.connect("drag-end", self._on_drag_end)
        self.add_controller(drag)

        # Middle-button drag for panning
        pan_drag = Gtk.GestureDrag()
        pan_drag.set_button(2)
        pan_drag.connect("drag-begin", self._on_pan_begin)
        pan_drag.connect("drag-update", self._on_pan_update)
        self.add_controller(pan_drag)

        # Scroll for zoom
        scroll = Gtk.EventControllerScroll()
        scroll.set_flags(Gtk.EventControllerScrollFlags.VERTICAL)
        scroll.connect("scroll", self._on_scroll)
        self.add_controller(scroll)

    @property
    def monitors(self) -> list[MonitorConfig]:
        return self._monitors

    @monitors.setter
    def monitors(self, value: list[MonitorConfig]) -> None:
        self._monitors = value
        if self._selected >= len(value):
            self._selected = len(value) - 1 if value else -1
        self._auto_fit()
        self.queue_draw()
        self._notify_zoom()

    @property
    def selected_index(self) -> int:
        return self._selected

    @selected_index.setter
    def selected_index(self, value: int) -> None:
        if value != self._selected:
            self._selected = value
            self.queue_draw()
            self.emit("monitor-selected", value)

    def set_use_description(self, val: bool) -> None:
        """Toggle between showing monitor descriptions vs port names."""
        self._use_description = val
        self.queue_draw()

    def set_clamshell_indices(self, indices: set[int]) -> None:
        """Mark monitor indices as clamshell-managed (drawn in amber)."""
        if indices != self._clamshell_indices:
            self._clamshell_indices = indices
            self.queue_draw()

    def center_on(self, index: int) -> None:
        """Pan the view so monitor *index* is centered, keeping the zoom."""
        if not (0 <= index < len(self._monitors)):
            return
        w = self.get_width()
        h = self.get_height()
        if not w or not h:
            return
        m = self._monitors[index]
        cx = m.x + m.logical_width / 2
        cy = m.y + m.logical_height / 2
        self._pan_x = w / 2 - cx * self._zoom
        self._pan_y = h / 2 - cy * self._zoom
        self.queue_draw()

    # ── Tema ─────────────────────────────────────────────────────────

    def _has_accent(self) -> bool:
        """L'accento di sistema esiste da libadwaita 1.6."""
        return self._style.find_property("accent-color-rgba") is not None

    def _on_theme_changed(self, *args) -> None:
        accent = DEFAULT_ACCENT
        if self._has_accent():
            rgba = self._style.get_accent_color_rgba()
            accent = (rgba.red, rgba.green, rgba.blue)
        self._palette = canvas_palette(self._style.get_dark(), accent)
        self.queue_draw()

    # ── Zoom ─────────────────────────────────────────────────────────

    def _fit_params(self) -> tuple[float, float, float] | None:
        """Zoom e pan che mostrano tutti i monitor nella dimensione attuale."""
        w, h = self.get_width(), self.get_height()
        if not self._monitors or not w or not h:
            return None
        min_x = min(m.x for m in self._monitors)
        min_y = min(m.y for m in self._monitors)
        max_x = max(m.x + m.logical_width for m in self._monitors)
        max_y = max(m.y + m.logical_height for m in self._monitors)
        span_x = max_x - min_x
        span_y = max_y - min_y
        if span_x <= 0 or span_y <= 0:
            return None
        zoom_x = (w - FIT_MARGIN * 2) / span_x
        zoom_y = (h - FIT_MARGIN * 2) / span_y
        zoom = max(MIN_ZOOM, min(MAX_ZOOM, min(zoom_x, zoom_y)))
        cx = (min_x + max_x) / 2
        cy = (min_y + max_y) / 2
        return zoom, w / 2 - cx * zoom, h / 2 - cy * zoom

    def _auto_fit(self) -> None:
        """Fit the view now, or on the first allocation when there is none yet."""
        if not self._monitors:
            return
        if not self.get_width() or not self.get_height():
            self._fit_pending = True
            return
        self.fit()

    def _on_resize(self, area, width: int, height: int) -> None:
        if self._fit_pending and width and height:
            self._fit_pending = False
            self.fit()
        self._notify_zoom()

    @property
    def zoom_percent(self) -> int:
        """Zoom relativo all'adattamento: 100 significa tutti i monitor in vista."""
        params = self._fit_params()
        if params is None or params[0] <= 0:
            return 100
        return round(100 * self._zoom / params[0])

    def _notify_zoom(self) -> None:
        percent = self.zoom_percent
        if percent != self._last_percent:
            self._last_percent = percent
            self.emit("zoom-changed")

    def _zoom_around_center(self, new_zoom: float) -> None:
        new_zoom = max(MIN_ZOOM, min(MAX_ZOOM, new_zoom))
        cx, cy = self.get_width() / 2, self.get_height() / 2
        self._pan_x = cx - (cx - self._pan_x) * (new_zoom / self._zoom)
        self._pan_y = cy - (cy - self._pan_y) * (new_zoom / self._zoom)
        self._zoom = new_zoom
        self.queue_draw()
        self._notify_zoom()

    def zoom_in(self) -> None:
        self._zoom_around_center(self._zoom * ZOOM_STEP)

    def zoom_out(self) -> None:
        self._zoom_around_center(self._zoom / ZOOM_STEP)

    def reset_zoom(self) -> None:
        """Torna al 100% (zoom di adattamento) attorno al centro della vista."""
        params = self._fit_params()
        if params is not None:
            self._zoom_around_center(params[0])

    def fit(self) -> None:
        """Adatta zoom e pan per mostrare tutti i monitor, centrati."""
        params = self._fit_params()
        if params is None:
            return
        self._zoom, self._pan_x, self._pan_y = params
        self.queue_draw()
        self._notify_zoom()

    def _screen_to_logical(self, sx: float, sy: float) -> tuple[float, float]:
        """Convert screen coordinates to logical monitor coordinates."""
        lx = (sx - self._pan_x) / self._zoom
        ly = (sy - self._pan_y) / self._zoom
        return lx, ly

    def _logical_to_screen(self, lx: float, ly: float) -> tuple[float, float]:
        """Convert logical coordinates to screen coordinates."""
        sx = lx * self._zoom + self._pan_x
        sy = ly * self._zoom + self._pan_y
        return sx, sy

    def _hit_test(self, sx: float, sy: float) -> int:
        """Return index of monitor at screen position, or -1."""
        lx, ly = self._screen_to_logical(sx, sy)
        # Check in reverse order (topmost first)
        for i in range(len(self._monitors) - 1, -1, -1):
            m = self._monitors[i]
            if (m.x <= lx <= m.x + m.logical_width and
                    m.y <= ly <= m.y + m.logical_height):
                return i
        return -1

    def _snap_position(self, idx: int, new_x: float, new_y: float) -> tuple[int, int]:
        """Snap monitor position to edges of other monitors."""
        m = self._monitors[idx]
        w = m.logical_width
        h = m.logical_height
        threshold = SNAP_DISTANCE / self._zoom

        best_x = new_x
        best_y = new_y
        min_dx = threshold + 1
        min_dy = threshold + 1

        edges_x = [new_x, new_x + w]
        edges_y = [new_y, new_y + h]

        for i, other in enumerate(self._monitors):
            if i == idx:
                continue
            ow = other.logical_width
            oh = other.logical_height

            # Target edges for X snapping
            targets_x = [other.x, other.x + ow]
            for ex in edges_x:
                for tx in targets_x:
                    d = abs(ex - tx)
                    if d < min_dx:
                        min_dx = d
                        best_x = new_x + (tx - ex)

            # Target edges for Y snapping
            targets_y = [other.y, other.y + oh]
            for ey in edges_y:
                for ty in targets_y:
                    d = abs(ey - ty)
                    if d < min_dy:
                        min_dy = d
                        best_y = new_y + (ty - ey)

        snap_x = best_x if min_dx <= threshold else new_x
        snap_y = best_y if min_dy <= threshold else new_y

        return round(snap_x), round(snap_y)

    # ── Event handlers ───────────────────────────────────────────────

    def _on_click_pressed(self, gesture: Gtk.GestureClick, n_press: int, x: float, y: float) -> None:
        idx = self._hit_test(x, y)
        if idx >= 0:
            self.selected_index = idx
            if n_press == 2:
                # Cancel any active drag and restore original position
                if self._dragging:
                    m = self._monitors[self._selected]
                    m.x = self._drag_orig_mx
                    m.y = self._drag_orig_my
                    self._dragging = False
                    self.queue_draw()
                self.emit("monitor-double-clicked", idx)

    def _on_mid_pressed(self, gesture: Gtk.GestureClick, n_press: int, x: float, y: float) -> None:
        pass  # handled by pan drag

    def _on_drag_begin(self, gesture: Gtk.GestureDrag, x: float, y: float) -> None:
        idx = self._hit_test(x, y)
        if idx >= 0:
            m = self._monitors[idx]
            self._dragging = True
            self._drag_start_x = x
            self._drag_start_y = y
            self._drag_orig_mx = m.x
            self._drag_orig_my = m.y
        else:
            self._dragging = False

    def _on_drag_update(self, gesture: Gtk.GestureDrag, offset_x: float, offset_y: float) -> None:
        if not self._dragging or self._selected < 0:
            return
        # Ignore micro-movements (likely double-click)
        if abs(offset_x) < 3 and abs(offset_y) < 3:
            return
        m = self._monitors[self._selected]
        new_x = self._drag_orig_mx + offset_x / self._zoom
        new_y = self._drag_orig_my + offset_y / self._zoom
        m.x, m.y = self._snap_position(self._selected, new_x, new_y)
        m.position_mode = PositionMode.EXPLICIT
        self.queue_draw()

    def _on_drag_end(self, gesture: Gtk.GestureDrag, offset_x: float, offset_y: float) -> None:
        if self._dragging and self._selected >= 0:
            m = self._monitors[self._selected]
            actually_moved = (m.x != self._drag_orig_mx or m.y != self._drag_orig_my)
            self._dragging = False
            if actually_moved:
                self.emit("monitor-moved", self._selected)
                # Lo spostamento cambia i bordi di "fit": aggiorna la percentuale
                self._notify_zoom()

    def _on_pan_begin(self, gesture: Gtk.GestureDrag, x: float, y: float) -> None:
        self._panning = True
        self._pan_start_x = x
        self._pan_start_y = y
        self._pan_orig_px = self._pan_x
        self._pan_orig_py = self._pan_y

    def _on_pan_update(self, gesture: Gtk.GestureDrag, offset_x: float, offset_y: float) -> None:
        if self._panning:
            self._pan_x = self._pan_orig_px + offset_x
            self._pan_y = self._pan_orig_py + offset_y
            self.queue_draw()

    def _on_scroll(self, controller: Gtk.EventControllerScroll, dx: float, dy: float) -> bool:
        factor = 1.15 if dy < 0 else 1 / 1.15
        self._zoom_around_center(self._zoom * factor)
        return True

    # ── Drawing ──────────────────────────────────────────────────────

    def _draw(self, area: Gtk.DrawingArea, cr, width: int, height: int) -> None:
        pal = self._palette
        draw_background(cr, width, height, pal, self._pan_x, self._pan_y)

        # La scheda selezionata va per ultima, così il suo anello resta sopra
        order = [i for i in range(len(self._monitors)) if i != self._selected]
        if 0 <= self._selected < len(self._monitors):
            order.append(self._selected)
        for i in order:
            m = self._monitors[i]
            sx, sy = self._logical_to_screen(m.x, m.y)
            draw_card(
                cr, lambda: self.create_pango_layout(""), pal, m,
                sx, sy, m.logical_width * self._zoom, m.logical_height * self._zoom,
                selected=i == self._selected,
                clamshell=i in self._clamshell_indices,
                use_port_names=not self._use_description,
            )
