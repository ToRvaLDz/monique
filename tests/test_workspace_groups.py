"""Seam gi-free dei gruppi di workspace rules: _rules resta l'unico stato."""

from monique.models import WorkspaceRule
from monique.workspace_groups import (
    Group, flatten, group_rules, move_within_group, set_monitor,
)

NAMES = ["HDMI-A-1", "DP-4"]


def _r(ws: str, monitor: str = "") -> WorkspaceRule:
    return WorkspaceRule(workspace=ws, monitor=monitor)


def _mixed() -> list[WorkspaceRule]:
    return [
        _r("1", "DP-4"), _r("2", "HDMI-A-1"), _r("3"), _r("4", "DP-4"),
        _r("5", "GONE-1"), _r("6", "HDMI-A-1"), _r("7", "GONE-1"),
    ]


def test_groups_follow_monitor_order_then_none_then_unknown():
    groups = group_rules(_mixed(), NAMES)
    assert groups == (
        Group("HDMI-A-1", (1, 5)),
        Group("DP-4", (0, 3)),
        Group("", (2,)),
        Group("GONE-1", (4, 6)),
    )


def test_indices_ascend_inside_a_group():
    for group in group_rules(_mixed(), NAMES):
        assert list(group.rule_indices) == sorted(group.rule_indices)


def test_monitors_without_rules_have_no_group():
    groups = group_rules([_r("1", "DP-4")], NAMES)
    assert [g.key for g in groups] == ["DP-4"]


def test_flatten_is_the_identity_on_rules():
    rules = _mixed()
    assert flatten(group_rules(rules, NAMES), rules) == rules


def test_flatten_places_every_rule_exactly_once():
    rules = _mixed()
    flat = flatten(group_rules(rules, NAMES), rules)
    assert len(flat) == len(rules)
    assert sorted(r.workspace for r in flat) == sorted(r.workspace for r in rules)


def test_move_inside_a_group_reorders_only_that_group():
    rules = _mixed()
    moved = move_within_group(rules, 1, 5, NAMES)  # HDMI-A-1: 2 -> dopo 6
    assert moved is not None
    assert [r.workspace for r in moved] == ["1", "3", "4", "5", "6", "2", "7"]
    # gli indici dei gruppi non coinvolti restano coerenti: il globale cambia
    # solo per lo spostamento richiesto
    assert [r.workspace for r in rules] == ["1", "2", "3", "4", "5", "6", "7"]


def test_cross_group_move_is_refused_and_leaves_the_list_untouched():
    rules = _mixed()
    before = list(rules)
    assert move_within_group(rules, 0, 1, NAMES) is None  # DP-4 -> HDMI-A-1
    assert rules == before


def test_unknown_monitor_groups_by_its_name():
    rules = _mixed()
    moved = move_within_group(rules, 4, 6, NAMES)  # GONE-1 con GONE-1
    assert moved is not None
    assert [r.workspace for r in moved] == ["1", "2", "3", "4", "6", "7", "5"]


def test_out_of_range_move_is_refused():
    assert move_within_group(_mixed(), 0, 99, NAMES) is None
    assert move_within_group(_mixed(), -1, 0, NAMES) is None


def test_set_monitor_regroups_without_changing_the_global_order():
    rules = _mixed()
    updated = set_monitor(rules, 0, "HDMI-A-1")
    assert [r.workspace for r in updated] == [r.workspace for r in rules]
    assert updated[0].monitor == "HDMI-A-1"
    assert rules[0].monitor == "DP-4"  # lista e regola originali intatte
    groups = group_rules(updated, NAMES)
    assert groups[0] == Group("HDMI-A-1", (0, 1, 5))
    assert groups[1] == Group("DP-4", (3,))
