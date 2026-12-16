"""Move workspaces to the primary monitor when a profile disables theirs (Umbriel).

Umbriel sposta da solo i workspace di un output disabilitato, ma sul primo
output attivo della sua lista interna, non sul principale del profilo.  Qui si
fotografa la disposizione prima dell'apply e la si corregge dopo.

Uno spostamento esplicito cancella il ritorno automatico di Umbriel: il monitor
d'origine viene quindi ricordato in un file di runtime, condiviso tra GUI e
demone.  Gli output scollegati fisicamente restano a Umbriel: un monitor che va
in standby sparisce per un secondo e il suo ritorno nativo funziona già.
"""

from __future__ import annotations

import logging
import os
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from .models import MonitorConfig, Profile
from .umbriel import UmbrielIPC, _live_match
from .utils import read_json, write_json

log = logging.getLogger(__name__)

SETTLE_TIMEOUT_S = 3.0
SETTLE_POLL_S = 0.05
_IPC_ERRORS = (OSError, RuntimeError, ValueError)


@dataclass(frozen=True)
class Group:
    """The windows of one workspace, and where they belong.

    ``output`` e ``home`` sono chiavi di monitor (vedi ``_keys``), non
    connettori.  ``active`` dice se il workspace era quello visibile a casa sua.
    ``pull`` è il monitor su cui Umbriel lo riporterà da solo appena torna acceso:
    vale per ciò che ha evacuato lui e che nessuno ha poi spostato.
    """

    workspace: str
    windows: tuple[str, ...]
    output: str
    home: str
    active: bool
    pull: str = ""


@dataclass(frozen=True)
class Layout:
    """Snapshot of the desktop taken before an apply."""

    groups: tuple[Group, ...] = ()
    active: tuple[tuple[str, str], ...] = ()  # (chiave monitor, id workspace)
    focused_window: str = ""


def state_path() -> Path:
    """Return the runtime file that remembers the original monitors."""
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return Path(runtime) / "monique" / "umbriel-workspaces.json"


def _load_records() -> list[Group]:
    try:
        data = read_json(state_path())
        return [
            Group(
                workspace=str(r["workspace"]), windows=tuple(map(str, r["windows"])),
                output=str(r["output"]), home=str(r["home"]), active=bool(r["active"]),
                pull=str(r.get("pull", "")),
            )
            for r in data or []
        ]
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.warning("Ignoring unreadable workspace state: %s", e)
        return []


def _save_records(records: list[Group]) -> None:
    path = state_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_json(path, [asdict(r) for r in records])
    except OSError as e:
        log.warning("Cannot save workspace state: %s", e)


def _keys(monitors: list[MonitorConfig]) -> dict[str, str]:
    """Map connector -> stable key: the description, or the connector for twins."""
    seen = Counter(m.description for m in monitors)
    return {
        m.name: m.description if m.description and seen[m.description] == 1 else m.name
        for m in monitors
    }


def _windows_by_workspace(ipc: UmbrielIPC) -> dict[str, tuple[str, ...]]:
    found: dict[str, tuple[str, ...]] = {}
    for win in ipc.get_windows():
        ws = win.get("workspace")
        if ws:
            found = {**found, ws: (*found.get(ws, ()), str(win["id"]))}
    return found


def _is_same(record: Group, workspace: str, windows: tuple[str, ...]) -> bool:
    """True if *record* describes this workspace.

    Dopo un giro di standby Umbriel ricrea il workspace con un altro id: allora
    contano le finestre, purché non ce ne siano di estranee.
    """
    common = set(record.windows) & set(windows)
    return bool(common) and (
        record.workspace == workspace or set(windows) <= set(record.windows))


def _capture(ipc: UmbrielIPC) -> Layout:
    monitors = ipc.get_monitors()
    keys = _keys(monitors)
    # Un output spento mostra un workspace segnaposto: non è una scelta dell'utente
    lit = {m.name for m in monitors if m.enabled}
    windows = _windows_by_workspace(ipc)
    records = _load_records()
    workspaces = ipc.get_workspaces()

    groups: list[Group] = []
    for ws in workspaces:
        wins, output = windows.get(ws["id"], ()), keys.get(ws["output"])
        if not wins or output is None:
            continue
        # Un workspace che l'utente ha poi spostato altrove non torna più a casa
        record = next(
            (r for r in records if r.output == output and _is_same(r, ws["id"], wins)), None)
        groups.append(Group(
            workspace=ws["id"], windows=wins, output=output,
            home=record.home if record else output,
            active=record.active if record else bool(ws.get("active")),
            pull=record.pull if record else "",
        ))

    focused = next((ws for ws in workspaces if ws.get("focused")), {})
    return Layout(
        groups=tuple(groups),
        active=tuple(
            (keys[ws["output"]], ws["id"])
            for ws in workspaces if ws.get("active") and ws["output"] in lit),
        focused_window=focused.get("focused_window") or "",
    )


def capture(ipc: UmbrielIPC) -> Layout | None:
    """Snapshot the workspaces before an apply; None if Umbriel does not answer."""
    try:
        return _capture(ipc)
    except (*_IPC_ERRORS, KeyError, TypeError) as e:
        log.warning("Cannot read Umbriel workspaces: %s", e)
        return None


def enabled_keys(ipc: UmbrielIPC, profile: Profile) -> list[str]:
    """Keys of the connected monitors *profile* enables, the primary first."""
    try:
        live = ipc.get_monitors()
    except _IPC_ERRORS as e:
        log.warning("Cannot read Umbriel outputs: %s", e)
        return []
    keys = _keys(live)
    matches = [_live_match(m, live) for m in profile.monitors if m.enabled]
    return [keys[m.name] for m in matches if m is not None]


def live_enabled_keys(ipc: UmbrielIPC) -> list[str]:
    """Keys of the monitors currently enabled."""
    try:
        live = ipc.get_monitors()
    except _IPC_ERRORS as e:
        log.warning("Cannot read Umbriel outputs: %s", e)
        return []
    keys = _keys(live)
    return [keys[m.name] for m in live if m.enabled]


def _target(group: Group, enabled: list[str]) -> str:
    """Monitor the group must end up on."""
    if group.home in enabled:
        return group.home
    return group.output if group.output in enabled else enabled[0]


def _locate(group: Group, ipc: UmbrielIPC) -> dict | None:
    """Find the workspace that now holds the group's windows."""
    windows = _windows_by_workspace(ipc)
    wanted = set(group.windows)
    scored = [
        (len(wanted & set(windows.get(ws["id"], ()))), ws) for ws in ipc.get_workspaces()]
    best = max(scored, key=lambda s: s[0], default=(0, None))
    return best[1] if best[0] else None


def _pulled_away(group: Group, target: str, enabled: list[str]) -> bool:
    """True if Umbriel is about to take the group somewhere else than *target*."""
    return group.pull in enabled and group.pull != target


def _wait_settled(
    ipc: UmbrielIPC, targets: dict[Group, str], enabled: list[str],
    sleep: Callable[[float], None],
) -> bool:
    """Wait until targets are on and Umbriel has finished its own moves."""

    def ready(group: Group, keys: dict[str, str], on: set[str]) -> bool:
        ws = _locate(group, ipc)
        if ws is None:
            return True
        place = keys.get(ws["output"])
        if group.pull in enabled:
            return place == group.pull
        return place in on and place in enabled

    deadline = time.monotonic() + SETTLE_TIMEOUT_S
    while True:
        live = ipc.get_monitors()
        keys = _keys(live)
        on = {keys[m.name] for m in live if m.enabled}
        if set(targets.values()) <= on and all(
                ready(g, keys, on) for g in targets):
            return True
        if time.monotonic() >= deadline:
            return False
        sleep(SETTLE_POLL_S)


def _move(ipc: UmbrielIPC, group: Group, target: str) -> Group | None:
    """Move one group to *target*; return it updated, None if it is gone."""
    connectors = {key: name for name, key in _keys(ipc.get_monitors()).items()}
    # Gli indici cambiano a ogni spostamento: si rilegge sempre la posizione
    ws = _locate(group, ipc)
    if ws is None:
        return None
    if ws["output"] == connectors[target]:
        # Ce l'ha portato Umbriel: conserva il proprio ritorno automatico
        origin = group.pull or group.output
        pull = origin if origin != target and group.output != target else ""
        return replace(group, workspace=ws["id"], output=target, pull=pull)
    ipc.action(
        "workspace-move-to-output", destination=connectors[target],
        workspace=ws["index"], output=ws["output"],
    )
    return replace(group, workspace=ws["id"], output=target, pull="")


def _restore_view(ipc: UmbrielIPC, before: Layout, moved: list[Group]) -> None:
    """Undo the workspace switches and the focus change the moves caused."""
    keys = _keys(ipc.get_monitors())
    was_active = dict(before.active)
    for target in dict.fromkeys(g.output for g in moved):
        home_active = next(
            (g.workspace for g in moved if g.output == target and g.active), None)
        current = {
            ws["id"]: ws for ws in ipc.get_workspaces() if keys.get(ws["output"]) == target}
        wanted = current.get(was_active.get(target, "")) or current.get(home_active or "")
        if wanted and not wanted.get("active"):
            ipc.action("workspace-switch", workspace=wanted["index"], output=wanted["output"])
    if before.focused_window in {str(w["id"]) for w in ipc.get_windows()}:
        ipc.action("window-focus", window=before.focused_window)


def _pending_records(before: Layout, enabled: list[str]) -> list[Group]:
    """Saved records whose workspace waits elsewhere for its monitor to return."""
    captured = {
        w for g in before.groups if g.home != g.output or g.pull for w in g.windows}
    alive = {w for g in before.groups for w in g.windows}
    return [
        r for r in _load_records()
        if r.output not in enabled
        and alive & set(r.windows) and not captured & set(r.windows)
    ]


def settle(
    ipc: UmbrielIPC, before: Layout | None, enabled: list[str],
    *, sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Fix the placement after an apply; return how many workspaces moved.

    *enabled* sono le chiavi dei monitor accesi, il principale per primo.  I
    workspace dei monitor spenti vanno sul principale; quelli il cui monitor
    d'origine è di nuovo acceso tornano lì.
    """
    if before is None or not enabled:
        return 0
    targets = {g: _target(g, enabled) for g in before.groups}
    leaving = {
        g: t for g, t in targets.items() if t != g.output or _pulled_away(g, t, enabled)}
    placed = [g for g in before.groups if g not in leaving]
    pending = _pending_records(before, enabled)
    moved: list[Group] = []
    try:
        if leaving:
            if not _wait_settled(ipc, leaving, enabled, sleep):
                log.warning("Umbriel outputs still unsettled, moving workspaces anyway")
            for group, target in leaving.items():
                try:
                    done = _move(ipc, group, target)
                except (*_IPC_ERRORS, KeyError) as e:
                    log.warning("Cannot move workspace %s: %s", group.workspace, e)
                    continue
                moved = [*moved, done] if done else moved
            if moved:
                _restore_view(ipc, before, moved)
                log.info("Moved %d workspace(s): %s", len(moved),
                         sorted({g.output for g in moved}))
    except (*_IPC_ERRORS, KeyError, TypeError) as e:
        log.warning("Workspace migration incomplete: %s", e)

    kept = [g for g in [*placed, *moved] if g.home != g.output or g.pull]
    _save_records([*kept, *pending])
    return len(moved)
