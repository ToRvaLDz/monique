"""Seam gi-free del menu profili: righe, spunta, etichetta e stato non salvato."""

from monique.profile_state import MenuRow, profile_menu_rows


def _labels(view):
    return [r.label for r in view.rows]


def test_plain_selection():
    opts = ["(Current)", "Home Office", "Laptop only"]
    view = profile_menu_rows(opts, 1, None)
    assert _labels(view) == opts
    assert [r.index for r in view.rows] == [0, 1, 2]
    assert view.checked == 1
    assert view.label == "Home Office"
    assert view.unsaved is False


def test_current_is_first_selectable_row():
    opts = ["(Current)", "Home Office"]
    view = profile_menu_rows(opts, 0, None)
    assert view.rows[0] == MenuRow("(Current)", 0)
    assert view.checked == 0
    assert view.label == "(Current)"
    assert view.unsaved is False


def test_synthetic_entry_folds_into_its_base_row():
    # "Home Office*" inserita subito dopo "Home Office" (indice 2)
    opts = ["(Current)", "Home Office", "Home Office*", "Laptop only"]
    view = profile_menu_rows(opts, 2, 2)
    assert _labels(view) == ["(Current)", "Home Office", "Laptop only"]
    assert [r.index for r in view.rows] == [0, 1, 3]
    assert view.checked == 1
    assert view.label == "Home Office"
    assert view.unsaved is True


def test_synthetic_current_checks_current():
    opts = ["(Current)", "(Current)*", "Home Office"]
    view = profile_menu_rows(opts, 1, 1)
    assert _labels(view) == ["(Current)", "Home Office"]
    assert view.checked == 0
    assert view.label == "(Current)"
    assert view.unsaved is True


def test_saved_profile_named_with_star_stays_selectable():
    opts = ["(Current)", "A", "A*", "B"]
    view = profile_menu_rows(opts, 2, None)
    assert _labels(view) == opts
    assert view.checked == 2
    assert view.label == "A*"
    assert view.unsaved is False


def test_saved_star_profile_distinct_from_synthetic():
    # "A*" salvato (indice 2) e sintetico "A*" inserito dopo "A" (indice 2)
    opts = ["(Current)", "A", "A*", "A*", "B"]
    view = profile_menu_rows(opts, 2, 2)
    assert _labels(view) == ["(Current)", "A", "A*", "B"]
    assert [r.index for r in view.rows] == [0, 1, 3, 4]
    assert view.checked == 1
    assert view.unsaved is True


def test_every_row_maps_to_the_index_of_its_string():
    opts = ["(Current)", "A", "A*", "B", "B*", "C"]
    view = profile_menu_rows(opts, 4, 4)
    for row in view.rows:
        assert opts[row.index] == row.label
    assert 4 not in [r.index for r in view.rows]


def test_selection_elsewhere_while_synthetic_exists_is_not_unsaved():
    opts = ["(Current)", "Home Office", "Home Office*", "Laptop only"]
    view = profile_menu_rows(opts, 3, 2)
    assert view.checked == 3
    assert view.label == "Laptop only"
    assert view.unsaved is False


def test_invalid_selection_checks_nothing():
    view = profile_menu_rows(["(Current)", "A"], 99, None)
    assert view.checked == -1
    assert view.label == ""


def test_revert_target_strips_one_star():
    from monique.profile_state import revert_target

    assert revert_target("Home Office*", ["Home Office", "Laptop only"]) == "Home Office"


def test_revert_target_current_reloads_live_state():
    from monique.profile_state import revert_target

    assert revert_target("(Current)*", ["Home Office"]) is None


def test_revert_target_deleted_profile_reloads_live_state():
    from monique.profile_state import revert_target

    assert revert_target("Gone*", ["Home Office"]) is None


def test_revert_target_strips_exactly_one_star():
    from monique.profile_state import revert_target

    assert revert_target("A**", ["A", "A*"]) == "A*"
