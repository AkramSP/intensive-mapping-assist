# -*- coding: utf-8 -*-
"""Main QGIS plugin lifecycle coordinator for Intensive Mapping Assist."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Optional, Tuple

try:
    from qgis.PyQt import sip
    from qgis.PyQt.QtCore import Qt, QTimer
    from qgis.PyQt.QtGui import QIcon
    from qgis.PyQt.QtWidgets import QAction
except ImportError:  # pragma: no cover
    from PyQt5 import sip  # type: ignore[no-redef]
    from PyQt5.QtCore import Qt, QTimer  # type: ignore[no-redef]
    from PyQt5.QtGui import QIcon  # type: ignore[no-redef]
    from PyQt5.QtWidgets import QAction  # type: ignore[no-redef]

from .core.break_timer import BreakTimerManager
from .core.crosshair_overlay import CrosshairOverlayManager
from .core.icon_factory import format_tooltip, get_icon
from .core.live_scale_bar import LiveScaleBarManager
from .core.save_reminder import SaveReminderManager
from .core.settings_manager import SettingsManager
from .core.viewport_manager import ViewportManager
from .ui.main_dock import IntensiveMappingAssistDock

LOGGER = logging.getLogger("intensive_mapping_assist.main")


def _alive(obj: Any) -> bool:
    if obj is None:
        return False
    try:
        if isinstance(obj, sip.simplewrapper):
            return not sip.isdeleted(obj)
        return True
    except Exception:
        return False


def _load_plugin_icon() -> QIcon:
    icon_path = Path(__file__).resolve().parent / "icon.png"
    if icon_path.is_file():
        icon = QIcon(str(icon_path))
        if not icon.isNull():
            return icon
    return get_icon("crosshair", size=24)


class IntensiveMappingAssistPlugin:
    """QGIS plugin coordinator managing map overlays, viewport controls, and ergonomic timers."""

    MENU_NAME: str = "&Intensive Mapping Assist"
    ACTION_NAME: str = "Intensive Mapping Assist"
    POLL_INTERVAL_MS: int = 1500

    def __init__(self, iface: Any) -> None:
        self.iface = iface
        self.settings_manager: Optional[SettingsManager] = None
        self.viewport_manager: Optional[ViewportManager] = None
        self.crosshair_manager: Optional[CrosshairOverlayManager] = None
        self.scale_bar_manager: Optional[LiveScaleBarManager] = None
        self.break_timer: Optional[BreakTimerManager] = None
        self.save_reminder: Optional[SaveReminderManager] = None
        self.dock: Optional[IntensiveMappingAssistDock] = None

        self._action: Optional[QAction] = None
        self._poll_timer: Optional[QTimer] = None
        self._last_canvas_ids: Tuple[int, ...] = ()
        self._last_dock_ids: Tuple[int, ...] = ()

    def initGui(self) -> None:  # noqa: N802
        main_window = (
            self.iface.mainWindow()
            if self.iface is not None and hasattr(self.iface, "mainWindow")
            else None
        )

        self.settings_manager = SettingsManager()
        cfg = self.settings_manager.settings

        self.viewport_manager = ViewportManager(self.iface)
        self.crosshair_manager = CrosshairOverlayManager()
        self.scale_bar_manager = LiveScaleBarManager()
        self.break_timer = BreakTimerManager(
            interval_minutes=cfg.break_interval_minutes,
            snooze_minutes=cfg.break_snooze_minutes,
            avatar_theme=cfg.avatar_theme,
            custom_avatar_path=cfg.custom_avatar_path,
        )
        self.break_timer.attach_main_window(main_window)

        self.save_reminder = SaveReminderManager(
            iface=self.iface,
            break_timer=self.break_timer,
            interval_minutes=cfg.save_reminder_interval_minutes,
            snooze_minutes=cfg.save_reminder_snooze_minutes,
            mode=cfg.save_reminder_mode,
            only_when_dirty=cfg.save_reminder_only_when_dirty,
            enabled=cfg.save_reminder_enabled,
        )
        self.save_reminder.attach_main_window(main_window)

        self.dock = IntensiveMappingAssistDock(
            settings_manager=self.settings_manager,
            viewport_manager=self.viewport_manager,
            crosshair_manager=self.crosshair_manager,
            scale_bar_manager=self.scale_bar_manager,
            break_timer=self.break_timer,
            save_reminder=self.save_reminder,
            parent=main_window,
        )
        self.dock.refresh_requested.connect(lambda: self._sync_views(force=True))
        self.dock.visibilityChanged.connect(self._on_dock_visibility_changed)

        saved_area = Qt.DockWidgetArea(self.settings_manager.load_dock_area())
        if self.iface is not None and hasattr(self.iface, "addDockWidget"):
            self.iface.addDockWidget(saved_area, self.dock)
        self.settings_manager.restore_dock_state(self.dock, main_window)

        self._action = QAction(_load_plugin_icon(), self.ACTION_NAME, main_window)
        self._action.setCheckable(True)
        self._action.setChecked(self.dock.isVisible())
        self._action.setToolTip(
            format_tooltip(self.ACTION_NAME, "Toggle the Intensive Mapping Assist panel.")
        )
        self._action.triggered.connect(self._on_toggle_dock)

        if self.iface is not None:
            if hasattr(self.iface, "addToolBarIcon"):
                self.iface.addToolBarIcon(self._action)
            if hasattr(self.iface, "addPluginToMenu"):
                self.iface.addPluginToMenu(self.MENU_NAME, self._action)

        self._poll_timer = QTimer(main_window)
        self._poll_timer.setInterval(self.POLL_INTERVAL_MS)
        self._poll_timer.timeout.connect(lambda: self._sync_views(force=False))
        self._poll_timer.start()

        self._sync_views(force=True)

    def _on_toggle_dock(self, checked: bool) -> None:
        if not _alive(self.dock):
            return
        if checked:
            self.dock.show()
            self.dock.raise_()
        else:
            self.dock.hide()

    def _on_dock_visibility_changed(self, visible: bool) -> None:
        if not _alive(self._action):
            return
        self._action.blockSignals(True)
        self._action.setChecked(bool(visible))
        self._action.blockSignals(False)

    def _sync_views(self, force: bool = False) -> None:
        if self.viewport_manager is None:
            return
        canvases = self.viewport_manager.discover_canvases()
        docks = self.viewport_manager.discover_map_view_docks()
        canvas_ids = tuple(id(c) for c in canvases)
        dock_ids = tuple(id(d) for d in docks)

        if force or canvas_ids != self._last_canvas_ids:
            self._last_canvas_ids = canvas_ids
            primary = self.viewport_manager.get_main_canvas()
            if self.crosshair_manager is not None:
                self.crosshair_manager.sync_canvases(canvases)
            if self.scale_bar_manager is not None:
                self.scale_bar_manager.sync_canvases(canvases, primary_canvas=primary)
            if _alive(self.dock):
                self.dock.update_canvas_count(len(canvases))

        if force or dock_ids != self._last_dock_ids:
            self._last_dock_ids = dock_ids
            self.viewport_manager.refresh_hooks()
            if self.viewport_manager.split_locked:
                self.viewport_manager.apply_50_50_split()
            elif self.viewport_manager.headers_hidden:
                self.viewport_manager._apply_header_visibility()
            if _alive(self.dock):
                self.dock.install_hotkey_filters()

    def unload(self) -> None:
        if _alive(self._poll_timer):
            self._poll_timer.stop()
            self._poll_timer.deleteLater()
        self._poll_timer = None

        main_window = (
            self.iface.mainWindow()
            if self.iface is not None and hasattr(self.iface, "mainWindow")
            else None
        )
        if self.settings_manager is not None and _alive(self.dock):
            self.settings_manager.save_dock_state(self.dock, main_window)

        if self.crosshair_manager is not None:
            self.crosshair_manager.detach_all()
            self.crosshair_manager = None

        if self.scale_bar_manager is not None:
            self.scale_bar_manager.detach_all()
            self.scale_bar_manager = None

        if self.viewport_manager is not None:
            self.viewport_manager.teardown()
            self.viewport_manager = None

        if _alive(self.dock):
            self.dock.teardown()
            if self.iface is not None and hasattr(self.iface, "removeDockWidget"):
                try:
                    self.iface.removeDockWidget(self.dock)
                except Exception:
                    pass
            self.dock.hide()
            self.dock.deleteLater()
        self.dock = None

        if _alive(self._action):
            if self.iface is not None:
                if hasattr(self.iface, "removeToolBarIcon"):
                    try:
                        self.iface.removeToolBarIcon(self._action)
                    except Exception:
                        pass
                if hasattr(self.iface, "removePluginMenu"):
                    try:
                        self.iface.removePluginMenu(self.MENU_NAME, self._action)
                    except Exception:
                        pass
            self._action.deleteLater()
        self._action = None

        if self.save_reminder is not None:
            self.save_reminder.teardown()
            self.save_reminder = None

        if self.break_timer is not None:
            self.break_timer.teardown()
            self.break_timer = None

        self.settings_manager = None
        self._last_canvas_ids = ()
        self._last_dock_ids = ()
