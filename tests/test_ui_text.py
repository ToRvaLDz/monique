"""Testi della GUI senza GTK: sottotitolo dell'header."""

from monique.ui_text import header_subtitle


def test_header_subtitle_plural():
    assert header_subtitle("Hyprland", 4, 3) == "Hyprland \u00b7 4 monitors, 3 active"


def test_header_subtitle_singular():
    assert header_subtitle("Niri", 1, 1) == "Niri \u00b7 1 monitor, 1 active"
