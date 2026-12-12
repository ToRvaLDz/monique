"""Costruttori di righe per il pannello delle proprietà."""

from __future__ import annotations

from typing import Callable, Generic, TypeVar

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw

from .widgets import fix_spin_icons

T = TypeVar("T")


def enum_label(value: str) -> str:
    """Etichetta leggibile di un valore enum: ``auto-center-right`` -> ``Auto center right``."""
    return value.replace("-", " ").capitalize()


class EnumCombo(Generic[T]):
    """ComboRow mappata per indice su una lista di valori, non per etichetta.

    Le etichette sono libere (traducibili, abbreviate): il valore scritto nel
    modello monitor viene sempre dalla lista, mai dal testo mostrato.
    """

    def __init__(self, row: Adw.ComboRow) -> None:
        self.row = row
        self.values: list[T] = []

    def set_choices(self, values: list[T], labels: list[str]) -> None:
        self.values = list(values)
        self.row.set_model(Gtk.StringList.new(labels))

    def select(self, value: T) -> None:
        self.row.set_selected(self.values.index(value) if value in self.values else 0)

    def value(self, default: T) -> T:
        sel = self.row.get_selected()
        if sel != Gtk.INVALID_LIST_POSITION and sel < len(self.values):
            return self.values[sel]
        return default


def combo_row(title: str, subtitle: str = "") -> Adw.ComboRow:
    row = Adw.ComboRow(title=title)
    if subtitle:
        row.set_subtitle(subtitle)
    return row


def spin_row(
    title: str, lo: float, hi: float, step: float, digits: int = 0,
    subtitle: str = "",
) -> Adw.SpinRow:
    """SpinRow con i pulsanti +/- testuali."""
    row = Adw.SpinRow.new_with_range(lo, hi, step)
    row.set_title(title)
    if digits:
        row.set_digits(digits)
    if subtitle:
        row.set_subtitle(subtitle)
    fix_spin_icons(row)
    return row


def group(title: str, description: str = "") -> Adw.PreferencesGroup:
    grp = Adw.PreferencesGroup(title=title)
    if description:
        grp.set_description(description)
    return grp


def icc_suffixes(
    entry: Adw.EntryRow, on_choose: Callable[[], None],
) -> Gtk.Button:
    """Add the "Choose…" and clear suffixes to the ICC entry; return the clear button."""
    choose = Gtk.Button(label="Choose…")
    choose.set_valign(Gtk.Align.CENTER)
    choose.set_tooltip_text("Choose ICC profile")
    choose.connect("clicked", lambda *_: on_choose())
    entry.add_suffix(choose)

    clear = Gtk.Button(icon_name="edit-clear-symbolic")
    clear.add_css_class("flat")
    clear.set_valign(Gtk.Align.CENTER)
    clear.set_tooltip_text("Clear ICC profile")
    clear.update_property([Gtk.AccessibleProperty.LABEL], ["Clear ICC profile"])
    clear.connect("clicked", lambda *_: entry.set_text(""))
    entry.add_suffix(clear)

    def sync_clear(*_args) -> None:
        clear.set_visible(bool(entry.get_text()))

    entry.connect("changed", sync_clear)
    sync_clear()
    return clear
