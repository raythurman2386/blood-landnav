#!/usr/bin/env python3
"""Parity gate for the pure-Blood QA stack (provenance, catalog, OSM QA).

Compares `landnav-kit provenance|catalog|qa` against the official
`landnav-maps/scripts/{provenance,sheet_catalog,osm_qa}.py` on a read-only
`landnav-maps` checkout.  The official Python modules are imported read-only at
runtime to generate expectations; no scratch oracles are stored in this repo.
All temporary repositories/outputs live under `--work` (auto-removed).

Usage:
  python3 tools/parity/qa.py --kit /tmp/opencode/bin/landnav-kit \\
      --landnav-maps /mnt/development/landnav-maps
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import io
import json
import shutil
import sys
import tempfile
import unittest.mock as mock
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import parity_common as pc  # noqa: E402


def main() -> int:
    ap = pc.add_common_args(argparse.ArgumentParser(description=__doc__))
    args = ap.parse_args()
    kit = Path(args.kit).resolve()
    root = Path(args.landnav_maps).resolve()
    if not kit.is_file():
        print(f"FAIL: landnav-kit binary not found: {kit} (pass --kit)", file=sys.stderr)
        return 2
    needed = [
        root / "areas",
        root / "scripts" / "area_config.py",
        root / "scripts" / "provenance.py",
        root / "scripts" / "sheet_catalog.py",
        root / "scripts" / "osm_qa.py",
        root / "config" / "sources_registry.json",
    ]
    if not all(p.exists() for p in needed):
        return pc.skip("QA parity", f"landnav-maps checkout/official scripts absent under {root}")

    scripts = root / "scripts"
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    import area_config  # type: ignore
    import osm_qa as official_osm_qa  # type: ignore
    import provenance as official_provenance  # type: ignore
    import sheet_catalog  # type: ignore

    checks = pc.Checks("QA parity")
    with pc.work_dir(args.work, "landnav-qa-parity-", args.keep_work) as work:
        # ------------------------------------------------------------ provenance
        slugs = sorted(p.stem for p in (root / "areas").glob("*.json"))
        prov_kits: dict[str, bytes] = {}

        def prov_task(slug: str):
            rc_o, out_o, err_o = pc.proc(
                [sys.executable, str(scripts / "provenance.py"), "show", slug], cwd=root
            )
            rc_k, out_k, err_k = pc.proc(
                [str(kit), "provenance", "show", slug, "--root", str(root)]
            )
            return slug, rc_o, out_o, err_o, rc_k, out_k, err_k

        with ThreadPoolExecutor(max_workers=8) as ex:
            prov_results = list(ex.map(prov_task, slugs))
        bad = []
        for slug, rc_o, out_o, err_o, rc_k, out_k, err_k in prov_results:
            prov_kits[slug] = out_k
            if rc_o != 0 or rc_k != 0 or out_o != out_k:
                bad.append(slug)
        pc.report_list("provenance show", bad)
        checks.check(
            "provenance show all configs byte-exact",
            not bad,
            f"{len(slugs) - len(bad)}/{len(slugs)} configs",
        )

        for sub in ("check-all", "summary"):
            rc_o, out_o, err_o = pc.proc(
                [sys.executable, str(scripts / "provenance.py"), sub], cwd=root
            )
            rc_k, out_k, err_k = pc.proc(
                [str(kit), "provenance", sub, "--root", str(root)]
            )
            checks.check(
                f"provenance {sub} byte/exit exact",
                rc_o == rc_k and out_o == out_k,
                f"bytes={'exact' if out_o == out_k else 'DIFF'}, exit {rc_o}/{rc_k}",
            )

        kansas = json.loads(prov_kits.get("kansas_city", b"{}").decode("utf-8"))
        checks.check(
            "provenance kansas_city blocked (3 unknown sources)",
            kansas.get("publishable") is False and len(kansas.get("blocking", [])) == 3,
            f"publishable={kansas.get('publishable')}, blocking={len(kansas.get('blocking', []))}",
        )

        with tempfile.TemporaryDirectory(prefix="qa-prov-") as tmp:
            temp_root = Path(tmp)
            (temp_root / "areas").mkdir()
            (temp_root / "config").mkdir()
            shutil.copy(
                root / "config" / "sources_registry.json",
                temp_root / "config" / "sources_registry.json",
            )
            raw = json.loads((root / "areas" / "rapa_nui.json").read_text())
            raw["layers"].append(["Maxar Open Data", "maxar_open_data.geojson"])
            (temp_root / "areas" / "maxar_demo.json").write_text(
                json.dumps(raw, indent=2) + "\n"
            )
            old_globals = (
                area_config.AREAS_DIR,
                official_provenance.REGISTRY_PATH,
                official_provenance.REPO_ROOT,
            )
            try:
                area_config.AREAS_DIR = temp_root / "areas"
                official_provenance.REGISTRY_PATH = (
                    temp_root / "config" / "sources_registry.json"
                )
                official_provenance.REPO_ROOT = temp_root
                cfg = area_config.load("maxar_demo", repo_root=temp_root)
                blocking = official_provenance.validate_for_publish(cfg)
                expected_payload = {
                    "slug": "maxar_demo",
                    **official_provenance.sheet_provenance(cfg),
                    "publishable": not blocking,
                    "blocking": blocking,
                }
                want_show = (
                    json.dumps(expected_payload, indent=2, ensure_ascii=False) + "\n"
                ).encode()
                rc_k, out_k, err_k = pc.proc(
                    [
                        str(kit),
                        "provenance",
                        "show",
                        "maxar_demo",
                        "--root",
                        str(temp_root),
                    ]
                )
                checks.check(
                    "provenance synthetic maxar show byte-exact (blocked)",
                    rc_k == 0 and out_k == want_show,
                    f"{len(want_show)} bytes",
                )
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc_check_o = official_provenance._cmd_check_all(None)
                rc_k2, out_k2, err_k2 = pc.proc(
                    [
                        str(kit),
                        "provenance",
                        "check-all",
                        "--root",
                        str(temp_root),
                    ]
                )
                checks.check(
                    "provenance synthetic check-all blocked byte/exit exact",
                    rc_k2 == rc_check_o and out_k2 == buf.getvalue().encode(),
                    f"exit {rc_check_o}/{rc_k2}",
                )
            finally:
                (
                    area_config.AREAS_DIR,
                    official_provenance.REGISTRY_PATH,
                    official_provenance.REPO_ROOT,
                ) = old_globals

        # ------------------------------------------------------------ catalog
        def run_kit(*cmd_args):
            return pc.proc([str(kit), *cmd_args], cwd=root)

        def official_catalog_outputs():
            catalog = sheet_catalog.build_catalog(root)
            expected_json = sheet_catalog.dumps_catalog(catalog).encode()
            expected_summary = (sheet_catalog.format_summary(catalog) + "\n").encode()
            errors = list(sheet_catalog.check_catalog(catalog, root))
            counts = catalog.get("counts", {})
            expected_check = ""
            if not errors:
                expected_check = (
                    f"catalog check passed: {counts.get('total')} sheets "
                    f"({counts.get('public')} public, "
                    f"{counts.get('off_storefront')} off-storefront, "
                    f"{counts.get('prototype')} prototype)\n"
                ).encode()
            return expected_json, expected_summary, expected_check, errors

        with ThreadPoolExecutor(max_workers=4) as ex:
            f_off = ex.submit(official_catalog_outputs)
            f_json = ex.submit(run_kit, "catalog", "--json", "--root", str(root))
            f_sum = ex.submit(run_kit, "catalog", "--root", str(root))
            f_chk = ex.submit(run_kit, "catalog", "--check", "--root", str(root))
            exp_json, exp_summary, exp_check, errors = f_off.result()
            rc_j, out_j, err_j = f_json.result()
            rc_s, out_s, err_s = f_sum.result()
            rc_c, out_c, err_c = f_chk.result()

        checks.check(
            "catalog --json byte/exit exact (all sheets)",
            rc_j == 0 and out_j == exp_json,
            f"{len(exp_json)} bytes",
        )
        checks.check(
            "catalog human summary byte/exit exact",
            rc_s == 0 and out_s == exp_summary,
            f"{len(exp_summary)} bytes",
        )
        checks.check(
            "catalog --check byte/exit exact",
            not errors and rc_c == 0 and out_c == exp_check,
            f"official_errors={len(errors)}, exit {rc_c}",
        )

        slade_raw = json.loads((root / "areas" / "slade.json").read_text())

        def write_raw_area(dest: Path, mutate=None) -> None:
            raw = copy.deepcopy(slade_raw)
            raw["project"] = "demo.rgis"
            if mutate:
                mutate(raw)
            (dest / "areas").mkdir(parents=True, exist_ok=True)
            (dest / "areas" / "demo.json").write_text(
                json.dumps(raw, indent=2) + "\n"
            )

        def run_official_catalog(case_root: Path, mode: str):
            return pc.proc(
                [
                    sys.executable,
                    str(scripts / "sheet_catalog.py"),
                    mode,
                    "--repo-root",
                    str(case_root),
                ],
                cwd=root,
            )

        def temp_catalog_case(
            name: str,
            setup,
            *,
            check_stdout: bool,
            forbid_path: bool = False,
        ):
            with tempfile.TemporaryDirectory(prefix=f"qa-cat-{name}-") as tmp:
                case_root = Path(tmp)
                setup(case_root)
                rc_oj, out_oj, err_oj = run_official_catalog(case_root, "--json")
                rc_kj, out_kj, err_kj = run_kit(
                    "catalog", "--json", "--root", str(case_root)
                )
                json_ok = rc_oj == rc_kj and out_oj == out_kj
                if forbid_path:
                    json_ok = json_ok and str(case_root.resolve()).encode() not in out_kj
                checks.check(
                    f"catalog {name} JSON exact",
                    json_ok,
                    f"{len(out_oj)} bytes, exit {rc_oj}/{rc_kj}",
                )
                rc_oc, out_oc, err_oc = run_official_catalog(case_root, "--check")
                rc_kc, out_kc, err_kc = run_kit(
                    "catalog", "--check", "--root", str(case_root)
                )
                check_ok = rc_oc == rc_kc
                if check_stdout:
                    check_ok = check_ok and out_oc == out_kc
                if forbid_path:
                    check_ok = check_ok and str(case_root.resolve()).encode() not in out_kc
                checks.check(
                    f"catalog {name} --check {'byte/' if check_stdout else ''}exit exact",
                    check_ok,
                    f"exit {rc_oc}/{rc_kc}"
                    + (f", {len(out_oc)} bytes" if check_stdout else ""),
                )

        def setup_partial(case_root: Path):
            def mutate(raw):
                raw["storefront"] = {"public": True}
                raw["prototype"] = False

            write_raw_area(case_root, mutate)
            (case_root / "projects").mkdir()
            (case_root / "projects" / "demo.rgis").write_text(
                json.dumps(
                    {
                        "maps": [
                            {"layers": [{"name": "Relief"}, {"name": "Water"}]},
                            {"layers": [{"name": "Ignored"}]},
                        ]
                    },
                    indent=2,
                )
                + "\n"
            )
            (case_root / "dist" / "web" / "demo").mkdir(parents=True)
            (case_root / "dist" / "web" / "demo" / "index.html").write_text("ok")

        temp_catalog_case("partial temp repo", setup_partial, check_stdout=True)

        def setup_broken_registry(case_root: Path):
            write_raw_area(case_root)
            (case_root / "config").mkdir()
            (case_root / "config" / "sources_registry.json").write_text(
                '{"sources": []}\n'
            )

        temp_catalog_case(
            "broken registry",
            setup_broken_registry,
            check_stdout=False,
            forbid_path=True,
        )

        def setup_lfs(case_root: Path):
            write_raw_area(case_root)
            (case_root / "projects").mkdir()
            (case_root / "projects" / "demo.rgis").write_text(
                "version https://git-lfs.github.com/spec/v1\n"
                + "oid sha256:"
                + "a" * 64
                + "\n"
                + "size 12345\n"
            )

        temp_catalog_case("Git LFS pointer fallback", setup_lfs, check_stdout=True)

        # ------------------------------------------------------------ OSM/vector QA
        qa_root = root / "dist" / "qa"
        if not qa_root.is_dir():
            print("SKIP: OSM QA parity: dist/qa absent")
        else:
            qa_slugs = sorted(p.name for p in qa_root.iterdir() if p.is_dir())

            def qa_task(slug: str):
                out_off = work / "qa-official"
                out_kit = work / "qa-kit"
                rc_o, out_o, err_o = pc.proc(
                    [
                        sys.executable,
                        str(scripts / "osm_qa.py"),
                        slug,
                        "--out",
                        str(out_off),
                        "--json",
                    ],
                    cwd=root,
                )
                rc_k, out_k, err_k = pc.proc(
                    [
                        str(kit),
                        "qa",
                        slug,
                        "--root",
                        str(root),
                        "--out",
                        str(out_kit),
                        "--json",
                    ]
                )
                return (
                    slug,
                    rc_o,
                    out_o,
                    err_o,
                    rc_k,
                    out_k,
                    err_k,
                    out_off,
                    out_kit,
                )

            with ThreadPoolExecutor(max_workers=8) as ex:
                qa_results = list(ex.map(qa_task, qa_slugs))
            fresh_bad = []
            file_bad = []
            committed_exact = 0
            stale = []
            for slug, rc_o, out_o, err_o, rc_k, out_k, err_k, out_off, out_kit in qa_results:
                if rc_o != 0 or rc_k != 0 or out_o != out_k:
                    fresh_bad.append(slug)
                off_file = out_off / slug / "osm_qa.json"
                kit_file = out_kit / slug / "osm_qa.json"
                if (
                    not off_file.is_file()
                    or off_file.read_bytes() != out_o
                    or not kit_file.is_file()
                    or kit_file.read_bytes() != out_k
                ):
                    file_bad.append(slug)
                committed = qa_root / slug / "osm_qa.json"
                if not committed.is_file() or committed.read_bytes() != out_o:
                    stale.append(slug)
                else:
                    committed_exact += 1
            pc.report_list("osm_qa fresh", fresh_bad)
            checks.check(
                "osm_qa fresh official report byte-exact (all slugs)",
                not fresh_bad,
                f"{len(qa_slugs) - len(fresh_bad)}/{len(qa_slugs)} slugs",
            )
            checks.check(
                "osm_qa written report file equals stdout JSON",
                not file_bad,
                f"{len(qa_slugs) - len(file_bad)}/{len(qa_slugs)} slugs",
            )
            expected_stale = set(stale) - {"mount_everest"}
            pc.report_list("osm_qa committed unexpected diffs", sorted(expected_stale))
            checks.check(
                "osm_qa committed dist/qa reports byte-exact",
                not expected_stale,
                f"{committed_exact}/{len(qa_slugs)}"
                + (
                    f" (known stale: {', '.join(sorted(set(stale) & {'mount_everest'}))})"
                    if "mount_everest" in stale
                    else ""
                ),
            )

            # missing-GDAL path matches official build_report with GDAL unavailable
            with mock.patch.object(official_osm_qa.shutil, "which", return_value=None):
                expected_nogdal = official_osm_qa.render_report(
                    official_osm_qa.build_report("stone_mountain", root=root)
                ).encode()
            rc_k, out_k, err_k = pc.proc(
                [
                    str(kit),
                    "qa",
                    "stone_mountain",
                    "--root",
                    str(root),
                    "--out",
                    str(work / "qa-nogdal"),
                    "--json",
                    "--no-gdal",
                ]
            )
            checks.check(
                "osm_qa missing-GDAL graceful path byte-exact",
                rc_k == 0 and out_k == expected_nogdal,
                f"{len(expected_nogdal)} bytes",
            )

            empty = work / "qa-empty-data"
            empty.mkdir()
            rc_k, out_k, err_k = pc.proc(
                [
                    str(kit),
                    "qa",
                    "stone_mountain",
                    "--root",
                    str(root),
                    "--data-dir",
                    str(empty),
                    "--out",
                    str(work / "qa-empty"),
                    "--json",
                    "--strict",
                ]
            )
            try:
                empty_report = json.loads(out_k)
                missing = empty_report["summary"]["missing_layers"]
            except Exception:
                missing = None
            checks.check(
                "osm_qa --strict fails on empty data dir without path leak",
                rc_k == 1
                and missing == 12
                and str(empty).encode() not in out_k,
                f"exit={rc_k}, missing_layers={missing}",
            )

            base_cfg = json.loads((root / "areas" / "slade.json").read_text())
            base_cfg["name"] = "Synthetic"
            base_cfg["title"] = "SYNTHETIC"
            base_cfg["layout"] = "Synthetic"
            base_cfg["declination"] = {"asset": "d.png", "gm_text": "G-M ANGLE"}
            base_cfg["credit"] = "Terrain: {terrain}"
            base_cfg["storefront"] = {"public": True}
            base_cfg["prototype"] = False
            base_cfg["labels"] = {}
            base_cfg["label_profile"] = "classic"
            base_cfg["label_classes"] = {}

            def synthetic_case(name: str, cfg_raw: dict, files: dict[str, str]):
                with tempfile.TemporaryDirectory(prefix=f"qa-{name}-") as tmp:
                    temp_root = Path(tmp)
                    (temp_root / "areas").mkdir()
                    (temp_root / "config").mkdir()
                    data = temp_root / "data"
                    data.mkdir()
                    shutil.copy(
                        root / "config" / "sources_registry.json",
                        temp_root / "config" / "sources_registry.json",
                    )
                    for fname, text in files.items():
                        (data / fname).write_text(text)
                    (temp_root / "areas" / f"{name}.json").write_text(
                        json.dumps(cfg_raw, indent=2) + "\n"
                    )
                    cfg = area_config.load(name, repo_root=temp_root)
                    expected = official_osm_qa.render_report(
                        official_osm_qa.build_report(
                            cfg, data_dir=data, root=temp_root
                        )
                    ).encode()
                    rc_k, out_k, err_k = pc.proc(
                        [
                            str(kit),
                            "qa",
                            name,
                            "--root",
                            str(temp_root),
                            "--data-dir",
                            str(data),
                            "--out",
                            str(temp_root / "qaout"),
                            "--json",
                            "--strict",
                        ]
                    )
                    checks.check(
                        f"osm_qa synthetic {name} report/exit exact",
                        out_k == expected and rc_k == 1,
                        f"exit={rc_k}, {len(expected)} bytes",
                    )
                    return rc_k

            fc = {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {"name": "Alpha"},
                        "geometry": {"type": "Point", "coordinates": [1.0, 2.0]},
                    },
                    {
                        "type": "Feature",
                        "properties": {"name": "BadLon"},
                        "geometry": {"type": "Point", "coordinates": [200.0, 10.0]},
                    },
                    {
                        "type": "Feature",
                        "properties": {"name": "BadLat"},
                        "geometry": {"type": "Point", "coordinates": [10.0, 95.0]},
                    },
                    {
                        "type": "Feature",
                        "properties": {"name": "NoGeom"},
                        "geometry": None,
                    },
                    {
                        "type": "Feature",
                        "properties": {"name": "EmptyLine"},
                        "geometry": {"type": "LineString", "coordinates": []},
                    },
                    {
                        "type": "Feature",
                        "properties": {"name": "Alpha"},
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [[0.0, 0.0], [1.0, 1.0]],
                        },
                    },
                ],
            }
            cfg1 = copy.deepcopy(base_cfg)
            cfg1["layers"] = [
                ["Relief", "dem_wgs84.tif"],
                ["Places", "places.geojson"],
                ["Missing Layer", "missing.geojson"],
            ]
            synthetic_case(
                "synthetic_places", cfg1, {"places.geojson": json.dumps(fc)}
            )
            zero = {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {},
                        "geometry": {"type": "Point", "coordinates": [0.0, 0.0]},
                    }
                ],
            }
            cfg2 = copy.deepcopy(base_cfg)
            cfg2["layers"] = [
                ["Relief", "dem_wgs84.tif"],
                ["Places", "places.geojson"],
            ]
            synthetic_case(
                "synthetic_zero_names", cfg2, {"places.geojson": json.dumps(zero)}
            )

    return checks.finish()


if __name__ == "__main__":
    sys.exit(main())
