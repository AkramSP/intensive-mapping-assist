# -*- coding: utf-8 -*-
"""Headless QGIS bootstrap for running Intensive Mapping Assist unit tests."""

from __future__ import annotations

import os
from pathlib import Path
import sys
from typing import List, Optional

_QGS_APP: Optional[object] = None


def _discover_qgis_prefixes() -> List[Path]:
    """Locate local QGIS installation folders dynamically across platforms."""
    candidates: List[Path] = []
    env_prefix = os.environ.get("QGIS_PREFIX_PATH", "").strip()
    if env_prefix:
        candidates.append(Path(env_prefix))

    program_files = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
    if program_files.is_dir():
        qgis_dirs = sorted(
            (d for d in program_files.glob("QGIS*") if d.is_dir()),
            key=lambda p: p.name,
            reverse=True,
        )
        for d in qgis_dirs:
            for sub in ("apps/qgis-ltr", "apps/qgis"):
                cand = d / sub
                if cand.is_dir():
                    candidates.append(cand)

    for posix_cand in (Path("/usr"), Path("/Applications/QGIS.app/Contents/MacOS")):
        if posix_cand.is_dir():
            candidates.append(posix_cand)
    return candidates


def ensure_qgis_app() -> object:
    global _QGS_APP
    if _QGS_APP is not None:
        return _QGS_APP

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    repo_root = Path(__file__).resolve().parents[1]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))

    prefix: Optional[Path] = None
    for cand in _discover_qgis_prefixes():
        if (cand / "python").is_dir() or (cand / "share/qgis/python").is_dir():
            prefix = cand
            break

    if prefix is not None:
        os.environ["QGIS_PREFIX_PATH"] = str(prefix)
        if os.name == "nt" and len(prefix.parents) > 1:
            root_dir = prefix.parents[1]
            for bin_dir in (root_dir / "bin", prefix / "bin", root_dir / "apps" / "Qt5" / "bin"):
                if bin_dir.is_dir():
                    os.environ["PATH"] = f"{bin_dir};{os.environ.get('PATH', '')}"
                    if hasattr(os, "add_dll_directory"):
                        try:
                            os.add_dll_directory(str(bin_dir))
                        except OSError:
                            pass
        for py_dir in (prefix / "python", prefix / "python" / "plugins"):
            if py_dir.is_dir() and str(py_dir) not in sys.path:
                sys.path.insert(0, str(py_dir))

    from qgis.core import QgsApplication

    existing = QgsApplication.instance()
    if existing is not None:
        _QGS_APP = existing
        return _QGS_APP

    app = QgsApplication([], False)
    if prefix is not None:
        app.setPrefixPath(str(prefix), True)
    app.initQgis()
    _QGS_APP = app
    return _QGS_APP
