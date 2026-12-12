"""Dialog delle workspace rules, raggruppate per monitor."""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Gdk, Adw, GLib, GObject

from .models import WorkspaceRule
from .quick_setup import show_quick_setup
from .ui_text import TRISTATE_LABELS, tristate_from_index, tristate_to_index
from .widgets import UnsetStepRow
from .workspace_groups import group_rules, move_within_group, set_monitor


def _badge_text(workspace: str) -> str:
    """Testo del badge: il numero, o l'iniziale per i workspace con nome."""
    if not workspace:
        return "?"
    if workspace.isdigit():
        return workspace
    name = workspace.split(":", 1)[-1] or workspace
    return name[0].upper()


class WorkspacePanel(Adw.Dialog):
    """Dialog for managing workspace-to-monitor assignments, grouped by monitor."""

    __gtype_name__ = "WorkspacePanel"

    __gsignals__ = {
        "rules-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(
        self,
        monitor_names: list[str] | None = None,
        monitor_descriptions: list[str] | None = None,
        monitor_enabled: list[bool] | None = None,
        monitor_models: list[str] | None = None,
    ) -> None:
        super().__init__()
        self._rules: list[WorkspaceRule] = []
        self._monitor_names = monitor_names or []
        self._monitor_descriptions = monitor_descriptions or []
        self._monitor_models = monitor_models or []
        self._drag_index: int = -1
        self._monitor_enabled = monitor_enabled or [True] * len(self._monitor_names)
        self._building = False
        self._rows: dict[int, Adw.ExpanderRow] = {}
        self._badges: dict[int, Gtk.Label] = {}

        self.set_title("Workspace Rules")
        self.set_content_width(660)
        self.set_content_height(720)

        self._build_ui()

    # -- UI building ----------------------------------------------------------

    def _build_ui(self) -> None:
        toolbar = Adw.ToolbarView()

        header = Adw.HeaderBar()
        btn_quick = Gtk.Button(label="Quick Setup…")
        btn_quick.add_css_class("ws-quick")
        btn_quick.set_tooltip_text("Distribute workspaces over the monitors")
        btn_quick.connect("clicked", self._on_quick_setup_clicked)
        header.pack_start(btn_quick)

        btn_add = Gtk.Button(icon_name="list-add-symbolic")
        btn_add.set_tooltip_text("Add workspace")
        btn_add.update_property([Gtk.AccessibleProperty.LABEL], ["Add workspace"])
        btn_add.connect("clicked", self._on_add_clicked)
        header.pack_end(btn_add)
        toolbar.add_top_bar(header)

        # Stack to switch between empty state and rules list
        self._stack = Gtk.Stack()
        self._stack.set_vexpand(True)
        self._stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)

        # Empty status page
        self._status_page = Adw.StatusPage()
        self._status_page.set_icon_name("view-grid-symbolic")
        self._status_page.set_title("No Workspace Rules")
        self._status_page.set_description(
            "Configure workspace assignments to monitors"
        )
        btn_setup = Gtk.Button(label="Quick Setup")
        btn_setup.add_css_class("suggested-action")
        btn_setup.add_css_class("pill")
        btn_setup.set_halign(Gtk.Align.CENTER)
        btn_setup.connect("clicked", self._on_quick_setup_clicked)
        self._status_page.set_child(btn_setup)
        self._stack.add_named(self._status_page, "empty")

        # Gruppi di regole, uno per monitor
        scroll = Gtk.ScrolledWindow(vexpand=True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._groups_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self._groups_box.add_css_class("ws-groups")
        scroll.set_child(self._groups_box)
        self._stack.add_named(scroll, "rules")

        toolbar.set_content(self._stack)
        self.set_child(toolbar)
        self._update_stack_visible()

    def _update_stack_visible(self) -> None:
        if self._rules:
            self._stack.set_visible_child_name("rules")
        else:
            self._stack.set_visible_child_name("empty")

    # -- Rules list -----------------------------------------------------------

    def set_rules(self, rules: list[WorkspaceRule]) -> None:
        """Populate the dialog with existing rules."""
        self._rules = [WorkspaceRule(**r.__dict__) for r in rules]  # copy
        self._rebuild_list()

    def get_rules(self) -> list[WorkspaceRule]:
        """Return current rules."""
        return list(self._rules)

    def _expanded_now(self) -> set[int]:
        """Indici delle regole con la riga espansa."""
        return {i for i, row in self._rows.items() if row.get_expanded()}

    def _rebuild_list(self, expanded: set[int] | None = None) -> None:
        expanded = expanded or set()
        self._building = True
        child = self._groups_box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._groups_box.remove(child)
            child = nxt
        self._rows = {}
        self._badges = {}

        for group in group_rules(self._rules, self._monitor_names):
            self._groups_box.append(self._group_header(group.key, len(group.rule_indices)))
            listbox = Gtk.ListBox()
            listbox.set_selection_mode(Gtk.SelectionMode.NONE)
            listbox.add_css_class("boxed-list")
            for index in group.rule_indices:
                row = self._create_rule_row(index, self._rules[index])
                row.set_expanded(index in expanded)
                self._rows[index] = row
                listbox.append(row)
            self._groups_box.append(listbox)

        self._building = False
        self._update_stack_visible()

    # -- Group header ---------------------------------------------------------

    def _group_title(self, key: str) -> tuple[str, str]:
        """Return (bold title, dim suffix) for a group key."""
        if not key:
            return "No monitor", ""
        if key in self._monitor_names:
            i = self._monitor_names.index(key)
            model = self._monitor_models[i] if i < len(self._monitor_models) else ""
            desc = self._monitor_descriptions[i] if i < len(self._monitor_descriptions) else ""
            title = model or desc
            if title and title != key:
                return title, f" · {key}"
            return key, ""
        return f"{key} (not connected)", ""

    def _group_header(self, key: str, count: int) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        box.add_css_class("ws-group-header")
        title, port = self._group_title(key)
        name = Gtk.Label(label=title, xalign=0)
        name.add_css_class("ws-group-title")
        box.append(name)
        if port:
            dim = Gtk.Label(label=port, xalign=0)
            dim.add_css_class("ws-group-port")
            box.append(dim)
        spacer = Gtk.Box(hexpand=True)
        box.append(spacer)
        noun = "workspace" if count == 1 else "workspaces"
        total = Gtk.Label(label=f"{count} {noun}")
        total.add_css_class("ws-group-count")
        box.append(total)
        return box

    # -- Monitor options ------------------------------------------------------

    def _monitor_full_options(self, rule: WorkspaceRule | None = None) -> list[str]:
        """Descrizioni complete; in coda il monitor non collegato della regola."""
        options = ["None"]
        for i, name in enumerate(self._monitor_names):
            desc = (
                self._monitor_descriptions[i]
                if i < len(self._monitor_descriptions)
                   and self._monitor_descriptions[i]
                else ""
            )
            options.append(f"{desc} ({name})" if desc else name)
        if rule is not None and rule.monitor and rule.monitor not in self._monitor_names:
            options.append(f"{rule.monitor} (not connected)")
        return options

    # -- Rule row -------------------------------------------------------------

    def _create_rule_row(self, index: int, rule: WorkspaceRule) -> Adw.ExpanderRow:
        expander = Adw.ExpanderRow()
        expander.set_title(self._ws_title(rule.workspace))

        # Badge con l'id del workspace
        badge = Gtk.Label(label=_badge_text(rule.workspace))
        badge.add_css_class("ws-badge")
        badge.set_valign(Gtk.Align.CENTER)
        expander.add_prefix(badge)
        self._badges[index] = badge

        # Pin (persistent) e stella (default): il primo suffisso sta più a destra
        btn_persistent = Gtk.ToggleButton()
        btn_persistent.add_css_class("flat")
        btn_persistent.add_css_class("ws-toggle")
        btn_persistent.add_css_class("ws-pin")
        btn_persistent.set_icon_name("view-pin-symbolic")
        btn_persistent.set_active(rule.persistent)
        btn_persistent.set_valign(Gtk.Align.CENTER)
        btn_persistent.set_tooltip_text("Persistent workspace")
        btn_persistent.update_property([Gtk.AccessibleProperty.LABEL], ["Persistent"])
        btn_persistent.connect("toggled", self._on_persistent_toggled, index)
        expander.add_suffix(btn_persistent)

        btn_default = Gtk.ToggleButton()
        btn_default.add_css_class("flat")
        btn_default.add_css_class("ws-toggle")
        btn_default.add_css_class("ws-star")
        btn_default.set_icon_name("starred-symbolic" if rule.default else "non-starred-symbolic")
        btn_default.set_active(rule.default)
        btn_default.set_valign(Gtk.Align.CENTER)
        btn_default.set_tooltip_text("Default workspace for this monitor")
        btn_default.update_property(
            [Gtk.AccessibleProperty.LABEL], ["Default workspace for this monitor"],
        )
        btn_default.connect("toggled", self._on_default_toggled, index)
        expander.add_suffix(btn_default)

        # -- Rows inside expander --
        combo = Adw.ComboRow(title="Monitor")
        combo.set_model(Gtk.StringList.new(self._monitor_full_options(rule)))
        if rule.monitor in self._monitor_names:
            combo.set_selected(self._monitor_names.index(rule.monitor) + 1)
        elif rule.monitor:
            combo.set_selected(len(self._monitor_names) + 1)
        else:
            combo.set_selected(0)
        combo.connect("notify::selected", self._on_monitor_changed, index)
        expander.add_row(combo)

        entry_ws = Adw.EntryRow(title="Name")
        entry_ws.set_text(rule.workspace)
        entry_ws.connect("changed", self._on_ws_changed, index, expander)
        expander.add_row(entry_ws)

        for title, field, hi in (
            ("Gaps in", "gapsin", 100),
            ("Gaps out", "gapsout", 100),
            ("Border size", "bordersize", 20),
        ):
            step = UnsetStepRow(title, hi)
            step.set_value(getattr(rule, field))
            step.connect("value-changed", self._on_step_changed, index, field)
            expander.add_row(step)

        more = Adw.ExpanderRow(
            title="More rules", subtitle="Rounding, decorations, on created empty",
        )
        more.add_css_class("ws-more")
        for title, field in (
            ("Rounding", "rounding"), ("Decorate", "decorate"), ("Border", "border"),
        ):
            tri = Adw.ComboRow(title=title)
            tri.set_model(Gtk.StringList.new(list(TRISTATE_LABELS)))
            tri.set_selected(tristate_to_index(getattr(rule, field)))
            tri.connect("notify::selected", self._on_tristate_changed, index, field)
            more.add_row(tri)

        entry_oce = Adw.EntryRow(title="On created empty")
        entry_oce.set_text(rule.on_created_empty)
        entry_oce.connect("changed", self._on_text_changed, index, "on_created_empty")
        more.add_row(entry_oce)
        expander.add_row(more)

        remove = Adw.ActionRow()
        btn_remove = Gtk.Button(label="Remove Workspace")
        btn_remove.add_css_class("flat")
        btn_remove.add_css_class("ws-remove")
        btn_remove.set_valign(Gtk.Align.CENTER)
        btn_remove.connect("clicked", self._on_delete_clicked, index)
        remove.set_title("")
        remove.add_suffix(btn_remove)
        remove.add_css_class("ws-remove-row")
        expander.add_row(remove)

        # Drag-and-drop reordering, solo dentro il gruppo
        drag = Gtk.DragSource()
        drag.set_actions(Gdk.DragAction.MOVE)
        drag.connect("prepare", self._on_drag_prepare, index)
        expander.add_controller(drag)

        drop = Gtk.DropTarget.new(GObject.TYPE_STRING, Gdk.DragAction.MOVE)
        drop.connect("drop", self._on_drop, index)
        expander.add_controller(drop)

        return expander

    # -- Quick Setup ----------------------------------------------------------

    def _on_quick_setup_clicked(self, btn: Gtk.Button) -> None:
        if self._rules:
            self._confirm_replace_then_setup()
        else:
            self._show_quick_setup_dialog()

    def _confirm_replace_then_setup(self) -> None:
        dialog = Adw.AlertDialog()
        dialog.set_heading("Replace existing rules?")
        dialog.set_body(
            "Quick Setup will remove all current workspace rules "
            "and generate new ones."
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("replace", "Replace")
        dialog.set_response_appearance(
            "replace", Adw.ResponseAppearance.DESTRUCTIVE
        )
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", self._on_confirm_replace_response)
        dialog.present(self)

    def _on_confirm_replace_response(
        self, dialog: Adw.AlertDialog, response: str
    ) -> None:
        if response == "replace":
            self._show_quick_setup_dialog()

    def _show_quick_setup_dialog(self) -> None:
        show_quick_setup(
            self, self._monitor_names, self._monitor_descriptions,
            self._monitor_enabled, self._generate_rules,
        )

    def _generate_rules(
        self, total: int, distribution: dict[str, int]
    ) -> None:
        rules: list[WorkspaceRule] = []
        ws_num = 1
        for monitor, count in distribution.items():
            for i in range(count):
                rule = WorkspaceRule(
                    workspace=str(ws_num),
                    monitor=monitor,
                    default=(i == 0),
                    persistent=(i == 0),
                )
                rules.append(rule)
                ws_num += 1
        self._rules = rules
        self._rebuild_list()
        self.emit("rules-changed")

    # -- Handlers -------------------------------------------------------------

    def _on_add_clicked(self, btn: Gtk.Button) -> None:
        self._rules.append(WorkspaceRule())
        self._rebuild_list(self._expanded_now() | {len(self._rules) - 1})
        self.emit("rules-changed")

    def _on_drag_prepare(self, source, x, y, index):
        self._drag_index = index
        return Gdk.ContentProvider.new_for_value(
            GObject.Value(GObject.TYPE_STRING, str(index))
        )

    def _on_drop(self, target, value, x, y, dest_index):
        src = self._drag_index
        if src < 0 or src == dest_index or src >= len(self._rules):
            return False
        moved = move_within_group(self._rules, src, dest_index, self._monitor_names)
        if moved is None:
            return False  # altro gruppo: il cambio di monitor passa dal combo
        self._rules = moved
        self._rebuild_list({dest_index})
        self.emit("rules-changed")
        return True

    def _on_delete_clicked(self, btn: Gtk.Button, index: int) -> None:
        if 0 <= index < len(self._rules):
            expanded = {i if i < index else i - 1 for i in self._expanded_now() if i != index}
            self._rules.pop(index)
            self._rebuild_list(expanded)
            self.emit("rules-changed")

    @staticmethod
    def _ws_title(ws: str) -> str:
        if not ws:
            return "New Rule"
        if ws.isdigit():
            return f"Workspace {ws}"
        return ws

    def _on_ws_changed(self, entry, index: int, expander=None) -> None:
        if self._building or index >= len(self._rules):
            return
        text = entry.get_text()
        self._rules[index].workspace = text
        if expander:
            expander.set_title(self._ws_title(text))
        badge = self._badges.get(index)
        if badge is not None:
            badge.set_label(_badge_text(text))
        self.emit("rules-changed")

    def _on_monitor_changed(self, combo: Adw.ComboRow, pspec, index: int) -> None:
        if self._building or index >= len(self._rules):
            return
        sel = combo.get_selected()
        options = [""] + self._monitor_names
        if sel >= len(options):
            return  # voce "non collegato": il monitor della regola non cambia
        self._rules = set_monitor(self._rules, index, options[sel])
        self.emit("rules-changed")
        # La riga passa al gruppo del nuovo monitor, restando espansa
        GLib.idle_add(self._regroup, self._expanded_now() | {index})

    def _regroup(self, expanded: set[int]) -> bool:
        self._rebuild_list(expanded)
        return False

    def _on_persistent_toggled(self, btn: Gtk.ToggleButton, index: int) -> None:
        if self._building or index >= len(self._rules):
            return
        self._rules[index].persistent = btn.get_active()
        self.emit("rules-changed")

    def _on_default_toggled(self, btn: Gtk.ToggleButton, index: int) -> None:
        if self._building or index >= len(self._rules):
            return
        active = btn.get_active()
        btn.set_icon_name("starred-symbolic" if active else "non-starred-symbolic")
        self._rules[index].default = active
        # Ensure only one default per monitor
        if active:
            monitor = self._rules[index].monitor
            if monitor:
                for i, r in enumerate(self._rules):
                    if i != index and r.monitor == monitor and r.default:
                        r.default = False
            GLib.idle_add(self._regroup, self._expanded_now())
        self.emit("rules-changed")

    def _on_step_changed(self, row: UnsetStepRow, value: int, index: int, field: str) -> None:
        if self._building or index >= len(self._rules):
            return
        setattr(self._rules[index], field, value)
        self.emit("rules-changed")

    def _on_tristate_changed(self, row: Adw.ComboRow, pspec, index: int, field: str) -> None:
        if self._building or index >= len(self._rules):
            return
        setattr(self._rules[index], field, tristate_from_index(row.get_selected()))
        self.emit("rules-changed")

    def _on_text_changed(self, row: Adw.EntryRow, index: int, field: str) -> None:
        if self._building or index >= len(self._rules):
            return
        setattr(self._rules[index], field, row.get_text())
        self.emit("rules-changed")
