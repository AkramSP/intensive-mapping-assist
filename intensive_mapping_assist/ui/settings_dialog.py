# -*- coding: utf-8 -*-
"""Unified Single-Window Settings Dialog for Intensive Mapping Assist."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, Optional

try:
    from qgis.PyQt.QtCore import QSize, Qt
    from qgis.PyQt.QtGui import QColor, QIcon, QKeySequence, QPixmap
    from qgis.PyQt.QtWidgets import (
        QButtonGroup,
        QCheckBox,
        QColorDialog,
        QComboBox,
        QDialog,
        QDialogButtonBox,
        QDoubleSpinBox,
        QFileDialog,
        QFormLayout,
        QFrame,
        QGridLayout,
        QGroupBox,
        QHBoxLayout,
        QKeySequenceEdit,
        QLabel,
        QLineEdit,
        QListWidget,
        QListWidgetItem,
        QMessageBox,
        QPushButton,
        QScrollArea,
        QSlider,
        QSpinBox,
        QStackedWidget,
        QToolButton,
        QVBoxLayout,
        QWidget,
    )
except ImportError:  # pragma: no cover
    from PyQt5.QtCore import QSize, Qt  # type: ignore[no-redef]
    from PyQt5.QtGui import QColor, QIcon, QKeySequence, QPixmap  # type: ignore[no-redef]
    from PyQt5.QtWidgets import (  # type: ignore[no-redef]
        QButtonGroup,
        QCheckBox,
        QColorDialog,
        QComboBox,
        QDialog,
        QDialogButtonBox,
        QDoubleSpinBox,
        QFileDialog,
        QFormLayout,
        QFrame,
        QGridLayout,
        QGroupBox,
        QHBoxLayout,
        QKeySequenceEdit,
        QLabel,
        QLineEdit,
        QListWidget,
        QListWidgetItem,
        QMessageBox,
        QPushButton,
        QScrollArea,
        QSlider,
        QSpinBox,
        QStackedWidget,
        QToolButton,
        QVBoxLayout,
        QWidget,
    )

from ..core.break_timer import AVATAR_CATALOG
from ..core.crosshair_overlay import CROSSHAIR_COLOR_PRESETS
from ..core.icon_factory import format_tooltip, get_icon
from ..core.settings_manager import (
    COORD_FORMAT_OPTIONS,
    CROSSHAIR_STYLE_OPTIONS,
    DEFAULT_HOTKEYS,
    DEFAULT_SCALE_PRESETS,
    HOTKEY_ACTION_SPECS,
    PluginSettings,
    SCALE_BAR_MODE_OPTIONS,
    SCALE_BAR_POSITION_OPTIONS,
    SCALE_BAR_STYLE_OPTIONS,
    SCALE_BAR_UNIT_OPTIONS,
    SettingsManager,
    canonical_shortcut_key,
    find_hotkey_conflicts,
    find_qgis_shortcut_warnings,
    normalize_scale_presets,
    normalize_shortcut,
)

_DUP_QSS = "QKeySequenceEdit { border: 1px solid #dc2626; background-color: #fef2f2; }"
_WARN_QSS = "QKeySequenceEdit { border: 1px solid #d97706; background-color: #fffbeb; }"


class UnifiedSettingsDialog(QDialog):
    """Single-window settings hub for Viewport, Crosshair, Scale Bar, Timers/Avatars, and Hotkeys."""

    def __init__(
        self,
        settings_manager: SettingsManager,
        *,
        test_break_cb: Optional[Callable[[PluginSettings], None]] = None,
        test_save_cb: Optional[Callable[[PluginSettings], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("ImaUnifiedSettingsDialog")
        self.setWindowTitle("Intensive Mapping Assist - Settings")
        self.setMinimumSize(760, 560)
        self.resize(840, 620)

        self._settings_manager = settings_manager
        self._test_break_cb = test_break_cb
        self._test_save_cb = test_save_cb

        self.hotkey_edits: Dict[str, QKeySequenceEdit] = {}
        self.avatar_buttons: Dict[str, QToolButton] = {}
        self._avatar_btn_group = QButtonGroup(self)
        self._avatar_btn_group.setExclusive(True)
        self._selected_avatar_theme: str = "rotate"
        self._crosshair_custom_hex: str = "#00FFFF"
        self._scale_bar_color_hex: str = "#FFFFFF"

        self._build_ui()
        self._load_settings(self._settings_manager.settings)
        self._update_hotkey_warnings()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(8)

        body = QHBoxLayout()
        body.setSpacing(10)

        self.nav_list = QListWidget(self)
        self.nav_list.setObjectName("SettingsNavList")
        self.nav_list.setFixedWidth(182)
        self.nav_list.setIconSize(QSize(18, 18))
        self.nav_list.setStyleSheet(
            "QListWidget { background-color: #f8fafc; border: 1px solid #cbd5e1; "
            "border-radius: 6px; padding: 4px; font-weight: 600; }"
            "QListWidget::item { padding: 8px 10px; border-radius: 4px; }"
            "QListWidget::item:selected { background-color: #0d9488; color: #ffffff; }"
        )
        for label, icon_name in (
            ("Viewport & Scale", "lock_split"),
            ("Crosshair & Coords", "crosshair"),
            ("Live Scale Bar", "scale_bar"),
            ("Timers & Avatars", "avatar"),
            ("Keyboard Shortcuts", "keyboard"),
        ):
            item = QListWidgetItem(get_icon(icon_name, 18), label)
            self.nav_list.addItem(item)

        self.stack = QStackedWidget(self)
        self.stack.addWidget(self._build_viewport_page())
        self.stack.addWidget(self._build_crosshair_page())
        self.stack.addWidget(self._build_scale_bar_page())
        self.stack.addWidget(self._build_timers_page())
        self.stack.addWidget(self._build_hotkeys_page())

        self.nav_list.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav_list.setCurrentRow(0)

        body.addWidget(self.nav_list)
        body.addWidget(self.stack, 1)
        outer.addLayout(body, 1)

        # Footer buttons
        footer = QHBoxLayout()
        self.reset_all_btn = QPushButton("Reset All Defaults", self)
        self.reset_all_btn.clicked.connect(self._on_reset_all_defaults)
        footer.addWidget(self.reset_all_btn)
        footer.addStretch(1)

        self.button_box = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel, Qt.Horizontal, self
        )
        self.button_box.accepted.connect(self._on_save_accepted)
        self.button_box.rejected.connect(self.reject)
        footer.addWidget(self.button_box)
        outer.addLayout(footer)

    @staticmethod
    def _wrap_page(widget: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(widget)
        return scroll

    def _build_viewport_page(self) -> QScrollArea:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)

        grp_split = QGroupBox("Split View && Map Headers", page)
        form = QVBoxLayout(grp_split)
        self.chk_lock_split = QCheckBox("Lock 50/50 split automatically when 2 map views are open", grp_split)
        self.chk_hide_headers = QCheckBox("Hide dock headers on all docked map views", grp_split)
        self.chk_hide_native_tb = QCheckBox(
            "Also hide internal mini-toolbar inside native QGIS New Map View docks", grp_split
        )
        form.addWidget(self.chk_lock_split)
        form.addWidget(self.chk_hide_headers)
        form.addWidget(self.chk_hide_native_tb)
        layout.addWidget(grp_split)

        grp_scale = QGroupBox("Scale Lock && Preset Templates", page)
        s_layout = QVBoxLayout(grp_scale)
        top_form = QFormLayout()
        self.chk_scale_lock = QCheckBox("Enable Scale Lock on startup", grp_scale)
        self.scale_value_spin = QDoubleSpinBox(grp_scale)
        self.scale_value_spin.setRange(10.0, 100_000_000.0)
        self.scale_value_spin.setDecimals(1)
        self.scale_value_spin.setPrefix("1:")
        self.scale_value_spin.setGroupSeparatorShown(True)
        top_form.addRow(self.chk_scale_lock)
        top_form.addRow("Target Scale:", self.scale_value_spin)
        s_layout.addLayout(top_form)

        s_layout.addWidget(QLabel("Dropdown Scale Presets (one denominator per entry):", grp_scale))
        self.scale_presets_list = QListWidget(grp_scale)
        self.scale_presets_list.setMaximumHeight(165)
        s_layout.addWidget(self.scale_presets_list)

        add_row = QHBoxLayout()
        self.new_preset_input = QLineEdit(grp_scale)
        self.new_preset_input.setPlaceholderText("e.g. 12500 or 1:12,500")
        self.add_preset_btn = QPushButton("Add Preset", grp_scale)
        self.add_preset_btn.clicked.connect(self._on_add_scale_preset)
        self.remove_preset_btn = QPushButton("Remove Selected", grp_scale)
        self.remove_preset_btn.clicked.connect(self._on_remove_scale_preset)
        self.reset_presets_btn = QPushButton("Default Presets", grp_scale)
        self.reset_presets_btn.clicked.connect(self._on_reset_scale_presets)
        add_row.addWidget(self.new_preset_input, 1)
        add_row.addWidget(self.add_preset_btn)
        add_row.addWidget(self.remove_preset_btn)
        add_row.addWidget(self.reset_presets_btn)
        s_layout.addLayout(add_row)
        layout.addWidget(grp_scale)
        layout.addStretch(1)
        return self._wrap_page(page)

    def _build_crosshair_page(self) -> QScrollArea:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)

        grp_xh = QGroupBox("Crosshair Overlay", page)
        form = QFormLayout(grp_xh)
        self.chk_xh_enabled = QCheckBox("Show synchronized crosshair overlay", grp_xh)
        self.xh_style_combo = QComboBox(grp_xh)
        self.xh_style_combo.addItems(list(CROSSHAIR_STYLE_OPTIONS))

        color_row = QHBoxLayout()
        self.xh_color_combo = QComboBox(grp_xh)
        self.xh_color_combo.addItems(list(CROSSHAIR_COLOR_PRESETS.keys()) + ["Custom"])
        self.xh_color_combo.currentTextChanged.connect(self._on_xh_color_combo_changed)
        self.xh_color_pick_btn = QPushButton("Pick Color...", grp_xh)
        self.xh_color_pick_btn.clicked.connect(self._on_pick_xh_color)
        self.xh_color_swatch = QLabel("   ", grp_xh)
        self.xh_color_swatch.setFixedSize(26, 20)
        self.xh_color_swatch.setFrameShape(QFrame.Box)
        color_row.addWidget(self.xh_color_combo, 1)
        color_row.addWidget(self.xh_color_pick_btn)
        color_row.addWidget(self.xh_color_swatch)

        self.xh_width_spin = QSpinBox(grp_xh)
        self.xh_width_spin.setRange(1, 3)
        self.xh_width_spin.setSuffix(" px")

        self.xh_box_spin = QDoubleSpinBox(grp_xh)
        self.xh_box_spin.setRange(1.0, 10000.0)
        self.xh_box_spin.setDecimals(1)
        self.xh_box_spin.setSuffix(" m")

        self.xh_nudge_spin = QDoubleSpinBox(grp_xh)
        self.xh_nudge_spin.setRange(0.1, 50000.0)
        self.xh_nudge_spin.setDecimals(1)
        self.xh_nudge_spin.setSuffix(" m")

        self.chk_xh_preserve_cursor = QCheckBox(
            "Preserve active QGIS digitizing / editing tool cursors", grp_xh
        )
        self.chk_xh_auto_copy = QCheckBox(
            "Auto-copy live coordinate to clipboard & history when pinned", grp_xh
        )

        form.addRow(self.chk_xh_enabled)
        form.addRow("Reticle Style:", self.xh_style_combo)
        form.addRow("Color:", color_row)
        form.addRow("Line Width:", self.xh_width_spin)
        form.addRow("Reference Box Size:", self.xh_box_spin)
        form.addRow("Nudge Step Size:", self.xh_nudge_spin)
        form.addRow(self.chk_xh_preserve_cursor)
        form.addRow(self.chk_xh_auto_copy)
        layout.addWidget(grp_xh)

        grp_coord = QGroupBox("Coordinate Readout && Go-To", page)
        c_form = QFormLayout(grp_coord)
        self.coord_format_combo = QComboBox(grp_coord)
        self.coord_format_combo.addItems(list(COORD_FORMAT_OPTIONS))
        self.dd_precision_spin = QSpinBox(grp_coord)
        self.dd_precision_spin.setRange(3, 8)
        self.dd_precision_spin.setSuffix(" decimals")
        c_form.addRow("Default Format:", self.coord_format_combo)
        c_form.addRow("Lat/Lon DD Precision:", self.dd_precision_spin)
        note = QLabel(
            "Tip: Go-To automatically detects MGRS, Lat/Lon DD, Lat/Lon DMS, UTM, and Plus Codes regardless of the active dropdown format.",
            grp_coord,
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #475569; font-size: 11px;")
        c_form.addRow(note)
        layout.addWidget(grp_coord)
        layout.addStretch(1)
        return self._wrap_page(page)

    def _build_scale_bar_page(self) -> QScrollArea:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)

        grp = QGroupBox("Adjustable Live Tick-Mark Scale Bar", page)
        form = QFormLayout(grp)

        self.chk_sb_enabled = QCheckBox("Show live scale bar overlay on map canvas", grp)
        self.sb_mode_combo = QComboBox(grp)
        self.sb_mode_combo.addItems(list(SCALE_BAR_MODE_OPTIONS))
        self.sb_mode_combo.currentTextChanged.connect(self._on_sb_mode_changed)

        self.sb_fixed_spin = QDoubleSpinBox(grp)
        self.sb_fixed_spin.setRange(1.0, 1_000_000.0)
        self.sb_fixed_spin.setDecimals(1)
        self.sb_fixed_spin.setSuffix(" m")

        self.sb_units_combo = QComboBox(grp)
        self.sb_units_combo.addItems(list(SCALE_BAR_UNIT_OPTIONS))

        self.sb_style_combo = QComboBox(grp)
        self.sb_style_combo.addItems(list(SCALE_BAR_STYLE_OPTIONS))

        self.sb_divisions_spin = QSpinBox(grp)
        self.sb_divisions_spin.setRange(2, 10)
        self.chk_sb_minor_ticks = QCheckBox("Draw minor half-step tick marks", grp)

        self.sb_position_combo = QComboBox(grp)
        self.sb_position_combo.addItems(list(SCALE_BAR_POSITION_OPTIONS))

        self.sb_width_spin = QSpinBox(grp)
        self.sb_width_spin.setRange(100, 420)
        self.sb_width_spin.setSuffix(" px")

        sb_color_row = QHBoxLayout()
        self.sb_color_btn = QPushButton("Choose Color...", grp)
        self.sb_color_btn.clicked.connect(self._on_pick_sb_color)
        self.sb_color_swatch = QLabel("   ", grp)
        self.sb_color_swatch.setFixedSize(32, 20)
        self.sb_color_swatch.setFrameShape(QFrame.Box)
        sb_color_row.addWidget(self.sb_color_swatch)
        sb_color_row.addWidget(self.sb_color_btn)
        sb_color_row.addStretch(1)

        op_row = QHBoxLayout()
        self.sb_opacity_slider = QSlider(Qt.Horizontal, grp)
        self.sb_opacity_slider.setRange(30, 100)
        self.sb_opacity_label = QLabel("92%", grp)
        self.sb_opacity_slider.valueChanged.connect(
            lambda v: self.sb_opacity_label.setText(f"{int(v)}%")
        )
        op_row.addWidget(self.sb_opacity_slider, 1)
        op_row.addWidget(self.sb_opacity_label)

        self.chk_sb_backdrop = QCheckBox("Draw subtle translucent backdrop pill", grp)
        self.chk_sb_all_canvases = QCheckBox("Show on all open map views (not just main canvas)", grp)

        form.addRow(self.chk_sb_enabled)
        form.addRow("Scale Mode:", self.sb_mode_combo)
        form.addRow("Fixed Ground Length:", self.sb_fixed_spin)
        form.addRow("Units:", self.sb_units_combo)
        form.addRow("Visual Style:", self.sb_style_combo)
        form.addRow("Major Divisions:", self.sb_divisions_spin)
        form.addRow(self.chk_sb_minor_ticks)
        form.addRow("Canvas Position:", self.sb_position_combo)
        form.addRow("Target Screen Width:", self.sb_width_spin)
        form.addRow("Color:", sb_color_row)
        form.addRow("Opacity:", op_row)
        form.addRow(self.chk_sb_backdrop)
        form.addRow(self.chk_sb_all_canvases)

        layout.addWidget(grp)
        layout.addStretch(1)
        return self._wrap_page(page)

    def _build_timers_page(self) -> QScrollArea:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)

        # ---- Ergonomic Break Timer ----
        grp_brk = QGroupBox("Ergonomic Eye-Rest Break Timer", page)
        b_form = QFormLayout(grp_brk)
        self.brk_interval_spin = QSpinBox(grp_brk)
        self.brk_interval_spin.setRange(5, 120)
        self.brk_interval_spin.setSuffix(" min")
        self.brk_snooze_spin = QSpinBox(grp_brk)
        self.brk_snooze_spin.setRange(1, 30)
        self.brk_snooze_spin.setSuffix(" min")
        self.chk_brk_popup = QCheckBox("Show pop-up modal automatically when break is due", grp_brk)
        self.chk_brk_autopause = QCheckBox("Auto-pause timer when QGIS is minimized or closed", grp_brk)

        btn_test_brk = QPushButton("Preview Break Modal", grp_brk)
        btn_test_brk.clicked.connect(self._on_test_break_clicked)

        b_form.addRow("Break Interval:", self.brk_interval_spin)
        b_form.addRow("Snooze Duration:", self.brk_snooze_spin)
        b_form.addRow(self.chk_brk_popup)
        b_form.addRow(self.chk_brk_autopause)
        b_form.addRow("", btn_test_brk)
        layout.addWidget(grp_brk)

        # ---- Visual Avatar Gallery ----
        grp_av = QGroupBox("Reminder Avatars (8 Original GPL-Safe SVGs + Custom Image)", page)
        av_layout = QVBoxLayout(grp_av)

        mode_row = QHBoxLayout()
        for key, label in (("rotate", "Rotate All"), ("random", "Random"), ("custom", "Custom Image")):
            btn = QToolButton(grp_av)
            btn.setText(label)
            btn.setCheckable(True)
            btn.setProperty("avatar_key", key)
            btn.setStyleSheet(
                "QToolButton { padding: 5px 10px; border: 1px solid #cbd5e1; border-radius: 5px; }"
                "QToolButton:checked { background-color: #0d9488; color: #ffffff; font-weight: 700; }"
            )
            btn.clicked.connect(self._on_avatar_btn_clicked)
            self._avatar_btn_group.addButton(btn)
            self.avatar_buttons[key] = btn
            mode_row.addWidget(btn)
        mode_row.addStretch(1)
        av_layout.addLayout(mode_row)

        grid = QGridLayout()
        grid.setSpacing(6)
        for idx, spec in enumerate(AVATAR_CATALOG):
            btn = QToolButton(grp_av)
            btn.setCheckable(True)
            btn.setProperty("avatar_key", spec.key)
            btn.setText(spec.display_name)
            btn.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            btn.setFixedSize(118, 92)
            if spec.svg_path.is_file():
                btn.setIcon(QIcon(str(spec.svg_path)))
                btn.setIconSize(QSize(56, 56))
            btn.setStyleSheet(
                "QToolButton { background-color: #ffffff; border: 1.5px solid #cbd5e1; "
                "border-radius: 8px; font-size: 10.5px; padding: 4px; }"
                "QToolButton:checked { border: 2.5px solid #0d9488; background-color: #f0fdfa; font-weight: 700; }"
            )
            btn.clicked.connect(self._on_avatar_btn_clicked)
            self._avatar_btn_group.addButton(btn)
            self.avatar_buttons[spec.key] = btn
            grid.addWidget(btn, idx // 4, idx % 4)
        av_layout.addLayout(grid)

        custom_row = QHBoxLayout()
        self.custom_avatar_input = QLineEdit(grp_av)
        self.custom_avatar_input.setPlaceholderText("Optional local .png / .svg / .jpg image for your own avatar...")
        self.browse_avatar_btn = QPushButton("Browse...", grp_av)
        self.browse_avatar_btn.clicked.connect(self._on_browse_custom_avatar)
        custom_row.addWidget(QLabel("Custom:", grp_av))
        custom_row.addWidget(self.custom_avatar_input, 1)
        custom_row.addWidget(self.browse_avatar_btn)
        av_layout.addLayout(custom_row)
        layout.addWidget(grp_av)

        # ---- Smart Project Save Reminder ----
        grp_save = QGroupBox("Smart Project Save Reminder", page)
        sv_form = QFormLayout(grp_save)
        self.chk_save_enabled = QCheckBox("Enable Project Save Reminder", grp_save)
        self.save_interval_spin = QSpinBox(grp_save)
        self.save_interval_spin.setRange(1, 120)
        self.save_interval_spin.setSuffix(" min")
        self.save_snooze_spin = QSpinBox(grp_save)
        self.save_snooze_spin.setRange(1, 30)
        self.save_snooze_spin.setSuffix(" min")
        self.save_mode_combo = QComboBox(grp_save)
        self.save_mode_combo.addItem("Canvas Message Bar (top of QGIS map)", "canvas_message")
        self.save_mode_combo.addItem("Fun Pop-up Modal (with avatar)", "popup")
        self.chk_save_only_dirty = QCheckBox(
            "Only remind when the QGIS project has unsaved changes", grp_save
        )
        btn_test_save = QPushButton("Preview Save Reminder", grp_save)
        btn_test_save.clicked.connect(self._on_test_save_clicked)

        sv_form.addRow(self.chk_save_enabled)
        sv_form.addRow("Remind Every:", self.save_interval_spin)
        sv_form.addRow("Snooze Duration:", self.save_snooze_spin)
        sv_form.addRow("Notification Style:", self.save_mode_combo)
        sv_form.addRow(self.chk_save_only_dirty)
        sv_form.addRow("", btn_test_save)
        layout.addWidget(grp_save)
        layout.addStretch(1)
        return self._wrap_page(page)

    def _build_hotkeys_page(self) -> QScrollArea:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(8)

        hdr = QHBoxLayout()
        info = QLabel(
            "Customize every shortcut freely. Defaults use Alt+Shift+* (and backtick for Pin) "
            "to avoid conflicting with built-in QGIS shortcuts.",
            page,
        )
        info.setWordWrap(True)
        info.setStyleSheet("color: #475569; font-size: 11px;")
        btn_defaults = QPushButton("Reset Defaults", page)
        btn_defaults.clicked.connect(self._on_reset_hotkeys_defaults)
        btn_clear_all = QPushButton("Clear All", page)
        btn_clear_all.clicked.connect(self._on_clear_all_hotkeys)
        hdr.addWidget(info, 1)
        hdr.addWidget(btn_defaults)
        hdr.addWidget(btn_clear_all)
        layout.addLayout(hdr)

        grp = QGroupBox("Plugin Actions", page)
        form = QFormLayout(grp)
        form.setSpacing(6)
        for action_id, label, default_seq, desc in HOTKEY_ACTION_SPECS:
            row = QHBoxLayout()
            row.setSpacing(4)
            edit = QKeySequenceEdit(grp)
            edit.setObjectName(f"HotkeyEdit_{action_id}")
            edit.setToolTip(format_tooltip(label, desc, default_seq))
            edit.keySequenceChanged.connect(self._update_hotkey_warnings)

            btn_clr = QPushButton("Clear", grp)
            btn_clr.setFixedWidth(50)
            btn_clr.setProperty("action_id", action_id)
            btn_clr.clicked.connect(self._on_clear_single_hotkey)

            btn_def = QPushButton("Default", grp)
            btn_def.setFixedWidth(60)
            btn_def.setProperty("action_id", action_id)
            btn_def.clicked.connect(self._on_reset_single_hotkey)

            row.addWidget(edit, 1)
            row.addWidget(btn_clr)
            row.addWidget(btn_def)
            form.addRow(f"{label}:", row)
            self.hotkey_edits[action_id] = edit
        layout.addWidget(grp)

        self.hotkey_dup_label = QLabel("", page)
        self.hotkey_dup_label.setObjectName("HotkeyDuplicateLabel")
        self.hotkey_dup_label.setWordWrap(True)
        self.hotkey_dup_label.setStyleSheet(
            "QLabel { color: #b91c1c; background-color: #fef2f2; "
            "border: 1px solid #fecaca; border-radius: 5px; padding: 6px; font-weight: 600; }"
        )
        self.hotkey_dup_label.hide()
        layout.addWidget(self.hotkey_dup_label)

        self.hotkey_qgis_warn_label = QLabel("", page)
        self.hotkey_qgis_warn_label.setObjectName("HotkeyQgisWarnLabel")
        self.hotkey_qgis_warn_label.setWordWrap(True)
        self.hotkey_qgis_warn_label.setStyleSheet(
            "QLabel { color: #92400e; background-color: #fffbeb; "
            "border: 1px solid #fde68a; border-radius: 5px; padding: 6px; font-weight: 600; }"
        )
        self.hotkey_qgis_warn_label.hide()
        layout.addWidget(self.hotkey_qgis_warn_label)

        layout.addStretch(1)
        return self._wrap_page(page)

    # ------------------------------------------------------------------
    # Load & Collect
    # ------------------------------------------------------------------
    def _set_swatch(self, lbl: QLabel, hex_color: str) -> None:
        c = QColor(hex_color)
        if not c.isValid():
            c = QColor("#FFFFFF")
        lbl.setStyleSheet(
            f"background-color: {c.name()}; border: 1px solid #475569; border-radius: 3px;"
        )

    def _populate_scale_presets(self, presets: List[int]) -> None:
        self.scale_presets_list.clear()
        for val in normalize_scale_presets(presets):
            item = QListWidgetItem(f"1:{val:,}")
            item.setData(Qt.UserRole, int(val))
            self.scale_presets_list.addItem(item)

    def _load_settings(self, cfg: PluginSettings) -> None:
        # Viewport & Scale
        self.chk_lock_split.setChecked(cfg.lock_split_enabled)
        self.chk_hide_headers.setChecked(cfg.hide_map_headers)
        self.chk_hide_native_tb.setChecked(cfg.hide_native_map_toolbar)
        self.chk_scale_lock.setChecked(cfg.scale_lock_enabled)
        self.scale_value_spin.setValue(float(cfg.scale_value))
        self._populate_scale_presets(cfg.scale_presets)

        # Crosshair & Coords
        self.chk_xh_enabled.setChecked(cfg.crosshair_enabled)
        self.xh_style_combo.setCurrentText(cfg.crosshair_style)
        if cfg.crosshair_color in CROSSHAIR_COLOR_PRESETS:
            self.xh_color_combo.setCurrentText(cfg.crosshair_color)
            self._crosshair_custom_hex = CROSSHAIR_COLOR_PRESETS[cfg.crosshair_color]
        else:
            self.xh_color_combo.setCurrentText("Custom")
            self._crosshair_custom_hex = cfg.crosshair_color
        self._set_swatch(self.xh_color_swatch, self._crosshair_custom_hex)
        self.xh_width_spin.setValue(cfg.crosshair_line_width)
        self.xh_box_spin.setValue(cfg.crosshair_box_meters)
        self.xh_nudge_spin.setValue(cfg.crosshair_nudge_meters)
        self.chk_xh_preserve_cursor.setChecked(cfg.crosshair_preserve_tool_cursor)
        self.chk_xh_auto_copy.setChecked(cfg.crosshair_auto_copy_on_pin)
        self.coord_format_combo.setCurrentText(cfg.coord_format)
        self.dd_precision_spin.setValue(cfg.dd_precision)

        # Scale Bar
        self.chk_sb_enabled.setChecked(cfg.scale_bar_enabled)
        self.sb_mode_combo.setCurrentText(cfg.scale_bar_mode)
        self.sb_fixed_spin.setValue(cfg.scale_bar_fixed_meters)
        self._on_sb_mode_changed(cfg.scale_bar_mode)
        self.sb_units_combo.setCurrentText(cfg.scale_bar_units)
        self.sb_style_combo.setCurrentText(cfg.scale_bar_style)
        self.sb_divisions_spin.setValue(cfg.scale_bar_divisions)
        self.chk_sb_minor_ticks.setChecked(cfg.scale_bar_minor_ticks)
        self.sb_position_combo.setCurrentText(cfg.scale_bar_position)
        self.sb_width_spin.setValue(cfg.scale_bar_target_width_px)
        self._scale_bar_color_hex = cfg.scale_bar_color
        self._set_swatch(self.sb_color_swatch, self._scale_bar_color_hex)
        self.sb_opacity_slider.setValue(cfg.scale_bar_opacity)
        self.chk_sb_backdrop.setChecked(cfg.scale_bar_backdrop)
        self.chk_sb_all_canvases.setChecked(cfg.scale_bar_all_canvases)

        # Timers & Avatars
        self.brk_interval_spin.setValue(cfg.break_interval_minutes)
        self.brk_snooze_spin.setValue(cfg.break_snooze_minutes)
        self.chk_brk_popup.setChecked(cfg.break_auto_popup)
        self.chk_brk_autopause.setChecked(cfg.break_auto_pause_minimize)
        self._selected_avatar_theme = cfg.avatar_theme if cfg.avatar_theme in self.avatar_buttons else "rotate"
        self.avatar_buttons[self._selected_avatar_theme].setChecked(True)
        self.custom_avatar_input.setText(cfg.custom_avatar_path)

        self.chk_save_enabled.setChecked(cfg.save_reminder_enabled)
        self.save_interval_spin.setValue(cfg.save_reminder_interval_minutes)
        self.save_snooze_spin.setValue(cfg.save_reminder_snooze_minutes)
        idx = self.save_mode_combo.findData(cfg.save_reminder_mode)
        self.save_mode_combo.setCurrentIndex(max(0, idx))
        self.chk_save_only_dirty.setChecked(cfg.save_reminder_only_when_dirty)

        # Hotkeys
        for action_id, _lbl, _def, _desc in HOTKEY_ACTION_SPECS:
            edit = self.hotkey_edits[action_id]
            edit.blockSignals(True)
            seq_txt = cfg.hotkeys.get(action_id, "")
            edit.setKeySequence(QKeySequence(seq_txt) if seq_txt else QKeySequence())
            edit.blockSignals(False)

    def collect_settings(self) -> PluginSettings:
        presets: List[int] = []
        for i in range(self.scale_presets_list.count()):
            item = self.scale_presets_list.item(i)
            if item is not None:
                presets.append(int(item.data(Qt.UserRole)))
        xh_color_sel = self.xh_color_combo.currentText()
        xh_color = self._crosshair_custom_hex if xh_color_sel == "Custom" else xh_color_sel

        hotkeys: Dict[str, str] = {}
        for action_id, _lbl, _def, _desc in HOTKEY_ACTION_SPECS:
            raw = self.hotkey_edits[action_id].keySequence().toString(QKeySequence.PortableText)
            hotkeys[action_id] = normalize_shortcut(raw)

        return PluginSettings(
            lock_split_enabled=self.chk_lock_split.isChecked(),
            hide_map_headers=self.chk_hide_headers.isChecked(),
            hide_native_map_toolbar=self.chk_hide_native_tb.isChecked(),
            scale_lock_enabled=self.chk_scale_lock.isChecked(),
            scale_value=float(self.scale_value_spin.value()),
            scale_presets=normalize_scale_presets(presets),
            crosshair_enabled=self.chk_xh_enabled.isChecked(),
            crosshair_style=self.xh_style_combo.currentText(),
            crosshair_color=xh_color,
            crosshair_line_width=int(self.xh_width_spin.value()),
            crosshair_box_meters=float(self.xh_box_spin.value()),
            crosshair_nudge_meters=float(self.xh_nudge_spin.value()),
            crosshair_preserve_tool_cursor=self.chk_xh_preserve_cursor.isChecked(),
            crosshair_auto_copy_on_pin=self.chk_xh_auto_copy.isChecked(),
            coord_format=self.coord_format_combo.currentText(),
            dd_precision=int(self.dd_precision_spin.value()),
            scale_bar_enabled=self.chk_sb_enabled.isChecked(),
            scale_bar_mode=self.sb_mode_combo.currentText(),
            scale_bar_fixed_meters=float(self.sb_fixed_spin.value()),
            scale_bar_units=self.sb_units_combo.currentText(),
            scale_bar_divisions=int(self.sb_divisions_spin.value()),
            scale_bar_minor_ticks=self.chk_sb_minor_ticks.isChecked(),
            scale_bar_style=self.sb_style_combo.currentText(),
            scale_bar_position=self.sb_position_combo.currentText(),
            scale_bar_target_width_px=int(self.sb_width_spin.value()),
            scale_bar_color=self._scale_bar_color_hex,
            scale_bar_opacity=int(self.sb_opacity_slider.value()),
            scale_bar_backdrop=self.chk_sb_backdrop.isChecked(),
            scale_bar_all_canvases=self.chk_sb_all_canvases.isChecked(),
            break_interval_minutes=int(self.brk_interval_spin.value()),
            break_snooze_minutes=int(self.brk_snooze_spin.value()),
            break_auto_popup=self.chk_brk_popup.isChecked(),
            break_auto_pause_minimize=self.chk_brk_autopause.isChecked(),
            avatar_theme=self._selected_avatar_theme,
            custom_avatar_path=self.custom_avatar_input.text().strip(),
            save_reminder_enabled=self.chk_save_enabled.isChecked(),
            save_reminder_interval_minutes=int(self.save_interval_spin.value()),
            save_reminder_snooze_minutes=int(self.save_snooze_spin.value()),
            save_reminder_mode=str(self.save_mode_combo.currentData() or "canvas_message"),
            save_reminder_only_when_dirty=self.chk_save_only_dirty.isChecked(),
            hotkeys=hotkeys,
        )

    # ------------------------------------------------------------------
    # Slots & Conflict Checks
    # ------------------------------------------------------------------
    def _on_add_scale_preset(self) -> None:
        raw = self.new_preset_input.text().replace("1:", "").replace(",", "").replace(" ", "").strip()
        try:
            val = int(round(float(raw)))
        except ValueError:
            return
        if not (10 <= val <= 100_000_000):
            return
        current = [int(self.scale_presets_list.item(i).data(Qt.UserRole)) for i in range(self.scale_presets_list.count())]
        if val not in current:
            current.append(val)
        self._populate_scale_presets(current)
        self.new_preset_input.clear()

    def _on_remove_scale_preset(self) -> None:
        row = self.scale_presets_list.currentRow()
        if row >= 0 and self.scale_presets_list.count() > 1:
            self.scale_presets_list.takeItem(row)

    def _on_reset_scale_presets(self) -> None:
        self._populate_scale_presets(list(DEFAULT_SCALE_PRESETS))

    def _on_xh_color_combo_changed(self, text: str) -> None:
        if text in CROSSHAIR_COLOR_PRESETS:
            self._crosshair_custom_hex = CROSSHAIR_COLOR_PRESETS[text]
            self._set_swatch(self.xh_color_swatch, self._crosshair_custom_hex)

    def _on_pick_xh_color(self) -> None:
        chosen = QColorDialog.getColor(QColor(self._crosshair_custom_hex), self, "Pick Crosshair Color")
        if chosen.isValid():
            self._crosshair_custom_hex = chosen.name().upper()
            self.xh_color_combo.setCurrentText("Custom")
            self._set_swatch(self.xh_color_swatch, self._crosshair_custom_hex)

    def _on_sb_mode_changed(self, text: str) -> None:
        self.sb_fixed_spin.setEnabled("fix" in str(text).lower())

    def _on_pick_sb_color(self) -> None:
        chosen = QColorDialog.getColor(QColor(self._scale_bar_color_hex), self, "Pick Scale Bar Color")
        if chosen.isValid():
            self._scale_bar_color_hex = chosen.name().upper()
            self._set_swatch(self.sb_color_swatch, self._scale_bar_color_hex)

    def _on_avatar_btn_clicked(self) -> None:
        btn = self.sender()
        if btn is not None:
            self._selected_avatar_theme = str(btn.property("avatar_key") or "rotate")

    def _on_browse_custom_avatar(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "Select Custom Avatar Image",
            self.custom_avatar_input.text().strip(),
            "Images (*.png *.svg *.jpg *.jpeg *.webp);;All Files (*)",
        )
        if chosen:
            self.custom_avatar_input.setText(chosen)
            self._selected_avatar_theme = "custom"
            self.avatar_buttons["custom"].setChecked(True)

    def _on_test_break_clicked(self) -> None:
        if self._test_break_cb is not None:
            self._test_break_cb(self.collect_settings())

    def _on_test_save_clicked(self) -> None:
        if self._test_save_cb is not None:
            self._test_save_cb(self.collect_settings())

    def _on_clear_single_hotkey(self) -> None:
        btn = self.sender()
        if btn is None:
            return
        aid = str(btn.property("action_id") or "")
        if aid in self.hotkey_edits:
            self.hotkey_edits[aid].clear()
            self._update_hotkey_warnings()

    def _on_reset_single_hotkey(self) -> None:
        btn = self.sender()
        if btn is None:
            return
        aid = str(btn.property("action_id") or "")
        if aid in self.hotkey_edits:
            self.hotkey_edits[aid].setKeySequence(QKeySequence(DEFAULT_HOTKEYS.get(aid, "")))
            self._update_hotkey_warnings()

    def _on_reset_hotkeys_defaults(self) -> None:
        for aid, edit in self.hotkey_edits.items():
            edit.blockSignals(True)
            edit.setKeySequence(QKeySequence(DEFAULT_HOTKEYS.get(aid, "")))
            edit.blockSignals(False)
        self._update_hotkey_warnings()

    def _on_clear_all_hotkeys(self) -> None:
        for edit in self.hotkey_edits.values():
            edit.blockSignals(True)
            edit.clear()
            edit.blockSignals(False)
        self._update_hotkey_warnings()

    def _current_hotkeys(self) -> Dict[str, str]:
        return {
            aid: normalize_shortcut(edit.keySequence().toString(QKeySequence.PortableText))
            for aid, edit in self.hotkey_edits.items()
        }

    def _update_hotkey_warnings(self, *_args: object) -> None:
        hk = self._current_hotkeys()
        dups = find_hotkey_conflicts(hk)
        qgis_warns = find_qgis_shortcut_warnings(hk)
        dup_keys = {canonical_shortcut_key(k) for k in dups}
        label_map = {aid: lbl for aid, lbl, _d, _desc in HOTKEY_ACTION_SPECS}

        for aid, edit in self.hotkey_edits.items():
            k = canonical_shortcut_key(hk[aid])
            if k and k in dup_keys:
                edit.setStyleSheet(_DUP_QSS)
            elif label_map[aid] in qgis_warns:
                edit.setStyleSheet(_WARN_QSS)
            else:
                edit.setStyleSheet("")

        if dups:
            parts = [f"{seq} -> {', '.join(labels)}" for seq, labels in dups.items()]
            self.hotkey_dup_label.setText("Duplicate hotkey conflict: " + "; ".join(parts))
            self.hotkey_dup_label.show()
        else:
            self.hotkey_dup_label.clear()
            self.hotkey_dup_label.hide()

        if qgis_warns:
            parts = [f"{lbl}: {info}" for lbl, info in qgis_warns.items()]
            self.hotkey_qgis_warn_label.setText(
                "Note: overlaps common QGIS shortcut(s): " + "; ".join(parts)
            )
            self.hotkey_qgis_warn_label.show()
        else:
            self.hotkey_qgis_warn_label.clear()
            self.hotkey_qgis_warn_label.hide()

    def _on_reset_all_defaults(self) -> None:
        self._load_settings(PluginSettings())
        self._update_hotkey_warnings()

    def _on_save_accepted(self) -> None:
        hk = self._current_hotkeys()
        dups = find_hotkey_conflicts(hk)
        if dups:
            details = "\n".join(f"• {seq}: {', '.join(labels)}" for seq, labels in dups.items())
            reply = QMessageBox.warning(
                self,
                "Duplicate Hotkey Conflict",
                f"These shortcuts are assigned more than once:\n\n{details}\n\nSave anyway?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return
        self._settings_manager.save(self.collect_settings())
        self.accept()
