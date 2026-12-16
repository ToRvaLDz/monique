"""Spostamento dei workspace sul monitor principale in Umbriel."""

from __future__ import annotations

import pytest

from monique import umbriel_workspaces as uw
from monique.models import MonitorConfig, Profile

LG, AOC, SAM = "LG HDR 4K", "AOC 2757", "Samsung C27JG5x"
# Ordine interno di Umbriel: l'AOC viene prima del principale
CONNECTORS = {"DP-3": AOC, "DP-4": LG, "HDMI-A-1": SAM}


class FakeUmbriel:
    """Riproduce evacuazione, indici posizionali e attivazione di Umbriel."""

    def __init__(self, layout: dict[str, list[list[str]]]) -> None:
        self.on = dict.fromkeys(CONNECTORS, True)
        self.next_id = 0
        self.spaces = {
            out: [self._new(w) for w in layout.get(out, [[]])] for out in CONNECTORS}
        self.active = {out: ws[0]["id"] for out, ws in self.spaces.items()}
        self.focus = ("DP-4", "")
        self.fail_moves = False

    def _new(self, windows: list[str]) -> dict:
        self.next_id += 1
        return {"id": f"ws-{self.next_id}", "windows": list(windows)}

    def _prune(self, out: str) -> None:
        kept = [w for w in self.spaces[out] if w["windows"]] or [self._new([])]
        self.spaces[out] = kept
        if self.active[out] not in {w["id"] for w in kept}:
            self.active[out] = kept[0]["id"]

    def disable(self, out: str) -> None:
        """Evacuate to the first live output, with new ids (like Umbriel)."""
        self.on[out] = False
        refuge = next(o for o in CONNECTORS if self.on[o])
        self.spaces[refuge] += [
            {**self._new(w["windows"]), "back": w.get("back", out)}
            for w in self.spaces[out] if w["windows"]]
        self.spaces[out] = []
        self._prune(out)

    def enable(self, out: str) -> None:
        """Bring back what Umbriel itself evacuated from *out*."""
        self.on[out] = True
        for other, spaces in self.spaces.items():
            back = [w for w in spaces if w.get("back") == out]
            self.spaces[other] = [w for w in spaces if w not in back]
            self.spaces[out] += [self._new(w["windows"]) for w in back]
            self._prune(other)
        self._prune(out)

    def where(self, window: str) -> str:
        return next(
            o for o, spaces in self.spaces.items() for w in spaces if window in w["windows"])

    # ── API usata dal modulo ──
    def get_monitors(self) -> list[MonitorConfig]:
        return [MonitorConfig(name=n, description=d, enabled=self.on[n])
                for n, d in CONNECTORS.items()]

    def get_workspaces(self) -> list[dict]:
        return [
            {"id": w["id"], "index": i, "output": out,
             "active": self.active[out] == w["id"],
             "focused": self.focus[0] == out and self.active[out] == w["id"],
             "focused_window": self.focus[1]}
            for out, spaces in self.spaces.items() for i, w in enumerate(spaces, 1)]

    def get_windows(self) -> list[dict]:
        return [{"id": x, "workspace": w["id"]}
                for spaces in self.spaces.values() for w in spaces for x in w["windows"]]

    def action(self, name: str, **f) -> None:
        if name == "workspace-move-to-output":
            if self.fail_moves:
                raise RuntimeError("session is locked")
            ws = self.spaces[f["output"]].pop(f["workspace"] - 1)
            ws.pop("back", None)
            self.spaces[f["destination"]].append(ws)
            self.active[f["destination"]] = ws["id"]
            self.focus = (f["destination"], (ws["windows"] or [""])[0])
            self._prune(f["output"])
        elif name == "workspace-switch":
            self.active[f["output"]] = self.spaces[f["output"]][f["workspace"] - 1]["id"]
            self.focus = (f["output"], "")
        elif name == "window-focus":
            out = self.where(f["window"])
            self.active[out] = next(
                w["id"] for w in self.spaces[out] if f["window"] in w["windows"])
            self.focus = (out, f["window"])


def _profile(*enabled: str) -> Profile:
    # Connettori volutamente vecchi: conta solo la descrizione
    return Profile(name="p", monitors=[
        MonitorConfig(name=f"OLD-{i}", description=d, enabled=d in enabled)
        for i, d in enumerate((LG, AOC, SAM))])


def _switch(ipc: FakeUmbriel, *enabled: str) -> int:
    before = uw.capture(ipc)
    for out, desc in CONNECTORS.items():
        if desc in enabled and not ipc.on[out]:
            ipc.enable(out)
    for out, desc in CONNECTORS.items():
        if ipc.on[out] and desc not in enabled:
            ipc.disable(out)
    return uw.settle(ipc, before, uw.enabled_keys(ipc, _profile(*enabled)), sleep=lambda _: None)


@pytest.fixture
def desk() -> FakeUmbriel:
    ipc = FakeUmbriel({
        "DP-3": [["aoc"]], "DP-4": [["term"], ["code"]],
        "HDMI-A-1": [["mail"], ["chat", "chat2"], ["web"]]})
    ipc.focus = ("DP-4", "term")
    return ipc


def test_disabled_monitor_goes_to_the_primary(desk):
    assert _switch(desk, LG, AOC) == 3
    assert [desk.where(w) for w in ("mail", "chat", "web")] == ["DP-4"] * 3
    assert desk.where("aoc") == "DP-3"
    # un workspace resta un workspace, nell'ordine di partenza
    assert [w["windows"] for w in desk.spaces["DP-4"]] == [
        ["term"], ["code"], ["mail"], ["chat", "chat2"], ["web"]]


def test_focus_and_visible_workspace_are_kept(desk):
    shown = desk.active["DP-4"]
    _switch(desk, LG, AOC)
    assert desk.focus == ("DP-4", "term")
    assert desk.active["DP-4"] == shown


def test_workspaces_come_back_with_their_monitor(desk):
    _switch(desk, LG, AOC)
    assert _switch(desk, LG, AOC, SAM) == 3
    assert [w["windows"] for w in desk.spaces["HDMI-A-1"] if w["windows"]] == [
        ["mail"], ["chat", "chat2"], ["web"]]
    assert desk.where("term") == "DP-4"
    assert uw._load_records() == []


def test_home_survives_several_switches(desk):
    _switch(desk, LG, AOC)
    _switch(desk, LG)
    assert desk.where("aoc") == "DP-4"
    _switch(desk, LG, AOC)
    assert (desk.where("aoc"), desk.where("mail")) == ("DP-3", "DP-4")
    _switch(desk, SAM)
    assert desk.where("term") == "HDMI-A-1"
    _switch(desk, LG, AOC, SAM)
    assert [desk.where(w) for w in ("aoc", "mail", "term")] == ["DP-3", "HDMI-A-1", "DP-4"]


def test_umbriel_does_not_steal_back_what_is_home(desk):
    """Evacuati dalla LG alla Samsung, che è casa loro: al ritorno della LG
    Umbriel li rivorrebbe lì."""
    _switch(desk, LG, AOC)
    _switch(desk, SAM)
    _switch(desk, LG, AOC, SAM)
    assert [desk.where(w) for w in ("mail", "chat", "web")] == ["HDMI-A-1"] * 3
    assert [desk.where(w) for w in ("term", "code", "aoc")] == ["DP-4", "DP-4", "DP-3"]
    assert uw._load_records() == []


def test_a_returning_monitor_shows_its_workspace_not_a_placeholder(desk):
    _switch(desk, AOC, SAM)
    _switch(desk, LG, AOC, SAM)
    shown = next(w for w in desk.spaces["DP-4"] if w["id"] == desk.active["DP-4"])
    assert shown["windows"] == ["term"]


def test_reapplying_the_same_profile_moves_nothing(desk):
    _switch(desk, LG, AOC)
    assert _switch(desk, LG, AOC) == 0
    _switch(desk, LG, AOC, SAM)
    assert desk.where("mail") == "HDMI-A-1"


def test_workspace_moved_by_the_user_stays_there(desk):
    _switch(desk, LG, AOC)
    ws = next(w for w in desk.get_workspaces()
              if w["id"] in {x["workspace"] for x in desk.get_windows() if x["id"] == "mail"})
    desk.action("workspace-move-to-output", destination="DP-3",
                workspace=ws["index"], output=ws["output"])
    _switch(desk, LG, AOC, SAM)
    assert desk.where("mail") == "DP-3"
    assert desk.where("web") == "HDMI-A-1"


def test_a_window_dragged_into_a_native_workspace_does_not_drag_it_away(desk):
    _switch(desk, LG, AOC)
    for space in desk.spaces["DP-4"]:
        if "mail" in space["windows"]:
            space["windows"].remove("mail")
    desk.spaces["DP-4"][0]["windows"].append("mail")
    desk._prune("DP-4")
    _switch(desk, LG, AOC, SAM)
    assert desk.where("term") == "DP-4"


def test_home_is_kept_while_the_receiving_monitor_is_away(desk):
    """LG in standby: i workspace parcheggiati lì non perdono la loro origine."""
    _switch(desk, LG, AOC)
    desk.disable("DP-4")
    uw.settle(desk, uw.capture(desk), [AOC], sleep=lambda _: None)
    assert {r.home for r in uw._load_records()} == {SAM}


def test_refused_moves_do_not_raise(desk):
    desk.fail_moves = True
    assert _switch(desk, LG, AOC) == 0


def test_timeout_does_not_hang(desk, monkeypatch):
    monkeypatch.setattr(uw, "SETTLE_TIMEOUT_S", 0.0)
    before = uw.capture(desk)
    uw.settle(desk, before, [LG, AOC], sleep=lambda _: None)
    assert desk.where("mail") == "DP-4"


def test_unreachable_compositor_is_skipped():
    class Down:
        def get_monitors(self):
            raise OSError("down")

    assert uw.capture(Down()) is None
    assert uw.settle(Down(), None, [LG]) == 0


def test_corrupt_state_is_ignored(desk):
    uw.state_path().parent.mkdir(parents=True)
    uw.state_path().write_text('[{"workspace": 1}]')
    assert _switch(desk, LG, AOC) == 3
