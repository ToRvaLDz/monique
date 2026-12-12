"""Overlay a schermo intero che mostra il nome del monitor."""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, GLib

import logging

log = logging.getLogger(__name__)

OSD_TIMEOUT_MS = 1500

OSD_WINDOW_TITLE = "monique-osd"


class MonitorOSD(Gtk.Window):
    """Fullscreen transparent overlay showing the monitor name."""

    _css_loaded = False
    _rules_set = False

    def __init__(self, app: Gtk.Application, gdk_monitor: Gdk.Monitor, label: str) -> None:
        super().__init__(application=app)
        self._timer_id: int = 0

        if not MonitorOSD._css_loaded:
            css = Gtk.CssProvider()
            css.load_from_string(
                ".osd-bg { background: rgba(0,0,0,0.35); }"
                ".osd-label { font-size: 72px; font-weight: 800; color: white;"
                " text-shadow: 0 2px 12px rgba(0,0,0,0.7); }"
                ".osd-sub { font-size: 24px; font-weight: 400; color: rgba(255,255,255,0.7);"
                " text-shadow: 0 1px 6px rgba(0,0,0,0.5); }"
            )
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )
            MonitorOSD._css_loaded = True

        self.set_title(OSD_WINDOW_TITLE)
        self.set_decorated(False)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,
                      valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        box.set_vexpand(True)
        box.set_hexpand(True)
        box.add_css_class("osd-bg")

        name_lbl = Gtk.Label(label=label)
        name_lbl.add_css_class("osd-label")
        box.append(name_lbl)

        geom = gdk_monitor.get_geometry()
        sub = Gtk.Label(label=f"{geom.width}x{geom.height}")
        sub.add_css_class("osd-sub")
        box.append(sub)

        self.set_child(box)
        self.fullscreen_on_monitor(gdk_monitor)

    def show_timed(self, timeout_ms: int = OSD_TIMEOUT_MS) -> None:
        self._ensure_rules()
        self.present()
        self._timer_id = GLib.timeout_add(timeout_ms, self._dismiss)

    def _ensure_rules(self) -> None:
        if MonitorOSD._rules_set:
            return
        try:
            from .hyprland import HyprlandIPC
            t = OSD_WINDOW_TITLE
            HyprlandIPC().batch([
                f"keyword windowrulev2 noanim, title:^{t}$",
                f"keyword windowrulev2 nofocus, title:^{t}$",
                f"keyword windowrulev2 noshadow, title:^{t}$",
                f"keyword windowrulev2 noborder, title:^{t}$",
            ])
            MonitorOSD._rules_set = True
        except (OSError, RuntimeError) as e:
            log.debug("Could not set OSD window rules: %s", e)

    def dismiss(self) -> None:
        if self._timer_id:
            GLib.source_remove(self._timer_id)
            self._timer_id = 0
        self.close()

    def _dismiss(self) -> bool:
        self._timer_id = 0
        self.close()
        return False
