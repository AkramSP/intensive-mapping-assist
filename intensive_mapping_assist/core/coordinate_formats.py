# -*- coding: utf-8 -*-
"""Pure-Python 0ms coordinate conversions: MGRS, DD, DMS, UTM, and Plus Codes (OLC)."""

from __future__ import annotations

from enum import Enum
import math
import re
from typing import Dict, Optional, Tuple

try:
    from qgis.core import (
        QgsCoordinateReferenceSystem,
        QgsCoordinateTransform,
        QgsPointXY,
        QgsProject,
    )
except ImportError:  # pragma: no cover
    raise


class CoordinateFormat(str, Enum):
    """Supported live readout and Go-To coordinate formats."""

    MGRS = "MGRS"
    DD = "Lat/Lon DD"
    DMS = "Lat/Lon DMS"
    UTM = "UTM"
    PLUS_CODE = "Plus Codes"

    @classmethod
    def from_label(cls, text: str) -> "CoordinateFormat":
        cleaned = str(text or "").strip().lower()
        for member in cls:
            if member.value.lower() == cleaned or member.name.lower() == cleaned:
                return member
        if "dms" in cleaned:
            return cls.DMS
        if "dd" in cleaned or "lat" in cleaned:
            return cls.DD
        if "utm" in cleaned:
            return cls.UTM
        if "plus" in cleaned or "olc" in cleaned:
            return cls.PLUS_CODE
        return cls.MGRS


# ---------------------------------------------------------------------------
# Cached CRS & Transform Helpers
# ---------------------------------------------------------------------------
_WGS84_CRS_CACHE: Optional[QgsCoordinateReferenceSystem] = None
_UTM_CRS_CACHE: Dict[int, QgsCoordinateReferenceSystem] = {}
_TRANSFORM_CACHE: Dict[Tuple[str, str], QgsCoordinateTransform] = {}
_MAX_TRANSFORM_CACHE: int = 64


def get_wgs84_crs() -> QgsCoordinateReferenceSystem:
    """Return cached WGS84 geographic CRS (EPSG:4326)."""
    global _WGS84_CRS_CACHE
    if _WGS84_CRS_CACHE is None or not _WGS84_CRS_CACHE.isValid():
        _WGS84_CRS_CACHE = QgsCoordinateReferenceSystem("EPSG:4326")
    return _WGS84_CRS_CACHE


def get_utm_crs(epsg: int) -> QgsCoordinateReferenceSystem:
    """Return cached WGS84 UTM CRS for an EPSG code."""
    crs = _UTM_CRS_CACHE.get(epsg)
    if crs is None or not crs.isValid():
        crs = QgsCoordinateReferenceSystem(f"EPSG:{epsg}")
        _UTM_CRS_CACHE[epsg] = crs
    return crs


def _crs_key(crs: QgsCoordinateReferenceSystem) -> str:
    return crs.authid() or crs.toWkt()


def transform_point(
    point: QgsPointXY,
    src_crs: Optional[QgsCoordinateReferenceSystem],
    dst_crs: Optional[QgsCoordinateReferenceSystem],
) -> QgsPointXY:
    """Transform ``point`` from ``src_crs`` to ``dst_crs`` using cached transforms."""
    if (
        src_crs is None
        or dst_crs is None
        or not src_crs.isValid()
        or not dst_crs.isValid()
        or src_crs == dst_crs
    ):
        return QgsPointXY(float(point.x()), float(point.y()))

    src_auth = src_crs.authid()
    dst_auth = dst_crs.authid()
    if src_auth and src_auth == dst_auth:
        return QgsPointXY(float(point.x()), float(point.y()))

    key = (_crs_key(src_crs), _crs_key(dst_crs))
    xform = _TRANSFORM_CACHE.get(key)
    if xform is None or not xform.isValid():
        if len(_TRANSFORM_CACHE) >= _MAX_TRANSFORM_CACHE:
            _TRANSFORM_CACHE.clear()
        xform = QgsCoordinateTransform(src_crs, dst_crs, QgsProject.instance())
        _TRANSFORM_CACHE[key] = xform

    out = xform.transform(point)
    return QgsPointXY(float(out.x()), float(out.y()))


def _lonlat_to_utm(lon: float, lat: float) -> Tuple[int, str, float, float]:
    """Convert WGS84 lon/lat to ``(zone, hemisphere_N_or_S, easting, northing)``."""
    lon_norm = ((float(lon) + 180.0) % 360.0) - 180.0
    lat_clamped = max(-80.0, min(84.0, float(lat)))
    zone = max(1, min(60, int(math.floor((lon_norm + 180.0) / 6.0) + 1)))
    hemisphere = "S" if lat_clamped < 0.0 else "N"
    utm_epsg = (32700 + zone) if hemisphere == "S" else (32600 + zone)
    pt = transform_point(
        QgsPointXY(lon_norm, lat_clamped), get_wgs84_crs(), get_utm_crs(utm_epsg)
    )
    return zone, hemisphere, float(pt.x()), float(pt.y())


# ---------------------------------------------------------------------------
# 1. MGRS (Pure Python)
# ---------------------------------------------------------------------------
_MGRS_LAT_BANDS: str = "CDEFGHJKLMNPQRSTUVWXX"
_MGRS_COL_SETS: Tuple[str, str, str] = ("ABCDEFGH", "JKLMNPQR", "STUVWXYZ")
_MGRS_ROW_SETS: Tuple[str, str] = ("ABCDEFGHJKLMNPQRSTUV", "FGHJKLMNPQRSTUVABCDE")
_MGRS_PATTERN = re.compile(r"^(\d{1,2})([C-HJ-NP-X])([A-HJ-NP-Z])([A-HJ-NP-V])(\d*)$")


def _lat_to_mgrs_band(lat: float) -> str:
    clamped = max(-80.0, min(84.0, float(lat)))
    idx = int(math.floor((clamped + 80.0) / 8.0))
    return _MGRS_LAT_BANDS[max(0, min(len(_MGRS_LAT_BANDS) - 1, idx))]


def utm_to_mgrs(
    zone: int,
    lat: float,
    easting: float,
    northing: float,
    precision: int = 5,
) -> str:
    """Convert UTM coordinates to an MGRS string."""
    zone_int = max(1, min(60, int(zone)))
    band = _lat_to_mgrs_band(lat)
    set_idx = (zone_int - 1) % 6
    col_letters = _MGRS_COL_SETS[set_idx % 3]
    row_letters = _MGRS_ROW_SETS[set_idx % 2]

    e_int = int(math.floor(float(easting)))
    n_int = int(math.floor(float(northing)))

    col_char = col_letters[max(0, min(7, (e_int // 100000) - 1))]
    row_char = row_letters[(n_int // 100000) % 20]

    digits = max(1, min(5, int(precision)))
    divisor = 10 ** (5 - digits)
    rem_e = (e_int % 100000) // divisor
    rem_n = (n_int % 100000) // divisor
    return f"{zone_int:02d}{band} {col_char}{row_char} {rem_e:0{digits}d} {rem_n:0{digits}d}"


def mgrs_to_utm(mgrs_str: str) -> Tuple[int, str, float, float]:
    """Parse an MGRS string into ``(zone, hemisphere, easting, northing)``."""
    cleaned = re.sub(r"\s+", "", str(mgrs_str or "").strip().upper())
    match = _MGRS_PATTERN.fullmatch(cleaned)
    if not match:
        raise ValueError(f"Invalid MGRS coordinate: '{mgrs_str}'")

    zone = int(match.group(1))
    if not (1 <= zone <= 60):
        raise ValueError(f"MGRS zone out of range (1..60): {zone}")

    band, col_char, row_char, digits = (
        match.group(2),
        match.group(3),
        match.group(4),
        match.group(5),
    )
    if len(digits) % 2 != 0 or len(digits) > 10:
        raise ValueError(f"Invalid MGRS digit count: '{digits}'")

    half = len(digits) // 2
    scale = 10.0 ** (5 - half)
    east_within = float(digits[:half]) * scale if half > 0 else 0.0
    north_within = float(digits[half:]) * scale if half > 0 else 0.0

    set_idx = (zone - 1) % 6
    col_letters = _MGRS_COL_SETS[set_idx % 3]
    row_letters = _MGRS_ROW_SETS[set_idx % 2]
    if col_char not in col_letters or row_char not in row_letters:
        raise ValueError(f"Invalid MGRS 100 km grid '{col_char}{row_char}' for zone {zone}")

    easting = (col_letters.index(col_char) + 1) * 100000.0 + east_within
    hemisphere = "S" if band < "N" else "N"
    band_idx = _MGRS_LAT_BANDS.index(band)
    band_min_lat = -80.0 + band_idx * 8.0
    band_max_lat = 84.0 if band == "X" else (band_min_lat + 8.0)
    band_mid_lat = 0.5 * (band_min_lat + band_max_lat)
    band_mid_northing = (
        band_mid_lat * 111132.0
        if hemisphere == "N"
        else 10000000.0 + band_mid_lat * 111132.0
    )
    within_2m = row_letters.index(row_char) * 100000.0 + north_within
    cycle = int(round((band_mid_northing - within_2m) / 2000000.0))
    northing = max(0.0, cycle * 2000000.0 + within_2m)
    return zone, hemisphere, easting, northing


def point_to_mgrs(
    point: QgsPointXY,
    src_crs: Optional[QgsCoordinateReferenceSystem] = None,
) -> str:
    """Convert a map point into a 1 m precision MGRS string."""
    wgs = transform_point(point, src_crs or get_wgs84_crs(), get_wgs84_crs())
    zone, _hemi, easting, northing = _lonlat_to_utm(wgs.x(), wgs.y())
    return utm_to_mgrs(zone, wgs.y(), easting, northing, precision=5)


# ---------------------------------------------------------------------------
# 2. Lat/Lon Decimal Degrees (DD)
# ---------------------------------------------------------------------------
def format_dd(lat: float, lon: float, precision: int = 6) -> str:
    """Format WGS84 latitude/longitude in decimal degrees."""
    prec = max(3, min(8, int(precision)))
    return f"{float(lat):.{prec}f}, {float(lon):.{prec}f}"


def parse_dd(text: str) -> Tuple[float, float]:
    """Parse decimal degrees (e.g. ``'-6.2087, 106.8456'`` or ``'6.2087S 106.8456E'``)."""
    cleaned = str(text or "").strip().upper()
    if not cleaned:
        raise ValueError("Empty coordinate")

    # Reject DMS strings containing minutes/seconds markers
    if any(sym in cleaned for sym in ("'", '"', "′", "″")):
        raise ValueError("Looks like DMS, not DD")

    # Support optional hemisphere letters
    pattern = re.compile(
        r"^([NS])?\s*([+-]?\d+(?:\.\d+)?)\s*°?\s*([NS])?"
        r"[\s,;]+([EW])?\s*([+-]?\d+(?:\.\d+)?)\s*°?\s*([EW])?$"
    )
    match = pattern.fullmatch(cleaned)
    if not match:
        raise ValueError(f"Invalid Lat/Lon DD coordinate: '{text}'")

    p_lat, lat_raw, s_lat, p_lon, lon_raw, s_lon = match.groups()
    if p_lat and s_lat:
        raise ValueError(f"Conflicting latitude hemisphere: '{text}'")
    if p_lon and s_lon:
        raise ValueError(f"Conflicting longitude hemisphere: '{text}'")

    lat = float(lat_raw)
    lon = float(lon_raw)
    lat_hemi = p_lat or s_lat
    lon_hemi = p_lon or s_lon
    if lat_hemi == "S":
        lat = -abs(lat)
    elif lat_hemi == "N":
        lat = abs(lat)
    if lon_hemi == "W":
        lon = -abs(lon)
    elif lon_hemi == "E":
        lon = abs(lon)

    if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
        raise ValueError(f"Lat/Lon out of range: {lat}, {lon}")
    return lat, lon


# ---------------------------------------------------------------------------
# 3. Lat/Lon Degrees Minutes Seconds (DMS)
# ---------------------------------------------------------------------------
def _deg_to_dms_parts(value: float) -> Tuple[int, int, float]:
    abs_val = abs(float(value))
    deg = int(math.floor(abs_val))
    rem_min = (abs_val - deg) * 60.0
    minutes = int(math.floor(rem_min))
    seconds = (rem_min - minutes) * 60.0
    if seconds >= 59.995:
        seconds = 0.0
        minutes += 1
    if minutes >= 60:
        minutes = 0
        deg += 1
    return deg, minutes, seconds


def format_dms(lat: float, lon: float) -> str:
    """Format WGS84 latitude/longitude as ``D°M'S.SS\"N/S, D°M'S.SS\"E/W``."""
    lat_hemi = "S" if float(lat) < 0 else "N"
    lon_hemi = "W" if float(lon) < 0 else "E"
    ld, lm, ls = _deg_to_dms_parts(lat)
    od, om, os_ = _deg_to_dms_parts(lon)
    return f'{ld}°{lm:02d}\'{ls:05.2f}"{lat_hemi}, {od}°{om:02d}\'{os_:05.2f}"{lon_hemi}'


_DMS_COMPONENT_RE = re.compile(
    r"([NSEW])?\s*([+-]?\d{1,3})\s*[°dD:\s]\s*"
    r"(\d{1,2})\s*[\'′mM:\s]\s*"
    r"(\d{1,2}(?:\.\d+)?)\s*[\"″sS]?\s*([NSEW])?",
    re.IGNORECASE,
)


def parse_dms(text: str) -> Tuple[float, float]:
    """Parse DMS coordinates into ``(lat, lon)``."""
    cleaned = str(text or "").strip().upper()
    if not cleaned:
        raise ValueError("Empty DMS coordinate")
    parts = [p.strip() for p in re.split(r"[,;]+", cleaned) if p.strip()]
    matches = []
    if len(parts) == 2:
        for part in parts:
            m = _DMS_COMPONENT_RE.fullmatch(part)
            if not m:
                raise ValueError(f"Invalid DMS component: '{part}'")
            matches.append(m)
    else:
        matches = list(_DMS_COMPONENT_RE.finditer(cleaned))
        if len(matches) != 2:
            raise ValueError(f"Invalid Lat/Lon DMS coordinate: '{text}'")

    def _to_dec(match: re.Match[str], is_lat: bool) -> float:
        p_h, deg_s, min_s, sec_s, s_h = match.groups()
        hemi = (p_h or s_h or "").upper()
        deg = int(deg_s)
        minutes = int(min_s)
        seconds = float(sec_s)
        if minutes >= 60 or seconds >= 60.0:
            raise ValueError(f"DMS minutes/seconds out of range: '{match.group(0)}'")
        sign = -1.0 if deg < 0 else 1.0
        val = abs(deg) + minutes / 60.0 + seconds / 3600.0
        val *= sign
        if hemi in ("S", "W"):
            val = -abs(val)
        elif hemi in ("N", "E"):
            val = abs(val)
        limit = 90.0 if is_lat else 180.0
        if abs(val) > limit:
            raise ValueError(f"DMS value out of bounds: {val}")
        return val

    # Handle E/W listed before N/S cleanly
    h0 = (matches[0].group(1) or matches[0].group(5) or "").upper()
    h1 = (matches[1].group(1) or matches[1].group(5) or "").upper()
    if h0 in ("E", "W") and h1 in ("N", "S"):
        lon = _to_dec(matches[0], is_lat=False)
        lat = _to_dec(matches[1], is_lat=True)
    else:
        lat = _to_dec(matches[0], is_lat=True)
        lon = _to_dec(matches[1], is_lat=False)
    return lat, lon


# ---------------------------------------------------------------------------
# 4. UTM (Pure Python via PyQGIS CRS transform)
# ---------------------------------------------------------------------------
_UTM_RE = re.compile(
    r"^(\d{1,2})\s*([C-HJ-NP-XNS])\s+"
    r"(\d+(?:\.\d+)?)\s*E?[\s,]+(\d+(?:\.\d+)?)\s*N?$",
    re.IGNORECASE,
)


def format_utm(zone: int, hemisphere: str, easting: float, northing: float) -> str:
    """Format UTM coordinates as ``48S 704123.45E 9313456.78N``."""
    hemi = "S" if str(hemisphere).upper().startswith("S") else "N"
    return f"{int(zone):02d}{hemi} {float(easting):.2f}E {float(northing):.2f}N"


def parse_utm(text: str) -> Tuple[int, str, float, float]:
    """Parse UTM string (supports ``N/S`` or MGRS latitude band letter)."""
    cleaned = " ".join(str(text or "").strip().upper().split())
    match = _UTM_RE.fullmatch(cleaned)
    if not match:
        raise ValueError(f"Invalid UTM coordinate: '{text}'")

    zone = int(match.group(1))
    if not (1 <= zone <= 60):
        raise ValueError(f"UTM zone out of range (1..60): {zone}")
    band_or_hemi = match.group(2).upper()
    if band_or_hemi in ("N", "S"):
        hemisphere = band_or_hemi
    else:
        hemisphere = "S" if band_or_hemi < "N" else "N"
    easting = float(match.group(3))
    northing = float(match.group(4))
    if not (0.0 <= easting <= 1_000_000.0) or not (0.0 <= northing <= 10_000_000.0):
        raise ValueError(f"UTM easting/northing out of range: {easting}, {northing}")
    return zone, hemisphere, easting, northing


def point_to_utm(
    point: QgsPointXY,
    src_crs: Optional[QgsCoordinateReferenceSystem] = None,
) -> str:
    """Convert a map point into formatted UTM string."""
    wgs = transform_point(point, src_crs or get_wgs84_crs(), get_wgs84_crs())
    zone, hemi, easting, northing = _lonlat_to_utm(wgs.x(), wgs.y())
    return format_utm(zone, hemi, easting, northing)


# ---------------------------------------------------------------------------
# 5. Plus Codes / Open Location Code (Pure Python, Apache-2.0 Spec Algorithm)
# ---------------------------------------------------------------------------
_OLC_ALPHABET: str = "23456789CFGHJMPQRVWX"
_OLC_BASE: int = 20
_OLC_SEP: str = "+"
_OLC_SEP_POS: int = 8
_OLC_GRID_COLS: int = 4
_OLC_GRID_ROWS: int = 5
_OLC_MAX_DIGITS: int = 15
_OLC_PAIR_CODE_LEN: int = 10
_OLC_RESOLUTIONS: Tuple[float, ...] = (20.0, 1.0, 0.05, 0.0025, 0.000125)
_OLC_FULL_RE = re.compile(r"^[23456789CFGHJMPQRVWX]{8}\+[23456789CFGHJMPQRVWX]{2,7}$")


def encode_plus_code(lat: float, lon: float, code_length: int = 11) -> str:
    """Encode WGS84 ``(lat, lon)`` into a full Open Location Code (Plus Code)."""
    length = max(10, min(_OLC_MAX_DIGITS, int(code_length)))
    lat_val = max(-90.0, min(90.0, float(lat)))
    lon_val = float(lon)
    while lon_val < -180.0:
        lon_val += 360.0
    while lon_val >= 180.0:
        lon_val -= 360.0

    # Adjust latitude exactly at the North Pole so it fits in the top cell
    if lat_val == 90.0:
        lat_val -= 0.000001

    # Convert to positive integer units to eliminate floating-point rounding drift
    lat_int = int(round((lat_val + 90.0) * 2.5e7))  # 8000 * 5^5 * ...
    # Use exact Open Location Code precision constants:
    # PAIR_PRECISION = 8000 (1/8000 deg = 0.000125)
    # FINAL_LAT_PRECISION = 8000 * 5^5 = 25,000,000
    # FINAL_LNG_PRECISION = 8000 * 4^5 = 8,192,000
    lat_int = int(math.floor((lat_val + 90.0) * 25_000_000.0 + 1e-6))
    lng_int = int(math.floor((lon_val + 180.0) * 8_192_000.0 + 1e-6))
    lat_int = max(0, min(180 * 25_000_000 - 1, lat_int))
    lng_int = max(0, min(360 * 8_192_000 - 1, lng_int))

    # Extract 5 grid digits (length 11..15)
    code_chars = [""] * length
    lat_grid = lat_int
    lng_grid = lng_int
    # Strip down to pair precision after saving grid digits
    grid_digits = [0] * 5
    for i in range(4, -1, -1):
        lat_d = lat_grid % _OLC_GRID_ROWS
        lng_d = lng_grid % _OLC_GRID_COLS
        grid_digits[i] = lat_d * _OLC_GRID_COLS + lng_d
        lat_grid //= _OLC_GRID_ROWS
        lng_grid //= _OLC_GRID_COLS

    # Now lat_grid, lng_grid are in units of 1/8000 degree
    pair_chars = [""] * _OLC_PAIR_CODE_LEN
    lat_rem = lat_grid
    lng_rem = lng_grid
    for i in range(4, -1, -1):
        pair_chars[i * 2 + 1] = _OLC_ALPHABET[lng_rem % _OLC_BASE]
        pair_chars[i * 2] = _OLC_ALPHABET[lat_rem % _OLC_BASE]
        lat_rem //= _OLC_BASE
        lng_rem //= _OLC_BASE

    out_chars = pair_chars[: _OLC_PAIR_CODE_LEN]
    if length > _OLC_PAIR_CODE_LEN:
        for i in range(length - _OLC_PAIR_CODE_LEN):
            out_chars.append(_OLC_ALPHABET[grid_digits[i]])

    return "".join(out_chars[:_OLC_SEP_POS]) + _OLC_SEP + "".join(out_chars[_OLC_SEP_POS:])


def decode_plus_code(code: str) -> Tuple[float, float]:
    """Decode a full Open Location Code (Plus Code) into center ``(lat, lon)``."""
    cleaned = str(code or "").strip().upper().split()[0]
    if not _OLC_FULL_RE.fullmatch(cleaned):
        raise ValueError(f"Invalid full Plus Code: '{code}'")

    stripped = cleaned.replace(_OLC_SEP, "")
    lat_val = 0.0
    lon_val = 0.0
    lat_res = _OLC_RESOLUTIONS[0]
    lon_res = _OLC_RESOLUTIONS[0]

    for i in range(0, min(len(stripped), _OLC_PAIR_CODE_LEN), 2):
        res = _OLC_RESOLUTIONS[i // 2]
        lat_digit = _OLC_ALPHABET.index(stripped[i])
        lon_digit = _OLC_ALPHABET.index(stripped[i + 1])
        lat_val += lat_digit * res
        lon_val += lon_digit * res
        lat_res = res
        lon_res = res

    for ch in stripped[_OLC_PAIR_CODE_LEN:]:
        lat_res /= _OLC_GRID_ROWS
        lon_res /= _OLC_GRID_COLS
        idx = _OLC_ALPHABET.index(ch)
        row = idx // _OLC_GRID_COLS
        col = idx % _OLC_GRID_COLS
        lat_val += row * lat_res
        lon_val += col * lon_res

    center_lat = (lat_val + lat_res * 0.5) - 90.0
    center_lon = (lon_val + lon_res * 0.5) - 180.0
    return center_lat, center_lon


def point_to_plus_code(
    point: QgsPointXY,
    src_crs: Optional[QgsCoordinateReferenceSystem] = None,
    code_length: int = 11,
) -> str:
    """Convert a map point into a full Plus Code."""
    wgs = transform_point(point, src_crs or get_wgs84_crs(), get_wgs84_crs())
    return encode_plus_code(wgs.y(), wgs.x(), code_length=code_length)


# ---------------------------------------------------------------------------
# Unified Format / Smart Auto-Detect Parser API
# ---------------------------------------------------------------------------
def format_point(
    point: QgsPointXY,
    src_crs: Optional[QgsCoordinateReferenceSystem],
    fmt: CoordinateFormat | str,
    dd_precision: int = 6,
) -> str:
    """Format ``point`` in ``src_crs`` into the requested ``CoordinateFormat``."""
    resolved = fmt if isinstance(fmt, CoordinateFormat) else CoordinateFormat.from_label(fmt)
    crs = src_crs if (src_crs is not None and src_crs.isValid()) else get_wgs84_crs()
    if resolved == CoordinateFormat.MGRS:
        return point_to_mgrs(point, crs)
    if resolved == CoordinateFormat.UTM:
        return point_to_utm(point, crs)
    wgs = transform_point(point, crs, get_wgs84_crs())
    if resolved == CoordinateFormat.DD:
        return format_dd(wgs.y(), wgs.x(), precision=dd_precision)
    if resolved == CoordinateFormat.DMS:
        return format_dms(wgs.y(), wgs.x())
    if resolved == CoordinateFormat.PLUS_CODE:
        return encode_plus_code(wgs.y(), wgs.x(), code_length=11)
    return point_to_mgrs(point, crs)


def _try_parse_single(
    text: str,
    fmt: CoordinateFormat,
    dest_crs: QgsCoordinateReferenceSystem,
) -> QgsPointXY:
    wgs84 = get_wgs84_crs()
    if fmt == CoordinateFormat.PLUS_CODE:
        lat, lon = decode_plus_code(text)
        return transform_point(QgsPointXY(lon, lat), wgs84, dest_crs)
    if fmt == CoordinateFormat.MGRS:
        zone, hemi, easting, northing = mgrs_to_utm(text)
        utm_crs = get_utm_crs((32700 + zone) if hemi == "S" else (32600 + zone))
        return transform_point(QgsPointXY(easting, northing), utm_crs, dest_crs)
    if fmt == CoordinateFormat.UTM:
        zone, hemi, easting, northing = parse_utm(text)
        utm_crs = get_utm_crs((32700 + zone) if hemi == "S" else (32600 + zone))
        return transform_point(QgsPointXY(easting, northing), utm_crs, dest_crs)
    if fmt == CoordinateFormat.DMS:
        lat, lon = parse_dms(text)
        return transform_point(QgsPointXY(lon, lat), wgs84, dest_crs)
    if fmt == CoordinateFormat.DD:
        lat, lon = parse_dd(text)
        return transform_point(QgsPointXY(lon, lat), wgs84, dest_crs)
    raise ValueError(f"Unsupported coordinate format: {fmt}")


def parse_coordinate_to_point(
    text: str,
    preferred_format: CoordinateFormat | str = CoordinateFormat.MGRS,
    dest_crs: Optional[QgsCoordinateReferenceSystem] = None,
) -> Tuple[QgsPointXY, CoordinateFormat]:
    """Parse any supported coordinate string with automatic format detection.

    Tries ``preferred_format`` first, then gracefully tries every other format
    so pasting DD/DMS/UTM/MGRS/Plus Codes into the Go-To box always succeeds.
    """
    raw = str(text or "").strip()
    if not raw:
        raise ValueError("Please enter a coordinate.")
    target_crs = dest_crs if (dest_crs is not None and dest_crs.isValid()) else get_wgs84_crs()
    pref = (
        preferred_format
        if isinstance(preferred_format, CoordinateFormat)
        else CoordinateFormat.from_label(preferred_format)
    )

    order = [pref] + [f for f in CoordinateFormat if f != pref]
    # Fast-path unambiguous markers first (keep preferred at front if matching)
    if "+" in raw and pref != CoordinateFormat.PLUS_CODE:
        order = [CoordinateFormat.PLUS_CODE] + [f for f in order if f != CoordinateFormat.PLUS_CODE]

    for fmt in order:
        try:
            pt = _try_parse_single(raw, fmt, target_crs)
            return pt, fmt
        except ValueError:
            continue

    raise ValueError(
        f"Unrecognized coordinate '{raw}'. Supported: MGRS, Lat/Lon DD, Lat/Lon DMS, UTM, Plus Codes."
    )
