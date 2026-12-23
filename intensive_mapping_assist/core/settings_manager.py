# -*- coding: utf-8 -*-
"""Unified QgsSettings persistence, hotkey defaults, and dock state manager."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from typing import Any, Dict, List, Mapping, Optional, Tuple

try:
    from qgis.PyQt.QtCore import QByteArray, QObject, Qt, pyqtSignal
    from qgis.PyQt.QtGui import QKeySequence
    from qgis.PyQt.QtWidgets import QDockWidget, QMainWindow
except ImportError:  # pragma: no cover
    from PyQt5.QtCore import QByteArray, QObject, Qt, pyqtSignal  # type: ignore[no-redef]
    from PyQt5.QtGui import QKeySequence  # type: ignore[no-redef]
    from PyQt5.QtWidgets import QDockWidget, QMainWindow  # type: ignore[no-redef]

try:
    from qgis.core import QgsSettings
except ImportError:  # pragma: no cover
    from qgis.PyQt.QtCore import QSettings as QgsSettings  # type: ignore[no-redef]


SETTINGS_PREFIX: str = "intensive_mapping_assist"
COORDINATE_HISTORY_KEY: str = f"{SETTINGS_PREFIX}/coord_history"
COORDINATE_HISTORY_MAX_ITEMS: int = 5

DEFAULT_SCALE_PRESETS: Tuple[int, ...] = (
    500,
    1000,
    2500,
    5000,
    10000,
    15000,
    20000,
    25000,
    50000,
    100000,
    250000,
)

COORD_FORMAT_OPTIONS: Tuple[str, ...] = (
    "MGRS",
    "Lat/Lon DD",
    "Lat/Lon DMS",
    "UTM",
    "Plus Codes",
)

CROSSHAIR_STYLE_OPTIONS: Tuple[str, ...] = (
    "Center-Gap Reticle",
    "Classic Solid",
    "Reference Box",
    "Dashed",
)

SCALE_BAR_MODE_OPTIONS: Tuple[str, ...] = (
    "Auto-Nice",
    "Fixed Ground Length",
)

SCALE_BAR_STYLE_OPTIONS: Tuple[str, ...] = (
    "Tick Marks (Ruler)",
    "L-Bracket (H+V)",
    "Alternating Bar",
    "Minimal Ticks",
)

SCALE_BAR_UNIT_OPTIONS: Tuple[str, ...] = (
    "Auto (m/km)",
    "Meters (m)",
    "Kilometers (km)",
    "Feet / Miles",
    "Nautical Miles",
)

SCALE_BAR_POSITION_OPTIONS: Tuple[str, ...] = (
    "Bottom-Left",
    "Bottom-Right",
    "Top-Left",
    "Top-Right",
    "Bottom-Center",
)

SAVE_REMINDER_MODES: Tuple[str, ...] = (
    "canvas_message",
    "popup",
)

# Ordered hotkey action specifications: (action_id, label, default_shortcut, description)
HOTKEY_ACTION_SPECS: Tuple[Tuple[str, str, str, str], ...] = (
    ("pin_crosshair", "Pin / Unpin Crosshair", "`", "Lock or unlock the synchronized crosshair and auto-copy coordinate."),
    ("toggle_crosshair", "Toggle Crosshair", "Alt+Shift+C", "Show or hide the crosshair overlay across map views."),
    ("copy_coordinate", "Copy Live Coordinate", "Alt+Shift+X", "Copy the current coordinate readout to clipboard and history."),
    ("cycle_coord_format", "Cycle Coordinate Format", "Alt+Shift+F", "Cycle through MGRS, DD, DMS, UTM, and Plus Codes."),
    ("toggle_lock_split", "Toggle Lock 50/50 Split", "Alt+Shift+S", "Balance and lock two docked map views at equal 50/50 width."),
    ("toggle_hide_headers", "Toggle Hide Map Headers", "Alt+Shift+H", "Hide or restore dock title bars on any docked map view."),
    ("toggle_lock_scale", "Toggle Lock Scale", "Alt+Shift+L", "Lock or unlock the active map scale."),
    ("toggle_scale_bar", "Toggle Live Scale Bar", "Alt+Shift+R", "Show or hide the adjustable live tick-mark scale bar overlay."),
    ("toggle_break_timer", "Start / Pause Break Timer", "Alt+Shift+T", "Start or pause the ergonomic break reminder timer."),
    ("trigger_save_reminder", "Trigger Save Reminder Check", "Alt+Shift+V", "Open the save reminder or save prompt immediately."),
    ("nudge_up", "Nudge Crosshair North", "Alt+Shift+Up", "Shift pinned crosshair north by configured nudge meters."),
    ("nudge_down", "Nudge Crosshair South", "Alt+Shift+Down", "Shift pinned crosshair south by configured nudge meters."),
    ("nudge_left", "Nudge Crosshair West", "Alt+Shift+Left", "Shift pinned crosshair west by configured nudge meters."),
    ("nudge_right", "Nudge Crosshair East", "Alt+Shift+Right", "Shift pinned crosshair east by configured nudge meters."),
)

DEFAULT_HOTKEYS: Dict[str, str] = {
    action_id: default_seq for action_id, _label, default_seq, _desc in HOTKEY_ACTION_SPECS
}

# Common default QGIS shortcuts used purely for non-blocking conflict warnings in Settings
QGIS_COMMON_SHORTCUTS: Dict[str, str] = {
    "ctrl+n": "New Project",
    "ctrl+o": "Open Project",
    "ctrl+s": "Save Project",
    "ctrl+shift+s": "Save Project As",
    "ctrl+p": "New Print Layout",
    "ctrl+q": "Quit QGIS",
    "ctrl+z": "Undo",
    "ctrl+y": "Redo",
    "ctrl+shift+z": "Redo",
    "ctrl+c": "Copy Features",
    "ctrl+x": "Cut Features",
    "ctrl+v": "Paste Features",
    "ctrl+a": "Select All",
    "ctrl+m": "New Map View",
    "ctrl+shift+m": "New 3D Map View",
    "ctrl+f": "Zoom Full / Find",
    "ctrl+shift+f": "Toggle Fullscreen",
    "ctrl+l": "Open Data Source Manager",
    "ctrl+shift+c": "Create Layer",
    "ctrl+shift+v": "Add Vector Layer",
    "ctrl+shift+r": "Add Raster Layer",
    "ctrl+alt+p": "Processing Toolbox",
    "ctrl+alt+k": "Python Console",
    "f5": "Refresh Map",
    "f6": "Open Attribute Table",
    "f11": "Toggle Fullscreen",
    "f12": "Debugging / Development Tools",
    "delete": "Delete Selected Features",
    "escape": "Cancel Current Action",
}


def normalize_shortcut(raw: Any) -> str:
    """Normalize a QKeySequence string into portable text (empty string if blank)."""
    text = str(raw or "").strip()
    if not text:
        return ""
    seq = QKeySequence(text)
    if seq.isEmpty():
        return text
    return seq.toString(QKeySequence.PortableText).strip()


def canonical_shortcut_key(shortcut: str) -> str:
    """Return a whitespace-free lowercase comparison key for duplicate checks."""
    return normalize_shortcut(shortcut).replace(" ", "").lower()


def normalize_hotkeys(raw_map: Optional[Mapping[str, Any]]) -> Dict[str, str]:
    """Return a complete hotkey dict keyed by all known action IDs."""
    result: Dict[str, str] = dict(DEFAULT_HOTKEYS)
    if isinstance(raw_map, Mapping):
        for action_id, _label, _default, _desc in HOTKEY_ACTION_SPECS:
            if action_id in raw_map:
                result[action_id] = normalize_shortcut(raw_map[action_id])
    return result


def normalize_scale_presets(raw: Any) -> List[int]:
    """Validate and sort positive integer scale presets."""
    values: List[int] = []
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                raw = parsed
        except Exception:
            raw = [part.strip() for part in raw.split(",") if part.strip()]

    if isinstance(raw, (list, tuple)):
        seen: set[int] = set()
        for item in raw:
            try:
                num = int(round(float(str(item).replace("1:", "").replace(",", "").strip())))
            except (TypeError, ValueError):
                continue
            if 10 <= num <= 100_000_000 and num not in seen:
                seen.add(num)
                values.append(num)
    if not values:
        return list(DEFAULT_SCALE_PRESETS)
    values.sort()
    return values


def _to_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    return default


def _to_int(value: Any, default: int, lo: int, hi: int) -> int:
    try:
        parsed = int(round(float(value)))
    except (TypeError, ValueError):
        parsed = default
    return max(lo, min(hi, parsed))


def _to_float(value: Any, default: float, lo: float, hi: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        parsed = default
    return max(lo, min(hi, parsed))


def _to_choice(value: Any, options: Tuple[str, ...], default: str) -> str:
    cleaned = str(value or "").strip()
    if cleaned in options:
        return cleaned
    lowered = cleaned.lower()
    for opt in options:
        if opt.lower() == lowered:
            return opt
    return default


@dataclass
class PluginSettings:
    """Complete settings snapshot for Intensive Mapping Assist."""

    # Viewport & Scale
    lock_split_enabled: bool = False
    hide_map_headers: bool = False
    hide_native_map_toolbar: bool = True
    scale_lock_enabled: bool = False
    scale_value: float = 10000.0
    scale_presets: List[int] = field(default_factory=lambda: list(DEFAULT_SCALE_PRESETS))

    # Crosshair & Coordinates
    crosshair_enabled: bool = True
    crosshair_style: str = "Center-Gap Reticle"
    crosshair_color: str = "Cyan"
    crosshair_line_width: int = 1
    crosshair_box_meters: float = 10.0
    crosshair_nudge_meters: float = 10.0
    crosshair_preserve_tool_cursor: bool = True
    crosshair_auto_copy_on_pin: bool = True
    coord_format: str = "MGRS"
    dd_precision: int = 6

    # Live Scale Bar
    scale_bar_enabled: bool = True
    scale_bar_mode: str = "Auto-Nice"
    scale_bar_fixed_meters: float = 100.0
    scale_bar_units: str = "Auto (m/km)"
    scale_bar_divisions: int = 5
    scale_bar_minor_ticks: bool = True
    scale_bar_style: str = "Tick Marks (Ruler)"
    scale_bar_position: str = "Bottom-Left"
    scale_bar_target_width_px: int = 220
    scale_bar_color: str = "#FFFFFF"
    scale_bar_opacity: int = 92
    scale_bar_backdrop: bool = True
    scale_bar_all_canvases: bool = False

    # Break Timer & Avatars
    break_interval_minutes: int = 30
    break_snooze_minutes: int = 5
    break_auto_popup: bool = True
    break_auto_pause_minimize: bool = True
    avatar_theme: str = "rotate"
    custom_avatar_path: str = ""

    # Project Save Reminder
    save_reminder_enabled: bool = True
    save_reminder_interval_minutes: int = 15
    save_reminder_snooze_minutes: int = 5
    save_reminder_mode: str = "canvas_message"
    save_reminder_only_when_dirty: bool = True

    # Hotkeys
    hotkeys: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_HOTKEYS))

    def to_dict(self) -> Dict[str, Any]:
        """Serialize settings to a JSON-compatible dictionary."""
        return {
            "lock_split_enabled": bool(self.lock_split_enabled),
            "hide_map_headers": bool(self.hide_map_headers),
            "hide_native_map_toolbar": bool(self.hide_native_map_toolbar),
            "scale_lock_enabled": bool(self.scale_lock_enabled),
            "scale_value": float(self.scale_value),
            "scale_presets": normalize_scale_presets(self.scale_presets),
            "crosshair_enabled": bool(self.crosshair_enabled),
            "crosshair_style": self.crosshair_style,
            "crosshair_color": self.crosshair_color,
            "crosshair_line_width": int(self.crosshair_line_width),
            "crosshair_box_meters": float(self.crosshair_box_meters),
            "crosshair_nudge_meters": float(self.crosshair_nudge_meters),
            "crosshair_preserve_tool_cursor": bool(self.crosshair_preserve_tool_cursor),
            "crosshair_auto_copy_on_pin": bool(self.crosshair_auto_copy_on_pin),
            "coord_format": self.coord_format,
            "dd_precision": int(self.dd_precision),
            "scale_bar_enabled": bool(self.scale_bar_enabled),
            "scale_bar_mode": self.scale_bar_mode,
            "scale_bar_fixed_meters": float(self.scale_bar_fixed_meters),
            "scale_bar_units": self.scale_bar_units,
            "scale_bar_divisions": int(self.scale_bar_divisions),
            "scale_bar_minor_ticks": bool(self.scale_bar_minor_ticks),
            "scale_bar_style": self.scale_bar_style,
            "scale_bar_position": self.scale_bar_position,
            "scale_bar_target_width_px": int(self.scale_bar_target_width_px),
            "scale_bar_color": str(self.scale_bar_color),
            "scale_bar_opacity": int(self.scale_bar_opacity),
            "scale_bar_backdrop": bool(self.scale_bar_backdrop),
            "scale_bar_all_canvases": bool(self.scale_bar_all_canvases),
            "break_interval_minutes": int(self.break_interval_minutes),
            "break_snooze_minutes": int(self.break_snooze_minutes),
            "break_auto_popup": bool(self.break_auto_popup),
            "break_auto_pause_minimize": bool(self.break_auto_pause_minimize),
            "avatar_theme": str(self.avatar_theme),
            "custom_avatar_path": str(self.custom_avatar_path),
            "save_reminder_enabled": bool(self.save_reminder_enabled),
            "save_reminder_interval_minutes": int(self.save_reminder_interval_minutes),
            "save_reminder_snooze_minutes": int(self.save_reminder_snooze_minutes),
            "save_reminder_mode": self.save_reminder_mode,
            "save_reminder_only_when_dirty": bool(self.save_reminder_only_when_dirty),
            "hotkeys": normalize_hotkeys(self.hotkeys),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PluginSettings":
        """Deserialize and safely clamp values from a dictionary."""
        return cls(
            lock_split_enabled=_to_bool(data.get("lock_split_enabled"), False),
            hide_map_headers=_to_bool(data.get("hide_map_headers"), False),
            hide_native_map_toolbar=_to_bool(data.get("hide_native_map_toolbar"), True),
            scale_lock_enabled=_to_bool(data.get("scale_lock_enabled"), False),
            scale_value=_to_float(data.get("scale_value"), 10000.0, 10.0, 100_000_000.0),
            scale_presets=normalize_scale_presets(data.get("scale_presets")),
            crosshair_enabled=_to_bool(data.get("crosshair_enabled"), True),
            crosshair_style=_to_choice(
                data.get("crosshair_style"), CROSSHAIR_STYLE_OPTIONS, "Center-Gap Reticle"
            ),
            crosshair_color=str(data.get("crosshair_color") or "Cyan").strip() or "Cyan",
            crosshair_line_width=_to_int(data.get("crosshair_line_width"), 1, 1, 3),
            crosshair_box_meters=_to_float(data.get("crosshair_box_meters"), 10.0, 1.0, 10000.0),
            crosshair_nudge_meters=_to_float(data.get("crosshair_nudge_meters"), 10.0, 0.1, 50000.0),
            crosshair_preserve_tool_cursor=_to_bool(
                data.get("crosshair_preserve_tool_cursor"), True
            ),
            crosshair_auto_copy_on_pin=_to_bool(data.get("crosshair_auto_copy_on_pin"), True),
            coord_format=_to_choice(data.get("coord_format"), COORD_FORMAT_OPTIONS, "MGRS"),
            dd_precision=_to_int(data.get("dd_precision"), 6, 3, 8),
            scale_bar_enabled=_to_bool(data.get("scale_bar_enabled"), True),
            scale_bar_mode=_to_choice(
                data.get("scale_bar_mode"), SCALE_BAR_MODE_OPTIONS, "Auto-Nice"
            ),
            scale_bar_fixed_meters=_to_float(
                data.get("scale_bar_fixed_meters"), 100.0, 1.0, 1_000_000.0
            ),
            scale_bar_units=_to_choice(
                data.get("scale_bar_units"), SCALE_BAR_UNIT_OPTIONS, "Auto (m/km)"
            ),
            scale_bar_divisions=_to_int(data.get("scale_bar_divisions"), 5, 2, 10),
            scale_bar_minor_ticks=_to_bool(data.get("scale_bar_minor_ticks"), True),
            scale_bar_style=_to_choice(
                data.get("scale_bar_style"), SCALE_BAR_STYLE_OPTIONS, "Tick Marks (Ruler)"
            ),
            scale_bar_position=_to_choice(
                data.get("scale_bar_position"), SCALE_BAR_POSITION_OPTIONS, "Bottom-Left"
            ),
            scale_bar_target_width_px=_to_int(
                data.get("scale_bar_target_width_px"), 220, 100, 420
            ),
            scale_bar_color=str(data.get("scale_bar_color") or "#FFFFFF").strip() or "#FFFFFF",
            scale_bar_opacity=_to_int(data.get("scale_bar_opacity"), 92, 30, 100),
            scale_bar_backdrop=_to_bool(data.get("scale_bar_backdrop"), True),
            scale_bar_all_canvases=_to_bool(data.get("scale_bar_all_canvases"), False),
            break_interval_minutes=_to_int(data.get("break_interval_minutes"), 30, 5, 120),
            break_snooze_minutes=_to_int(data.get("break_snooze_minutes"), 5, 1, 30),
            break_auto_popup=_to_bool(data.get("break_auto_popup"), True),
            break_auto_pause_minimize=_to_bool(data.get("break_auto_pause_minimize"), True),
            avatar_theme=str(data.get("avatar_theme") or "rotate").strip().lower() or "rotate",
            custom_avatar_path=str(data.get("custom_avatar_path") or "").strip(),
            save_reminder_enabled=_to_bool(data.get("save_reminder_enabled"), True),
            save_reminder_interval_minutes=_to_int(
                data.get("save_reminder_interval_minutes"), 15, 1, 120
            ),
            save_reminder_snooze_minutes=_to_int(
                data.get("save_reminder_snooze_minutes"), 5, 1, 30
            ),
            save_reminder_mode=_to_choice(
                data.get("save_reminder_mode"), SAVE_REMINDER_MODES, "canvas_message"
            ),
            save_reminder_only_when_dirty=_to_bool(
                data.get("save_reminder_only_when_dirty"), True
            ),
            hotkeys=normalize_hotkeys(data.get("hotkeys")),
        )


def find_hotkey_conflicts(hotkeys: Mapping[str, str]) -> Dict[str, List[str]]:
    """Return ``{display_shortcut: [action_labels]}`` for duplicate bindings."""
    label_map = {aid: label for aid, label, _def, _desc in HOTKEY_ACTION_SPECS}
    buckets: Dict[str, List[str]] = {}
    display_map: Dict[str, str] = {}
    for action_id, raw_seq in hotkeys.items():
        norm = normalize_shortcut(raw_seq)
        if not norm:
            continue
        key = norm.replace(" ", "").lower()
        buckets.setdefault(key, []).append(label_map.get(action_id, action_id))
        display_map.setdefault(key, norm)
    return {display_map[k]: labels for k, labels in buckets.items() if len(labels) > 1}


def find_qgis_shortcut_warnings(hotkeys: Mapping[str, str]) -> Dict[str, str]:
    """Return ``{action_label: 'Shortcut (QGIS Action)'}`` for common QGIS overlaps."""
    label_map = {aid: label for aid, label, _def, _desc in HOTKEY_ACTION_SPECS}
    warnings: Dict[str, str] = {}
    for action_id, raw_seq in hotkeys.items():
        key = canonical_shortcut_key(raw_seq)
        if not key:
            continue
        qgis_action = QGIS_COMMON_SHORTCUTS.get(key)
        if qgis_action:
            warnings[label_map.get(action_id, action_id)] = (
                f"{normalize_shortcut(raw_seq)} (QGIS: {qgis_action})"
            )
    return warnings


class SettingsManager(QObject):
    """Loads, persists, and broadcasts ``PluginSettings`` and dock layout state."""

    settings_changed = pyqtSignal(object)

    def __init__(
        self,
        settings_prefix: str = SETTINGS_PREFIX,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._prefix = str(settings_prefix or SETTINGS_PREFIX).rstrip("/")
        self._settings: PluginSettings = self.load()

    @property
    def prefix(self) -> str:
        return self._prefix

    @property
    def settings(self) -> PluginSettings:
        return self._settings

    def _key(self, name: str) -> str:
        return f"{self._prefix}/{name}"

    def load(self) -> PluginSettings:
        """Load settings JSON from ``QgsSettings``."""
        qs = QgsSettings()
        raw_json = qs.value(self._key("config_json"), "")
        if isinstance(raw_json, str) and raw_json.strip():
            try:
                parsed = json.loads(raw_json)
                if isinstance(parsed, dict):
                    self._settings = PluginSettings.from_dict(parsed)
                    return self._settings
            except Exception:
                pass
        self._settings = PluginSettings()
        return self._settings

    def save(self, settings: PluginSettings, *, emit: bool = True) -> PluginSettings:
        """Persist settings JSON to ``QgsSettings`` and optionally broadcast change."""
        normalized = PluginSettings.from_dict(settings.to_dict())
        self._settings = normalized
        qs = QgsSettings()
        qs.setValue(self._key("config_json"), json.dumps(normalized.to_dict()))
        qs.sync()
        if emit:
            self.settings_changed.emit(normalized)
        return normalized

    def reset_defaults(self, *, emit: bool = True) -> PluginSettings:
        """Reset all plugin settings back to safe defaults."""
        return self.save(PluginSettings(), emit=emit)

    # ------------------------------------------------------------------
    # Dock Position & Geometry Persistence
    # ------------------------------------------------------------------
    def save_dock_state(
        self,
        dock: Optional[QDockWidget],
        main_window: Optional[QMainWindow] = None,
    ) -> None:
        """Save the dock's area, floating state, geometry, size, and visibility."""
        if dock is None:
            return
        qs = QgsSettings()
        try:
            area = Qt.LeftDockWidgetArea
            if main_window is not None and hasattr(main_window, "dockWidgetArea"):
                detected = main_window.dockWidgetArea(dock)
                if detected in (
                    Qt.LeftDockWidgetArea,
                    Qt.RightDockWidgetArea,
                    Qt.TopDockWidgetArea,
                    Qt.BottomDockWidgetArea,
                ):
                    area = detected
            geom_bytes = bytes(dock.saveGeometry().toBase64()).decode("ascii")
            qs.setValue(self._key("dock/area"), int(area))
            qs.setValue(self._key("dock/floating"), bool(dock.isFloating()))
            qs.setValue(self._key("dock/visible"), bool(dock.isVisible()))
            qs.setValue(self._key("dock/width"), int(dock.width()))
            qs.setValue(self._key("dock/height"), int(dock.height()))
            qs.setValue(self._key("dock/geometry_b64"), geom_bytes)
            qs.sync()
        except Exception:
            pass

    def load_dock_area(self, default_area: int = int(Qt.LeftDockWidgetArea)) -> int:
        """Return saved dock area enum value."""
        qs = QgsSettings()
        raw = qs.value(self._key("dock/area"), default_area)
        try:
            val = int(raw)
        except (TypeError, ValueError):
            val = default_area
        if val in (
            int(Qt.LeftDockWidgetArea),
            int(Qt.RightDockWidgetArea),
            int(Qt.TopDockWidgetArea),
            int(Qt.BottomDockWidgetArea),
        ):
            return val
        return default_area

    def restore_dock_state(
        self,
        dock: Optional[QDockWidget],
        main_window: Optional[QMainWindow] = None,
    ) -> None:
        """Restore saved floating state, geometry, dimensions, and visibility."""
        if dock is None:
            return
        qs = QgsSettings()
        try:
            has_saved = qs.contains(self._key("dock/area")) or qs.contains(
                self._key("dock/geometry_b64")
            )
            if not has_saved:
                return

            floating = _to_bool(qs.value(self._key("dock/floating"), False), False)
            visible = _to_bool(qs.value(self._key("dock/visible"), True), True)
            width = _to_int(qs.value(self._key("dock/width"), 300), 300, 180, 1200)
            height = _to_int(qs.value(self._key("dock/height"), 620), 620, 120, 1600)
            geom_b64 = str(qs.value(self._key("dock/geometry_b64"), "") or "")

            dock.setFloating(floating)
            if floating and geom_b64:
                dock.restoreGeometry(QByteArray.fromBase64(geom_b64.encode("ascii")))
            elif not floating and main_window is not None and hasattr(main_window, "resizeDocks"):
                area = self.load_dock_area()
                if area in (int(Qt.LeftDockWidgetArea), int(Qt.RightDockWidgetArea)):
                    main_window.resizeDocks([dock], [width], Qt.Horizontal)
                else:
                    main_window.resizeDocks([dock], [height], Qt.Vertical)
            dock.setVisible(visible)
        except Exception:
            pass


class CoordinateHistoryStore:
    """Persistent, deduplicated 5-item coordinate clipboard history."""

    def __init__(
        self,
        settings_key: str = COORDINATE_HISTORY_KEY,
        max_items: int = COORDINATE_HISTORY_MAX_ITEMS,
    ) -> None:
        self._settings_key = settings_key
        self._max_items = max(1, int(max_items))

    @staticmethod
    def _normalize(text: str) -> str:
        return " ".join(str(text or "").strip().split())

    def load(self) -> List[str]:
        qs = QgsSettings()
        raw = qs.value(self._settings_key, "")
        candidates: List[str] = []
        if isinstance(raw, (list, tuple)):
            candidates = [str(v) for v in raw]
        elif isinstance(raw, str) and raw.strip():
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    candidates = [str(v) for v in parsed]
            except Exception:
                candidates = []

        items: List[str] = []
        seen: set[str] = set()
        for entry in candidates:
            norm = self._normalize(entry)
            if not norm:
                continue
            key = norm.lower()
            if key in seen:
                continue
            seen.add(key)
            items.append(norm)
            if len(items) >= self._max_items:
                break
        return items

    def _save(self, items: List[str]) -> List[str]:
        trimmed = items[: self._max_items]
        qs = QgsSettings()
        qs.setValue(self._settings_key, json.dumps(trimmed))
        qs.sync()
        return trimmed

    def record(self, coord_text: str) -> List[str]:
        norm = self._normalize(coord_text)
        if not norm:
            return self.load()
        existing = self.load()
        key = norm.lower()
        updated = [norm] + [item for item in existing if item.lower() != key]
        return self._save(updated)

    def clear(self) -> List[str]:
        return self._save([])
