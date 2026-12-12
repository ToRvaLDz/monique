"""CSS applicativo: un solo provider per display, installato una volta."""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk

_APP_CSS = """
.canvas-toolbar {
    background: rgba(0, 0, 0, 0.72);
    color: #ffffff;
    border-radius: 12px;
    padding: 5px;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.4);
}
.canvas-toolbar-button {
    min-width: 34px;
    min-height: 34px;
    padding: 0;
    border-radius: 6px;
    color: #ffffff;
}
.canvas-toolbar-button:hover {
    background: rgba(255, 255, 255, 0.1);
}
.canvas-toolbar-zoom {
    min-width: 56px;
    font-size: 13px;
}
.canvas-toolbar-separator {
    min-width: 1px;
    min-height: 20px;
    margin: 0 4px;
    background: rgba(255, 255, 255, 0.2);
}
"""

_installed_displays: set[int] = set()


def install_css(display: Gdk.Display | None = None) -> None:
    """Installa il provider CSS dell'app sul display (idempotente)."""
    display = display or Gdk.Display.get_default()
    if display is None or id(display) in _installed_displays:
        return
    provider = Gtk.CssProvider()
    provider.load_from_string(_APP_CSS)
    Gtk.StyleContext.add_provider_for_display(
        display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )
    _installed_displays.add(id(display))
