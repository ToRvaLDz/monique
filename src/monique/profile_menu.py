"""Pulsante profilo dell'header con il popover dei profili."""

from __future__ import annotations

from typing import Callable

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from .profile_state import MenuView, profile_menu_rows


class ProfileSelection(Gtk.SingleSelection):
    """SingleSelection che si comporta come il vecchio Gtk.DropDown sul modello.

    Il DropDown tornava alla voce 0 a ogni ``set_model`` e notificava
    ``notify::selected`` una sola volta, anche se era già a 0: il codice
    della finestra (per esempio l'eliminazione di un profilo) ne dipende.
    Una SingleSelection nuda conserva l'indice e non notifica.
    """

    def set_model(self, model) -> None:
        self.freeze_notify()
        try:
            super().set_model(model)
            self.set_selected(0)
            self.notify("selected")
        finally:
            self.thaw_notify()


class ProfileMenu(Gtk.MenuButton):
    """Profile button (name, unsaved dot, chevron) with the profiles popover."""

    __gtype_name__ = "ProfileMenu"

    def __init__(
        self,
        selection: ProfileSelection,
        get_synthetic_index: Callable[[], int | None],
        on_save: Callable[[], None],
        on_save_as: Callable[[], None],
        on_delete: Callable[[], None],
    ) -> None:
        super().__init__()
        self._selection = selection
        self._get_synthetic_index = get_synthetic_index
        self._on_save = on_save
        self._on_save_as = on_save_as
        self._on_delete = on_delete

        self.add_css_class("flat")
        self.add_css_class("profile-button")
        self.set_tooltip_text("Profiles")

        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._label = Gtk.Label(label="(Current)")
        self._label.add_css_class("profile-title")
        content.append(self._label)
        self._dot = Gtk.Box()
        self._dot.add_css_class("unsaved-dot")
        self._dot.set_valign(Gtk.Align.CENTER)
        self._dot.set_visible(False)
        self._dot.update_property([Gtk.AccessibleProperty.LABEL], ["Unsaved changes"])
        content.append(self._dot)
        content.append(Gtk.Image.new_from_icon_name("pan-down-symbolic"))
        self.set_child(content)

        self._popover = Gtk.Popover()
        self._popover.add_css_class("profile-popover")
        self._popover.set_has_arrow(False)
        self._popover.set_halign(Gtk.Align.START)
        self._box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self._box.set_size_request(240, -1)
        self._popover.set_child(self._box)
        self.set_popover(self._popover)

        selection.connect("notify::selected", lambda *_: self.refresh())
        self.refresh()

    # ── Stato ────────────────────────────────────────────────────────

    def _view(self) -> MenuView:
        model = self._selection.get_model()
        options = [model.get_string(i) for i in range(model.get_n_items())] if model else []
        return profile_menu_rows(
            options, self._selection.get_selected(), self._get_synthetic_index(),
        )

    def refresh(self) -> None:
        """Rebuild the button label, the dot and the popover rows."""
        view = self._view()
        self._label.set_label(view.label or "(Current)")
        self._dot.set_visible(view.unsaved)
        self._rebuild_rows(view)

    # ── Popover ──────────────────────────────────────────────────────

    def _rebuild_rows(self, view: MenuView) -> None:
        child = self._box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._box.remove(child)
            child = nxt

        heading = Gtk.Label(label="Profiles", xalign=0)
        heading.add_css_class("profile-heading")
        self._box.append(heading)

        for row in view.rows:
            self._box.append(self._profile_row(row.label, row.index, row.index == view.checked))

        sep = Gtk.Separator()
        sep.add_css_class("profile-separator")
        self._box.append(sep)

        self._box.append(self._action_row("Save", self._on_save, accel="Ctrl+S"))
        self._box.append(self._action_row("Save As…", self._on_save_as))
        self._box.append(self._action_row(
            "Delete Profile", self._on_delete, destructive=True,
        ))

    def _profile_row(self, label: str, index: int, checked: bool) -> Gtk.Button:
        btn = Gtk.Button()
        btn.add_css_class("flat")
        btn.add_css_class("profile-row")
        if checked:
            btn.add_css_class("profile-row-checked")
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        text = Gtk.Label(label=label, xalign=0, hexpand=True)
        box.append(text)
        check = Gtk.Image.new_from_icon_name("object-select-symbolic")
        check.set_visible(checked)
        box.append(check)
        btn.set_child(box)
        btn.connect("clicked", self._on_row_clicked, index)
        return btn

    def _action_row(
        self, label: str, callback: Callable[[], None],
        accel: str = "", destructive: bool = False,
    ) -> Gtk.Button:
        btn = Gtk.Button()
        btn.add_css_class("flat")
        btn.add_css_class("profile-row")
        if destructive:
            btn.add_css_class("profile-delete")
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box.append(Gtk.Label(label=label, xalign=0, hexpand=True))
        if accel:
            hint = Gtk.Label(label=accel)
            hint.add_css_class("profile-accel")
            box.append(hint)
        btn.set_child(box)
        btn.connect("clicked", self._on_action_clicked, callback)
        return btn

    def _on_row_clicked(self, btn: Gtk.Button, index: int) -> None:
        self._popover.popdown()
        self._selection.set_selected(index)

    def _on_action_clicked(self, btn: Gtk.Button, callback: Callable[[], None]) -> None:
        self._popover.popdown()
        callback()

