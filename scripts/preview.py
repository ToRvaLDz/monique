#!/usr/bin/env python3
"""Anteprima della GUI con backend finti: nessun compositore reale viene toccato.

Uso:  /usr/bin/python3 scripts/preview.py {hyprland,sway,niri,umbriel}
          [--v1] [--no-icc] [--custom-mode]

Non fa parte del pacchetto.  Isolamento:
  * il sorgente caricato è sempre quello del checkout (verificato e loggato);
  * le variabili dei compositori vengono rimosse prima di ogni import;
  * XDG_CONFIG_HOME punta a una directory temporanea, quindi impostazioni,
    profili, pin e config generati non toccano ~/.config.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))

# Isolamento dall'ambiente reale: prima di qualsiasi import di monique
for _var in (
    "HYPRLAND_INSTANCE_SIGNATURE", "SWAYSOCK", "I3SOCK", "NIRI_SOCKET",
    "UMBRIEL_SOCKET",
):
    os.environ.pop(_var, None)
_TMP = tempfile.mkdtemp(prefix="monique-preview-")
os.environ["XDG_CONFIG_HOME"] = _TMP

import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gio  # noqa: E402

import monique  # noqa: E402

assert Path(monique.__file__).resolve().is_relative_to((REPO / "src").resolve()), (
    f"monique caricato fuori dal checkout: {monique.__file__}"
)

from monique import window as window_mod  # noqa: E402
from monique.app import MonitorApp  # noqa: E402
from monique.hypr_config import write_hyprland_configs  # noqa: E402
from monique.hyprland import HyprlandIPC  # noqa: E402
from monique.models import (  # noqa: E402
    MonitorConfig, PositionMode, Profile, Transform, WorkspaceRule,
)
from monique.niri import NiriIPC  # noqa: E402
from monique.profile_manager import ProfileManager  # noqa: E402
from monique.sway import SwayIPC  # noqa: E402
from monique.umbriel import UmbrielIPC  # noqa: E402
from monique.utils import APP_ID  # noqa: E402

log = logging.getLogger("monique.preview")

_FLAGS = {"custom_mode": False}


def _modes(sizes: list[tuple[int, int, list[float]]], hypr: bool) -> list[str]:
    """Stringhe dei modi nel formato del backend (Hyprland: @60.00Hz, altri: @60.000Hz)."""
    fmt = "{}x{}@{:.2f}Hz" if hypr else "{}x{}@{:.3f}Hz"
    return [fmt.format(w, h, r) for w, h, rates in sizes for r in rates]


def build_monitors(hypr: bool) -> list[MonitorConfig]:
    """Monitor dei mockup, nuovi a ogni chiamata (la finestra li muta sul posto)."""
    samsung_rate = 59.951 if _FLAGS["custom_mode"] else 144.0
    return [
        MonitorConfig(
            name="HDMI-A-1", description="LG Electronics LG HDR 4K 0x00078A89",
            make="LG Electronics", model="LG HDR 4K", serial="0x00078A89",
            width=3840, height=2160, refresh_rate=60.0, x=1080, y=0,
            position_mode=PositionMode.EXPLICIT, scale=1.25, bitdepth=10,
            focus_at_startup=True,
            available_modes=_modes(
                [(3840, 2160, [60.0, 30.0]), (2560, 1440, [60.0]),
                 (1920, 1080, [60.0])], hypr),
        ),
        MonitorConfig(
            name="DP-4", description="Samsung Electric Company C27JG5x HTOM",
            make="Samsung Electric Company", model="Samsung C27JG5x",
            serial="HTOM",
            width=2560, height=1440, refresh_rate=samsung_rate, x=4152, y=0,
            position_mode=PositionMode.EXPLICIT, scale=1.0,
            available_modes=_modes(
                [(2560, 1440, [144.0, 120.0, 60.0]),
                 (1920, 1080, [144.0, 60.0])], hypr),
        ),
        MonitorConfig(
            name="DP-3", description="AOC 2757 0x0000102E",
            make="AOC", model="AOC 2757", serial="0x0000102E",
            width=1920, height=1080, refresh_rate=60.0, x=0, y=0,
            position_mode=PositionMode.EXPLICIT, scale=1.0,
            transform=Transform.ROTATE_90,
            available_modes=_modes([(1920, 1080, [60.0])], hypr),
        ),
        MonitorConfig(
            name="eDP-1", description="AU Optronics 0x328E",
            make="AU Optronics", model="AU Optronics 0x328E", serial="",
            width=1920, height=1200, refresh_rate=60.0, x=0, y=2200,
            position_mode=PositionMode.EXPLICIT, scale=1.0, enabled=False,
            available_modes=_modes([(1920, 1200, [60.0])], hypr),
        ),
    ]


def build_rules() -> list[WorkspaceRule]:
    rules = [
        WorkspaceRule(workspace="1", monitor="HDMI-A-1", default=True, persistent=True),
        WorkspaceRule(workspace="2", monitor="HDMI-A-1", persistent=True),
        WorkspaceRule(workspace="3", monitor="HDMI-A-1"),
        WorkspaceRule(workspace="4", monitor="HDMI-A-1"),
        WorkspaceRule(workspace="6", monitor="DP-4", default=True),
        WorkspaceRule(workspace="7", monitor="DP-4"),
        WorkspaceRule(workspace="8", monitor="DP-4"),
    ]
    return rules


def seed_profiles(backend: str) -> None:
    """Profili di esempio e config scritti con i writer reali (nella dir temporanea)."""
    hypr = backend == "hyprland"
    mgr = ProfileManager()
    home = Profile(name="Home Office", monitors=build_monitors(hypr),
                   workspace_rules=build_rules())
    mgr.save(home)

    laptop = build_monitors(hypr)
    for m in laptop:
        m.enabled = m.name == "eDP-1"
        if m.enabled:
            m.x, m.y = 0, 0
    mgr.save(Profile(name="Laptop only", monitors=laptop))

    meeting = build_monitors(hypr)
    meeting[1].enabled = False
    mgr.save(Profile(name="Meeting room", monitors=meeting))

    # I campi che nessun compositore riporta via IPC (default, regole) si
    # rileggono dal config scritto: lo generiamo con il writer reale
    if backend in ("hyprland", "sway"):
        write_hyprland_configs(home, fmt="both", use_description=False)


class _Preview:
    """Metodi comuni dei client finti: nessuna connessione, nessuna scrittura."""

    _hypr = False

    def get_monitors(self):
        return build_monitors(self._hypr)

    def get_workspaces(self):
        return []

    def config_paths(self, *, hypr_config_format=None):
        return [Path(_TMP) / "preview-monitors.conf"]

    def apply_profile(self, *args, **kwargs):
        log.info("apply_profile ignorato (anteprima)")

    def reload(self):
        return None

    def move_workspace_to_monitor(self, workspace, monitor):
        return None

    def prepare_apply(self, *args, **kwargs):
        return True


class PreviewHyprland(_Preview, HyprlandIPC):
    _hypr = True

    def __init__(self, v2: bool = True, icc: bool = True) -> None:
        self._preview_v2 = v2
        self._preview_icc = icc

    @property
    def supports_v2(self) -> bool:
        return self._preview_v2

    @property
    def supports_icc(self) -> bool:
        return self._preview_icc

    def batch(self, commands):
        return ""

    def command(self, cmd):
        return ""


class PreviewSway(_Preview, SwayIPC):
    def __init__(self) -> None:
        pass


class PreviewNiri(_Preview, NiriIPC):
    def __init__(self) -> None:
        pass


class PreviewUmbriel(_Preview, UmbrielIPC):
    def __init__(self) -> None:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Anteprima GUI di Monique")
    parser.add_argument("backend", choices=["hyprland", "sway", "niri", "umbriel"])
    parser.add_argument("--v1", action="store_true", help="Hyprland senza monitorv2")
    parser.add_argument("--no-icc", action="store_true", help="Hyprland senza ICC")
    parser.add_argument("--custom-mode", action="store_true",
                        help="il Samsung ha un modo fuori da available_modes")
    args, rest = parser.parse_known_args()
    _FLAGS["custom_mode"] = args.custom_mode

    logging.basicConfig(level=logging.INFO)
    log.info("monique caricato da %s", monique.__file__)
    log.info("config temporanea: %s", _TMP)

    if args.backend == "hyprland":
        ipc = PreviewHyprland(v2=not args.v1, icc=not args.no_icc)
    elif args.backend == "sway":
        ipc = PreviewSway()
    elif args.backend == "niri":
        ipc = PreviewNiri()
    else:
        ipc = PreviewUmbriel()
    seed_profiles(args.backend)

    # La finestra lega detect_backend all'import: lo sostituiamo lì
    assert hasattr(window_mod, "detect_backend"), "window.detect_backend rinominato"
    window_mod.detect_backend = lambda: ipc
    log.info("backend anteprima: %s", type(ipc).__name__)

    # L'OSD non deve mai inviare windowrule a un Hyprland reale
    window_mod.MonitorOSD._rules_set = True

    app = MonitorApp()
    app.set_application_id(APP_ID + ".Preview")
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    sys.exit(app.run([sys.argv[0]] + rest))


if __name__ == "__main__":
    main()
