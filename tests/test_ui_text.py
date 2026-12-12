"""Testi della GUI senza GTK: sottotitolo dell'header."""

from monique.ui_text import header_subtitle


def test_header_subtitle_plural():
    assert header_subtitle("Hyprland", 4, 3) == "Hyprland \u00b7 4 monitors, 3 active"


def test_header_subtitle_singular():
    assert header_subtitle("Niri", 1, 1) == "Niri \u00b7 1 monitor, 1 active"


def test_unset_round_trips_to_minus_one():
    from monique.ui_text import format_unset, parse_unset

    assert format_unset(-1) == "Unset"
    assert format_unset(5) == "5"
    assert parse_unset("Unset") == -1
    assert parse_unset(" unset ") == -1
    assert parse_unset("5") == 5
    assert parse_unset("-1") == -1
    assert parse_unset("garbage") is None
    assert parse_unset("") is None


def test_tristate_maps_unset_off_on():
    from monique.ui_text import TRISTATE_LABELS, tristate_from_index, tristate_to_index

    assert TRISTATE_LABELS == ("Unset", "Off", "On")
    assert [tristate_to_index(v) for v in (-1, 0, 1)] == [0, 1, 2]
    assert [tristate_from_index(i) for i in (0, 1, 2)] == [-1, 0, 1]
