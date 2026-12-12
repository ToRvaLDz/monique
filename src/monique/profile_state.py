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


def revert_target(modified_name: str, profile_names: list[str]) -> str | None:
    """Profilo da ricaricare per annullare le modifiche non salvate.

    Toglie esattamente un ``*`` finale dal nome della voce sintetica.  ``None``
    significa "ricarica lo stato live": è il caso di "(Current)" e di un
    profilo che nel frattempo non esiste più.  Serve un helper perché dopo
    ``_mark_dirty`` il nome base della finestra è già "X*".
    """
    base = modified_name[:-1] if modified_name.endswith("*") else modified_name
    if base == "(Current)" or base not in profile_names:
        return None
    return base
