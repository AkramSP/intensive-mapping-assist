# -*- coding: utf-8 -*-
"""Unit tests for Settings persistence, hotkey conflicts, plugin lifecycle, and cleanliness audit."""

from __future__ import annotations

from pathlib import Path
import re
import unittest
import uuid

from tests._qgis_bootstrap import ensure_qgis_app

ensure_qgis_app()

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QAction, QMainWindow
from qgis.core import QgsSettings
from qgis.gui import QgsMapCanvas

from intensive_mapping_assist import classFactory
from intensive_mapping_assist.core.settings_manager import (
    DEFAULT_HOTKEYS,
    PluginSettings,
    SettingsManager,
    find_hotkey_conflicts,
    find_qgis_shortcut_warnings,
)
from intensive_mapping_assist.ui.settings_dialog import UnifiedSettingsDialog


class _FullDummyIface:
    def __init__(self) -> None:
        self.mw = QMainWindow()
        self.canvas = QgsMapCanvas(self.mw)
        self.mw.setCentralWidget(self.canvas)
        self.docks = []
        self.actions = []

    def mainWindow(self):
        return self.mw

    def mapCanvas(self):
        return self.canvas

    def addDockWidget(self, area, dock):
        self.mw.addDockWidget(area, dock)
        self.docks.append(dock)

    def removeDockWidget(self, dock):
        self.mw.removeDockWidget(dock)

    def addToolBarIcon(self, action: QAction):
        self.actions.append(action)

    def removeToolBarIcon(self, action: QAction):
        if action in self.actions:
            self.actions.remove(action)

    def addPluginToMenu(self, _menu: str, _action: QAction):
        pass

    def removePluginMenu(self, _menu: str, _action: QAction):
        pass


class TestSettingsHotkeysAndAudit(unittest.TestCase):
    def test_settings_roundtrip_persistence(self) -> None:
        prefix = f"ima_test_{uuid.uuid4().hex[:8]}"
        mgr = SettingsManager(settings_prefix=prefix)
        cfg = PluginSettings(
            scale_value=12500.0,
            coord_format="Plus Codes",
            scale_bar_style="L-Bracket (H+V)",
            save_reminder_mode="popup",
            avatar_theme="capybara",
        )
        mgr.save(cfg)

        mgr2 = SettingsManager(settings_prefix=prefix)
        loaded = mgr2.settings
        self.assertEqual(loaded.scale_value, 12500.0)
        self.assertEqual(loaded.coord_format, "Plus Codes")
        self.assertEqual(loaded.scale_bar_style, "L-Bracket (H+V)")
        self.assertEqual(loaded.save_reminder_mode, "popup")
        self.assertEqual(loaded.avatar_theme, "capybara")

        # Cleanup test namespace
        qs = QgsSettings()
        qs.remove(prefix)

    def test_hotkey_defaults_have_zero_conflicts_and_detect_overlaps(self) -> None:
        self.assertEqual(find_hotkey_conflicts(DEFAULT_HOTKEYS), {})
        self.assertEqual(find_qgis_shortcut_warnings(DEFAULT_HOTKEYS), {})

        test_hk = dict(DEFAULT_HOTKEYS)
        test_hk["toggle_crosshair"] = "Ctrl+S"
        test_hk["toggle_scale_bar"] = "Ctrl+S"
        self.assertTrue(len(find_hotkey_conflicts(test_hk)) == 1)
        self.assertTrue(len(find_qgis_shortcut_warnings(test_hk)) == 2)

    def test_unified_settings_dialog_and_plugin_lifecycle(self) -> None:
        prefix = f"ima_test_{uuid.uuid4().hex[:8]}"
        mgr = SettingsManager(settings_prefix=prefix)
        dlg = UnifiedSettingsDialog(mgr)
        self.assertEqual(dlg.nav_list.count(), 5)
        self.assertEqual(len(dlg.avatar_buttons), 11)  # 8 SVGs + rotate + random + custom
        dlg.deleteLater()
        QgsSettings().remove(prefix)

        iface = _FullDummyIface()
        plugin = classFactory(iface)
        plugin.initGui()
        self.assertIsNotNone(plugin.dock)
        self.assertEqual(len(iface.actions), 1)
        plugin.unload()
        self.assertIsNone(plugin.dock)
        self.assertEqual(len(iface.actions), 0)
        iface.mw.deleteLater()

    def test_metadata_and_clean_wording(self) -> None:
        import ast

        plugin_dir = Path(__file__).resolve().parents[1] / "intensive_mapping_assist"
        self.assertTrue((plugin_dir / "LICENSE").is_file())
        self.assertTrue((plugin_dir / "metadata.txt").is_file())

        banned_term = re.compile(r"\b" + "h" + "ud" + r"\b", re.IGNORECASE)
        unscoped_re = re.compile(
            r"\bQt\.(AlignCenter|AlignTop|AlignLeft|KeepAspectRatio|SmoothTransformation|"
            r"Horizontal|Vertical|ToolButtonTextUnderIcon|ToolButtonTextBesideIcon|"
            r"ToolButtonIconOnly|UserRole|ScrollBarAlwaysOff|LeftDockWidgetArea|"
            r"RightDockWidgetArea|TopDockWidgetArea|BottomDockWidgetArea|WindowMinimized|"
            r"WA_TransparentForMouseEvents|WA_NoSystemBackground|NoFocus|BlankCursor|"
            r"DashLine|SolidLine|RoundCap|NoBrush|transparent|LeftButton|MiddleButton|"
            r"ShiftModifier|ControlModifier|AltModifier|MetaModifier|Key_[A-Za-z0-9_]+)\b"
        )
        issues = []
        for p in sorted(plugin_dir.rglob("*")):
            if not p.is_file() or "__pycache__" in p.parts:
                continue
            if p.suffix.lower() in (".py", ".txt", ".md", ".svg", ".json"):
                content = p.read_text(encoding="utf-8", errors="ignore")
                if banned_term.search(content):
                    issues.append(f"{p.name}: contains retired abbreviation")
                if "\u2014" in content:
                    issues.append(f"{p.name}: contains em dash")
            if p.suffix.lower() == ".py":
                src = p.read_text(encoding="utf-8")
                if "PyQt5" in src:
                    issues.append(f"{p.name}: contains direct PyQt5 import")
                if ".exec_(" in src:
                    issues.append(f"{p.name}: contains deprecated .exec_() call")
                if unscoped_re.search(src):
                    issues.append(f"{p.name}: contains unscoped Qt5 enum")
                tree = ast.parse(src, filename=str(p))
                for node in ast.walk(tree):
                    if isinstance(node, ast.ExceptHandler) and len(node.body) == 1:
                        if isinstance(node.body[0], (ast.Pass, ast.Continue)):
                            issues.append(f"{p.name}:{node.lineno}: bare except pass/continue")
                    if isinstance(node, ast.Import) and any(a.name == "random" for a in node.names):
                        issues.append(f"{p.name}:{node.lineno}: uses random module")
        self.assertEqual(issues, [], f"Audit issues found: {issues}")


if __name__ == "__main__":
    unittest.main()
