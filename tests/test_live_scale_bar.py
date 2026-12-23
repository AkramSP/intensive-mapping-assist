# -*- coding: utf-8 -*-
"""Unit tests for the adjustable live tick-mark scale bar overlay."""

from __future__ import annotations

import unittest

from tests._qgis_bootstrap import ensure_qgis_app

ensure_qgis_app()

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QImage, QPainter
from qgis.core import QgsCoordinateReferenceSystem, QgsRectangle
from qgis.gui import QgsMapCanvas

from intensive_mapping_assist.core.live_scale_bar import (
    LiveScaleBarManager,
    ScaleBarMode,
    ScaleBarPosition,
    ScaleBarStyle,
    ScaleBarUnits,
    compute_scale_bar_metrics,
)


class TestLiveScaleBar(unittest.TestCase):
    def test_auto_nice_metric_and_km_switch(self) -> None:
        m_small = compute_scale_bar_metrics(
            mupp_meters=0.5,
            mode=ScaleBarMode.AUTO_NICE,
            units=ScaleBarUnits.AUTO_METRIC,
            divisions=5,
            target_width_px=200,
        )
        self.assertIsNotNone(m_small)
        self.assertEqual(m_small.unit_label, "m")
        self.assertEqual(m_small.total_meters, 100.0)
        self.assertEqual(len(m_small.tick_labels), 6)

        m_large = compute_scale_bar_metrics(
            mupp_meters=50.0,
            mode=ScaleBarMode.AUTO_NICE,
            units=ScaleBarUnits.AUTO_METRIC,
            divisions=5,
            target_width_px=200,
        )
        self.assertIsNotNone(m_large)
        self.assertEqual(m_large.unit_label, "km")
        self.assertAlmostEqual(m_large.total_meters, 10000.0, delta=1.0)

    def test_fixed_ground_length_and_units(self) -> None:
        m_fix = compute_scale_bar_metrics(
            mupp_meters=2.0,
            mode=ScaleBarMode.FIXED_GROUND,
            fixed_meters=200.0,
            units=ScaleBarUnits.METERS,
            divisions=4,
            max_canvas_width_px=800,
        )
        self.assertIsNotNone(m_fix)
        self.assertAlmostEqual(m_fix.total_px, 100.0, delta=0.1)
        self.assertEqual(m_fix.clamped_note, "")

        m_imp = compute_scale_bar_metrics(
            mupp_meters=1.0,
            mode=ScaleBarMode.AUTO_NICE,
            units=ScaleBarUnits.IMPERIAL,
            divisions=4,
            target_width_px=200,
        )
        self.assertIn(m_imp.unit_label, ("ft", "mi"))

        m_nm = compute_scale_bar_metrics(
            mupp_meters=100.0,
            mode=ScaleBarMode.AUTO_NICE,
            units=ScaleBarUnits.NAUTICAL,
            divisions=4,
            target_width_px=200,
        )
        self.assertEqual(m_nm.unit_label, "NM")

    def test_render_all_styles_offscreen(self) -> None:
        canvas = QgsMapCanvas()
        canvas.resize(500, 350)
        canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:3857"))
        canvas.setExtent(QgsRectangle(0, 0, 5000, 3500))
        canvas.show()
        mgr = LiveScaleBarManager()
        ov = mgr.attach_canvas(canvas)
        ov.set_override_mupp(2.0)
        ov.sync_geometry_to_viewport(raise_overlay=True)
        ov.show()

        for style in ScaleBarStyle:
            ov.configure(
                mode=ScaleBarMode.AUTO_NICE,
                fixed_meters=100.0,
                units=ScaleBarUnits.AUTO_METRIC,
                divisions=5,
                minor_ticks=True,
                style=style,
                position=ScaleBarPosition.BOTTOM_LEFT,
                target_width_px=220,
                color="#FFFFFF",
                opacity=92,
                backdrop=True,
            )
            img = QImage(500, 350, QImage.Format_ARGB32)
            img.fill(Qt.transparent)
            p = QPainter(img)
            ov.paint(p)
            p.end()
            # Ensure non-empty pixels were drawn
            non_transparent = any(img.pixelColor(x, y).alpha() > 0 for x in range(0, 500, 8) for y in range(0, 350, 8))
            self.assertTrue(non_transparent, f"Style {style} rendered blank image")

        mgr.detach_all()
        canvas.deleteLater()


if __name__ == "__main__":
    unittest.main()
