"""Icone SVG del design, disegnate con i tratti del mockup."""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gio, GLib

# Path del mockup su viewBox 16x16: (markup interno, spessore del tratto, riempimento)
_ICONS: dict[str, tuple[str, float, bool]] = {
    "zoom-out": ('<circle cx="7" cy="7" r="5"/><path d="M5 7h4M11 11l3.5 3.5"/>', 1.6, False),
    "zoom-in": ('<circle cx="7" cy="7" r="5"/><path d="M5 7h4M7 5v4M11 11l3.5 3.5"/>', 1.6, False),
    "fit": ('<path d="M2 6V2h4M10 2h4v4M14 10v4h-4M6 14H2v-4"/>', 1.6, False),
    "identify": ('<rect x="1.5" y="2.5" width="13" height="9" rx="1.5"/>'
                 '<path d="M5.5 14h5M7 5.5l1-1v4.5"/>', 1.5, False),
    "monitor": ('<rect x="1.5" y="2.5" width="13" height="9" rx="1.5"/>'
                '<path d="M5.5 14h5M8 11.5V14"/>', 1.3, False),
    "detect": ('<path d="M13.5 8A5.5 5.5 0 1 1 11.8 4M12 1.5V4.5H9"/>', 1.6, False),
}


def svg_icon(name: str, color: str = "#ffffff", size: int = 16) -> Gtk.Image:
    """Build a Gtk.Image from one of the design's SVG icons, drawn in *color*."""
    inner, stroke, fill = _ICONS[name]
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 16 16" fill="{color if fill else "none"}" '
        f'stroke="{color}" stroke-width="{stroke}">{inner}</svg>'
    )
    icon = Gio.BytesIcon.new(GLib.Bytes.new(svg.encode()))
    image = Gtk.Image.new_from_gicon(icon)
    image.set_pixel_size(size)
    return image
