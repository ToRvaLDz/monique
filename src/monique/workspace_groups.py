"""Raggruppamento delle workspace rules per monitor (senza dipendenze GTK).

``_rules`` resta l'unico stato e il suo ordine è quello salvato: i gruppi sono
una vista di indici dentro quella lista.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from .models import WorkspaceRule


@dataclass(frozen=True)
class Group:
    """Un gruppo: chiave (nome monitor, "" senza monitor) e indici globali crescenti."""

    key: str
    rule_indices: tuple[int, ...]


def _key_of(rule: WorkspaceRule) -> str:
    """Chiave di gruppo: il monitor della regola, anche se non più collegato."""
    return rule.monitor


def group_rules(
    rules: list[WorkspaceRule], monitor_names: list[str],
) -> tuple[Group, ...]:
    """Group the rules: monitors in order, then "no monitor", then unknown ones."""
    by_key: dict[str, list[int]] = {}
    for i, rule in enumerate(rules):
        by_key.setdefault(_key_of(rule), []).append(i)

    groups: list[Group] = []
    for name in monitor_names:
        if name in by_key:
            groups.append(Group(name, tuple(by_key.pop(name))))
    if "" in by_key:
        groups.append(Group("", tuple(by_key.pop(""))))
    for key, indices in by_key.items():  # monitor sconosciuti, in ordine di comparsa
        groups.append(Group(key, tuple(indices)))
    return tuple(groups)


def flatten(groups: tuple[Group, ...], rules: list[WorkspaceRule]) -> list[WorkspaceRule]:
    """Rules in ascending global index: the identity on ``rules``."""
    indices = sorted(i for g in groups for i in g.rule_indices)
    return [rules[i] for i in indices]


def move_within_group(
    rules: list[WorkspaceRule], src: int, dest: int, monitor_names: list[str],
) -> list[WorkspaceRule] | None:
    """New list with ``rules[src]`` reinserted at *dest*, or ``None`` across groups."""
    n = len(rules)
    if not (0 <= src < n and 0 <= dest < n):
        return None
    if _key_of(rules[src]) != _key_of(rules[dest]):
        return None
    moved = list(rules)
    moved.insert(dest, moved.pop(src))
    return moved


def set_monitor(
    rules: list[WorkspaceRule], index: int, monitor: str,
) -> list[WorkspaceRule]:
    """New list with the monitor of one rule changed; the global order is kept."""
    updated = list(rules)
    updated[index] = replace(rules[index], monitor=monitor)
    return updated
