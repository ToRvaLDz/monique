"""Palette del canvas dipendente dal tema (senza dipendenze GTK).

I valori scuri sono quelli del mockup approvato; quelli chiari li replicano
su una base chiara.  Ogni colore è una tupla RGBA con componenti in 0..1.
"""

from __future__ import annotations

from dataclasses import dataclass

RGBA = tuple[float, float, float, float]

# Blu di libadwaita 1.5, usato quando il runtime non espone l'accento di sistema
DEFAULT_ACCENT: tuple[float, float, float] = (0x35 / 255, 0x84 / 255, 0xE4 / 255)


@dataclass(frozen=True)
class Palette:
    bg: RGBA
    dot: RGBA
    card: RGBA
    card_border: RGBA
    sel_fill: RGBA
    sel_border: RGBA
    sel_ring: RGBA
    chip_sel: RGBA
    chip: RGBA
    star: RGBA
    dis_fill: RGBA
    dis_border: RGBA
    dis_text: RGBA
    dis_chip_text: RGBA
    clamshell: RGBA
    text: RGBA
    text_dim: RGBA
    text_dim_sel: RGBA


def _rgb(hex_value: int) -> tuple[float, float, float]:
    return (
        ((hex_value >> 16) & 0xFF) / 255,
        ((hex_value >> 8) & 0xFF) / 255,
        (hex_value & 0xFF) / 255,
    )


def _with_alpha(rgb: tuple[float, float, float], alpha: float) -> RGBA:
    return (rgb[0], rgb[1], rgb[2], alpha)


def canvas_palette(dark: bool, accent: tuple[float, ...] = DEFAULT_ACCENT) -> Palette:
    """Return the palette for the dark or light theme with the given accent."""
    acc = (accent[0], accent[1], accent[2])
    clamshell = (0.55, 0.45, 0.15, 1.0)
    if dark:
        ink = (1.0, 1.0, 1.0)
        return Palette(
            bg=_with_alpha(_rgb(0x1E1E1E), 1.0),
            dot=_with_alpha(ink, 0.09),
            card=_with_alpha(_rgb(0x363639), 1.0),
            card_border=_with_alpha(ink, 0.14),
            sel_fill=_with_alpha(acc, 0.24),
            sel_border=_with_alpha(acc, 1.0),
            sel_ring=_with_alpha(acc, 0.25),
            chip_sel=_with_alpha(acc, 0.45),
            chip=_with_alpha(ink, 0.12),
            star=_with_alpha(_rgb(0xF6D32D), 1.0),
            dis_fill=_with_alpha(ink, 0.03),
            dis_border=_with_alpha(ink, 0.28),
            dis_text=_with_alpha(ink, 0.55),
            dis_chip_text=_with_alpha(ink, 0.70),
            clamshell=clamshell,
            text=_with_alpha(ink, 1.0),
            text_dim=_with_alpha(ink, 0.60),
            text_dim_sel=_with_alpha(ink, 0.75),
        )
    ink = (0.0, 0.0, 0.0)
    return Palette(
        bg=_with_alpha(_rgb(0xEBEBED), 1.0),
        dot=_with_alpha(ink, 0.09),
        card=_with_alpha((1.0, 1.0, 1.0), 1.0),
        card_border=_with_alpha(ink, 0.14),
        sel_fill=_with_alpha(acc, 0.24),
        sel_border=_with_alpha(acc, 1.0),
        sel_ring=_with_alpha(acc, 0.25),
        chip_sel=_with_alpha(acc, 0.45),
        chip=_with_alpha(ink, 0.08),
        star=_with_alpha(_rgb(0xE5A50A), 1.0),
        dis_fill=_with_alpha(ink, 0.03),
        dis_border=_with_alpha(ink, 0.28),
        dis_text=_with_alpha(ink, 0.55),
        dis_chip_text=_with_alpha(ink, 0.70),
        clamshell=clamshell,
        text=_with_alpha(_rgb(0x1E1E1E), 1.0),
        text_dim=_with_alpha(ink, 0.60),
        text_dim_sel=_with_alpha(ink, 0.75),
    )
