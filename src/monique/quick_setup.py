"""Dialog Quick Setup: distribuisce N workspace sui monitor."""

from __future__ import annotations

from typing import Callable

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Gdk, Adw, GObject

from .widgets import fix_spin_icons


def show_quick_setup(
    parent: Gtk.Widget,
    names: list[str],
    descriptions: list[str],
    enabled_flags: list[bool],
    on_generate: Callable[[int, dict[str, int]], None],
) -> None:
    """Mostra il dialog; alla conferma chiama on_generate(totale, {monitor: n})."""
    dialog = Adw.Dialog()
    dialog.set_title("Quick Setup")
    dialog.set_content_width(500)
    dialog.set_content_height(550)

    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

    header = Adw.HeaderBar()
    header.set_show_end_title_buttons(True)
    header.set_show_start_title_buttons(False)

    btn_generate = Gtk.Button(label="Generate")
    btn_generate.add_css_class("suggested-action")
    header.pack_end(btn_generate)
    outer.append(header)

    scroll = Gtk.ScrolledWindow(vexpand=True)
    page = Adw.PreferencesPage()

    # -- Total workspaces group --
    grp_total = Adw.PreferencesGroup(title="Workspaces")
    spin_total = Adw.SpinRow.new_with_range(1, 20, 1)
    spin_total.set_title("Number of workspaces")
    spin_total.set_value(10)
    grp_total.add(spin_total)
    fix_spin_icons(spin_total)
    page.add(grp_total)

    # -- Per-monitor distribution --
    # Sort: enabled first, disabled last
    monitor_order: list[int] = sorted(
        range(len(names)),
        key=lambda i: (not enabled_flags[i], i),
    )
    # Parallel lists: spin values preserved across rebuilds
    spin_values: list[int] = [0] * len(names)

    grp_dist = Adw.PreferencesGroup(
        title="Distribution",
        description="Drag to reorder monitor priority",
    )
    monitor_listbox = Gtk.ListBox()
    monitor_listbox.add_css_class("boxed-list")
    monitor_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
    grp_dist.add(monitor_listbox)

    summary_label = Gtk.Label(
        label="",
        halign=Gtk.Align.END,
        margin_top=8,
        margin_end=12,
        margin_bottom=4,
    )
    summary_label.add_css_class("dim-label")
    summary_label.add_css_class("caption")
    grp_dist.add(summary_label)

    page.add(grp_dist)

    scroll.set_child(page)
    outer.append(scroll)
    dialog.set_child(outer)

    # -- State helpers ---
    distributing = [False]
    qs_drag = [-1]  # mutable drag source rank
    spin_rows: list[Adw.SpinRow] = []

    def build_monitor_rows() -> None:
        """(Re)build the monitor ListBox from monitor_order."""
        # Save current values
        for i, spin in enumerate(spin_rows):
            spin_values[monitor_order[i]] = int(spin.get_value())

        spin_rows.clear()
        while True:
            row = monitor_listbox.get_row_at_index(0)
            if row is None:
                break
            monitor_listbox.remove(row)

        for rank, idx in enumerate(monitor_order):
            name = names[idx]
            enabled = enabled_flags[idx]
            spin = Adw.SpinRow.new_with_range(0, 20, 1)
            title = f"Workspaces for {name}"
            if not enabled:
                title += " (disabled)"
            spin.set_title(title)
            if idx < len(descriptions) and descriptions[idx]:
                spin.set_subtitle(descriptions[idx])
                spin.set_subtitle_lines(1)
                spin.set_title_lines(1)
            spin.set_margin_top(8)
            spin.set_margin_bottom(8)
            if not enabled:
                spin.set_sensitive(False)
            spin.set_value(spin_values[idx])
            spin.connect("notify::value", on_monitor_spin_changed)

            # DnD
            drag = Gtk.DragSource()
            drag.set_actions(Gdk.DragAction.MOVE)
            drag.connect("prepare", on_qs_drag_prepare, rank)
            spin.add_controller(drag)

            drop = Gtk.DropTarget.new(GObject.TYPE_STRING, Gdk.DragAction.MOVE)
            drop.connect("drop", on_qs_drop, rank)
            spin.add_controller(drop)

            monitor_listbox.append(spin)
            spin_rows.append(spin)
            fix_spin_icons(spin)

    def on_qs_drag_prepare(source, x, y, rank):
        qs_drag[0] = rank
        return Gdk.ContentProvider.new_for_value(
            GObject.Value(GObject.TYPE_STRING, str(rank))
        )

    def on_qs_drop(target, value, x, y, dest_rank):
        src = qs_drag[0]
        if src < 0 or src == dest_rank or src >= len(monitor_order):
            return False
        idx = monitor_order.pop(src)
        monitor_order.insert(dest_rank, idx)
        build_monitor_rows()
        update_summary()
        return True

    def distribute(total: int) -> None:
        distributing[0] = True
        enabled = [r for r, i in enumerate(monitor_order) if enabled_flags[i]]
        n = len(enabled)
        if n == 0:
            distributing[0] = False
            return
        base = total // n
        extra = total % n
        for pos, rank in enumerate(enabled):
            spin_rows[rank].set_value(base + (1 if pos < extra else 0))
        distributing[0] = False
        update_summary()

    def update_summary() -> None:
        assigned = sum(int(s.get_value()) for s in spin_rows)
        total = int(spin_total.get_value())
        summary_label.set_label(f"Assigned {assigned} / {total}")
        if assigned != total:
            summary_label.add_css_class("error")
        else:
            summary_label.remove_css_class("error")

    def on_total_changed(row: Adw.SpinRow, pspec) -> None:
        if not distributing[0]:
            distribute(int(row.get_value()))

    def on_monitor_spin_changed(row: Adw.SpinRow, pspec) -> None:
        if not distributing[0]:
            update_summary()

    spin_total.connect("notify::value", on_total_changed)

    # Build initial rows and distribute
    build_monitor_rows()
    distribute(int(spin_total.get_value()))

    def on_generate_clicked(btn: Gtk.Button) -> None:
        total = int(spin_total.get_value())
        # Use monitor_order for workspace assignment order
        distribution = {}
        for rank, idx in enumerate(monitor_order):
            distribution[names[idx]] = int(spin_rows[rank].get_value())
        dialog.force_close()
        on_generate(total, distribution)

    btn_generate.connect("clicked", on_generate_clicked)
    dialog.present(parent)

