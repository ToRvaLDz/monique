"""Widget e helper condivisi dalla GUI."""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, GLib, Adw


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


class LinkedTabs(Gtk.Box):
    """Tab segmentati: un ToggleButton per pagina di un Adw.ViewStack.

    ``AdwViewSwitcher`` non si disegna come il controllo segmentato approvato
    e ``AdwInlineViewSwitcher`` richiede libadwaita 1.7.
    """

    __gtype_name__ = "LinkedTabs"

    def __init__(self, stack: Adw.ViewStack, tabs: list[tuple[str, str]]) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.add_css_class("linked-tabs")
        self._stack = stack
        self._buttons: dict[str, Gtk.ToggleButton] = {}
        first: Gtk.ToggleButton | None = None
        for name, title in tabs:
            btn = Gtk.ToggleButton(label=title)
            btn.add_css_class("flat")
            btn.add_css_class("linked-tab")
            btn.set_hexpand(True)
            if first is None:
                first = btn
            else:
                btn.set_group(first)
            btn.connect("toggled", self._on_toggled, name)
            self.append(btn)
            self._buttons[name] = btn
        stack.connect("notify::visible-child-name", self._sync)
        self._sync()

    def _on_toggled(self, btn: Gtk.ToggleButton, name: str) -> None:
        if btn.get_active():
            self._stack.set_visible_child_name(name)

    def _sync(self, *args) -> None:
        current = self._stack.get_visible_child_name()
        for name, btn in self._buttons.items():
            if btn.get_active() != (name == current):
                btn.set_active(name == current)

    def set_dimmed(self, name: str, dimmed: bool) -> None:
        """Grey a tab out while keeping it reachable."""
        btn = self._buttons[name]
        if dimmed:
            btn.add_css_class("linked-tab-dimmed")
        else:
            btn.remove_css_class("linked-tab-dimmed")
