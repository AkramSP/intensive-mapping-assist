#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Release validator and packager for Intensive Mapping Assist."""

from __future__ import annotations

import configparser
from pathlib import Path
import re
import shutil
from typing import List
import zipfile

REPO_ROOT = Path(__file__).resolve().parent
PLUGIN_DIR = REPO_ROOT / "intensive_mapping_assist"
DIST_DIR = REPO_ROOT / "dist"

REQUIRED_METADATA_KEYS = (
    "name",
    "qgisMinimumVersion",
    "description",
    "about",
    "version",
    "author",
    "email",
    "repository",
    "tracker",
    "homepage",
    "icon",
)
REQUIRED_FILES = (
    "__init__.py",
    "main.py",
    "metadata.txt",
    "LICENSE",
    "icon.png",
    "resources/icon.svg",
    "resources/avatars/cat.svg",
    "resources/avatars/dog.svg",
    "resources/avatars/sponge_buddy.svg",
    "resources/avatars/bears_stack.svg",
    "resources/avatars/twin_kids.svg",
    "resources/avatars/capybara.svg",
    "resources/avatars/red_panda.svg",
    "resources/avatars/owl.svg",
)
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
EXCLUDED_DIRS = frozenset({"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".git", "tests"})
EXCLUDED_SUFFIXES = (".pyc", ".pyo", ".pyd", ".tmp", ".bak", ".log")
EXCLUDED_NAMES = frozenset({".DS_Store", "Thumbs.db", "desktop.ini"})


def clean_caches(plugin_dir: Path) -> int:
    removed = 0
    for p in sorted(plugin_dir.rglob("*"), key=lambda x: len(x.parts), reverse=True):
        if not p.exists():
            continue
        if p.is_dir() and p.name in EXCLUDED_DIRS:
            shutil.rmtree(p, ignore_errors=True)
            removed += 1
        elif p.is_file() and (p.name in EXCLUDED_NAMES or p.name.lower().endswith(EXCLUDED_SUFFIXES)):
            p.unlink(missing_ok=True)
            removed += 1
    return removed


def validate_plugin(plugin_dir: Path) -> str:
    meta_path = plugin_dir / "metadata.txt"
    if not meta_path.is_file():
        raise FileNotFoundError(f"Missing {meta_path}")

    parser = configparser.ConfigParser()
    parser.optionxform = str
    parser.read(meta_path, encoding="utf-8")
    if not parser.has_section("general"):
        raise ValueError("metadata.txt missing [general] section")
    general = dict(parser.items("general"))

    missing = [k for k in REQUIRED_METADATA_KEYS if not general.get(k, "").strip()]
    if missing:
        raise ValueError(f"metadata.txt missing keys: {', '.join(missing)}")

    version = general["version"].strip()
    if not SEMVER_RE.fullmatch(version):
        raise ValueError(f"Invalid version '{version}' (expected X.Y.Z)")

    missing_files = [rel for rel in REQUIRED_FILES if not (plugin_dir / rel).is_file()]
    if missing_files:
        raise FileNotFoundError(f"Missing required files: {', '.join(missing_files)}")

    for p in sorted(plugin_dir.rglob("*.py")):
        rel = p.relative_to(plugin_dir)
        if any(part in EXCLUDED_DIRS for part in rel.parts):
            continue
        compile(p.read_text(encoding="utf-8"), str(p), "exec")

    return version


def build_zip(plugin_dir: Path, output_zip: Path) -> List[str]:
    output_zip.parent.mkdir(parents=True, exist_ok=True)
    if output_zip.exists():
        output_zip.unlink()
    packaged: List[str] = []
    prefix = plugin_dir.name
    with zipfile.ZipFile(output_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for p in sorted(plugin_dir.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(plugin_dir)
            if any(part in EXCLUDED_DIRS for part in rel.parts):
                continue
            if p.name in EXCLUDED_NAMES or p.name.lower().endswith(EXCLUDED_SUFFIXES):
                continue
            arcname = f"{prefix}/{rel.as_posix()}"
            zf.write(p, arcname=arcname)
            packaged.append(arcname)

    with zipfile.ZipFile(output_zip, "r") as zf_check:
        bad = zf_check.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt ZIP entry: {bad}")
        names = set(zf_check.namelist())
        for req in ("LICENSE", "metadata.txt", "__init__.py", "icon.png"):
            if f"{prefix}/{req}" not in names:
                raise RuntimeError(f"Required ZIP entry missing: {prefix}/{req}")
    return packaged


def main() -> int:
    removed = clean_caches(PLUGIN_DIR)
    version = validate_plugin(PLUGIN_DIR)
    out_zip = DIST_DIR / f"intensive_mapping_assist_v{version}.zip"
    files = build_zip(PLUGIN_DIR, out_zip)
    size_kb = out_zip.stat().st_size / 1024.0
    if size_kb > 25 * 1024:
        raise RuntimeError(f"ZIP exceeds 25 MB QGIS repository limit: {size_kb:.1f} KB")
    print(f"[BUILD OK] Intensive Mapping Assist v{version}")
    print(f"  Cleaned caches : {removed}")
    print(f"  Packaged files : {len(files)}")
    print(f"  Output archive : {out_zip} ({size_kb:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
