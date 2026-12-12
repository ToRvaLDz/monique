"""Pannello delle proprietà del monitor selezionato: header, tab e pagine."""

from __future__ import annotations

from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, GLib, GObject, Gio

from .mode_choices import (
    Entry, apply_choice, rates_for, resolution_entries, select_current,
)
from .models import (
    MonitorConfig, ResolutionMode, PositionMode, ScaleMode,
    Transform, VRR,
)
from .properties_rows import (
    EnumCombo, combo_row, enum_label, group, icc_suffixes, spin_row,
)
from .widgets import LinkedTabs

# Valori di Color management nell'ordine del modello, con le etichette mostrate
_CM_VALUES = ["", "auto", "srgb", "dcip3", "dp3", "adobe", "wide", "edid", "hdr", "hdredid"]
_CM_LABELS = [
    "None", "Auto", "sRGB", "DCI-P3", "Display P3", "Adobe RGB",
    "Wide gamut", "EDID", "HDR", "HDR (EDID)",
]
_VRR_LABELS = ["Off", "On", "Fullscreen only"]
_ALL_RES_MODES = list(ResolutionMode)


class PropertiesPanel(Gtk.Box):
    """Side panel showing the selected monitor: picker header and property pages."""

    __gtype_name__ = "PropertiesPanel"

    __gsignals__ = {
        "property-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self._monitor: MonitorConfig | None = None
        self._building = False
        self._backend: str = "hyprland"  # "hyprland", "sway", "niri" or "umbriel"
        self._hyprland_icc: bool = False
        self._hdr_dependent_rows: list[Gtk.Widget] = []
        self._picker = None
        self._res_modes: list[ResolutionMode] = list(_ALL_RES_MODES)
        self._res_mode: ResolutionMode = ResolutionMode.EXPLICIT
        self._entries: list[Entry] = []

        self._build_ui()

    # ── Costruzione ──────────────────────────────────────────────────

    def _build_ui(self) -> None:
        self._build_header()

        # Tre pagine in uno stack, scelte da tab segmentati
        self._stack = Adw.ViewStack()
        self._stack.set_vexpand(True)
        self._page_display = Adw.PreferencesPage()
        self._page_advanced = Adw.PreferencesPage()
        self._page_hdr = Adw.PreferencesPage()
        self._stack.add_named(self._page_display, "display")
        self._stack.add_named(self._page_advanced, "advanced")
        self._stack.add_named(self._page_hdr, "hdr")

        self._tabs = LinkedTabs(
            self._stack,
            [("display", "Display"), ("advanced", "Advanced"), ("hdr", "HDR")],
        )
        self._tabs.add_css_class("panel-tabs")
        self.append(self._tabs)
        self.append(self._stack)

        self._build_display_page()
        self._build_advanced_page()
        self._build_hdr_page()

        # Default to insensitive
        self._page_hdr.set_sensitive(False)
        self._tabs.set_dimmed("hdr", True)

    def _build_header(self) -> None:
        # Selettore monitor + interruttore Enabled
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        header.add_css_class("panel-header")
        self._picker_slot = Gtk.Box(hexpand=True)
        header.append(self._picker_slot)

        self._sw_enabled = Gtk.Switch(valign=Gtk.Align.CENTER)
        self._sw_enabled.set_tooltip_text("Enabled")
        self._sw_enabled.update_property([Gtk.AccessibleProperty.LABEL], ["Enabled"])
        self._sw_enabled.connect("notify::active", self._on_changed)
        header.append(self._sw_enabled)
        self._enabled_locked = False
        self.append(header)

        # Monitor predefinito
        default_list = Gtk.ListBox()
        default_list.set_selection_mode(Gtk.SelectionMode.NONE)
        default_list.add_css_class("boxed-list")
        default_list.add_css_class("panel-default-list")
        self._sw_default = Adw.SwitchRow(
            title="Default monitor",
            subtitle="Focused at startup",
        )
        self._sw_default.connect("notify::active", self._on_changed)
        default_list.append(self._sw_default)
        self.append(default_list)

    def _build_display_page(self) -> None:
        # ── Mode ─────────────────────────────────────────────────────
        grp_mode = group("Mode")
        self._page_display.add(grp_mode)

        self._combo_resolution = combo_row("Resolution")
        self._combo_resolution.connect("notify::selected", self._on_resolution_changed)
        grp_mode.add(self._combo_resolution)

        self._combo_refresh = combo_row("Refresh rate")
        self._combo_refresh.connect("notify::selected", self._on_refresh_changed)
        grp_mode.add(self._combo_refresh)

        self._exp_custom = Adw.ExpanderRow(
            title="Custom mode", subtitle="Set width, height and rate by hand",
        )
        self._spin_width = spin_row("Width", 320, 15360, 1)
        self._spin_width.connect("notify::value", self._on_mode_spin_changed)
        self._exp_custom.add_row(self._spin_width)
        self._spin_height = spin_row("Height", 200, 8640, 1)
        self._spin_height.connect("notify::value", self._on_mode_spin_changed)
        self._exp_custom.add_row(self._spin_height)
        self._spin_refresh = spin_row("Refresh Rate", 1, 600, 0.001, digits=3)
        self._spin_refresh.connect("notify::value", self._on_mode_spin_changed)
        self._exp_custom.add_row(self._spin_refresh)
        grp_mode.add(self._exp_custom)

        # ── Position ─────────────────────────────────────────────────
        grp_pos = group("Position")
        self._page_display.add(grp_pos)

        self._combo_pos_mode = combo_row("Placement")
        self._pos_mode = EnumCombo[PositionMode](self._combo_pos_mode)
        self._combo_pos_mode.connect("notify::selected", self._on_pos_mode_changed)
        grp_pos.add(self._combo_pos_mode)

        self._spin_x = spin_row("X", -32768, 32768, 1)
        self._spin_x.connect("notify::value", self._on_changed)
        grp_pos.add(self._spin_x)
        self._spin_y = spin_row("Y", -32768, 32768, 1)
        self._spin_y.connect("notify::value", self._on_changed)
        grp_pos.add(self._spin_y)

        # ── Scale & Transform ────────────────────────────────────────
        grp_scale = group("Scale &amp; Transform")
        self._page_display.add(grp_scale)

        self._spin_scale = spin_row("Scale", 0.1, 10.0, 0.05, digits=2)
        self._spin_scale.connect("notify::value", self._on_changed)
        grp_scale.add(self._spin_scale)

        self._combo_transform = combo_row("Rotation")
        self._combo_transform.set_model(Gtk.StringList.new([t.label for t in Transform]))
        self._combo_transform.connect("notify::selected", self._on_changed)
        grp_scale.add(self._combo_transform)

        # Solo Hyprland: senza questa riga si perderebbe la scala automatica
        self._combo_scale_mode = combo_row("Scale mode")
        self._scale_mode = EnumCombo[ScaleMode](self._combo_scale_mode)
        self._combo_scale_mode.connect("notify::selected", self._on_scale_mode_changed)
        grp_scale.add(self._combo_scale_mode)

    def _build_advanced_page(self) -> None:
        # ── Output ───────────────────────────────────────────────────
        grp_out = group("Output")
        self._page_advanced.add(grp_out)

        self._combo_mirror = combo_row("Mirror of")
        self._combo_mirror.connect("notify::selected", self._on_changed)
        grp_out.add(self._combo_mirror)

        self._combo_bitdepth = combo_row("Bit depth")
        self._combo_bitdepth.set_model(Gtk.StringList.new(["8-bit", "10-bit"]))
        self._combo_bitdepth.connect("notify::selected", self._on_changed)
        grp_out.add(self._combo_bitdepth)

        self._combo_vrr = combo_row("Variable refresh rate")
        self._combo_vrr.set_model(Gtk.StringList.new(_VRR_LABELS))
        self._combo_vrr.connect("notify::selected", self._on_changed)
        grp_out.add(self._combo_vrr)

        # ── Color ────────────────────────────────────────────────────
        grp_color = group("Color")
        self._page_advanced.add(grp_color)

        self._combo_cm = combo_row("Color management")
        self._combo_cm.set_model(Gtk.StringList.new(_CM_LABELS))
        self._combo_cm.connect("notify::selected", self._on_changed)
        grp_color.add(self._combo_cm)

        self._entry_icc = Adw.EntryRow(title="ICC Profile (Hyprland 0.55+)")
        self._entry_icc.set_input_hints(Gtk.InputHints.NO_SPELLCHECK)
        self._entry_icc.set_input_purpose(Gtk.InputPurpose.URL)
        self._entry_icc.connect("changed", self._on_changed)
        icc_suffixes(self._entry_icc, self._on_pick_icc_clicked)
        grp_color.add(self._entry_icc)

        self._spin_sdr_bright = spin_row("SDR brightness", 0.0, 5.0, 0.05, digits=2)
        self._spin_sdr_bright.connect("notify::value", self._on_changed)
        self._hdr_dependent_rows.append(self._spin_sdr_bright)
        grp_color.add(self._spin_sdr_bright)

        self._spin_sdr_sat = spin_row("SDR saturation", 0.0, 5.0, 0.05, digits=2)
        self._spin_sdr_sat.connect("notify::value", self._on_changed)
        self._hdr_dependent_rows.append(self._spin_sdr_sat)
        grp_color.add(self._spin_sdr_sat)

        # ── Layout ───────────────────────────────────────────────────
        grp_layout = group("Layout")
        self._page_advanced.add(grp_layout)

        self._exp_reserved = Adw.ExpanderRow(
            title="Reserved area", subtitle="Space kept free for bars and docks",
        )
        self._spin_res_top = spin_row("Top", 0, 500, 1)
        self._spin_res_bottom = spin_row("Bottom", 0, 500, 1)
        self._spin_res_left = spin_row("Left", 0, 500, 1)
        self._spin_res_right = spin_row("Right", 0, 500, 1)
        for spin in (self._spin_res_top, self._spin_res_bottom,
                     self._spin_res_left, self._spin_res_right):
            spin.connect("notify::value", self._on_changed)
            self._exp_reserved.add_row(spin)
        grp_layout.add(self._exp_reserved)

    def _build_hdr_page(self) -> None:
        # HDR / EDID Override (solo Hyprland monitorv2)
        self._grp_hdr = group("HDR / EDID Override", "Hyprland 0.50+ (monitorv2)")
        self._page_hdr.add(self._grp_hdr)

        self._combo_sdr_eotf = combo_row("SDR EOTF")
        self._combo_sdr_eotf.set_model(Gtk.StringList.new(["Global", "sRGB", "Gamma 2.2"]))
        self._combo_sdr_eotf.connect("notify::selected", self._on_changed)
        self._hdr_dependent_rows.append(self._combo_sdr_eotf)
        self._grp_hdr.add(self._combo_sdr_eotf)

        self._combo_supports_hdr = combo_row("Supports HDR")
        self._combo_supports_hdr.set_model(Gtk.StringList.new(["Auto", "Force"]))
        self._combo_supports_hdr.connect("notify::selected", self._on_changed)
        self._grp_hdr.add(self._combo_supports_hdr)

        self._combo_supports_wide = combo_row("Supports Wide Color")
        self._combo_supports_wide.set_model(Gtk.StringList.new(["Auto", "Force"]))
        self._combo_supports_wide.connect("notify::selected", self._on_changed)
        self._grp_hdr.add(self._combo_supports_wide)

        def lum(title: str, hi: float, step: float, digits: int) -> Adw.SpinRow:
            spin = spin_row(title, 0.0, hi, step, digits=digits)
            spin.connect("notify::value", self._on_changed)
            self._hdr_dependent_rows.append(spin)
            self._grp_hdr.add(spin)
            return spin

        self._spin_sdr_min_lum = lum("SDR Min Luminance", 10.0, 0.001, 3)
        self._spin_sdr_max_lum = lum("SDR Max Luminance", 2000.0, 1.0, 1)
        self._spin_min_lum = lum("Min Luminance", 2000.0, 1.0, 1)
        self._spin_max_lum = lum("Max Luminance", 10000.0, 1.0, 1)
        self._spin_max_avg_lum = lum("Max Avg Luminance", 10000.0, 1.0, 1)

    def _hdr_dependent_settings_hints(self) -> None:
        """Set subtitle/tooltip on HDR-dependent rows when CM won't apply them."""
        sel = self._combo_cm.get_selected()
        cm_val = _CM_VALUES[sel] if 0 <= sel < len(_CM_VALUES) else ""
        inactive = cm_val not in ("hdr", "hdredid")
        tip = (
            "Only applied when Color Management is set to hdr or hdredid, "
            "or from auto hdr settings"
            if inactive else None
        )
        for row in self._hdr_dependent_rows:
            row.set_subtitle("inactive" if inactive else "")
            row.set_tooltip_text(tip)

    # ── Compositore ──────────────────────────────────────────────────

    def set_compositor(
        self,
        backend: str,
        hyprland_v2: bool = False,
        hyprland_icc: bool = False,
    ) -> None:
        """Disable controls not supported by the active compositor.

        backend should be "hyprland", "sway", "niri" or "umbriel".
        """
        self._backend = backend
        self._hyprland_icc = hyprland_icc
        is_hyprland = backend == "hyprland"
        is_umbriel = backend == "umbriel"

        # Hyprland-only Advanced controls (Umbriel has no mirroring)
        self._combo_mirror.set_sensitive(is_hyprland)
        self._combo_bitdepth.set_sensitive(is_hyprland or is_umbriel)
        self._combo_cm.set_sensitive(is_hyprland or is_umbriel)
        # Umbriel ha solo hdr = "on": degli altri valori Monique non scrive nulla
        self._combo_cm.set_subtitle(
            "Only hdr and hdredid are applied (hdr = on)" if is_umbriel else ""
        )
        self._entry_icc.set_sensitive(is_hyprland and hyprland_icc)
        self._spin_sdr_bright.set_sensitive(is_hyprland)
        self._spin_sdr_sat.set_sensitive(is_hyprland)

        # Default monitor: Sway has no equivalent option
        has_default = backend in ("hyprland", "niri", "umbriel")
        self._sw_default.set_sensitive(has_default)
        self._sw_default.set_tooltip_text(None if has_default else "Not available on Sway")

        # Reserved Area: Hyprland only
        self._exp_reserved.set_sensitive(is_hyprland)

        # VRR: Sway/Niri only support Off/On (no "Fullscreen only")
        if is_hyprland or is_umbriel:
            self._combo_vrr.set_model(Gtk.StringList.new(_VRR_LABELS))
        else:
            self._combo_vrr.set_model(Gtk.StringList.new(_VRR_LABELS[:2]))

        # Position mode: Sway/Niri/Umbriel only support explicit
        pos_values = list(PositionMode) if is_hyprland else [PositionMode.EXPLICIT]
        self._pos_mode.set_choices(pos_values, [enum_label(m.value) for m in pos_values])
        self._combo_pos_mode.set_sensitive(is_hyprland)

        # Scale mode: solo Hyprland, la riga è nascosta altrove
        scale_values = list(ScaleMode) if is_hyprland else [ScaleMode.EXPLICIT]
        self._scale_mode.set_choices(scale_values, [enum_label(m.value) for m in scale_values])
        self._combo_scale_mode.set_visible(is_hyprland)

        # Resolution mode: Sway/Niri/Umbriel only support explicit and preferred
        if is_hyprland:
            self._res_modes = list(_ALL_RES_MODES)
        else:
            self._res_modes = [ResolutionMode.EXPLICIT, ResolutionMode.PREFERRED]
        if self._monitor is not None:
            self._building = True
            self._sync_mode_widgets()
            self._building = False

        # HDR / EDID Override: only for Hyprland >= 0.50
        hdr_available = is_hyprland and hyprland_v2
        self._page_hdr.set_sensitive(hdr_available)
        self._tabs.set_dimmed("hdr", not hdr_available)
        self._sync_icc_ui()

    def set_enabled_locked(self, locked: bool) -> None:
        """Lock the Enabled switch (e.g. for clamshell-managed monitors)."""
        self._enabled_locked = locked
        self._sw_enabled.set_sensitive(not locked)
        hint = "Managed by clamshell mode" if locked else ""
        self._sw_enabled.set_tooltip_text(hint or "Enabled")
        if self._picker is not None:
            self._picker.set_hint(hint)

    def set_picker(self, picker: Gtk.Widget) -> None:
        """Put the monitor picker in the header row."""
        self._picker = picker
        self._picker_slot.append(picker)

    def set_mirror_monitors(self, names: list[str]) -> None:
        """Update the mirror dropdown with the monitors the selected one can mirror."""
        self._building = True
        options = ["None"] + names
        self._combo_mirror.set_model(Gtk.StringList.new(options))
        self._building = False

    # ── Modo: risoluzione e frequenza ────────────────────────────────

    def _mode_values(self) -> tuple[int, int, float]:
        return (
            int(self._spin_width.get_value()),
            int(self._spin_height.get_value()),
            self._spin_refresh.get_value(),
        )

    def _sync_mode_widgets(self, force_custom: bool = False) -> None:
        """Show the current mode in the combos; call with ``_building`` set."""
        m = self._monitor
        if m is None:
            return
        modes = m.available_modes
        self._entries = resolution_entries(self._res_modes, modes)
        w, h, rate = self._mode_values()
        sel = select_current(self._entries, modes, self._res_mode, w, h, rate)
        if sel.custom and self._res_mode != ResolutionMode.EXPLICIT:
            # Preset non supportato dal backend: il modo effettivo è esplicito
            self._res_mode = ResolutionMode.EXPLICIT
        index = sel.entry_index
        custom_label = sel.custom_label
        if force_custom:
            index = len(self._entries) - 1
            custom_label = sel.custom_label or self._custom_label(w, h, rate)

        labels = [e.label for e in self._entries]
        if custom_label is not None:
            labels[-1] = custom_label
        self._combo_resolution.set_model(Gtk.StringList.new(labels))
        self._combo_resolution.set_selected(index)

        entry = self._entries[index]
        is_size = entry.kind == "size" and not force_custom and not sel.custom
        rates = rates_for(entry.size, modes) if is_size and entry.size else []
        self._combo_refresh.set_model(Gtk.StringList.new(rates))
        if is_size and sel.rate_index is not None:
            self._combo_refresh.set_selected(sel.rate_index)
        self._combo_refresh.set_visible(is_size)

        self._exp_custom.set_visible(entry.kind != "preset")
        if entry.kind == "custom":
            self._exp_custom.set_expanded(True)

    @staticmethod
    def _custom_label(w: int, h: int, rate: float) -> str:
        """Label of the Custom entry for explicit values (same text as the seam's)."""
        entries = [Entry("custom", "Custom")]
        sel = select_current(entries, [], ResolutionMode.EXPLICIT, w, h, rate)
        return sel.custom_label or "Custom"

    def _on_resolution_changed(self, *args) -> None:
        if self._building or self._monitor is None:
            return
        index = self._combo_resolution.get_selected()
        if not 0 <= index < len(self._entries):
            return
        entry = self._entries[index]
        w, h, rate = self._mode_values()
        mode, w, h, rate = apply_choice(
            entry, None, w, h, rate, self._monitor.available_modes,
        )
        self._res_mode = mode
        self._building = True
        self._spin_width.set_value(w)
        self._spin_height.set_value(h)
        self._spin_refresh.set_value(rate)
        self._building = False
        self._on_changed()
        # Il modello del combo non si sostituisce dentro il suo stesso notify:
        # libadwaita ricade in un ciclo, quindi si ridisegna a emissione finita
        GLib.idle_add(self._deferred_mode_sync, entry.kind == "custom")

    def _deferred_mode_sync(self, force_custom: bool) -> bool:
        self._building = True
        self._sync_mode_widgets(force_custom=force_custom)
        self._building = False
        return False

    def _on_refresh_changed(self, *args) -> None:
        if self._building or self._monitor is None:
            return
        index = self._combo_resolution.get_selected()
        rate_index = self._combo_refresh.get_selected()
        if not 0 <= index < len(self._entries) or rate_index == Gtk.INVALID_LIST_POSITION:
            return
        w, h, rate = self._mode_values()
        mode, w, h, rate = apply_choice(
            self._entries[index], rate_index, w, h, rate, self._monitor.available_modes,
        )
        self._res_mode = mode
        self._building = True
        self._spin_width.set_value(w)
        self._spin_height.set_value(h)
        self._spin_refresh.set_value(rate)
        self._building = False
        self._on_changed()

    def _on_mode_spin_changed(self, *args) -> None:
        if self._building or self._monitor is None:
            return
        self._on_changed()
        self._building = True
        self._sync_mode_widgets(force_custom=self._is_custom_selected())
        self._building = False

    def _is_custom_selected(self) -> bool:
        index = self._combo_resolution.get_selected()
        return 0 <= index < len(self._entries) and self._entries[index].kind == "custom"

    # ── Dal monitor ai widget ────────────────────────────────────────

    def update_from_monitor(self, monitor: MonitorConfig | None) -> None:
        """Populate all fields from a MonitorConfig."""
        self._building = True
        self._monitor = monitor

        if monitor is None:
            self.set_sensitive(False)
            self._building = False
            return

        self.set_sensitive(True)

        self._sw_enabled.set_active(monitor.enabled)
        self._sw_enabled.set_sensitive(not self._enabled_locked)

        # Mode: le spin si riempiono prima, poi i combo ne derivano la selezione
        self._res_mode = monitor.resolution_mode
        self._exp_custom.set_expanded(False)
        self._spin_width.set_value(monitor.width)
        self._spin_height.set_value(monitor.height)
        self._spin_refresh.set_value(monitor.refresh_rate)
        self._sync_mode_widgets()

        # Position mode
        self._pos_mode.select(monitor.position_mode)
        self._spin_x.set_value(monitor.x)
        self._spin_y.set_value(monitor.y)
        is_explicit_pos = monitor.position_mode == PositionMode.EXPLICIT
        self._spin_x.set_visible(is_explicit_pos)
        self._spin_y.set_visible(is_explicit_pos)

        # Scale
        self._scale_mode.select(monitor.scale_mode)
        self._spin_scale.set_value(monitor.scale)
        self._spin_scale.set_visible(monitor.scale_mode == ScaleMode.EXPLICIT)
        self._update_scale_hint(monitor)

        # Transform
        self._combo_transform.set_selected(monitor.transform.value)

        # Mirror
        model = self._combo_mirror.get_model()
        if model:
            if monitor.mirror_of:
                for i in range(model.get_n_items()):
                    if model.get_string(i) == monitor.mirror_of:
                        self._combo_mirror.set_selected(i)
                        break
            else:
                self._combo_mirror.set_selected(0)

        # Advanced
        self._combo_bitdepth.set_selected(0 if monitor.bitdepth == 8 else 1)
        vrr_model = self._combo_vrr.get_model()
        vrr_idx = min(monitor.vrr.value, vrr_model.get_n_items() - 1) if vrr_model else 0
        self._combo_vrr.set_selected(vrr_idx)
        self._sw_default.set_active(monitor.focus_at_startup)

        cm_val = monitor.color_management
        self._combo_cm.set_selected(_CM_VALUES.index(cm_val) if cm_val in _CM_VALUES else 0)
        self._entry_icc.set_text(monitor.icc_profile)

        self._spin_sdr_bright.set_value(monitor.sdr_brightness)
        self._spin_sdr_sat.set_value(monitor.sdr_saturation)

        # Reserved
        self._spin_res_top.set_value(monitor.reserved_top)
        self._spin_res_bottom.set_value(monitor.reserved_bottom)
        self._spin_res_left.set_value(monitor.reserved_left)
        self._spin_res_right.set_value(monitor.reserved_right)

        # HDR / EDID Override
        self._combo_sdr_eotf.set_selected(monitor.sdr_eotf)
        self._combo_supports_hdr.set_selected(monitor.supports_hdr)
        self._combo_supports_wide.set_selected(monitor.supports_wide_color)
        self._spin_sdr_min_lum.set_value(monitor.sdr_min_luminance)
        self._spin_sdr_max_lum.set_value(monitor.sdr_max_luminance)
        self._spin_min_lum.set_value(monitor.min_luminance)
        self._spin_max_lum.set_value(monitor.max_luminance)
        self._spin_max_avg_lum.set_value(monitor.max_avg_luminance)

        self._building = False
        self._hdr_dependent_settings_hints()
        self._sync_icc_ui()

    def _update_scale_hint(self, m: MonitorConfig) -> None:
        """Show the logical size the current scale gives, e.g. ``Looks like 3072 × 1728``."""
        w, h = round(m.logical_width), round(m.logical_height)
        self._spin_scale.set_subtitle(f"Looks like {w} × {h}")

    # ── Dai widget al monitor ────────────────────────────────────────

    def _apply_to_monitor(self) -> None:
        """Write current UI values back to the MonitorConfig."""
        m = self._monitor
        if m is None:
            return

        m.enabled = self._sw_enabled.get_active()

        # Resolution mode
        m.resolution_mode = self._res_mode

        if m.resolution_mode == ResolutionMode.EXPLICIT:
            # Always use the manual spin control values
            m.width = int(self._spin_width.get_value())
            m.height = int(self._spin_height.get_value())
            m.refresh_rate = round(self._spin_refresh.get_value(), 3)

        # Position
        m.position_mode = self._pos_mode.value(PositionMode.EXPLICIT)
        if m.position_mode == PositionMode.EXPLICIT:
            m.x = int(self._spin_x.get_value())
            m.y = int(self._spin_y.get_value())

        # Scale
        m.scale_mode = self._scale_mode.value(ScaleMode.EXPLICIT)
        if m.scale_mode == ScaleMode.EXPLICIT:
            m.scale = round(self._spin_scale.get_value(), 2)

        # Transform
        m.transform = Transform(self._combo_transform.get_selected())

        # Mirror
        mirror_model = self._combo_mirror.get_model()
        if mirror_model:
            sel = self._combo_mirror.get_selected()
            if sel == 0 or sel == Gtk.INVALID_LIST_POSITION:
                m.mirror_of = ""
            else:
                m.mirror_of = mirror_model.get_string(sel)

        # Advanced
        m.bitdepth = 10 if self._combo_bitdepth.get_selected() == 1 else 8
        m.vrr = VRR(self._combo_vrr.get_selected())
        m.focus_at_startup = self._sw_default.get_active()

        m.color_management = _CM_VALUES[self._combo_cm.get_selected()]
        icc_profile = self._entry_icc.get_text().strip()
        m.icc_profile = icc_profile if not icc_profile or Path(icc_profile).is_absolute() else ""

        m.sdr_brightness = round(self._spin_sdr_bright.get_value(), 2)
        m.sdr_saturation = round(self._spin_sdr_sat.get_value(), 2)

        # Reserved
        m.reserved_top = int(self._spin_res_top.get_value())
        m.reserved_bottom = int(self._spin_res_bottom.get_value())
        m.reserved_left = int(self._spin_res_left.get_value())
        m.reserved_right = int(self._spin_res_right.get_value())

        # HDR / EDID Override
        m.sdr_eotf = self._combo_sdr_eotf.get_selected()
        m.supports_hdr = self._combo_supports_hdr.get_selected()
        m.supports_wide_color = self._combo_supports_wide.get_selected()
        m.sdr_min_luminance = round(self._spin_sdr_min_lum.get_value(), 3)
        m.sdr_max_luminance = round(self._spin_sdr_max_lum.get_value(), 1)
        m.min_luminance = round(self._spin_min_lum.get_value(), 1)
        m.max_luminance = round(self._spin_max_lum.get_value(), 1)
        m.max_avg_luminance = round(self._spin_max_avg_lum.get_value(), 1)

    def _on_changed(self, *args) -> None:
        if self._building or self._monitor is None:
            return
        self._sync_icc_ui()
        self._apply_to_monitor()
        self._update_scale_hint(self._monitor)
        self._hdr_dependent_settings_hints()
        self.emit("property-changed")

    def _sync_icc_ui(self) -> None:
        self._update_icc_validation()
        self._update_icc_dependents()

    def _update_icc_validation(self) -> None:
        icc_profile = self._entry_icc.get_text().strip()
        is_valid = not icc_profile or Path(icc_profile).is_absolute()

        if is_valid:
            self._entry_icc.remove_css_class("error")
            if self._backend == "hyprland" and not self._hyprland_icc:
                self._entry_icc.set_tooltip_text("Requires Hyprland 0.55 or newer")
            else:
                self._entry_icc.set_tooltip_text(None)
            return

        self._entry_icc.add_css_class("error")
        self._entry_icc.set_tooltip_text("ICC profile path must be absolute")

    def _update_icc_dependents(self) -> None:
        """Disable the controls Hyprland ignores while an ICC profile is set.

        ``CMonitor::applyMonitorRule`` applica cm, sdrbrightness e sdrsaturation
        solo quando non c'è un profilo ICC: tenerli attivi illuderebbe l'utente.
        """
        icc_active = (
            self._backend == "hyprland"
            and self._hyprland_icc
            and bool(self._entry_icc.get_text().strip())
        )
        sensitive = self._backend == "hyprland" and not icc_active

        self._combo_cm.set_sensitive(sensitive)
        self._spin_sdr_bright.set_sensitive(sensitive)
        self._spin_sdr_sat.set_sensitive(sensitive)

    def _on_pos_mode_changed(self, *args) -> None:
        if self._building:
            return
        mode = self._pos_mode.value(PositionMode.EXPLICIT)
        is_explicit = mode == PositionMode.EXPLICIT
        self._spin_x.set_visible(is_explicit)
        self._spin_y.set_visible(is_explicit)
        self._on_changed()

    def _on_scale_mode_changed(self, *args) -> None:
        if self._building:
            return
        mode = self._scale_mode.value(ScaleMode.EXPLICIT)
        self._spin_scale.set_visible(mode == ScaleMode.EXPLICIT)
        self._on_changed()

    def _on_pick_icc_clicked(self, *args) -> None:
        filter_icc = Gtk.FileFilter()
        filter_icc.set_name("ICC profiles")
        for pattern in ("*.icc", "*.icm", "*.ICC", "*.ICM"):
            filter_icc.add_pattern(pattern)

        filter_all = Gtk.FileFilter()
        filter_all.set_name("All files")
        filter_all.add_pattern("*")

        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(filter_icc)
        filters.append(filter_all)

        dialog = Gtk.FileDialog(title="Choose ICC Profile")
        dialog.set_filters(filters)
        dialog.set_default_filter(filter_icc)

        current_path = self._entry_icc.get_text().strip()
        if current_path:
            current_file = Gio.File.new_for_path(current_path)
            if current_file.query_exists(None):
                dialog.set_initial_file(current_file)

        dialog.open(self.get_root(), None, self._on_icc_file_chosen)

    def _on_icc_file_chosen(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
        try:
            file = dialog.open_finish(result)
        except GLib.Error:
            return  # dialogo annullato

        if file is not None and (path := file.get_path()):
            self._entry_icc.set_text(path)
