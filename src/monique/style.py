"""CSS applicativo: un solo provider per display, installato una volta."""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk

_APP_CSS = """
.canvas-toolbar {
    background: rgba(0, 0, 0, 0.72);
    color: #ffffff;
    border-radius: 12px;
    padding: 5px;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.4);
}
.canvas-toolbar-button {
    min-width: 34px;
    min-height: 34px;
    padding: 0;
    border-radius: 6px;
    color: #ffffff;
}
.canvas-toolbar-button:hover {
    background: rgba(255, 255, 255, 0.1);
}
.canvas-toolbar-zoom {
    font-weight: 400;
    min-width: 56px;
    font-size: 13px;
}
.profile-title {
    font-weight: 700;
    font-size: 14px;
}
.unsaved-dot {
    min-width: 7px;
    min-height: 7px;
    border-radius: 4px;
    background: @warning_color;
}
.profile-popover > contents {
    padding: 6px;
    border-radius: 12px;
}
.profile-heading {
    font-size: 12px;
    font-weight: 700;
    opacity: 0.55;
    padding: 6px 10px 4px 10px;
}
.profile-row {
    font-weight: 400;
    min-height: 34px;
    padding: 0 10px;
    border-radius: 6px;
}
.profile-row-checked {
    background: alpha(currentColor, 0.08);
}
.profile-accel {
    font-size: 12px;
    opacity: 0.5;
}
.profile-delete {
    color: @destructive_color;
}
.profile-separator {
    margin: 6px 4px;
}
.apply-button {
    font-weight: 700;
    padding: 0 16px;
}
.unsaved-banner {
    min-height: 46px;
    padding: 0 10px 0 18px;
    background: @accent_bg_color;
    color: @accent_fg_color;
}
.unsaved-banner-title {
    font-weight: 700;
}
.unsaved-banner-button {
    min-height: 30px;
    padding: 0 14px;
    border-radius: 6px;
    border: none;
    box-shadow: none;
    background: rgba(255, 255, 255, 0.18);
    color: @accent_fg_color;
    font-size: 13px;
    font-weight: 700;
}
.unsaved-banner-button:hover {
    background: rgba(255, 255, 255, 0.28);
}
.panel-header {
    margin: 8px 16px 0 16px;
}
.panel-default-list {
    margin: 14px 16px 0 16px;
}
.monitor-picker {
    font-weight: 400;
    padding: 6px;
    border-radius: 12px;
}
.picker-tile {
    min-width: 52px;
    min-height: 52px;
    border-radius: 12px;
    background: alpha(@accent_bg_color, 0.25);
}
.picker-title {
    font-size: 18px;
    font-weight: 700;
}
.picker-subtitle {
    font-size: 12px;
    opacity: 0.65;
}
.picker-popover > contents {
    padding: 6px;
    border-radius: 12px;
}
.picker-row {
    font-weight: 400;
    min-height: 44px;
    padding: 4px 10px;
    border-radius: 8px;
}
.picker-row-checked {
    background: alpha(currentColor, 0.08);
}
.picker-chip {
    font-size: 11px;
    font-weight: 700;
    padding: 2px 7px;
    border-radius: 9px;
    background: alpha(currentColor, 0.12);
}
.panel-tabs {
    margin: 14px 16px 0 16px;
}
.linked-tabs {
    padding: 2px;
    border-radius: 8px;
    background: alpha(black, 0.18);
}
.linked-tab {
    min-height: 30px;
    padding: 0;
    border-radius: 6px;
    font-size: 13px;
    font-weight: 700;
}
.linked-tab:checked {
    background: alpha(@window_fg_color, 0.14);
}
.linked-tab-dimmed {
    opacity: 0.45;
}
.ws-groups {
    padding: 4px 28px 24px 28px;
}
.ws-group-header {
    margin: 20px 4px 8px 4px;
}
.ws-group-title {
    font-size: 14px;
    font-weight: 700;
}
.ws-group-port {
    font-size: 14px;
    opacity: 0.6;
}
.ws-group-count {
    font-size: 12px;
    opacity: 0.65;
}
.ws-badge {
    min-width: 26px;
    min-height: 26px;
    border-radius: 7px;
    background: alpha(currentColor, 0.1);
    font-size: 13px;
    font-weight: 700;
}
.ws-toggle {
    min-width: 34px;
    min-height: 34px;
    padding: 0;
    border-radius: 6px;
}
.ws-star {
    color: alpha(currentColor, 0.45);
}
.ws-star:checked {
    color: #f6d32d;
    background: none;
}
.ws-pin {
    color: alpha(currentColor, 0.45);
}
.ws-pin:checked {
    color: @accent_color;
    background: alpha(@accent_bg_color, 0.22);
}
.ws-remove {
    min-height: 30px;
    padding: 0 12px;
    color: @destructive_color;
    font-size: 13px;
    font-weight: 700;
}
.ws-more:not(:checked) image.expander-row-arrow {
    -gtk-icon-transform: rotate(0turn);
}
.step-value {
    opacity: 0.7;
}
.ws-quick {
    font-weight: 700;
}
.canvas-toolbar-separator {
    min-width: 1px;
    min-height: 20px;
    margin: 0 4px;
    background: rgba(255, 255, 255, 0.2);
}
"""

_installed_displays: set[int] = set()


def install_css(display: Gdk.Display | None = None) -> None:
    """Installa il provider CSS dell'app sul display (idempotente)."""
    display = display or Gdk.Display.get_default()
    if display is None or id(display) in _installed_displays:
        return
    provider = Gtk.CssProvider()
    provider.load_from_string(_APP_CSS)
    Gtk.StyleContext.add_provider_for_display(
        display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )
    _installed_displays.add(id(display))
