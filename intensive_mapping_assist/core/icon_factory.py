# -*- coding: utf-8 -*-
"""Custom SVG icon factory for Intensive Mapping Assist."""

from __future__ import annotations

from typing import Dict

try:
    from qgis.PyQt.QtCore import QByteArray, QSize, Qt
    from qgis.PyQt.QtGui import QIcon, QPainter, QPixmap
    from qgis.PyQt.QtSvg import QSvgRenderer
    from qgis.PyQt.QtWidgets import QAbstractButton, QToolButton
except ImportError:  # pragma: no cover
    from PyQt5.QtCore import QByteArray, QSize, Qt  # type: ignore[no-redef]
    from PyQt5.QtGui import QIcon, QPainter, QPixmap  # type: ignore[no-redef]
    from PyQt5.QtSvg import QSvgRenderer  # type: ignore[no-redef]
    from PyQt5.QtWidgets import QAbstractButton, QToolButton  # type: ignore[no-redef]


_SVG_PATHS: Dict[str, str] = {
    "play": (
        '<polygon points="6,4 20,12 6,20" fill="#16A34A" stroke="#166534" '
        'stroke-width="1.5" stroke-linejoin="round"/>'
    ),
    "pause": (
        '<rect x="6" y="4" width="4.5" height="16" rx="1" fill="#EA580C" stroke="#9A3412" stroke-width="1.2"/>'
        '<rect x="13.5" y="4" width="4.5" height="16" rx="1" fill="#EA580C" stroke="#9A3412" stroke-width="1.2"/>'
    ),
    "lock_split": (
        '<rect x="2.5" y="4" width="7.5" height="16" rx="1.4" fill="#E0F2FE" stroke="#0369A1" stroke-width="1.8"/>'
        '<rect x="14" y="4" width="7.5" height="16" rx="1.4" fill="#DCFCE7" stroke="#15803D" stroke-width="1.8"/>'
        '<line x1="12" y1="3" x2="12" y2="9" stroke="#334155" stroke-width="1.8" stroke-linecap="round"/>'
        '<rect x="8.5" y="12.5" width="7" height="6" rx="1.2" fill="#FEF3C7" stroke="#D97706" stroke-width="1.6"/>'
        '<path d="M10,12.5 L10,10.8 A2,2 0 0,1 14,10.8 L14,12.5" fill="none" stroke="#D97706" stroke-width="1.6"/>'
    ),
    "hide_header": (
        '<rect x="3" y="4" width="18" height="16" rx="2" fill="#F1F5F9" stroke="#334155" stroke-width="1.8"/>'
        '<rect x="3" y="4" width="18" height="5" rx="1.2" fill="#CBD5E1" stroke="#334155" stroke-width="1.4"/>'
        '<line x1="6" y1="15" x2="18" y2="15" stroke="#0284C7" stroke-width="2" stroke-linecap="round"/>'
        '<line x1="4" y1="20" x2="20" y2="4" stroke="#DC2626" stroke-width="2" stroke-linecap="round"/>'
    ),
    "lock_scale": (
        '<rect x="5" y="10.5" width="14" height="10" rx="2" fill="#FEF3C7" stroke="#B45309" stroke-width="1.8"/>'
        '<path d="M8,10.5 L8,7.2 A4,4 0 0,1 16,7.2 L16,10.5" fill="none" stroke="#B45309" stroke-width="2"/>'
        '<circle cx="12" cy="15.5" r="1.9" fill="#0F172A"/>'
    ),
    "scale_snap": (
        '<rect x="2.5" y="7" width="19" height="10" rx="1.5" fill="#E0F2FE" stroke="#0369A1" stroke-width="1.8"/>'
        '<line x1="6.5" y1="7" x2="6.5" y2="12" stroke="#0C4A6E" stroke-width="1.6"/>'
        '<line x1="10" y1="7" x2="10" y2="10.5" stroke="#0C4A6E" stroke-width="1.5"/>'
        '<line x1="12" y1="7" x2="12" y2="13.5" stroke="#DC2626" stroke-width="1.8"/>'
        '<line x1="14" y1="7" x2="14" y2="10.5" stroke="#0C4A6E" stroke-width="1.5"/>'
        '<line x1="17.5" y1="7" x2="17.5" y2="12" stroke="#0C4A6E" stroke-width="1.6"/>'
    ),
    "scale_bar": (
        '<line x1="3" y1="16" x2="21" y2="16" stroke="#0F172A" stroke-width="2.4" stroke-linecap="round"/>'
        '<line x1="4" y1="9" x2="4" y2="16.5" stroke="#0284C7" stroke-width="2.2" stroke-linecap="round"/>'
        '<line x1="8" y1="12" x2="8" y2="16.5" stroke="#0284C7" stroke-width="1.8" stroke-linecap="round"/>'
        '<line x1="12" y1="9" x2="12" y2="16.5" stroke="#D97706" stroke-width="2.2" stroke-linecap="round"/>'
        '<line x1="16" y1="12" x2="16" y2="16.5" stroke="#0284C7" stroke-width="1.8" stroke-linecap="round"/>'
        '<line x1="20" y1="9" x2="20" y2="16.5" stroke="#0284C7" stroke-width="2.2" stroke-linecap="round"/>'
    ),
    "crosshair": (
        '<circle cx="12" cy="12" r="7" fill="none" stroke="#0284C7" stroke-width="2"/>'
        '<line x1="12" y1="2" x2="12" y2="8.5" stroke="#0284C7" stroke-width="2" stroke-linecap="round"/>'
        '<line x1="12" y1="15.5" x2="12" y2="22" stroke="#0284C7" stroke-width="2" stroke-linecap="round"/>'
        '<line x1="2" y1="12" x2="8.5" y2="12" stroke="#0284C7" stroke-width="2" stroke-linecap="round"/>'
        '<line x1="15.5" y1="12" x2="22" y2="12" stroke="#0284C7" stroke-width="2" stroke-linecap="round"/>'
        '<circle cx="12" cy="12" r="1.6" fill="#D97706"/>'
    ),
    "pin": (
        '<circle cx="12" cy="12" r="6.5" fill="none" stroke="#DC2626" stroke-width="2"/>'
        '<line x1="12" y1="2" x2="12" y2="22" stroke="#DC2626" stroke-width="2" stroke-linecap="round"/>'
        '<line x1="2" y1="12" x2="22" y2="12" stroke="#DC2626" stroke-width="2" stroke-linecap="round"/>'
        '<circle cx="12" cy="12" r="2.2" fill="#FDE047" stroke="#DC2626" stroke-width="1"/>'
    ),
    "nudge_up": (
        '<polygon points="12,5 20,16 4,16" fill="#0369A1" stroke="#0C4A6E" stroke-width="1.4" stroke-linejoin="round"/>'
    ),
    "nudge_down": (
        '<polygon points="12,19 20,8 4,8" fill="#0369A1" stroke="#0C4A6E" stroke-width="1.4" stroke-linejoin="round"/>'
    ),
    "nudge_left": (
        '<polygon points="5,12 16,4 16,20" fill="#0369A1" stroke="#0C4A6E" stroke-width="1.4" stroke-linejoin="round"/>'
    ),
    "nudge_right": (
        '<polygon points="19,12 8,4 8,20" fill="#0369A1" stroke="#0C4A6E" stroke-width="1.4" stroke-linejoin="round"/>'
    ),
    "copy": (
        '<rect x="8" y="7" width="12" height="14" rx="1.5" fill="#FFFFFF" stroke="#334155" stroke-width="1.8"/>'
        '<path d="M16,7 L16,4.5 C16,3.7 15.3,3 14.5,3 L5.5,3 C4.7,3 4,3.7 4,4.5 L4,16.5 C4,17.3 4.7,18 5.5,18 L8,18" '
        'fill="none" stroke="#334155" stroke-width="1.8"/>'
    ),
    "clear": (
        '<polyline points="4,7 20,7" fill="none" stroke="#DC2626" stroke-width="2" stroke-linecap="round"/>'
        '<path d="M9,7 L9,4.5 L15,4.5 L15,7" fill="none" stroke="#DC2626" stroke-width="1.8" stroke-linejoin="round"/>'
        '<path d="M6.5,7 L7.5,20 L16.5,20 L17.5,7" fill="#FEE2E2" stroke="#DC2626" stroke-width="1.8" stroke-linejoin="round"/>'
        '<line x1="10" y1="11" x2="10" y2="16.5" stroke="#DC2626" stroke-width="1.6" stroke-linecap="round"/>'
        '<line x1="14" y1="11" x2="14" y2="16.5" stroke="#DC2626" stroke-width="1.6" stroke-linecap="round"/>'
    ),
    "goto": (
        '<circle cx="12" cy="12" r="7.5" fill="none" stroke="#0369A1" stroke-width="2"/>'
        '<polyline points="11,8 15.5,12 11,16" fill="none" stroke="#0369A1" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
        '<line x1="7" y1="12" x2="15" y2="12" stroke="#0369A1" stroke-width="2" stroke-linecap="round"/>'
    ),
    "reload": (
        '<path d="M19,12 A7,7 0 1,1 16.5,6.5" fill="none" stroke="#0369A1" stroke-width="2.2" stroke-linecap="round"/>'
        '<polyline points="17,3 17,7.5 12.5,7.5" fill="none" stroke="#0369A1" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    "refresh": (
        '<path d="M19,12 A7,7 0 1,1 16.5,6.5" fill="none" stroke="#0F766E" stroke-width="2.2" stroke-linecap="round"/>'
        '<polyline points="17,3 17,7.5 12.5,7.5" fill="none" stroke="#0F766E" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    "revert": (
        '<path d="M8,8 L4,12 L8,16" fill="none" stroke="#DC2626" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M4,12 L15,12 A5,5 0 1,1 15,20 L10,20" fill="none" stroke="#DC2626" stroke-width="2.2" stroke-linecap="round"/>'
    ),
    "break_timer": (
        '<circle cx="12" cy="13" r="8" fill="#FEF3C7" stroke="#D97706" stroke-width="2"/>'
        '<line x1="9" y1="2.5" x2="15" y2="2.5" stroke="#D97706" stroke-width="2.2" stroke-linecap="round"/>'
        '<polyline points="12,9 12,13 15,15" fill="none" stroke="#EA580C" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    "save_reminder": (
        '<path d="M5,4 L16,4 L20,8 L20,20 L5,20 Z" fill="#DCFCE7" stroke="#15803D" stroke-width="1.8" stroke-linejoin="round"/>'
        '<rect x="8" y="4" width="6" height="5" fill="#FFFFFF" stroke="#15803D" stroke-width="1.4"/>'
        '<rect x="8" y="13" width="8.5" height="7" fill="#FFFFFF" stroke="#15803D" stroke-width="1.4"/>'
    ),
    "save_now": (
        '<path d="M4.5,4 L15.5,4 L19.5,8 L19.5,20 L4.5,20 Z" fill="#16A34A" stroke="#166534" stroke-width="1.6" stroke-linejoin="round"/>'
        '<rect x="7.5" y="4" width="6" height="5" fill="#FFFFFF" stroke="#166534" stroke-width="1.2"/>'
        '<rect x="7.5" y="13" width="9" height="7" fill="#FFFFFF" stroke="#166534" stroke-width="1.2"/>'
    ),
    "snooze": (
        '<circle cx="12" cy="12" r="8.5" fill="#EEF2FF" stroke="#4F46E5" stroke-width="2"/>'
        '<polyline points="12,7 12,12 16,14" fill="none" stroke="#4F46E5" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    "accept": (
        '<circle cx="12" cy="12" r="9" fill="#DCFCE7" stroke="#15803D" stroke-width="2"/>'
        '<polyline points="7.5,12.5 10.5,15.5 16.5,9" fill="none" stroke="#15803D" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    "settings": (
        '<circle cx="12" cy="12" r="3.6" fill="none" stroke="#334155" stroke-width="2.2"/>'
        '<path d="M12,2.5 L12,5.5 M12,18.5 L12,21.5 M2.5,12 L5.5,12 M18.5,12 L21.5,12 '
        'M5.2,5.2 L7.4,7.4 M16.6,16.6 L18.8,18.8 M18.8,5.2 L16.6,7.4 M7.4,16.6 L5.2,18.8" '
        'stroke="#334155" stroke-width="2.2" stroke-linecap="round"/>'
    ),
    "avatar": (
        '<circle cx="12" cy="12" r="9" fill="#FEF9C3" stroke="#CA8A04" stroke-width="1.8"/>'
        '<circle cx="9" cy="10" r="1.4" fill="#1E293B"/>'
        '<circle cx="15" cy="10" r="1.4" fill="#1E293B"/>'
        '<path d="M8.5,14 Q12,17.5 15.5,14" fill="none" stroke="#92400E" stroke-width="1.8" stroke-linecap="round"/>'
    ),
    "keyboard": (
        '<rect x="2.5" y="6" width="19" height="12" rx="2" fill="#F1F5F9" stroke="#334155" stroke-width="1.8"/>'
        '<line x1="6" y1="10" x2="8" y2="10" stroke="#334155" stroke-width="1.8" stroke-linecap="round"/>'
        '<line x1="11" y1="10" x2="13" y2="10" stroke="#334155" stroke-width="1.8" stroke-linecap="round"/>'
        '<line x1="16" y1="10" x2="18" y2="10" stroke="#334155" stroke-width="1.8" stroke-linecap="round"/>'
        '<line x1="7" y1="14" x2="17" y2="14" stroke="#0284C7" stroke-width="2" stroke-linecap="round"/>'
    ),
}


class IconFactory:
    """Generates and caches crisp SVG QIcons."""

    _cache: Dict[str, QIcon] = {}

    @classmethod
    def get_icon(cls, name: str, size: int = 20) -> QIcon:
        key = (name or "settings").strip().lower().replace(" ", "_")
        cache_key = f"{key}:{size}"
        if cache_key in cls._cache:
            return cls._cache[cache_key]

        body = _SVG_PATHS.get(key, _SVG_PATHS["settings"])
        svg_xml = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
            f'width="{size}" height="{size}">{body}</svg>'
        )
        renderer = QSvgRenderer(QByteArray(svg_xml.encode("utf-8")))
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing, True)
        renderer.render(painter)
        painter.end()

        icon = QIcon(pixmap)
        cls._cache[cache_key] = icon
        return icon

    @classmethod
    def clear_cache(cls) -> None:
        cls._cache.clear()


def get_icon(name: str, size: int = 20) -> QIcon:
    """Return a cached SVG QIcon by logical name."""
    return IconFactory.get_icon(name, size=size)


def format_tooltip(title: str, description: str, shortcut: str = "") -> str:
    """Format a concise HTML tooltip with optional hotkey suffix."""
    header = f"{title} ({shortcut})" if shortcut else title
    return f"<b>{header}</b><br>{description}"


def style_icon_button(
    button: QAbstractButton,
    icon_name: str,
    title: str,
    description: str,
    shortcut: str = "",
    label: str = "",
    icon_size: int = 18,
) -> QAbstractButton:
    """Configure an icon-first button with rich tooltip."""
    button.setIcon(get_icon(icon_name, size=icon_size))
    button.setIconSize(QSize(icon_size, icon_size))
    button.setText(label)
    button.setToolTip(format_tooltip(title, description, shortcut))
    if isinstance(button, QToolButton):
        button.setToolButtonStyle(
            Qt.ToolButtonTextBesideIcon if label else Qt.ToolButtonIconOnly
        )
    elif not label:
        button.setFixedWidth(max(icon_size + 12, 28))
    return button
