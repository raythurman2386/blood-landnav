#!/usr/bin/env python3
"""Search a new place, generate a complete landnav area config, and run the real pipeline.

Pipeline (all reads/writes stay inside the studio library root):
  Nominatim geocode -> half-km-aligned UTM plan -> clean detail-sheet area config
  -> landnav prep (DEM + OSM + contours) -> dynamic index levels -> contours
  -> declination prong artwork -> landnav build (RustGIS project)
  -> rustgis-cli layout.export -> Magick 900x1200 preview JPEG.

The canonical landnav-maps checkout is only read for its landnav binary and
helper modules; nothing is written there.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP_ROOT = HERE.parent
REPO_ROOT = APP_ROOT.parents[1]
MAPS_ROOT = Path(os.environ.get("LANDNAV_MAPS_ROOT", "/mnt/development/landnav-maps"))
sys.path.insert(0, str(REPO_ROOT / "tools" / "county-map"))
try:
    import plan_county as pc
except Exception as exc:  # pragma: no cover - surfaced in status
    pc = None
    _PC_IMPORT_ERROR = exc
else:
    _PC_IMPORT_ERROR = None

DETAIL_W_KM = 10.0
DETAIL_H_KM = 12.0
DETAIL_SCALE = 50000
CONTOUR_INTERVAL = 20.0


def find_tool(env_name: str, names: list[str], extra: list[str] | None = None) -> str | None:
    v = os.environ.get(env_name)
    if v and Path(v).exists():
        return v
    for n in names:
        w = shutil.which(n)
        if w:
            return w
    for p in extra or []:
        if Path(p).exists():
            return p
    return None


KIT_BIN = find_tool(
    "LANDNAV_KIT_BIN",
    ["landnav-kit"],
    [
        "/tmp/opencode/landnav-verify/bin/landnav-kit",
        "/tmp/opencode/bin/landnav-kit",
        str(REPO_ROOT / "landnav-kit"),
    ],
)
LANDNAV_BIN = find_tool("LANDNAV_BIN", ["landnav"], [str(MAPS_ROOT / "target/release/landnav")])
RUSTGIS_BIN = find_tool("RUSTGIS_BIN", ["rustgis-cli"])
MAGICK_BIN = find_tool("MAGICK_BIN", ["magick"])
GDALINFO_BIN = find_tool("GDALINFO_BIN", ["gdalinfo"])


class Job:
    def __init__(self, status_path: Path, log_path: Path, library: Path):
        self.status_path = status_path
        self.log_path = log_path
        self.library = library
        self.data: dict[str, object] = {
            "state": "running", "phase": "starting", "progress": 0.01,
            "message": "Starting location pipeline…", "error": "",
        }
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.log_path.write_text("", encoding="utf-8")
        self.write()

    def log(self, line: str) -> None:
        line = line.rstrip("\n\r")
        if not line:
            return
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    def set(self, **kw: object) -> None:
        self.data.update(kw)
        self.write()

    def write(self) -> None:
        lines = []
        for k, v in self.data.items():
            if isinstance(v, bool):
                v = "1" if v else "0"
            s = str(v).replace("\n", " ").replace("\r", " ")
            lines.append(f"{k}={s}")
        tmp = self.status_path.with_suffix(self.status_path.suffix + ".tmp")
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(tmp, self.status_path)

    def fail(self, message: str) -> None:
        self.log("ERROR: " + message)
        self.set(state="error", error=message, message=message)


def ascii_slug(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-zA-Z0-9]+", "_", text).strip("_").lower()
    return text[:48].strip("_") or "location"


def parse_coord_query(q: str) -> tuple[float, float] | None:
    m = re.fullmatch(r"\s*([+-]?\d+(?:\.\d+)?)\s*[, ]\s*([+-]?\d+(?:\.\d+)?)\s*", q)
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    if -85.0 <= lat <= 85.0 and -180.0 <= lon <= 180.0:
        return lat, lon
    return None


def geocode(query: str) -> dict:
    q = query.strip()
    coords = parse_coord_query(q)
    if coords is not None:
        lat, lon = coords
        return {"lat": lat, "lon": lon, "name": f"{lat:.3f}, {lon:.3f}",
                "title": f"FIELD POINT {lat:.3f}, {lon:.3f}", "area": "CUSTOM COORDINATES",
                "place": f"{lat:.5f}, {lon:.5f}"}
    url = ("https://nominatim.openstreetmap.org/search?format=jsonv2&addressdetails=1&limit=5&q="
           + urllib.parse.quote(q))
    req = urllib.request.Request(url, headers={"User-Agent": "LandNavStudio/0.1 (local desktop map atelier)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        rows = json.loads(r.read().decode("utf-8"))
    if not rows:
        raise RuntimeError(f"No place found for “{q}”. Try a city/state, landmark, or lat, lon.")
    # Nominatim's jsonv2 order is relevance-ranked; prefer the first result as the closest match.
    row = rows[0]
    lat, lon = float(row["lat"]), float(row["lon"])
    addr = row.get("address") or {}
    name = row.get("name") or addr.get("city") or addr.get("town") or addr.get("village") or q.split(",")[0].strip()
    admin1 = addr.get("state") or addr.get("region") or addr.get("county") or ""
    country = addr.get("country") or ""
    name_s = str(name).strip()
    admin_s = str(admin1).strip()
    country_s = str(country).strip()
    title = name_s.upper()
    if admin_s and admin_s.lower() not in name_s.lower():
        title = f"{title}, {admin_s.upper()}"
    if len(title) > 34:
        title = title[:33].rstrip(" ,") + "…"
    area_bits = [b for b in (admin_s, country_s) if b]
    area = ", ".join(area_bits) if area_bits else "NEW FIELD SHEET"
    place = row.get("display_name") or q
    return {"lat": lat, "lon": lon, "name": name_s, "title": title, "area": area,
            "place": place, "admin1": admin_s, "country": country_s}


def kit_json(*args: str) -> dict:
    if not KIT_BIN:
        raise RuntimeError("landnav-kit binary not found (set LANDNAV_KIT_BIN)")
    r = subprocess.run([KIT_BIN, *args], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def check_cancelled(cancel_path: Path | None) -> None:
    if cancel_path is not None and cancel_path.exists():
        raise RuntimeError("Cancelled by user")


def run_stream(job: Job, cmd: list[str], env: dict, phase: str, progress: float,
               message: str, on_line=None, cancel_path: Path | None = None) -> None:
    check_cancelled(cancel_path)
    job.set(phase=phase, progress=progress, message=message)
    job.log("$ " + " ".join(cmd))
    try:
        proc = subprocess.Popen(cmd, cwd=str(job.library), env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, bufsize=1)
    except Exception as exc:
        raise RuntimeError(f"could not start {Path(cmd[0]).name}: {exc}")
    tail: list[str] = []
    assert proc.stdout is not None
    for raw in proc.stdout:
        if cancel_path is not None and cancel_path.exists():
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
            raise RuntimeError("Cancelled by user")
        line = raw.rstrip("\n\r")
        if not line:
            continue
        job.log(line)
        tail.append(line)
        if len(tail) > 6:
            tail.pop(0)
        msg = line if len(line) <= 110 else line[:109] + "…"
        job.set(message=msg)
        if on_line is not None:
            try:
                on_line(line)
            except Exception:
                pass
    rc = proc.wait()
    check_cancelled(cancel_path)
    if rc != 0:
        raise RuntimeError(f"{Path(cmd[0]).name} exited {rc}: " + (tail[-1] if tail else "see log"))


def dem_stats(path: Path) -> tuple[float | None, float | None]:
    if not GDALINFO_BIN or not path.exists():
        return None, None
    try:
        r = subprocess.run([GDALINFO_BIN, "-json", "-stats", "-mm", str(path)],
                           capture_output=True, text=True, timeout=90)
        if r.returncode != 0:
            return None, None
        d = json.loads(r.stdout)
        b = d["bands"][0]
        lo = b.get("computedMin", b.get("min"))
        hi = b.get("computedMax", b.get("max"))
        return (float(lo), float(hi)) if lo is not None and hi is not None else (None, None)
    except Exception:
        return None, None


def choose_index_levels(lo: float | None, hi: float | None, interval: float) -> tuple[list[float], float]:
    step = max(interval * 5.0, 100.0)
    if lo is None or hi is None:
        levels = [float(x) for x in range(0, 8001, 1000)]
        return levels, step
    for _ in range(8):
        first = math.ceil(lo / step) * step
        levels = []
        v = first
        while v <= hi + 1e-9 and len(levels) < 12:
            levels.append(round(v, 3))
            v += step
        if levels and (len(levels) < 12 or v > hi):
            return levels, step
        step *= 2.0
    return ([round(lo / step) * step] if lo is not None else [0.0]), step


def build_config(
    place: dict,
    slug: str,
    profile: str = "detail",
    units: str = "meters",
    interval: int = 20,
    relief_transparency: int = 100,
    analyses: list[str] | None = None,
) -> tuple[dict, dict]:
    if pc is None:
        raise RuntimeError(f"could not import plan_county helpers: {_PC_IMPORT_ERROR}")
    lat, lon = float(place["lat"]), float(place["lon"])
    zone, north = pc.utm_zone_for(lon, lat)
    e, n = pc.utm_forward(lat, lon, zone, north)
    ce = (math.floor(e / 1000.0) + 0.5) * 1000.0
    cn = (math.floor(n / 1000.0) + 0.5) * 1000.0
    if profile == "full":
        frame_w_km, frame_h_km, scale = 22.0, 28.0, 50000
    elif profile == "county":
        frame_w_km, frame_h_km, scale = 40.0, 30.0, 100000
    else:
        profile = "detail"
        frame_w_km, frame_h_km, scale = DETAIL_W_KM, DETAIL_H_KM, DETAIL_SCALE
    west, east = ce - frame_w_km * 500.0, ce + frame_w_km * 500.0
    south, north_m = cn - frame_h_km * 500.0, cn + frame_h_km * 500.0
    center_lon, center_lat = pc.utm_inverse(ce, cn, zone, north)
    corners = []
    for lab, ee, nn in (("NW", west, north_m), ("NE", east, north_m), ("SW", west, south), ("SE", east, south)):
        lo, la = pc.utm_inverse(ee, nn, zone, north)
        corners.append(pc.corner_label(la, lo))
    frame_geo = pc._frame_geography(west, south, east, north_m, zone, north)
    bbox = list(pc._prep_bbox(frame_geo))
    mgrs_raw = kit_json("geo", "mgrs", f"{center_lat:.9f}", f"{center_lon:.9f}")["mgrs"]
    mgrs = f"{mgrs_raw[:3]} {mgrs_raw[3:5]}"
    hemi = "N" if north else "S"
    conv = kit_json("geo", "convergence", str(zone), hemi, f"{ce:.1f}", f"{cn:.1f}")["deg"]
    today = _dt.date.today()
    decl = kit_json("geo", "wmm-date", f"{center_lat:.8f}", f"{center_lon:.8f}", str(today.year), str(today.month), str(today.day))["declination_deg"]
    gm = round(decl - conv, 1)

    def d(v: float) -> str:
        return "E" if v >= 0 else "W"

    gm_text = (f"G-M ANGLE {abs(gm):.1f}° {d(gm)}  •  "
               f"MAGNETIC NORTH {abs(round(decl, 1)):.1f}° {d(decl)} OF TRUE")
    short_name = place.get("name") or slug.replace("_", " ").title()
    pretty_name = short_name.title()
    area_upper = str(place.get("area", "NEW FIELD SHEET")).upper()
    interval = max(5, int(interval))
    unit_short = "ft" if units == "feet" else "m"
    unit_word = "FEET" if units == "feet" else "METERS"
    index_name = f"contours{int(5 * interval)}.gpkg"
    layers: list[list[str]] = [
        ["Relief", "dem_wgs84.tif"],
        ["Vegetation", "forest.geojson"],
        ["Water", "water.geojson"],
        ["Intermediate Contours", f"contours{interval}.gpkg"],
        ["Index Contours", index_name],
        ["Streams", "streams.geojson"],
        ["Local Roads", "roads_local.geojson"],
        ["Main Roads", "roads_major.geojson"],
        ["Buildings", "buildings.geojson"],
        ["Places", "places.geojson"],
        ["Peaks", "peaks.geojson"],
    ]
    prep_cfg: dict[str, object] = {
        "bbox": bbox,
        "dem": {"kind": "auto"},
        "units": units,
        "interval": interval,
        "index_levels": [0, 1000, 2000, 3000, 4000, 5000, 6000, 7000, 8000],
        "osm": "core_api",
        "split_queries": True,
        "railway": False,
        "military_extra": [],
    }
    an_set = {a.strip().lower() for a in (analyses or []) if a.strip()}
    if "hydro" in an_set:
        layers.insert(6, ["Derived Streams", "hydro_streams.geojson"])
        layers.insert(7, ["Watersheds", "hydro_basins.geojson"])
        prep_cfg["hydro"] = True
    if "terrain" in an_set:
        layers.insert(5, ["Cliffs", "terrain_cliffs.geojson"])
        prep_cfg["terrain"] = True
    if "viewshed" in an_set:
        layers.insert(2, ["Viewshed", "viewshed_visible.geojson"])
        prep_cfg["viewshed"] = True
    relief_cfg: dict[str, object] = {"shadow": 0.18, "ambient": 0.5}
    if 0 <= int(relief_transparency) < 100:
        relief_cfg["transparency"] = int(relief_transparency)
    cfg: dict[str, object] = {
        "name": f"{pretty_name} Landnav",
        "layout": f"{pretty_name} Landnav",
        "project": f"{slug}_landnav.rgis",
        "sheet_profile": profile,
        "scale": scale,
        "brand": {"mode": "none"},
        "storefront": {"public": False},
        "prototype": False,
        "crs": f"EPSG:{(32600 if north else 32700) + zone:02d}",
        "zone": zone,
        "center": {"e": ce, "n": cn, "lon": round(center_lon, 6), "lat": round(center_lat, 6)},
        "corner_labels": corners,
        "mgrs_square": mgrs,
        "title": place["title"],
        "subtitle": f"{area_upper}  •  1:{scale:,}  •  {interval} {unit_short} CONTOURS"[:72],
        "title_size": 17,
        "layers": layers,
        "relief": relief_cfg,
        "label_profile": "cartographic",
        "labels": {
            "Index Contours": {},
            "Streams": {},
            "Water": {},
            "Local Roads": {},
            "Main Roads": {},
            "Places": {},
            "Peaks": {},
        },
        "contour_note": f"CONTOUR INTERVAL {interval} {unit_word}",
        "utm_note": f"WGS 84 / UTM {zone}{hemi} / 1 km GRID",
        "vertical_note": "VERTICAL: NAVD88 / USGS 3DEP",
        "legend": {"labels": {"Peaks": "Spot elevation"}},
        "declination": {
            "asset": f"declination_{slug}.png",
            "gm_text": gm_text,
            "decl": round(decl, 3),
            "conv": round(conv, 5),
            "gm": gm,
            "year": today.year,
            "date": today.isoformat(),
        },
        "credit": "ILLUSTRATIVE MAP — NOT FOR NAVIGATION  •  Terrain: {terrain}  •  Features: OpenStreetMap",
        "prep": prep_cfg,
    }
    if profile == "county":
        cfg["frame_size_km"] = [frame_w_km, frame_h_km]
    aspect = (frame_w_km / frame_h_km) if profile == "county" else 0.75
    meta = {
        "zone": zone, "south": not north, "utm_e": int(ce), "utm_n": int(cn),
        "lat": round(center_lat, 6), "lon": round(center_lon, 6), "contour": interval,
        "mgrs": mgrs, "year": today.year, "decl": round(decl, 3),
        "conv": round(conv, 5), "gm": gm, "profile": profile, "aspect": round(aspect, 4),
        "subtitle": cfg["subtitle"],
    }
    return cfg, meta


DEM_NAME = {"usgs": "USGS 3DEP", "copernicus": "Copernicus GLO-30", "srtm": "NASA SRTM"}


def run_job(opts: argparse.Namespace) -> None:
    library = Path(opts.library).expanduser().resolve()
    for sub in ("areas", "data", "projects", "maps", "scripts", "previews", "status", "meta", "exports", "analysis"):
        (library / sub).mkdir(parents=True, exist_ok=True)
    status_path = Path(opts.status).expanduser().resolve() if opts.status else library / "status" / "current.txt"
    log_path = status_path.with_suffix(status_path.suffix + ".log")
    cancel_path = Path(opts.cancel_file).expanduser().resolve() if opts.cancel_file else None
    job = Job(status_path, log_path, library)
    try:
        # Pure-Blood landnav-kit is the primary pipeline engine; Rust landnav is optional fallback.
        pipeline_bin = KIT_BIN or LANDNAV_BIN
        using_kit = bool(KIT_BIN)
        if not pipeline_bin:
            raise RuntimeError("landnav-kit binary not found (set LANDNAV_KIT_BIN or build landnav_kit.main)")
        if not RUSTGIS_BIN:
            raise RuntimeError("rustgis-cli not found on PATH")
        if not MAGICK_BIN:
            raise RuntimeError("magick not found on PATH")

        # 1. Resolve the place — explicit coordinates or Nominatim closest match.
        check_cancelled(cancel_path)
        job.set(phase="geocode", progress=0.03, message="Resolving location…")
        if opts.lat is not None and opts.lon is not None:
            place = geocode(f"{opts.lat:.6f}, {opts.lon:.6f}")
            if opts.name:
                place["name"] = opts.name
                place["title"] = opts.name.upper()[:34]
        else:
            place = geocode(opts.query)
        job.set(phase="geocode", progress=0.08, place=place["place"], title=place["title"],
                area=place["area"], lat=place["lat"], lon=place["lon"],
                message=f"Matched {place['name']} ({place['lat']:.4f}, {place['lon']:.4f})")
        job.log(f"place: {place['place']}  ({place['lat']:.6f}, {place['lon']:.6f})")

        # 2. Stable slug + clean area config.
        base_slug = "studio_" + ascii_slug(f"{place.get('name', 'location')} {place.get('admin1', '')}")
        base_slug = base_slug[:52].strip("_")
        slug = base_slug
        n_suffix = 2
        area_path = library / "areas" / f"{slug}.json"
        while area_path.exists():
            try:
                old = json.loads(area_path.read_text())
                c = old.get("center", {})
                if abs(float(c.get("lat", 999)) - float(place["lat"])) < 0.02 and abs(float(c.get("lon", 999)) - float(place["lon"])) < 0.02 and opts.reuse:
                    break
            except Exception:
                pass
            slug = f"{base_slug}_{n_suffix}"
            n_suffix += 1
            area_path = library / "areas" / f"{slug}.json"

        job.set(phase="plan", progress=0.10, message="Planning UTM-aligned sheet…")
        analyses = [a.strip() for a in opts.analyses.split(",") if a.strip()]
        cfg, meta = build_config(
            place, slug,
            profile=opts.profile,
            units=opts.units,
            interval=opts.interval,
            relief_transparency=opts.relief_transparency,
            analyses=analyses,
        )
        area_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        data_out = library / "data" / slug
        data_out.mkdir(parents=True, exist_ok=True)
        job.set(phase="plan", progress=0.12, slug=slug, title=cfg["title"], area=str(place["area"]).upper(),
                subtitle=meta["subtitle"], profile=meta["profile"], aspect=meta["aspect"],
                zone=meta["zone"], south=meta["south"], utm_e=meta["utm_e"], utm_n=meta["utm_n"],
                contour=meta["contour"], mgrs=meta["mgrs"], year=meta["year"], decl=meta["decl"],
                conv=meta["conv"], gm=meta["gm"], lat=meta["lat"], lon=meta["lon"],
                config=str(area_path), data_dir=str(data_out), message=f"Wrote {area_path.name}")
        job.log(f"config: {area_path} (engine={'landnav-kit' if using_kit else 'landnav'})")
        env = dict(os.environ, LANDNAV_REPO_ROOT=str(library))

        # 3. Prep pass 1: download DEM, OSM cache, vector layers, placeholder contours.
        core_done = 0

        def on_prep(line: str) -> None:
            nonlocal core_done
            low = line.lower()
            if low.startswith("dem:"):
                job.set(progress=0.24, source=DEM_NAME.get(_family_hint(line), "auto DEM"))
            elif "contour" in low:
                job.set(progress=0.30)
            elif "overpass" in low or "osm api cache" in low:
                job.set(progress=min(0.44, float(job.data.get("progress", 0.30)) + 0.012))
            elif "features" in low:
                core_done += 1
                job.set(progress=min(0.52, 0.42 + 0.012 * core_done))

        prep1_cmd = ([pipeline_bin, "prep", slug, "--root", str(library), "--out-dir", str(data_out)]
                     if using_kit else [pipeline_bin, "prep", slug])
        run_stream(job, prep1_cmd, env, "prep", 0.14,
                   "Preparing DEM, OSM features and contours…", on_prep, cancel_path=cancel_path)

        # 4. Inspect DEM + DEM provenance, then pick real index contour levels.
        check_cancelled(cancel_path)
        job.set(phase="relief", progress=0.54, message="Reading DEM range for index contours…")
        dem_path = data_out / ("dem_ft.tif" if opts.units == "feet" else "dem_wgs84.tif")
        if not dem_path.exists():
            dem_path = data_out / "dem_wgs84.tif"
        lo, hi = dem_stats(dem_path)
        levels, index_step = choose_index_levels(lo, hi, float(opts.interval))
        fam = "usgs"
        src_path = data_out / "dem_source.json"
        if src_path.exists():
            try:
                fam = json.loads(src_path.read_text()).get("family", "usgs")
            except Exception:
                pass
        source = DEM_NAME.get(fam, "Public DEM")
        notes = {
            "usgs": "VERTICAL: NAVD88 / USGS 3DEP",
            "copernicus": "VERTICAL: EGM2008 / COPERNICUS GLO-30",
            "srtm": "VERTICAL: EGM96 / SRTM 30 m SURFACE MODEL",
        }
        cfg["vertical_note"] = notes.get(fam, "VERTICAL: PUBLIC DEM")
        cfg["prep"]["index_levels"] = levels
        index_file = f"contours{int(index_step)}.gpkg"
        for pair in cfg["layers"]:
            if pair[0] == "Index Contours":
                pair[1] = index_file
        area_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        job.set(phase="relief", progress=0.58, source=source,
                message=f"DEM {lo if lo is not None else '?'}–{hi if hi is not None else '?'} · index contours {levels}")

        # 5. Prep pass 2: rebuild contours with real index levels (DEM/OSM caches hit).
        prep2_cmd = ([pipeline_bin, "prep", slug, "--root", str(library), "--data-dir", str(data_out), "--in-place", "--only", "contours"]
                     if using_kit else [pipeline_bin, "prep", slug, "--skip-osm"])
        run_stream(job, prep2_cmd, env, "relief", 0.58,
                   "Rebuilding index contours for the DEM range…", cancel_path=cancel_path)

        # 6. Declination artwork.
        scripts_dir = library / "scripts"
        decl_cmd = ([pipeline_bin, "declination", "--area", slug, "--root", str(library), "--out", str(scripts_dir)]
                    if using_kit else [pipeline_bin, "declination", "--area", slug, "--out", str(scripts_dir)])
        run_stream(job, decl_cmd, env, "declination", 0.68, "Drawing declination prongs…", cancel_path=cancel_path)

        # 7. Build RustGIS project.
        project_path = library / "projects" / cfg["project"]
        build_cmd = ([pipeline_bin, "build", slug, "--root", str(library), "--data-dir", str(data_out), "--project", str(project_path)]
                     if using_kit else [pipeline_bin, "build", slug])
        run_stream(job, build_cmd, env, "build", 0.72, "Building RustGIS project…", cancel_path=cancel_path)

        # 8. Export final print sheet.
        full_png = library / "maps" / f"{slug}_full.png"
        export_cmd = ("layout.export={\"layout\":\"" + cfg["layout"].replace('"', '\\"') +
                      "\",\"path\":\"" + str(full_png).replace('"', '\\"') + "\",\"dpi\":250}")
        run_stream(job, [RUSTGIS_BIN, "run", "--project", str(project_path),
                         "--cmd", export_cmd], env, "render", 0.86,
                   "Rendering map sheet at 250 DPI…", cancel_path=cancel_path)
        if not full_png.exists():
            raise RuntimeError("render finished but the PNG was not written")

        # 9. Preview JPEG for the studio + persistent library meta file.
        job.set(phase="preview", progress=0.97, message="Preparing studio preview…")
        preview = library / "previews" / f"{slug}.jpg"
        geom = "1200x900" if opts.profile == "county" else "900x1200"
        subprocess.run([MAGICK_BIN, str(full_png), "-auto-orient", "-resize", f"{geom}^>",
                        "-gravity", "center", "-extent", geom, "-strip", "-interlace", "Plane",
                        "-quality", "80", str(preview)], check=True, capture_output=True)
        job.log(f"preview: {preview}")
        job.set(state="done", phase="done", progress=1.0,
                message=f"Built {cfg['title']} · {source}",
                preview=str(preview), full=str(full_png),
                project=str(project_path),
                source=source, index_levels=",".join(str(x) for x in levels))
        # Persist sheet metadata so LandNav Studio reloads it on next launch.
        meta_path = library / "meta" / f"{slug}.txt"
        meta_tmp = meta_path.with_suffix(".txt.tmp")
        meta_tmp.write_text(status_path.read_text(encoding="utf-8"), encoding="utf-8")
        os.replace(meta_tmp, meta_path)
        print(f"built {slug}: {preview}")
    except Exception as exc:
        msg = str(exc).replace("\n", " ")
        job.fail(msg[:240])
        print(f"ERROR: {msg}", file=sys.stderr)


def _family_hint(line: str) -> str:
    low = line.lower()
    if "3dep" in low or "usgs" in low:
        return "usgs"
    if "copernicus" in low:
        return "copernicus"
    if "srtm" in low:
        return "srtm"
    return ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--query", default="", help="place name, address, landmark, or 'lat, lon'")
    ap.add_argument("--lat", type=float, default=None)
    ap.add_argument("--lon", type=float, default=None)
    ap.add_argument("--name", default="", help="optional label override with --lat/--lon")
    ap.add_argument("--library", default=os.environ.get("LANDNAV_STUDIO_LIBRARY") or str(Path.home() / ".local/share/landnav-studio/library"))
    ap.add_argument("--status", default="", help="status text path (default <library>/status/current.txt)")
    ap.add_argument("--cancel-file", default="", help="sentinel file path; if created, abort the build")
    ap.add_argument("--profile", default="detail", choices=("detail", "full", "county"))
    ap.add_argument("--units", default="meters", choices=("meters", "feet"))
    ap.add_argument("--interval", type=int, default=20)
    ap.add_argument("--relief-transparency", type=int, default=100)
    ap.add_argument("--analyses", default="", help="comma-separated optional analyses (hydro,terrain,viewshed)")
    ap.add_argument("--reuse", action="store_true", help="reuse an existing area config at the same place")
    opts = ap.parse_args()
    if not opts.query and (opts.lat is None or opts.lon is None):
        ap.error("provide --query or --lat/--lon")
    run_job(opts)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
