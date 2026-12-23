#!/usr/bin/env python3
"""Plan and validate county-sized LandNav sheets of any extent.

Pure-Python UTM math + GeoJSON boundary inspection, designed to sit beside the
Blood pipeline.  The planner chooses frame edges on the half-kilometre grid so
1 km UTM grid lines never coincide with the neatline, guarantees every input
county vertex is inside the frame by at least ``margin_km``, and computes the
safe export DPI for RustGIS's 8192-pixel map-frame render limit.  Counties too
large for one 1:100,000 sheet get a 1:50,000 portrait full-sheet atlas plan.

The ``county`` sheet_profile is a Blood extension; the canonical Python/Rust
``landnav-maps`` tools currently accept only ``detail`` and ``full``.

Examples:
  python3 tools/county-map/plan_county.py plan \
      --boundary boundaries/<county>.geojson \
      --name "<County Name>" --scale 100000 --margin-km 0.5
  python3 tools/county-map/plan_county.py validate \
      --config areas/<slug>.json --root . \
      --boundary boundaries/<county>.geojson \
      --kit /path/to/landnav-kit \
      --png maps/<slug>_full.png --dpi 250
"""
from __future__ import annotations

import argparse
import datetime
import json
import math
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

A = 6378137.0
F = 1.0 / 298.257223563
E2 = F * (2.0 - F)
EP2 = E2 / (1.0 - E2)
K0 = 0.9996
RUSTGIS_FRAME_MAX_PX = 8192
BASE_PAGE_W = 400.0
COLLAR_TOP = 25.0
COLLAR_BOTTOM = 55.0
ATLAS_SHEET_KM = (22.0, 28.0)  # full profile 440 x 560 mm at 1:50,000


# ------------------------------------------------------------------ geodesy
def utm_zone_for(lon: float, lat: float) -> tuple[int, bool]:
    zone = int(math.floor((lon + 180.0) / 6.0)) + 1
    zone = max(1, min(60, zone))
    return zone, lat >= 0.0


def _zone_lon0(zone: int) -> float:
    return math.radians((zone - 1) * 6 - 180 + 3)


def utm_forward(lat: float, lon: float, zone: int, north: bool = True) -> tuple[float, float]:
    """WGS 84 geodetic -> UTM easting/northing (metres)."""
    phi = math.radians(lat)
    lam = math.radians(lon)
    lam0 = _zone_lon0(zone)
    sinp, cosp, tanp = math.sin(phi), math.cos(phi), math.tan(phi)
    n = A / math.sqrt(1.0 - E2 * sinp * sinp)
    t = tanp * tanp
    c = EP2 * cosp * cosp
    a = cosp * (lam - lam0)
    m = A * (
        (1.0 - E2 / 4.0 - 3.0 * E2 ** 2 / 64.0 - 5.0 * E2 ** 3 / 256.0) * phi
        - (3.0 * E2 / 8.0 + 3.0 * E2 ** 2 / 32.0 + 45.0 * E2 ** 3 / 1024.0) * math.sin(2 * phi)
        + (15.0 * E2 ** 2 / 256.0 + 45.0 * E2 ** 3 / 1024.0) * math.sin(4 * phi)
        - (35.0 * E2 ** 3 / 3072.0) * math.sin(6 * phi)
    )
    easting = K0 * n * (
        a
        + (1.0 - t + c) * a ** 3 / 6.0
        + (5.0 - 18.0 * t + t * t + 72.0 * c - 58.0 * EP2) * a ** 5 / 120.0
    ) + 500000.0
    northing = K0 * (
        m
        + n * tanp * (
            a * a / 2.0
            + (5.0 - t + 9.0 * c + 4.0 * c * c) * a ** 4 / 24.0
            + (61.0 - 58.0 * t + t * t + 600.0 * c - 330.0 * EP2) * a ** 6 / 720.0
        )
    )
    if not north:
        northing += 10000000.0
    return easting, northing


def utm_inverse(easting: float, northing: float, zone: int, north: bool = True) -> tuple[float, float]:
    """UTM easting/northing (metres) -> WGS 84 (lon, lat) degrees."""
    x = easting - 500000.0
    y = northing - (0.0 if north else 10000000.0)
    m = y / K0
    mu = m / (A * (1.0 - E2 / 4.0 - 3.0 * E2 ** 2 / 64.0 - 5.0 * E2 ** 3 / 256.0))
    e1 = (1.0 - math.sqrt(1.0 - E2)) / (1.0 + math.sqrt(1.0 - E2))
    phi1 = (
        mu
        + (3.0 * e1 / 2.0 - 27.0 * e1 ** 3 / 32.0) * math.sin(2 * mu)
        + (21.0 * e1 ** 2 / 16.0 - 55.0 * e1 ** 4 / 32.0) * math.sin(4 * mu)
        + (151.0 * e1 ** 3 / 96.0) * math.sin(6 * mu)
        + (1097.0 * e1 ** 4 / 512.0) * math.sin(8 * mu)
    )
    sp, cp, tp = math.sin(phi1), math.cos(phi1), math.tan(phi1)
    c1 = EP2 * cp * cp
    t1 = tp * tp
    n1 = A / math.sqrt(1.0 - E2 * sp * sp)
    r1 = A * (1.0 - E2) / (1.0 - E2 * sp * sp) ** 1.5
    d = x / (n1 * K0)
    lat = phi1 - (n1 * tp / r1) * (
        d * d / 2.0
        - (5.0 + 3.0 * t1 + 10.0 * c1 - 4.0 * c1 * c1 - 9.0 * EP2) * d ** 4 / 24.0
        + (61.0 + 90.0 * t1 + 298.0 * c1 + 45.0 * t1 * t1 - 252.0 * EP2 - 3.0 * c1 * c1) * d ** 6 / 720.0
    )
    lon = _zone_lon0(zone) + (
        d
        - (1.0 + 2.0 * t1 + c1) * d ** 3 / 6.0
        + (5.0 - 2.0 * c1 + 28.0 * t1 - 3.0 * c1 * c1 + 8.0 * EP2 + 24.0 * t1 * t1) * d ** 5 / 120.0
    ) / cp
    return math.degrees(lon), math.degrees(lat)


def _dms_angle(value: float, positive: str, negative: str) -> str:
    hemi = positive if value >= 0 else negative
    v = abs(value)
    deg = int(v)
    minutes_total = (v - deg) * 60.0
    minutes = int(minutes_total)
    seconds = round((minutes_total - minutes) * 60.0, 1)
    if seconds >= 60.0:
        seconds = 0.0
        minutes += 1
    if minutes >= 60:
        minutes = 0
        deg += 1
    return f'{deg}°{minutes:02d}′{seconds:04.1f}″{hemi}'


def corner_label(lat: float, lon: float) -> str:
    return f'{_dms_angle(lat, "N", "S")}  {_dms_angle(lon, "E", "W")}'


_DMS_RE = re.compile(
    r'\s*(\d+)°\s*(\d+)′\s*([0-9]+(?:\.[0-9]+)?)″\s*([NSEW])\s*'
)


def parse_dms(text: str) -> tuple[float, float] | None:
    """Parse a two-part corner label into (lat, lon), or None."""
    parts = _DMS_RE.findall(text)
    if len(parts) != 2:
        return None
    out = []
    for deg, minute, sec, hemi in parts:
        val = int(deg) + int(minute) / 60.0 + float(sec) / 3600.0
        if hemi in ('S', 'W'):
            val = -val
        out.append((val, hemi))
    lat = next((v for v, h in out if h in 'NS'), None)
    lon = next((v for v, h in out if h in 'EW'), None)
    if lat is None or lon is None:
        return None
    return lat, lon


# ------------------------------------------------------------------ geometry
def _half_km_floor(km_value: float) -> float:
    return math.floor(km_value - 0.5) + 0.5


def _half_km_aligned(km_value: float) -> bool:
    return abs((km_value - math.floor(km_value)) - 0.5) < 1e-6


def collect_coords(geom: dict) -> list[tuple[float, float]]:
    t = geom.get('type')
    c = geom.get('coordinates')
    pts: list[tuple[float, float]] = []
    if t == 'Polygon':
        for ring in c:
            pts.extend((float(p[0]), float(p[1])) for p in ring)
    elif t == 'MultiPolygon':
        for poly in c:
            for ring in poly:
                pts.extend((float(p[0]), float(p[1])) for p in ring)
    elif t == 'LineString':
        pts.extend((float(p[0]), float(p[1])) for p in c)
    elif t == 'MultiLineString':
        for line in c:
            pts.extend((float(p[0]), float(p[1])) for p in line)
    elif t == 'Point':
        pts.append((float(c[0]), float(c[1])))
    elif t == 'MultiPoint':
        pts.extend((float(p[0]), float(p[1])) for p in c)
    else:
        raise ValueError(f'unsupported GeoJSON geometry type: {t}')
    return pts


def load_boundary(path: str | Path) -> list[tuple[float, float]]:
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    pts: list[tuple[float, float]] = []
    if isinstance(data, list):
        pts.extend((float(p[0]), float(p[1])) for p in data)
    elif data.get('type') == 'FeatureCollection':
        for f in data.get('features', []):
            pts.extend(collect_coords(f['geometry']))
    elif data.get('type') == 'Feature':
        pts.extend(collect_coords(data['geometry']))
    else:
        pts.extend(collect_coords(data))
    if not pts:
        raise ValueError('boundary has no coordinates')
    return pts


def _frame_geography(e0: float, n0: float, e1: float, n1: float, zone: int, north: bool) -> tuple[float, float, float, float]:
    """Geographic bbox of a UTM frame rectangle (sample edges for curvature)."""
    pts: list[tuple[float, float]] = []
    steps = 20
    for i in range(steps + 1):
        t = i / steps
        e = e0 + (e1 - e0) * t
        n = n0 + (n1 - n0) * t
        pts.append(utm_inverse(e, n0, zone, north))
        pts.append(utm_inverse(e, n1, zone, north))
        pts.append(utm_inverse(e0, n, zone, north))
        pts.append(utm_inverse(e1, n, zone, north))
    lons = [p[0] for p in pts]
    lats = [p[1] for p in pts]
    return min(lons), min(lats), max(lons), max(lats)


def _prep_bbox(frame_geo: tuple[float, float, float, float], margin_deg: float = 0.005) -> tuple[float, float, float, float]:
    w, s, e, n = frame_geo
    # Expand by a small geographic margin, but snap to a 1-degree DEM tile seam
    # instead of crossing it when the frame is already inside the margin.
    w2 = w - margin_deg
    k = math.floor(w)
    if w2 < k <= w:
        w2 = float(k)
    e2 = e + margin_deg
    k = math.ceil(e)
    if e <= k < e2:
        e2 = float(k)
    s2 = s - margin_deg
    k = math.floor(s)
    if s2 < k <= s:
        s2 = float(k)
    n2 = n + margin_deg
    k = math.ceil(n)
    if n <= k < n2:
        n2 = float(k)
    return (round(w2, 6), round(s2, 6), round(e2, 6), round(n2, 6))


def plan_single(coords: list[tuple[float, float]], *, name: str, zone: int, north: bool,
                scale: float, margin_km: float) -> dict:
    xy = [utm_forward(lat, lon, zone, north) for lon, lat in coords]
    min_e = min(x for x, _ in xy) / 1000.0
    max_e = max(x for x, _ in xy) / 1000.0
    min_n = min(y for _, y in xy) / 1000.0
    max_n = max(y for _, y in xy) / 1000.0
    west = _half_km_floor(min_e - margin_km)
    south = _half_km_floor(min_n - margin_km)
    width = int(math.ceil(max_e + margin_km - west))
    height = int(math.ceil(max_n + margin_km - south))
    east = west + width
    north_edge = south + height
    center_e_km = (west + east) / 2.0
    center_n_km = (south + north_edge) / 2.0
    center_e_m = center_e_km * 1000.0
    center_n_m = center_n_km * 1000.0
    center_lon, center_lat = utm_inverse(center_e_m, center_n_m, zone, north)
    corners = {}
    for label, e, nn in (
        ('NW', west, north_edge),
        ('NE', east, north_edge),
        ('SW', west, south),
        ('SE', east, south),
    ):
        lon, lat = utm_inverse(e * 1000.0, nn * 1000.0, zone, north)
        corners[label] = {'e': e * 1000.0, 'n': nn * 1000.0, 'lon': lon, 'lat': lat,
                          'label': corner_label(lat, lon)}
    frame_w_mm = width * 1e6 / scale
    frame_h_mm = height * 1e6 / scale
    page_w_mm = max(BASE_PAGE_W, frame_w_mm + 40.0)
    frame_x_mm = (page_w_mm - frame_w_mm) / 2.0
    page_h_mm = COLLAR_TOP + frame_h_mm + COLLAR_BOTTOM
    max_safe_dpi = int(min(
        RUSTGIS_FRAME_MAX_PX * 25.4 / frame_w_mm,
        RUSTGIS_FRAME_MAX_PX * 25.4 / frame_h_mm,
    ))
    recommended_dpi = max((d for d in (300, 250, 200, 150, 120, 100) if d <= max_safe_dpi), default=0)
    frame_geo = _frame_geography(west * 1000.0, south * 1000.0, east * 1000.0, north_edge * 1000.0, zone, north)
    margins_m = {
        'west': (min_e - west) * 1000.0,
        'east': (east - max_e) * 1000.0,
        'south': (min_n - south) * 1000.0,
        'north': (north_edge - max_n) * 1000.0,
    }
    return {
        'name': name,
        'zone': zone,
        'north': north,
        'epsg': (32600 if north else 32700) + zone,
        'scale': scale,
        'margin_km': margin_km,
        'county_projected_km': {'west': min_e, 'east': max_e, 'south': min_n, 'north': max_n},
        'frame': {
            'west': west, 'east': east, 'south': south, 'north': north_edge,
            'width_km': width, 'height_km': height,
            'center_e': center_e_m, 'center_n': center_n_m,
            'width_mm': frame_w_mm, 'height_mm': frame_h_mm,
        },
        'page': {
            'width_mm': page_w_mm, 'height_mm': page_h_mm,
            'frame_x_mm': frame_x_mm, 'frame_y_mm': COLLAR_TOP,
        },
        'center': {'lon': center_lon, 'lat': center_lat},
        'corners': corners,
        'margins_m': margins_m,
        'prep_bbox': _prep_bbox(frame_geo),
        'frame_geo': frame_geo,
        'rustgis_frame_limit_px': RUSTGIS_FRAME_MAX_PX,
        'max_safe_dpi': max_safe_dpi,
        'recommended_dpi': recommended_dpi,
    }


def plan_atlas(coords: list[tuple[float, float]], *, name: str, zone: int, north: bool,
               margin_km: float, scale: float = 50000.0) -> dict:
    xy = [utm_forward(lat, lon, zone, north) for lon, lat in coords]
    min_e = min(x for x, _ in xy) / 1000.0
    max_e = max(x for x, _ in xy) / 1000.0
    min_n = min(y for _, y in xy) / 1000.0
    max_n = max(y for _, y in xy) / 1000.0
    sheet_w, sheet_h = ATLAS_SHEET_KM
    west = _half_km_floor(min_e - margin_km)
    south = _half_km_floor(min_n - margin_km)
    cols = int(math.ceil((max_e + margin_km - west) / sheet_w))
    rows = int(math.ceil((max_n + margin_km - south) / sheet_h))
    sheets = []
    for row in range(rows):
        for col in range(cols):
            x0 = west + col * sheet_w
            y0 = south + row * sheet_h
            e_m = (x0 + sheet_w / 2.0) * 1000.0
            n_m = (y0 + sheet_h / 2.0) * 1000.0
            lon, lat = utm_inverse(e_m, n_m, zone, north)
            sheets.append({
                'sheet': len(sheets) + 1,
                'row': row + 1,
                'col': col + 1,
                'west_km': x0,
                'east_km': x0 + sheet_w,
                'south_km': y0,
                'north_km': y0 + sheet_h,
                'center_e': e_m,
                'center_n': n_m,
                'center_lon': lon,
                'center_lat': lat,
            })
    return {
        'mode': 'atlas',
        'name': name,
        'zone': zone,
        'north': north,
        'epsg': (32600 if north else 32700) + zone,
        'scale': scale,
        'sheet_km': {'width': sheet_w, 'height': sheet_h},
        'page_mm': {'width': 480.0, 'height': 640.0},
        'frame_mm': {'width': 440.0, 'height': 560.0},
        'margin_km': margin_km,
        'cols': cols,
        'rows': rows,
        'sheet_count': len(sheets),
        'county_projected_km': {'west': min_e, 'east': max_e, 'south': min_n, 'north': max_n},
        'grid_bounds_km': {
            'west': west, 'east': west + cols * sheet_w,
            'south': south, 'north': south + rows * sheet_h,
        },
        'sheets': sheets,
        'max_safe_dpi': 300,
        'recommended_dpi': 300,
    }


def plan_county(coords: list[tuple[float, float]], *, name: str, scale: float = 100000.0,
                margin_km: float = 0.5, mode: str = 'auto', zone: int | None = None,
                north: bool | None = None) -> dict:
    if zone is None or north is None:
        lons = [p[0] for p in coords]
        lats = [p[1] for p in coords]
        z, nr = utm_zone_for(sum(lons) / len(lons), sum(lats) / len(lats))
        zone = z if zone is None else zone
        north = nr if north is None else north
    single = plan_single(coords, name=name, zone=zone, north=north, scale=scale, margin_km=margin_km)
    single_ok = (
        single['recommended_dpi'] >= 150
        and single['page']['width_mm'] <= 1200.0
        and single['page']['height_mm'] <= 1000.0
    )
    if mode == 'single' or (mode == 'auto' and single_ok):
        single['mode'] = 'single'
        return single
    if mode == 'atlas' or (mode == 'auto' and not single_ok):
        atlas = plan_atlas(coords, name=name, zone=zone, north=north, margin_km=margin_km)
        atlas['single_attempt'] = {
            'page_mm': single['page'],
            'recommended_dpi': single['recommended_dpi'],
            'max_safe_dpi': single['max_safe_dpi'],
        }
        return atlas
    raise ValueError(f'unknown mode {mode!r}')


# ------------------------------------------------------------------ validation
def _run(cmd: list[str], cwd: str | None = None) -> tuple[int, str, str]:
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=120)
    return p.returncode, p.stdout, p.stderr


def _data_dir_for(cfg: dict, root: Path) -> Path:
    return root / 'data' / (cfg.get('data_area') or cfg.get('slug', ''))


def validate_config(config_path: str | Path, root: str | Path, boundary_path: str | Path,
                    *, kit: str | None = None, margin_min_km: float = 0.2,
                    png: str | None = None, dpi: float | None = None) -> dict:
    root = Path(root)
    cfg = json.loads(Path(config_path).read_text(encoding='utf-8'))
    cfg['slug'] = cfg.get('slug') or Path(config_path).stem
    checks: list[dict] = []

    def check(label: str, ok: bool, detail: str = '') -> None:
        checks.append({'label': label, 'ok': bool(ok), 'detail': detail})

    coords = load_boundary(boundary_path)
    lons = [p[0] for p in coords]
    lats = [p[1] for p in coords]
    zone = cfg.get('zone')
    north = cfg['center']['lat'] >= 0
    zone_expected, north_expected = utm_zone_for(sum(lons) / len(lons), sum(lats) / len(lats))
    check('zone matches county centre', zone == zone_expected and north == north_expected,
          f'config zone {zone}, expected {zone_expected}')
    crs_expected = f'EPSG:{(32600 if north else 32700) + int(zone)}' if zone else '?'
    check('CRS matches zone/hemisphere', cfg.get('crs') == crs_expected, f'{cfg.get("crs")} vs {crs_expected}')

    profile = cfg.get('sheet_profile')
    check('county sheet_profile', profile == 'county', str(profile))
    fsk = cfg.get('frame_size_km')
    frame_ok = (isinstance(fsk, list) and len(fsk) == 2
                and all(isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 for v in fsk))
    check('frame_size_km present/positive', frame_ok, str(fsk))
    if not frame_ok:
        return {'ok': False, 'checks': checks}
    fw_km, fh_km = float(fsk[0]), float(fsk[1])
    scale = float(cfg['scale'])
    ce, cn, clon, clat = (float(cfg['center'][k]) for k in ('e', 'n', 'lon', 'lat'))
    west, east = (ce / 1000.0 - fw_km / 2.0), (ce / 1000.0 + fw_km / 2.0)
    south, north_edge = (cn / 1000.0 - fh_km / 2.0), (cn / 1000.0 + fh_km / 2.0)
    check('frame edges on half-km grid',
          all(_half_km_aligned(v) for v in (west, east, south, north_edge)),
          f'{west}, {east}, {south}, {north_edge}')
    check('frame dimensions even km', float(fw_km).is_integer() and float(fh_km).is_integer(),
          f'{fw_km} x {fh_km}')
    inv_lon, inv_lat = utm_inverse(ce, cn, int(zone), north)
    check('center matches UTM inverse', abs(inv_lon - clon) <= 1e-5 and abs(inv_lat - clat) <= 1e-5,
          f'config {clon:.6f},{clat:.6f} vs inverse {inv_lon:.6f},{inv_lat:.6f}')

    xy = [utm_forward(lat, lon, int(zone), north) for lon, lat in coords]
    min_e, max_e = min(x for x, _ in xy), max(x for x, _ in xy)
    min_n, max_n = min(y for _, y in xy), max(y for _, y in xy)
    margins = {
        'west': (min_e - west * 1000.0) / 1000.0,
        'east': (east * 1000.0 - max_e) / 1000.0,
        'south': (min_n - south * 1000.0) / 1000.0,
        'north': (north_edge * 1000.0 - max_n) / 1000.0,
    }
    min_margin = min(margins.values())
    check('county fully inside frame with margin',
          min_margin >= margin_min_km - 1e-6,
          f'min {min_margin:.3f} km (required {margin_min_km} km); margins {margins}')

    corners = [('NW', west, north_edge), ('NE', east, north_edge), ('SW', west, south), ('SE', east, south)]
    labels = cfg.get('corner_labels') or []
    label_ok = len(labels) == 4
    max_dev = 0.0
    for (name, e, nn), text in zip(corners, labels):
        exp_lon, exp_lat = utm_inverse(e * 1000.0, nn * 1000.0, int(zone), north)
        parsed = parse_dms(text)
        if parsed is None:
            label_ok = False
            continue
        glat, glon = parsed
        dev = max(abs(glat - exp_lat) * 3600.0, abs(glon - exp_lon) * 3600.0)
        max_dev = max(max_dev, dev)
        label_ok &= dev <= 0.06
    check('corner DMS labels match frame corners', label_ok, f'max deviation {max_dev:.2f}″')

    frame_geo = _frame_geography(west * 1000.0, south * 1000.0, east * 1000.0, north_edge * 1000.0, int(zone), north)
    bbox = (cfg.get('prep') or {}).get('bbox')
    bbox_ok = (
        isinstance(bbox, list) and len(bbox) == 4
        and bbox[0] <= frame_geo[0] and bbox[1] <= frame_geo[1]
        and bbox[2] >= frame_geo[2] and bbox[3] >= frame_geo[3]
    )
    check('prep.bbox covers full frame', bbox_ok,
          f'prep {bbox} vs frame {tuple(round(v, 6) for v in frame_geo)}')

    frame_w_mm = fw_km * 1e6 / scale
    frame_h_mm = fh_km * 1e6 / scale
    page_w_mm = max(BASE_PAGE_W, frame_w_mm + 40.0)
    page_h_mm = COLLAR_TOP + frame_h_mm + COLLAR_BOTTOM
    page_h_mm = page_h_mm
    max_safe_dpi = int(min(RUSTGIS_FRAME_MAX_PX * 25.4 / frame_w_mm,
                           RUSTGIS_FRAME_MAX_PX * 25.4 / frame_h_mm))
    check('frame fits RustGIS 8192 px limit at ≥150 DPI', max_safe_dpi >= 150,
          f'max safe DPI {max_safe_dpi} for {frame_w_mm:.1f} x {frame_h_mm:.1f} mm frame')
    if dpi:
        check('requested DPI within RustGIS frame limit', dpi <= max_safe_dpi,
              f'{dpi} <= {max_safe_dpi}')

    data_dir = _data_dir_for(cfg, root)
    missing_layers = []
    empty_layers = []
    for layer_name, filename in cfg.get('layers') or []:
        path = data_dir / filename
        if not path.is_file() or path.stat().st_size == 0:
            missing_layers.append(filename)
            continue
        if filename.endswith('.geojson'):
            try:
                if not json.loads(path.read_text(encoding='utf-8')).get('features'):
                    empty_layers.append(filename)
            except Exception:
                empty_layers.append(filename)
    check('configured data layers exist/non-empty', not missing_layers and not empty_layers,
          f'missing {missing_layers} empty {empty_layers}')

    if kit:
        kit_path = Path(kit)
        if kit_path.is_file():
            rc, out, err = _run([str(kit_path), 'geo', 'audit', cfg['slug'], '--root', str(root)])
            check('Blood geo audit', rc == 0, (out or err).strip().splitlines()[-1] if (out or err).strip() else '')
            rc, out, err = _run([str(kit_path), 'verify', cfg['slug'], '--root', str(root)])
            verify_text = (out or err).strip()
            verify_last = verify_text.splitlines()[-1] if verify_text else ''
            if rc == 0:
                check('Blood verify', True, verify_last)
            else:
                relief = cfg.get('relief') or {}
                transparency = relief.get('transparency', 100)
                fail_lines = [line.strip() for line in verify_text.splitlines() if line.strip().startswith('FAIL')]
                hillshade_on = isinstance(transparency, (int, float)) and not isinstance(transparency, bool) and transparency < 100
                if hillshade_on and fail_lines == ['FAIL  hillshade off']:
                    check('Blood verify', True,
                          f'{verify_last}; hillshade off expected with relief.transparency={transparency}')
                else:
                    check('Blood verify', False, verify_last)
            rc, out, err = _run([str(kit_path), 'geo', 'mgrs', f'{clat:.9f}', f'{clon:.9f}'])
            if rc == 0:
                try:
                    mgrs = json.loads(out)['mgrs']
                    got = f'{mgrs[:3]} {mgrs[3:5]}'
                    check('MGRS square matches centre', got == cfg.get('mgrs_square'),
                          f'{cfg.get("mgrs_square")} vs {got}')
                except Exception as exc:
                    check('MGRS square matches centre', False, str(exc))
            rc, out, err = _run([str(kit_path), 'geo', 'convergence', str(zone), 'N' if north else 'S', f'{ce:.1f}', f'{cn:.1f}'])
            if rc == 0:
                try:
                    conv = json.loads(out)['deg']
                    decl = cfg.get('declination') or {}
                    check('convergence matches centre',
                          abs(conv - float(decl.get('conv', 1e9))) <= 0.001,
                          f'config {decl.get("conv")} vs computed {conv:.6f}')
                    exp_gm = round(float(decl.get('decl', 0.0)) - conv, 1)
                    check('G-M angle matches declination − convergence',
                          abs(exp_gm - float(decl.get('gm', 1e9))) <= 0.051,
                          f'config {decl.get("gm")} vs expected {exp_gm}')
                except Exception as exc:
                    check('convergence/G-M checks', False, str(exc))
        else:
            check('Blood kit executable', False, str(kit_path))

    if png:
        if not dpi:
            check('PNG validation requires --dpi', False, 'pass --dpi with --png')
        else:
            try:
                from PIL import Image  # type: ignore
            except ImportError:
                check('PNG validation requires Pillow', False, 'install Pillow to validate the rendered PNG')
            else:
                try:
                    im = Image.open(png).convert('RGB')
                    exp_w = round(page_w_mm / 25.4 * dpi)
                    exp_h = round(page_h_mm / 25.4 * dpi)
                    check('PNG dimensions match page mm/dpi',
                          abs(im.width - exp_w) <= 1 and abs(im.height - exp_h) <= 1,
                          f'got {im.width}x{im.height}, expected {exp_w}x{exp_h}')
                    x0 = round((page_w_mm - frame_w_mm) / 2.0 / 25.4 * dpi)
                    x1 = round((page_w_mm - (page_w_mm - frame_w_mm) / 2.0) / 25.4 * dpi)
                    y0 = round(COLLAR_TOP / 25.4 * dpi)
                    y1 = round((COLLAR_TOP + frame_h_mm) / 25.4 * dpi)
                    pix = im.load()
                    # sample a grid of pixels inside frame; detect completely blank rows/cols
                    blank_cols = 0
                    blank_rows = 0
                    step_x = max(1, (x1 - x0) // 400)
                    step_y = max(1, (y1 - y0) // 250)
                    from collections import Counter
                    samples = Counter()
                    for yy in range(y0 + 5, y1 - 5, max(1, step_y * 10)):
                        for xx in range(x0 + 5, x1 - 5, max(1, step_x * 10)):
                            samples[pix[xx, yy]] += 1
                    bg = samples.most_common(1)[0][0] if samples else (255, 255, 255)
                    for xx in range(x0 + 2, x1 - 2, step_x):
                        nonbg = False
                        for yy in range(y0 + 2, y1 - 2, step_y):
                            r, g, b = pix[xx, yy]
                            if abs(r - bg[0]) + abs(g - bg[1]) + abs(b - bg[2]) > 20:
                                nonbg = True
                                break
                        if not nonbg:
                            blank_cols += 1
                    for yy in range(y0 + 2, y1 - 2, step_y):
                        nonbg = False
                        for xx in range(x0 + 2, x1 - 2, step_x):
                            r, g, b = pix[xx, yy]
                            if abs(r - bg[0]) + abs(g - bg[1]) + abs(b - bg[2]) > 20:
                                nonbg = True
                                break
                        if not nonbg:
                            blank_rows += 1
                    check('rendered frame has no blank columns/rows',
                          blank_cols == 0 and blank_rows == 0,
                          f'blank_cols={blank_cols}, blank_rows={blank_rows}, frame px {x0},{y0}-{x1},{y1}')
                except Exception as exc:
                    check('PNG validation', False, str(exc))

    return {
        'ok': all(c['ok'] for c in checks),
        'slug': cfg['slug'],
        'mode': profile,
        'frame': {'width_km': fw_km, 'height_km': fh_km,
                  'width_mm': frame_w_mm, 'height_mm': frame_h_mm,
                  'page_mm': [page_w_mm, page_h_mm]},
        'center': {'e': ce, 'n': cn, 'lon': clon, 'lat': clat},
        'margins_km': margins,
        'max_safe_dpi': max_safe_dpi,
        'prep_bbox': bbox,
        'checks': checks,
    }


def write_config(plan: dict, slug: str, *, title: str, subtitle: str,
                 interval: float, index_levels: list[float], kit: str | None,
                 brand_mode: str = 'none', output: str | None = None,
                 index_interval: float | None = None,
                 reference_date: str | None = None) -> dict:
    if plan.get('mode') != 'single':
        raise SystemExit('write-config currently supports single-sheet plans; use --mode single')
    ref_date = datetime.date.fromisoformat(
        reference_date or f'{datetime.date.today().year}-01-01')
    f = plan['frame']
    center = plan['center']
    corners = [plan['corners'][k]['label'] for k in ('NW', 'NE', 'SW', 'SE')]
    mgrs = ''
    if kit:
        rc, out, err = _run([kit, 'geo', 'mgrs', f'{center["lat"]:.9f}', f'{center["lon"]:.9f}'])
        if rc != 0:
            raise SystemExit(err or out)
        mgrs_raw = json.loads(out)['mgrs']
        mgrs = f'{mgrs_raw[:3]} {mgrs_raw[3:5]}'
    else:
        mgrs = 'UNKNOWN'
    rc, out, err = _run([kit, 'geo', 'convergence', str(plan['zone']), 'N' if plan['north'] else 'S',
                         f'{f["center_e"]:.1f}', f'{f["center_n"]:.1f}'])
    conv = json.loads(out)['deg'] if rc == 0 else 0.0
    url = ('https://geomag.bgs.ac.uk/web_service/GMModels/wmm/2025'
           '?latitude=%s&longitude=%s&format=json&date=%s') % (
        urllib.parse.quote(f'{center["lat"]:.8f}'),
        urllib.parse.quote(f'{center["lon"]:.8f}'),
        urllib.parse.quote(ref_date.isoformat()))
    with urllib.request.urlopen(url, timeout=30) as r:
        wmm = json.loads(r.read().decode())
    decl = float(wmm['geomagnetic-field-model-result']['field-value']['declination']['value'])
    gm = round(decl - conv, 1)
    def _dir(v: float) -> str:
        return 'E' if v >= 0 else 'W'
    gm_text = (f'G-M ANGLE {abs(gm):.1f}° {_dir(gm)}  •  '
               f'MAGNETIC NORTH {abs(round(decl, 1)):.1f}° {_dir(decl)} OF TRUE')
    slug = slug
    if index_interval is None:
        diffs = [abs(index_levels[i + 1] - index_levels[i]) for i in range(len(index_levels) - 1)]
        index_interval = min(diffs) if diffs else 100.0
    cfg = {
        'name': f'{plan["name"]} Landnav',
        'layout': f'{plan["name"]} Landnav',
        'project': f'{slug}_landnav.rgis',
        'sheet_profile': 'county',
        'frame_size_km': [int(f['width_km']), int(f['height_km'])],
        'scale': plan['scale'],
        'brand': {'mode': brand_mode},
        'storefront': {'public': False},
        'prototype': False,
        'crs': f'EPSG:{plan["epsg"]}',
        'zone': plan['zone'],
        'center': {
            'e': f['center_e'], 'n': f['center_n'],
            'lon': round(center['lon'], 6), 'lat': round(center['lat'], 6),
        },
        'corner_labels': corners,
        'mgrs_square': mgrs,
        'title': title,
        'subtitle': subtitle,
        'title_size': 24,
        'layers': [
            ['Relief', 'dem_wgs84.tif'],
            ['Vegetation', 'forest.geojson'],
            ['Water', 'water.geojson'],
            ['Intermediate Contours', f'contours{int(interval)}.gpkg'],
            ['Index Contours', f'contours{int(index_interval)}.gpkg'],
            ['Streams', 'streams.geojson'],
            ['Local Roads', 'roads_local.geojson'],
            ['Main Roads', 'roads_major.geojson'],
            ['Buildings', 'buildings.geojson'],
            ['Places', 'places.geojson'],
            ['Peaks', 'peaks.geojson'],
        ],
        'relief': {'shadow': 0.18, 'ambient': 0.5},
        'labels': {
            'Index Contours': {'size': 6.5, 'repeat': 900},
            'Streams': {'size': 5.5, 'placement': 'parallel', 'repeat': 1200},
            'Main Roads': {'size': 6, 'placement': 'parallel', 'removeDuplicates': 600},
            'Places': {'size': 8},
            'Peaks': {},
        },
        'contour_note': f'CONTOUR INTERVAL {int(interval)} METERS',
        'utm_note': f'WGS 84 / UTM {plan["zone"]}{"N" if plan["north"] else "S"} / 1 km GRID',
        'vertical_note': 'VERTICAL: NAVD88 / 3DEP 10 m DEM',
        'legend': {'labels': {'Peaks': 'Spot elevation'}},
        'declination': {
            'asset': f'declination_{slug}.png',
            'gm_text': gm_text,
            'decl': round(decl, 3),
            'conv': round(conv, 5),
            'gm': gm,
            'year': ref_date.year,
            'date': ref_date.isoformat(),
        },
        'credit': 'ILLUSTRATIVE MAP — NOT FOR NAVIGATION  •  Terrain: USGS 3DEP  •  Features: OpenStreetMap',
        'prep': {
            'bbox': list(plan['prep_bbox']),
            'dem': {'kind': 'auto'},
            'units': 'meters',
            'interval': interval,
            'index_levels': index_levels,
            'osm': 'core_api',
            'split_queries': False,
            'railway': False,
            'sites': False,
            'military_extra': [],
        },
    }
    if output:
        Path(output).write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    return cfg


# ------------------------------------------------------------------ CLI
def _print_plan(plan: dict) -> None:
    print(json.dumps(plan, indent=2, ensure_ascii=False))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)

    p = sub.add_parser('plan', help='compute an aligned single-sheet or atlas plan')
    p.add_argument('--boundary', required=True)
    p.add_argument('--name', required=True)
    p.add_argument('--scale', type=float, default=100000.0)
    p.add_argument('--margin-km', type=float, default=0.5)
    p.add_argument('--mode', choices=['auto', 'single', 'atlas'], default='auto')
    p.add_argument('--zone', type=int)
    p.add_argument('--south', action='store_true')

    v = sub.add_parser('validate', help='validate an existing county config and optional render')
    v.add_argument('--config', required=True)
    v.add_argument('--root', required=True)
    v.add_argument('--boundary', required=True)
    v.add_argument('--kit')
    v.add_argument('--margin-min-km', type=float, default=0.2)
    v.add_argument('--png')
    v.add_argument('--dpi', type=float)

    w = sub.add_parser('write-config', help='write a single-sheet county config (queries BGS WMM)')
    w.add_argument('--boundary', required=True)
    w.add_argument('--slug', required=True)
    w.add_argument('--name', required=True)
    w.add_argument('--title', required=True)
    w.add_argument('--subtitle', required=True)
    w.add_argument('--scale', type=float, default=100000.0)
    w.add_argument('--margin-km', type=float, default=0.5)
    w.add_argument('--interval', type=float, default=20.0)
    w.add_argument('--index-levels', default='100,200')
    w.add_argument('--index-interval', type=float)
    w.add_argument('--kit', required=True)
    w.add_argument('--brand-mode', choices=['none', 'client', 'public'], default='none')
    w.add_argument('--zone', type=int)
    w.add_argument('--south', action='store_true')
    w.add_argument('--date', default=None,
                   help='WMM reference date YYYY-MM-DD (default: January 1 of the current year)')
    w.add_argument('--out', required=True)

    args = ap.parse_args(argv)
    if args.cmd == 'plan':
        coords = load_boundary(args.boundary)
        north = False if args.south else None
        plan = plan_county(coords, name=args.name, scale=args.scale, margin_km=args.margin_km,
                           mode=args.mode, zone=args.zone, north=north)
        _print_plan(plan)
        return 0
    if args.cmd == 'validate':
        result = validate_config(args.config, args.root, args.boundary, kit=args.kit,
                                 margin_min_km=args.margin_min_km, png=args.png, dpi=args.dpi)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0 if result['ok'] else 1
    if args.cmd == 'write-config':
        coords = load_boundary(args.boundary)
        north = False if args.south else None
        plan = plan_county(coords, name=args.name, scale=args.scale, margin_km=args.margin_km,
                           mode='single', zone=args.zone, north=north)
        levels = [float(x) for x in args.index_levels.split(',') if x.strip()]
        write_config(plan, args.slug, title=args.title,
                     subtitle=args.subtitle, interval=args.interval, index_levels=levels,
                     kit=args.kit, brand_mode=args.brand_mode, output=args.out,
                     index_interval=args.index_interval, reference_date=args.date)
        print(f'wrote {args.out}')
        return 0
    return 2


if __name__ == '__main__':
    sys.exit(main())
