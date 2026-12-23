#!/usr/bin/env python3
"""`landnav-kit fetch-arcgis` parity gate against the official Rust binary.

Starts a local 127.0.0.1-only mock ArcGIS FeatureServer (Python stdlib) and compares
official vs Blood exit codes, stdout, normalized error messages, output GeoJSON bytes and
every request path/query string for:

* single-page success;
* 2500-feature pagination over 3 pages, alternating `exceededTransferLimit` between the
  page top level and `properties`;
* duplicate-first-feature offset refusal;
* ArcGIS `error` object, non-JSON body, missing `features` field, HTTP 500 and empty page;
* truncation after the 100-page cap;
* trailing-slash URL handling and zero/negative bbox query formatting.

No external network is used; all URLs point at the local mock server and proxy variables
are cleared for the child processes. Skips cleanly when the official binary is absent.
"""
from __future__ import annotations

import argparse
import http.server
import json
import os
import threading
import urllib.parse
from pathlib import Path

import sys

sys.dont_write_bytecode = True
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import parity_common as pc  # noqa: E402


def norm_error(text: bytes | str) -> str:
    s = text.decode("utf-8", "replace") if isinstance(text, bytes) else text
    return s.replace("Error: ", "error: ", 1).strip()


class State:
    mode = "ok"
    log: list[tuple[str, str, str, str]] = []
    lock = threading.Lock()


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):  # silence request logging
        pass

    def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parts = urllib.parse.urlsplit(self.path)
        qs = urllib.parse.parse_qs(parts.query, keep_blank_values=True)
        with State.lock:
            State.log.append(
                (
                    parts.path,
                    parts.query,
                    self.headers.get("User-Agent", ""),
                    self.headers.get("Accept", ""),
                )
            )
            mode = State.mode
            request_no = len(State.log)
        code = 200
        if mode == "ok":
            body = json.dumps(
                {
                    "type": "FeatureCollection",
                    "features": [
                        {"type": "Feature", "properties": {"a": 1}, "geometry": None}
                    ],
                },
                separators=(",", ":"),
            ).encode()
        elif mode == "paged":
            total = 2500
            off = int(qs.get("resultOffset", ["0"])[0])
            cnt = int(qs.get("resultRecordCount", [str(total)])[0])
            end = min(total, off + min(cnt, 1000))
            feats = [
                {
                    "type": "Feature",
                    "id": i,
                    "properties": {"idx": i},
                    "geometry": {"type": "Point", "coordinates": [-104.0 + i * 1e-5, 44.0]},
                }
                for i in range(off, end)
            ]
            page: dict = {}
            exceeded = end < total
            if (off // 1000) % 2 == 0:
                page["exceededTransferLimit"] = exceeded
            else:
                page["properties"] = {"exceededTransferLimit": exceeded}
            page["features"] = feats
            body = json.dumps(page, separators=(",", ":")).encode()
        elif mode == "dup":
            off = int(qs.get("resultOffset", ["0"])[0])
            if off == 0:
                feats = [
                    {"type": "Feature", "id": 1, "properties": {"a": 1}},
                    {"type": "Feature", "id": 2, "properties": {"a": 2}},
                ]
            else:
                feats = [
                    {"type": "Feature", "id": 1, "properties": {"a": 1}},
                    {"type": "Feature", "id": 3, "properties": {"a": 3}},
                ]
            body = json.dumps(
                {"exceededTransferLimit": True, "features": feats},
                separators=(",", ":"),
            ).encode()
        elif mode == "err":
            body = b'{"error":{"code":400,"message":"bad"}}'
        elif mode == "html":
            body = b"<html>nope</html>"
        elif mode == "nofeat":
            body = b'{"b":1,"a":2}'
        elif mode == "status500":
            body = b'{"error":"server"}'
            code = 500
        elif mode == "empty":
            body = b'{"features":[]}'
        elif mode == "trunc":
            n = request_no
            body = json.dumps(
                {
                    "exceededTransferLimit": True,
                    "features": [
                        {
                            "type": "Feature",
                            "id": n,
                            "properties": {"n": n},
                            "geometry": None,
                        }
                    ],
                },
                separators=(",", ":"),
            ).encode()
        else:  # pragma: no cover - internal guard
            body = b"{}"
            code = 404
        self._send(code, body)


def offline_env() -> dict[str, str]:
    env = pc.env_no_pyc()
    for key in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        env.pop(key, None)
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["no_proxy"] = "127.0.0.1,localhost"
    return env


def main() -> int:
    ap = pc.add_common_args(argparse.ArgumentParser(description=__doc__))
    args = ap.parse_args()
    kit = Path(args.kit).resolve()
    root = Path(args.landnav_maps).resolve()
    if not kit.is_file():
        print(f"FAIL: landnav-kit binary not found: {kit} (pass --kit)", file=sys.stderr)
        return 2
    official = root / "target" / "release" / "landnav"
    if not official.is_file():
        return pc.skip("ArcGIS parity", f"official Rust landnav binary absent: {official}")

    env = offline_env()
    checks = pc.Checks("ArcGIS parity")
    with pc.work_dir(args.work, "landnav-arcgis-parity-", args.keep_work) as work:
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = srv.server_address[1]
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"
        url = base + "/FeatureServer/0/"
        default_bbox = ["-104.787", "44.532", "-104.648", "44.649"]

        def run(binary: str, mode: str, out: Path, bbox=None, target_url=url):
            with State.lock:
                State.mode = mode
                State.log = []
            if out.exists():
                out.unlink()
            cmd = [
                binary,
                "fetch-arcgis",
                target_url,
                *(bbox or default_bbox),
                str(out),
            ]
            if binary == str(kit):
                cmd += ["--root", str(root)]
            rc, stdout, stderr = pc.proc(cmd, env=env, timeout=120)
            data = out.read_bytes() if out.exists() else None
            with State.lock:
                log = list(State.log)
            return {
                "rc": rc,
                "stdout": stdout.decode("utf-8", "replace"),
                "stderr": stderr.decode("utf-8", "replace"),
                "data": data,
                "log": log,
            }

        expected = {
            "ok": (0, 1),
            "paged": (0, 3),
            "dup": (1, 2),
            "err": (1, 1),
            "html": (1, 1),
            "nofeat": (1, 1),
            "status500": (1, 1),
            "empty": (0, 1),
            "trunc": (1, 100),
        }
        try:
            for mode, (want_rc, want_reqs) in expected.items():
                out = work / "out.geojson"
                o = run(str(official), mode, out)
                b = run(str(kit), mode, out)
                log_ok = (
                    len(o["log"]) == len(b["log"]) == want_reqs
                    and [x[0] for x in o["log"]] == [x[0] for x in b["log"]]
                    and [x[1] for x in o["log"]] == [x[1] for x in b["log"]]
                    and all(x[0] == "/FeatureServer/0/query" for x in b["log"])
                )
                file_ok = o["data"] == b["data"]
                cond = (
                    o["rc"] == b["rc"] == want_rc
                    and o["stdout"] == b["stdout"]
                    and norm_error(o["stderr"]) == norm_error(b["stderr"])
                    and file_ok
                    and log_ok
                )
                extra = ""
                if mode == "paged":
                    doc = json.loads(b["data"]) if b["data"] else {}
                    nfeat = len(doc.get("features", []))
                    cond = cond and nfeat == 2500 and doc.get("name") == "out"
                    extra = f", features={nfeat}, pages={len(b['log'])}"
                elif mode == "empty":
                    doc = json.loads(b["data"]) if b["data"] else {}
                    nfeat = len(doc.get("features", []))
                    cond = cond and nfeat == 0
                    extra = f", features={nfeat}"
                elif mode == "trunc":
                    cond = cond and "truncated after 100 pages" in norm_error(b["stderr"])
                    extra = ", 100-page cap exact"
                elif mode == "dup":
                    cond = cond and "ignored resultOffset" in norm_error(b["stderr"])
                elif mode == "err":
                    cond = cond and "ArcGIS query failed" in norm_error(b["stderr"])
                elif mode == "html":
                    cond = cond and "not valid JSON" in norm_error(b["stderr"])
                elif mode == "nofeat":
                    cond = cond and "no features array" in norm_error(b["stderr"])
                elif mode == "status500":
                    cond = cond and "status code 500" in norm_error(b["stderr"])
                detail = (
                    f"exit {o['rc']}/{b['rc']}, requests {len(o['log'])}/{len(b['log'])} "
                    f"(query={'exact' if log_ok else 'DIFF'}), "
                    f"stdout={'exact' if o['stdout'] == b['stdout'] else 'DIFF'}, "
                    f"stderr={'exact' if norm_error(o['stderr']) == norm_error(b['stderr']) else 'DIFF'}, "
                    f"file={'exact' if file_ok else 'DIFF'}"
                    + extra
                )
                checks.check(f"fetch-arcgis {mode}", bool(cond), detail)

            # Trailing slash, zero bbox and URL without trailing slash.
            out = work / "zero.geojson"
            url_noslash = base + "/FeatureServer/0"
            o = run(str(official), "ok", out, bbox=["0", "0", "1", "1"], target_url=url_noslash)
            b = run(str(kit), "ok", out, bbox=["0", "0", "1", "1"], target_url=url_noslash)
            q_ok = (
                len(o["log"]) == len(b["log"]) == 1
                and o["log"][0][0] == b["log"][0][0] == "/FeatureServer/0/query"
                and o["log"][0][1] == b["log"][0][1]
                and "geometry=0%2C0%2C1%2C1" in b["log"][0][1]
            )
            checks.check(
                "fetch-arcgis URL/zero bbox query formatting",
                o["rc"] == b["rc"] == 0
                and o["data"] == b["data"]
                and o["stdout"] == b["stdout"]
                and q_ok,
                f"exit {o['rc']}/{b['rc']}, query={'exact' if q_ok else 'DIFF'}, "
                f"geometry={b['log'][0][1] if b['log'] else 'none'}",
            )
            all_local = all(
                entry[0].startswith("/FeatureServer/0/")
                for entry in (o["log"] + b["log"])
            )
            headers_ok = (
                len(o["log"]) == len(b["log"]) == 1
                and o["log"][0][2:4] == b["log"][0][2:4] == ("landnav-maps/1.0", "*/*")
            )
            checks.check(
                "fetch-arcgis only contacted local mock server",
                all_local and headers_ok,
                f"user-agent={b['log'][0][2] if b['log'] else 'none'}, "
                f"accept={b['log'][0][3] if b['log'] else 'none'}",
            )
        finally:
            srv.shutdown()
            srv.server_close()

    return checks.finish()


if __name__ == "__main__":
    sys.exit(main())
