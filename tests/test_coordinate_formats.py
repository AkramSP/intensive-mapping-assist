# -*- coding: utf-8 -*-
"""Unit tests for MGRS, Lat/Lon DD, Lat/Lon DMS, UTM, and Plus Codes (OLC)."""

from __future__ import annotations

import unittest

from tests._qgis_bootstrap import ensure_qgis_app

ensure_qgis_app()

from qgis.core import QgsCoordinateReferenceSystem, QgsPointXY

from intensive_mapping_assist.core.coordinate_formats import (
    CoordinateFormat,
    decode_plus_code,
    encode_plus_code,
    format_dd,
    format_dms,
    format_point,
    mgrs_to_utm,
    parse_coordinate_to_point,
    parse_dd,
    parse_dms,
    parse_utm,
    utm_to_mgrs,
)


class TestCoordinateFormats(unittest.TestCase):
    def setUp(self) -> None:
        self.wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
        self.utm48s = QgsCoordinateReferenceSystem("EPSG:32748")

    def test_dd_roundtrip_and_hemispheres(self) -> None:
        text = format_dd(-6.1753924, 106.8271528, precision=6)
        self.assertEqual(text, "-6.175392, 106.827153")
        lat, lon = parse_dd(text)
        self.assertAlmostEqual(lat, -6.175392, places=6)
        self.assertAlmostEqual(lon, 106.827153, places=6)
        lat2, lon2 = parse_dd("33.8568S, 151.2153E")
        self.assertAlmostEqual(lat2, -33.8568, places=4)
        self.assertAlmostEqual(lon2, 151.2153, places=4)

    def test_dms_roundtrip(self) -> None:
        text = format_dms(-6.175392, 106.827153)
        self.assertIn("S", text)
        self.assertIn("E", text)
        lat, lon = parse_dms(text)
        self.assertAlmostEqual(lat, -6.175392, places=4)
        self.assertAlmostEqual(lon, 106.827153, places=4)
        lat_n, lon_w = parse_dms("""40°41'21.4"N, 74°02'40.2"W""")
        self.assertGreater(lat_n, 40.6)
        self.assertLess(lon_w, -74.0)

    def test_mgrs_roundtrip(self) -> None:
        mgrs = utm_to_mgrs(48, -6.1754, 702170.0, 9317020.0, precision=5)
        zone, hemi, e, n = mgrs_to_utm(mgrs)
        self.assertEqual(zone, 48)
        self.assertEqual(hemi, "S")
        self.assertAlmostEqual(e, 702170.0, delta=1.5)
        self.assertAlmostEqual(n, 9317020.0, delta=1.5)

    def test_utm_format_and_parse(self) -> None:
        pt = QgsPointXY(702170.5, 9317020.25)
        txt = format_point(pt, self.utm48s, CoordinateFormat.UTM)
        self.assertTrue(txt.startswith("48S "))
        zone, hemi, e, n = parse_utm(txt)
        self.assertEqual(zone, 48)
        self.assertEqual(hemi, "S")
        self.assertAlmostEqual(e, 702170.5, delta=0.5)
        self.assertAlmostEqual(n, 9317020.25, delta=0.5)
        # Also accept MGRS band letter in UTM input
        z2, h2, e2, n2 = parse_utm("48M 702170 9317020")
        self.assertEqual((z2, h2), (48, "S"))
        self.assertAlmostEqual(e2, 702170.0, delta=0.5)
        self.assertAlmostEqual(n2, 9317020.0, delta=0.5)

    def test_plus_code_known_landmarks_and_roundtrip(self) -> None:
        landmarks = [
            (-33.8567844, 151.2152967, "4RRH46V8+74"),   # Sydney Opera House
            (-6.1753924, 106.8271528, "6P58RRFG+RV"),    # Monas Jakarta
            (48.8583701, 2.2944813, "8FW4V75V+8Q"),      # Eiffel Tower
        ]
        for lat, lon, expected_prefix in landmarks:
            code = encode_plus_code(lat, lon, code_length=11)
            self.assertTrue(
                code.startswith(expected_prefix),
                f"Expected {expected_prefix}*, got {code}",
            )
            d_lat, d_lon = decode_plus_code(code)
            self.assertAlmostEqual(d_lat, lat, delta=0.0001)
            self.assertAlmostEqual(d_lon, lon, delta=0.0001)

    def test_smart_auto_detect_goto_across_formats(self) -> None:
        samples = [
            ("6P58RRFG+RVV", CoordinateFormat.PLUS_CODE, -6.17539, 106.82715),
            ("-6.175392, 106.827153", CoordinateFormat.DD, -6.17539, 106.82715),
            ('6°10\'31.41"S, 106°49\'37.75"E', CoordinateFormat.DMS, -6.17539, 106.82715),
            ("48S 702170.00E 9317020.00N", CoordinateFormat.UTM, -6.17539, 106.82715),
        ]
        for raw, expected_fmt, exp_lat, exp_lon in samples:
            pt, detected = parse_coordinate_to_point(
                raw, preferred_format=CoordinateFormat.MGRS, dest_crs=self.wgs84
            )
            self.assertEqual(detected, expected_fmt)
            self.assertAlmostEqual(pt.y(), exp_lat, delta=0.005)
            self.assertAlmostEqual(pt.x(), exp_lon, delta=0.005)


if __name__ == "__main__":
    unittest.main()
