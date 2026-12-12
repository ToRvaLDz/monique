"""CSS applicativo: un solo provider per display, installato una volta."""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk

_APP_CSS = """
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
