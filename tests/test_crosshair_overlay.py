# -*- coding: utf-8 -*-
"""Unit tests for CrosshairOverlayManager, multi-format pin auto-copy, and nudges."""

from __future__ import annotations

import unittest

from tests._qgis_bootstrap import ensure_qgis_app

ensure_qgis_app()

from qgis.PyQt.QtCore import QPointF
from qgis.core import QgsCoordinateReferenceSystem, QgsRectangle
from qgis.gui import QgsMapCanvas

from intensive_mapping_assist.core.coordinate_formats import CoordinateFormat
from intensive_mapping_assist.core.crosshair_overlay import (
    CrosshairMode,
    CrosshairOverlayManager,
    CrosshairStyle,
)


class TestCrosshairOverlay(unittest.TestCase):
    def setUp(self) -> None:
        self.c1 = QgsMapCanvas()
        self.c2 = QgsMapCanvas()
        for c in (self.c1, self.c2):
            c.resize(400, 400)
            c.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:32748"))
            c.setExtent(QgsRectangle(700000, 9315000, 704000, 9319000))
        self.mgr = CrosshairOverlayManager(canvases=[self.c1, self.c2])

    def tearDown(self) -> None:
        self.mgr.detach_all()
        self.c1.deleteLater()
        self.c2.deleteLater()

    def test_sync_and_live_format_switching(self) -> None:
        self.assertEqual(len(self.mgr.items), 2)
        self.mgr.cursor_moved(self.c1, QPointF(200, 200))
        mgrs = self.mgr.last_coordinate
        self.assertIn("48M", mgrs)

        self.mgr.set_coordinate_format(CoordinateFormat.PLUS_CODE)
        self.assertIn("+", self.mgr.last_coordinate)

        self.mgr.set_coordinate_format(CoordinateFormat.DD)
        self.assertIn(",", self.mgr.last_coordinate)

        self.mgr.set_coordinate_format(CoordinateFormat.DMS)
        self.assertIn("°", self.mgr.last_coordinate)

        self.mgr.set_coordinate_format(CoordinateFormat.UTM)
        self.assertTrue(self.mgr.last_coordinate.startswith("48S "))

    def test_pin_emits_auto_copy_and_locks_readout(self) -> None:
        pinned_events = []
        self.mgr.pin_activated.connect(pinned_events.append)
        self.mgr.cursor_moved(self.c1, QPointF(150, 150))
        before = self.mgr.last_coordinate
        self.mgr.set_mode(CrosshairMode.STATIONARY)
        self.assertEqual(pinned_events, [before])
        self.mgr.cursor_moved(self.c1, QPointF(300, 300))
        self.assertEqual(self.mgr.last_coordinate, before)

    def test_configurable_nudge_and_box_size(self) -> None:
        self.mgr.set_nudge_meters(25.0)
        self.mgr.set_box_meters(50.0)
        self.mgr.set_style(CrosshairStyle.REFERENCE_BOX)
        self.mgr.cursor_moved(self.c1, QPointF(200, 200))
        start_y = self.mgr.position.y()
        start_x = self.mgr.position.x()
        self.mgr.nudge_up()
        self.assertAlmostEqual(self.mgr.position.y(), start_y + 25.0, delta=0.1)
        self.mgr.nudge_right()
        self.assertAlmostEqual(self.mgr.position.x(), start_x + 25.0, delta=0.1)
        self.assertEqual(self.mgr.items[0].box_meters, 50.0)

    def test_goto_centers_both_canvases(self) -> None:
        ok, msg = self.mgr.go_to_coordinate("6P58RRFG+RVV")
        self.assertTrue(ok, msg)
        self.assertEqual(self.mgr.mode, CrosshairMode.STATIONARY)
        self.assertAlmostEqual(self.c1.center().x(), self.c2.center().x(), delta=1.0)
        self.assertAlmostEqual(self.c1.center().y(), self.c2.center().y(), delta=1.0)


if __name__ == "__main__":
    unittest.main()
