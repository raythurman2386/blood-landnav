#!/usr/bin/env python3
"""Generate the embedded site catalog, world outline, and preview JPEGs for LandNav Studio.

The studio itself is pure Blood at runtime; this maintenance script reads the read-only
landnav-maps area configs and rendered X-post sheets to refresh checked-in assets.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = Path(__file__).resolve().parents[3]
_default_maps = Path("/mnt/development/landnav-maps")
if not (_default_maps / "areas").exists() and (Path.home() / "Projects" / "landnav-maps" / "areas").exists():
    _default_maps = Path.home() / "Projects" / "landnav-maps"
MAPS = Path(os.environ.get("LANDNAV_MAPS_ROOT", str(_default_maps)))
CHOCTAW = Path(os.environ.get("LANDNAV_CHOCTAW_ROOT", "/mnt/development/choctaw-county-map"))

REGIONS = {
    "arches_national_park": ("Colorado Plateau", "Utah, USA"),
    "badlands_national_park": ("Badlands", "South Dakota, USA"),
    "bear_mountain": ("Hudson Highlands", "New York, USA"),
    "devils_tower": ("Black Hills", "Wyoming, USA"),
    "devils_tower_sheet": ("Black Hills", "Wyoming, USA"),
    "fort_sill": ("Wichita Mountains", "Oklahoma, USA"),
    "giants_causeway": ("Causeway Coast", "Northern Ireland"),
    "gobekli": ("Şanlıurfa Plateau", "Türkiye"),
    "gobekli_adventure": ("Şanlıurfa Plateau", "Türkiye"),
    "grand_canyon": ("Grandview Point", "Arizona, USA"),
    "great_smoky_mountains": ("Clingmans Dome", "Tennessee, USA"),
    "kansas_city": ("Wyandotte County", "Kansas, USA"),
    "kc_surface_prototype": ("Wyandotte County", "Kansas, USA"),
    "kilauea": ("Kīlauea Caldera", "Hawaiʻi, USA"),
    "machu_picchu": ("Urubamba Valley", "Peru"),
    "mammoth_cave": ("Green River Basin", "Kentucky, USA"),
    "monte_capanne": ("Isola d'Elba", "Italy"),
    "mount_everest": ("Khumbu Himal", "Nepal"),
    "mount_foraker": ("Denali National Park", "Alaska, USA"),
    "mount_rainier": ("Cascade Range", "Washington, USA"),
    "mount_st_helens": ("Cascade Range", "Washington, USA"),
    "niagara_escarpment": ("Niagara Gorge", "New York, USA"),
    "north_pole": ("Fairbanks North Star", "Alaska, USA"),
    "petra": ("Wadi Musa", "Jordan"),
    "pioneertown": ("Mojave Desert", "California, USA"),
    "rapa_nui": ("Easter Island", "Chile"),
    "san_antonio": ("South Texas", "USA"),
    "slade": ("Red River Gorge", "Kentucky, USA"),
    "stone_mountain": ("Piedmont", "Georgia, USA"),
    "table_mountain": ("Cape Peninsula", "South Africa"),
    "thingvellir": ("Almannagjá Rift", "Iceland"),
    "uluru": ("Red Centre", "Australia"),
    "white_sands": ("Tularosa Basin", "New Mexico, USA"),
    "yosemite": ("Sierra Nevada", "California, USA"),
    "choctaw_county": ("Choctaw County", "Oklahoma, USA"),
}


def load_area(slug: str) -> dict:
    path = MAPS / "areas" / f"{slug}.json"
    data = json.loads(path.read_text())
    parent = data.get("extends")
    if parent:
        base = load_area(parent)
        merged = dict(base)
        merged.update(data)
        return merged
    return data


def dem_source(cfg: dict) -> str:
    dem = (cfg.get("prep") or {}).get("dem") or {}
    kind = dem.get("kind", "auto")
    if kind == "usgs_single" or kind == "usgs_tiles":
        return "USGS 3DEP"
    if kind == "srtm":
        return "NASA SRTM"
    if kind == "copernicus":
        return "Copernicus GLO-30"
    return "USGS 3DEP"


def catalog_sites() -> list[dict]:
    out: list[dict] = []
    # The bespoke Choctaw County sheet sits first as the latest field build.
    choctaw_area = CHOCTAW / "areas" / "choctaw_county.json"
    choctaw_preview = CHOCTAW / "maps" / "choctaw_county_xpost.jpg"
    if choctaw_area.exists() and choctaw_preview.exists():
        c = json.loads(choctaw_area.read_text())
        ce = c["center"]
        out.append({
            "slug": "choctaw_county",
            "title": c["title"],
            "subtitle": c.get("subtitle", ""),
            "region": REGIONS["choctaw_county"][0],
            "country": REGIONS["choctaw_county"][1],
            "lat": ce["lat"], "lon": ce["lon"], "zone": c["zone"], "south": ce["lat"] < 0,
            "utm_e": ce["e"], "utm_n": ce["n"], "contour": (c.get("prep") or {}).get("interval", 20),
            "source": "USGS 3DEP", "mgrs": c.get("mgrs_square", ""), "year": 2026,
            "decl": 2.4, "conv": 0.7, "gm": 1.7, "preview": choctaw_preview,
            "sheet_profile": c.get("sheet_profile", "detail"), "default": True,
        })
    for path in sorted((MAPS / "areas").glob("*.json")):
        raw = json.loads(path.read_text())
        slug = path.stem
        if raw.get("prototype"):
            continue
        cfg = load_area(slug)
        ce = cfg["center"]
        preview = MAPS / "maps" / f"{slug}_xpost.jpg"
        if not preview.exists():
            continue
        reg, country = REGIONS.get(slug, (cfg.get("title", slug).title(), ""))
        dec = cfg.get("declination") or {}
        out.append({
            "slug": slug,
            "title": cfg.get("title", slug.upper()),
            "subtitle": cfg.get("subtitle", ""),
            "region": reg, "country": country,
            "lat": ce["lat"], "lon": ce["lon"], "zone": cfg["zone"], "south": ce["lat"] < 0,
            "utm_e": ce["e"], "utm_n": ce["n"], "contour": (cfg.get("prep") or {}).get("interval", 20),
            "source": dem_source(cfg), "mgrs": cfg.get("mgrs_square", ""), "year": dec.get("year", 2026),
            "decl": dec.get("decl", 0.0), "conv": dec.get("conv", 0.0), "gm": dec.get("gm", 0.0),
            "preview": preview, "sheet_profile": cfg.get("sheet_profile", "detail"), "default": False,
        })
    return out


def bstr(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


def write_catalog(sites: list[dict]) -> None:
    lines = [
        "// SPDX-FileCopyrightText: Copyright (c) 2026 Raymond Thurman",
        "// SPDX-License-Identifier: MIT",
        "// Generated by tools/gen_assets.py from landnav-maps/areas and the Choctaw field build.",
        "// Do not edit by hand; rerun the generator after adding sheets.",
        "namespace landnav_studio",
        "",
        "/// One catalog sheet: the map-frame centre, UTM frame, metadata and cached preview.",
        "pub struct Site {",
        "    pub slug: str",
        "    pub title: str",
        "    pub subtitle: str",
        "    pub area: str",
        "    pub country: str",
        "    pub lat: f32",
        "    pub lon: f32",
        "    pub zone: u8",
        "    pub south: bool",
        "    pub utm_e: f32",
        "    pub utm_n: f32",
        "    pub contour: f32",
        "    pub source: str",
        "    pub mgrs: str",
        "    pub year: u16",
        "    pub decl: f32",
        "    pub conv: f32",
        "    pub gm: f32",
        "    pub aspect: f32",
        "    pub latest: bool",
        "}",
        "",
        f"pub const SITE_COUNT: u64 = {len(sites)}u64",
        "",
        "pub const SITES: [Site; %d] = [" % len(sites),
    ]
    for s in sites:
        aspect = 1200.0 / 630.0 if s["slug"] == "choctaw_county" else 0.75
        lines.append(
            "    Site { slug: %s, title: %s, subtitle: %s, area: %s, country: %s, "
            "lat: %.6f, lon: %.6f, zone: %du8, south: %s, utm_e: %.1f, utm_n: %.1f, "
            "contour: %.1ff32, source: %s, mgrs: %s, year: %du16, decl: %.3f, conv: %.3f, gm: %.3f, "
            "aspect: %.4f, latest: %s },"
            % (
                bstr(s["slug"]), bstr(s["title"]), bstr(s["subtitle"]), bstr(s["region"]), bstr(s["country"]),
                s["lat"], s["lon"], s["zone"], "true" if s["south"] else "false",
                s["utm_e"], s["utm_n"], s["contour"], bstr(s["source"]), bstr(s["mgrs"]), s["year"],
                s["decl"], s["conv"], s["gm"], aspect, "true" if s["default"] else "false",
            )
        )
    lines.append("]")
    lines.append("")
    lines.append("pub fn site_index(slug: str) -> Option<u64> {")
    lines.append("    for i in 0..SITE_COUNT { if SITES[i].slug == slug { return .Some(i) } }")
    lines.append("    .None")
    lines.append("}")
    lines.append("")
    lines.append("pub fn default_site() -> u64 {")
    lines.append("    for i in 0..SITE_COUNT { if SITES[i].latest { return i } }")
    lines.append("    0u64")
    lines.append("}")
    lines.append("")
    (ROOT / "catalog.blood").write_text("\n".join(lines))


def make_previews(sites: list[dict]) -> None:
    out_dir = ROOT / "assets" / "previews"
    out_dir.mkdir(parents=True, exist_ok=True)
    total = 0
    for s in sites:
        slug = s["slug"]
        dst = out_dir / f"{slug}.jpg"
        src = s["preview"]
        if slug == "choctaw_county":
            geom = "1200x630^"
        else:
            geom = "900x1200^"
        subprocess.run([
            "magick", str(src), "-auto-orient", "-resize", geom + ">", "-gravity", "center",
            "-extent", ("1200x630" if slug == "choctaw_county" else "900x1200"),
            "-strip", "-interlace", "Plane", "-quality", "80", str(dst)
        ], check=True)
        total += dst.stat().st_size
    print(f"previews: {len(sites)} files, {total/1024/1024:.2f} MiB")
    # remove stale previews not in catalog
    keep = {f"{s['slug']}.jpg" for s in sites}
    for p in out_dir.glob("*.jpg"):
        if p.name not in keep:
            p.unlink()


# ---------- world outline (Natural Earth 110m land, public domain) ----------

def _rdp(points, eps):
    if len(points) < 3:
        return points
    a = points[0]
    b = points[-1]
    if a == b:
        k = max(range(1, len(points) - 1), key=lambda i: (points[i][0] - a[0]) ** 2 + (points[i][1] - a[1]) ** 2)
        return _rdp(points[: k + 1], eps)[:-1] + _rdp(points[k:], eps)
    dx = b[0] - a[0]
    dy = b[1] - a[1]

    def dist(p):
        if dx == 0 and dy == 0:
            return math.hypot(p[0] - a[0], p[1] - a[1])
        t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
        return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))

    m = max(range(1, len(points) - 1), key=lambda i: dist(points[i]))
    if dist(points[m]) > eps:
        left = _rdp(points[: m + 1], eps)
        right = _rdp(points[m:], eps)
        return left[:-1] + right
    return [a, b]


def write_world() -> None:
    candidates = []
    env_geo = os.environ.get("LANDNAV_WORLD_GEOJSON", "")
    if env_geo:
        candidates.append(Path(env_geo))
    candidates += [ROOT / "tools" / "ne_110m_land.geojson", Path("/tmp/opencode/ne_110m_land.geojson")]
    geo = next((p for p in candidates if p.is_file()), None)
    if geo is None:
        print("world: ne_110m_land.geojson missing; keeping existing world_data.blood", file=sys.stderr)
        return
    d = json.loads(geo.read_text())
    rings = []
    for feat in d["features"]:
        g = feat["geometry"]
        coords = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        for poly in coords:
            ring = poly[0]
            area = abs(sum(ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1] for i in range(len(ring) - 1))) / 2
            if area >= 2.0:
                s = _rdp(ring, 4.5)
                if len(s) >= 4:
                    rings.append(s)
    rings.sort(key=lambda r: -max(p[1] for p in r))  # north to south for stable layering
    lons: list[float] = []
    lats: list[float] = []
    starts: list[int] = [0]
    for ring in rings:
        for lon, lat in ring[:-1]:
            lons.append(round(lon, 2))
            lats.append(round(lat, 2))
        starts.append(len(lons))
    def arr(vals: list[float]) -> str:
        return ", ".join(f"{v:.2f}f32" for v in vals)
    lines = [
        "// SPDX-FileCopyrightText: Copyright (c) 2026 Raymond Thurman",
        "// SPDX-License-Identifier: MIT",
        "// Natural Earth 1:110m land outlines (public domain), simplified for the studio locator.",
        "// Generated by tools/gen_assets.py; do not edit by hand.",
        "namespace landnav_studio",
        "",
        f"pub const WORLD_RING_COUNT: u64 = {len(rings)}u64",
        f"pub const WORLD_PT_COUNT: u64 = {len(lons)}u64",
        f"pub const WORLD_LON: [f32; {len(lons)}] = [{arr(lons)}]",
        f"pub const WORLD_LAT: [f32; {len(lats)}] = [{arr(lats)}]",
        f"pub const WORLD_RING_START: [u64; {len(starts)}] = [{', '.join(str(x) + 'u64' for x in starts)}]",
        "",
    ]
    (ROOT / "world_data.blood").write_text("\n".join(lines))
    print(f"world: {len(rings)} rings, {len(lons)} points")


# ---------- baked locator map (Natural Earth 110m countries, public domain) ----------

def write_world_map() -> None:
    candidates = []
    env_geo = os.environ.get("LANDNAV_WORLD_COUNTRIES", "")
    if env_geo:
        candidates.append(Path(env_geo))
    candidates += [ROOT / "tools" / "ne_110m_admin_0_countries.geojson", Path("/tmp/opencode/ne_110m_admin_0_countries.geojson")]
    geo = next((p for p in candidates if p.is_file()), None)
    if geo is None:
        print("world map: ne_110m_admin_0_countries.geojson missing; keeping existing world_map.png", file=sys.stderr)
        return
    d = json.loads(geo.read_text())
    W, H, M, SCALE = 316.0, 178.0, 7.0, 4.0
    def p(lon: float, lat: float) -> tuple[float, float]:
        return (M + (lon + 180.0) / 360.0 * (W - 2.0 * M), M + (84.0 - lat) / 144.0 * (H - 2.0 * M))
    fills = ["#2b1418", "#32191d", "#251115", "#2e171b", "#281318", "#30171a"]
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{int(W*SCALE)}" height="{int(H*SCALE)}" viewBox="0 0 {W:.0f} {H:.0f}">',
        '<defs>',
        '<radialGradient id="ocean" cx="48%" cy="40%" r="78%">',
        '<stop offset="0%" stop-color="#1d1116"/><stop offset="55%" stop-color="#110b0e"/><stop offset="100%" stop-color="#070506"/>',
        '</radialGradient>',
        '</defs>',
        f'<rect x="0" y="0" width="{W:.0f}" height="{H:.0f}" fill="url(#ocean)"/>',
        '<g fill="none" stroke="#e3b8b0" stroke-opacity="0.10" stroke-width="0.32">',
    ]
    for lon in range(-150, 180, 30):
        x, _ = p(lon, 0.0)
        svg.append(f'<line x1="{x:.2f}" y1="6" x2="{x:.2f}" y2="{H-6:.2f}"/>')
    for lat in (-60, -30, 30, 60):
        _, y = p(0.0, lat)
        svg.append(f'<line x1="6" y1="{y:.2f}" x2="{W-6:.2f}" y2="{y:.2f}"/>')
    svg.append('</g>')
    _, eqy = p(0.0, 0.0)
    svg.append(f'<line x1="6" y1="{eqy:.2f}" x2="{W-6:.2f}" y2="{eqy:.2f}" stroke="#e9b666" stroke-opacity="0.28" stroke-width="0.35" stroke-dasharray="2.2 2.0"/>')

    def ring_path(ring) -> str:
        pts = []
        for lon, lat in ring:
            x, y = p(lon, lat)
            pts.append(f"{x:.2f},{y:.2f}")
        return "M" + " L".join(pts) + " Z"

    for i, feat in enumerate(d["features"]):
        g = feat["geometry"]
        if g is None:
            continue
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        parts = []
        for poly in polys:
            if not poly:
                continue
            parts.append(ring_path(poly[0]))
        if not parts:
            continue
        fill = fills[i % len(fills)]
        svg.append(f'<path d="{" ".join(parts)}" fill="{fill}" stroke="#b06a66" stroke-opacity="0.52" stroke-width="0.30" stroke-linejoin="round"/>')

    # subtle edge vignette so the locator reads as an inset instrument
    svg.append(f'<rect x="0.5" y="0.5" width="{W-1:.0f}" height="{H-1:.0f}" fill="none" stroke="#f1c9c0" stroke-opacity="0.10" stroke-width="1"/>')
    svg.append('</svg>')
    tmp_svg = ROOT / "assets" / "world_map.svg"
    tmp_svg.write_text("".join(svg))
    out = ROOT / "assets" / "world_map.png"
    subprocess.run(["magick", "-background", "none", str(tmp_svg), "-strip", str(out)], check=True)
    tmp_svg.unlink()
    print(f"world map: {out.name} ({out.stat().st_size/1024:.0f} KiB, {len(d['features'])} countries)")


def main() -> None:
    sites = catalog_sites()
    write_catalog(sites)
    make_previews(sites)
    write_world()
    write_world_map()
    print(f"catalog: {len(sites)} sites")


if __name__ == "__main__":
    main()
