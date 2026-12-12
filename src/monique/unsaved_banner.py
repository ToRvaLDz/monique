"""Banner delle modifiche non salvate, con Revert e Save."""

from __future__ import annotations

from typing import Callable

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk


class UnsavedBanner(Gtk.Revealer):
    """Barra a tutta larghezza in colore d'accento sotto l'header.

    Un AdwBanner ha un solo pulsante (``button-label``): qui servono Revert
    e Save, quindi la barra è un Revealer personalizzato.
    """

    __gtype_name__ = "UnsavedBanner"

    def __init__(self, on_revert: Callable[[], None], on_save: Callable[[], None]) -> None:
        super().__init__()
        self.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        self.set_reveal_child(False)

        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        bar.add_css_class("unsaved-banner")

        self._label = Gtk.Label(hexpand=True, xalign=0.5)
        self._label.add_css_class("unsaved-banner-title")
        bar.append(self._label)

        for text, callback in (("Revert", on_revert), ("Save", on_save)):
            btn = Gtk.Button(label=text)
            btn.add_css_class("unsaved-banner-button")
            btn.set_valign(Gtk.Align.CENTER)
            btn.connect("clicked", lambda _b, cb=callback: cb())
            bar.append(btn)
        self.set_child(bar)

    def set_text(self, text: str) -> None:
        self._label.set_label(text)

    def set_revealed(self, revealed: bool) -> None:
        self.set_reveal_child(revealed)
