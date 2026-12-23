# -*- coding: utf-8 -*-
"""Entry point for the Intensive Mapping Assist QGIS plugin."""

from __future__ import annotations

from typing import Any


def classFactory(iface: Any) -> Any:  # noqa: N802
    """Load IntensiveMappingAssistPlugin class from file main.py."""
    from .main import IntensiveMappingAssistPlugin

    return IntensiveMappingAssistPlugin(iface)
