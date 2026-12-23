# -*- coding: utf-8 -*-
"""General-purpose multi-view manager: 50/50 split lock, hide headers, and scale lock."""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

try:
    from qgis.PyQt import sip
    from qgis.PyQt.QtCore import QEvent, QObject, Qt, QTimer, pyqtSignal
    from qgis.PyQt.QtWidgets import QDockWidget, QMainWindow, QToolBar, QWidget
except ImportError:  # pragma: no cover
    from PyQt5 import sip  # type: ignore[no-redef]
    from PyQt5.QtCore import QEvent, QObject, Qt, QTimer, pyqtSignal  # type: ignore[no-redef]
    from PyQt5.QtWidgets import QDockWidget, QMainWindow, QToolBar, QWidget  # type: ignore[no-redef]

try:
    from qgis.gui import QgsMapCanvas

    _HAS_QGIS_GUI = True
except ImportError:  # pragma: no cover
    QgsMapCanvas = Any  # type: ignore[misc, assignment]
    _HAS_QGIS_GUI = False

LOGGER = logging.getLogger("intensive_mapping_assist.viewport_manager")

_SCALE_NUM_RE = re.compile(r"^(?:1\s*:\s*)?(\d+(?:[.,]\d+)?)$")


def _alive(obj: Any) -> bool:
    if obj is None:
        return False
    try:
        if isinstance(obj, sip.simplewrapper):
            return not sip.isdeleted(obj)
        return True
    except Exception:
        return False


def parse_scale_text(raw: str) -> Optional[float]:
    """Parse flexible scale input like ``'1:10,000'``, ``'10000'``, or ``'25 000'``."""
    text = str(raw or "").strip()
    if not text:
        return None
    # Strip spaces and thousand separators intelligently
    cleaned = text.replace(" ", "").replace("\u00a0", "")
    if cleaned.lower().startswith("1:"):
        cleaned = cleaned[2:]
    # Remove commas used as thousands separators
    cleaned = cleaned.replace(",", "")
    if not cleaned:
        return None
    try:
        val = float(cleaned)
    except ValueError:
        m = _SCALE_NUM_RE.fullmatch(cleaned)
        if not m:
            return None
        val = float(m.group(1))
    if val <= 0.0 or val > 1_000_000_000.0:
        return None
    return val


def format_scale_text(scale: float) -> str:
    """Format a scale denominator cleanly as ``'1:10,000'``."""
    if scale <= 0.0:
        return "1:10,000"
    if abs(scale - round(scale)) < 0.05:
        return f"1:{int(round(scale)):,}"
    return f"1:{scale:,.1f}"


class ViewportManager(QObject):
    """Discovers QGIS map canvases/docks and provides 50/50 split, header hide, and scale lock."""

    split_lock_changed = pyqtSignal(bool)
    headers_hidden_changed = pyqtSignal(bool)
    scale_lock_changed = pyqtSignal(bool, float)
    status_changed = pyqtSignal(str)

    DEBOUNCE_MS: int = 80
    TOLERANCE_PX: int = 2

    def __init__(self, iface: Any = None, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._iface = iface
        self._split_locked: bool = False
        self._headers_hidden: bool = False
        self._hide_native_toolbar: bool = True
        self._scale_locked: bool = False
        self._locked_scale: float = 10000.0

        self._applying_layout: bool = False
        self._enforcing_scale: bool = False
        self._filtered_main_window: Optional[QMainWindow] = None
        self._hooked_docks: List[QDockWidget] = []
        self._hooked_canvases: List[Any] = []

        # Saved original state per dock so restoration is always exact & reversible
        self._hidden_header_state: Dict[
            int, Tuple[QDockWidget, QWidget, Tuple[int, int, int, int]]
        ] = {}
        self._hidden_toolbar_state: Dict[int, Tuple[QToolBar, bool]] = {}

        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.setInterval(self.DEBOUNCE_MS)
        self._debounce_timer.timeout.connect(self._on_debounced_layout_apply)

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------
    @property
    def split_locked(self) -> bool:
        return self._split_locked

    @property
    def headers_hidden(self) -> bool:
        return self._headers_hidden

    @property
    def hide_native_toolbar(self) -> bool:
        return self._hide_native_toolbar

    @property
    def scale_locked(self) -> bool:
        return self._scale_locked

    @property
    def locked_scale(self) -> float:
        return self._locked_scale

    # ------------------------------------------------------------------
    # Discovery (General QGIS: main canvas + New Map View + plugin map docks)
    # ------------------------------------------------------------------
    def get_main_window(self) -> Optional[QMainWindow]:
        if self._iface is None or not hasattr(self._iface, "mainWindow"):
            return None
        try:
            mw = self._iface.mainWindow()
        except Exception:
            return None
        return mw if _alive(mw) else None

    def get_main_canvas(self) -> Optional[Any]:
        if self._iface is None or not hasattr(self._iface, "mapCanvas"):
            return None
        try:
            c = self._iface.mapCanvas()
        except Exception:
            return None
        return c if _alive(c) else None

    def discover_canvases(self) -> List[Any]:
        """Return unique alive canvases with the primary canvas first."""
        found: List[Any] = []
        seen: set[int] = set()

        def _add(cand: Any) -> None:
            if not _alive(cand):
                return
            cid = id(cand)
            if cid in seen:
                return
            seen.add(cid)
            found.append(cand)

        _add(self.get_main_canvas())

        if self._iface is not None and hasattr(self._iface, "mapCanvases"):
            try:
                for c in self._iface.mapCanvases() or []:
                    _add(c)
            except Exception:
                pass

        mw = self.get_main_window()
        if mw is not None and _HAS_QGIS_GUI and isinstance(QgsMapCanvas, type):
            try:
                for c in mw.findChildren(QgsMapCanvas):
                    _add(c)
            except Exception:
                pass
        return found

    def discover_map_view_docks(self) -> List[QDockWidget]:
        """Return all ``QDockWidget`` instances hosting a secondary map canvas."""
        mw = self.get_main_window()
        if mw is None:
            return []
        main_canvas = self.get_main_canvas()
        docks: List[QDockWidget] = []
        seen_ids: set[int] = set()

        try:
            for dock in mw.findChildren(QDockWidget):
                if not _alive(dock) or id(dock) in seen_ids:
                    continue
                if dock.objectName() == "IntensiveMappingAssistDock":
                    continue
                has_canvas = False
                if _HAS_QGIS_GUI and isinstance(QgsMapCanvas, type):
                    for c in dock.findChildren(QgsMapCanvas):
                        if _alive(c) and c is not main_canvas:
                            has_canvas = True
                            break
                if not has_canvas:
                    inner = dock.widget()
                    if (
                        _alive(inner)
                        and inner is not main_canvas
                        and hasattr(inner, "zoomScale")
                        and hasattr(inner, "mapSettings")
                    ):
                        has_canvas = True
                if has_canvas:
                    seen_ids.add(id(dock))
                    docks.append(dock)
        except Exception:
            pass
        return docks

    def _canvas_inside_dock(self, dock: QDockWidget) -> Optional[Any]:
        if not _alive(dock):
            return None
        main_canvas = self.get_main_canvas()
        if _HAS_QGIS_GUI and isinstance(QgsMapCanvas, type):
            try:
                for c in dock.findChildren(QgsMapCanvas):
                    if _alive(c) and c is not main_canvas:
                        return c
            except Exception:
                pass
        inner = dock.widget()
        if _alive(inner) and hasattr(inner, "width"):
            return inner
        return None

    # ------------------------------------------------------------------
    # Header & Native Toolbar Hiding (Any Map View Dock)
    # ------------------------------------------------------------------
    def _hide_dock_header(self, dock: QDockWidget) -> None:
        if not _alive(dock) or dock.isFloating():
            return
        dock_key = id(dock)
        if dock_key in self._hidden_header_state:
            _d, zero_bar, _margins = self._hidden_header_state[dock_key]
            if _alive(zero_bar) and dock.titleBarWidget() is zero_bar:
                dock.setContentsMargins(0, 0, 0, 0)
        else:
            try:
                m = dock.getContentsMargins()
                saved_margins = (int(m[0]), int(m[1]), int(m[2]), int(m[3]))
            except Exception:
                saved_margins = (0, 0, 0, 0)
            zero_bar = QWidget(dock)
            zero_bar.setObjectName("ImaZeroHeightTitleBar")
            zero_bar.setFixedHeight(0)
            self._hidden_header_state[dock_key] = (dock, zero_bar, saved_margins)
            prev = self._applying_layout
            self._applying_layout = True
            try:
                dock.setTitleBarWidget(zero_bar)
                dock.setContentsMargins(0, 0, 0, 0)
            finally:
                self._applying_layout = prev

        # Optionally hide internal QToolBar on native QGIS QgsMapCanvasDockWidget
        if self._hide_native_toolbar:
            try:
                for tb in dock.findChildren(QToolBar):
                    if not _alive(tb):
                        continue
                    tb_key = id(tb)
                    if tb_key not in self._hidden_toolbar_state:
                        self._hidden_toolbar_state[tb_key] = (tb, bool(not tb.isHidden()))
                    if not tb.isHidden():
                        tb.hide()
            except Exception:
                pass

    def _restore_dock_header(self, dock_key: Optional[int] = None) -> None:
        keys = [dock_key] if dock_key is not None else list(self._hidden_header_state.keys())
        for key in keys:
            entry = self._hidden_header_state.pop(key, None)
            if entry is None:
                continue
            dock, zero_bar, saved_margins = entry
            if _alive(dock):
                prev = self._applying_layout
                self._applying_layout = True
                try:
                    dock.setTitleBarWidget(None)
                except Exception:
                    pass
                try:
                    dock.setContentsMargins(*saved_margins)
                except Exception:
                    pass
                self._applying_layout = prev
            if _alive(zero_bar):
                try:
                    zero_bar.deleteLater()
                except Exception:
                    pass

        if dock_key is None:
            for tb_key in list(self._hidden_toolbar_state.keys()):
                tb, was_visible = self._hidden_toolbar_state.pop(tb_key)
                if _alive(tb) and was_visible:
                    try:
                        tb.show()
                    except Exception:
                        pass

    def _restore_dock_toolbars(self, dock: QDockWidget) -> None:
        if not _alive(dock):
            return
        try:
            dock_tbs = set(id(tb) for tb in dock.findChildren(QToolBar) if _alive(tb))
        except Exception:
            return
        for tb_key in list(self._hidden_toolbar_state.keys()):
            if tb_key in dock_tbs:
                tb, was_visible = self._hidden_toolbar_state.pop(tb_key)
                if _alive(tb) and was_visible:
                    try:
                        tb.show()
                    except Exception:
                        pass

    def set_headers_hidden(self, hidden: bool) -> None:
        desired = bool(hidden)
        changed = desired != self._headers_hidden
        self._headers_hidden = desired
        self.refresh_hooks()
        if self._headers_hidden:
            self._apply_header_visibility()
            self.status_changed.emit("Map view headers hidden.")
        else:
            if not self._split_locked:
                self._restore_dock_header()
                self.status_changed.emit("Map view headers restored.")
            else:
                self.status_changed.emit("Header kept hidden while 50/50 split lock is active.")
        if changed:
            self.headers_hidden_changed.emit(self._headers_hidden)

    def set_hide_native_toolbar(self, hide_toolbar: bool) -> None:
        self._hide_native_toolbar = bool(hide_toolbar)
        if not self._hide_native_toolbar:
            for tb_key in list(self._hidden_toolbar_state.keys()):
                tb, was_visible = self._hidden_toolbar_state.pop(tb_key)
                if _alive(tb) and was_visible:
                    try:
                        tb.show()
                    except Exception:
                        pass
        elif self._headers_hidden or self._split_locked:
            self._apply_header_visibility()

    def _apply_header_visibility(self) -> None:
        docks = self.discover_map_view_docks()
        for dock in docks:
            if dock.isFloating() or not dock.isVisible():
                self._restore_dock_header(id(dock))
                self._restore_dock_toolbars(dock)
                continue
            self._hide_dock_header(dock)

    # ------------------------------------------------------------------
    # 50/50 Horizontal Split Lock
    # ------------------------------------------------------------------
    @staticmethod
    def compute_target_dock_width(
        main_canvas_width: int,
        secondary_dock_width: int,
        secondary_canvas_width: int,
    ) -> Tuple[int, int]:
        main_w = max(0, int(main_canvas_width))
        dock_w = max(0, int(secondary_dock_width))
        right_w = max(0, int(secondary_canvas_width))
        total_span = main_w + dock_w
        if total_span <= 2:
            return max(1, dock_w), max(0, right_w)
        frame_delta = max(0, dock_w - right_w) if right_w > 0 else 0
        target_dock_w = max(1, min(total_span - 1, (main_w + dock_w + frame_delta) // 2))
        expected_canvas_w = max(0, target_dock_w - frame_delta)
        return target_dock_w, expected_canvas_w

    def set_split_locked(self, locked: bool) -> None:
        desired = bool(locked)
        changed = desired != self._split_locked
        self._split_locked = desired
        self.refresh_hooks()
        if changed:
            self.split_lock_changed.emit(self._split_locked)
        if self._split_locked:
            self.apply_50_50_split()
        else:
            self._debounce_timer.stop()
            if not self._headers_hidden:
                self._restore_dock_header()
            self.status_changed.emit("50/50 split lock disabled.")

    def apply_50_50_split(self) -> Tuple[bool, str]:
        if self._applying_layout:
            return False, "Layout update in progress."
        self.refresh_hooks()
        mw = self.get_main_window()
        main_canvas = self.get_main_canvas()
        if mw is None or main_canvas is None:
            msg = "50/50 lock waiting (main canvas unavailable)."
            self.status_changed.emit(msg)
            return False, msg

        docks = [d for d in self.discover_map_view_docks() if d.isVisible() and not d.isFloating()]
        if not docks:
            if not self._headers_hidden:
                self._restore_dock_header()
            msg = "50/50 lock paused (open a 2nd Map View to split)."
            self.status_changed.emit(msg)
            return False, msg

        dock = docks[0]
        # Hide headers on all docked map views when locked for clean Zero Y-Offset alignment
        self._hide_dock_header(dock)
        if self._headers_hidden:
            for extra in docks[1:]:
                self._hide_dock_header(extra)

        main_w = int(main_canvas.width())
        dock_w = int(dock.width())
        sec_canvas = self._canvas_inside_dock(dock)
        sec_w = int(sec_canvas.width()) if _alive(sec_canvas) else dock_w

        if main_w <= 0 or dock_w <= 0:
            msg = "50/50 lock waiting for layout."
            self.status_changed.emit(msg)
            return False, msg

        if sec_w > 0 and abs(main_w - sec_w) <= self.TOLERANCE_PX:
            msg = f"50/50 split balanced ({main_w} px / {sec_w} px)."
            self.status_changed.emit(msg)
            return True, msg

        target_dock_w, expected_w = self.compute_target_dock_width(main_w, dock_w, sec_w)
        self._applying_layout = True
        try:
            mw.resizeDocks([dock], [target_dock_w], Qt.Horizontal)
        except Exception as exc:
            msg = f"50/50 split failed: {exc}"
            LOGGER.warning(msg)
            self.status_changed.emit(msg)
            return False, msg
        finally:
            self._applying_layout = False

        msg = f"50/50 split applied (~{expected_w} px per view)."
        self.status_changed.emit(msg)
        return True, msg

    # ------------------------------------------------------------------
    # Scale Snap & Scale Lock
    # ------------------------------------------------------------------
    def snap_scale(self, scale: float) -> bool:
        target = float(scale)
        if target <= 0.0:
            return False
        self._locked_scale = target
        updated = False
        prev = self._enforcing_scale
        self._enforcing_scale = True
        try:
            for canvas in self.discover_canvases():
                if not hasattr(canvas, "zoomScale"):
                    continue
                try:
                    current = float(canvas.scale()) if hasattr(canvas, "scale") else 0.0
                    if abs(current - target) > max(0.5, target * 0.002):
                        canvas.zoomScale(target)
                    updated = True
                except Exception as exc:
                    LOGGER.debug("Scale snap skipped on canvas: %s", exc)
        finally:
            self._enforcing_scale = prev
        if updated:
            self.status_changed.emit(f"Scale set to {format_scale_text(target)}.")
        return updated

    def set_scale_locked(self, locked: bool, target_scale: Optional[float] = None) -> None:
        if target_scale is not None and float(target_scale) > 0.0:
            self._locked_scale = float(target_scale)
        desired = bool(locked)
        changed = (desired != self._scale_locked) or (target_scale is not None)
        self._scale_locked = desired
        self.refresh_hooks()
        if self._scale_locked:
            self.snap_scale(self._locked_scale)
            self.status_changed.emit(f"Scale locked at {format_scale_text(self._locked_scale)}.")
        else:
            self.status_changed.emit("Scale lock disabled.")
        if changed:
            self.scale_lock_changed.emit(self._scale_locked, self._locked_scale)

    def _on_canvas_scale_changed(self, actual_scale: float) -> None:
        if not self._scale_locked or self._enforcing_scale:
            return
        target = self._locked_scale
        if target <= 0.0:
            return
        if abs(float(actual_scale) - target) <= max(1.0, target * 0.005):
            return
        canvas = self.sender()
        if not _alive(canvas):
            return
        QTimer.singleShot(0, self._make_scale_restore_slot(canvas, target))

    def _make_scale_restore_slot(self, canvas: Any, target: float):
        def _restore() -> None:
            if not self._scale_locked or self._enforcing_scale or not _alive(canvas):
                return
            self._enforcing_scale = True
            try:
                cur = float(canvas.scale()) if hasattr(canvas, "scale") else 0.0
                if abs(cur - target) > max(1.0, target * 0.005):
                    canvas.zoomScale(target)
            except Exception:
                pass
            finally:
                self._enforcing_scale = False

        return _restore

    # ------------------------------------------------------------------
    # Signal / Event Filter Hooks
    # ------------------------------------------------------------------
    def refresh_hooks(self) -> None:
        mw = self.get_main_window()
        if mw is not self._filtered_main_window:
            if _alive(self._filtered_main_window):
                try:
                    self._filtered_main_window.removeEventFilter(self)
                except Exception:
                    pass
            self._filtered_main_window = mw if _alive(mw) else None
            if self._filtered_main_window is not None:
                self._filtered_main_window.installEventFilter(self)

        # Dock hooks
        current_docks = self.discover_map_view_docks()
        for old_dock in list(self._hooked_docks):
            if not _alive(old_dock) or old_dock not in current_docks:
                self._restore_dock_header(id(old_dock))
                if _alive(old_dock):
                    self._restore_dock_toolbars(old_dock)
                    for sig, slot in (
                        (old_dock.visibilityChanged, self._on_dock_state_changed),
                        (old_dock.topLevelChanged, self._on_dock_state_changed),
                        (old_dock.dockLocationChanged, self._on_dock_location_changed),
                    ):
                        try:
                            sig.disconnect(slot)
                        except (TypeError, RuntimeError):
                            pass
                self._hooked_docks.remove(old_dock)
        for dock in current_docks:
            if dock not in self._hooked_docks:
                dock.visibilityChanged.connect(self._on_dock_state_changed)
                dock.topLevelChanged.connect(self._on_dock_state_changed)
                dock.dockLocationChanged.connect(self._on_dock_location_changed)
                self._hooked_docks.append(dock)
                if self._headers_hidden or self._split_locked:
                    self._schedule_layout_apply()

        # Canvas scaleChanged hooks
        current_canvases = self.discover_canvases()
        for old_c in list(self._hooked_canvases):
            if not _alive(old_c) or old_c not in current_canvases:
                if _alive(old_c) and hasattr(old_c, "scaleChanged"):
                    try:
                        old_c.scaleChanged.disconnect(self._on_canvas_scale_changed)
                    except (TypeError, RuntimeError):
                        pass
                self._hooked_canvases.remove(old_c)
        for c in current_canvases:
            if c not in self._hooked_canvases and hasattr(c, "scaleChanged"):
                try:
                    c.scaleChanged.connect(self._on_canvas_scale_changed)
                    self._hooked_canvases.append(c)
                except Exception:
                    pass

    def _schedule_layout_apply(self) -> None:
        if (self._split_locked or self._headers_hidden) and not self._applying_layout:
            self._debounce_timer.start()

    def _on_debounced_layout_apply(self) -> None:
        if self._split_locked:
            self.apply_50_50_split()
        elif self._headers_hidden:
            self._apply_header_visibility()

    def _on_dock_state_changed(self, _flag: bool) -> None:
        dock = self.sender()
        if _alive(dock) and isinstance(dock, QDockWidget) and dock.isFloating():
            self._restore_dock_header(id(dock))
            self._restore_dock_toolbars(dock)
        if self._split_locked or self._headers_hidden:
            self._schedule_layout_apply()

    def _on_dock_location_changed(self, _area: Any) -> None:
        if self._split_locked or self._headers_hidden:
            self._schedule_layout_apply()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if (
            self._split_locked
            and not self._applying_layout
            and watched is self._filtered_main_window
            and event.type() == QEvent.Resize
        ):
            self._schedule_layout_apply()
        return False

    def teardown(self) -> None:
        """Restore every hidden header/toolbar and disconnect all hooks cleanly."""
        self._split_locked = False
        self._headers_hidden = False
        self._scale_locked = False
        self._debounce_timer.stop()
        self._restore_dock_header()

        if _alive(self._filtered_main_window):
            try:
                self._filtered_main_window.removeEventFilter(self)
            except Exception:
                pass
        self._filtered_main_window = None

        for dock in list(self._hooked_docks):
            if _alive(dock):
                for sig, slot in (
                    (dock.visibilityChanged, self._on_dock_state_changed),
                    (dock.topLevelChanged, self._on_dock_state_changed),
                    (dock.dockLocationChanged, self._on_dock_location_changed),
                ):
                    try:
                        sig.disconnect(slot)
                    except (TypeError, RuntimeError):
                        pass
        self._hooked_docks.clear()

        for c in list(self._hooked_canvases):
            if _alive(c) and hasattr(c, "scaleChanged"):
                try:
                    c.scaleChanged.disconnect(self._on_canvas_scale_changed)
                except (TypeError, RuntimeError):
                    pass
        self._hooked_canvases.clear()
