#!/usr/bin/env python3
"""`landnav-kit materialize` parity gate.

Compares Blood vs the official Rust `landnav materialize` on committed projects for
`devils_tower`, `devils_tower_sheet`, `rapa_nui` and `stone_mountain`:

* exit code, stdout (same scratch target path run sequentially) and output file set;
* DEM TIFF bytes and all GeoJSON layer bytes byte-exact;
* contour GeoPackages: feature layer schema/columns, rows and geometry blobs exact,
  plus core GeoPackage metadata (ignoring the writer's fixed `gpkg_contents.last_change`
  timestamp only); R-tree extension row, shadow tables, triggers, packed tree and
  spatial bbox queries are validated against the official output;
* LFS-pointer error parity and the missing-packaged-DEM error path.

All outputs are written under `--work` (auto-removed); `--landnav-maps` is read-only.
Skips cleanly when the maps checkout, projects or official binary are absent.
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import parity_common as pc  # noqa: E402

SLUGS = ["devils_tower", "devils_tower_sheet", "rapa_nui", "stone_mountain"]


def norm_error(text: bytes | str) -> str:
    s = text.decode("utf-8", "replace") if isinstance(text, bytes) else text
    return s.replace("Error: ", "error: ", 1).strip()


def compare_gpkg(got_path: Path, want_path: Path) -> tuple[bool, str]:
    """Compare feature layers, metadata, R-tree schema/tree/queries; ignore timestamp."""
    cg = sqlite3.connect(f"file:{got_path.as_posix()}?mode=ro", uri=True)
    cw = sqlite3.connect(f"file:{want_path.as_posix()}?mode=ro", uri=True)
    try:
        layers_g = cg.execute(
            "select table_name from gpkg_contents where data_type='features' order by table_name"
        ).fetchall()
        layers_w = cw.execute(
            "select table_name from gpkg_contents where data_type='features' order by table_name"
        ).fetchall()
        if layers_g != layers_w:
            return False, f"feature layers {layers_g} vs {layers_w}"
        bad = []
        total = 0
        for (table,) in layers_w:
            cols_g = cg.execute(f'pragma table_info("{table}")').fetchall()
            cols_w = cw.execute(f'pragma table_info("{table}")').fetchall()
            if cols_g != cols_w:
                bad.append(f"{table}: columns differ")
                continue
            rows_g = cg.execute(f'select * from "{table}" order by fid').fetchall()
            rows_w = cw.execute(f'select * from "{table}" order by fid').fetchall()
            total += len(rows_w)
            if rows_g != rows_w:
                bad.append(f"{table}: rows/geometry differ ({len(rows_g)} vs {len(rows_w)})")

        def meta(conn, sql: str, params=()):
            return conn.execute(sql, params).fetchall()

        checks = [
            (
                "gpkg_contents",
                "select table_name,data_type,identifier,description,min_x,min_y,max_x,max_y,srs_id "
                "from gpkg_contents order by table_name",
                (),
            ),
            (
                "gpkg_geometry_columns",
                "select table_name,column_name,geometry_type_name,srs_id,z,m "
                "from gpkg_geometry_columns order by table_name,column_name",
                (),
            ),
            (
                "gpkg_ogr_contents",
                "select table_name,feature_count from gpkg_ogr_contents order by table_name",
                (),
            ),
            (
                "sqlite_sequence",
                "select name,seq from sqlite_sequence order by name",
                (),
            ),
        ]
        for label, sql, params in checks:
            if meta(cg, sql, params) != meta(cw, sql, params):
                bad.append(f"{label} differs")
        ext_g = meta(
            cg,
            "select table_name,column_name,extension_name,definition,scope "
            "from gpkg_extensions order by table_name,column_name,extension_name",
        )
        ext_w = meta(
            cw,
            "select table_name,column_name,extension_name,definition,scope "
            "from gpkg_extensions order by table_name,column_name,extension_name",
        )
        if ext_g != ext_w:
            bad.append("gpkg_extensions differs")
        cg.close()
        cw.close()
        rt_ok, rt_detail = pc.gpkg_rtree_compare(got_path, want_path)
        if not rt_ok:
            bad.append(f"rtree: {rt_detail}")
        if bad:
            return False, "; ".join(bad)
        return True, (
            f"{len(layers_w)} layer(s), {total} features, geometry blobs exact, "
            f"rtree=ok ({rt_detail})"
        )
    except Exception as exc:
        return False, f"gpkg error: {exc}"
    finally:
        cg.close()
        cw.close()


def main() -> int:
    ap = pc.add_common_args(argparse.ArgumentParser(description=__doc__))
    args = ap.parse_args()
    kit = Path(args.kit).resolve()
    root = Path(args.landnav_maps).resolve()
    if not kit.is_file():
        print(f"FAIL: landnav-kit binary not found: {kit} (pass --kit)", file=sys.stderr)
        return 2
    projects = root / "projects"
    if not (root / "areas").is_dir() or not projects.is_dir():
        return pc.skip("materialize parity", f"landnav-maps areas/projects absent under {root}")
    official = root / "target" / "release" / "landnav"
    if not official.is_file():
        return pc.skip("materialize parity", f"official Rust landnav binary absent: {official}")
    available = []
    for slug in SLUGS:
        project = projects / f"{slug}_landnav.rgis"
        if project.is_file():
            available.append((slug, project))
        else:
            print(f"  SKIP  materialize {slug}: project absent ({project})", flush=True)
    if not available:
        return pc.skip("materialize parity", "none of the committed reference projects exist")

    checks = pc.Checks("Materialize parity")
    with pc.work_dir(args.work, "landnav-materialize-parity-", args.keep_work) as work:
        for slug, project in available:
            base = work / slug
            target = base / "target"
            ref = base / "oracle"
            base.mkdir(parents=True)
            target.mkdir()
            rc_o, out_o, err_o = pc.proc(
                [str(official), "materialize", slug, str(project), str(target)],
                cwd=root,
            )
            if rc_o == 0:
                target.rename(ref)
            shutil.rmtree(target, ignore_errors=True)
            rc_k, out_k, err_k = pc.proc(
                [
                    str(kit),
                    "materialize",
                    slug,
                    str(project),
                    str(target),
                    "--root",
                    str(root),
                ],
                cwd=root,
            )
            checks.check(
                f"materialize {slug} exit/stdout/file set exact",
                rc_o == rc_k == 0
                and out_o == out_k
                and rc_o == 0
                and ref.is_dir()
                and sorted(
                    p.relative_to(ref).as_posix() for p in ref.rglob("*") if p.is_file()
                )
                == sorted(
                    p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()
                ),
                f"exit {rc_o}/{rc_k}, stdout={'exact' if out_o == out_k else 'DIFF'}, "
                f"files={sum(1 for p in target.rglob('*') if p.is_file()) if target.is_dir() else 0}"
                + (f", stderr={pc.short(err_k)}" if err_k else ""),
            )
            if rc_o != 0 or rc_k != 0 or not ref.is_dir():
                continue

            ref_files = {
                p.relative_to(ref).as_posix(): p
                for p in sorted(ref.rglob("*"))
                if p.is_file()
            }
            out_files = {
                p.relative_to(target).as_posix(): p
                for p in sorted(target.rglob("*"))
                if p.is_file()
            }
            common = sorted(set(ref_files) & set(out_files))
            geojson = [n for n in common if n.endswith(".geojson")]
            tifs = [n for n in common if n.endswith(".tif") or n.endswith(".tiff")]
            others = [
                n
                for n in common
                if not n.endswith((".geojson", ".tif", ".tiff", ".gpkg"))
            ]
            byte_bad = []
            for name in geojson + tifs + others:
                if ref_files[name].read_bytes() != out_files[name].read_bytes():
                    byte_bad.append(name)
            checks.check(
                f"materialize {slug} DEM/GeoJSON/other bytes exact",
                not byte_bad
                and len(tifs) >= 1
                and len(geojson) >= 1,
                f"DEM={len(tifs)} TIFF exact, GeoJSON={len(geojson)} exact, "
                f"other={len(others)} exact"
                + (f", differing={byte_bad}" if byte_bad else ""),
            )

            gpkg_names = [n for n in common if n.endswith(".gpkg")]
            gpkg_bad = []
            gpkg_details = []
            for name in gpkg_names:
                ok, detail = compare_gpkg(out_files[name], ref_files[name])
                if not ok:
                    gpkg_bad.append(f"{name}: {detail}")
                else:
                    gpkg_details.append(f"{name} ({detail})")
            checks.check(
                f"materialize {slug} GPKG schema/rows/geometry blobs exact",
                bool(gpkg_names) and not gpkg_bad,
                ", ".join(gpkg_details)
                if not gpkg_bad
                else "; ".join(gpkg_bad)
                + f" [layers={len(gpkg_names)}]",
            )

        # ------------------------------------------------------------ error paths
        lfs = work / "lfs_pointer.rgis"
        lfs.write_text(
            "version https://git-lfs.github.com/spec/v1\n"
            "oid sha256:0000\nsize 123\n",
            encoding="utf-8",
        )
        project0 = available[0][1]
        slug0 = available[0][0]
        target = work / "lfs-target"
        target.mkdir()
        rc_o, out_o, err_o = pc.proc(
            [str(official), "materialize", slug0, str(lfs), str(target)], cwd=root
        )
        shutil.rmtree(target, ignore_errors=True)
        target.mkdir()
        rc_k, out_k, err_k = pc.proc(
            [str(kit), "materialize", slug0, str(lfs), str(target), "--root", str(root)],
            cwd=root,
        )
        checks.check(
            "materialize Git LFS pointer error exact",
            rc_o != 0
            and rc_k != 0
            and norm_error(err_o) == norm_error(err_k)
            and "Git LFS pointer" in norm_error(err_k),
            f"exit {rc_o}/{rc_k}, error={norm_error(err_k)!r}",
        )

        empty_data = work / "empty-data"
        empty_data.mkdir()
        target = work / "missing-dem-target"
        target.mkdir()
        rc_m, out_m, err_m = pc.proc(
            [
                str(kit),
                "materialize",
                slug0,
                str(project0),
                str(target),
                "--root",
                str(root),
                "--data-dir",
                str(empty_data),
            ],
            cwd=root,
        )
        msg_m = norm_error(err_m)
        checks.check(
            "materialize missing packaged DEM exits clearly",
            rc_m != 0
            and "packaged DEM missing" in msg_m
            and "run prep_area.py first" in msg_m,
            f"exit={rc_m}, error={msg_m!r}",
        )

    return checks.finish()


if __name__ == "__main__":
    sys.exit(main())
