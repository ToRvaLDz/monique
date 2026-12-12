"""Selettore del monitor nella sidebar: pulsante con tile e popover con l'elenco."""

from __future__ import annotations

from dataclasses import dataclass

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, GObject

from .icons import svg_icon


@dataclass(frozen=True)
class PickerItem:
    """Un monitor nel selettore: titolo, sottotitolo del pulsante, dettaglio della riga."""

    title: str
    subtitle: str
    detail: str
    enabled: bool = True


class MonitorPicker(Gtk.MenuButton):
    """Flat button (tile, title, subtitle, chevron) with a full-width monitor list."""

    __gtype_name__ = "MonitorPicker"

    __gsignals__ = {
        "monitor-chosen": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
    }

    def __init__(self) -> None:
        super().__init__()
        self._items: tuple[PickerItem, ...] = ()
        self._selected: int = -1
        self._hint: str = ""
        self.add_css_class("flat")
        self.add_css_class("monitor-picker")
        self.set_hexpand(True)
        self.set_tooltip_text("Choose monitor")

        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        tile = Gtk.Box()
        tile.add_css_class("picker-tile")
        tile.set_valign(Gtk.Align.CENTER)
        tile.set_halign(Gtk.Align.CENTER)
        icon = svg_icon("monitor", color="#99c1f1", size=28)
        icon.set_hexpand(True)
        icon.set_vexpand(True)
        tile.append(icon)
        content.append(tile)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        texts.set_valign(Gtk.Align.CENTER)
        self._title = Gtk.Label(xalign=0, ellipsize=3)  # END
        self._title.add_css_class("picker-title")
        texts.append(self._title)
        self._subtitle = Gtk.Label(xalign=0, ellipsize=3)
        self._subtitle.add_css_class("picker-subtitle")
        texts.append(self._subtitle)
        content.append(texts)
        content.append(Gtk.Image.new_from_icon_name("pan-down-symbolic"))
        self.set_child(content)

        self._popover = Gtk.Popover()
        self._popover.add_css_class("picker-popover")
        self._popover.set_has_arrow(False)
        self._popover.set_halign(Gtk.Align.START)
        self._list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self._popover.set_child(self._list)
        self.connect("notify::active", self._on_active_changed)
        self.set_popover(self._popover)
        self._refresh_button()

    # ── API ──────────────────────────────────────────────────────────

    def set_monitors(self, items: list[PickerItem]) -> None:
        self._items = tuple(items)
        self._rebuild_list()
        self._refresh_button()

    def set_selected(self, index: int) -> None:
        self._selected = index
        self._rebuild_list()
        self._refresh_button()

    def get_selected(self) -> int:
        return self._selected

    def set_hint(self, text: str) -> None:
        """Replace the subtitle with a hint (e.g. managed by clamshell mode)."""
        self._hint = text
        self._refresh_button()

    # ── Interno ──────────────────────────────────────────────────────

    def _refresh_button(self) -> None:
        if 0 <= self._selected < len(self._items):
            item = self._items[self._selected]
            self._title.set_label(item.title)
            self._subtitle.set_label(self._hint or item.subtitle)
        else:
            self._title.set_label("No monitors")
            self._subtitle.set_label(self._hint)
        self.set_sensitive(bool(self._items))

    def _rebuild_list(self) -> None:
        child = self._list.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._list.remove(child)
            child = nxt
        for i, item in enumerate(self._items):
            self._list.append(self._row(i, item))

    def _row(self, index: int, item: PickerItem) -> Gtk.Button:
        btn = Gtk.Button()
        btn.add_css_class("flat")
        btn.add_css_class("picker-row")
        selected = index == self._selected
        if selected:
            btn.add_css_class("picker-row-checked")
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        title = Gtk.Label(label=item.title, xalign=0, ellipsize=3)
        texts.append(title)
        detail = Gtk.Label(label=item.detail, xalign=0, ellipsize=3)
        detail.add_css_class("picker-subtitle")
        texts.append(detail)
        box.append(texts)
        if not item.enabled:
            chip = Gtk.Label(label="Disabled")
            chip.add_css_class("picker-chip")
            chip.set_valign(Gtk.Align.CENTER)
            box.append(chip)
        if selected:
            box.append(Gtk.Image.new_from_icon_name("object-select-symbolic"))
        btn.set_child(box)
        btn.connect("clicked", self._on_row_clicked, index)
        return btn

    def _on_row_clicked(self, btn: Gtk.Button, index: int) -> None:
        self._popover.popdown()
        self.emit("monitor-chosen", index)

    def _on_active_changed(self, *args) -> None:
        """Make the list as wide as the header row (picker and Enabled switch)."""
        parent = self.get_parent()
        width = parent.get_width() if parent is not None else self.get_width()
        self._list.set_size_request(max(width - 12, 200), -1)
