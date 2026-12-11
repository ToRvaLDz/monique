"""Rilevamento del compositore attivo e del profilo che descrive il layout corrente.

Modulo volutamente privo di dipendenze GTK: viene usato sia dalla CLI che dal
daemon, ed è quindi testabile senza un compositore in esecuzione.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from .hyprland import HyprlandIPC
from .models import Profile
from .niri import NiriIPC
from .profile_manager import ProfileManager
from .sway import SwayIPC
from .umbriel import UmbrielIPC, env_umbriel_socket, find_umbriel_socket

log = logging.getLogger(__name__)

IPCBackend = HyprlandIPC | NiriIPC | SwayIPC | UmbrielIPC

# Mostrato dalla GUI quando detect_backend() non trova alcun compositore
NO_COMPOSITOR_MESSAGE = (
    "No supported compositor detected (Hyprland, Sway, Niri or Umbriel)"
)


def detect_backend() -> IPCBackend | None:
    """Auto-detect the running compositor.

    First checks environment variables, then probes XDG_RUNTIME_DIR
    for compositor sockets (handles race condition at login when env vars
    are not yet exported to the systemd user manager).
    """
    # Umbriel per primo: dentro Umbriel annidato in un altro compositore le
    # variabili dell'esterno restano nell'ambiente, ma il suo socket combacia
    # solo col display della sessione più interna
    if env_umbriel_socket():
        return UmbrielIPC()
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return HyprlandIPC()
    if os.environ.get("NIRI_SOCKET"):
        return NiriIPC()
    if os.environ.get("SWAYSOCK"):
        return SwayIPC()

    # Fallback: scan for compositor sockets in XDG_RUNTIME_DIR
    xdg = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    xdg_path = Path(xdg)

    # Hyprland: look for $XDG_RUNTIME_DIR/hypr/<signature>/.socket.sock
    hypr_dir = xdg_path / "hypr"
    if hypr_dir.is_dir():
        for child in hypr_dir.iterdir():
            if child.is_dir() and (child / ".socket.sock").exists():
                os.environ["HYPRLAND_INSTANCE_SIGNATURE"] = child.name
                log.info("Found Hyprland socket: %s", child.name)
                return HyprlandIPC()

    # Niri: look for $XDG_RUNTIME_DIR/niri.*.sock
    for sock in xdg_path.glob("niri.*.sock"):
        if sock.is_socket():
            os.environ["NIRI_SOCKET"] = str(sock)
            log.info("Found Niri socket: %s", sock.name)
            return NiriIPC()

    # Sway: look for $XDG_RUNTIME_DIR/sway-ipc.*.sock
    for sock in xdg_path.glob("sway-ipc.*.sock"):
        if sock.is_socket():
            os.environ["SWAYSOCK"] = str(sock)
            log.info("Found Sway socket: %s", sock.name)
            return SwayIPC()

    # Umbriel: last, a stale socket file must not hide a live compositor
    umbriel_sock = find_umbriel_socket(xdg_path)
    if umbriel_sock:
        os.environ["UMBRIEL_SOCKET"] = str(umbriel_sock)
        log.info("Found Umbriel socket: %s", umbriel_sock.name)
        return UmbrielIPC()

    return None


def _match(
    manager: ProfileManager | None,
    ipc: IPCBackend | None,
    *,
    exact_config: bool,
) -> Profile | None:
    """Match the live compositor layout against the saved profiles."""
    ipc = ipc or detect_backend()
    if ipc is None:
        return None

    try:
        monitors = ipc.get_monitors()
    except (OSError, ValueError) as e:
        log.warning("Cannot read monitors from compositor: %s", e)
        return None

    fingerprint = sorted(m.description for m in monitors if m.description)
    if not fingerprint:
        return None

    manager = manager or ProfileManager()
    return manager.find_best_match(fingerprint, monitors, exact_config=exact_config)


def detect_current_profile(
    manager: ProfileManager | None = None,
    ipc: IPCBackend | None = None,
) -> Profile | None:
    """Return the saved profile that describes the live layout.

    Matching is exact (position/scale/transform/resolution of every monitor),
    the same criterion the GUI uses to preselect a profile: it answers "which
    profile is applied right now".  Returns ``None`` when no compositor is
    reachable or no saved profile describes the current layout.
    """
    return _match(manager, ipc, exact_config=True)


def detect_best_profile(
    manager: ProfileManager | None = None,
    ipc: IPCBackend | None = None,
) -> Profile | None:
    """Return the profile best suited to the connected monitors.

    Matching is by fingerprint, the same criterion the daemon uses on hotplug:
    it answers "which profile *should* be applied", regardless of the layout
    in place, so it also works when the wrong profile is currently active.
    """
    return _match(manager, ipc, exact_config=False)
