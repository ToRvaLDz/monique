"""Seam gi-free dei modi: nessun modo corrente viene mai rimpiazzato da uno vicino."""

from monique.mode_choices import (
    apply_choice, rates_for, resolution_entries, select_current,
)
from monique.models import ResolutionMode

HYPR_MODES = [
    "3840x2160@60.00Hz", "3840x2160@30.00Hz",
    "2560x1440@144.00Hz", "2560x1440@59.95Hz",
    "1920x1080@60.00Hz",
]
# Sway, Niri e Umbriel scrivono i rate con tre decimali
SWAY_MODES = [
    "3840x2160@60.000Hz", "3840x2160@29.970Hz",
    "2560x1440@143.912Hz", "2560x1440@59.951Hz",
]
HYPR_ALL = [
    ResolutionMode.EXPLICIT, ResolutionMode.PREFERRED,
    ResolutionMode.HIGHRES, ResolutionMode.HIGHRR,
]
SWAY_ALL = [ResolutionMode.EXPLICIT, ResolutionMode.PREFERRED]


def _labels(entries):
    return [e.label for e in entries]


def test_hyprland_entries_presets_then_sizes_then_custom():
    entries = resolution_entries(HYPR_ALL, HYPR_MODES)
    assert _labels(entries) == [
        "Preferred", "Highest resolution", "Highest refresh rate",
        "3840 × 2160", "2560 × 1440", "1920 × 1080", "Custom",
    ]


def test_sway_entries_have_only_the_preferred_preset():
    entries = resolution_entries(SWAY_ALL, SWAY_MODES)
    assert _labels(entries) == [
        "Preferred", "3840 × 2160", "2560 × 1440", "Custom",
    ]


def test_rates_for_formats_both_notations():
    assert rates_for((3840, 2160), HYPR_MODES) == ["60.00 Hz", "30.00 Hz"]
    assert rates_for((2560, 1440), SWAY_MODES) == ["143.912 Hz", "59.951 Hz"]
    assert rates_for((1, 1), HYPR_MODES) == []


def test_exact_match_selects_size_and_rate():
    entries = resolution_entries(HYPR_ALL, HYPR_MODES)
    sel = select_current(entries, HYPR_MODES, ResolutionMode.EXPLICIT, 3840, 2160, 30.0)
    assert entries[sel.entry_index].label == "3840 × 2160"
    assert sel.rate_index == 1
    assert sel.custom is False
    assert sel.custom_label is None


def test_exact_match_in_sway_notation():
    entries = resolution_entries(SWAY_ALL, SWAY_MODES)
    sel = select_current(entries, SWAY_MODES, ResolutionMode.EXPLICIT, 2560, 1440, 59.951)
    assert entries[sel.entry_index].label == "2560 × 1440"
    assert sel.rate_index == 1
    assert sel.custom is False


def test_nearby_rate_does_not_mask_exact_match():
    modes = ["1920x1080@59.940Hz", "1920x1080@59.945Hz"]
    entries = resolution_entries(SWAY_ALL, modes)
    sel = select_current(entries, modes, ResolutionMode.EXPLICIT, 1920, 1080, 59.945)
    assert sel.rate_index == 1
    assert apply_choice(entries[sel.entry_index], sel.rate_index, 1920, 1080, 59.945, modes) == (
        ResolutionMode.EXPLICIT, 1920, 1080, 59.945,
    )


def test_rounded_rate_selects_closest_offer_in_either_order():
    modes = ["1920x1080@59.940Hz", "1920x1080@59.945Hz"]
    for offered, expected in [(modes, 1), (modes[::-1], 0)]:
        entries = resolution_entries(SWAY_ALL, offered)
        sel = select_current(entries, offered, ResolutionMode.EXPLICIT, 1920, 1080, 59.944)
        assert sel.rate_index == expected


def test_size_match_with_an_off_rate_is_custom():
    modes = ["2560x1440@144.00Hz", "2560x1440@60.00Hz"]
    entries = resolution_entries(SWAY_ALL, modes)
    sel = select_current(entries, modes, ResolutionMode.EXPLICIT, 2560, 1440, 59.951)
    assert entries[sel.entry_index].label == "Custom"
    assert sel.rate_index is None
    assert sel.custom is True
    assert sel.custom_label == "Custom: 2560 × 1440 @ 59.951 Hz"


def test_unknown_size_is_custom():
    entries = resolution_entries(HYPR_ALL, HYPR_MODES)
    sel = select_current(entries, HYPR_MODES, ResolutionMode.EXPLICIT, 1234, 567, 60.0)
    assert entries[sel.entry_index].label == "Custom"
    assert sel.custom_label == "Custom: 1234 × 567 @ 60 Hz"


def test_empty_modes_are_always_custom():
    entries = resolution_entries(SWAY_ALL, [])
    assert _labels(entries) == ["Preferred", "Custom"]
    sel = select_current(entries, [], ResolutionMode.EXPLICIT, 1920, 1080, 60.0)
    assert sel.custom is True
    assert entries[sel.entry_index].label == "Custom"


def test_preset_mode_selects_its_preset():
    entries = resolution_entries(HYPR_ALL, HYPR_MODES)
    sel = select_current(entries, HYPR_MODES, ResolutionMode.HIGHRR, 3840, 2160, 60.0)
    assert entries[sel.entry_index].label == "Highest refresh rate"
    assert sel.rate_index is None
    assert sel.custom is False


def test_apply_preset_keeps_the_values():
    entries = resolution_entries(HYPR_ALL, HYPR_MODES)
    preferred = entries[0]
    assert apply_choice(preferred, None, 2560, 1440, 59.951, HYPR_MODES) == (
        ResolutionMode.PREFERRED, 2560, 1440, 59.951,
    )


def test_apply_custom_keeps_the_values():
    entries = resolution_entries(HYPR_ALL, HYPR_MODES)
    custom = entries[-1]
    assert apply_choice(custom, None, 2560, 1440, 59.951, HYPR_MODES) == (
        ResolutionMode.EXPLICIT, 2560, 1440, 59.951,
    )


def test_apply_size_uses_the_chosen_rate():
    entries = resolution_entries(HYPR_ALL, HYPR_MODES)
    size = next(e for e in entries if e.label == "3840 × 2160")
    assert apply_choice(size, 1, 1920, 1080, 144.0, HYPR_MODES) == (
        ResolutionMode.EXPLICIT, 3840, 2160, 30.0,
    )


def test_apply_size_keeps_the_current_rate_when_offered():
    entries = resolution_entries(HYPR_ALL, HYPR_MODES)
    size = next(e for e in entries if e.label == "2560 × 1440")
    assert apply_choice(size, None, 1920, 1080, 59.95, HYPR_MODES) == (
        ResolutionMode.EXPLICIT, 2560, 1440, 59.95,
    )


def test_apply_size_falls_back_to_the_first_listed_rate():
    entries = resolution_entries(HYPR_ALL, HYPR_MODES)
    size = next(e for e in entries if e.label == "3840 × 2160")
    assert apply_choice(size, None, 1920, 1080, 144.0, HYPR_MODES) == (
        ResolutionMode.EXPLICIT, 3840, 2160, 60.0,
    )


def test_transitions_preset_size_custom_preset_keep_values():
    entries = resolution_entries(HYPR_ALL, HYPR_MODES)
    # preset -> size
    mode, w, h, r = apply_choice(entries[3], None, 2560, 1440, 59.951, HYPR_MODES)
    assert (mode, w, h, r) == (ResolutionMode.EXPLICIT, 3840, 2160, 60.0)
    # size -> custom: i valori restano quelli della dimensione scelta
    mode, w, h, r = apply_choice(entries[-1], None, w, h, r, HYPR_MODES)
    assert (mode, w, h, r) == (ResolutionMode.EXPLICIT, 3840, 2160, 60.0)
    # custom -> preset: i valori non cambiano
    mode, w, h, r = apply_choice(entries[0], None, w, h, r, HYPR_MODES)
    assert (mode, w, h, r) == (ResolutionMode.PREFERRED, 3840, 2160, 60.0)
