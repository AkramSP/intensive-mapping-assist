# -*- coding: utf-8 -*-
"""Fun Project Save Reminder pop-up modal using the user's chosen avatar."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

try:
    from qgis.PyQt.QtCore import QSize, Qt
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
    from PyQt5.QtWidgets import (  # type: ignore[no-redef]
        QDialog,
        QFrame,
        QHBoxLayout,
        QLabel,
        QPushButton,
        QVBoxLayout,
        QWidget,
    )

from ..core.break_timer import AvatarSpec
from ..core.icon_factory import format_tooltip, get_icon
from .break_dialog import build_avatar_widget


class SaveReminderDialog(QDialog):
    """Friendly save-your-project modal with 1-click Save Now, Snooze, and Dismiss."""

    AVATAR_SIZE_PX: int = 110

    def __init__(
        self,
        avatar_spec: AvatarSpec,
        image_path: Path,
        *,
        is_custom_image: bool = False,
        interval_minutes: int = 15,
        snooze_minutes: int = 5,
        elapsed_since_save: str = "15:00",
        is_dirty: bool = True,
        quip_index: int = 0,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("SaveReminderDialog")
        self.choice: str = "dismiss"
        self.avatar_spec = avatar_spec

        quips = avatar_spec.save_quips
        humor_text = (
            quips[abs(int(quip_index)) % len(quips)]
            if quips
            else "Protect your latest mapping edits with a quick save!"
        )

        self.setWindowTitle("Save Project Reminder - Intensive Mapping Assist")
        self.setModal(True)
        self.setMinimumWidth(450)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 12)
        root.setSpacing(10)

        card = QFrame(self)
        card.setObjectName("SaveReminderCard")
        card.setStyleSheet(
            "QFrame#SaveReminderCard { background-color: #fffbeb; "
            "border: 1px solid #fcd34d; border-radius: 10px; }"
        )
        card_row = QHBoxLayout(card)
        card_row.setContentsMargins(14, 14, 14, 14)
        card_row.setSpacing(14)

        self.avatar_widget = build_avatar_widget(
            card,
            Path(image_path),
            is_custom_image=is_custom_image,
            size=self.AVATAR_SIZE_PX,
            fallback_text=avatar_spec.display_name[:3].upper(),
        )
        card_row.addWidget(self.avatar_widget, 0, Qt.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(6)

        status_text = "Unsaved Changes Detected" if is_dirty else "Periodic Save Check"
        badge_bg = "#fef2f2" if is_dirty else "#e0f2fe"
        badge_fg = "#b91c1c" if is_dirty else "#0369a1"
        badge_bd = "#fca5a5" if is_dirty else "#7dd3fc"
        badge = QLabel(f"  {status_text}  ", card)
        badge.setStyleSheet(
            f"QLabel {{ background-color: {badge_bg}; color: {badge_fg}; "
            f"border: 1px solid {badge_bd}; border-radius: 9px; "
            f"font-size: 10.5px; font-weight: 700; padding: 1px 6px; }}"
        )
        col.addWidget(badge, 0, Qt.AlignLeft)

        self.lbl_title = QLabel("Quick Save Check!", card)
        self.lbl_title.setStyleSheet("font-size: 14.5px; font-weight: 700; color: #0f172a;")
        col.addWidget(self.lbl_title)

        self.lbl_humor = QLabel(humor_text, card)
        self.lbl_humor.setWordWrap(True)
        self.lbl_humor.setStyleSheet("font-size: 12.5px; color: #1e293b;")
        col.addWidget(self.lbl_humor)

        self.lbl_detail = QLabel(
            f"Time since last save: <b>{elapsed_since_save}</b>  (interval: {int(interval_minutes)} min)",
            card,
        )
        self.lbl_detail.setStyleSheet("font-size: 11px; color: #475569;")
        col.addWidget(self.lbl_detail)
        col.addStretch(1)

        card_row.addLayout(col, 1)
        root.addWidget(card)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.btn_dismiss = QPushButton("Dismiss", self)
        self.btn_dismiss.setObjectName("SaveReminderDismissButton")
        self.btn_dismiss.clicked.connect(self._on_dismiss)
        btn_row.addWidget(self.btn_dismiss)

        btn_row.addStretch(1)

        self.btn_snooze = QPushButton(f"Snooze {int(snooze_minutes)}m", self)
        self.btn_snooze.setObjectName("SaveReminderSnoozeButton")
        self.btn_snooze.setIcon(get_icon("snooze", 16))
        self.btn_snooze.setIconSize(QSize(16, 16))
        self.btn_snooze.clicked.connect(self._on_snooze)
        btn_row.addWidget(self.btn_snooze)

        self.btn_save_now = QPushButton("Save Project Now", self)
        self.btn_save_now.setObjectName("SaveReminderSaveNowButton")
        self.btn_save_now.setIcon(get_icon("save_now", 18))
        self.btn_save_now.setIconSize(QSize(18, 18))
        self.btn_save_now.setToolTip(
            format_tooltip("Save Project Now", "Trigger QGIS project save immediately and reset the reminder timer.")
        )
        self.btn_save_now.setStyleSheet(
            "QPushButton { background-color: #16a34a; color: #ffffff; "
            "font-weight: 700; padding: 6px 14px; border-radius: 5px; }"
            "QPushButton:hover { background-color: #15803d; }"
        )
        self.btn_save_now.setDefault(True)
        self.btn_save_now.clicked.connect(self._on_save_now)
        btn_row.addWidget(self.btn_save_now)

        root.addLayout(btn_row)

    def _on_save_now(self) -> None:
        self.choice = "save"
        self.accept()

    def _on_snooze(self) -> None:
        self.choice = "snooze"
        self.reject()

    def _on_dismiss(self) -> None:
        self.choice = "dismiss"
        self.reject()

    def exec_choice(self) -> str:
        self.exec_()
        return self.choice
