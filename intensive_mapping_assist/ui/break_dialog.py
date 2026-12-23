# -*- coding: utf-8 -*-
"""Ergonomic eye-rest break reminder modal with 8 original cute SVG avatars & custom image support."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

try:
    from qgis.PyQt.QtCore import QSize, Qt
    from qgis.PyQt.QtGui import QIcon, QPixmap
    from qgis.PyQt.QtWidgets import (
        QDialog,
        QFrame,
        QHBoxLayout,
        QLabel,
        QPushButton,
        QVBoxLayout,
        QWidget,
    )
except ImportError:  # pragma: no cover
    from PyQt5.QtCore import QSize, Qt  # type: ignore[no-redef]
    from PyQt5.QtGui import QIcon, QPixmap  # type: ignore[no-redef]
    from PyQt5.QtWidgets import (  # type: ignore[no-redef]
        QDialog,
        QFrame,
        QHBoxLayout,
        QLabel,
        QPushButton,
        QVBoxLayout,
        QWidget,
    )

try:
    from qgis.PyQt.QtSvg import QSvgWidget

    _HAS_QTSVG = True
except ImportError:  # pragma: no cover
    try:
        from PyQt5.QtSvg import QSvgWidget  # type: ignore[no-redef]

        _HAS_QTSVG = True
    except ImportError:
        QSvgWidget = None  # type: ignore[assignment, misc]
        _HAS_QTSVG = False

from ..core.break_timer import AvatarSpec
from ..core.icon_factory import format_tooltip, get_icon


def build_avatar_widget(
    parent: QWidget,
    image_path: Path,
    *,
    is_custom_image: bool = False,
    size: int = 116,
    fallback_text: str = "HI",
) -> QWidget:
    """Render an SVG avatar with ``QSvgWidget`` or raster/custom image via ``QPixmap``."""
    is_svg = image_path.suffix.lower() == ".svg"
    if is_svg and not is_custom_image and _HAS_QTSVG and QSvgWidget is not None and image_path.is_file():
        w = QSvgWidget(str(image_path), parent)
        w.setObjectName("AvatarSvgWidget")
        w.setFixedSize(size, size)
        return w

    lbl = QLabel(parent)
    lbl.setObjectName("AvatarImageLabel")
    lbl.setFixedSize(size, size)
    lbl.setAlignment(Qt.AlignCenter)
    pm = QPixmap()
    if image_path.is_file():
        pm.load(str(image_path))
        if pm.isNull() and is_svg:
            pm = QIcon(str(image_path)).pixmap(QSize(size, size))
    if not pm.isNull():
        lbl.setPixmap(pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    else:
        lbl.setText(fallback_text)
    return lbl


class BreakReminderDialog(QDialog):
    """Humorous 20-20-6 ergonomic break reminder modal."""

    AVATAR_SIZE_PX: int = 118

    def __init__(
        self,
        avatar_spec: AvatarSpec,
        image_path: Path,
        *,
        is_custom_image: bool = False,
        break_minutes: int = 30,
        snooze_minutes: int = 5,
        active_hhmm: str = "00:00",
        breaks_taken: int = 0,
        quip_index: int = 0,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("BreakReminderDialog")
        self.avatar_spec = avatar_spec
        self.image_path = Path(image_path)
        self.choice: str = "snooze"

        quips = avatar_spec.quips
        humor_text = quips[abs(int(quip_index)) % len(quips)] if quips else "Time for a quick eye rest!"

        self.setWindowTitle(f"{avatar_spec.display_name} - Eye-Rest Break")
        self.setModal(True)
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 12)
        root.setSpacing(10)

        card = QFrame(self)
        card.setObjectName("BreakCard")
        card.setStyleSheet(
            "QFrame#BreakCard { background-color: #f8fafc; "
            "border: 1px solid #cbd5e1; border-radius: 10px; }"
        )
        card_row = QHBoxLayout(card)
        card_row.setContentsMargins(14, 14, 14, 14)
        card_row.setSpacing(14)

        self.avatar_widget = build_avatar_widget(
            card,
            self.image_path,
            is_custom_image=is_custom_image,
            size=self.AVATAR_SIZE_PX,
            fallback_text=avatar_spec.display_name[:3].upper(),
        )
        card_row.addWidget(self.avatar_widget, 0, Qt.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(6)

        badge = QLabel(f"  {avatar_spec.display_name}  ", card)
        badge.setStyleSheet(
            "QLabel { background-color: #e0f2fe; color: #0369a1; "
            "border: 1px solid #7dd3fc; border-radius: 9px; "
            "font-size: 10.5px; font-weight: 700; padding: 1px 6px; }"
        )
        badge.setSizePolicy(badge.sizePolicy().horizontalPolicy(), badge.sizePolicy().verticalPolicy())
        col.addWidget(badge, 0, Qt.AlignLeft)

        self.lbl_title = QLabel(f"Time for a quick break ({int(break_minutes)} min)", card)
        self.lbl_title.setStyleSheet("font-size: 14px; font-weight: 700; color: #0f172a;")
        col.addWidget(self.lbl_title)

        self.lbl_humor = QLabel(humor_text, card)
        self.lbl_humor.setWordWrap(True)
        self.lbl_humor.setStyleSheet("font-size: 12.5px; color: #1e293b;")
        col.addWidget(self.lbl_humor)

        self.lbl_tip = QLabel(
            "20-20-6 Rule: Rest your eyes on something 6 m away for 20 seconds and stretch your shoulders.",
            card,
        )
        self.lbl_tip.setWordWrap(True)
        self.lbl_tip.setStyleSheet("font-size: 11px; color: #475569;")
        col.addWidget(self.lbl_tip)
        col.addStretch(1)

        card_row.addLayout(col, 1)
        root.addWidget(card)

        self.lbl_stats = QLabel(
            f"Interval: {int(break_minutes)} min  |  "
            f"Session active: {active_hhmm}  |  "
            f"Breaks taken: {int(breaks_taken)}",
            self,
        )
        self.lbl_stats.setAlignment(Qt.AlignCenter)
        self.lbl_stats.setStyleSheet(
            "background-color: #f1f5f9; border: 1px solid #e2e8f0; "
            "border-radius: 6px; padding: 6px 10px; "
            "font-size: 11.5px; font-weight: 600; color: #334155;"
        )
        root.addWidget(self.lbl_stats)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch(1)

        self.btn_snooze = QPushButton(f"Snooze {int(snooze_minutes)}m", self)
        self.btn_snooze.setObjectName("BreakSnoozeButton")
        self.btn_snooze.setIcon(get_icon("snooze", 18))
        self.btn_snooze.setIconSize(QSize(18, 18))
        self.btn_snooze.setToolTip(
            format_tooltip("Snooze", f"Postpone this break reminder by {int(snooze_minutes)} minutes.")
        )
        self.btn_snooze.clicked.connect(self._on_snooze)
        btn_row.addWidget(self.btn_snooze)

        self.btn_take_break = QPushButton("Take Break", self)
        self.btn_take_break.setObjectName("BreakAcceptButton")
        self.btn_take_break.setIcon(get_icon("accept", 18))
        self.btn_take_break.setIconSize(QSize(18, 18))
        self.btn_take_break.setStyleSheet(
            "QPushButton { background-color: #0d9488; color: #ffffff; "
            "font-weight: 700; padding: 6px 14px; border-radius: 5px; }"
            "QPushButton:hover { background-color: #0f766e; }"
        )
        self.btn_take_break.setDefault(True)
        self.btn_take_break.clicked.connect(self._on_take_break)
        btn_row.addWidget(self.btn_take_break)

        root.addLayout(btn_row)

    def _on_take_break(self) -> None:
        self.choice = "break"
        self.accept()

    def _on_snooze(self) -> None:
        self.choice = "snooze"
        self.reject()

    def done(self, result: int) -> None:
        self.choice = "break" if result == QDialog.Accepted else "snooze"
        super().done(result)

    def exec_choice(self) -> str:
        self.exec_()
        return self.choice
