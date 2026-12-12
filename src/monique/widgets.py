"""Widget e helper condivisi dalla GUI."""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, GLib


def fix_spin_icons(widget: Gtk.Widget) -> None:
    """Replace SpinRow +/- button icons with text labels after a delay."""
    _LABELS = {
        "list-add-symbolic": "+",
        "list-remove-symbolic": "\u2212",
        "value-increase-symbolic": "+",
        "value-decrease-symbolic": "\u2212",
    }

    def _do_fix():
        _walk(widget)
        return False  # don't repeat

    def _walk(w):
        child = w.get_first_child()
        while child:
            next_s = child.get_next_sibling()
            # Check if this is a button with a spin icon
            if isinstance(child, Gtk.Button):
                icon = child.get_icon_name() or ""
                if not icon:
                    bc = child.get_child()
                    if isinstance(bc, Gtk.Image):
                        icon = bc.get_icon_name() or ""
                if icon in _LABELS:
                    child.set_icon_name("")
                    lbl = Gtk.Label(label=_LABELS[icon])
                    lbl.add_css_class("heading")
                    child.set_child(lbl)
            # Always recurse into all children
            _walk(child)
            child = next_s

    GLib.timeout_add(150, _do_fix)
