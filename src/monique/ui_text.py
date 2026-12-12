"""Testi mostrati dalla GUI (senza dipendenze GTK, quindi testabili)."""

from __future__ import annotations

from .models import MonitorConfig

SEP = " · "  # separatore "·"
TIMES = " × "  # "×" con gli spazi


def monitor_title(m: MonitorConfig, use_port_names: bool = False) -> str:
    """Nome mostrato per un monitor: modello, o porta con ``use_port_names``."""
    if use_port_names:
        return m.name or m.model or m.description or "?"
    return m.model or m.description or m.name or "?"


def format_size(m: MonitorConfig) -> str:
    """Risoluzione fisica a monitor ruotato, es. ``1080 × 1920``."""
    w, h = m.physical_size_rotated
    return f"{w}{TIMES}{h}"


def format_hz(rate: float) -> str:
    """Frequenza senza zeri superflui: ``60 Hz``, ``59.95 Hz``."""
    text = f"{rate:.2f}".rstrip("0").rstrip(".")
    return f"{text} Hz"


def format_scale(scale: float) -> str:
    """Scala per il chip del canvas, es. ``× 1.25``."""
    return f"× {scale:g}"


def header_subtitle(compositor: str, total: int, enabled: int) -> str:
    """Sottotitolo dell'header, es. ``Hyprland · 4 monitors, 3 active``."""
    noun = "monitor" if total == 1 else "monitors"
    return f"{compositor}{SEP}{total} {noun}, {enabled} active"


def picker_subtitle(m: MonitorConfig, use_port_names: bool = False) -> str:
    """Riga sotto il nome nel selettore: ``porta · produttore seriale``."""
    maker = " ".join(p for p in (m.make, m.serial) if p)
    if use_port_names or monitor_title(m, use_port_names) == m.name:
        return maker or m.name
    return SEP.join(p for p in (m.name, maker) if p)


def picker_detail(m: MonitorConfig) -> str:
    """Dettaglio di una riga del popover: ``porta · W × H``, solo porta se disabilitato."""
    if not m.enabled:
        return m.name
    return f"{m.name}{SEP}{format_size(m)}"


# ── Valori "non impostato" delle workspace rules ─────────────────────────

UNSET = -1
TRISTATE_LABELS = ("Unset", "Off", "On")


def format_unset(value: int) -> str:
    """-1 si mostra come ``Unset``, gli altri valori come numero."""
    return "Unset" if value == UNSET else str(value)


def parse_unset(text: str) -> int | None:
    """Inverse of ``format_unset``; ``None`` when the text is neither."""
    text = text.strip()
    if text.lower() == "unset":
        return UNSET
    try:
        return int(text)
    except ValueError:
        return None


def tristate_to_index(value: int) -> int:
    """-1/0/1 -> posizione in Unset/Off/On (valori anomali contano come Unset)."""
    return value + 1 if value in (-1, 0, 1) else 0


def tristate_from_index(index: int) -> int:
    """Posizione in Unset/Off/On -> -1/0/1."""
    return index - 1
