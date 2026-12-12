"""Stato del menu profili (senza dipendenze GTK, quindi testabile)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MenuRow:
    """Una riga selezionabile del menu: etichetta e indice nel modello."""

    label: str
    index: int


@dataclass(frozen=True)
class MenuView:
    rows: tuple[MenuRow, ...]
    checked: int  # indice di modello della riga spuntata, -1 se nessuna
    label: str  # etichetta del pulsante profilo
    unsaved: bool


def profile_menu_rows(
    options: list[str], selected: int, synthetic_index: int | None,
) -> MenuView:
    """Build the menu rows from the profile model.

    *synthetic_index* è l'indice di modello della voce "X*" inserita da
    ``_refresh_profile_list`` quando ci sono modifiche non salvate (``None``
    altrimenti): la passa la finestra perché un profilo salvato può chiamarsi
    davvero ``A*`` e la sola stringa non basta a distinguerli.  La voce
    sintetica non ha una riga propria: confluisce nella riga che la precede.
    """
    rows = tuple(
        MenuRow(label, i)
        for i, label in enumerate(options)
        if i != synthetic_index
    )
    if not 0 <= selected < len(options):
        return MenuView(rows, -1, "", False)

    if synthetic_index is not None and selected == synthetic_index:
        base = max(synthetic_index - 1, 0)
        return MenuView(rows, base, options[base], True)
    return MenuView(rows, selected, options[selected], False)
