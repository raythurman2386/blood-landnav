#!/usr/bin/env python3
"""Deterministic mock-HTTP parity tests for live `landnav-kit prep --only osm`.

Starts a local 127.0.0.1-only HTTP server (Python stdlib) and drives Blood's live OSM
acquisition through the documented test environment overrides
(`LANDNAV_OSM_API_BASE`, `LANDNAV_OVERPASS_ENDPOINTS`, `LANDNAV_FETCH_SLEEP_MS=0`):

* `core_api`: transient 500 retry, 400 "too many nodes" tile splitting into 4 children,
  exact cache/GeoJSON counts, and zero-request rerun from cache;
* `overpass`: endpoint fallback (ep1 down → ep2), transient retry, split-query part caches,
  dedupe across parts, exact part JSON spacing, and dead-endpoint replay from cached parts;
* `overpass+core_api`: Overpass failure fallback to the OSM core API;
* Overpass hard failure and `remark` runtime-error paths.

Never touches the external network; all outputs and synthetic configs live under `--work`
(auto-removed); `--landnav-maps` is read-only and only supplies `areas/rapa_nui.json` as a
starting config. Skips cleanly when that config or `curl` is unavailable.
"""
from __future__ import annotations

import argparse
import hashlib
import http.server
import json
import os
import shutil
import sys
import threading
import urllib.parse
from pathlib import Path

sys.dont_write_bytecode = True
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import parity_common as pc  # noqa: E402


BBOX = [-109.345, -27.168, -109.235, -27.047]
W, S, E, N = BBOX


def tile_key(b) -> str:
    return "%.6f_%.6f_%.6f_%.6f" % tuple(b)


def five_by_five():
    out = []
    for i in range(5):
        tw = W + (E - W) * i / 5
        te = W + (E - W) * (i + 1) / 5
        for j in range(5):
            ts = S + (N - S) * j / 5
            tn = S + (N - S) * (j + 1) / 5
            out.append((tw, ts, te, tn))
    return out


BASES = five_by_five()


def split_tile(t):
    w, s, e, n = t
    wm = (w + e) / 2
    sm = (s + n) / 2
    return [
        (w, s, wm, sm),
        (wm, s, e, sm),
        (w, sm, wm, n),
        (wm, sm, e, n),
    ]


CHILDREN = {tile_key(c): c for c in split_tile(BASES[1])}


def xml_for(b) -> str:
    key = tile_key(b)
    base = int(hashlib.sha1(key.encode()).hexdigest()[:8], 16) % 100000000 + 1000
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<osm version="0.6">\n'
        f' <node id="{base + 1}" lon="{b[0]:.6f}" lat="{b[1]:.6f}">'
        '<tag k="place" v="city"/><tag k="name" v="Café '
        f'{key}"/></node>\n'
        f' <node id="{base + 2}" lon="{b[2]:.6f}" lat="{b[3]:.6f}">'
        '<tag k="natural" v="peak"/><tag k="name" v="Peak '
        f'{key}"/></node>\n'
        f' <way id="{base + 100}"><nd ref="{base + 1}"/><nd ref="{base + 2}"/>'
        '<tag k="highway" v="primary"/><tag k="name" v="Road '
        f'{key}"/></way>\n'
        "</osm>\n"
    )


def overpass_reply(query: str) -> dict:
    layer = None
    if 'way["highway"' in query or 'way["waterway"' in query or 'way["railway"' in query:
        layer = "lines"
    elif 'way["natural"="water"' in query:
        layer = "water"
    elif 'way["landuse"' in query or 'way["natural"="wood"' in query or 'way["leisure"' in query:
        layer = "veg"
    elif 'way["building"' in query:
        layer = "buildings"
    elif 'node["place"' in query:
        layer = "places"
    elif 'node["natural"="peak"' in query:
        layer = "peaks"
    elif "historic" in query or "cave_entrance" in query:
        layer = "sites"
    assert layer is not None, query
    ids = {
        "lines": [100, 101],
        "water": [200, 201],
        "veg": [300, 301],
        "buildings": [400, 401],
        "places": [500, 501],
        "peaks": [600, 601],
        "sites": [700, 701],
    }[layer]
    if layer in ("lines", "sites"):
        # Duplicate ids across split parts exercise dedupe.
        els = [
            {
                "type": "node",
                "id": ids[0],
                "lon": -109.3,
                "lat": -27.1,
                "tags": {"name": "Café " + layer},
            },
            {
                "type": "node",
                "id": ids[1],
                "lon": -109.2,
                "lat": -27.0,
                "tags": {"name": layer},
            },
        ]
    else:
        els = [
            {
                "type": "way",
                "id": ids[0],
                "tags": {"name": layer},
                "geometry": [
                    {"lon": -109.3, "lat": -27.1},
                    {"lon": -109.2, "lat": -27.0},
                ],
            },
            {
                "type": "node",
                "id": ids[1],
                "lon": -109.25,
                "lat": -27.05,
                "tags": {"name": "Café " + layer},
            },
        ]
    return {"elements": els}


STATE = {
    "mode": "core_success",
    "requests": [],
    "counts": {},
    "retried": False,
}
LOCK = threading.Lock()


def reset_state(mode: str) -> None:
    with LOCK:
        STATE["mode"] = mode
        STATE["requests"] = []
        STATE["counts"] = {}
        STATE["retried"] = False


def snapshot_requests():
    with LOCK:
        return list(STATE["requests"])


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, code: int, body=b"", ctype: str = "text/plain; charset=utf-8") -> None:
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path.startswith("/api/0.6/map?bbox="):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            b = tuple(float(x) for x in qs["bbox"][0].split(","))
            key = tile_key(b)
            with LOCK:
                STATE["requests"].append(("GET", key))
                c = STATE["counts"].get(key, 0) + 1
                STATE["counts"][key] = c
                mode = STATE["mode"]
            if mode == "core_success":
                if key == tile_key(BASES[0]) and c <= 2:
                    return self._send(500, "temporary server error")
                if key == tile_key(BASES[1]):
                    return self._send(400, "The request is too large: too many nodes")
            return self._send(200, xml_for(b), "application/xml; charset=utf-8")
        self._send(404, "not found")

    def do_POST(self) -> None:
        if self.path.startswith("/ep1") or self.path.startswith("/ep2"):
            n = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(n).decode("utf-8")
            qs = urllib.parse.parse_qs(raw)
            q = qs.get("data", [""])[0]
            with LOCK:
                STATE["requests"].append(("POST", self.path, q))
                mode = STATE["mode"]
                first_ever = self.path.startswith("/ep2") and not STATE["retried"]
                if first_ever:
                    STATE["retried"] = True
            if mode in ("overpass_fail", "overpass_fallback"):
                return self._send(500, "overpass exploded")
            if self.path.startswith("/ep1"):
                return self._send(500, "overpass endpoint down")
            if mode == "overpass_success" and first_ever:
                return self._send(500, "transient overpass error")
            if mode == "overpass_remark":
                return self._send(
                    200,
                    json.dumps({"remark": "runtime error: query timed out"}),
                    "application/json",
                )
            return self._send(
                200, json.dumps(overpass_reply(q), ensure_ascii=True), "application/json"
            )
        self._send(404, "not found")


def offline_env(extra: dict[str, str]) -> dict[str, str]:
    env = pc.env_no_pyc()
    for key in (
        "http_proxy",
        "https_proxy",
        "all_proxy",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "LANDNAV_OSM_API_BASE",
        "LANDNAV_OVERPASS_ENDPOINTS",
        "LANDNAV_FETCH_SLEEP_MS",
    ):
        env.pop(key, None)
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["no_proxy"] = "127.0.0.1,localhost"
    env["LANDNAV_FETCH_SLEEP_MS"] = "0"
    env.update(extra)
    return env


def main() -> int:
    ap = pc.add_common_args(argparse.ArgumentParser(description=__doc__))
    args = ap.parse_args()
    kit = Path(args.kit).resolve()
    root = Path(args.landnav_maps).resolve()
    if not kit.is_file():
        print(f"FAIL: landnav-kit binary not found: {kit} (pass --kit)", file=sys.stderr)
        return 2
    base_cfg = root / "areas" / "rapa_nui.json"
    if not base_cfg.is_file():
        return pc.skip("live prep parity", f"official rapa_nui area config absent: {base_cfg}")
    if not shutil.which("curl"):
        return pc.skip("live prep parity", "curl not on PATH")

    checks = pc.Checks("Live prep parity")
    with pc.work_dir(args.work, "landnav-live-prep-parity-", args.keep_work) as work:
        base_cfg_doc = json.loads(base_cfg.read_text(encoding="utf-8"))

        def write_cfg(name: str, overrides: dict) -> Path:
            area_root = work / f"mockroot_{name}"
            areas = area_root / "areas"
            areas.mkdir(parents=True)
            cfg = json.loads(json.dumps(base_cfg_doc))
            cfg["prep"] = dict(cfg.get("prep") or {})
            for key, value in overrides.items():
                if key == "prep":
                    cfg["prep"].update(value)
                else:
                    cfg[key] = value
            path = areas / "mockarea.json"
            path.write_text(
                json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8"
            )
            return path

        def fresh_dir(name: str) -> Path:
            d = work / name
            if d.exists():
                shutil.rmtree(d)
            d.mkdir(parents=True)
            return d

        def run_cli(cli_args: list[str], env_extra: dict[str, str]):
            return pc.proc(
                [str(kit), *cli_args],
                env=offline_env(env_extra),
                timeout=120,
            )

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        srv.daemon_threads = True
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{port}"
        try:
            # -------------------------------------------------- core_api retry/split/cache
            cfg_core = write_cfg(
                "core", {"prep": {"osm": "core_api", "sites": True}}
            )
            ind = fresh_dir("core_in")
            outd = fresh_dir("core_out")
            reset_state("core_success")
            env_core = {"LANDNAV_OSM_API_BASE": base + "/api/0.6/map?bbox="}
            rc, out_b, err_b = run_cli(
                [
                    "prep",
                    "--config",
                    str(cfg_core),
                    "--data-dir",
                    str(ind),
                    "--out-dir",
                    str(outd),
                    "--only",
                    "osm",
                ],
                env_core,
            )
            reqs = snapshot_requests()
            with LOCK:
                counts = dict(STATE["counts"])
            out_text = out_b.decode("utf-8", "replace")
            core_fatal = not checks.check(
                "live prep core_api retry/split fetch exits 0",
                rc == 0
                and len(reqs) == 31
                and counts.get(tile_key(BASES[0])) == 3
                and counts.get(tile_key(BASES[1])) == 1
                and all(counts.get(k) == 1 for k in CHILDREN)
                and "osm api: 56 nodes, 28 ways" in out_text,
                f"exit={rc}, requests={len(reqs)}, "
                f"retries_first_tile={counts.get(tile_key(BASES[0]), 0)}, "
                f"split_children={sum(counts.get(k, 0) == 1 for k in CHILDREN)}/4"
                + (f", err={pc.short(err_b)}" if err_b else ""),
            )
            if not core_fatal:
                counts_ok = True
                for name, want in [
                    ("os_lines.json", 28),
                    ("os_places.json", 28),
                    ("os_peaks.json", 28),
                    ("os_water.json", 0),
                    ("os_sites.json", 0),
                ]:
                    p = outd / name
                    try:
                        got = len(json.loads(p.read_text(encoding="utf-8"))["elements"])
                    except Exception:
                        got = -1
                    counts_ok = counts_ok and got == want
                checks.check(
                    "live prep core_api caches/split XML exact",
                    counts_ok
                    and not (outd / f"osm_api_{tile_key(BASES[1])}.xml").exists()
                    and all((outd / f"osm_api_{k}.xml").exists() for k in CHILDREN),
                    "lines/places/peaks=28 elements, water/sites=0, 4 child XMLs cached",
                )
                rc2, out2_b, err2_b = run_cli(
                    [
                        "prep",
                        "--config",
                        str(cfg_core),
                        "--data-dir",
                        str(ind),
                        "--out-dir",
                        str(outd),
                        "--only",
                        "osm",
                    ],
                    env_core,
                )
                checks.check(
                    "live prep core_api cache rerun makes zero requests",
                    rc2 == 0 and len(snapshot_requests()) == 31,
                    f"exit={rc2}, requests={len(snapshot_requests())}"
                    + (f", err={pc.short(err2_b)}" if err2_b else ""),
                )

            # -------------------------------------------------- overpass fallback/retry/replay
            cfg_op = write_cfg(
                "overpass",
                {
                    "prep": {
                        "osm": "overpass",
                        "split_queries": True,
                        "railway": False,
                        "veg_tags": ["landuse=forest", "natural=wood"],
                        "sites": True,
                    }
                },
            )
            ind2 = fresh_dir("op_in")
            outd2 = fresh_dir("op_out")
            reset_state("overpass_success")
            env_op = {"LANDNAV_OVERPASS_ENDPOINTS": base + "/ep1," + base + "/ep2"}
            rc, out_b, err_b = run_cli(
                [
                    "prep",
                    "--config",
                    str(cfg_op),
                    "--data-dir",
                    str(ind2),
                    "--out-dir",
                    str(outd2),
                    "--only",
                    "osm",
                ],
                env_op,
            )
            reqs = snapshot_requests()
            ep1 = [r for r in reqs if r[1].startswith("/ep1")]
            ep2 = [r for r in reqs if r[1].startswith("/ep2")]
            part_files = sorted(
                f
                for f in os.listdir(outd2)
                if f.startswith("os_") and f.endswith(".json") and f.count("_") == 3
            )
            spacing_ok = True
            for fname in part_files:
                text = (outd2 / fname).read_text(encoding="utf-8")
                obj = json.loads(text)
                if text != json.dumps(obj, ensure_ascii=True, separators=(", ", ": ")):
                    spacing_ok = False
                    break
            layer_counts_ok = True
            for layer in ["lines", "water", "veg", "buildings", "places", "peaks", "sites"]:
                try:
                    n = len(
                        json.loads((outd2 / f"os_{layer}.json").read_text(encoding="utf-8"))[
                            "elements"
                        ]
                    )
                except Exception:
                    n = -1
                layer_counts_ok = layer_counts_ok and n == 2
            op_fatal = not checks.check(
                "live prep overpass endpoint fallback/retry/split/dedupe",
                rc == 0
                and len(ep1) == 22
                and len(ep2) == 12
                and len(part_files) == 11
                and spacing_ok
                and layer_counts_ok,
                f"exit={rc}, ep1={len(ep1)}, ep2={len(ep2)}, parts={len(part_files)}, "
                f"part_json_spacing={'exact' if spacing_ok else 'DIFF'}, layers_dedupe=2"
                + (f", err={pc.short(err_b)}" if err_b else ""),
            )
            if not op_fatal:
                for layer in ["lines", "water", "veg", "buildings", "places", "peaks", "sites"]:
                    (outd2 / f"os_{layer}.json").unlink(missing_ok=True)
                reset_state("overpass_success")
                env_dead = {"LANDNAV_OVERPASS_ENDPOINTS": "http://127.0.0.1:1/dead"}
                rc_r, out_rb, err_rb = run_cli(
                    [
                        "prep",
                        "--config",
                        str(cfg_op),
                        "--data-dir",
                        str(outd2),
                        "--out-dir",
                        str(outd2),
                        "--only",
                        "osm",
                    ],
                    env_dead,
                )
                checks.check(
                    "live prep overpass part-cache replay offline",
                    rc_r == 0 and len(snapshot_requests()) == 0,
                    f"exit={rc_r}, requests={len(snapshot_requests())}"
                    + (f", err={pc.short(err_rb)}" if err_rb else ""),
                )

            # -------------------------------------------------- overpass+core_api fallback
            cfg_fb = write_cfg(
                "fallback",
                {
                    "prep": {
                        "osm": "overpass+core_api",
                        "split_queries": True,
                        "railway": False,
                        "veg_tags": ["landuse=forest"],
                        "sites": True,
                    }
                },
            )
            ind3 = fresh_dir("fb_in")
            outd3 = fresh_dir("fb_out")
            reset_state("overpass_fallback")
            env_fb = {
                "LANDNAV_OVERPASS_ENDPOINTS": base + "/ep1," + base + "/ep2",
                "LANDNAV_OSM_API_BASE": base + "/api/0.6/map?bbox=",
            }
            rc, out_b, err_b = run_cli(
                [
                    "prep",
                    "--config",
                    str(cfg_fb),
                    "--data-dir",
                    str(ind3),
                    "--out-dir",
                    str(outd3),
                    "--only",
                    "osm",
                ],
                env_fb,
            )
            reqs = snapshot_requests()
            posts = [r for r in reqs if r[0] == "POST"]
            gets = [r for r in reqs if r[0] == "GET"]
            fb_counts_ok = True
            for name in ["os_lines.json", "os_places.json", "os_peaks.json"]:
                try:
                    n = len(
                        json.loads((outd3 / name).read_text(encoding="utf-8"))["elements"]
                    )
                except Exception:
                    n = -1
                fb_counts_ok = fb_counts_ok and n == 25
            checks.check(
                "live prep overpass+core_api fallback",
                rc == 0
                and "Overpass unavailable" in out_b.decode("utf-8", "replace")
                and len(posts) > 0
                and len(gets) == 25
                and fb_counts_ok,
                f"exit={rc}, posts={len(posts)}, core_tile_requests={len(gets)}, "
                f"core_elements={25 if fb_counts_ok else 'DIFF'}"
                + (f", err={pc.short(err_b)}" if err_b else ""),
            )

            # -------------------------------------------------- hard failure and remark paths
            ind4 = fresh_dir("fail_in")
            outd4 = fresh_dir("fail_out")
            reset_state("overpass_fail")
            rc, out_b, err_b = run_cli(
                [
                    "prep",
                    "--config",
                    str(cfg_op),
                    "--data-dir",
                    str(ind4),
                    "--out-dir",
                    str(outd4),
                    "--only",
                    "osm",
                ],
                env_op,
            )
            err_text = err_b.decode("utf-8", "replace")
            checks.check(
                "live prep overpass hard failure exits 1",
                rc == 1 and "Overpass failed for lines part 0" in err_text,
                f"exit={rc}, error={err_text.strip()!r}",
            )

            ind5 = fresh_dir("remark_in")
            outd5 = fresh_dir("remark_out")
            reset_state("overpass_remark")
            rc, out_b, err_b = run_cli(
                [
                    "prep",
                    "--config",
                    str(cfg_op),
                    "--data-dir",
                    str(ind5),
                    "--out-dir",
                    str(outd5),
                    "--only",
                    "osm",
                ],
                env_op,
            )
            out_text = out_b.decode("utf-8", "replace")
            checks.check(
                "live prep overpass remark error retried/fails",
                rc == 1 and "retry: Overpass: runtime error" in out_text,
                f"exit={rc}, retry_logged={'retry: Overpass: runtime error' in out_text}",
            )
        finally:
            srv.shutdown()
            srv.server_close()

    return checks.finish()


if __name__ == "__main__":
    sys.exit(main())
