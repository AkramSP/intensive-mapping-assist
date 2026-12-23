#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate crisp UI screenshots for README.md from real widgets and overlays."""

from __future__ import annotations

import os
from pathlib import Path
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests._qgis_bootstrap import ensure_qgis_app

ensure_qgis_app()

from qgis.PyQt.QtCore import QPointF, QRectF, Qt
from qgis.PyQt.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QImage,
    QLinearGradient,
    QPainter,
    QPen,
    QPolygonF,
)
from qgis.PyQt.QtSvg import QSvgRenderer
from qgis.PyQt.QtWidgets import QApplication, QMainWindow
from qgis.core import QgsCoordinateReferenceSystem, QgsRectangle, QgsSettings
from qgis.gui import QgsMapCanvas

from intensive_mapping_assist.core.break_timer import AVATAR_CATALOG, BreakTimerManager
from intensive_mapping_assist.core.crosshair_overlay import (
    CrosshairOverlayManager,
    CrosshairStyle,
)
from intensive_mapping_assist.core.live_scale_bar import (
    LiveScaleBarManager,
    ScaleBarMode,
    ScaleBarPosition,
    ScaleBarStyle,
    ScaleBarUnits,
)
from intensive_mapping_assist.core.save_reminder import SaveReminderManager, SaveReminderMode
from intensive_mapping_assist.core.settings_manager import PluginSettings, SettingsManager
from intensive_mapping_assist.core.viewport_manager import ViewportManager
from intensive_mapping_assist.ui.main_dock import IntensiveMappingAssistDock
from intensive_mapping_assist.ui.settings_dialog import UnifiedSettingsDialog

OUT_DIR = REPO_ROOT / "docs" / "screenshots"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def _paint_mock_map(painter: QPainter, rect: QRectF, *, dark: bool = True, seed: int = 0) -> None:
    """Paint a clean synthetic satellite/cartographic backdrop for demo screenshots."""
    painter.save()
    painter.setClipRect(rect)
    grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
    if dark:
        grad.setColorAt(0.0, QColor("#1e3a2f"))
        grad.setColorAt(0.55, QColor("#2c4a3e"))
        grad.setColorAt(1.0, QColor("#1e2f3d"))
    else:
        grad.setColorAt(0.0, QColor("#e8f0e4"))
        grad.setColorAt(0.6, QColor("#dce8d8"))
        grad.setColorAt(1.0, QColor("#dbeafe"))
    painter.fillRect(rect, grad)

    # Subtle parcel/grid lines
    grid_color = QColor("#3f6b58" if dark else "#94a3b8")
    grid_color.setAlpha(90 if dark else 70)
    painter.setPen(QPen(grid_color, 1.0))
    step = 36
    x = rect.left()
    while x < rect.right():
        painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
        x += step
    y = rect.top()
    while y < rect.bottom():
        painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
        y += step

    # Stylized land parcels & road
    ox, oy = rect.left(), rect.top()
    w, h = rect.width(), rect.height()
    poly1 = QPolygonF([
        QPointF(ox + w * 0.14, oy + h * 0.22),
        QPointF(ox + w * 0.42, oy + h * 0.18),
        QPointF(ox + w * 0.49, oy + h * 0.56),
        QPointF(ox + w * 0.20, oy + h * 0.62),
    ])
    painter.setBrush(QColor("#365314" if (dark and seed == 0) else ("#713f12" if dark else "#bbf7d0")))
    painter.setPen(QPen(QColor("#facc15" if dark else "#15803d"), 2.0))
    painter.drawPolygon(poly1)

    poly2 = QPolygonF([
        QPointF(ox + w * 0.54, oy + h * 0.30),
        QPointF(ox + w * 0.84, oy + h * 0.24),
        QPointF(ox + w * 0.88, oy + h * 0.66),
        QPointF(ox + w * 0.56, oy + h * 0.72),
    ])
    painter.setBrush(QColor("#14532d" if dark else "#fed7aa"))
    painter.setPen(QPen(QColor("#38bdf8" if dark else "#ea580c"), 1.8))
    painter.drawPolygon(poly2)

    # Diagonal road/river line
    road_pen = QPen(QColor("#cbd5e1" if dark else "#64748b"), 3.2, Qt.SolidLine, Qt.RoundCap)
    painter.setPen(road_pen)
    painter.drawLine(QPointF(ox, oy + h * 0.82), QPointF(ox + w, oy + h * 0.12))
    painter.restore()


def _load_windows_fonts() -> None:
    """Register Windows TTF fonts so Qt offscreen platform renders crisp text."""
    font_files = (
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\consola.ttf",
        r"C:\Windows\Fonts\consolab.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
    )
    loaded_families = []
    for path in font_files:
        if Path(path).is_file():
            fid = QFontDatabase.addApplicationFont(path)
            if fid >= 0:
                loaded_families.extend(QFontDatabase.applicationFontFamilies(fid))
    app = QApplication.instance()
    if app is not None and loaded_families:
        base_fam = "Segoe UI" if "Segoe UI" in loaded_families else loaded_families[0]
        f = QFont(base_fam, 9)
        app.setFont(f)


def _render_widget(widget, width: int, height: int) -> QImage:
    widget.resize(width, height)
    widget.show()
    QApplication.processEvents()
    img = QImage(width, height, QImage.Format_ARGB32)
    img.fill(QColor("#ffffff"))
    widget.render(img)
    return img


def main() -> None:
    _load_windows_fonts()
    app = QApplication.instance()
    prefix = "ima_screenshots_tmp"
    mgr = SettingsManager(settings_prefix=prefix)
    cfg = PluginSettings(
        coord_format="Plus Codes",
        scale_value=10000.0,
        scale_bar_style="L-Bracket (H+V)",
        scale_bar_mode="Auto-Nice",
        crosshair_style="Center-Gap Reticle",
        crosshair_color="Cyan",
        avatar_theme="capybara",
        save_reminder_mode="popup",
    )
    mgr.save(cfg, emit=False)

    mw = QMainWindow()
    canvas = QgsMapCanvas(mw)
    canvas.resize(480, 420)
    canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:32748"))
    canvas.setExtent(QgsRectangle(700000, 9315000, 701920, 9316680))
    canvas.show()

    class _Iface:
        def mainWindow(self):
            return mw

        def mapCanvas(self):
            return canvas

    vm = ViewportManager(_Iface())
    xh = CrosshairOverlayManager(canvases=[canvas])
    sb = LiveScaleBarManager()
    bt = BreakTimerManager(interval_minutes=30, avatar_theme="capybara")
    bt.advance_seconds(1425)
    bt.record_break_taken()
    sr = SaveReminderManager(
        iface=None,
        break_timer=bt,
        interval_minutes=15,
        mode=SaveReminderMode.POPUP,
        dirty_checker=lambda: True,
    )
    sr.advance_seconds(480)

    dock = IntensiveMappingAssistDock(mgr, vm, xh, sb, bt, sr, parent=None)
    dock.update_canvas_count(2)
    dock._on_coord_updated("6P58RRFG+RVV")
    dock._refresh_history_ui([
        "6P58RRFG+RVV",
        "-6.175392, 106.827153",
        '6°10\'31.41"S, 106°49\'37.75"E',
        "48S 702170.00E 9317020.00N",
        "48M YT 02170 17020",
    ])
    dock.set_status("50/50 split balanced (480 px / 480 px).")

    # 1. Dock Panel screenshot (both tabs side by side, crisp full width)
    dock.tabs.setCurrentIndex(0)
    img_hud = _render_widget(dock, 410, 680)
    dock.tabs.setCurrentIndex(1)
    img_pace = _render_widget(dock, 410, 680)
    dock_combo = QImage(410 * 2 + 28, 722, QImage.Format_ARGB32)
    dock_combo.fill(QColor("#e2e8f0"))
    p = QPainter(dock_combo)
    p.setFont(QFont("Segoe UI", 10, QFont.Bold))
    p.setPen(QColor("#0f172a"))
    p.drawText(14, 22, "Tab 1: Mapping Tools")
    p.drawText(432, 22, "Tab 2: Timers & Save Reminder")
    p.drawImage(10, 32, img_hud)
    p.drawImage(428, 32, img_pace)
    p.end()
    dock_combo.save(str(OUT_DIR / "dock_panel.png"), "PNG")

    # 2. Hero Overview (Dock + Dual 50/50 Split Views with Zero-Parallax Crosshair + Live Scale Bar)
    hero = QImage(1360, 680, QImage.Format_ARGB32)
    hero.fill(QColor("#0f172a"))
    p = QPainter(hero)
    p.setRenderHint(QPainter.Antialiasing, True)
    # Left dock
    dock.tabs.setCurrentIndex(0)
    p.drawImage(12, 12, _render_widget(dock, 396, 656))
    # View 1 & View 2 (50/50 split, zero header!)
    v1_rect = QRectF(422, 12, 460, 656)
    v2_rect = QRectF(886, 12, 460, 656)
    _paint_mock_map(p, v1_rect, dark=True, seed=0)
    _paint_mock_map(p, v2_rect, dark=True, seed=1)
    # Split divider line
    p.setPen(QPen(QColor("#38bdf8"), 2.0))
    p.drawLine(QPointF(884, 12), QPointF(884, 668))
    # View pill labels (auto-sized with generous padding)
    pill_font = QFont("Segoe UI", 9, QFont.Bold)
    p.setFont(pill_font)
    fm_pill = p.fontMetrics()
    for rx, lbl in ((v1_rect.left() + 12, "View 1: Main Canvas (1:10,000 Locked)"), (v2_rect.left() + 12, "View 2: Header Hidden (50/50 Split)")):
        pw = fm_pill.horizontalAdvance(lbl) + 22
        p.setBrush(QColor(15, 23, 42, 205))
        p.setPen(QPen(QColor("#38bdf8"), 1.0))
        p.drawRoundedRect(QRectF(rx, 24, pw, 26), 6, 6)
        p.setPen(QColor("#f8fafc"))
        p.drawText(QPointF(rx + 11, 41), lbl)

    # Zero-parallax synchronized crosshair on both views
    for vr in (v1_rect, v2_rect):
        cx, cy = vr.left() + 245, vr.top() + 305
        p.setPen(QPen(QColor("#00ffff"), 1.8))
        p.drawLine(QPointF(vr.left(), cy), QPointF(cx - 8, cy))
        p.drawLine(QPointF(cx + 8, cy), QPointF(vr.right(), cy))
        p.drawLine(QPointF(cx, vr.top()), QPointF(cx, cy - 8))
        p.drawLine(QPointF(cx, cy + 8), QPointF(cx, vr.bottom()))

    # Live L-Bracket scale bar overlay rendered directly onto View 1
    ov_sb = sb.attach_canvas(canvas)
    ov_sb.show()
    ov_sb.resize(460, 656)
    ov_sb.set_override_mupp(1.0)
    ov_sb.configure(
        mode=ScaleBarMode.AUTO_NICE,
        fixed_meters=100.0,
        units=ScaleBarUnits.AUTO_METRIC,
        divisions=5,
        minor_ticks=True,
        style=ScaleBarStyle.L_BRACKET,
        position=ScaleBarPosition.BOTTOM_LEFT,
        target_width_px=210,
        color="#FFFFFF",
        opacity=95,
        backdrop=True,
    )
    sb_img = QImage(460, 656, QImage.Format_ARGB32)
    sb_img.fill(Qt.transparent)
    psb = QPainter(sb_img)
    ov_sb.paint(psb, force=True)
    psb.end()
    p.drawImage(int(v1_rect.left()), int(v1_rect.top()), sb_img)

    # Small toolbar icon preview badge top-right of View 2
    icon_badge = QRectF(v2_rect.right() - 166, 22, 152, 34)
    p.setBrush(QColor(15, 23, 42, 215))
    p.setPen(QPen(QColor("#2dd4bf"), 1.2))
    p.drawRoundedRect(icon_badge, 7, 7)
    ico_r = QSvgRenderer(str(REPO_ROOT / "intensive_mapping_assist" / "resources" / "icon.svg"))
    ico_r.render(p, QRectF(icon_badge.left() + 8, icon_badge.top() + 5, 24, 24))
    p.setPen(QColor("#e2e8f0"))
    p.setFont(QFont("Segoe UI", 8, QFont.Bold))
    p.drawText(QPointF(icon_badge.left() + 39, icon_badge.top() + 21), "24px Toolbar Icon")
    p.end()
    hero.save(str(OUT_DIR / "hero_overview.png"), "PNG")

    # 3. Unified Settings Dialog screenshot (Timers & Avatars page)
    dlg = UnifiedSettingsDialog(mgr)
    dlg.nav_list.setCurrentRow(3)
    img_settings = _render_widget(dlg, 920, 740)
    img_settings.save(str(OUT_DIR / "unified_settings.png"), "PNG")
    dlg.deleteLater()

    # 4. Scale Bar 4-Styles Comparison (2x2 grid on dark & light maps)
    sb_grid_img = QImage(960, 520, QImage.Format_ARGB32)
    sb_grid_img.fill(QColor("#0f172a"))
    p = QPainter(sb_grid_img)
    styles = [
        (ScaleBarStyle.TICK_MARKS, "Tick Marks (Ruler) - Auto-Nice", True),
        (ScaleBarStyle.L_BRACKET, "L-Bracket (H + V Guide) - Width x Height", True),
        (ScaleBarStyle.ALTERNATING_BAR, "Alternating Bar - Light Map", False),
        (ScaleBarStyle.MINIMAL_TICKS, "Minimal Ticks - Fixed 100 m", True),
    ]
    for i, (st, title, is_dark) in enumerate(styles):
        col, row = i % 2, i // 2
        cell = QRectF(16 + col * 472, 16 + row * 252, 456, 236)
        _paint_mock_map(p, cell, dark=is_dark, seed=i)
        p.setBrush(QColor(15, 23, 42, 200))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(cell.left() + 10, cell.top() + 10, 320, 26), 5, 5)
        p.setPen(QColor("#f8fafc"))
        p.setFont(QFont("Segoe UI", 9, QFont.Bold))
        p.drawText(QPointF(cell.left() + 18, cell.top() + 27), title)

        ov_sb.show()
        ov_sb.resize(456, 236)
        ov_sb.set_override_mupp(1.0)
        ov_sb.configure(
            mode=ScaleBarMode.FIXED_GROUND if st == ScaleBarStyle.MINIMAL_TICKS else ScaleBarMode.AUTO_NICE,
            fixed_meters=100.0,
            units=ScaleBarUnits.AUTO_METRIC,
            divisions=5,
            minor_ticks=True,
            style=st,
            position=ScaleBarPosition.BOTTOM_LEFT,
            target_width_px=220,
            color="#FFFFFF" if is_dark else "#0F172A",
            opacity=95,
            backdrop=True,
        )
        tile = QImage(456, 236, QImage.Format_ARGB32)
        tile.fill(Qt.transparent)
        pt = QPainter(tile)
        ov_sb.paint(pt, force=True)
        pt.end()
        p.drawImage(int(cell.left()), int(cell.top()), tile)
    p.end()
    sb_grid_img.save(str(OUT_DIR / "scale_bar_styles.png"), "PNG")

    # 5. Break & Save Reminder Modals + 8 Cute Avatars strip
    brk_dlg = bt.create_break_dialog()
    sav_dlg = sr.create_save_dialog()
    brk_dlg.adjustSize()
    sav_dlg.adjustSize()
    bw, bh = max(500, brk_dlg.sizeHint().width()), max(255, brk_dlg.sizeHint().height())
    sw, sh = max(500, sav_dlg.sizeHint().width()), max(255, sav_dlg.sizeHint().height())
    img_brk = _render_widget(brk_dlg, bw, bh)
    img_sav = _render_widget(sav_dlg, sw, sh)
    brk_dlg.deleteLater()
    sav_dlg.deleteLater()

    top_h = max(bh, sh)
    total_w = max(990, bw + sw + 36)
    combo = QImage(total_w, top_h + 185, QImage.Format_ARGB32)
    combo.fill(QColor("#f1f5f9"))
    p = QPainter(combo)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setFont(QFont("Segoe UI", 10, QFont.Bold))
    p.setPen(QColor("#0f172a"))
    p.drawText(16, 24, "Ergonomic Break Reminder Modal")
    p.drawText(bw + 28, 24, "Smart Save Project Reminder Modal")
    p.drawImage(12, 34, img_brk)
    p.drawImage(bw + 24, 34, img_sav)
    p.drawText(16, top_h + 62, "8 Original GPL-Safe Built-in SVG Avatars (+ Custom Local Image Support)")
    gap = (total_w - 32) / len(AVATAR_CATALOG)
    card_w = min(116, gap - 8)
    for idx, spec in enumerate(AVATAR_CATALOG):
        x = 16 + idx * gap
        y = top_h + 74
        p.setBrush(QColor("#ffffff"))
        p.setPen(QPen(QColor("#cbd5e1"), 1.2))
        p.drawRoundedRect(QRectF(x, y, card_w, 98), 8, 8)
        r = QSvgRenderer(str(spec.svg_path))
        r.render(p, QRectF(x + (card_w - 68) * 0.5, y + 6, 68, 68))
        p.setPen(QColor("#334155"))
        p.setFont(QFont("Segoe UI", 8, QFont.Bold))
        p.drawText(QRectF(x + 2, y + 74, card_w - 4, 20), Qt.AlignCenter, spec.display_name)
    p.end()
    combo.save(str(OUT_DIR / "avatars_and_modals.png"), "PNG")

    # Cleanup
    dock.teardown()
    sb.detach_all()
    xh.detach_all()
    vm.teardown()
    bt.teardown()
    sr.teardown()
    QgsSettings().remove(prefix)
    print("SCREENSHOTS_OK:", sorted(p.name for p in OUT_DIR.glob("*.png")))


if __name__ == "__main__":
    main()
