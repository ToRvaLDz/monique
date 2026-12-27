"""Scelte di risoluzione e frequenza del pannello (senza dipendenze GTK).

Un modo corrente che non compare tra quelli elencati non viene mai mostrato
né sostituito da uno vicino: finisce nella voce "Custom" con i suoi valori.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .models import ResolutionMode

# Tolleranza sul rate: entrambe le notazioni (``@60.00Hz`` di Hyprland e
# ``@%.3fHz`` degli altri) arrotondano al più a 3 decimali
RATE_TOLERANCE = 0.01

_MODE_RE = re.compile(r"^\s*(\d+)x(\d+)@([\d.]+)")

_PRESET_LABELS = (
    (ResolutionMode.PREFERRED, "Preferred"),
    (ResolutionMode.HIGHRES, "Highest resolution"),
    (ResolutionMode.HIGHRR, "Highest refresh rate"),
)

TIMES = " × "


@dataclass(frozen=True)
class Entry:
    """Una voce del combo Risoluzione."""

    kind: str  # "preset", "size" o "custom"
    label: str
    mode: ResolutionMode | None = None
    size: tuple[int, int] | None = None


@dataclass(frozen=True)
class Selection:
    entry_index: int
    rate_index: int | None
    custom: bool
    custom_label: str | None


def parse_modes(available_modes: list[str]) -> list[tuple[int, int, float]]:
    """Parse ``WxH@R[Hz]`` strings, skipping the malformed ones."""
    parsed: list[tuple[int, int, float]] = []
    for text in available_modes:
        match = _MODE_RE.match(text)
        if match:
            parsed.append((int(match[1]), int(match[2]), float(match[3].rstrip("."))))
    return parsed


def _size_label(size: tuple[int, int]) -> str:
    return f"{size[0]}{TIMES}{size[1]}"


def format_rate(rate: float) -> str:
    """Rate with at least two decimals and at most three: ``60.00 Hz``, ``59.951 Hz``."""
    text = f"{rate:.3f}"
    if text.endswith("0"):
        text = text[:-1]
    return f"{text} Hz"


def format_custom_rate(rate: float) -> str:
    """Rate without trailing zeros, for the Custom label: ``60``, ``59.951``."""
    return f"{rate:.3f}".rstrip("0").rstrip(".")


def resolution_entries(
    res_modes: list[ResolutionMode], available_modes: list[str],
) -> list[Entry]:
    """Presets first, then the distinct sizes in first-seen order, then Custom."""
    entries: list[Entry] = []
    for mode, label in _PRESET_LABELS:
        if mode in res_modes:
            entries.append(Entry("preset", label, mode=mode))
    seen: list[tuple[int, int]] = []
    for w, h, _rate in parse_modes(available_modes):
        if (w, h) not in seen:
            seen.append((w, h))
            entries.append(Entry("size", _size_label((w, h)), size=(w, h)))
    entries.append(Entry("custom", "Custom"))
    return entries


def rate_values(size: tuple[int, int], available_modes: list[str]) -> list[float]:
    """Distinct rates offered for *size*, in listed order."""
    rates: list[float] = []
    for w, h, rate in parse_modes(available_modes):
        if (w, h) == size and rate not in rates:
            rates.append(rate)
    return rates


def rates_for(size: tuple[int, int], available_modes: list[str]) -> list[str]:
    """Rate labels offered for *size*, e.g. ``60.00 Hz``."""
    return [format_rate(r) for r in rate_values(size, available_modes)]


def _custom_index(entries: list[Entry]) -> int:
    return next(i for i, e in enumerate(entries) if e.kind == "custom")


def select_current(
    entries: list[Entry],
    available_modes: list[str],
    mode: ResolutionMode,
    w: int,
    h: int,
    rate: float,
) -> Selection:
    """Entry (and rate) that describes the monitor's current mode."""
    if mode != ResolutionMode.EXPLICIT:
        for i, entry in enumerate(entries):
            if entry.kind == "preset" and entry.mode == mode:
                return Selection(i, None, False, None)
    else:
        for i, entry in enumerate(entries):
            if entry.kind == "size" and entry.size == (w, h):
                rates = rate_values((w, h), available_modes)
                if rates:
                    closest = min(range(len(rates)), key=lambda j: abs(rates[j] - rate))
                    if abs(rates[closest] - rate) <= RATE_TOLERANCE:
                        return Selection(i, closest, False, None)
                break
    label = f"Custom: {w}{TIMES}{h} @ {format_custom_rate(rate)} Hz"
    return Selection(_custom_index(entries), None, True, label)


def apply_choice(
    entry: Entry,
    rate_index: int | None,
    w: int,
    h: int,
    rate: float,
    available_modes: list[str],
) -> tuple[ResolutionMode, int, int, float]:
    """Mode and values that result from picking *entry* (and *rate_index*)."""
    if entry.kind == "preset":
        return entry.mode, w, h, rate
    if entry.kind == "custom" or entry.size is None:
        return ResolutionMode.EXPLICIT, w, h, rate
    rates = rate_values(entry.size, available_modes)
    chosen = rate
    if rate_index is not None and 0 <= rate_index < len(rates):
        chosen = rates[rate_index]
    elif not any(abs(r - rate) <= RATE_TOLERANCE for r in rates) and rates:
        chosen = rates[0]
    return ResolutionMode.EXPLICIT, entry.size[0], entry.size[1], round(chosen, 3)
