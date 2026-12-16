"""Application entry point."""

from __future__ import annotations

import json
import sys
import time
from typing import TYPE_CHECKING

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio

from .models import Profile
from .profile_manager import ProfileManager
from .utils import APP_ID, get_active_profile, save_active_profile, save_pinned_profile

if TYPE_CHECKING:
    from .detect import IPCBackend


class MonitorApp(Adw.Application):
    """Main application class."""

    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.DEFAULT_FLAGS,
        )

    def do_activate(self) -> None:
        win = self.get_active_window()
        if win is None:
            from .window import MainWindow
            win = MainWindow(self)
        win.present()


def _cmd_list_profiles() -> int:
    mgr = ProfileManager()
    print(json.dumps(mgr.list_profiles()))
    return 0


def _cmd_current_profile() -> int:
    """Print the profile matching the live layout, not just the last applied one."""
    from .detect import detect_current_profile

    match = detect_current_profile()
    # Nessun compositore raggiungibile o layout senza corrispondenze: si ricade
    # sull'ultimo profilo applicato, l'unica informazione disponibile
    name = match.name if match else get_active_profile()
    if name:
        print(name)
        return 0
    print("")
    return 1


def _apply(profile: Profile, ipc: IPCBackend, mgr: ProfileManager, *, pin: bool) -> None:
    """Apply a profile through the compositor and record it as active.

    *pin* marks an explicit user choice the daemon must respect for the
    monitors connected right now; an automatic pick clears the pin.
    """
    from . import umbriel_workspaces
    from .umbriel import UmbrielIPC
    from .utils import load_app_settings

    settings = load_app_settings()
    migrate = isinstance(ipc, UmbrielIPC) and settings.get("migrate_workspaces", True)
    layout = umbriel_workspaces.capture(ipc) if migrate else None
    connected = [m.description for m in ipc.get_monitors() if m.description]
    ipc.apply_profile(
        profile,
        update_sddm=settings.get("update_sddm", True),
        update_greetd=settings.get("update_greetd", True),
        use_description=not settings.get("use_port_names", False),
    )
    if layout is not None:
        umbriel_workspaces.settle(
            ipc, layout, umbriel_workspaces.enabled_keys(ipc, profile))
    save_active_profile(profile.name)
    if pin and connected:
        save_pinned_profile(profile.name, connected)
    else:
        save_pinned_profile(None)
    profile.last_applied_time = time.time()
    mgr.save(profile)


def _cmd_switch_profile(name: str) -> int:
    from .detect import detect_backend

    mgr = ProfileManager()
    profile = mgr.load(name)
    if profile is None:
        print(f"error: profile '{name}' not found", file=sys.stderr)
        available = mgr.list_profiles()
        if available:
            print(f"available profiles: {', '.join(available)}", file=sys.stderr)
        return 1

    ipc = detect_backend()
    if ipc is None:
        print("error: no supported compositor detected", file=sys.stderr)
        return 1

    _apply(profile, ipc, mgr, pin=True)
    print(name)
    return 0


def _cmd_detect_profile(*, dry_run: bool = False) -> int:
    """Match the connected monitors against the saved profiles and apply the best one."""
    from .detect import detect_backend, detect_best_profile

    ipc = detect_backend()
    if ipc is None:
        print("error: no supported compositor detected", file=sys.stderr)
        return 1

    mgr = ProfileManager()
    profile = detect_best_profile(mgr, ipc)
    if profile is None:
        print("error: no profile matches the connected monitors", file=sys.stderr)
        return 1

    if not dry_run:
        _apply(profile, ipc, mgr, pin=False)

    print(profile.name)
    return 0


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(
        prog="monique",
        description="MONitor Integrated QUick Editor",
        add_help=True,
    )
    parser.add_argument(
        "--config-dir",
        metavar="PATH",
        help="Override output directory for generated monitor config files",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--list-profiles",
        action="store_true",
        help="Print available profile names as JSON array and exit",
    )
    group.add_argument(
        "--current-profile",
        action="store_true",
        help="Print the active profile name and exit (exit code 1 if none)",
    )
    group.add_argument(
        "--switch-profile",
        metavar="NAME",
        help="Apply a profile by name and exit",
    )
    group.add_argument(
        "--detect-profile",
        action="store_true",
        help="Apply the profile matching the connected monitors and exit "
             "(exit code 1 if none matches)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="With --detect-profile: print the matching profile without applying it",
    )

    # argparse intercetta --help ma lascia passare gli argomenti GTK
    args, remaining = parser.parse_known_args()

    # Override runtime della directory di output (ha priorità sulle settings)
    if args.config_dir:
        from . import utils
        utils._runtime_config_dir = args.config_dir

    if args.list_profiles:
        sys.exit(_cmd_list_profiles())
    if args.current_profile:
        sys.exit(_cmd_current_profile())
    if args.switch_profile:
        sys.exit(_cmd_switch_profile(args.switch_profile))
    if args.detect_profile:
        sys.exit(_cmd_detect_profile(dry_run=args.dry_run))

    # Nessun flag CLI: avvia la GUI passando gli argomenti residui
    sys.argv = [sys.argv[0]] + remaining
    app = MonitorApp()
    app.run(sys.argv)
