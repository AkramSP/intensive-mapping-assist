# -*- coding: utf-8 -*-
"""Unit tests for BreakTimerManager, 8 SVG avatars, and SaveReminderManager."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from tests._qgis_bootstrap import ensure_qgis_app

ensure_qgis_app()

from qgis.PyQt.QtSvg import QSvgRenderer

from intensive_mapping_assist.core.break_timer import (
    AVATAR_CATALOG,
    BreakTimerManager,
    resolve_avatar_spec_and_path,
)
from intensive_mapping_assist.core.save_reminder import (
    SaveReminderManager,
    SaveReminderMode,
)


class _DummyMessageBar:
    def __init__(self) -> None:
        self.pushed = []
        self.popped = []

    def createMessage(self, title: str, text: str):
        from qgis.PyQt.QtWidgets import QHBoxLayout, QLabel, QWidget

        w = QWidget()
        lay = QHBoxLayout(w)
        lay.addWidget(QLabel(f"{title}: {text}"))
        return w

    def pushWidget(self, widget, level=0, duration=0):
        self.pushed.append((widget, level, duration))
        return widget

    def popWidget(self, widget):
        self.popped.append(widget)


class _DummyIface:
    def __init__(self, bar: _DummyMessageBar) -> None:
        self._bar = bar

    def messageBar(self) -> _DummyMessageBar:
        return self._bar


class TestTimersAndAvatars(unittest.TestCase):
    def test_all_8_svg_avatars_are_valid(self) -> None:
        self.assertEqual(len(AVATAR_CATALOG), 8)
        for spec in AVATAR_CATALOG:
            self.assertTrue(spec.svg_path.is_file(), f"Missing {spec.svg_path}")
            renderer = QSvgRenderer(str(spec.svg_path))
            self.assertTrue(renderer.isValid(), f"Invalid SVG: {spec.svg_path}")

    def test_avatar_rotate_and_custom_fallback(self) -> None:
        seen = [resolve_avatar_spec_and_path("rotate", rotation_index=i)[0].key for i in range(8)]
        self.assertEqual(len(set(seen)), 8)
        # Missing custom file gracefully falls back to cat
        spec, path, is_custom = resolve_avatar_spec_and_path("custom", custom_path="Z:/does/not/exist.png")
        self.assertEqual(spec.key, "cat")
        self.assertFalse(is_custom)
        self.assertTrue(path.is_file())

    def test_break_timer_persistence_and_breaks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            log = Path(td) / "timer.json"
            tm = BreakTimerManager(interval_minutes=5, avatar_theme="rotate", log_path=log)
            tm._auto_popup = False
            tm.advance_seconds(120)
            self.assertEqual(tm.active_seconds, 120)
            self.assertEqual(tm.record_break_taken(), 1)
            self.assertTrue(log.is_file())
            tm.reset_breaks()
            self.assertEqual(tm.breaks_taken, 0)
            self.assertEqual(tm.active_seconds, 120)
            tm.teardown()

            tm2 = BreakTimerManager(interval_minutes=5, log_path=log)
            self.assertEqual(tm2.active_seconds, 120)
            tm2.teardown()

    def test_save_reminder_dirty_guard_and_modes(self) -> None:
        bar = _DummyMessageBar()
        state = {"dirty": False, "saved_calls": 0}

        def _save_cb():
            state["saved_calls"] += 1
            state["dirty"] = False
            return True, "Project saved."

        sr = SaveReminderManager(
            iface=_DummyIface(bar),
            interval_minutes=1,
            snooze_minutes=5,
            mode=SaveReminderMode.CANVAS_MESSAGE,
            only_when_dirty=True,
            dirty_checker=lambda: state["dirty"],
            save_callback=_save_cb,
        )
        # Clean project -> skipped silently
        sr.advance_seconds(60)
        self.assertEqual(len(bar.pushed), 0)

        # Dirty project -> pushes canvas banner with Save Now button
        state["dirty"] = True
        sr.advance_seconds(60)
        self.assertEqual(len(bar.pushed), 1)
        ok, _msg = sr.trigger_save_project()
        self.assertTrue(ok)
        self.assertEqual(state["saved_calls"], 1)
        self.assertEqual(sr.seconds_since_last_save, 0)

        # Popup dialog instantiates cleanly
        sr.set_mode(SaveReminderMode.POPUP)
        dlg = sr.create_save_dialog()
        self.assertIsNotNone(dlg)
        dlg.deleteLater()
        sr.teardown()


if __name__ == "__main__":
    unittest.main()
