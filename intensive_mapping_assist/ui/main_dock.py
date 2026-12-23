# -*- coding: utf-8 -*-
"""Compact, freely shrinkable control dock for Intensive Mapping Assist."""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

try:
    from qgis.PyQt import sip
    from qgis.PyQt.QtCore import QEvent, QObject, QSize, Qt, QTimer, pyqtSignal
    from qgis.PyQt.QtGui import QGuiApplication, QKeySequence
    from qgis.PyQt.QtWidgets import (
        QAbstractItemView,
        QAbstractSpinBox,
        QApplication,
        QCheckBox,
        QComboBox,
        QDockWidget,
        QDoubleSpinBox,
        QFrame,
        QGridLayout,
        QGroupBox,
        QHBoxLayout,
        QKeySequenceEdit,
        QLabel,
        QLineEdit,
        QListWidget,
        QListWidgetItem,
        QMainWindow,
        QPlainTextEdit,
        QPushButton,
        QScrollArea,
        QSizePolicy,
        QSpinBox,
        QTabWidget,
        QTextEdit,
        QToolButton,
        QVBoxLayout,
        QWidget,
    )
except ImportError:  # pragma: no cover
    from PyQt5 import sip  # type: ignore[no-redef]
    from PyQt5.QtCore import QEvent, QObject, QSize, Qt, QTimer, pyqtSignal  # type: ignore[no-redef]
    from PyQt5.QtGui import QGuiApplication, QKeySequence  # type: ignore[no-redef]
    from PyQt5.QtWidgets import (  # type: ignore[no-redef]
        QAbstractItemView,
        QAbstractSpinBox,
        QApplication,
        QCheckBox,
        QComboBox,
        QDockWidget,
        QDoubleSpinBox,
        QFrame,
        QGridLayout,
        QGroupBox,
        QHBoxLayout,
        QKeySequenceEdit,
        QLabel,
        QLineEdit,
        QListWidget,
        QListWidgetItem,
        QMainWindow,
        QPlainTextEdit,
        QPushButton,
        QScrollArea,
        QSizePolicy,
        QSpinBox,
        QTabWidget,
        QTextEdit,
        QToolButton,
        QVBoxLayout,
        QWidget,
    )

from ..core.break_timer import AVATAR_CATALOG, BreakTimerManager, format_mmss
from ..core.crosshair_overlay import CROSSHAIR_COLOR_PRESETS, CrosshairOverlayManager
from ..core.icon_factory import format_tooltip, style_icon_button
from ..core.live_scale_bar import LiveScaleBarManager
from ..core.save_reminder import SaveReminderManager, SaveReminderMode
from ..core.settings_manager import (
    COORD_FORMAT_OPTIONS,
    CROSSHAIR_STYLE_OPTIONS,
    CoordinateHistoryStore,
    PluginSettings,
    SCALE_BAR_MODE_OPTIONS,
    SCALE_BAR_POSITION_OPTIONS,
    SCALE_BAR_STYLE_OPTIONS,
    SettingsManager,
    normalize_hotkeys,
)
from ..core.viewport_manager import ViewportManager, format_scale_text, parse_scale_text

LOGGER = logging.getLogger("intensive_mapping_assist.main_dock")

DOCK_MIN_SIZE_HINT: QSize = QSize(230, 64)

_PILL_DUAL_QSS = (
    "QLabel { background-color: #dcfce7; color: #166534; "
    "border: 1px solid #86efac; border-radius: 9px; "
    "padding: 2px 8px; font-weight: 700; font-size: 10.5px; }"
)
_PILL_SINGLE_QSS = (
    "QLabel { background-color: #f1f5f9; color: #475569; "
    "border: 1px solid #cbd5e1; border-radius: 9px; "
    "padding: 2px 8px; font-weight: 700; font-size: 10.5px; }"
)
_MODIFIER_KEYS = frozenset(
    {
        int(Qt.Key_unknown),
        0,
        int(Qt.Key_Control),
        int(Qt.Key_Shift),
        int(Qt.Key_Alt),
        int(Qt.Key_Meta),
        int(Qt.Key_AltGr),
    }
)


def _alive(obj: Any) -> bool:
    if obj is None:
        return False
    try:
        if isinstance(obj, sip.simplewrapper):
            return not sip.isdeleted(obj)
        return True
    except Exception:
        return False


def _is_text_input_widget(widget: Optional[QWidget]) -> bool:
    if not _alive(widget):
        return False
    curr: Optional[QWidget] = widget
    while _alive(curr):
        if isinstance(curr, QKeySequenceEdit):
            return True
        if curr.objectName() == "ImaUnifiedSettingsDialog":
            return True
        if isinstance(curr, QAbstractSpinBox):
            return True
        if isinstance(curr, QComboBox) and curr.isEditable():
            return True
        curr = curr.parentWidget()
    if isinstance(widget, (QLineEdit, QTextEdit, QPlainTextEdit)):
        return not widget.isReadOnly()
    return False


class _ShrinkableContainer(QWidget):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(0, 0)
        self.setSizePolicy(QSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(DOCK_MIN_SIZE_HINT)


class GlobalHotkeyEventFilter(QObject):
    """Lightweight ShortcutOverride/KeyPress filter dispatching customizable plugin hotkeys."""

    def __init__(
        self,
        hotkeys: Mapping[str, str],
        dispatcher: Callable[[str], None],
        is_suppressed_cb: Callable[[], bool],
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._dispatcher = dispatcher
        self._is_suppressed_cb = is_suppressed_cb
        self._compiled: List[Tuple[str, QKeySequence]] = []
        self._hotkeys: Dict[str, str] = {}
        self.set_hotkeys(hotkeys)

    def set_hotkeys(self, hotkeys: Mapping[str, str]) -> None:
        norm = normalize_hotkeys(hotkeys)
        self._hotkeys = dict(norm)
        compiled: List[Tuple[str, QKeySequence]] = []
        for aid, seq_str in norm.items():
            if seq_str:
                seq = QKeySequence(seq_str)
                if not seq.isEmpty():
                    compiled.append((aid, seq))
        self._compiled = compiled

    @staticmethod
    def _matches(event: Any, target: QKeySequence) -> bool:
        try:
            key = int(event.key())
        except Exception:
            return False
        if key in _MODIFIER_KEYS:
            return False
        mods = int(event.modifiers()) & int(
            Qt.ShiftModifier | Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier
        )
        if QKeySequence(key | mods).matches(target) == QKeySequence.ExactMatch:
            return True
        if (
            mods == int(Qt.ShiftModifier)
            and not (int(Qt.Key_A) <= key <= int(Qt.Key_Z))
            and not (int(Qt.Key_0) <= key <= int(Qt.Key_9))
            and not (int(Qt.Key_F1) <= key <= int(Qt.Key_F35))
        ):
            if QKeySequence(key).matches(target) == QKeySequence.ExactMatch:
                return True
        return False

    def eventFilter(self, _watched: QObject, event: QEvent) -> bool:  # noqa: N802
        etype = event.type()
        if etype not in (QEvent.ShortcutOverride, QEvent.KeyPress):
            return False
        if hasattr(event, "isAutoRepeat") and event.isAutoRepeat():
            return False
        if self._is_suppressed_cb() or _is_text_input_widget(QApplication.focusWidget()):
            return False
        matched_id = ""
        for aid, seq in self._compiled:
            if self._matches(event, seq):
                matched_id = aid
                break
        if not matched_id:
            return False
        event.accept()
        if etype == QEvent.KeyPress:
            self._dispatcher(matched_id)
        return True


class IntensiveMappingAssistDock(QDockWidget):
    """Primary compact dock panel for Intensive Mapping Assist."""

    refresh_requested = pyqtSignal()

    def __init__(
        self,
        settings_manager: SettingsManager,
        viewport_manager: ViewportManager,
        crosshair_manager: CrosshairOverlayManager,
        scale_bar_manager: LiveScaleBarManager,
        break_timer: BreakTimerManager,
        save_reminder: SaveReminderManager,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__("Intensive Mapping Assist", parent)
        self.setObjectName("IntensiveMappingAssistDock")
        self.setAllowedAreas(
            Qt.LeftDockWidgetArea
            | Qt.RightDockWidgetArea
            | Qt.TopDockWidgetArea
            | Qt.BottomDockWidgetArea
        )
        self.setMinimumSize(0, 0)
        self.setSizePolicy(QSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored))

        self._settings_mgr = settings_manager
        self._viewport = viewport_manager
        self._crosshair = crosshair_manager
        self._scale_bar = scale_bar_manager
        self._break_timer = break_timer
        self._save_reminder = save_reminder
        self._history_store = CoordinateHistoryStore()

        self._hotkey_filter: Optional[GlobalHotkeyEventFilter] = None
        self._filter_targets: List[QObject] = []
        self._settings_dialog_open: bool = False
        self._applying_ui: bool = False
        self._teardown_done: bool = False

        self._copy_feedback_timer = QTimer(self)
        self._copy_feedback_timer.setSingleShot(True)
        self._copy_feedback_timer.setInterval(1800)
        self._copy_feedback_timer.timeout.connect(self._on_clear_copy_feedback)

        self._build_ui()
        self._connect_signals()
        self.apply_settings(self._settings_mgr.settings, persist=False)
        self._refresh_history_ui(self._history_store.load())
        self.install_hotkey_filters()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(DOCK_MIN_SIZE_HINT)

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        container = _ShrinkableContainer(self)
        root = QVBoxLayout(container)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        # ---- Top Persistent Strip: Views + Refresh + 50/50 + Hide Headers + Settings ----
        top_frame = QFrame(container)
        top_frame.setFrameShape(QFrame.StyledPanel)
        top_v = QVBoxLayout(top_frame)
        top_v.setContentsMargins(6, 5, 6, 5)
        top_v.setSpacing(5)

        row1 = QHBoxLayout()
        row1.setSpacing(4)
        self.views_badge = QLabel("1 View", top_frame)
        self.views_badge.setObjectName("ViewsCountBadge")
        self.views_badge.setStyleSheet(_PILL_SINGLE_QSS)

        self.refresh_btn = QToolButton(top_frame)
        style_icon_button(
            self.refresh_btn, "refresh", "Refresh Views",
            "Re-scan open QGIS map views and sync overlays.", icon_size=15,
        )
        self.refresh_btn.clicked.connect(self._on_refresh_clicked)

        self.lock_split_btn = QToolButton(top_frame)
        self.lock_split_btn.setObjectName("LockSplitButton")
        self.lock_split_btn.setCheckable(True)
        style_icon_button(
            self.lock_split_btn, "lock_split", "Lock 50/50 Split",
            "Balance two docked map views to equal 50/50 width and align top edges.",
            label="50/50", icon_size=15,
        )
        self.lock_split_btn.toggled.connect(self._on_lock_split_toggled)

        self.hide_headers_btn = QToolButton(top_frame)
        self.hide_headers_btn.setObjectName("HideHeadersButton")
        self.hide_headers_btn.setCheckable(True)
        style_icon_button(
            self.hide_headers_btn, "hide_header", "Hide Map Headers",
            "Hide dock title bars (and optional internal toolbar) on all docked map views.",
            label="Headers", icon_size=15,
        )
        self.hide_headers_btn.toggled.connect(self._on_hide_headers_toggled)

        self.settings_top_btn = QToolButton(top_frame)
        self.settings_top_btn.setObjectName("SettingsButton")
        style_icon_button(
            self.settings_top_btn, "settings", "Unified Settings",
            "Open the single-window Settings dialog for all tools, avatars, and hotkeys.",
            icon_size=16,
        )
        self.settings_top_btn.clicked.connect(self.open_settings_dialog)

        row1.addWidget(self.views_badge)
        row1.addWidget(self.refresh_btn)
        row1.addStretch(1)
        row1.addWidget(self.lock_split_btn)
        row1.addWidget(self.hide_headers_btn)
        row1.addWidget(self.settings_top_btn)
        top_v.addLayout(row1)

        # Row 2: Scale Template Dropdown + Custom Input + Apply + Lock Scale
        row_scale = QHBoxLayout()
        row_scale.setSpacing(4)
        self.scale_combo = QComboBox(top_frame)
        self.scale_combo.setObjectName("ScalePresetCombo")
        self.scale_combo.setEditable(True)
        self.scale_combo.setInsertPolicy(QComboBox.NoInsert)
        self.scale_combo.setToolTip(
            format_tooltip("Scale Target", "Choose a preset scale or type any custom denominator (e.g. 12500).")
        )
        if self.scale_combo.lineEdit() is not None:
            self.scale_combo.lineEdit().returnPressed.connect(self._on_apply_scale_clicked)
        self.scale_combo.activated.connect(lambda _idx: self._on_apply_scale_clicked())

        self.scale_apply_btn = QToolButton(top_frame)
        self.scale_apply_btn.setObjectName("ScaleApplyButton")
        style_icon_button(
            self.scale_apply_btn, "scale_snap", "Apply Scale",
            "Snap open map views to the entered scale immediately.",
            label="Apply", icon_size=14,
        )
        self.scale_apply_btn.clicked.connect(self._on_apply_scale_clicked)

        self.scale_lock_btn = QToolButton(top_frame)
        self.scale_lock_btn.setObjectName("ScaleLockButton")
        self.scale_lock_btn.setCheckable(True)
        style_icon_button(
            self.scale_lock_btn, "lock_scale", "Lock Scale",
            "Prevent accidental zoom changes while allowing smooth panning.",
            label="Lock", icon_size=14,
        )
        self.scale_lock_btn.toggled.connect(self._on_scale_lock_toggled)

        row_scale.addWidget(QLabel("Scale:", top_frame))
        row_scale.addWidget(self.scale_combo, 1)
        row_scale.addWidget(self.scale_apply_btn)
        row_scale.addWidget(self.scale_lock_btn)
        top_v.addLayout(row_scale)

        root.addWidget(top_frame)

        # ---- Tabs: Mapping Tools & Timers ----
        self.tabs = QTabWidget(container)
        self.tabs.setMinimumSize(0, 0)
        self.tabs.setSizePolicy(QSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored))
        self.tabs.addTab(self._wrap_scroll(self._build_mapping_tools_tab()), "Mapping Tools")
        self.tabs.addTab(self._wrap_scroll(self._build_pace_tab()), "Timers && Save")
        root.addWidget(self.tabs, 1)

        # ---- Compact Footer ----
        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(4)
        self.status_label = QLabel("Ready.", container)
        self.status_label.setObjectName("ImaStatusLabel")
        self.status_label.setStyleSheet("color: #475569; font-size: 11px;")
        footer.addWidget(self.status_label, 1)
        root.addLayout(footer)

        self.setWidget(container)

    @staticmethod
    def _wrap_scroll(widget: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setMinimumSize(0, 0)
        scroll.setSizePolicy(QSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored))
        scroll.setWidget(widget)
        return scroll

    def _build_mapping_tools_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(6)

        # ---- Crosshair & Coordinates ----
        grp_xh = QGroupBox("Crosshair && Coordinates", page)
        xh_v = QVBoxLayout(grp_xh)
        xh_v.setContentsMargins(6, 6, 6, 6)
        xh_v.setSpacing(5)

        row_toggles = QHBoxLayout()
        row_toggles.setSpacing(3)
        self.crosshair_btn = QToolButton(grp_xh)
        self.crosshair_btn.setObjectName("CrosshairToggleButton")
        self.crosshair_btn.setCheckable(True)
        style_icon_button(
            self.crosshair_btn, "crosshair", "Toggle Crosshair",
            "Show or hide the zero-parallax crosshair overlay.", label="Crosshair", icon_size=15,
        )
        self.crosshair_btn.toggled.connect(self._on_crosshair_toggled)

        self.pin_btn = QToolButton(grp_xh)
        self.pin_btn.setObjectName("PinCrosshairButton")
        self.pin_btn.setCheckable(True)
        style_icon_button(
            self.pin_btn, "pin", "Pin Crosshair",
            "Lock crosshair position and auto-copy coordinate (restores normal cursor).",
            label="Pin", icon_size=15,
        )
        self.pin_btn.toggled.connect(self._on_pin_toggled)

        self.nudge_left_btn = QToolButton(grp_xh)
        self.nudge_up_btn = QToolButton(grp_xh)
        self.nudge_down_btn = QToolButton(grp_xh)
        self.nudge_right_btn = QToolButton(grp_xh)
        style_icon_button(self.nudge_left_btn, "nudge_left", "Nudge West", "Shift pinned crosshair west.", icon_size=13)
        style_icon_button(self.nudge_up_btn, "nudge_up", "Nudge North", "Shift pinned crosshair north.", icon_size=13)
        style_icon_button(self.nudge_down_btn, "nudge_down", "Nudge South", "Shift pinned crosshair south.", icon_size=13)
        style_icon_button(self.nudge_right_btn, "nudge_right", "Nudge East", "Shift pinned crosshair east.", icon_size=13)
        self.nudge_left_btn.clicked.connect(lambda: self._crosshair.nudge_left())
        self.nudge_up_btn.clicked.connect(lambda: self._crosshair.nudge_up())
        self.nudge_down_btn.clicked.connect(lambda: self._crosshair.nudge_down())
        self.nudge_right_btn.clicked.connect(lambda: self._crosshair.nudge_right())

        row_toggles.addWidget(self.crosshair_btn)
        row_toggles.addWidget(self.pin_btn)
        row_toggles.addStretch(1)
        row_toggles.addWidget(self.nudge_left_btn)
        row_toggles.addWidget(self.nudge_up_btn)
        row_toggles.addWidget(self.nudge_down_btn)
        row_toggles.addWidget(self.nudge_right_btn)
        xh_v.addLayout(row_toggles)

        row_style = QHBoxLayout()
        row_style.setSpacing(4)
        self.style_combo = QComboBox(grp_xh)
        self.style_combo.addItems(list(CROSSHAIR_STYLE_OPTIONS))
        self.style_combo.currentTextChanged.connect(self._on_style_changed)
        self.color_combo = QComboBox(grp_xh)
        self.color_combo.addItems(list(CROSSHAIR_COLOR_PRESETS.keys()))
        self.color_combo.currentTextChanged.connect(self._on_color_changed)
        row_style.addWidget(self.style_combo, 3)
        row_style.addWidget(self.color_combo, 2)
        xh_v.addLayout(row_style)

        # Coordinate format selector + Live readout + Copy
        row_fmt = QHBoxLayout()
        row_fmt.setSpacing(4)
        self.coord_format_combo = QComboBox(grp_xh)
        self.coord_format_combo.setObjectName("CoordFormatCombo")
        self.coord_format_combo.addItems(list(COORD_FORMAT_OPTIONS))
        self.coord_format_combo.setToolTip(
            format_tooltip("Coordinate Format", "Select format for live readout, copy, and Pin auto-copy.")
        )
        self.coord_format_combo.currentTextChanged.connect(self._on_coord_format_changed)
        row_fmt.addWidget(QLabel("Format:", grp_xh))
        row_fmt.addWidget(self.coord_format_combo, 1)
        xh_v.addLayout(row_fmt)

        row_readout = QHBoxLayout()
        row_readout.setSpacing(4)
        self.coord_readout = QLineEdit(grp_xh)
        self.coord_readout.setObjectName("LiveCoordReadout")
        self.coord_readout.setReadOnly(True)
        self.coord_readout.setPlaceholderText("Move cursor over map...")
        self.coord_readout.setStyleSheet("QLineEdit { font-family: Consolas, monospace; font-size: 11px; }")
        self.copy_coord_btn = QToolButton(grp_xh)
        self.copy_coord_btn.setObjectName("CopyCoordButton")
        style_icon_button(
            self.copy_coord_btn, "copy", "Copy Coordinate",
            "Copy current coordinate to clipboard and record in 5-item history.", icon_size=15,
        )
        self.copy_coord_btn.clicked.connect(self._on_copy_coordinate)
        row_readout.addWidget(self.coord_readout, 1)
        row_readout.addWidget(self.copy_coord_btn)
        xh_v.addLayout(row_readout)

        # History header + list
        h_hdr = QHBoxLayout()
        h_lbl = QLabel("Recent (Last 5)", grp_xh)
        h_lbl.setStyleSheet("color: #475569; font-size: 10.5px; font-weight: 600;")
        self.copy_feedback_label = QLabel("", grp_xh)
        self.copy_feedback_label.setStyleSheet("color: #15803d; font-size: 10.5px; font-weight: 700;")
        self.clear_history_btn = QToolButton(grp_xh)
        style_icon_button(
            self.clear_history_btn, "clear", "Clear History",
            "Clear all saved coordinates from history.", icon_size=13,
        )
        self.clear_history_btn.clicked.connect(self._on_clear_history)
        h_hdr.addWidget(h_lbl)
        h_hdr.addWidget(self.copy_feedback_label)
        h_hdr.addStretch(1)
        h_hdr.addWidget(self.clear_history_btn)
        xh_v.addLayout(h_hdr)

        self.history_list = QListWidget(grp_xh)
        self.history_list.setObjectName("CoordHistoryList")
        self.history_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.history_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.history_list.setMaximumHeight(92)
        self.history_list.setStyleSheet(
            "QListWidget { font-family: Consolas, monospace; font-size: 10.5px; }"
            "QListWidget::item { padding: 1px 4px; }"
        )
        self.history_list.itemClicked.connect(self._on_history_item_clicked)
        xh_v.addWidget(self.history_list)

        # Smart Go-To input
        row_goto = QHBoxLayout()
        row_goto.setSpacing(4)
        self.goto_input = QLineEdit(grp_xh)
        self.goto_input.setObjectName("GoToCoordInput")
        self.goto_input.setPlaceholderText("Go To (MGRS / DD / DMS / UTM / Plus Code)")
        self.goto_input.returnPressed.connect(self._on_goto_clicked)
        self.goto_btn = QToolButton(grp_xh)
        self.goto_btn.setObjectName("GoToCoordButton")
        style_icon_button(
            self.goto_btn, "goto", "Go To Coordinate",
            "Auto-detect format, pin crosshair, and center all open map views.",
            label="Go To", icon_size=14,
        )
        self.goto_btn.clicked.connect(self._on_goto_clicked)
        row_goto.addWidget(self.goto_input, 1)
        row_goto.addWidget(self.goto_btn)
        xh_v.addLayout(row_goto)

        layout.addWidget(grp_xh)

        # ---- Adjustable Live Tick-Mark Scale Bar ----
        grp_sb = QGroupBox("Live Tick-Mark Scale Bar", page)
        sb_grid = QGridLayout(grp_sb)
        sb_grid.setContentsMargins(6, 6, 6, 6)
        sb_grid.setSpacing(4)

        self.chk_scale_bar = QCheckBox("Show Live Scale Bar", grp_sb)
        self.chk_scale_bar.setObjectName("ScaleBarEnableCheck")
        self.chk_scale_bar.toggled.connect(self._on_sb_quick_changed)

        self.sb_mode_combo = QComboBox(grp_sb)
        self.sb_mode_combo.addItems(list(SCALE_BAR_MODE_OPTIONS))
        self.sb_mode_combo.currentTextChanged.connect(self._on_sb_quick_changed)

        self.sb_fixed_spin = QDoubleSpinBox(grp_sb)
        self.sb_fixed_spin.setRange(1.0, 1_000_000.0)
        self.sb_fixed_spin.setDecimals(1)
        self.sb_fixed_spin.setSuffix(" m")
        self.sb_fixed_spin.valueChanged.connect(self._on_sb_quick_changed)

        self.sb_style_combo = QComboBox(grp_sb)
        self.sb_style_combo.addItems(list(SCALE_BAR_STYLE_OPTIONS))
        self.sb_style_combo.currentTextChanged.connect(self._on_sb_quick_changed)

        self.sb_pos_combo = QComboBox(grp_sb)
        self.sb_pos_combo.addItems(list(SCALE_BAR_POSITION_OPTIONS))
        self.sb_pos_combo.currentTextChanged.connect(self._on_sb_quick_changed)

        sb_grid.addWidget(self.chk_scale_bar, 0, 0, 1, 2)
        sb_grid.addWidget(QLabel("Mode:", grp_sb), 1, 0)
        sb_grid.addWidget(self.sb_mode_combo, 1, 1)
        sb_grid.addWidget(QLabel("Fixed Length:", grp_sb), 2, 0)
        sb_grid.addWidget(self.sb_fixed_spin, 2, 1)
        sb_grid.addWidget(QLabel("Style:", grp_sb), 3, 0)
        sb_grid.addWidget(self.sb_style_combo, 3, 1)
        sb_grid.addWidget(QLabel("Position:", grp_sb), 4, 0)
        sb_grid.addWidget(self.sb_pos_combo, 4, 1)

        layout.addWidget(grp_sb)
        layout.addStretch(1)
        return page

    def _build_pace_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(6)

        # ---- Ergonomic Break Timer ----
        grp_brk = QGroupBox("Ergonomic Break Timer", page)
        bv = QVBoxLayout(grp_brk)
        bv.setContentsMargins(6, 6, 6, 6)
        bv.setSpacing(5)

        cfg_row = QHBoxLayout()
        self.brk_interval_spin = QSpinBox(grp_brk)
        self.brk_interval_spin.setRange(5, 120)
        self.brk_interval_spin.setSuffix(" min")
        self.brk_interval_spin.valueChanged.connect(self._on_brk_interval_changed)

        self.avatar_combo = QComboBox(grp_brk)
        self.avatar_combo.addItem("Rotate All (8)", "rotate")
        self.avatar_combo.addItem("Random", "random")
        for spec in AVATAR_CATALOG:
            self.avatar_combo.addItem(spec.display_name, spec.key)
        self.avatar_combo.addItem("Custom Image", "custom")
        self.avatar_combo.currentIndexChanged.connect(self._on_avatar_combo_changed)

        cfg_row.addWidget(QLabel("Every:", grp_brk))
        cfg_row.addWidget(self.brk_interval_spin)
        cfg_row.addWidget(self.avatar_combo, 1)
        bv.addLayout(cfg_row)

        clock_row = QHBoxLayout()
        self.brk_active_lbl = QLabel("Active: 00:00", grp_brk)
        self.brk_active_lbl.setStyleSheet("font-family: Consolas, monospace; font-weight: 700;")
        self.brk_next_lbl = QLabel("Next: 30:00", grp_brk)
        self.brk_next_lbl.setStyleSheet("font-family: Consolas, monospace;")
        self.brk_count_lbl = QLabel("Breaks: 0", grp_brk)
        self.brk_reset_count_btn = QToolButton(grp_brk)
        style_icon_button(
            self.brk_reset_count_btn, "revert", "Reset Breaks Count",
            "Reset the break counter to 0 without clearing active session time.", icon_size=13,
        )
        self.brk_reset_count_btn.clicked.connect(lambda: self._break_timer.reset_breaks())
        clock_row.addWidget(self.brk_active_lbl)
        clock_row.addWidget(self.brk_next_lbl)
        clock_row.addStretch(1)
        clock_row.addWidget(self.brk_count_lbl)
        clock_row.addWidget(self.brk_reset_count_btn)
        bv.addLayout(clock_row)

        btns = QHBoxLayout()
        self.brk_start_btn = QToolButton(grp_brk)
        style_icon_button(self.brk_start_btn, "play", "Start", "Start break countdown.", label="Start", icon_size=14)
        self.brk_start_btn.clicked.connect(lambda: (self._break_timer.start(), self.set_status("Break timer running.")))
        self.brk_pause_btn = QToolButton(grp_brk)
        style_icon_button(self.brk_pause_btn, "pause", "Pause", "Pause break countdown.", label="Pause", icon_size=14)
        self.brk_pause_btn.clicked.connect(lambda: (self._break_timer.pause(), self.set_status("Break timer paused.")))
        self.brk_reset_btn = QToolButton(grp_brk)
        style_icon_button(self.brk_reset_btn, "reload", "Reset Timer", "Reset active time and countdown.", icon_size=14)
        self.brk_reset_btn.clicked.connect(lambda: (self._break_timer.reset_session(), self.set_status("Break timer reset.")))
        self.brk_test_btn = QPushButton(grp_brk)
        style_icon_button(self.brk_test_btn, "break_timer", "Test Modal", "Preview the cute avatar break reminder.", label="Test", icon_size=14)
        self.brk_test_btn.clicked.connect(lambda: self._break_timer.show_break_dialog(parent=self))
        btns.addWidget(self.brk_start_btn)
        btns.addWidget(self.brk_pause_btn)
        btns.addWidget(self.brk_reset_btn)
        btns.addStretch(1)
        btns.addWidget(self.brk_test_btn)
        bv.addLayout(btns)
        layout.addWidget(grp_brk)

        # ---- Smart Project Save Reminder ----
        grp_save = QGroupBox("Project Save Reminder", page)
        sv = QVBoxLayout(grp_save)
        sv.setContentsMargins(6, 6, 6, 6)
        sv.setSpacing(5)

        s_cfg = QHBoxLayout()
        self.chk_save_rem = QCheckBox("Enabled", grp_save)
        self.chk_save_rem.toggled.connect(self._on_save_quick_changed)
        self.save_interval_spin = QSpinBox(grp_save)
        self.save_interval_spin.setRange(1, 120)
        self.save_interval_spin.setSuffix(" min")
        self.save_interval_spin.valueChanged.connect(self._on_save_quick_changed)
        self.save_mode_combo = QComboBox(grp_save)
        self.save_mode_combo.addItem("Canvas Message", "canvas_message")
        self.save_mode_combo.addItem("Fun Pop-up", "popup")
        self.save_mode_combo.currentIndexChanged.connect(self._on_save_quick_changed)
        s_cfg.addWidget(self.chk_save_rem)
        s_cfg.addWidget(self.save_interval_spin)
        s_cfg.addWidget(self.save_mode_combo, 1)
        sv.addLayout(s_cfg)

        s_info = QHBoxLayout()
        self.save_next_lbl = QLabel("Next: 15:00", grp_save)
        self.save_next_lbl.setStyleSheet("font-family: Consolas, monospace;")
        self.save_state_lbl = QLabel("Saved", grp_save)
        self.save_state_lbl.setStyleSheet("color: #15803d; font-weight: 700; font-size: 11px;")
        s_info.addWidget(self.save_next_lbl)
        s_info.addStretch(1)
        s_info.addWidget(self.save_state_lbl)
        sv.addLayout(s_info)

        s_btns = QHBoxLayout()
        self.save_now_btn = QPushButton(grp_save)
        style_icon_button(
            self.save_now_btn, "save_now", "Save Project Now",
            "Save the active QGIS project immediately.", label="Save Now", icon_size=14,
        )
        self.save_now_btn.clicked.connect(lambda: self._save_reminder.trigger_save_project())
        self.save_test_btn = QPushButton(grp_save)
        style_icon_button(
            self.save_test_btn, "save_reminder", "Test Save Reminder",
            "Preview the save reminder in the selected mode.", label="Test", icon_size=14,
        )
        self.save_test_btn.clicked.connect(
            lambda: self._save_reminder.show_reminder_now(force=True, parent=self)
        )
        s_btns.addWidget(self.save_now_btn, 1)
        s_btns.addWidget(self.save_test_btn)
        sv.addLayout(s_btns)
        layout.addWidget(grp_save)

        layout.addStretch(1)
        return page

    # ------------------------------------------------------------------
    # Signal Wiring & Settings Sync
    # ------------------------------------------------------------------
    def _connect_signals(self) -> None:
        self._settings_mgr.settings_changed.connect(self._on_external_settings_changed)
        self._viewport.split_lock_changed.connect(self._sync_split_btn)
        self._viewport.headers_hidden_changed.connect(self._sync_headers_btn)
        self._viewport.scale_lock_changed.connect(self._sync_scale_btn)
        self._viewport.status_changed.connect(self.set_status)

        self._crosshair.coordinate_updated.connect(self._on_coord_updated)
        self._crosshair.mode_changed.connect(self._sync_pin_btn)
        self._crosshair.enabled_changed.connect(self._sync_xh_btn)
        self._crosshair.pin_activated.connect(self._on_pin_activated)
        self._crosshair.format_changed.connect(self._sync_coord_format_combo)

        self._break_timer.tick_updated.connect(self._on_break_tick)
        self._break_timer.break_recorded.connect(lambda c: self.brk_count_lbl.setText(f"Breaks: {int(c)}"))

        self._save_reminder.tick_updated.connect(self._on_save_tick)
        self._save_reminder.status_changed.connect(self.set_status)

    def _on_external_settings_changed(self, cfg: PluginSettings) -> None:
        self.apply_settings(cfg, persist=False)

    def apply_settings(self, cfg: PluginSettings, *, persist: bool = False) -> None:
        self._applying_ui = True
        try:
            # Viewport & Scale
            self._viewport.set_hide_native_toolbar(cfg.hide_native_map_toolbar)
            self._viewport.set_headers_hidden(cfg.hide_map_headers)
            self._viewport.set_split_locked(cfg.lock_split_enabled)
            self.scale_combo.clear()
            for p in cfg.scale_presets:
                self.scale_combo.addItem(f"1:{int(p):,}")
            self.scale_combo.setEditText(format_scale_text(cfg.scale_value))
            self._viewport.set_scale_locked(cfg.scale_lock_enabled, target_scale=cfg.scale_value)
            self._sync_split_btn(cfg.lock_split_enabled)
            self._sync_headers_btn(cfg.hide_map_headers)
            self._sync_scale_btn(cfg.scale_lock_enabled, cfg.scale_value)

            # Crosshair & Coordinates
            self._crosshair.set_enabled(cfg.crosshair_enabled)
            self._crosshair.set_style(cfg.crosshair_style)
            self._crosshair.set_color(cfg.crosshair_color)
            self._crosshair.set_line_width(cfg.crosshair_line_width)
            self._crosshair.set_box_meters(cfg.crosshair_box_meters)
            self._crosshair.set_nudge_meters(cfg.crosshair_nudge_meters)
            self._crosshair.set_preserve_tool_cursor(cfg.crosshair_preserve_tool_cursor)
            self._crosshair.set_coordinate_format(cfg.coord_format)
            self._crosshair.set_dd_precision(cfg.dd_precision)

            self._sync_xh_btn(cfg.crosshair_enabled)
            self.style_combo.setCurrentText(cfg.crosshair_style)
            if cfg.crosshair_color in CROSSHAIR_COLOR_PRESETS:
                self.color_combo.setCurrentText(cfg.crosshair_color)
            self._sync_coord_format_combo(cfg.coord_format)
            pin_sc = cfg.hotkeys.get("pin_crosshair", "`")
            self.pin_btn.setToolTip(
                format_tooltip("Pin Crosshair", "Lock crosshair and auto-copy coordinate.", pin_sc)
            )

            # Live Scale Bar
            self._scale_bar.apply_settings(cfg)
            self.chk_scale_bar.setChecked(cfg.scale_bar_enabled)
            self.sb_mode_combo.setCurrentText(cfg.scale_bar_mode)
            self.sb_fixed_spin.setValue(cfg.scale_bar_fixed_meters)
            self.sb_fixed_spin.setEnabled("fix" in cfg.scale_bar_mode.lower())
            self.sb_style_combo.setCurrentText(cfg.scale_bar_style)
            self.sb_pos_combo.setCurrentText(cfg.scale_bar_position)
            self._scale_bar.sync_canvases(
                self._viewport.discover_canvases(),
                self._viewport.get_main_canvas(),
            )

            # Timers
            self._break_timer.apply_settings(cfg)
            self.brk_interval_spin.setValue(cfg.break_interval_minutes)
            av_idx = self.avatar_combo.findData(cfg.avatar_theme)
            self.avatar_combo.setCurrentIndex(max(0, av_idx))
            self._on_break_tick(
                self._break_timer.remaining_seconds,
                self._break_timer.active_seconds,
                f"{self._break_timer.active_seconds // 3600:02d}:{(self._break_timer.active_seconds % 3600) // 60:02d}",
            )
            self.brk_count_lbl.setText(f"Breaks: {self._break_timer.breaks_taken}")

            self._save_reminder.apply_settings(cfg)
            self.chk_save_rem.setChecked(cfg.save_reminder_enabled)
            self.save_interval_spin.setValue(cfg.save_reminder_interval_minutes)
            sv_idx = self.save_mode_combo.findData(cfg.save_reminder_mode)
            self.save_mode_combo.setCurrentIndex(max(0, sv_idx))

            # Hotkeys
            if _alive(self._hotkey_filter):
                self._hotkey_filter.set_hotkeys(cfg.hotkeys)

            if persist:
                self._settings_mgr.save(cfg, emit=False)
        finally:
            self._applying_ui = False

    def _update_setting(self, mutator: Callable[[PluginSettings], None]) -> None:
        if self._applying_ui:
            return
        cfg = PluginSettings.from_dict(self._settings_mgr.settings.to_dict())
        mutator(cfg)
        self._settings_mgr.save(cfg, emit=False)

    # ------------------------------------------------------------------
    # Hotkey Filter Management & Dispatch
    # ------------------------------------------------------------------
    def _resolve_main_window(self) -> Optional[QMainWindow]:
        mw = self._viewport.get_main_window()
        if _alive(mw):
            return mw
        p = self.parentWidget()
        return p if isinstance(p, QMainWindow) and _alive(p) else None

    def install_hotkey_filters(self) -> None:
        self._remove_hotkey_filters()
        self._hotkey_filter = GlobalHotkeyEventFilter(
            hotkeys=self._settings_mgr.settings.hotkeys,
            dispatcher=self.dispatch_hotkey_action,
            is_suppressed_cb=lambda: self._settings_dialog_open,
            parent=self,
        )
        targets: List[QObject] = []
        mw = self._resolve_main_window()
        if mw is not None:
            targets.append(mw)
        else:
            targets.append(self)
        if self.isFloating() and self not in targets:
            targets.append(self)
        for dock in self._viewport.discover_map_view_docks():
            if dock.isFloating() and dock not in targets:
                targets.append(dock)
        for t in targets:
            try:
                t.installEventFilter(self._hotkey_filter)
                self._filter_targets.append(t)
            except Exception:
                pass

    def _remove_hotkey_filters(self) -> None:
        filt = self._hotkey_filter
        for t in self._filter_targets:
            if _alive(t) and _alive(filt):
                try:
                    t.removeEventFilter(filt)
                except Exception:
                    pass
        self._filter_targets.clear()
        if _alive(filt):
            try:
                filt.deleteLater()
            except Exception:
                pass
        self._hotkey_filter = None

    def dispatch_hotkey_action(self, action_id: str) -> None:
        if action_id == "pin_crosshair":
            self._crosshair.toggle_mode()
        elif action_id == "toggle_crosshair":
            self.crosshair_btn.toggle()
        elif action_id == "copy_coordinate":
            self._on_copy_coordinate()
        elif action_id == "cycle_coord_format":
            fmt = self._crosshair.cycle_coordinate_format()
            self.set_status(f"Coordinate format: {fmt.value}")
        elif action_id == "toggle_lock_split":
            self.lock_split_btn.toggle()
        elif action_id == "toggle_hide_headers":
            self.hide_headers_btn.toggle()
        elif action_id == "toggle_lock_scale":
            self.scale_lock_btn.toggle()
        elif action_id == "toggle_scale_bar":
            self.chk_scale_bar.toggle()
        elif action_id == "toggle_break_timer":
            running = self._break_timer.toggle_running()
            self.set_status("Break timer running." if running else "Break timer paused.")
        elif action_id == "trigger_save_reminder":
            self._save_reminder.show_reminder_now(force=True, parent=self)
        elif action_id == "nudge_up":
            self._crosshair.nudge_up()
        elif action_id == "nudge_down":
            self._crosshair.nudge_down()
        elif action_id == "nudge_left":
            self._crosshair.nudge_left()
        elif action_id == "nudge_right":
            self._crosshair.nudge_right()

    # ------------------------------------------------------------------
    # Public Helpers & Slots
    # ------------------------------------------------------------------
    def update_canvas_count(self, count: int) -> None:
        if not _alive(self.views_badge):
            return
        n = max(1, int(count))
        self.views_badge.setText(f"{n} View" if n == 1 else f"{n} Views")
        self.views_badge.setStyleSheet(_PILL_DUAL_QSS if n >= 2 else _PILL_SINGLE_QSS)

    def set_status(self, message: str) -> None:
        if _alive(self.status_label):
            self.status_label.setText(str(message))

    def open_settings_dialog(self) -> None:
        from .settings_dialog import UnifiedSettingsDialog

        def _preview_break(preview_cfg: PluginSettings) -> None:
            self._break_timer.apply_settings(preview_cfg)
            self._break_timer.show_break_dialog(parent=dlg)

        def _preview_save(preview_cfg: PluginSettings) -> None:
            self._break_timer.apply_settings(preview_cfg)
            self._save_reminder.apply_settings(preview_cfg)
            self._save_reminder.show_reminder_now(force=True, parent=dlg)

        dlg = UnifiedSettingsDialog(
            settings_manager=self._settings_mgr,
            test_break_cb=_preview_break,
            test_save_cb=_preview_save,
            parent=self,
        )
        self._settings_dialog_open = True
        try:
            if dlg.exec_():
                self.set_status("Settings saved.")
            else:
                # Restore active timer settings if user previewed & canceled
                self._break_timer.apply_settings(self._settings_mgr.settings)
                self._save_reminder.apply_settings(self._settings_mgr.settings)
        finally:
            self._settings_dialog_open = False
            dlg.deleteLater()

    def _on_refresh_clicked(self) -> None:
        self.refresh_requested.emit()
        self.install_hotkey_filters()
        self.set_status("Refreshed map views and overlays.")

    def _sync_split_btn(self, locked: bool) -> None:
        self.lock_split_btn.blockSignals(True)
        self.lock_split_btn.setChecked(bool(locked))
        self.lock_split_btn.blockSignals(False)

    def _sync_headers_btn(self, hidden: bool) -> None:
        self.hide_headers_btn.blockSignals(True)
        self.hide_headers_btn.setChecked(bool(hidden))
        self.hide_headers_btn.blockSignals(False)

    def _sync_scale_btn(self, locked: bool, scale_val: float) -> None:
        self.scale_lock_btn.blockSignals(True)
        self.scale_lock_btn.setChecked(bool(locked))
        self.scale_lock_btn.blockSignals(False)
        if _alive(self.scale_combo) and scale_val > 0:
            self.scale_combo.blockSignals(True)
            self.scale_combo.setEditText(format_scale_text(scale_val))
            self.scale_combo.blockSignals(False)

    def _sync_xh_btn(self, enabled: bool) -> None:
        self.crosshair_btn.blockSignals(True)
        self.crosshair_btn.setChecked(bool(enabled))
        self.crosshair_btn.blockSignals(False)

    def _sync_pin_btn(self, mode_text: str) -> None:
        is_pinned = "station" in str(mode_text).lower() or "pin" in str(mode_text).lower()
        self.pin_btn.blockSignals(True)
        self.pin_btn.setChecked(is_pinned)
        self.pin_btn.blockSignals(False)

    def _sync_coord_format_combo(self, fmt_text: str) -> None:
        self.coord_format_combo.blockSignals(True)
        self.coord_format_combo.setCurrentText(fmt_text)
        self.coord_format_combo.blockSignals(False)

    def _on_lock_split_toggled(self, checked: bool) -> None:
        self._viewport.set_split_locked(bool(checked))
        self._update_setting(lambda c: setattr(c, "lock_split_enabled", bool(checked)))

    def _on_hide_headers_toggled(self, checked: bool) -> None:
        self._viewport.set_headers_hidden(bool(checked))
        self._update_setting(lambda c: setattr(c, "hide_map_headers", bool(checked)))

    def _on_apply_scale_clicked(self) -> None:
        parsed = parse_scale_text(self.scale_combo.currentText())
        if parsed is None:
            self.set_status("Invalid scale value. Try e.g. 1:10,000 or 2500.")
            return
        self.scale_combo.setEditText(format_scale_text(parsed))
        self._viewport.snap_scale(parsed)
        self._update_setting(lambda c: setattr(c, "scale_value", float(parsed)))

    def _on_scale_lock_toggled(self, checked: bool) -> None:
        parsed = parse_scale_text(self.scale_combo.currentText())
        target = parsed if parsed is not None else self._settings_mgr.settings.scale_value
        self._viewport.set_scale_locked(bool(checked), target_scale=target)
        self._update_setting(
            lambda c: (setattr(c, "scale_lock_enabled", bool(checked)), setattr(c, "scale_value", float(target)))
        )

    def _on_crosshair_toggled(self, checked: bool) -> None:
        self._crosshair.set_enabled(bool(checked))
        self._update_setting(lambda c: setattr(c, "crosshair_enabled", bool(checked)))

    def _on_pin_toggled(self, checked: bool) -> None:
        self._crosshair.set_mode("Stationary" if checked else "Follow Cursor")

    def _on_style_changed(self, text: str) -> None:
        self._crosshair.set_style(text)
        self._update_setting(lambda c: setattr(c, "crosshair_style", text))

    def _on_color_changed(self, text: str) -> None:
        self._crosshair.set_color(text)
        self._update_setting(lambda c: setattr(c, "crosshair_color", text))

    def _on_coord_format_changed(self, text: str) -> None:
        self._crosshair.set_coordinate_format(text)
        self._update_setting(lambda c: setattr(c, "coord_format", text))

    def _on_coord_updated(self, text: str) -> None:
        if _alive(self.coord_readout):
            self.coord_readout.setText(str(text))

    def _on_pin_activated(self, coord_text: str) -> None:
        if not coord_text:
            return
        self.coord_readout.setText(coord_text)
        if self._settings_mgr.settings.crosshair_auto_copy_on_pin:
            self._copy_and_record(coord_text, feedback="Pinned & Copied ✓")
        else:
            self.set_status(f"Pinned: {coord_text}")

    def _refresh_history_ui(self, items: List[str]) -> None:
        if not _alive(self.history_list):
            return
        self.history_list.clear()
        for entry in items:
            item = QListWidgetItem(entry)
            item.setData(Qt.UserRole, entry)
            item.setToolTip(f"Click to copy {entry}")
            self.history_list.addItem(item)

    def _copy_and_record(
        self,
        text: str,
        *,
        record: bool = True,
        feedback: str = "Copied ✓",
    ) -> None:
        clean = " ".join(str(text or "").strip().split())
        if not clean:
            return
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(clean)
        if record:
            self._refresh_history_ui(self._history_store.record(clean))
        self.copy_feedback_label.setText(feedback)
        self._copy_feedback_timer.start()
        self.set_status(f"Copied: {clean}")

    def _on_clear_copy_feedback(self) -> None:
        if _alive(self.copy_feedback_label):
            self.copy_feedback_label.clear()

    def _on_copy_coordinate(self) -> None:
        txt = self.coord_readout.text().strip()
        if not txt:
            self.set_status("No coordinate readout yet.")
            return
        self._copy_and_record(txt, record=True)

    def _on_history_item_clicked(self, item: QListWidgetItem) -> None:
        coord = str(item.data(Qt.UserRole) or "").strip()
        if coord:
            self._copy_and_record(coord, record=False)

    def _on_clear_history(self) -> None:
        self._refresh_history_ui(self._history_store.clear())
        self.set_status("Coordinate history cleared.")

    def _on_goto_clicked(self) -> None:
        raw = self.goto_input.text().strip()
        if not raw:
            self.set_status("Enter a coordinate first.")
            return
        ok, msg = self._crosshair.go_to_coordinate(raw)
        self.set_status(msg)
        if ok and self._crosshair.last_coordinate:
            self.coord_readout.setText(self._crosshair.last_coordinate)

    def _on_sb_quick_changed(self, *_args: object) -> None:
        if self._applying_ui:
            return
        enabled = self.chk_scale_bar.isChecked()
        mode = self.sb_mode_combo.currentText()
        fixed_m = float(self.sb_fixed_spin.value())
        style = self.sb_style_combo.currentText()
        pos = self.sb_pos_combo.currentText()
        self.sb_fixed_spin.setEnabled("fix" in mode.lower())

        def _mut(c: PluginSettings) -> None:
            c.scale_bar_enabled = enabled
            c.scale_bar_mode = mode
            c.scale_bar_fixed_meters = fixed_m
            c.scale_bar_style = style
            c.scale_bar_position = pos

        self._update_setting(_mut)
        self._scale_bar.apply_settings(self._settings_mgr.settings)

    def _on_brk_interval_changed(self, mins: int) -> None:
        if self._applying_ui:
            return
        self._break_timer.set_interval_minutes(int(mins))
        self._update_setting(lambda c: setattr(c, "break_interval_minutes", int(mins)))

    def _on_avatar_combo_changed(self, _idx: int) -> None:
        if self._applying_ui:
            return
        key = str(self.avatar_combo.currentData() or "rotate")
        self._break_timer.set_avatar_theme(key)
        self._update_setting(lambda c: setattr(c, "avatar_theme", key))

    def _on_break_tick(self, rem_sec: int, _active_sec: int, active_hhmm: str) -> None:
        if _alive(self.brk_active_lbl):
            self.brk_active_lbl.setText(f"Active: {active_hhmm}")
        if _alive(self.brk_next_lbl):
            self.brk_next_lbl.setText(f"Next: {format_mmss(rem_sec)}")

    def _on_save_quick_changed(self, *_args: object) -> None:
        if self._applying_ui:
            return
        enabled = self.chk_save_rem.isChecked()
        mins = int(self.save_interval_spin.value())
        mode = str(self.save_mode_combo.currentData() or "canvas_message")
        self._save_reminder.set_enabled(enabled)
        self._save_reminder.set_interval_minutes(mins)
        self._save_reminder.set_mode(SaveReminderMode.from_value(mode))

        def _mut(c: PluginSettings) -> None:
            c.save_reminder_enabled = enabled
            c.save_reminder_interval_minutes = mins
            c.save_reminder_mode = mode

        self._update_setting(_mut)

    def _on_save_tick(self, rem_sec: int, _since_sec: int, is_dirty: bool) -> None:
        if _alive(self.save_next_lbl):
            self.save_next_lbl.setText(
                f"Next: {format_mmss(rem_sec)}" if self._save_reminder.enabled else "Paused"
            )
        if _alive(self.save_state_lbl):
            if is_dirty:
                self.save_state_lbl.setText("Unsaved edits")
                self.save_state_lbl.setStyleSheet("color: #b45309; font-weight: 700; font-size: 11px;")
            else:
                self.save_state_lbl.setText("Saved")
                self.save_state_lbl.setStyleSheet("color: #15803d; font-weight: 700; font-size: 11px;")

    # ------------------------------------------------------------------
    # Teardown
    # ------------------------------------------------------------------
    def teardown(self) -> None:
        if self._teardown_done:
            return
        self._teardown_done = True
        if _alive(self._copy_feedback_timer):
            self._copy_feedback_timer.stop()
        self._remove_hotkey_filters()
