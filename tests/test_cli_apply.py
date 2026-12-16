"""``monique --switch-profile``: il percorso usato dai plugin e dalle scorciatoie."""

from __future__ import annotations

import pytest

from monique import umbriel_workspaces
from monique.models import MonitorConfig, Profile
from monique.profile_manager import ProfileManager
from monique.umbriel import UmbrielIPC
from monique.utils import save_app_settings

pytest.importorskip("gi")


class _Umbriel(UmbrielIPC):
    def __init__(self, log: list[str]) -> None:
        super().__init__()
        self.log = log

    def get_monitors(self) -> list[MonitorConfig]:
        return [MonitorConfig(name="DP-4", description="LG")]

    def apply_profile(self, profile: Profile, **kwargs) -> None:
        self.log.append("apply")


@pytest.mark.parametrize(("migrate", "expected"), [
    (True, ["capture", "apply", "settle"]), (False, ["apply"])])
def test_cli_switch_settles_workspaces(monkeypatch, migrate, expected) -> None:
    from monique.app import _apply

    log: list[str] = []
    save_app_settings({"migrate_workspaces": migrate})
    monkeypatch.setattr(umbriel_workspaces, "capture", lambda ipc: (
        log.append("capture"), umbriel_workspaces.Layout())[1])
    monkeypatch.setattr(
        umbriel_workspaces, "settle", lambda ipc, before, enabled: log.append("settle"))
    profile = Profile(name="p", monitors=[MonitorConfig(name="OLD", description="LG")])
    _apply(profile, _Umbriel(log), ProfileManager(), pin=True)
    assert log == expected
