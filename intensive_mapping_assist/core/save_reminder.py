# -*- coding: utf-8 -*-
"""Smart dirty-aware Project Save Reminder (Canvas Message Bar or Fun Pop-up Modal)."""

from __future__ import annotations

from enum import Enum
import logging
from typing import Any, Callable, Optional, Tuple

try:
    from qgis.PyQt import sip
    from qgis.PyQt.QtCore import QEvent, QObject, Qt, QTimer, pyqtSignal
    from qgis.PyQt.QtWidgets import QPushButton, QWidget
except ImportError:  # pragma: no cover
    from PyQt5 import sip  # type: ignore[no-redef]
    from PyQt5.QtCore import QEvent, QObject, Qt, QTimer, pyqtSignal  # type: ignore[no-redef]
    from PyQt5.QtWidgets import QPushButton, QWidget  # type: ignore[no-redef]

try:
    from qgis.core import Qgis, QgsProject

    _HAS_QGIS = True
except ImportError:  # pragma: no cover
    Qgis = None  # type: ignore[assignment]
    QgsProject = None  # type: ignore[assignment]
    _HAS_QGIS = False

from .break_timer import BreakTimerManager, format_mmss, resolve_avatar_spec_and_path

LOGGER = logging.getLogger("intensive_mapping_assist.save_reminder")


def _alive(obj: Any) -> bool:
    if obj is None:
        return False
    try:
        if isinstance(obj, sip.simplewrapper):
            return not sip.isdeleted(obj)
        return True
    except Exception:
        return False


class SaveReminderMode(str, Enum):
    CANVAS_MESSAGE = "canvas_message"
    POPUP = "popup"

    @classmethod
    def from_value(cls, raw: str) -> "SaveReminderMode":
        cleaned = str(raw or "").strip().lower()
        if "pop" in cleaned:
            return cls.POPUP
        return cls.CANVAS_MESSAGE


class SaveReminderManager(QObject):
    """Tracks unsaved edits and reminds users to save via Canvas Message Bar or Fun Pop-up."""

    tick_updated = pyqtSignal(int, int, bool)  # (remaining_sec, since_save_sec, is_dirty)
    reminder_triggered = pyqtSignal(str)       # mode value
    project_saved_detected = pyqtSignal()
    status_changed = pyqtSignal(str)

    def __init__(
        self,
        iface: Any = None,
        break_timer: Optional[BreakTimerManager] = None,
        *,
        interval_minutes: int = 15,
        snooze_minutes: int = 5,
        mode: SaveReminderMode | str = SaveReminderMode.CANVAS_MESSAGE,
        only_when_dirty: bool = True,
        enabled: bool = True,
        dirty_checker: Optional[Callable[[], bool]] = None,
        save_callback: Optional[Callable[[], Tuple[bool, str]]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._iface = iface
        self._break_timer = break_timer
        self._dirty_checker = dirty_checker
        self._save_callback = save_callback

        self._enabled: bool = bool(enabled)
        self._interval_seconds: int = max(1, min(120, int(interval_minutes))) * 60
        self._snooze_seconds: int = max(1, min(30, int(snooze_minutes))) * 60
        self._mode: SaveReminderMode = (
            mode if isinstance(mode, SaveReminderMode) else SaveReminderMode.from_value(mode)
        )
        self._only_when_dirty: bool = bool(only_when_dirty)

        self._remaining_seconds: int = self._interval_seconds
        self._seconds_since_last_save: int = 0
        self._reminders_count: int = 0
        self._modal_open: bool = False
        self._paused_by_minimize: bool = False
        self._is_paused: bool = False
        self._watched_window: Optional[QWidget] = None
        self._active_banner_item: Optional[Any] = None
        self._project_connected: bool = False
        self._avatar_rotation_idx: int = 0

        self._timer: Optional[QTimer] = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._on_tick)

        self._connect_project_signals()
        if self._enabled:
            self._timer.start()

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------
    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def interval_minutes(self) -> int:
        return self._interval_seconds // 60

    @property
    def snooze_minutes(self) -> int:
        return self._snooze_seconds // 60

    @property
    def mode(self) -> SaveReminderMode:
        return self._mode

    @property
    def only_when_dirty(self) -> bool:
        return self._only_when_dirty

    @property
    def remaining_seconds(self) -> int:
        return self._remaining_seconds

    @property
    def seconds_since_last_save(self) -> int:
        return self._seconds_since_last_save

    @property
    def reminders_count(self) -> int:
        return self._reminders_count

    # ------------------------------------------------------------------
    # Project Signals & Dirty Detection
    # ------------------------------------------------------------------
    def _connect_project_signals(self) -> None:
        if not _HAS_QGIS or QgsProject is None:
            return
        try:
            proj = QgsProject.instance()
            proj.projectSaved.connect(self._on_project_saved)
            self._project_connected = True
        except Exception:
            self._project_connected = False

    def is_project_dirty(self) -> bool:
        if self._dirty_checker is not None:
            try:
                return bool(self._dirty_checker())
            except Exception:
                return False
        if _HAS_QGIS and QgsProject is not None:
            try:
                return bool(QgsProject.instance().isDirty())
            except Exception:
                return False
        return False

    def _on_project_saved(self) -> None:
        self._seconds_since_last_save = 0
        self._remaining_seconds = self._interval_seconds
        self._dismiss_active_banner()
        self.project_saved_detected.emit()
        self._emit_tick()

    def trigger_save_project(self) -> Tuple[bool, str]:
        """Trigger saving the active QGIS project and reset the reminder timer on success."""
        if self._save_callback is not None:
            ok, msg = self._save_callback()
            if ok:
                self._on_project_saved()
            self.status_changed.emit(msg)
            return ok, msg

        if self._iface is not None and hasattr(self._iface, "actionSaveProject"):
            try:
                act = self._iface.actionSaveProject()
                if act is not None:
                    act.trigger()
                    # Check if project is now clean (user may have canceled Save As dialog)
                    if not self.is_project_dirty():
                        self._on_project_saved()
                        msg = "Project saved."
                        self.status_changed.emit(msg)
                        return True, msg
                    msg = "Save action opened."
                    self.status_changed.emit(msg)
                    return True, msg
            except Exception as exc:
                LOGGER.debug("actionSaveProject failed: %s", exc)

        if _HAS_QGIS and QgsProject is not None:
            try:
                proj = QgsProject.instance()
                if proj.fileName():
                    ok = bool(proj.write())
                    if ok:
                        self._on_project_saved()
                        msg = "Project saved."
                        self.status_changed.emit(msg)
                        return True, msg
                msg = "No project file yet. Use Ctrl+S to choose a save location."
                self.status_changed.emit(msg)
                return False, msg
            except Exception as exc:
                msg = f"Failed to save project: {exc}"
                self.status_changed.emit(msg)
                return False, msg

        return False, "Save action unavailable."

    # ------------------------------------------------------------------
    # Settings & Controls
    # ------------------------------------------------------------------
    def apply_settings(self, settings: object) -> None:
        self.set_enabled(bool(getattr(settings, "save_reminder_enabled", True)))
        self.set_interval_minutes(int(getattr(settings, "save_reminder_interval_minutes", 15)))
        self._snooze_seconds = (
            max(1, min(30, int(getattr(settings, "save_reminder_snooze_minutes", 5)))) * 60
        )
        self._mode = SaveReminderMode.from_value(
            str(getattr(settings, "save_reminder_mode", "canvas_message"))
        )
        self._only_when_dirty = bool(getattr(settings, "save_reminder_only_when_dirty", True))

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        if not _alive(self._timer):
            return
        if self._enabled and not self._is_paused:
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()
            self._dismiss_active_banner()
        self._emit_tick()

    def set_interval_minutes(self, minutes: int) -> int:
        clamped = max(1, min(120, int(minutes)))
        self._interval_seconds = clamped * 60
        self._remaining_seconds = min(self._remaining_seconds, self._interval_seconds)
        self._emit_tick()
        return clamped

    def set_mode(self, mode: SaveReminderMode | str) -> SaveReminderMode:
        self._mode = mode if isinstance(mode, SaveReminderMode) else SaveReminderMode.from_value(mode)
        return self._mode

    def snooze(self, minutes: Optional[int] = None) -> None:
        self._dismiss_active_banner()
        self._remaining_seconds = (
            self._snooze_seconds if minutes is None else max(60, int(minutes) * 60)
        )
        self._emit_tick()
        self.status_changed.emit(f"Save reminder snoozed ({self._remaining_seconds // 60} min).")

    def reset_countdown(self) -> None:
        self._dismiss_active_banner()
        self._remaining_seconds = self._interval_seconds
        self._emit_tick()

    def advance_seconds(self, seconds: int) -> None:
        if not self._enabled:
            return
        delta = max(0, int(seconds))
        if delta == 0:
            return
        self._seconds_since_last_save += delta
        self._remaining_seconds = max(0, self._remaining_seconds - delta)
        self._emit_tick()
        if self._remaining_seconds == 0:
            self._handle_due(force=False)

    # ------------------------------------------------------------------
    # MainWindow Auto-Pause on Minimize
    # ------------------------------------------------------------------
    def attach_main_window(self, main_window: Optional[QWidget]) -> None:
        if main_window is self._watched_window:
            return
        self.detach_main_window()
        if _alive(main_window):
            try:
                main_window.installEventFilter(self)
                self._watched_window = main_window
            except Exception:
                pass

    def detach_main_window(self) -> None:
        win = self._watched_window
        self._watched_window = None
        self._paused_by_minimize = False
        if _alive(win):
            try:
                win.removeEventFilter(self)
            except Exception:
                pass

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if watched is not self._watched_window or not _alive(watched):
            return False
        if event.type() == QEvent.WindowStateChange:
            try:
                minimized = bool(watched.windowState() & Qt.WindowMinimized)
            except Exception:
                minimized = False
            if minimized:
                self._is_paused = True
                self._paused_by_minimize = True
            elif self._paused_by_minimize:
                self._paused_by_minimize = False
                self._is_paused = False
        return False

    # ------------------------------------------------------------------
    # Tick & Reminder Dispatch (Canvas Message Bar vs Fun Pop-up)
    # ------------------------------------------------------------------
    def _on_tick(self) -> None:
        if not self._enabled or self._is_paused or self._modal_open:
            return
        if self.is_project_dirty():
            self._seconds_since_last_save += 1
        if self._remaining_seconds > 0:
            self._remaining_seconds -= 1
        self._emit_tick()
        if self._remaining_seconds == 0:
            self._handle_due(force=False)

    def _emit_tick(self) -> None:
        self.tick_updated.emit(
            self._remaining_seconds,
            self._seconds_since_last_save,
            self.is_project_dirty(),
        )

    def _handle_due(self, *, force: bool = False, parent: Optional[QWidget] = None) -> str:
        if not force and self._only_when_dirty and not self.is_project_dirty():
            # Skip silently when project has zero unsaved changes
            self._remaining_seconds = self._interval_seconds
            self._emit_tick()
            return "skipped_clean"
        return self.show_reminder_now(force=True, parent=parent)

    def _dismiss_active_banner(self) -> None:
        item = self._active_banner_item
        self._active_banner_item = None
        if item is None or self._iface is None or not hasattr(self._iface, "messageBar"):
            return
        try:
            bar = self._iface.messageBar()
            if bar is not None and hasattr(bar, "popWidget"):
                bar.popWidget(item)
        except Exception:
            pass

    def _show_canvas_message(self) -> str:
        self._dismiss_active_banner()
        mins_unsaved = max(1, self._seconds_since_last_save // 60)
        msg_text = (
            f"Unsaved edits detected ({mins_unsaved} min since last save). "
            "Save your QGIS project to protect your mapping progress."
            if self.is_project_dirty()
            else f"Periodic save check ({self.interval_minutes} min interval): "
            "consider saving your QGIS project."
        )
        bar = self._iface.messageBar() if (self._iface is not None and hasattr(self._iface, "messageBar")) else None
        if bar is None:
            self.status_changed.emit(msg_text)
            self._remaining_seconds = self._interval_seconds
            return "canvas_message"

        try:
            level = Qgis.Warning if (Qgis is not None and hasattr(Qgis, "Warning")) else 1
            widget = bar.createMessage("Intensive Mapping Assist: Save Reminder", msg_text)
            btn_save = QPushButton("Save Now", widget)
            btn_save.setObjectName("ImaBannerSaveNowButton")
            btn_save.clicked.connect(self._on_banner_save_clicked)
            btn_snooze = QPushButton(f"Snooze {self.snooze_minutes}m", widget)
            btn_snooze.setObjectName("ImaBannerSnoozeButton")
            btn_snooze.clicked.connect(self._on_banner_snooze_clicked)
            widget.layout().addWidget(btn_save)
            widget.layout().addWidget(btn_snooze)
            self._active_banner_item = bar.pushWidget(widget, level, 0)
        except Exception as exc:
            LOGGER.debug("MessageBar push fallback: %s", exc)
            self.status_changed.emit(msg_text)

        self._remaining_seconds = self._interval_seconds
        self._emit_tick()
        return "canvas_message"

    def _on_banner_save_clicked(self) -> None:
        self._dismiss_active_banner()
        self.trigger_save_project()

    def _on_banner_snooze_clicked(self) -> None:
        self.snooze()

    def create_save_dialog(self, parent: Optional[QWidget] = None) -> Any:
        from ..ui.save_reminder_dialog import SaveReminderDialog

        if self._break_timer is not None:
            spec, img_path, is_custom = self._break_timer.next_avatar()
        else:
            spec, img_path, is_custom = resolve_avatar_spec_and_path(
                "rotate", rotation_index=self._avatar_rotation_idx
            )
            self._avatar_rotation_idx += 1

        return SaveReminderDialog(
            avatar_spec=spec,
            image_path=img_path,
            is_custom_image=is_custom,
            interval_minutes=self.interval_minutes,
            snooze_minutes=self.snooze_minutes,
            elapsed_since_save=format_mmss(self._seconds_since_last_save),
            is_dirty=self.is_project_dirty(),
            quip_index=self._reminders_count,
            parent=parent,
        )

    def _show_popup_modal(self, parent: Optional[QWidget] = None) -> str:
        self._modal_open = True
        dlg = None
        try:
            dlg = self.create_save_dialog(parent=parent)
            choice = dlg.exec_choice()
        finally:
            self._modal_open = False
            if _alive(dlg):
                dlg.deleteLater()
        if choice == "save":
            self.trigger_save_project()
            self._remaining_seconds = self._interval_seconds
        elif choice == "snooze":
            self.snooze()
        else:
            self._remaining_seconds = self._interval_seconds
        self._emit_tick()
        return choice

    def show_reminder_now(self, *, force: bool = True, parent: Optional[QWidget] = None) -> str:
        if not force and self._only_when_dirty and not self.is_project_dirty():
            return "skipped_clean"
        self._reminders_count += 1
        self.reminder_triggered.emit(self._mode.value)
        if self._mode == SaveReminderMode.POPUP:
            return self._show_popup_modal(parent=parent)
        return self._show_canvas_message()

    def teardown(self) -> None:
        self._dismiss_active_banner()
        self.detach_main_window()
        if self._project_connected and _HAS_QGIS and QgsProject is not None:
            try:
                QgsProject.instance().projectSaved.disconnect(self._on_project_saved)
            except (TypeError, RuntimeError):
                pass
            self._project_connected = False
        if _alive(self._timer):
            self._timer.stop()
            try:
                self._timer.timeout.disconnect(self._on_tick)
            except (TypeError, RuntimeError):
                pass
            self._timer.deleteLater()
        self._timer = None
