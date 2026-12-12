"""Widget e helper condivisi dalla GUI."""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, GLib, GObject, Adw

from .ui_text import UNSET, format_unset, parse_unset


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


class UnsetStepRow(Adw.ActionRow):
    """Riga con campo di testo e pulsanti −/+, dove -1 si mostra come ``Unset``.

    Un SpinRow non può farlo: PyGObject non riesce a scrivere il testo
    "Unset" nel campo del segnale ``output`` né a restituire il valore dal
    segnale ``input``.  Il campo accetta un numero o ``Unset`` (vuoto vale
    ``Unset``); il valore si conferma con Invio o lasciando il campo.
    """

    __gtype_name__ = "UnsetStepRow"

    __gsignals__ = {
        "value-changed": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
    }

    def __init__(self, title: str, hi: int) -> None:
        super().__init__(title=title)
        self._hi = hi
        self._value = UNSET
        self._syncing = False

        self._entry = Gtk.Entry(text=format_unset(UNSET))
        self._entry.add_css_class("numeric")
        self._entry.add_css_class("step-value")
        self._entry.set_width_chars(6)
        self._entry.set_max_width_chars(6)
        self._entry.set_alignment(1.0)
        self._entry.set_valign(Gtk.Align.CENTER)
        self._entry.set_tooltip_text(f"Number from 0 to {hi}, or Unset")
        self._entry.update_property([Gtk.AccessibleProperty.LABEL], [title])
        self._entry.connect("activate", lambda *_: self._commit_text(False))
        self._entry.connect("changed", lambda *_: self._live_commit())
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", lambda *_: self._commit_text(True))
        self._entry.add_controller(focus)
        self.add_suffix(self._entry)

        self._minus = Gtk.Button(label="\u2212")
        self._minus.add_css_class("circular")
        self._minus.set_valign(Gtk.Align.CENTER)
        self._minus.set_tooltip_text(f"Decrease {title}")
        self._minus.update_property([Gtk.AccessibleProperty.LABEL], [f"Decrease {title}"])
        self._minus.connect("clicked", lambda *_: self.set_value(self._value - 1, True))
        self.add_suffix(self._minus)

        self._plus = Gtk.Button(label="+")
        self._plus.add_css_class("circular")
        self._plus.set_valign(Gtk.Align.CENTER)
        self._plus.set_tooltip_text(f"Increase {title}")
        self._plus.update_property([Gtk.AccessibleProperty.LABEL], [f"Increase {title}"])
        self._plus.connect("clicked", lambda *_: self.set_value(self._value + 1, True))
        self.add_suffix(self._plus)
        self._sync()

    def get_value(self) -> int:
        return self._value

    def set_value(self, value: int, notify: bool = False) -> None:
        value = max(UNSET, min(self._hi, int(value)))
        if value == self._value:
            return
        self._value = value
        self._sync()
        if notify:
            self.emit("value-changed", value)

    def _live_commit(self) -> None:
        """Salva subito un testo valido, così chiudere il dialogo non lo perde.

        Non riscrive il campo mentre si digita: la normalizzazione del testo
        (limiti, "007" -> "7") avviene con Invio o lasciando il campo.
        """
        text = self._entry.get_text()
        # Campo vuoto a metà digitazione: si decide con Invio o uscendo
        if self._syncing or not text.strip():
            return
        value = parse_unset(text)
        if value is None:
            return
        value = max(UNSET, min(self._hi, value))
        if value != self._value:
            self._value = value
            self._minus.set_sensitive(value > UNSET)
            self._plus.set_sensitive(value < self._hi)
            self.emit("value-changed", value)

    def _commit_text(self, revert_invalid: bool) -> None:
        text = self._entry.get_text()
        value = UNSET if not text.strip() else parse_unset(text)
        if value is None:
            if revert_invalid:
                # Uscendo dal campo, il testo non valido torna al valore corrente
                self._entry.remove_css_class("error")
                self._entry.set_text(format_unset(self._value))
            else:
                # Con Invio il testo resta, segnato come errore
                self._entry.add_css_class("error")
            return
        self._entry.remove_css_class("error")
        self.set_value(value, True)
        # Riallinea il testo anche se il valore non è cambiato (es. "007")
        self._sync()

    def _sync(self) -> None:
        text = format_unset(self._value)
        if self._entry.get_text() != text:
            self._syncing = True
            try:
                self._entry.set_text(text)
            finally:
                self._syncing = False
        self._minus.set_sensitive(self._value > UNSET)
        self._plus.set_sensitive(self._value < self._hi)
