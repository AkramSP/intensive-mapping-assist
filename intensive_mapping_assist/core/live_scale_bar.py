# -*- coding: utf-8 -*-
"""Adjustable live tick-mark scale bar overlay for intensive mapping."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math
from typing import Dict, List, Optional, Sequence, Tuple

try:
    from qgis.PyQt import sip
    from qgis.PyQt.QtCore import QEvent, QObject, QPointF, QRectF, Qt
    from qgis.PyQt.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPaintEvent, QPen
    from qgis.PyQt.QtWidgets import QWidget
except ImportError:  # pragma: no cover
    from PyQt5 import sip  # type: ignore[no-redef]
    from PyQt5.QtCore import QEvent, QObject, QPointF, QRectF, Qt  # type: ignore[no-redef]
    from PyQt5.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPaintEvent, QPen  # type: ignore[no-redef]
    from PyQt5.QtWidgets import QWidget  # type: ignore[no-redef]

from qgis.core import QgsUnitTypes
from qgis.gui import QgsMapCanvas


def _alive(obj: Optional[QObject]) -> bool:
    if obj is None:
        return False
    try:
        return not sip.isdeleted(obj)
    except Exception:
        return False


class ScaleBarMode(str, Enum):
    AUTO_NICE = "Auto-Nice"
    FIXED_GROUND = "Fixed Ground Length"

    @classmethod
    def from_label(cls, text: str) -> "ScaleBarMode":
        if "fix" in str(text or "").lower():
            return cls.FIXED_GROUND
        return cls.AUTO_NICE


class ScaleBarStyle(str, Enum):
    TICK_MARKS = "Tick Marks (Ruler)"
    L_BRACKET = "L-Bracket (H+V)"
    ALTERNATING_BAR = "Alternating Bar"
    MINIMAL_TICKS = "Minimal Ticks"

    @classmethod
    def from_label(cls, text: str) -> "ScaleBarStyle":
        cleaned = str(text or "").strip().lower()
        for m in cls:
            if m.value.lower() == cleaned or m.name.lower() == cleaned:
                return m
        if "bracket" in cleaned or "h+v" in cleaned:
            return cls.L_BRACKET
        if "alt" in cleaned:
            return cls.ALTERNATING_BAR
        if "min" in cleaned:
            return cls.MINIMAL_TICKS
        return cls.TICK_MARKS


class ScaleBarUnits(str, Enum):
    AUTO_METRIC = "Auto (m/km)"
    METERS = "Meters (m)"
    KILOMETERS = "Kilometers (km)"
    IMPERIAL = "Feet / Miles"
    NAUTICAL = "Nautical Miles"

    @classmethod
    def from_label(cls, text: str) -> "ScaleBarUnits":
        cleaned = str(text or "").strip().lower()
        for m in cls:
            if m.value.lower() == cleaned or m.name.lower() == cleaned:
                return m
        if "naut" in cleaned or cleaned == "nm":
            return cls.NAUTICAL
        if "ft" in cleaned or "feet" in cleaned or "mile" in cleaned or "imp" in cleaned:
            return cls.IMPERIAL
        if "km" in cleaned or "kilo" in cleaned:
            return cls.KILOMETERS
        if cleaned == "m" or "meter" in cleaned:
            return cls.METERS
        return cls.AUTO_METRIC


class ScaleBarPosition(str, Enum):
    BOTTOM_LEFT = "Bottom-Left"
    BOTTOM_RIGHT = "Bottom-Right"
    TOP_LEFT = "Top-Left"
    TOP_RIGHT = "Top-Right"
    BOTTOM_CENTER = "Bottom-Center"

    @classmethod
    def from_label(cls, text: str) -> "ScaleBarPosition":
        cleaned = str(text or "").strip().lower()
        for m in cls:
            if m.value.lower() == cleaned or m.name.lower() == cleaned:
                return m
        return cls.BOTTOM_LEFT


_NICE_STEPS: Tuple[float, ...] = (1.0, 2.0, 2.5, 5.0)
_METERS_PER_FOOT = 0.3048
_METERS_PER_MILE = 1609.344
_METERS_PER_NM = 1852.0


def _pick_nice_value(raw_value: float) -> float:
    """Round ``raw_value`` to the closest pleasant cartographic number (1, 2, 2.5, 5 × 10^n)."""
    if raw_value <= 0.0:
        return 1.0
    exp = math.floor(math.log10(raw_value))
    best_val = raw_value
    best_ratio = float("inf")
    for e in (exp - 1, exp, exp + 1):
        base = 10.0 ** e
        for step in _NICE_STEPS:
            cand = step * base
            ratio = max(cand / raw_value, raw_value / cand)
            if ratio < best_ratio:
                best_ratio = ratio
                best_val = cand
    return best_val


def _format_num(val: float) -> str:
    if abs(val) < 1e-9:
        return "0"
    if abs(val - round(val)) < 1e-6:
        return f"{int(round(val)):,}"
    if val >= 10.0:
        return f"{val:.1f}".rstrip("0").rstrip(".")
    return f"{val:.2f}".rstrip("0").rstrip(".")


def _unit_conversion(units: ScaleBarUnits, approx_meters: float) -> Tuple[float, str]:
    """Return ``(meters_per_unit, unit_label)``."""
    if units == ScaleBarUnits.METERS:
        return 1.0, "m"
    if units == ScaleBarUnits.KILOMETERS:
        return 1000.0, "km"
    if units == ScaleBarUnits.NAUTICAL:
        return _METERS_PER_NM, "NM"
    if units == ScaleBarUnits.IMPERIAL:
        if approx_meters >= _METERS_PER_MILE * 0.5:
            return _METERS_PER_MILE, "mi"
        return _METERS_PER_FOOT, "ft"
    # Auto (m/km)
    if approx_meters >= 1000.0:
        return 1000.0, "km"
    return 1.0, "m"


def meters_per_pixel_for_canvas(canvas: QgsMapCanvas) -> float:
    """Compute ground metres per screen pixel for projected or geographic CRS."""
    if not _alive(canvas):
        return 0.0
    mupp = float(canvas.mapUnitsPerPixel() or 0.0)
    if mupp <= 1e-12:
        return 0.0
    crs = canvas.mapSettings().destinationCrs()
    if not crs.isValid():
        return mupp
    if crs.isGeographic():
        lat = float(canvas.center().y()) if not canvas.extent().isEmpty() else 0.0
        lat = max(-85.0, min(85.0, lat))
        return mupp * (111320.0 * max(0.05, math.cos(math.radians(lat))))
    try:
        factor = float(
            QgsUnitTypes.fromUnitToUnitFactor(crs.mapUnits(), QgsUnitTypes.DistanceMeters)
        )
        if factor > 0.0 and math.isfinite(factor):
            return mupp * factor
    except Exception:
        pass
    return mupp


@dataclass(frozen=True)
class ScaleBarMetrics:
    """Computed geometric and labeling metrics for one render frame."""

    total_px: float
    total_meters: float
    total_unit_value: float
    unit_label: str
    divisions: int
    tick_labels: Tuple[str, ...]
    step_label: str
    clamped_note: str = ""


def compute_scale_bar_metrics(
    mupp_meters: float,
    mode: ScaleBarMode = ScaleBarMode.AUTO_NICE,
    fixed_meters: float = 100.0,
    units: ScaleBarUnits = ScaleBarUnits.AUTO_METRIC,
    divisions: int = 5,
    target_width_px: int = 220,
    max_canvas_width_px: int = 800,
) -> Optional[ScaleBarMetrics]:
    """Compute tick-mark scale bar length and labels for the current resolution."""
    if mupp_meters <= 1e-12 or not math.isfinite(mupp_meters):
        return None
    divs = max(2, min(10, int(divisions)))
    target_w = max(80.0, float(target_width_px))
    max_w = max(120.0, float(max_canvas_width_px) * 0.72)

    clamped_note = ""
    if mode == ScaleBarMode.FIXED_GROUND:
        total_meters = max(0.5, float(fixed_meters))
        total_px = total_meters / mupp_meters
        meters_per_unit, unit_label = _unit_conversion(units, total_meters)
        total_unit_value = total_meters / meters_per_unit
        if total_px > max_w:
            clamped_note = f"Fixed {_format_num(total_unit_value)} {unit_label} (> view)"
            total_px = max_w
        elif total_px < 18.0:
            clamped_note = f"Fixed {_format_num(total_unit_value)} {unit_label} (< 18 px)"
            total_px = 18.0
    else:
        raw_total_meters = mupp_meters * target_w
        meters_per_unit, unit_label = _unit_conversion(units, raw_total_meters)
        raw_step_units = (raw_total_meters / meters_per_unit) / divs
        nice_step_units = _pick_nice_value(raw_step_units)
        total_unit_value = nice_step_units * divs
        total_meters = total_unit_value * meters_per_unit
        # Re-check Auto switch (e.g. 1000 m -> 1 km)
        new_mpu, new_label = _unit_conversion(units, total_meters)
        if new_label != unit_label:
            meters_per_unit, unit_label = new_mpu, new_label
            total_unit_value = total_meters / meters_per_unit
        total_px = total_meters / mupp_meters
        # Ensure it never exceeds max canvas fraction
        if total_px > max_w and nice_step_units > 0:
            total_unit_value *= 0.5
            total_meters = total_unit_value * meters_per_unit
            total_px = total_meters / mupp_meters

    step_val = total_unit_value / divs
    labels: List[str] = []
    for i in range(divs + 1):
        val = step_val * i
        if i == 0:
            labels.append("0")
        elif i == divs:
            labels.append(f"{_format_num(val)} {unit_label}")
        else:
            labels.append(_format_num(val))
    step_label = f"tick = {_format_num(step_val)} {unit_label}"

    return ScaleBarMetrics(
        total_px=float(total_px),
        total_meters=float(total_meters),
        total_unit_value=float(total_unit_value),
        unit_label=unit_label,
        divisions=divs,
        tick_labels=tuple(labels),
        step_label=step_label,
        clamped_note=clamped_note,
    )


def _luminance(color: QColor) -> float:
    return 0.299 * color.redF() + 0.587 * color.greenF() + 0.114 * color.blueF()


class LiveScaleBarOverlay(QWidget):
    """Transparent viewport widget drawing an adjustable live tick-mark scale bar."""

    MARGIN_PX: float = 14.0

    def __init__(self, canvas: QgsMapCanvas) -> None:
        vp = canvas.viewport() if _alive(canvas) else None
        super().__init__(vp if vp is not None else canvas)
        self._canvas: QgsMapCanvas = canvas
        self._mode: ScaleBarMode = ScaleBarMode.AUTO_NICE
        self._fixed_meters: float = 100.0
        self._units: ScaleBarUnits = ScaleBarUnits.AUTO_METRIC
        self._divisions: int = 5
        self._minor_ticks: bool = True
        self._style: ScaleBarStyle = ScaleBarStyle.TICK_MARKS
        self._position: ScaleBarPosition = ScaleBarPosition.BOTTOM_LEFT
        self._target_width_px: int = 220
        self._color: QColor = QColor("#FFFFFF")
        self._opacity: int = 92
        self._backdrop: bool = True
        self._last_metrics: Optional[ScaleBarMetrics] = None
        self._override_mupp: Optional[float] = None

        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.sync_geometry_to_viewport(raise_overlay=True)
        self.show()

    @property
    def last_metrics(self) -> Optional[ScaleBarMetrics]:
        return self._last_metrics

    def set_override_mupp(self, mupp_meters: Optional[float]) -> None:
        """Override metres-per-pixel for deterministic testing / screenshots."""
        self._override_mupp = mupp_meters
        self.update()

    def configure(
        self,
        *,
        mode: ScaleBarMode | str,
        fixed_meters: float,
        units: ScaleBarUnits | str,
        divisions: int,
        minor_ticks: bool,
        style: ScaleBarStyle | str,
        position: ScaleBarPosition | str,
        target_width_px: int,
        color: QColor | str,
        opacity: int,
        backdrop: bool,
    ) -> None:
        self._mode = mode if isinstance(mode, ScaleBarMode) else ScaleBarMode.from_label(mode)
        self._fixed_meters = max(1.0, float(fixed_meters))
        self._units = units if isinstance(units, ScaleBarUnits) else ScaleBarUnits.from_label(units)
        self._divisions = max(2, min(10, int(divisions)))
        self._minor_ticks = bool(minor_ticks)
        self._style = style if isinstance(style, ScaleBarStyle) else ScaleBarStyle.from_label(style)
        self._position = (
            position if isinstance(position, ScaleBarPosition) else ScaleBarPosition.from_label(position)
        )
        self._target_width_px = max(100, min(420, int(target_width_px)))
        c = QColor(color) if isinstance(color, str) else QColor(color)
        self._color = c if c.isValid() else QColor("#FFFFFF")
        self._opacity = max(30, min(100, int(opacity)))
        self._backdrop = bool(backdrop)
        self.update()

    def sync_geometry_to_viewport(self, *, raise_overlay: bool = False) -> None:
        if not _alive(self) or not _alive(self._canvas):
            return
        vp = self._canvas.viewport()
        w = max(1, vp.width() if vp is not None else self._canvas.width())
        h = max(1, vp.height() if vp is not None else self._canvas.height())
        changed = self.width() != w or self.height() != h or self.x() != 0 or self.y() != 0
        if changed:
            self.setGeometry(0, 0, w, h)
        if changed or raise_overlay:
            self.raise_()

    def paintEvent(self, event: QPaintEvent) -> None:  # type: ignore[override]
        painter = QPainter(self)
        self.paint(painter, force=False)
        painter.end()

    def paint(self, painter: QPainter, *, force: bool = False) -> None:
        if not force and not self.isVisible():
            return
        mupp = (
            self._override_mupp
            if self._override_mupp is not None
            else meters_per_pixel_for_canvas(self._canvas)
        )
        metrics = compute_scale_bar_metrics(
            mupp_meters=mupp,
            mode=self._mode,
            fixed_meters=self._fixed_meters,
            units=self._units,
            divisions=self._divisions,
            target_width_px=self._target_width_px,
            max_canvas_width_px=max(120, self.width()),
        )
        self._last_metrics = metrics
        if metrics is None:
            return

        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)

        alpha = int(round(255 * (self._opacity / 100.0)))
        fg = QColor(self._color)
        fg.setAlpha(alpha)
        halo_rgb = QColor("#0F172A") if _luminance(self._color) > 0.45 else QColor("#FFFFFF")
        halo = QColor(halo_rgb)
        halo.setAlpha(int(alpha * 0.85))

        font = QFont("Consolas", 8)
        font.setStyleHint(QFont.SansSerif)
        font.setBold(True)
        painter.setFont(font)
        fm = QFontMetricsF(font)

        bar_len = metrics.total_px
        major_h = 10.0
        minor_h = 5.0
        label_h = fm.height()
        pad_x = 12.0
        pad_y = 7.0

        extra_v_guide = 0.0
        if self._style == ScaleBarStyle.L_BRACKET:
            max_v = max(48.0, min(self.height() * 0.42, 160.0))
            extra_v_guide = min(bar_len, max_v)

        box_w = bar_len + pad_x * 2.0 + max(18.0, fm.horizontalAdvance(metrics.tick_labels[-1]) * 0.45)
        box_h = major_h + label_h + pad_y * 2.0 + (12.0 if metrics.step_label else 0.0) + extra_v_guide

        if self._style == ScaleBarStyle.MINIMAL_TICKS:
            box_h = major_h + label_h + pad_y * 2.0 + 2.0

        # Position box on viewport
        vw = float(max(1, self.width()))
        vh = float(max(1, self.height()))
        m = self.MARGIN_PX
        if self._position == ScaleBarPosition.BOTTOM_LEFT:
            bx, by = m, vh - box_h - m
        elif self._position == ScaleBarPosition.BOTTOM_RIGHT:
            bx, by = vw - box_w - m, vh - box_h - m
        elif self._position == ScaleBarPosition.TOP_LEFT:
            bx, by = m, m
        elif self._position == ScaleBarPosition.TOP_RIGHT:
            bx, by = vw - box_w - m, m
        else:  # BOTTOM_CENTER
            bx, by = (vw - box_w) * 0.5, vh - box_h - m
        bx = max(4.0, min(vw - box_w - 4.0, bx))
        by = max(4.0, min(vh - box_h - 4.0, by))

        if self._backdrop:
            bg = QColor("#0F172A") if _luminance(self._color) > 0.45 else QColor("#F8FAFC")
            bg.setAlpha(int(round(160 * (self._opacity / 100.0))))
            border = QColor(halo_rgb)
            border.setAlpha(int(round(90 * (self._opacity / 100.0))))
            painter.setBrush(bg)
            painter.setPen(QPen(border, 1.0))
            painter.drawRoundedRect(QRectF(bx, by, box_w, box_h), 6.0, 6.0)

        x0 = bx + pad_x
        x1 = x0 + bar_len
        base_y = by + box_h - pad_y - label_h + 1.0

        def _draw_line_with_halo(p1: QPointF, p2: QPointF, width: float) -> None:
            painter.setPen(QPen(halo, width + 2.2, Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(p1, p2)
            painter.setPen(QPen(fg, width, Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(p1, p2)

        def _draw_text_halo(tx: float, ty: float, text: str) -> None:
            painter.setPen(halo)
            for ox, oy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                painter.drawText(QPointF(tx + ox, ty + oy), text)
            painter.setPen(fg)
            painter.drawText(QPointF(tx, ty), text)

        step_px = bar_len / metrics.divisions

        if self._style == ScaleBarStyle.ALTERNATING_BAR:
            bar_h = 7.0
            top_y = base_y - bar_h
            # Halo border
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(halo, 3.0))
            painter.drawRect(QRectF(x0, top_y, bar_len, bar_h))
            for i in range(metrics.divisions):
                seg = QRectF(x0 + i * step_px, top_y, step_px, bar_h)
                if i % 2 == 0:
                    painter.setBrush(fg)
                else:
                    painter.setBrush(QColor(halo_rgb.red(), halo_rgb.green(), halo_rgb.blue(), int(alpha * 0.45)))
                painter.setPen(QPen(fg, 1.0))
                painter.drawRect(seg)
            # Subtle ticks above segments
            for i in range(metrics.divisions + 1):
                tx = x0 + i * step_px
                _draw_line_with_halo(QPointF(tx, top_y - 3.5), QPointF(tx, top_y), 1.4)
        else:
            # Horizontal baseline + ticks
            _draw_line_with_halo(QPointF(x0, base_y), QPointF(x1, base_y), 2.2)
            for i in range(metrics.divisions + 1):
                tx = x0 + i * step_px
                tick_len = major_h if i in (0, metrics.divisions) else (major_h * 0.8)
                _draw_line_with_halo(QPointF(tx, base_y - tick_len), QPointF(tx, base_y), 2.0)
                if self._minor_ticks and i < metrics.divisions and step_px >= 22.0:
                    mx = tx + step_px * 0.5
                    _draw_line_with_halo(QPointF(mx, base_y - minor_h), QPointF(mx, base_y), 1.3)

            # Vertical L-Bracket guide (same ground scale!)
            if self._style == ScaleBarStyle.L_BRACKET and extra_v_guide > 10.0:
                v_top_y = base_y - extra_v_guide
                _draw_line_with_halo(QPointF(x0, v_top_y), QPointF(x0, base_y), 2.2)
                v_step_px = step_px
                k = 1
                while v_step_px * k <= extra_v_guide + 0.5:
                    ty = base_y - v_step_px * k
                    _draw_line_with_halo(QPointF(x0, ty), QPointF(x0 + major_h * 0.8, ty), 1.8)
                    if self._minor_ticks and v_step_px >= 22.0:
                        my = ty + v_step_px * 0.5
                        if my < base_y - 2.0:
                            _draw_line_with_halo(QPointF(x0, my), QPointF(x0 + minor_h, my), 1.2)
                    k += 1
                # Label top of vertical axis with actual vertical ground distance
                v_ground_m = extra_v_guide * mupp
                mpu = metrics.total_meters / max(1e-9, metrics.total_unit_value)
                v_label = f"{_format_num(v_ground_m / mpu)} {metrics.unit_label}"
                _draw_text_halo(x0 + major_h + 4.0, v_top_y + fm.ascent() * 0.45, v_label)

        # Tick numeric labels along baseline (auto-skip crowded middle ticks)
        text_y = base_y + fm.ascent() + 2.0
        if self._style == ScaleBarStyle.MINIMAL_TICKS:
            _draw_text_halo(x0 - 2.0, text_y, metrics.tick_labels[0])
            end_lbl = metrics.tick_labels[-1]
            _draw_text_halo(x1 - fm.horizontalAdvance(end_lbl) + 6.0, text_y, end_lbl)
        else:
            last_right = -1e9
            for i, lbl in enumerate(metrics.tick_labels):
                tx = x0 + i * step_px
                lw = fm.horizontalAdvance(lbl)
                draw_x = tx if i == 0 else (tx - lw + 6.0 if i == metrics.divisions else tx - lw * 0.5)
                if i not in (0, metrics.divisions) and draw_x < last_right + 8.0:
                    continue
                if i not in (0, metrics.divisions):
                    end_w = fm.horizontalAdvance(metrics.tick_labels[-1])
                    if draw_x + lw > (x1 - end_w + 2.0):
                        continue
                _draw_text_halo(draw_x, text_y, lbl)
                last_right = draw_x + lw

            # Compact header badge showing tick step or clamped fixed note
            header_text = metrics.clamped_note or metrics.step_label
            if header_text:
                hy = by + pad_y + fm.ascent() - 2.0
                if self._style == ScaleBarStyle.L_BRACKET:
                    hx = x1 - fm.horizontalAdvance(header_text)
                else:
                    hx = x0
                small_font = QFont(font)
                small_font.setPointSizeF(7.5)
                small_font.setBold(False)
                painter.setFont(small_font)
                _draw_text_halo(max(bx + pad_x, hx), hy, header_text)

        painter.restore()


class LiveScaleBarManager(QObject):
    """Attaches and updates ``LiveScaleBarOverlay`` widgets on one or all canvases."""

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._enabled: bool = True
        self._all_canvases: bool = False
        self._config: Dict[str, object] = {
            "mode": ScaleBarMode.AUTO_NICE,
            "fixed_meters": 100.0,
            "units": ScaleBarUnits.AUTO_METRIC,
            "divisions": 5,
            "minor_ticks": True,
            "style": ScaleBarStyle.TICK_MARKS,
            "position": ScaleBarPosition.BOTTOM_LEFT,
            "target_width_px": 220,
            "color": "#FFFFFF",
            "opacity": 92,
            "backdrop": True,
        }
        self._overlays: Dict[QgsMapCanvas, LiveScaleBarOverlay] = {}
        self._filters: Dict[QgsMapCanvas, _ScaleBarResizeFilter] = {}

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def show_on_all_canvases(self) -> bool:
        return self._all_canvases

    @property
    def overlays(self) -> List[LiveScaleBarOverlay]:
        return [o for o in self._overlays.values() if _alive(o)]

    def get_overlay(self, canvas: QgsMapCanvas) -> Optional[LiveScaleBarOverlay]:
        ov = self._overlays.get(canvas)
        return ov if _alive(ov) else None

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        for ov in list(self._overlays.values()):
            if _alive(ov):
                if self._enabled:
                    ov.sync_geometry_to_viewport(raise_overlay=True)
                    ov.show()
                    ov.update()
                else:
                    ov.hide()

    def apply_settings(self, settings: object) -> None:
        """Apply fields from a ``PluginSettings`` instance."""
        self._enabled = bool(getattr(settings, "scale_bar_enabled", True))
        self._all_canvases = bool(getattr(settings, "scale_bar_all_canvases", False))
        self._config = {
            "mode": getattr(settings, "scale_bar_mode", "Auto-Nice"),
            "fixed_meters": float(getattr(settings, "scale_bar_fixed_meters", 100.0)),
            "units": getattr(settings, "scale_bar_units", "Auto (m/km)"),
            "divisions": int(getattr(settings, "scale_bar_divisions", 5)),
            "minor_ticks": bool(getattr(settings, "scale_bar_minor_ticks", True)),
            "style": getattr(settings, "scale_bar_style", "Tick Marks (Ruler)"),
            "position": getattr(settings, "scale_bar_position", "Bottom-Left"),
            "target_width_px": int(getattr(settings, "scale_bar_target_width_px", 220)),
            "color": str(getattr(settings, "scale_bar_color", "#FFFFFF")),
            "opacity": int(getattr(settings, "scale_bar_opacity", 92)),
            "backdrop": bool(getattr(settings, "scale_bar_backdrop", True)),
        }
        for ov in list(self._overlays.values()):
            if _alive(ov):
                ov.configure(**self._config)  # type: ignore[arg-type]
                ov.setVisible(self._enabled)

    def sync_canvases(
        self,
        canvases: Sequence[QgsMapCanvas],
        primary_canvas: Optional[QgsMapCanvas] = None,
    ) -> None:
        alive_canvases = [c for c in canvases if _alive(c)]
        if self._all_canvases:
            desired = alive_canvases
        elif _alive(primary_canvas):
            desired = [primary_canvas]
        elif alive_canvases:
            desired = [alive_canvases[0]]
        else:
            desired = []

        desired_set = set(desired)
        for existing in list(self._overlays.keys()):
            if not _alive(existing) or existing not in desired_set:
                self.detach_canvas(existing)

        for c in desired:
            if c not in self._overlays or not _alive(self._overlays[c]):
                self.attach_canvas(c)
            else:
                ov = self._overlays[c]
                ov.configure(**self._config)  # type: ignore[arg-type]
                ov.sync_geometry_to_viewport(raise_overlay=False)
                ov.setVisible(self._enabled)

    def attach_canvas(self, canvas: QgsMapCanvas) -> LiveScaleBarOverlay:
        existing = self._overlays.get(canvas)
        if existing is not None and _alive(existing):
            return existing
        ov = LiveScaleBarOverlay(canvas)
        ov.configure(**self._config)  # type: ignore[arg-type]
        ov.setVisible(self._enabled)
        self._overlays[canvas] = ov

        filt = _ScaleBarResizeFilter(canvas, ov)
        canvas.installEventFilter(filt)
        vp = canvas.viewport()
        if vp is not None:
            vp.installEventFilter(filt)
        self._filters[canvas] = filt

        canvas.extentsChanged.connect(self._on_canvas_changed)
        canvas.scaleChanged.connect(self._on_canvas_changed)
        canvas.destroyed.connect(self._on_canvas_destroyed)
        return ov

    def detach_canvas(self, canvas: QgsMapCanvas) -> None:
        filt = self._filters.pop(canvas, None)
        ov = self._overlays.pop(canvas, None)
        if _alive(canvas):
            if filt is not None and _alive(filt):
                try:
                    canvas.removeEventFilter(filt)
                    vp = canvas.viewport()
                    if vp is not None:
                        vp.removeEventFilter(filt)
                except Exception:
                    pass
            for sig in (canvas.extentsChanged, canvas.scaleChanged):
                try:
                    sig.disconnect(self._on_canvas_changed)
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
        if ov is not None and _alive(ov):
            try:
                ov.hide()
                ov.setParent(None)
                ov.deleteLater()
            except Exception:
                pass

    def detach_all(self) -> None:
        for canvas in list(set(self._overlays.keys()) | set(self._filters.keys())):
            self.detach_canvas(canvas)
        self._overlays.clear()
        self._filters.clear()

    def _on_canvas_changed(self, *_args: object) -> None:
        canvas = self.sender()
        if not _alive(canvas):
            return
        ov = self._overlays.get(canvas)
        if _alive(ov) and self._enabled:
            ov.sync_geometry_to_viewport(raise_overlay=False)
            ov.update()

    def _on_canvas_destroyed(self, _obj: Optional[QObject] = None) -> None:
        for canvas in list(set(self._overlays.keys()) | set(self._filters.keys())):
            if not _alive(canvas):
                self.detach_canvas(canvas)


class _ScaleBarResizeFilter(QObject):
    def __init__(self, canvas: QgsMapCanvas, overlay: LiveScaleBarOverlay) -> None:
        super().__init__(canvas)
        self._overlay = overlay

    def eventFilter(self, _watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Resize and _alive(self._overlay):
            self._overlay.sync_geometry_to_viewport(raise_overlay=True)
            self._overlay.update()
        return False
