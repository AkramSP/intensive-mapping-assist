# -*- coding: utf-8 -*-
"""Unit tests for ViewportManager: 50/50 split, hide headers/toolbars, and scale lock."""

from __future__ import annotations

import unittest

from tests._qgis_bootstrap import ensure_qgis_app

ensure_qgis_app()

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QDockWidget, QMainWindow, QToolBar, QVBoxLayout, QWidget
from qgis.core import QgsCoordinateReferenceSystem, QgsRectangle
from qgis.gui import QgsMapCanvas

from intensive_mapping_assist.core.viewport_manager import (
    ViewportManager,
    format_scale_text,
    parse_scale_text,
)


class _DummyIface:
    def __init__(self, mw: QMainWindow, main_canvas: QgsMapCanvas) -> None:
        self._mw = mw
        self._main = main_canvas

    def mainWindow(self) -> QMainWindow:
        return self._mw

    def mapCanvas(self) -> QgsMapCanvas:
        return self._main


class TestViewportManager(unittest.TestCase):
    def setUp(self) -> None:
        self.mw = QMainWindow()
        self.mw.resize(1200, 700)
        self.main_canvas = QgsMapCanvas(self.mw)
        self.main_canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:3857"))
        self.main_canvas.setExtent(QgsRectangle(0, 0, 10000, 10000))
        self.mw.setCentralWidget(self.main_canvas)

        self.map_dock = QDockWidget("Map 2", self.mw)
        inner = QWidget(self.map_dock)
        vbox = QVBoxLayout(inner)
        vbox.setContentsMargins(0, 0, 0, 0)
        self.tb = QToolBar("Map2Tools", inner)
        vbox.addWidget(self.tb)
        self.sec_canvas = QgsMapCanvas(inner)
        self.sec_canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:3857"))
        self.sec_canvas.setExtent(QgsRectangle(0, 0, 10000, 10000))
        vbox.addWidget(self.sec_canvas)
        self.map_dock.setWidget(inner)
        self.mw.addDockWidget(Qt.RightDockWidgetArea, self.map_dock)
        self.mw.show()

        self.vm = ViewportManager(_DummyIface(self.mw, self.main_canvas))

    def tearDown(self) -> None:
        self.vm.teardown()
        self.mw.close()
        self.mw.deleteLater()

    def test_parse_and_format_scale(self) -> None:
        self.assertEqual(parse_scale_text("1:10,000"), 10000.0)
        self.assertEqual(parse_scale_text("25000"), 25000.0)
        self.assertEqual(parse_scale_text("1 : 12 500"), 12500.0)
        self.assertIsNone(parse_scale_text("-500"))
        self.assertIsNone(parse_scale_text("abc"))
        self.assertEqual(format_scale_text(10000.0), "1:10,000")

    def test_discover_and_split_math(self) -> None:
        canvases = self.vm.discover_canvases()
        self.assertEqual(len(canvases), 2)
        docks = self.vm.discover_map_view_docks()
        self.assertEqual(docks, [self.map_dock])
        target, expected = ViewportManager.compute_target_dock_width(700, 500, 490)
        self.assertEqual(target, 605)
        self.assertEqual(expected, 595)

    def test_hide_and_restore_header_and_toolbar(self) -> None:
        self.assertIsNone(self.map_dock.titleBarWidget())
        self.assertFalse(self.tb.isHidden())
        self.vm.set_hide_native_toolbar(True)
        self.vm.set_headers_hidden(True)
        self.assertIsNotNone(self.map_dock.titleBarWidget())
        self.assertEqual(self.map_dock.titleBarWidget().maximumHeight(), 0)
        self.assertTrue(self.tb.isHidden())

        self.vm.set_headers_hidden(False)
        self.assertIsNone(self.map_dock.titleBarWidget())
        self.assertFalse(self.tb.isHidden())

    def test_scale_lock_snaps_without_looping(self) -> None:
        self.vm.set_scale_locked(True, target_scale=25000.0)
        self.assertTrue(self.vm.scale_locked)
        self.assertAlmostEqual(self.main_canvas.scale(), 25000.0, delta=50.0)
        self.assertAlmostEqual(self.sec_canvas.scale(), 25000.0, delta=50.0)
        self.vm.set_scale_locked(False)
        self.assertFalse(self.vm.scale_locked)


if __name__ == "__main__":
    unittest.main()
