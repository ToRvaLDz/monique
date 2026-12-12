"""Main application window."""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Gdk, Adw, GLib, Gio, GObject, Pango

from .canvas import MonitorCanvas
from .canvas_toolbar import CanvasToolbar
from .osd import MonitorOSD
from .profile_menu import ProfileMenu, ProfileSelection
from .profile_state import revert_target
from .unsaved_banner import UnsavedBanner
from .style import install_css
from .layout import follow_resize
from .properties_panel import PropertiesPanel
from .workspace_panel import WorkspacePanel
from .profile_manager import ProfileManager
from .models import MonitorConfig, Profile, WorkspaceRule, monitor_matches_identifier
from .hypr_config import hyprland_config_paths, read_default_monitor, read_icc_profiles
from .config_paths import umbriel_monitors_path
from .kanshi_config import kanshi_monitors_path
from .hyprland import HyprlandIPC
from .niri import NiriIPC, read_focus_at_startup
from .sway import SwayIPC
from .umbriel import UmbrielIPC
from .detect import NO_COMPOSITOR_MESSAGE, detect_backend
from .umbriel_config import restore_config_settings
from .ui_text import header_subtitle
from .utils import (
    HYPR_FORMAT_BOTH,
    HYPR_FORMAT_LEGACY,
    HYPR_FORMAT_LUA,
    DEFAULT_MONITOR_CONFIG_NAME,
    normalize_hypr_format,
    sanitize_monitor_config_name,
    backup_file,
    restore_backup,
    is_hyprland_installed,
    is_sddm_running,
    is_greetd_running,
    is_moniqued_running,
    load_app_settings,
    save_app_settings,
    save_active_profile,
    get_pinned_profile,
    save_pinned_profile,
)

import logging
import subprocess
from pathlib import Path
import time
from typing import Callable

log = logging.getLogger(__name__)


def _sidebar_icon_name() -> str:
    """Icona del toggle della sidebar a destra, con ripiego sulla generica."""
    theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
    for name in ("sidebar-show-right-symbolic", "sidebar-show-symbolic"):
        if theme.has_icon(name):
            return name
    return "view-sidebar-end-symbolic"


# Voci del selettore formato config Hyprland, nell'ordine mostrato in preferenze
_HYPR_FORMAT_CHOICES: tuple[tuple[str, str], ...] = (
    (HYPR_FORMAT_BOTH, "Both (legacy + Lua)"),
    (HYPR_FORMAT_LEGACY, "Legacy only (monitors.conf)"),
    (HYPR_FORMAT_LUA, "Lua only (monitors.lua)"),
)


def _detect_ipc() -> tuple[HyprlandIPC | NiriIPC | SwayIPC | UmbrielIPC, bool]:
    """Return the IPC client for the running compositor and whether one was found.

    Delega a detect_backend(), l'unica fonte del rilevamento (CLI e daemon
    compresi).  Senza compositore la finestra riceve comunque un client
    Hyprland come segnaposto, così i widget si costruiscono, ma il flag a
    False fa mostrare un messaggio chiaro invece dell'Errno 2 del socket.
    """
    ipc = detect_backend()
    if ipc is None:
        log.warning(NO_COMPOSITOR_MESSAGE)
        return HyprlandIPC(), False
    return ipc, True


# Compositori senza workspace rules né migrazione: workspace per monitor, nativi
NO_WORKSPACE_RULES = (NiriIPC, UmbrielIPC)

CONFIRM_TIMEOUT = 10  # seconds


class MainWindow(Adw.ApplicationWindow):
    """Main window with canvas, properties panel, and toolbar."""

    __gtype_name__ = "MainWindow"

    @property
    def _dirty(self) -> bool:
        return self._dirty_flag

    @_dirty.setter
    def _dirty(self, value: bool) -> None:
        self._dirty_flag = value
        self._sync_unsaved_ui()

    def __init__(self, app: Adw.Application) -> None:
        super().__init__(application=app, title="Monique", default_width=1100, default_height=700)
        self._ipc, self._compositor_found = _detect_ipc()
        self._profile_mgr = ProfileManager()
        self._monitors: list[MonitorConfig] = []
        self._workspace_rules = []
        self._current_profile_name: str = ""
        self._base_profile_name: str = ""  # profile before user edits (for revert)
        self._confirm_timer_id: int = 0
        self._confirm_created_paths: list[Path] = []
        self._previous_pin: tuple[str, list[str]] | None = None  # per il revert
        self._inhibit_profile_switch: bool = False
        self._synthetic_index: int | None = None  # voce "X*" nel modello profili
        self._osds: list[MonitorOSD] = []
        self._dirty_flag: bool = False
        self._banner: UnsavedBanner | None = None
        self._dirty = False
        self._current_modified_profile: Profile | None = None
        self._lid_closed: bool = False
        self._inhibit_monitor_switch: bool = False
        self._monitor_labels_compact: list[str] = []
        self._monitor_labels_full: list[str] = []
        self._app_settings = load_app_settings()
        # time of last successful application of curr config (0 = never applied since change)
        self._last_applied_time: float = 0.0

        install_css()
        self._build_ui()
        self._setup_actions()
        self._load_current_state(select_profile=True)
        self._start_lid_monitor()
        self.connect("close-request", self._on_close_request)

    # ── UI Construction ──────────────────────────────────────────────

    def _build_ui(self) -> None:
        # Header bar
        header = Adw.HeaderBar()

        # Profile selection: stesso modello del vecchio dropdown, menu custom
        self._profile_dropdown = ProfileSelection()
        self._refresh_profile_list()
        self._profile_dropdown.connect("notify::selected", self._on_profile_selected)
        self._profile_menu = ProfileMenu(
            self._profile_dropdown,
            get_synthetic_index=lambda: self._synthetic_index,
            on_save=lambda: self._save_then_switch_saved_profile(None),
            on_save_as=lambda: self._save_then_switch_saved_profile(None, prefer_new=True),
            on_delete=lambda: self._on_delete_profile_clicked(None),
        )
        header.pack_start(self._profile_menu)

        # Title with the compositor and monitor counts as subtitle
        self._window_title = Adw.WindowTitle(title="Monique", subtitle="")
        header.set_title_widget(self._window_title)

        # Right side, from the edge: sidebar toggle, main menu, Apply
        self._split = Adw.OverlaySplitView()
        self._btn_sidebar = Gtk.ToggleButton(tooltip_text="Toggle properties sidebar")
        self._btn_sidebar.set_icon_name(_sidebar_icon_name())
        self._btn_sidebar.update_property(
            [Gtk.AccessibleProperty.LABEL], ["Toggle properties sidebar"],
        )
        self._split.bind_property(
            "show-sidebar", self._btn_sidebar, "active",
            GObject.BindingFlags.BIDIRECTIONAL | GObject.BindingFlags.SYNC_CREATE,
        )
        header.pack_end(self._btn_sidebar)
        self._build_menu(header)

        self._btn_apply = Gtk.Button(label="Apply", tooltip_text="Apply configuration")
        self._btn_apply.add_css_class("suggested-action")
        self._btn_apply.add_css_class("apply-button")
        self._btn_apply.connect("clicked", self._on_apply_clicked)
        header.pack_end(self._btn_apply)

        # Split view: canvas + properties
        self._split.set_collapsed(False)
        self._split.set_sidebar_position(Gtk.PackType.END)
        self._split.set_max_sidebar_width(380)
        self._split.set_min_sidebar_width(300)

        # Canvas
        self._canvas = MonitorCanvas()
        self._canvas.set_use_description(not self._app_settings.get("use_port_names", False))
        self._canvas.connect("monitor-selected", self._on_monitor_selected)
        self._canvas.connect("monitor-moved", self._on_monitor_moved)
        self._canvas.connect("monitor-double-clicked", self._on_monitor_double_clicked)

        # Barra fluttuante (zoom, adatta, identifica, rileva) sopra il canvas
        overlay = Gtk.Overlay()
        overlay.set_child(self._canvas)
        overlay.add_overlay(CanvasToolbar(
            self._canvas,
            on_identify=self._on_identify_clicked,
            on_detect=lambda: self._on_detect_clicked(None),
        ))
        self._split.set_content(overlay)

        # Properties panel in a scrolled window
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._props = PropertiesPanel()
        if isinstance(self._ipc, NiriIPC):
            self._props.set_compositor("niri")
        elif isinstance(self._ipc, UmbrielIPC):
            self._props.set_compositor("umbriel")
        elif isinstance(self._ipc, SwayIPC):
            self._props.set_compositor("sway")
        else:
            self._props.set_compositor(
                "hyprland",
                hyprland_v2=self._ipc.supports_v2,
                hyprland_icc=self._ipc.supports_icc,
            )
        self._props.connect("property-changed", self._on_property_changed)
        scroll.set_child(self._props)
        scroll.set_hexpand(True)
        scroll.set_vexpand(True)

        # Sidebar: monitor picker (quick access to disabled monitors too) above
        # the properties panel
        picker = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        picker.set_margin_start(12)
        picker.set_margin_end(12)
        picker.set_margin_top(12)
        picker.set_margin_bottom(6)

        picker_title = Gtk.Label(label="Select Monitor", xalign=0)
        picker_title.add_css_class("heading")
        picker.append(picker_title)

        self._monitor_dropdown = Gtk.DropDown(hexpand=True)
        self._monitor_dropdown.set_tooltip_text("Select monitor")
        self._monitor_dropdown.set_sensitive(False)
        self._build_monitor_dropdown_factories()
        self._monitor_dropdown.connect(
            "notify::selected", self._on_monitor_dropdown_selected
        )
        picker.append(self._monitor_dropdown)

        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        sidebar.append(picker)
        sidebar.append(Gtk.Separator())
        sidebar.append(scroll)
        self._split.set_sidebar(sidebar)

        # Toast overlay + header in una ToolbarView
        self._toast_overlay = Adw.ToastOverlay()
        self._toast_overlay.set_child(self._split)
        toolbar_view = Adw.ToolbarView()
        toolbar_view.add_top_bar(header)
        self._banner = UnsavedBanner(
            on_revert=self._revert_unsaved,
            on_save=lambda: self.activate_action("win.save", None),
        )
        toolbar_view.add_top_bar(self._banner)
        toolbar_view.set_content(self._toast_overlay)
        self.set_content(toolbar_view)

    def _setup_actions(self) -> None:
        """Set up keyboard shortcuts."""
        # Ctrl+S -> save
        action_save = Gio.SimpleAction(name="save")
        action_save.connect("activate", lambda *_: self._save_then_switch_saved_profile(None))
        self.add_action(action_save)

        # Ctrl+R -> detect
        action_detect = Gio.SimpleAction(name="detect")
        action_detect.connect("activate", lambda *_: self._on_detect_clicked(None))
        self.add_action(action_detect)

        app = self.get_application()
        app.set_accels_for_action("win.save", ["<Control>s"])
        app.set_accels_for_action("win.detect", ["<Control>r"])

    def _build_menu(self, header: Adw.HeaderBar) -> None:
        """Build the hamburger menu with sections."""
        menu = Gio.Menu()

        # ── Workspace rules (non per Niri e Umbriel: workspace per monitor) ──
        if not isinstance(self._ipc, NO_WORKSPACE_RULES):
            section_ws = Gio.Menu()
            item_ws = Gio.MenuItem.new("Workspace Rules\u2026", "win.workspaces")
            item_ws.set_icon(Gio.ThemedIcon.new("view-grid-symbolic"))
            section_ws.append_item(item_ws)
            menu.append_section(None, section_ws)

            action_ws = Gio.SimpleAction(name="workspaces")
            action_ws.connect("activate", lambda *_: self._on_workspaces_clicked(None))
            self.add_action(action_ws)

        # ── Settings section ──
        section_settings = Gio.Menu()
        item_prefs = Gio.MenuItem.new("Preferences", "win.preferences")
        item_prefs.set_icon(Gio.ThemedIcon.new("preferences-system-symbolic"))
        section_settings.append_item(item_prefs)
        menu.append_section(None, section_settings)

        if is_sddm_running():
            # SDDM toggle action (used in preferences dialog)
            update_sddm = self._app_settings.get("update_sddm", True)
            action_sddm = Gio.SimpleAction.new_stateful(
                "update-sddm", None, GLib.Variant.new_boolean(update_sddm),
            )
            action_sddm.connect("activate", self._on_sddm_toggled)
            self.add_action(action_sddm)

        # Preferences action
        action_prefs = Gio.SimpleAction(name="preferences")
        action_prefs.connect("activate", self._on_preferences)
        self.add_action(action_prefs)

        # ── About section ──
        section_about = Gio.Menu()
        item_about = Gio.MenuItem.new("About Monique", "win.about")
        item_about.set_icon(Gio.ThemedIcon.new("help-about-symbolic"))
        section_about.append_item(item_about)
        menu.append_section(None, section_about)

        action_about = Gio.SimpleAction(name="about")
        action_about.connect("activate", self._on_about)
        self.add_action(action_about)

        menu_btn = Gtk.MenuButton(
            icon_name="open-menu-symbolic",
            menu_model=menu,
            tooltip_text="Menu",
        )
        header.pack_end(menu_btn)

    def _compositor_name(self) -> str:
        if isinstance(self._ipc, NiriIPC):
            return "Niri"
        if isinstance(self._ipc, UmbrielIPC):
            return "Umbriel"
        if isinstance(self._ipc, SwayIPC):
            return "Sway"
        return "Hyprland"

    def _update_subtitle(self) -> None:
        """Show the compositor and the monitor counts under the title."""
        if not self._compositor_found:
            self._window_title.set_subtitle("Not connected")
            return
        enabled = sum(1 for m in self._monitors if m.enabled)
        self._window_title.set_subtitle(
            header_subtitle(self._compositor_name(), len(self._monitors), enabled)
        )

    def _build_monitor_dropdown_factories(self) -> None:
        """Show a compact label in the button and the full one in the popup."""
        btn_factory = Gtk.SignalListItemFactory()

        def setup_btn(factory, list_item):
            list_item.set_child(
                Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
            )

        def bind_btn(factory, list_item):
            pos = list_item.get_position()
            labels = self._monitor_labels_compact
            list_item.get_child().set_label(
                labels[pos] if 0 <= pos < len(labels) else ""
            )

        btn_factory.connect("setup", setup_btn)
        btn_factory.connect("bind", bind_btn)

        list_factory = Gtk.SignalListItemFactory()

        def setup_list(factory, list_item):
            list_item.set_child(Gtk.Label(xalign=0))

        def bind_list(factory, list_item):
            list_item.get_child().set_label(list_item.get_item().get_string())

        list_factory.connect("setup", setup_list)
        list_factory.connect("bind", bind_list)

        self._monitor_dropdown.set_factory(btn_factory)
        self._monitor_dropdown.set_list_factory(list_factory)

    def _on_preferences(self, action: Gio.SimpleAction, param) -> None:
        """Show the preferences dialog."""
        dialog = Adw.PreferencesDialog(title="Preferences")

        # ── Display Manager group ──
        page = Adw.PreferencesPage(
            title="General",
            icon_name="preferences-system-symbolic",
        )
        dialog.add(page)

        # ── Monitor Identification group ──
        grp_id = Adw.PreferencesGroup(
            title="Monitor Identification",
            description="How monitors are identified in config files",
        )
        page.add(grp_id)

        sw_port = Adw.SwitchRow(
            title="Use port names (e.g. DP-1, HDMI-A-1)",
            subtitle="When disabled, monitors are identified by description (recommended)",
        )
        sw_port.set_active(self._app_settings.get("use_port_names", False))
        sw_port.connect("notify::active", self._on_port_names_switch_changed)
        grp_id.add(sw_port)

        # ── Output Directory group ──
        grp_out = Adw.PreferencesGroup(
            title="Config Output",
            description=(
                "Where generated monitor config files are written. The filename is "
                "a base name (no extension), relative to the compositor's config "
                "directory; leave empty for the compositor default."
            ),
        )
        page.add(grp_out)

        entry_config_dir = Adw.EntryRow(
            title="Custom config directory",
        )
        entry_config_dir.set_text(self._app_settings.get("config_dir", ""))
        entry_config_dir.connect("changed", self._on_config_dir_changed)
        grp_out.add(entry_config_dir)

        entry_config_name = Adw.EntryRow(
            title="Monitor config filename (no extension)",
        )
        entry_config_name.set_text(
            self._app_settings.get("monitor_config_name", "")
        )
        # Adw.EntryRow has no subtitle; the live filename preview goes in the
        # tooltip, updated on every change.
        entry_config_name.set_tooltip_text(
            self._config_name_tooltip(
                self._app_settings.get("monitor_config_name", "")
            )
        )
        entry_config_name.connect("changed", self._on_config_name_changed)
        grp_out.add(entry_config_name)

        # ── kanshi group ──
        grp_kanshi = Adw.PreferencesGroup(
            title="kanshi",
            description=(
                f"Add 'include {kanshi_monitors_path()}' to your kanshi "
                "config once. Run either kanshi or moniqued, not both."
            ),
        )
        page.add(grp_kanshi)

        sw_kanshi = Adw.SwitchRow(
            title="Generate kanshi config",
            subtitle="Write all saved profiles to a .kanshi file on every apply",
        )
        sw_kanshi.set_active(self._app_settings.get("kanshi_config", False))
        grp_kanshi.add(sw_kanshi)

        row_moniqued = Adw.ActionRow(
            title="moniqued is running",
            subtitle=(
                "Stop it before starting kanshi: "
                "systemctl --user disable --now moniqued"
            ),
        )
        row_moniqued.add_prefix(
            Gtk.Image.new_from_icon_name("dialog-warning-symbolic")
        )
        row_moniqued.set_visible(sw_kanshi.get_active() and is_moniqued_running())
        grp_kanshi.add(row_moniqued)
        sw_kanshi.connect(
            "notify::active", self._on_kanshi_switch_changed, row_moniqued
        )

        # ── Hyprland config format group ──
        if is_hyprland_installed():
            grp_hypr = Adw.PreferencesGroup(
                title="Hyprland Config Format",
                description="Which monitor config files are generated for Hyprland",
            )
            page.add(grp_hypr)

            combo_fmt = Adw.ComboRow(
                title="Config format",
                subtitle="Lua requires Hyprland 0.55 or later",
                icon_name="text-x-generic-symbolic",
            )
            combo_fmt.set_model(Gtk.StringList.new(
                [label for _, label in _HYPR_FORMAT_CHOICES]
            ))
            current_fmt = normalize_hypr_format(self._app_settings.get("hypr_config_format"))
            combo_fmt.set_selected(
                [value for value, _ in _HYPR_FORMAT_CHOICES].index(current_fmt)
            )
            combo_fmt.connect("notify::selected", self._on_hypr_format_changed)
            grp_hypr.add(combo_fmt)

        # ── Display Manager group ──
        grp_dm = Adw.PreferencesGroup(
            title="Display Manager",
            description="Configure login screen integration",
        )
        page.add(grp_dm)

        has_dm = False

        if is_sddm_running():
            has_dm = True
            sw_sddm = Adw.SwitchRow(
                title="Update SDDM Xsetup",
                subtitle="Write xrandr layout to the SDDM login screen script",
                icon_name="system-lock-screen-symbolic",
            )
            sw_sddm.set_active(self._app_settings.get("update_sddm", True))
            sw_sddm.connect("notify::active", self._on_sddm_switch_changed)
            grp_dm.add(sw_sddm)

        if is_greetd_running():
            has_dm = True
            sw_greetd = Adw.SwitchRow(
                title="Update greetd sway config",
                subtitle="Add 'include /etc/greetd/monique-monitors.conf' to your sway-config",
                icon_name="system-lock-screen-symbolic",
            )
            sw_greetd.set_active(self._app_settings.get("update_greetd", True))
            sw_greetd.connect("notify::active", self._on_greetd_switch_changed)
            grp_dm.add(sw_greetd)

        if not has_dm:
            row_no_dm = Adw.ActionRow(
                title="No supported display manager detected",
                icon_name="dialog-information-symbolic",
            )
            row_no_dm.add_css_class("dim-label")
            grp_dm.add(row_no_dm)

        # ── Workspaces group (Niri and Umbriel handle migration natively) ──
        if not isinstance(self._ipc, NO_WORKSPACE_RULES):
            grp_ws = Adw.PreferencesGroup(
                title="Workspaces",
                description="Configure workspace behavior on monitor changes",
            )
            page.add(grp_ws)

            sw_migrate = Adw.SwitchRow(
                title="Migrate workspaces on monitor removal",
                subtitle="Move workspaces to primary monitor when their monitor is disabled",
            )
            sw_migrate.set_active(self._app_settings.get("migrate_workspaces", True))
            sw_migrate.connect("notify::active", self._on_migrate_switch_changed)
            grp_ws.add(sw_migrate)

        # ── Clamshell Mode group ──
        grp_clam = Adw.PreferencesGroup(
            title="Clamshell Mode",
            description="Automatically disable the internal display when external monitors are connected",
        )
        page.add(grp_clam)

        sw_clamshell = Adw.SwitchRow(
            title="Enable clamshell mode",
            subtitle="Disable laptop screen when external monitors are present (daemon)",
            icon_name="computer-symbolic",
        )
        sw_clamshell.set_active(self._app_settings.get("clamshell_mode", False))
        sw_clamshell.connect("notify::active", self._on_clamshell_switch_changed)
        grp_clam.add(sw_clamshell)

        dialog.present(self)

    def _on_sddm_switch_changed(self, row: Adw.SwitchRow, pspec) -> None:
        """Handle the SDDM switch toggle in preferences."""
        new_val = row.get_active()
        self._app_settings["update_sddm"] = new_val
        save_app_settings(self._app_settings)
        # Sync the stateful action if it exists
        action = self.lookup_action("update-sddm")
        if action:
            action.set_state(GLib.Variant.new_boolean(new_val))
        state = "enabled" if new_val else "disabled"
        self._toast(f"SDDM Xsetup update {state}")

    def _on_hypr_format_changed(self, row: Adw.ComboRow, pspec) -> None:
        """Handle the Hyprland config format selection in preferences."""
        index = row.get_selected()
        if index >= len(_HYPR_FORMAT_CHOICES):
            return
        value, label = _HYPR_FORMAT_CHOICES[index]
        self._app_settings["hypr_config_format"] = value
        save_app_settings(self._app_settings)
        self._toast(f"Hyprland config format: {label}")

    def _on_greetd_switch_changed(self, row: Adw.SwitchRow, pspec) -> None:
        """Handle the greetd switch toggle in preferences."""
        new_val = row.get_active()
        self._app_settings["update_greetd"] = new_val
        save_app_settings(self._app_settings)
        state = "enabled" if new_val else "disabled"
        self._toast(f"greetd monitor config update {state}")

    def _on_migrate_switch_changed(self, row: Adw.SwitchRow, pspec) -> None:
        """Handle the migrate workspaces switch toggle in preferences."""
        new_val = row.get_active()
        self._app_settings["migrate_workspaces"] = new_val
        save_app_settings(self._app_settings)
        state = "enabled" if new_val else "disabled"
        self._toast(f"Workspace migration {state}")

    def _on_kanshi_switch_changed(
        self, row: Adw.SwitchRow, pspec, warning_row: Adw.ActionRow
    ) -> None:
        """Handle the kanshi config switch toggle in preferences."""
        new_val = row.get_active()
        self._app_settings["kanshi_config"] = new_val
        save_app_settings(self._app_settings)
        warning_row.set_visible(new_val and is_moniqued_running())
        state = "enabled" if new_val else "disabled"
        self._toast(f"kanshi config generation {state}")

    def _on_port_names_switch_changed(self, row: Adw.SwitchRow, pspec) -> None:
        """Handle the port names switch toggle in preferences."""
        new_val = row.get_active()
        self._app_settings["use_port_names"] = new_val
        save_app_settings(self._app_settings)
        self._canvas.set_use_description(not new_val)
        self._refresh_monitor_dropdown()
        mode = "port names" if new_val else "descriptions"
        self._toast(f"Monitor identification: {mode}")

    def _on_config_dir_changed(self, row: Adw.EntryRow) -> None:
        """Handle the config directory entry change in preferences."""
        text = row.get_text().strip()
        if text:
            self._app_settings["config_dir"] = text
        else:
            self._app_settings.pop("config_dir", None)
        save_app_settings(self._app_settings)

    @staticmethod
    def _config_name_tooltip(raw: str) -> str:
        """Build the live filename-preview tooltip for the config-name row.

        Shows the effective files after sanitizing, so the user sees any
        traversal/extension stripping applied to what they typed.
        """
        effective = sanitize_monitor_config_name(raw)
        return (
            "Relative to the compositor config directory.\n"
            f"Files: {effective}.kdl (Niri), {effective}.conf (Sway/Hyprland), "
            f"{effective}.lua (Hyprland Lua), {effective}.kanshi (kanshi), "
            f"{effective}.toml (Umbriel)"
        )

    def _on_config_name_changed(self, row: Adw.EntryRow) -> None:
        """Handle the monitor config filename entry change in preferences.

        Empty (or a value equal to the default) means "use the built-in name",
        so we drop the key entirely.  Otherwise store the raw text; it is
        sanitized on read via ``get_monitor_config_name``.  The effective name
        is shown in the tooltip so the user sees traversal/extension stripping.
        """
        text = row.get_text().strip()
        effective = sanitize_monitor_config_name(text)
        if not text or effective == DEFAULT_MONITOR_CONFIG_NAME:
            self._app_settings.pop("monitor_config_name", None)
        else:
            self._app_settings["monitor_config_name"] = text
        save_app_settings(self._app_settings)
        row.set_tooltip_text(self._config_name_tooltip(text))

    def _on_clamshell_switch_changed(self, row: Adw.SwitchRow, pspec) -> None:
        """Handle the clamshell mode switch toggle in preferences."""
        new_val = row.get_active()
        self._app_settings["clamshell_mode"] = new_val
        save_app_settings(self._app_settings)
        state = "enabled" if new_val else "disabled"
        self._toast(f"Clamshell mode {state}")

    def _on_sddm_toggled(self, action: Gio.SimpleAction, param) -> None:
        """Toggle the 'update SDDM Xsetup' setting (from menu action)."""
        new_val = not action.get_state().get_boolean()
        action.set_state(GLib.Variant.new_boolean(new_val))
        self._app_settings["update_sddm"] = new_val
        save_app_settings(self._app_settings)
        state = "enabled" if new_val else "disabled"
        self._toast(f"SDDM Xsetup update {state}")

    def _on_about(self, action: Gio.SimpleAction, param) -> None:
        """Show the About dialog."""
        about = Adw.AboutDialog(
            application_name="Monique",
            application_icon="com.github.monique",
            version="0.8.3",
            developer_name="Monique contributors",
            comments="MONitor Integrated QUick Editor for Hyprland, Sway, Niri and Umbriel",
            license_type=Gtk.License.GPL_3_0,
        )
        about.present(self)

    # ── Lid monitoring ─────────────────────────────────────────────────

    def _start_lid_monitor(self) -> None:
        """Monitor lid state via UPower D-Bus to update clamshell indicators."""
        try:
            self._dbus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
            result = self._dbus.call_sync(
                "org.freedesktop.UPower",
                "/org/freedesktop/UPower",
                "org.freedesktop.DBus.Properties",
                "Get",
                GLib.Variant("(ss)", ("org.freedesktop.UPower", "LidIsPresent")),
                GLib.VariantType("(v)"),
                Gio.DBusCallFlags.NONE, -1, None,
            )
            if not result.get_child_value(0).get_variant().get_boolean():
                return

            result = self._dbus.call_sync(
                "org.freedesktop.UPower",
                "/org/freedesktop/UPower",
                "org.freedesktop.DBus.Properties",
                "Get",
                GLib.Variant("(ss)", ("org.freedesktop.UPower", "LidIsClosed")),
                GLib.VariantType("(v)"),
                Gio.DBusCallFlags.NONE, -1, None,
            )
            self._lid_closed = result.get_child_value(0).get_variant().get_boolean()
            self._update_clamshell_indicators()

            def _on_signal(_conn, _sender, _path, _iface, _signal, params, _ud):
                iface_name = params.get_child_value(0).get_string()
                if iface_name != "org.freedesktop.UPower":
                    return
                changed = params.get_child_value(1)
                lid_val = changed.lookup_value("LidIsClosed", GLib.VariantType("b"))
                if lid_val is None:
                    return
                self._lid_closed = lid_val.get_boolean()
                GLib.idle_add(self._on_lid_changed)

            self._dbus.signal_subscribe(
                "org.freedesktop.UPower",
                "org.freedesktop.DBus.Properties",
                "PropertiesChanged",
                "/org/freedesktop/UPower",
                None, Gio.DBusSignalFlags.NONE, _on_signal, None,
            )
        except (OSError, GLib.Error) as e:
            log.debug("Could not subscribe to UPower lid signal: %s", e)

    def _on_lid_changed(self) -> bool:
        """Called on the main thread when lid state changes."""
        self._update_clamshell_indicators()
        # Reload monitors from compositor to reflect daemon changes
        GLib.timeout_add(1000, self._deferred_reload)
        return False

    def _deferred_reload(self) -> bool:
        """Reload monitor state after daemon has had time to apply."""
        self._load_current_state()
        return False

    def _update_clamshell_indicators(self) -> None:
        """Update canvas to highlight clamshell-managed monitors."""
        clamshell = self._app_settings.get("clamshell_mode", False)
        if clamshell and self._lid_closed:
            indices = {
                i for i, m in enumerate(self._monitors) if m.is_internal
            }
        else:
            indices = set()
        self._canvas.set_clamshell_indices(indices)
        # Update properties panel lock state
        idx = self._canvas.selected_index
        if 0 <= idx < len(self._monitors):
            m = self._monitors[idx]
            self._props.set_enabled_locked(clamshell and m.is_internal)

    # ── Data Loading ─────────────────────────────────────────────────

    def _load_workspace_rules_from_conf(self) -> list[WorkspaceRule]:
        """Read workspace rules from the Hyprland monitor config we wrote."""
        # Niri and Umbriel don't support Hyprland-style workspace rules
        if isinstance(self._ipc, NO_WORKSPACE_RULES):
            return []

        # The legacy config is only written for the "legacy"/"both" formats,
        # so fall back to the Lua one when it is the only file we generated.
        for conf in hyprland_config_paths():
            if not conf.exists():
                continue
            parse = (
                WorkspaceRule.from_hyprland_lua_line
                if conf.suffix == ".lua"
                else WorkspaceRule.from_hyprland_line
            )
            rules = [
                rule
                for line in conf.read_text(encoding="utf-8").splitlines()
                if (rule := parse(line))
            ]
            return rules
        return []

    def _load_current_state(self, *, select_profile: bool = False) -> None:
        """Query compositor for current monitor state."""
        if not self._compositor_found:
            self._update_subtitle()
            self._toast(NO_COMPOSITOR_MESSAGE)
            return
        try:
            self._monitors = self._ipc.get_monitors()
            self._place_disabled(self._monitors)
            self._snapshot_sizes()
            self._restore_icc_profiles(self._monitors)
            self._restore_default_monitor(self._monitors)
            self._workspace_rules = self._load_workspace_rules_from_conf()
            self._canvas.monitors = self._monitors
            if self._monitors:
                self._canvas.selected_index = 0
                self._update_properties_for_selected()
            self._refresh_monitor_dropdown()
            self._update_clamshell_indicators()
            self._current_profile_name = ""
            if select_profile:
                self._select_matching_profile()
        except (OSError, RuntimeError) as e:
            self._window_title.set_subtitle("Not connected")
            self._toast(f"Cannot connect to compositor: {e}")

    def _restore_icc_profiles(self, monitors: list[MonitorConfig]) -> None:
        """Refill the ICC profiles that hyprctl does not report.

        Come per le workspace rules, l'unica fonte è il config che abbiamo
        scritto: senza questo passaggio ogni reload azzererebbe il campo e il
        salvataggio successivo perderebbe il profilo scelto dall'utente.
        """
        if not isinstance(self._ipc, HyprlandIPC):
            return

        profiles = read_icc_profiles()
        if not profiles:
            return

        for m in monitors:
            if m.icc_profile:
                continue
            by_desc = profiles.get(f"desc:{m.description}", "") if m.description else ""
            m.icc_profile = by_desc or profiles.get(m.name, "")

    def _restore_default_monitor(self, monitors: list[MonitorConfig]) -> None:
        """Refill the startup-focus flag, which no compositor reports over IPC."""
        if isinstance(self._ipc, UmbrielIPC):
            self._restore_umbriel_settings(monitors)
            return
        if isinstance(self._ipc, HyprlandIPC):
            identifiers = [read_default_monitor()]
        elif isinstance(self._ipc, NiriIPC):
            identifiers = read_focus_at_startup()
        else:
            return

        for m in monitors:
            m.focus_at_startup = any(
                monitor_matches_identifier(m, i) for i in identifiers
            )

    @staticmethod
    def _restore_umbriel_settings(monitors: list[MonitorConfig]) -> None:
        """Refill the settings Umbriel's IPC does not report from monitors.toml."""
        path = umbriel_monitors_path()
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            return
        restore_config_settings(monitors, text)

    @staticmethod
    def _place_disabled(monitors: list[MonitorConfig]) -> None:
        """Position disabled monitors below the active layout so they're visible."""
        enabled = [m for m in monitors if m.enabled]
        disabled = [m for m in monitors if not m.enabled]
        if not disabled:
            return

        if enabled:
            max_y = max(m.y + m.logical_height for m in enabled)
            min_x = min(m.x for m in enabled)
        else:
            max_y = 0
            min_x = 0

        gap = 200  # logical pixels gap between active and disabled section
        x_cursor = min_x
        for m in disabled:
            m.x = round(x_cursor)
            m.y = round(max_y + gap)
            x_cursor += m.logical_width + 100

    def _update_properties_for_selected(self) -> None:
        idx = self._canvas.selected_index
        if 0 <= idx < len(self._monitors):
            m = self._monitors[idx]
            names = [mon.name for mon in self._monitors if mon is not m]
            self._props.set_mirror_monitors(names)
            self._props.update_from_monitor(m)
            # Lock enabled switch for internal monitors when clamshell is active
            clamshell = self._app_settings.get("clamshell_mode", False)
            self._props.set_enabled_locked(clamshell and m.is_internal)
        else:
            self._props.update_from_monitor(None)

    # ── Monitor picker ───────────────────────────────────────────────

    def _monitor_label(self, m: MonitorConfig) -> tuple[str, str]:
        """Return the (compact, full) dropdown labels for a monitor."""
        port = m.name or ""
        desc = m.description or ""
        use_port = self._app_settings.get("use_port_names", False)

        if use_port or not desc:
            full = compact = port or desc or "?"
        else:
            full = f"{desc} ({port})" if port and port not in desc else desc
            compact = f"{desc[:14].rstrip()}… ({port})" if len(desc) > 14 and port else desc

        if not m.enabled:
            full += " — disabled"
            compact += " — disabled"
        return compact, full

    def _refresh_monitor_dropdown(self) -> None:
        """Rebuild the monitor picker and sync it with the canvas selection."""
        compact_labels: list[str] = []
        full_labels: list[str] = []
        for m in self._monitors:
            compact, full = self._monitor_label(m)
            compact_labels.append(compact)
            full_labels.append(full)

        # Avoid rebuilding the model on every property tweak: it would close
        # an open popover and needlessly re-bind all rows.
        if (compact_labels != self._monitor_labels_compact
                or full_labels != self._monitor_labels_full):
            self._monitor_labels_compact = compact_labels
            self._monitor_labels_full = full_labels
            self._inhibit_monitor_switch = True
            self._monitor_dropdown.set_model(Gtk.StringList.new(full_labels))
            self._inhibit_monitor_switch = False

        self._monitor_dropdown.set_sensitive(bool(self._monitors))
        self._sync_monitor_dropdown(self._canvas.selected_index)
        self._update_subtitle()

    def _sync_monitor_dropdown(self, index: int) -> None:
        """Reflect a canvas selection in the monitor dropdown."""
        if self._inhibit_monitor_switch:
            return
        model = self._monitor_dropdown.get_model()
        n_items = model.get_n_items() if model is not None else 0
        self._inhibit_monitor_switch = True
        if 0 <= index < n_items:
            self._monitor_dropdown.set_selected(index)
        else:
            self._monitor_dropdown.set_selected(Gtk.INVALID_LIST_POSITION)
        self._inhibit_monitor_switch = False

    def _on_monitor_dropdown_selected(self, dropdown: Gtk.DropDown, pspec) -> None:
        """Select the monitor picked from the top dropdown."""
        if self._inhibit_monitor_switch:
            return
        idx = dropdown.get_selected()
        if 0 <= idx < len(self._monitors):
            self._canvas.selected_index = idx
            self._canvas.center_on(idx)

    def _load_profile(self, profile: Profile) -> None:
        """Load a profile into the UI."""
        self._monitors = profile.monitors
        self._place_disabled(self._monitors)
        self._snapshot_sizes()
        self._workspace_rules = profile.workspace_rules
        self._current_profile_name = profile.name
        self._base_profile_name = profile.name
        self._canvas.monitors = self._monitors
        self._last_applied_time = profile.last_applied_time
        if self._monitors:
            self._canvas.selected_index = 0
            self._update_properties_for_selected()
        self._refresh_monitor_dropdown()
        self._update_clamshell_indicators()
        self._toast(f"Loaded profile: {profile.name}")

    def _select_matching_profile(self) -> None:
        """If the current monitor layout matches a saved profile, select it."""
        current_fp = sorted(m.description for m in self._monitors if m.description)
        match = self._profile_mgr.find_best_match(current_fp, self._monitors, exact_config=True)
        if match is None:
            return
        model = self._profile_dropdown.get_model()
        for i in range(model.get_n_items()):
            if model.get_string(i) == match.name:
                self._inhibit_profile_switch = True
                self._profile_dropdown.set_selected(i)
                self._inhibit_profile_switch = False
                self._load_profile(match)
                break

    def _select_profile_by_name(self, name: str) -> None:
        """Select a profile in the dropdown by name, or (Current) if empty."""
        model = self._profile_dropdown.get_model()
        if not name:
            self._inhibit_profile_switch = True
            self._profile_dropdown.set_selected(0)
            self._inhibit_profile_switch = False
            self._base_profile_name = ""
            return
        for i in range(model.get_n_items()):
            if model.get_string(i) == name:
                self._inhibit_profile_switch = True
                self._profile_dropdown.set_selected(i)
                self._inhibit_profile_switch = False
                self._base_profile_name = name
                return

    # ── Profile Management ───────────────────────────────────────────

    def _refresh_profile_list(self) -> None:
        names = self._profile_mgr.list_profiles()
        options = ["(Current)"] + names
        self._synthetic_index = None
        if self._dirty:
            insertion_index = 1 # insert after "(Current) by default"
            if self._current_profile_name in names:
                insertion_index = options.index(self._current_profile_name) + 1
            options.insert(insertion_index, self._current_modified_profile.name)
            self._synthetic_index = insertion_index
        self._profile_dropdown.set_model(Gtk.StringList.new(options))
        self._profile_dropdown.set_selected(0)

    def _on_profile_selected(self, dropdown: Gtk.DropDown, pspec) -> None:
        if self._inhibit_profile_switch:
            return

        def switch_to_selected():
            sel = dropdown.get_selected()
            self._last_applied_time = 0.0
            self._dirty = False
            self._current_modified_profile = None
            if sel == 0:
                self._load_current_state()
                return
            model = dropdown.get_model()
            name = model.get_string(sel)
            profile = self._profile_mgr.load(name)
            if profile:
                self._load_profile(profile)

        def on_cancel(*_):
            self._dirty = True # Enforce dirty to let us stay on the unsaved profile
            return self._select_profile_by_name(self._current_modified_profile.name)

        def remove_modified_profile(*_):
            # update dropdown list to remove modified profile
            new_profile = dropdown.get_selected_item().get_string()
            self._inhibit_profile_switch = True
            self._refresh_profile_list()
            self._select_profile_by_name(new_profile)
            self._inhibit_profile_switch = False
            switch_to_selected()

        if self._dirty:
            # disables switching to saved profile if user saved the modification
            self._on_switch_profile_request(
                on_save=lambda: self._on_save_clicked(None, cancel_cb=on_cancel, success_cb=remove_modified_profile),
                on_cancel=on_cancel,
                on_discard=remove_modified_profile,
            )
        else:
            switch_to_selected()

    def _on_save_clicked(self, btn, success_cb: Callable[[Profile], None] | None = None, cancel_cb: Callable | None = None, prefer_new: bool = False) -> None:
        dialog = Adw.AlertDialog()
        dialog.set_heading("Save Profile")
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("save", "Save")
        dialog.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("save")

        # Build content: radio for existing profiles + new name entry
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_start(24)
        box.set_margin_end(24)

        existing = self._profile_mgr.list_profiles()
        self._save_radios: list[Gtk.CheckButton] = []
        group_leader: Gtk.CheckButton | None = None

        # Existing profiles as radio buttons
        if existing:
            label_existing = Gtk.Label(label="Overwrite existing:", xalign=0)
            label_existing.add_css_class("dim-label")
            box.append(label_existing)

            for name in existing:
                radio = Gtk.CheckButton(label=name)
                if group_leader is None:
                    group_leader = radio
                else:
                    radio.set_group(group_leader)
                self._save_radios.append(radio)
                box.append(radio)

            sep = Gtk.Separator()
            sep.set_margin_top(4)
            sep.set_margin_bottom(4)
            box.append(sep)

        # New profile option
        new_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._save_radio_new = Gtk.CheckButton(label="New:")
        if group_leader is not None:
            self._save_radio_new.set_group(group_leader)
        else:
            group_leader = self._save_radio_new
        new_box.append(self._save_radio_new)

        self._save_entry = Gtk.Entry(hexpand=True)
        self._save_entry.set_placeholder_text("Profile name")
        self._save_entry.set_text(self._generate_profile_name())
        new_box.append(self._save_entry)
        box.append(new_box)

        # Auto-select: if editing a loaded profile, pre-select it; else select "New"
        preselected = False
        if self._current_profile_name and existing and not prefer_new:
            for radio in self._save_radios:
                if radio.get_label() == self._current_profile_name:
                    radio.set_active(True)
                    preselected = True
                    break
        if not preselected:
            self._save_radio_new.set_active(True)

        # Focus entry when "New" is selected
        self._save_radio_new.connect("toggled", self._on_save_new_toggled)
        self._save_entry.connect("changed", lambda e: self._save_radio_new.set_active(True))

        dialog.set_extra_child(box)
        dialog.connect("response", lambda d, r: self._on_save_response(d, r, success_cb, cancel_cb))
        dialog.present(self)

    def _on_save_new_toggled(self, radio: Gtk.CheckButton) -> None:
        if radio.get_active():
            self._save_entry.grab_focus()

    def _on_save_response(self, dialog: Adw.AlertDialog,
                              response: str,
                              success_cb: Callable[[Profile], None] | None = None,
                              cancel_cb: Callable | None = None
    ) -> None:
        if response != "save":
            if cancel_cb:
                cancel_cb()
            return

        # Determine selected name
        name = ""
        if self._save_radio_new.get_active():
            name = self._save_entry.get_text().strip()
        else:
            for radio in self._save_radios:
                if radio.get_active():
                    name = radio.get_label()
                    break

        if not name:
            self._toast("No profile name specified")
            return

        profile = Profile(
            name=name,
            monitors=list(self._monitors),
            workspace_rules=list(self._workspace_rules),
            last_applied_time=self._last_applied_time,
        )
        try:
            self._profile_mgr.save(profile)
        except (OSError, TypeError, ValueError) as e:
            self._toast(f"An error occurred while saving {name}: {e}")
            if cancel_cb:
                cancel_cb()
            return
        self._dirty = False
        self._current_modified_profile = None
        self._toast(f"Profile '{name}' saved")
        if success_cb:
            success_cb(profile)


    def _save_then_switch_saved_profile(self, btn, prefer_new: bool = False) -> None:
        def after_save(profile: Profile) -> None:
            name = profile.name
            self._current_profile_name = name
            self._inhibit_profile_switch = True
            self._refresh_profile_list()
            # Select the saved profile in the dropdown
            self._select_profile_by_name(name)
            self._inhibit_profile_switch = False
        self._on_save_clicked(btn, success_cb=after_save, prefer_new=prefer_new)


    def _on_delete_profile_clicked(self, btn) -> None:
        sel = self._profile_dropdown.get_selected()
        if sel == 0:
            self._toast("Cannot delete (Current)")
            return
        if self._dirty:
            # Discard changes
            self._toast("Discarding changes")
            self._dirty = False
            self._current_modified_profile = None
            self._refresh_profile_list()
            return
        model = self._profile_dropdown.get_model()
        name = model.get_string(sel)
        self._profile_mgr.delete(name)
        self._refresh_profile_list()
        self._toast(f"Profile '{name}' deleted")

    def _generate_profile_name(self) -> str:
        """Generate a default profile name from connected monitors."""
        if not self._monitors:
            return "Default"
        names = [m.model or m.name for m in self._monitors]
        return " + ".join(names)

    # ── Dirty tracking ─────────────────────────────────────────────

    def _sync_unsaved_ui(self) -> None:
        """Show or hide the unsaved-changes banner; tolerates a partial state."""
        banner = self._banner
        if banner is None:
            return
        modified = self._current_modified_profile
        if self._dirty and modified is not None:
            base = modified.name[:-1] if modified.name.endswith("*") else modified.name
            if base == "(Current)":
                banner.set_text("Current layout has unsaved changes")
            else:
                banner.set_text(f"Profile \u201c{base}\u201d has unsaved changes")
        elif self._dirty:
            banner.set_text("Unsaved changes")
        banner.set_revealed(self._dirty)

    def _revert_unsaved(self) -> None:
        """Drop the unsaved edits and reload the profile (or the live state) they came from."""
        modified = self._current_modified_profile
        if modified is None:
            self._dirty = False
            return
        target = revert_target(modified.name, self._profile_mgr.list_profiles())
        self._last_applied_time = 0.0
        self._dirty = False
        self._current_modified_profile = None
        self._inhibit_profile_switch = True
        self._refresh_profile_list()
        self._select_profile_by_name(target or "")
        self._inhibit_profile_switch = False
        profile = self._profile_mgr.load(target) if target else None
        if profile:
            self._load_profile(profile)
        else:
            self._load_current_state()

    def _mark_dirty(self) -> None:
        """Switch dropdown to (Current) when the user modifies anything."""
        self._last_applied_time = 0.0 # reset last applied time as config has changed
        if self._dirty:
            return
        
        self._dirty = True
        self._current_modified_profile = Profile(
            name=self._profile_dropdown.get_model().get_string(self._profile_dropdown.get_selected()) + "*",
            monitors=list(self._monitors),
            workspace_rules=list(self._workspace_rules),
        )
        self._inhibit_profile_switch = True
        self._refresh_profile_list()
        self._inhibit_profile_switch = False
        self._select_profile_by_name(self._current_modified_profile.name)
        self._sync_unsaved_ui()

    # ── Canvas Events ────────────────────────────────────────────────

    def _on_monitor_selected(self, canvas: MonitorCanvas, index: int) -> None:
        self._update_properties_for_selected()
        self._sync_monitor_dropdown(index)

    def _on_monitor_double_clicked(self, canvas: MonitorCanvas, index: int) -> None:
        self._show_osd(index)

    def _on_monitor_moved(self, canvas: MonitorCanvas, index: int) -> None:
        self._mark_dirty()
        self._update_properties_for_selected()

    def _snapshot_sizes(self) -> None:
        """Memorizza la taglia logica di ogni monitor (per follow_resize)."""
        self._last_sizes = [
            (m.logical_width, m.logical_height) for m in self._monitors
        ]

    def _follow_selected_resize(self) -> None:
        """Sposta i vicini se il monitor selezionato ha cambiato taglia."""
        idx = self._canvas.selected_index
        sizes = getattr(self, "_last_sizes", [])
        if not (0 <= idx < len(self._monitors)) or len(sizes) != len(self._monitors):
            self._snapshot_sizes()
            return
        m = self._monitors[idx]
        old_w, old_h = sizes[idx]
        if m.enabled and (m.logical_width, m.logical_height) != (old_w, old_h):
            # Il monitor selezionato non si muove mai: il pannello resta valido
            follow_resize(self._monitors, idx, old_w, old_h)
        self._snapshot_sizes()

    def _on_property_changed(self, panel: PropertiesPanel) -> None:
        self._enforce_single_default_monitor()
        self._follow_selected_resize()
        self._mark_dirty()
        self._refresh_monitor_dropdown()
        self._canvas.queue_draw()

    def _enforce_single_default_monitor(self) -> None:
        """Keep the startup-focus flag on one monitor only.

        Hyprland accetta un solo nome in ``cursor:default_monitor``, quindi il
        flag si comporta come un radio button anche se Niri ne tollererebbe più
        di uno.
        """
        idx = self._canvas.selected_index
        if not (0 <= idx < len(self._monitors)):
            return
        if not self._monitors[idx].focus_at_startup:
            return

        for i, m in enumerate(self._monitors):
            if i != idx:
                m.focus_at_startup = False

    # ── Workspace Dialog ─────────────────────────────────────────────

    def _on_workspaces_clicked(self, btn) -> None:
        names = [m.name for m in self._monitors]
        descs = [m.description for m in self._monitors]
        enabled = [m.enabled for m in self._monitors]
        dialog = WorkspacePanel(
            monitor_names=names,
            monitor_descriptions=descs,
            monitor_enabled=enabled,
            application=self.get_application(),
        )
        dialog.set_rules(self._workspace_rules)
        dialog.connect("rules-changed", self._on_workspace_rules_changed)
        dialog.set_transient_for(self)
        dialog.present()

    def _on_workspace_rules_changed(self, panel: WorkspacePanel) -> None:
        self._workspace_rules = panel.get_rules()
        self._mark_dirty()

    # ── Detect ───────────────────────────────────────────────────────

    def _on_detect_clicked(self, btn) -> None:
        # switch to (Current) and invoke check unsaved changed items before
        # loading from IPC to prevent losing unsaved changes without warning
        self._profile_dropdown.set_selected(0)


    # ── Apply ────────────────────────────────────────────────────────

    def _on_apply_clicked(self, btn) -> None:
        """Apply the current configuration with backup and confirmation."""
        if not self._compositor_found:
            self._toast(NO_COMPOSITOR_MESSAGE)
            return
        profile = Profile(
            name=self._current_profile_name or "applied",
            monitors=list(self._monitors),
            workspace_rules=list(self._workspace_rules),
        )

        hypr_fmt = normalize_hypr_format(self._app_settings.get("hypr_config_format"))

        # Umbriel keeps the live transform and mode when monitors.toml goes
        # away: seed it from the live state so a revert has something to restore
        if isinstance(self._ipc, UmbrielIPC):
            try:
                self._ipc.prepare_apply(
                    use_description=not self._app_settings.get("use_port_names", False))
            except (OSError, RuntimeError) as e:
                self._toast(f"Apply failed: {e}")
                return

        # The IPC client knows which files it writes, cross-writes included
        config_paths = self._ipc.config_paths(hypr_config_format=hypr_fmt)

        # Snapshot workspaces (for revert)
        self._ws_snapshot = self._ipc.get_workspaces()
        self._migrated_workspaces: list[tuple[str, str]] = []

        created_paths = [path for path in config_paths if not path.exists()]

        # Monitor collegati prima dell'apply: disabilitarne uno può mandarlo in
        # standby e farlo sparire per qualche secondo
        try:
            connected = [m.description for m in self._ipc.get_monitors() if m.description]
        except (OSError, RuntimeError) as e:
            log.debug("Could not read connected monitors for pin: %s", e)
            connected = []

        # Backup
        for path in config_paths:
            backup_file(path)

        try:
            update_sddm = self._app_settings.get("update_sddm", True)
            update_greetd = self._app_settings.get("update_greetd", True)
            use_desc = not self._app_settings.get("use_port_names", False)
            self._ipc.apply_profile(
                profile, update_sddm=update_sddm, update_greetd=update_greetd,
                use_description=use_desc, hypr_config_format=hypr_fmt,
            )
            self._pin_applied_profile(connected)
        except (OSError, RuntimeError, subprocess.CalledProcessError) as e:
            self._toast(f"Apply failed: {e}")
            for path in config_paths:
                if not restore_backup(path) and path in created_paths and path.exists():
                    path.unlink()
            return

        # Migrate orphaned workspaces if setting is on (Niri and Umbriel do it natively)
        if not isinstance(self._ipc, NO_WORKSPACE_RULES) and self._app_settings.get("migrate_workspaces", True):
            self._migrate_orphaned_workspaces(profile)

        # Show confirmation dialog with countdown
        self._show_confirm_dialog(config_paths, created_paths)

    def _pin_applied_profile(self, connected: list[str]) -> None:
        """Tell the daemon this profile is the user's choice for these monitors.

        Written at apply time, not on confirm: the daemon reacts to the
        standby flap within the confirm countdown.  Revert restores the
        previous pin.  An unsaved layout has no profile to pin, so the pin
        is cleared and the daemon goes back to best match.
        """
        self._previous_pin = get_pinned_profile()
        saved = self._current_profile_name and self._profile_mgr.load(self._current_profile_name)
        if saved and connected:
            save_pinned_profile(self._current_profile_name, connected)
        else:
            save_pinned_profile(None)

    def _migrate_orphaned_workspaces(self, profile: Profile) -> None:
        """Move workspaces from disabled/removed monitors to the primary monitor."""
        enabled_names = {m.name for m in profile.monitors if m.enabled}
        if not enabled_names:
            return

        # Primary = first enabled monitor in profile
        primary = next(m.name for m in profile.monitors if m.enabled)

        self._migrated_workspaces = []
        for ws in self._ws_snapshot:
            ws_monitor = ws.get("monitor", "")
            ws_name = str(ws.get("name", ws.get("id", "")))
            if ws_monitor and ws_monitor not in enabled_names:
                try:
                    self._ipc.move_workspace_to_monitor(ws_name, primary)
                    self._migrated_workspaces.append((ws_name, ws_monitor))
                except (OSError, RuntimeError) as e:
                    log.debug("Could not migrate workspace %s: %s", ws_name, e)

    def _show_confirm_dialog(self, conf_paths, created_paths) -> None:
        self._confirm_remaining = CONFIRM_TIMEOUT
        dialog = Adw.AlertDialog()
        dialog.set_heading("Keep Settings?")
        dialog.set_body(f"Reverting in {self._confirm_remaining}s if not confirmed...")
        dialog.add_response("revert", "Revert")
        dialog.set_response_appearance("revert", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.add_response("keep", "Keep Settings")
        dialog.set_response_appearance("keep", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("keep")
        dialog.set_close_response("revert")

        self._confirm_dialog = dialog
        self._confirm_conf_paths = list(conf_paths)
        self._confirm_created_paths = list(created_paths)

        # Start countdown
        self._confirm_timer_id = GLib.timeout_add(1000, self._confirm_tick)
        dialog.connect("response", self._on_confirm_response)
        dialog.present(self)

    def _confirm_tick(self) -> bool:
        self._confirm_remaining -= 1
        if self._confirm_remaining <= 0:
            # Auto-revert
            self._confirm_dialog.force_close()
            self._do_revert()
            return False
        self._confirm_dialog.set_body(f"Reverting in {self._confirm_remaining}s if not confirmed...")
        return True

    def _on_confirm_response(self, dialog: Adw.AlertDialog, response: str) -> None:
        if self._confirm_timer_id:
            GLib.source_remove(self._confirm_timer_id)
            self._confirm_timer_id = 0

        if response == "keep":
            # Remove backup
            for path in self._confirm_conf_paths:
                bak = path.with_suffix(path.suffix + ".bak")
                if bak.exists():
                    bak.unlink()
            self._confirm_created_paths = []
            self._migrated_workspaces = []
            self._base_profile_name = self._current_profile_name
            self._last_applied_time = time.time()
            # update profile's last applied time if applicable
            # if its edited, then its no longer a named profile enforced by mark dirty
            if profile := self._profile_mgr.load(self._base_profile_name):
                profile.last_applied_time = self._last_applied_time
                self._profile_mgr.save(profile)
            save_active_profile(self._current_profile_name or None)
            self._toast("Settings kept")
        else:
            self._do_revert()

    def _do_revert(self) -> None:
        # Il pin scritto dall'apply annullato non deve sopravvivere al revert
        if self._previous_pin:
            save_pinned_profile(*self._previous_pin)
        else:
            save_pinned_profile(None)

        # Restore migrated workspaces to their original monitors
        for ws_name, original_monitor in self._migrated_workspaces:
            try:
                self._ipc.move_workspace_to_monitor(ws_name, original_monitor)
            except (OSError, RuntimeError) as e:
                log.debug("Could not restore workspace %s: %s", ws_name, e)
        self._migrated_workspaces = []

        restored = False
        for path in self._confirm_conf_paths:
            if restore_backup(path):
                restored = True
            elif path in self._confirm_created_paths and path.exists():
                path.unlink()
                restored = True
        self._confirm_created_paths = []

        if restored:
            try:
                self._ipc.reload()
            except (OSError, RuntimeError) as e:
                self._toast(f"Revert reload failed: {e}")
                return

            # Backup restored; GUI left untouched to avoid disrupting user's current
            # editing/viewing session
            self._toast("Configuration restored from backup")
        else:
            self._toast("No backup to revert")

    # ── OSD ───────────────────────────────────────────────────────────

    def _dismiss_osds(self) -> None:
        """Close the OSD overlays still on screen."""
        for osd in self._osds:
            osd.dismiss()
        self._osds = []

    def _show_osd(self, index: int) -> None:
        """Show an OSD overlay on the physical monitor corresponding to index."""
        self._dismiss_osds()
        if index < 0 or index >= len(self._monitors):
            return

        mon = self._monitors[index]
        gdk_mon = self._find_gdk_monitor(mon.name)
        if gdk_mon is None:
            return

        osd = MonitorOSD(self.get_application(), gdk_mon, mon.name)
        self._osds = [osd]
        osd.show_timed()

        # Re-focus the main window so the OSD doesn't steal it
        GLib.idle_add(self.present)

    def _on_identify_clicked(self) -> None:
        """Show an OSD on every enabled monitor; a toast lists the ones not found."""
        self._dismiss_osds()
        missing: list[str] = []
        for mon in self._monitors:
            if not mon.enabled:
                continue  # senza output non c'è nulla da identificare
            gdk_mon = self._find_gdk_monitor(mon.name)
            if gdk_mon is None:
                missing.append(mon.name)
                continue
            osd = MonitorOSD(self.get_application(), gdk_mon, mon.name)
            self._osds.append(osd)
            osd.show_timed()
        if self._osds:
            # Re-focus the main window so the OSD doesn't steal it
            GLib.idle_add(self.present)
        if missing:
            self._toast("Could not identify: " + ", ".join(missing))

    def _find_gdk_monitor(self, connector: str) -> Gdk.Monitor | None:
        """Find the Gdk.Monitor matching a connector name like 'DP-1'."""
        display = Gdk.Display.get_default()
        if display is None:
            return None
        monitors = display.get_monitors()
        for i in range(monitors.get_n_items()):
            gdk_mon = monitors.get_item(i)
            if gdk_mon.get_connector() == connector:
                return gdk_mon
        return None

    def _check_unsaved_changes(
        self,
        body_text: str,
        on_save: Callable | None = None,
        on_cancel: Callable | None = None,
        on_discard: Callable | None = None,
    ) -> bool:
        """If there are unsaved changes, show a dialog asking the user to save/discard/cancel
        and return True and block the GUI action until user responds.\n
        Otherwise return False indicating there are no unsaved changes."""
        if not self._dirty:
            return False  # Ignore if no unsaved changes
    
        dialog = Adw.AlertDialog()
        dialog.set_heading("Unsaved Changes")
        dialog.set_body(body_text)

        dialog.add_response("discard", "Discard")
        dialog.set_response_appearance("discard", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("save", "Save")
        dialog.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("save")
        dialog.set_close_response("cancel")

        # Create handler with closures
        def on_response(_, response: str):
            if response == "cancel":
                if on_cancel:
                    on_cancel()
                return
            if response == "save":
                if on_save:
                    on_save()
                return
            self._dirty = False  # No longer dirty since user chose to discard
            if on_discard:
                on_discard()
        dialog.connect("response", on_response)
        dialog.present(self)
        return True  # block action until user responds

    def _on_switch_profile_request(
        self,
        on_save: Callable | None = None,
        on_cancel: Callable | None = None,
        on_discard: Callable | None = None,
    ) -> bool:
        return self._check_unsaved_changes(
            "Save changes before switching profiles?",
            on_save=on_save,
            on_cancel=on_cancel,
            on_discard=on_discard,
        )

    # ── Close ─────────────────────────────────────────────────────────

    def _on_close_request(self, window: Adw.ApplicationWindow) -> bool:
        def save_and_close():
            self._on_save_clicked(None, success_cb=lambda _: self.close())
        
        return self._check_unsaved_changes(
            "Save changes before exiting?",
            on_save=save_and_close,
            on_discard=self.close,
        )

    # ── Helpers ──────────────────────────────────────────────────────

    def _toast(self, message: str) -> None:
        toast = Adw.Toast(title=message, timeout=3)
        self._toast_overlay.add_toast(toast)
