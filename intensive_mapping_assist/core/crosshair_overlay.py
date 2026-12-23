# -*- coding: utf-8 -*-
"""Zero-parallax synchronized multi-canvas crosshair overlay with 5-format coordinates."""

from __future__ import annotations

from enum import Enum
import math
from typing import Callable, Dict, List, Optional, Sequence, Tuple

try:
    from qgis.PyQt import sip
    from qgis.PyQt.QtCore import QEvent, QObject, QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal
    from qgis.PyQt.QtGui import QColor, QCursor, QPainter, QPaintEvent, QPen, QRegion
    from qgis.PyQt.QtWidgets import QWidget
except ImportError:  # pragma: no cover
    from PyQt5 import sip  # type: ignore[no-redef]
    from PyQt5.QtCore import QEvent, QObject, QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal  # type: ignore[no-redef]
    from PyQt5.QtGui import QColor, QCursor, QPainter, QPaintEvent, QPen, QRegion  # type: ignore[no-redef]
    from PyQt5.QtWidgets import QWidget  # type: ignore[no-redef]

from qgis.core import QgsCoordinateReferenceSystem, QgsPointXY
from qgis.gui import QgsMapCanvas

from .coordinate_formats import (
    CoordinateFormat,
    format_point,
    get_utm_crs,
    get_wgs84_crs,
    parse_coordinate_to_point,
    transform_point,
)

CENTER_GAP_RADIUS_PX: float = 6.0


def _alive(obj: Optional[QObject]) -> bool:
    """Return True when ``obj`` is a non-None Qt object whose C++ wrapper is alive."""
    if obj is None:
        return False
    try:
        return not sip.isdeleted(obj)
    except Exception:
        return False


class CrosshairMode(str, Enum):
    """Tracking mode for the synchronized crosshair."""

    FOLLOW_CURSOR = "Follow Cursor"
    STATIONARY = "Stationary"


class CrosshairStyle(str, Enum):
    """Visual reticle style for the viewport crosshair overlay."""

    CENTER_GAP_RETICLE = "Center-Gap Reticle"
    CLASSIC_SOLID = "Classic Solid"
    REFERENCE_BOX = "Reference Box"
    DASHED = "Dashed"


CROSSHAIR_COLOR_PRESETS: Dict[str, str] = {
    "Cyan": "#00FFFF",
    "Yellow": "#FFFF00",
    "Magenta": "#FF00FF",
    "White": "#FFFFFF",
    "Red": "#FF3333",
    "Green": "#00FF66",
    "Orange": "#FF9800",
}


class CrosshairViewportOverlay(QWidget):
    """Transparent overlay widget parented directly to ``canvas.viewport()``.

    Draws edge-to-edge horizontal and vertical reticle lines in viewport pixel
    space (``WA_TransparentForMouseEvents``, ``WA_NoSystemBackground``) for zero
    parallax during drag-panning, repainting only the dirty reticle strips.
    """

    def __init__(
        self,
        canvas: QgsMapCanvas,
        style: CrosshairStyle = CrosshairStyle.CENTER_GAP_RETICLE,
        color: QColor = QColor("#00FFFF"),
        line_width: int = 1,
        box_meters: float = 10.0,
    ) -> None:
        vp = canvas.viewport() if _alive(canvas) else None
        super().__init__(vp if vp is not None else canvas)
        self._canvas: QgsMapCanvas = canvas
        self._map_point: Optional[QgsPointXY] = None
        self._pixel_pos: Optional[QPointF] = None
        self._drag_offset_px: Optional[QPointF] = None
        self._style: CrosshairStyle = style
        self._color: QColor = QColor(color)
        self._line_width: int = max(1, min(3, int(line_width)))
        self._box_meters: float = max(1.0, float(box_meters))
        self._last_drawn_pt: Optional[QPointF] = None
        self._last_drawn_half_box: float = 0.0

        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.sync_geometry_to_viewport(raise_overlay=True)
        self.show()

    @property
    def canvas(self) -> QgsMapCanvas:
        return self._canvas

    @property
    def map_point(self) -> Optional[QgsPointXY]:
        return self._map_point

    @property
    def pixel_position(self) -> Optional[QPointF]:
        return self._resolve_screen_xy()

    @property
    def style(self) -> CrosshairStyle:
        return self._style

    @property
    def color(self) -> QColor:
        return self._color

    @property
    def line_width(self) -> int:
        return self._line_width

    @property
    def box_meters(self) -> float:
        return self._box_meters

    def sync_geometry_to_viewport(self, *, raise_overlay: bool = False) -> None:
        if not _alive(self) or not _alive(self._canvas):
            return
        vp = self._canvas.viewport()
        w = max(1, vp.width() if vp is not None else self._canvas.width())
        h = max(1, vp.height() if vp is not None else self._canvas.height())
        geometry_changed = (
            self.width() != w or self.height() != h or self.x() != 0 or self.y() != 0
        )
        if geometry_changed:
            self.setGeometry(0, 0, w, h)
        if geometry_changed or raise_overlay:
            self.raise_()

    def to_canvas_coordinates(self, point: QgsPointXY) -> QPointF:
        if not _alive(self._canvas) or point is None:
            return QPointF(0.0, 0.0)
        try:
            pt = self._canvas.getCoordinateTransform().transform(point)
            return QPointF(float(pt.x()), float(pt.y()))
        except Exception:
            return QPointF(0.0, 0.0)

    def _pixel_size_for_meters(self, meters: float) -> float:
        if not _alive(self._canvas):
            return 12.0
        mupp = float(self._canvas.mapUnitsPerPixel() or 0.0)
        if mupp <= 1e-12:
            return 12.0
        crs = self._canvas.mapSettings().destinationCrs()
        if crs.isValid() and crs.isGeographic():
            lat = self._map_point.y() if self._map_point is not None else 0.0
            meters_per_deg = 111320.0 * max(0.1, math.cos(math.radians(lat)))
            mupp_meters = mupp * meters_per_deg
        else:
            mupp_meters = mupp
        if mupp_meters <= 1e-6:
            return 12.0
        return max(6.0, min(260.0, float(meters) / mupp_meters))

    def _strip_region_for_point(
        self,
        pt: Optional[QPointF],
        half_box: float = 0.0,
    ) -> QRegion:
        region = QRegion()
        if pt is None:
            return region
        w = max(1, self.width())
        h = max(1, self.height())
        pad = max(3, self._line_width + 2)
        cx = int(round(pt.x()))
        cy = int(round(pt.y()))

        if -pad <= cy <= h + pad:
            y0 = max(0, cy - pad)
            y1 = min(h, cy + pad + 1)
            if y1 > y0:
                region = region.united(QRect(0, y0, w, y1 - y0))
        if -pad <= cx <= w + pad:
            x0 = max(0, cx - pad)
            x1 = min(w, cx + pad + 1)
            if x1 > x0:
                region = region.united(QRect(x0, 0, x1 - x0, h))
        if half_box > 0.0:
            hb = int(math.ceil(half_box)) + pad
            bx0 = max(0, cx - hb)
            by0 = max(0, cy - hb)
            bx1 = min(w, cx + hb + 1)
            by1 = min(h, cy + hb + 1)
            if bx1 > bx0 and by1 > by0:
                region = region.united(QRect(bx0, by0, bx1 - bx0, by1 - by0))
        return region

    def _request_reticle_repaint(self, *, full: bool = False) -> None:
        if not _alive(self) or not self.isVisible():
            return
        if full:
            self.update()
            return
        new_pt = self._resolve_screen_xy()
        new_hb = (
            self._pixel_size_for_meters(self._box_meters) / 2.0
            if self._style == CrosshairStyle.REFERENCE_BOX
            else 0.0
        )
        dirty = self._strip_region_for_point(self._last_drawn_pt, self._last_drawn_half_box)
        dirty = dirty.united(self._strip_region_for_point(new_pt, new_hb))
        if not dirty.isEmpty():
            self.update(dirty)

    def set_pixel_position(
        self,
        px: QPointF,
        map_point: Optional[QgsPointXY] = None,
    ) -> None:
        self._pixel_pos = QPointF(float(px.x()), float(px.y()))
        self._drag_offset_px = None
        if map_point is not None:
            self._map_point = QgsPointXY(map_point.x(), map_point.y())
        elif _alive(self._canvas):
            mp = self._canvas.getCoordinateTransform().toMapCoordinates(
                int(round(px.x())), int(round(px.y()))
            )
            self._map_point = QgsPointXY(mp.x(), mp.y())
        self._request_reticle_repaint(full=False)

    def set_screen_position_only(self, px: QPointF) -> None:
        self._pixel_pos = QPointF(float(px.x()), float(px.y()))
        self._drag_offset_px = None
        self._request_reticle_repaint(full=False)

    def set_map_point(self, point: QgsPointXY) -> None:
        self._map_point = QgsPointXY(point.x(), point.y())
        self._pixel_pos = None
        self._drag_offset_px = None
        self._request_reticle_repaint(full=False)

    def set_stationary_drag_offset(self, delta_px: Optional[QPointF]) -> None:
        self._drag_offset_px = (
            QPointF(float(delta_px.x()), float(delta_px.y()))
            if delta_px is not None
            else None
        )
        self._request_reticle_repaint(full=False)

    def update_position(self) -> None:
        if not _alive(self):
            return
        self._drag_offset_px = None
        self.sync_geometry_to_viewport(raise_overlay=False)
        self._request_reticle_repaint(full=False)

    def set_style(self, style: CrosshairStyle) -> None:
        self._style = style
        self._request_reticle_repaint(full=True)

    def set_color(self, color: QColor | str) -> None:
        self._color = QColor(color) if isinstance(color, str) else QColor(color)
        self._request_reticle_repaint(full=True)

    def set_line_width(self, width: int) -> None:
        self._line_width = max(1, min(3, int(width)))
        self._request_reticle_repaint(full=True)

    def set_box_meters(self, meters: float) -> None:
        self._box_meters = max(1.0, min(10000.0, float(meters)))
        self._request_reticle_repaint(full=True)

    def boundingRect(self) -> QRectF:  # noqa: N802
        if not _alive(self._canvas):
            return QRectF(0.0, 0.0, 1.0, 1.0)
        vp = self._canvas.viewport()
        w = float(max(1, vp.width() if vp is not None else self._canvas.width()))
        h = float(max(1, vp.height() if vp is not None else self._canvas.height()))
        return QRectF(0.0, 0.0, w, h)

    def _resolve_screen_xy(self) -> Optional[QPointF]:
        if self._pixel_pos is not None:
            cx = float(self._pixel_pos.x())
            cy = float(self._pixel_pos.y())
        elif self._map_point is not None:
            canvas_pt = self.to_canvas_coordinates(self._map_point)
            cx = float(canvas_pt.x())
            cy = float(canvas_pt.y())
        else:
            return None
        if self._drag_offset_px is not None:
            cx += float(self._drag_offset_px.x())
            cy += float(self._drag_offset_px.y())
        return QPointF(cx, cy)

    def paintEvent(self, event: QPaintEvent) -> None:  # type: ignore[override]
        painter = QPainter(self)
        self.paint(painter)
        painter.end()

    def paint(self, painter: QPainter, _option=None, _widget=None) -> None:
        """Draw the reticle lines onto ``painter``."""
        if not self.isVisible():
            self._last_drawn_pt = None
            self._last_drawn_half_box = 0.0
            return
        pt = self._resolve_screen_xy()
        if pt is None:
            self._last_drawn_pt = None
            self._last_drawn_half_box = 0.0
            return

        rect = self.boundingRect()
        w = float(rect.width())
        h = float(rect.height())
        if w <= 1.0 or h <= 1.0:
            return

        cx = float(pt.x())
        cy = float(pt.y())
        half_box_drawn = 0.0

        painter.save()
        pen = QPen(self._color)
        pen.setWidth(self._line_width)
        pen.setCosmetic(True)
        pen.setStyle(Qt.DashLine if self._style == CrosshairStyle.DASHED else Qt.SolidLine)
        painter.setPen(pen)

        if self._style in (CrosshairStyle.CLASSIC_SOLID, CrosshairStyle.DASHED):
            painter.drawLine(QPointF(0.0, cy), QPointF(w, cy))
            painter.drawLine(QPointF(cx, 0.0), QPointF(cx, h))
        elif self._style == CrosshairStyle.CENTER_GAP_RETICLE:
            gap = CENTER_GAP_RADIUS_PX
            if cx - gap > 0.0:
                painter.drawLine(QPointF(0.0, cy), QPointF(cx - gap, cy))
            if cx + gap < w:
                painter.drawLine(QPointF(cx + gap, cy), QPointF(w, cy))
            if cy - gap > 0.0:
                painter.drawLine(QPointF(cx, 0.0), QPointF(cx, cy - gap))
            if cy + gap < h:
                painter.drawLine(QPointF(cx, cy + gap), QPointF(cx, h))
        elif self._style == CrosshairStyle.REFERENCE_BOX:
            half_box = self._pixel_size_for_meters(self._box_meters) / 2.0
            half_box_drawn = half_box
            if cx - half_box > 0.0:
                painter.drawLine(QPointF(0.0, cy), QPointF(cx - half_box, cy))
            if cx + half_box < w:
                painter.drawLine(QPointF(cx + half_box, cy), QPointF(w, cy))
            if cy - half_box > 0.0:
                painter.drawLine(QPointF(cx, 0.0), QPointF(cx, cy - half_box))
            if cy + half_box < h:
                painter.drawLine(QPointF(cx, cy + half_box), QPointF(cx, h))
            painter.drawRect(
                QRectF(cx - half_box, cy - half_box, half_box * 2.0, half_box * 2.0)
            )

        painter.restore()
        self._last_drawn_pt = QPointF(cx, cy)
        self._last_drawn_half_box = half_box_drawn


class _CanvasCursorFilter(QObject):
    """Event filter feeding zero-parallax mouse positions while protecting edit cursors."""

    def __init__(self, canvas: QgsMapCanvas, manager: "CrosshairOverlayManager") -> None:
        super().__init__(canvas)
        self._canvas = canvas
        self._manager = manager
        self._mouse_pressed = False
        self._middle_panning = False
        self._drag_start_px: Optional[QPointF] = None
        self._did_drag = False
        self._blank_cursor_applied = False

    def _apply_blank_cursor(self) -> None:
        if not _alive(self._canvas):
            return
        if (
            not self._manager.enabled
            or self._manager.mode == CrosshairMode.STATIONARY
            or self._manager.should_preserve_cursor(self._canvas)
        ):
            self._clear_blank_cursor_if_present()
            return
        if self._canvas.cursor().shape() != Qt.BlankCursor:
            self._canvas.setCursor(Qt.BlankCursor)
        vp = self._canvas.viewport()
        if vp is not None and vp.cursor().shape() != Qt.BlankCursor:
            vp.setCursor(Qt.BlankCursor)
        self._blank_cursor_applied = True

    def _clear_blank_cursor_if_present(self) -> None:
        if not _alive(self._canvas):
            return
        if self._canvas.cursor().shape() == Qt.BlankCursor:
            self._canvas.unsetCursor()
        vp = self._canvas.viewport()
        if vp is not None and vp.cursor().shape() == Qt.BlankCursor:
            vp.unsetCursor()
        self._blank_cursor_applied = False

    def _restore_normal_cursor(self) -> None:
        if not _alive(self._canvas):
            return
        if self._manager.should_preserve_cursor(self._canvas):
            self._clear_blank_cursor_if_present()
            return
        if self._blank_cursor_applied or self._canvas.cursor().shape() == Qt.BlankCursor:
            self._canvas.unsetCursor()
        vp = self._canvas.viewport()
        if vp is not None and (
            self._blank_cursor_applied or vp.cursor().shape() == Qt.BlankCursor
        ):
            vp.unsetCursor()
        self._blank_cursor_applied = False

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
        if not _alive(self._canvas):
            return False
        etype = event.type()

        if etype == QEvent.Resize:
            overlay = self._manager.get_overlay(self._canvas)
            if overlay is not None:
                overlay.sync_geometry_to_viewport(raise_overlay=True)
            return False

        vp = self._canvas.viewport()
        if vp is not None and obj is not vp and etype in (
            QEvent.MouseMove,
            QEvent.MouseButtonPress,
            QEvent.MouseButtonRelease,
        ):
            return False

        if not self._manager.enabled:
            if etype in (QEvent.Enter, QEvent.Leave, QEvent.MouseMove):
                self._restore_normal_cursor()
            return False

        if etype == QEvent.Enter:
            if not self._middle_panning:
                self._apply_blank_cursor()
        elif etype == QEvent.Leave:
            if not self._middle_panning:
                self._restore_normal_cursor()
        elif etype == QEvent.MouseButtonPress:
            pos = event.pos()
            px = QPointF(float(pos.x()), float(pos.y()))
            if event.button() == Qt.MiddleButton or bool(event.buttons() & Qt.MiddleButton):
                self._middle_panning = True
                self._mouse_pressed = True
                self._drag_start_px = px
                self._did_drag = False
                return False
            self._apply_blank_cursor()
            if event.button() == Qt.LeftButton:
                self._mouse_pressed = True
                self._drag_start_px = px
                self._did_drag = False
        elif etype == QEvent.MouseMove:
            pos = event.pos()
            px = QPointF(float(pos.x()), float(pos.y()))
            is_middle = self._middle_panning or bool(event.buttons() & Qt.MiddleButton)
            if is_middle:
                self._middle_panning = True
                if self._drag_start_px is None:
                    self._drag_start_px = px
                delta = px - self._drag_start_px
                if abs(delta.x()) > 2.0 or abs(delta.y()) > 2.0:
                    self._did_drag = True
                if self._manager.mode == CrosshairMode.STATIONARY:
                    self._manager.stationary_drag_moved(self._canvas, px, self._drag_start_px)
                else:
                    self._manager.pan_drag_moved(self._canvas, px, self._drag_start_px)
                return False

            self._apply_blank_cursor()
            if self._mouse_pressed and self._drag_start_px is not None:
                delta = px - self._drag_start_px
                if abs(delta.x()) > 2.0 or abs(delta.y()) > 2.0:
                    self._did_drag = True
                if self._did_drag:
                    if self._manager.mode == CrosshairMode.STATIONARY:
                        self._manager.stationary_drag_moved(self._canvas, px, self._drag_start_px)
                    else:
                        self._manager.pan_drag_moved(self._canvas, px, self._drag_start_px)
                    return False
            self._manager.cursor_moved(self._canvas, px)
        elif etype == QEvent.MouseButtonRelease:
            pos = event.pos()
            px = QPointF(float(pos.x()), float(pos.y()))
            was_middle = self._middle_panning or event.button() == Qt.MiddleButton
            was_drag = self._did_drag
            self._middle_panning = False
            self._mouse_pressed = False
            self._drag_start_px = None
            self._did_drag = False
            if was_middle:
                self._manager.finish_drag()
                return False
            if (
                not was_drag
                and event.button() == Qt.LeftButton
                and self._manager.pin_on_click
                and not self._manager.should_preserve_cursor(self._canvas)
            ):
                self._manager.cursor_clicked(self._canvas, px)
            else:
                self._manager.finish_drag()
        return False


class CrosshairOverlayManager(QObject):
    """Synchronizes ``CrosshairViewportOverlay`` widgets across all attached QGIS canvases."""

    coordinate_updated = pyqtSignal(str)
    mode_changed = pyqtSignal(str)
    enabled_changed = pyqtSignal(bool)
    pin_activated = pyqtSignal(str)
    format_changed = pyqtSignal(str)

    def __init__(
        self,
        canvases: Optional[Sequence[QgsMapCanvas]] = None,
        should_preserve_cursor_cb: Optional[Callable[[], bool]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._enabled: bool = True
        self._mode: CrosshairMode = CrosshairMode.FOLLOW_CURSOR
        self._style: CrosshairStyle = CrosshairStyle.CENTER_GAP_RETICLE
        self._color_name: str = "Cyan"
        self._color: QColor = QColor(CROSSHAIR_COLOR_PRESETS["Cyan"])
        self._line_width: int = 1
        self._box_meters: float = 10.0
        self._nudge_meters: float = 10.0
        self._coord_format: CoordinateFormat = CoordinateFormat.MGRS
        self._dd_precision: int = 6
        self._preserve_tool_cursor: bool = True
        self._pin_on_click: bool = True
        self._position: Optional[QgsPointXY] = None
        self._position_crs: Optional[QgsCoordinateReferenceSystem] = None
        self._last_coordinate: str = ""
        self._pinned_coordinate: str = ""
        self._should_preserve_cursor_cb = should_preserve_cursor_cb

        self._items: Dict[QgsMapCanvas, CrosshairViewportOverlay] = {}
        self._filters: Dict[QgsMapCanvas, _CanvasCursorFilter] = {}
        self._follow_canvas: Optional[QgsMapCanvas] = None
        self._follow_px: Optional[QPointF] = None
        self._last_hover_canvas: Optional[QgsMapCanvas] = None
        self._last_hover_px: Optional[QPointF] = None
        self._pending_extents_canvas: Optional[QgsMapCanvas] = None

        self._extents_sync_timer = QTimer(self)
        self._extents_sync_timer.setSingleShot(True)
        self._extents_sync_timer.setInterval(0)
        self._extents_sync_timer.timeout.connect(self._on_coalesced_extents_sync)

        if canvases:
            self.sync_canvases(canvases)

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------
    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def mode(self) -> CrosshairMode:
        return self._mode

    @property
    def style(self) -> CrosshairStyle:
        return self._style

    @property
    def color_name(self) -> str:
        return self._color_name

    @property
    def line_width(self) -> int:
        return self._line_width

    @property
    def box_meters(self) -> float:
        return self._box_meters

    @property
    def nudge_meters(self) -> float:
        return self._nudge_meters

    @property
    def coordinate_format(self) -> CoordinateFormat:
        return self._coord_format

    @property
    def dd_precision(self) -> int:
        return self._dd_precision

    @property
    def pin_on_click(self) -> bool:
        return self._pin_on_click

    @property
    def position(self) -> Optional[QgsPointXY]:
        return self._position

    @property
    def last_coordinate(self) -> str:
        return self._last_coordinate

    @property
    def pinned_coordinate(self) -> str:
        return self._pinned_coordinate

    @property
    def items(self) -> List[CrosshairViewportOverlay]:
        return [item for item in self._items.values() if _alive(item)]

    @property
    def canvases(self) -> List[QgsMapCanvas]:
        return [c for c in self._items if _alive(c)]

    def get_overlay(self, canvas: QgsMapCanvas) -> Optional[CrosshairViewportOverlay]:
        item = self._items.get(canvas)
        return item if _alive(item) else None

    def should_preserve_cursor(self, canvas: Optional[QgsMapCanvas] = None) -> bool:
        """Return True when an active editing/digitizing tool cursor must not be hidden."""
        if not self._preserve_tool_cursor:
            return False
        if self._should_preserve_cursor_cb is not None:
            try:
                if bool(self._should_preserve_cursor_cb()):
                    return True
            except Exception:
                pass
        check_canvases = [canvas] if _alive(canvas) else self.canvases
        for c in check_canvases:
            if not _alive(c) or not hasattr(c, "mapTool"):
                continue
            try:
                tool = c.mapTool()
            except Exception:
                continue
            if tool is None:
                continue
            if hasattr(tool, "isEditTool"):
                try:
                    if bool(tool.isEditTool()):
                        return True
                except Exception:
                    pass
            cls_name = tool.__class__.__name__.lower()
            if any(
                tok in cls_name
                for tok in ("digitiz", "capture", "addfeature", "vertex", "edittool", "polygon")
            ):
                return True
        return False

    # ------------------------------------------------------------------
    # Settings & Styling
    # ------------------------------------------------------------------
    def set_enabled(self, enabled: bool) -> None:
        target = bool(enabled)
        changed = self._enabled != target
        self._enabled = target

        if not self._enabled:
            for filt in list(self._filters.values()):
                if _alive(filt):
                    filt._restore_normal_cursor()
            for item in list(self._items.values()):
                if _alive(item):
                    item.hide()
        else:
            for item in list(self._items.values()):
                if _alive(item):
                    item.sync_geometry_to_viewport(raise_overlay=True)
                    item.show()
                    item.update()
            self._sync_cursors_for_mode()

        if changed:
            self.enabled_changed.emit(self._enabled)

    def set_preserve_tool_cursor(self, preserve: bool) -> None:
        self._preserve_tool_cursor = bool(preserve)
        self._sync_cursors_for_mode()

    def set_coordinate_format(self, fmt: CoordinateFormat | str) -> CoordinateFormat:
        resolved = fmt if isinstance(fmt, CoordinateFormat) else CoordinateFormat.from_label(fmt)
        changed = resolved != self._coord_format
        self._coord_format = resolved
        if self._position is not None:
            formatted = self._emit_live_coordinate(self._position, self._position_crs)
            if self._mode == CrosshairMode.STATIONARY:
                self._pinned_coordinate = formatted
        if changed:
            self.format_changed.emit(resolved.value)
        return resolved

    def set_dd_precision(self, precision: int) -> int:
        self._dd_precision = max(3, min(8, int(precision)))
        if self._position is not None and self._coord_format == CoordinateFormat.DD:
            formatted = self._emit_live_coordinate(self._position, self._position_crs)
            if self._mode == CrosshairMode.STATIONARY:
                self._pinned_coordinate = formatted
        return self._dd_precision

    def cycle_coordinate_format(self) -> CoordinateFormat:
        members = list(CoordinateFormat)
        idx = members.index(self._coord_format)
        return self.set_coordinate_format(members[(idx + 1) % len(members)])

    def set_style(self, style: CrosshairStyle | str) -> CrosshairStyle:
        if isinstance(style, CrosshairStyle):
            resolved = style
        else:
            lowered = str(style or "").strip().lower()
            resolved = CrosshairStyle.CENTER_GAP_RETICLE
            for candidate in CrosshairStyle:
                if candidate.value.lower() == lowered:
                    resolved = candidate
                    break
        self._style = resolved
        for item in self._items.values():
            if _alive(item):
                item.set_style(self._style)
        return self._style

    def set_color(self, color_name_or_hex: str) -> QColor:
        hex_code = CROSSHAIR_COLOR_PRESETS.get(color_name_or_hex, color_name_or_hex)
        color = QColor(hex_code)
        if not color.isValid():
            color = QColor("#00FFFF")
            color_name_or_hex = "Cyan"
        self._color_name = str(color_name_or_hex)
        self._color = color
        for item in self._items.values():
            if _alive(item):
                item.set_color(self._color)
        return self._color

    def set_line_width(self, width: int) -> int:
        self._line_width = max(1, min(3, int(width)))
        for item in self._items.values():
            if _alive(item):
                item.set_line_width(self._line_width)
        return self._line_width

    def set_box_meters(self, meters: float) -> float:
        self._box_meters = max(1.0, min(10000.0, float(meters)))
        for item in self._items.values():
            if _alive(item):
                item.set_box_meters(self._box_meters)
        return self._box_meters

    def set_nudge_meters(self, meters: float) -> float:
        self._nudge_meters = max(0.1, min(50000.0, float(meters)))
        return self._nudge_meters

    # ------------------------------------------------------------------
    # Dynamic Multi-Canvas Binding
    # ------------------------------------------------------------------
    def attach_canvas(self, canvas: QgsMapCanvas) -> CrosshairViewportOverlay:
        existing = self._items.get(canvas)
        if existing is not None:
            if _alive(existing):
                return existing
            self.detach_canvas(canvas)

        item = CrosshairViewportOverlay(
            canvas=canvas,
            style=self._style,
            color=self._color,
            line_width=self._line_width,
            box_meters=self._box_meters,
        )
        if not self._enabled:
            item.hide()
        self._items[canvas] = item

        canvas.setMouseTracking(True)
        vp = canvas.viewport()
        if vp is not None:
            vp.setMouseTracking(True)

        filt = _CanvasCursorFilter(canvas, self)
        canvas.installEventFilter(filt)
        if vp is not None:
            vp.installEventFilter(filt)
        self._filters[canvas] = filt

        canvas.extentsChanged.connect(self._on_canvas_extents_changed)
        canvas.destroyed.connect(self._on_canvas_destroyed)

        canvas_crs = self._canvas_crs(canvas)
        if self._position is not None:
            projected = transform_point(self._position, self._position_crs, canvas_crs)
            item.set_map_point(projected)
        elif not canvas.extent().isEmpty():
            self._set_map_point_all(canvas.center(), source_crs=canvas_crs)
            self._emit_live_coordinate(self._position, canvas_crs)
        return item

    def detach_canvas(self, canvas: QgsMapCanvas) -> None:
        filt = self._filters.pop(canvas, None)
        item = self._items.pop(canvas, None)
        if self._follow_canvas is canvas:
            self._follow_canvas = None
            self._follow_px = None
        if self._last_hover_canvas is canvas:
            self._last_hover_canvas = None
            self._last_hover_px = None

        if _alive(canvas):
            if filt is not None and _alive(filt):
                try:
                    filt._restore_normal_cursor()
                    canvas.removeEventFilter(filt)
                    vp = canvas.viewport()
                    if vp is not None:
                        vp.removeEventFilter(filt)
                except Exception:
                    pass
            try:
                canvas.extentsChanged.disconnect(self._on_canvas_extents_changed)
            except (TypeError, RuntimeError):
                pass
            try:
                canvas.destroyed.disconnect(self._on_canvas_destroyed)
            except (TypeError, RuntimeError):
                pass

        if filt is not None and _alive(filt):
            try:
                filt.deleteLater()
            except Exception:
                pass
        if item is not None and _alive(item):
            try:
                item.hide()
                item.setParent(None)
                item.deleteLater()
            except Exception:
                pass

    def sync_canvases(self, canvases: Sequence[QgsMapCanvas]) -> None:
        desired = [c for c in canvases if _alive(c)]
        desired_set = set(desired)
        managed = set(self._items.keys()) | set(self._filters.keys())
        for existing in list(managed):
            if not _alive(existing) or existing not in desired_set:
                self.detach_canvas(existing)
        for canvas in desired:
            existing_item = self._items.get(canvas)
            if existing_item is None or not _alive(existing_item):
                if existing_item is not None:
                    self.detach_canvas(canvas)
                self.attach_canvas(canvas)

    def detach_all(self) -> None:
        if _alive(self._extents_sync_timer):
            self._extents_sync_timer.stop()
        self._pending_extents_canvas = None
        for canvas in list(set(self._items.keys()) | set(self._filters.keys())):
            self.detach_canvas(canvas)
        self._items.clear()
        self._filters.clear()
        self._follow_canvas = None
        self._follow_px = None
        self._last_hover_canvas = None
        self._last_hover_px = None

    def _on_canvas_destroyed(self, _obj: Optional[QObject] = None) -> None:
        for canvas in list(set(self._items.keys()) | set(self._filters.keys())):
            if not _alive(canvas):
                self.detach_canvas(canvas)

    # ------------------------------------------------------------------
    # CRS & Live Coordinate Formatting
    # ------------------------------------------------------------------
    def _canvas_crs(self, canvas: Optional[QgsMapCanvas]) -> QgsCoordinateReferenceSystem:
        if _alive(canvas):
            crs = canvas.mapSettings().destinationCrs()
            if crs.isValid():
                return crs
        return get_wgs84_crs()

    def _primary_crs(self) -> QgsCoordinateReferenceSystem:
        if self._follow_canvas is not None and _alive(self._follow_canvas):
            crs = self._follow_canvas.mapSettings().destinationCrs()
            if crs.isValid():
                return crs
        for canvas in list(self._items.keys()):
            if _alive(canvas):
                crs = canvas.mapSettings().destinationCrs()
                if crs.isValid():
                    return crs
        if self._position_crs is not None and self._position_crs.isValid():
            return self._position_crs
        return get_wgs84_crs()

    def _emit_live_coordinate(
        self,
        point: Optional[QgsPointXY],
        crs: Optional[QgsCoordinateReferenceSystem] = None,
    ) -> str:
        if point is None:
            return self._last_coordinate
        src_crs = crs if (crs is not None and crs.isValid()) else self._primary_crs()
        try:
            formatted = format_point(
                point, src_crs, self._coord_format, dd_precision=self._dd_precision
            )
        except Exception:
            return self._last_coordinate
        self._last_coordinate = formatted
        self.coordinate_updated.emit(formatted)
        return formatted

    # ------------------------------------------------------------------
    # Mouse & Drag Synchronization
    # ------------------------------------------------------------------
    def cursor_moved(self, canvas: QgsMapCanvas, px: QPointF) -> None:
        if not self._enabled or not _alive(canvas):
            return
        self._last_hover_canvas = canvas
        self._last_hover_px = QPointF(float(px.x()), float(px.y()))
        if self._mode == CrosshairMode.FOLLOW_CURSOR:
            self._apply_pixel(canvas, px)

    def pan_drag_moved(
        self,
        canvas: QgsMapCanvas,
        current_px: QPointF,
        _drag_start_px: QPointF,
    ) -> None:
        if not self._enabled or not _alive(canvas):
            return
        self._follow_canvas = canvas
        self._follow_px = QPointF(float(current_px.x()), float(current_px.y()))
        item = self._items.get(canvas)
        if item is not None and _alive(item):
            item.set_screen_position_only(self._follow_px)

    def stationary_drag_moved(
        self,
        canvas: QgsMapCanvas,
        current_px: QPointF,
        drag_start_px: QPointF,
    ) -> None:
        if not self._enabled or not _alive(canvas):
            return
        delta = QPointF(
            float(current_px.x() - drag_start_px.x()),
            float(current_px.y() - drag_start_px.y()),
        )
        for item in self._items.values():
            if _alive(item):
                item.set_stationary_drag_offset(delta)

    def finish_drag(self) -> None:
        if self._mode == CrosshairMode.STATIONARY and self._position is not None:
            src_crs = self._position_crs or self._primary_crs()
            for c, item in list(self._items.items()):
                if not _alive(c) or not _alive(item):
                    continue
                item.set_stationary_drag_offset(None)
                item.set_map_point(transform_point(self._position, src_crs, self._canvas_crs(c)))
        else:
            for item in list(self._items.values()):
                if _alive(item):
                    item.set_stationary_drag_offset(None)

    def cursor_clicked(self, canvas: QgsMapCanvas, px: QPointF) -> None:
        if not self._enabled or not _alive(canvas):
            return
        if self._mode == CrosshairMode.FOLLOW_CURSOR:
            self._apply_pixel(canvas, px)
            return
        map_pt = canvas.getCoordinateTransform().toMapCoordinates(
            int(round(px.x())), int(round(px.y()))
        )
        src_crs = self._canvas_crs(canvas)
        self._set_map_point_all(QgsPointXY(map_pt.x(), map_pt.y()), source_crs=src_crs)
        self._pinned_coordinate = self._emit_live_coordinate(self._position, src_crs)

    def _apply_pixel(self, canvas: QgsMapCanvas, px: QPointF) -> None:
        self._follow_canvas = canvas
        self._follow_px = QPointF(float(px.x()), float(px.y()))
        self._last_hover_canvas = canvas
        self._last_hover_px = QPointF(float(px.x()), float(px.y()))
        map_pt = canvas.getCoordinateTransform().toMapCoordinates(
            int(round(px.x())), int(round(px.y()))
        )
        src_crs = self._canvas_crs(canvas)
        self._position = QgsPointXY(map_pt.x(), map_pt.y())
        self._position_crs = src_crs

        for c, item in list(self._items.items()):
            if not _alive(c) or not _alive(item):
                continue
            if c is canvas:
                item.set_pixel_position(px, map_point=self._position)
            else:
                try:
                    other_pt = transform_point(self._position, src_crs, self._canvas_crs(c))
                    other_px = c.getCoordinateTransform().transform(other_pt)
                    item.set_pixel_position(
                        QPointF(float(other_px.x()), float(other_px.y())),
                        map_point=other_pt,
                    )
                except Exception:
                    item.set_map_point(self._position)

        self._emit_live_coordinate(self._position, src_crs)

    def _set_map_point_all(
        self,
        point: QgsPointXY,
        source_crs: Optional[QgsCoordinateReferenceSystem] = None,
    ) -> None:
        src_crs = source_crs if (source_crs is not None and source_crs.isValid()) else self._primary_crs()
        self._follow_canvas = None
        self._follow_px = None
        self._position = QgsPointXY(point.x(), point.y())
        self._position_crs = src_crs
        for c, item in list(self._items.items()):
            if not _alive(c) or not _alive(item):
                continue
            item.set_map_point(transform_point(self._position, src_crs, self._canvas_crs(c)))

    def _on_canvas_extents_changed(self) -> None:
        canvas = self.sender()
        if not _alive(canvas):
            return
        self._pending_extents_canvas = canvas
        if _alive(self._extents_sync_timer):
            self._extents_sync_timer.start()
        else:
            self._on_coalesced_extents_sync()

    def _on_coalesced_extents_sync(self) -> None:
        canvas = self._pending_extents_canvas
        self._pending_extents_canvas = None
        if not _alive(canvas):
            return
        if self._mode == CrosshairMode.STATIONARY:
            if self._position is not None:
                src_crs = self._position_crs or self._primary_crs()
                for c, item in list(self._items.items()):
                    if not _alive(c) or not _alive(item):
                        continue
                    item.sync_geometry_to_viewport(raise_overlay=False)
                    item.set_stationary_drag_offset(None)
                    item.set_map_point(transform_point(self._position, src_crs, self._canvas_crs(c)))
            else:
                for item in list(self._items.values()):
                    if _alive(item):
                        item.update_position()
            return
        if not self._enabled:
            return
        if self._follow_canvas is None or not _alive(self._follow_canvas) or self._follow_px is None:
            for item in list(self._items.values()):
                if _alive(item):
                    item.update_position()
            return
        for item in list(self._items.values()):
            if _alive(item):
                item.sync_geometry_to_viewport(raise_overlay=False)
        self._apply_pixel(self._follow_canvas, self._follow_px)

    # ------------------------------------------------------------------
    # Mode, Nudge, and Smart Go-To
    # ------------------------------------------------------------------
    def _sync_cursors_for_mode(self) -> None:
        if not self._enabled or self._mode == CrosshairMode.STATIONARY:
            for filt in list(self._filters.values()):
                if _alive(filt):
                    filt._restore_normal_cursor()
            return
        for c, filt in list(self._filters.items()):
            if not _alive(c) or not _alive(filt):
                continue
            if self.should_preserve_cursor(c):
                filt._clear_blank_cursor_if_present()
                continue
            vp = c.viewport() if hasattr(c, "viewport") else None
            hovered = bool(
                (hasattr(c, "underMouse") and c.underMouse())
                or (vp is not None and hasattr(vp, "underMouse") and vp.underMouse())
            )
            if hovered:
                filt._apply_blank_cursor()

    def _resume_live_cursor_tracking(self) -> None:
        if not self._enabled:
            return
        try:
            global_pos = QCursor.pos()
            for canvas in list(self._items.keys()):
                if not _alive(canvas):
                    continue
                vp = canvas.viewport() if hasattr(canvas, "viewport") else None
                target = vp if _alive(vp) else canvas
                if hasattr(target, "underMouse") and target.underMouse():
                    local_pt = target.mapFromGlobal(global_pos)
                    if target.rect().contains(local_pt):
                        self._apply_pixel(canvas, QPointF(float(local_pt.x()), float(local_pt.y())))
                        return
        except Exception:
            pass
        if _alive(self._last_hover_canvas) and self._last_hover_px is not None:
            self._apply_pixel(self._last_hover_canvas, self._last_hover_px)

    def set_mode(self, mode: CrosshairMode | str, *, emit_pin_event: bool = True) -> CrosshairMode:
        resolved = (
            mode
            if isinstance(mode, CrosshairMode)
            else (
                CrosshairMode.STATIONARY
                if "station" in str(mode).lower() or "pin" in str(mode).lower()
                else CrosshairMode.FOLLOW_CURSOR
            )
        )
        if self._mode != resolved:
            self._mode = resolved
            if resolved == CrosshairMode.STATIONARY:
                if self._position is None:
                    for canvas in list(self._items.keys()):
                        if _alive(canvas) and not canvas.extent().isEmpty():
                            self._position = QgsPointXY(canvas.center())
                            self._position_crs = self._canvas_crs(canvas)
                            break
                if self._position is not None:
                    self._set_map_point_all(self._position, source_crs=self._position_crs)
                    pinned = self._emit_live_coordinate(self._position, self._position_crs)
                else:
                    pinned = self._last_coordinate
                self._pinned_coordinate = pinned
                self._sync_cursors_for_mode()
                self.mode_changed.emit(self._mode.value)
                if emit_pin_event and pinned:
                    self.pin_activated.emit(pinned)
            else:
                self._pinned_coordinate = ""
                self._sync_cursors_for_mode()
                self.mode_changed.emit(self._mode.value)
                self._resume_live_cursor_tracking()
        else:
            self._sync_cursors_for_mode()
        return self._mode

    def toggle_mode(self) -> CrosshairMode:
        next_mode = (
            CrosshairMode.STATIONARY
            if self._mode == CrosshairMode.FOLLOW_CURSOR
            else CrosshairMode.FOLLOW_CURSOR
        )
        return self.set_mode(next_mode)

    def nudge_pixels(
        self,
        dx: int,
        dy: int,
        step_meters: Optional[float] = None,
    ) -> Optional[QgsPointXY]:
        if self._position is None:
            for canvas in list(self._items.keys()):
                if _alive(canvas) and not canvas.extent().isEmpty():
                    self._position = QgsPointXY(canvas.center())
                    self._position_crs = self._canvas_crs(canvas)
                    break
        if self._position is None:
            return None

        self.set_mode(CrosshairMode.STATIONARY, emit_pin_event=False)
        src_crs = self._position_crs or self._primary_crs()
        step = float(self._nudge_meters if step_meters is None else step_meters)
        step_x = float(dx) * step
        step_y = float(dy) * step

        if src_crs.isValid() and src_crs.isGeographic():
            wgs = transform_point(self._position, src_crs, get_wgs84_crs())
            zone = max(1, min(60, int(math.floor((wgs.x() + 180.0) / 6.0) + 1)))
            utm_crs = get_utm_crs((32700 + zone) if wgs.y() < 0.0 else (32600 + zone))
            utm_pt = transform_point(self._position, src_crs, utm_crs)
            new_pt = transform_point(
                QgsPointXY(utm_pt.x() + step_x, utm_pt.y() + step_y), utm_crs, src_crs
            )
        else:
            new_pt = QgsPointXY(self._position.x() + step_x, self._position.y() + step_y)

        self._set_map_point_all(new_pt, source_crs=src_crs)
        self._pinned_coordinate = self._emit_live_coordinate(new_pt, src_crs)
        return self._position

    def nudge_up(self) -> Optional[QgsPointXY]:
        return self.nudge_pixels(0, 1)

    def nudge_down(self) -> Optional[QgsPointXY]:
        return self.nudge_pixels(0, -1)

    def nudge_left(self) -> Optional[QgsPointXY]:
        return self.nudge_pixels(-1, 0)

    def nudge_right(self) -> Optional[QgsPointXY]:
        return self.nudge_pixels(1, 0)

    def go_to_coordinate(self, text: str) -> Tuple[bool, str]:
        """Parse any supported coordinate format, pin crosshair, and center all canvases."""
        dest_crs = self._primary_crs()
        try:
            dest_pt, detected_fmt = parse_coordinate_to_point(
                text, preferred_format=self._coord_format, dest_crs=dest_crs
            )
        except Exception as exc:
            return False, str(exc)

        self.set_mode(CrosshairMode.STATIONARY, emit_pin_event=False)
        self._set_map_point_all(dest_pt, source_crs=dest_crs)

        for canvas in list(self._items.keys()):
            if _alive(canvas):
                canvas_pt = transform_point(dest_pt, dest_crs, self._canvas_crs(canvas))
                canvas.setCenter(canvas_pt)
                canvas.refresh()

        formatted = self._emit_live_coordinate(dest_pt, dest_crs)
        self._pinned_coordinate = formatted
        return True, f"Centered ({detected_fmt.value}): {formatted}"
