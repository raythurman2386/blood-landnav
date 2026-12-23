# tools/verify — project verification parity gate

`parity.py` is the reproducible parity gate for `packages/landnav-verify` and the
`landnav-kit verify` / `summarize` / `portabilize` / `verify-pipeline` / `fixture` commands
against a local `landnav-maps` checkout. It is **read-only on `landnav-maps`**; all generated
outputs go under `--work`.

## Requirements

- A built `landnav-kit` binary (`blood build landnav_kit.main -o /tmp/opencode/bin/landnav-kit`).
- A local `landnav-maps` checkout with `target/release/landnav`, `areas/`, `projects/`,
  `scripts/`, `tests/fixtures/`, and `data/` (read-only).
- Python 3 standard library only. Set `--work` to a writable scratch directory.

## Usage

```sh
python3 tools/verify/parity.py \
  --kit /tmp/opencode/bin/landnav-kit \
  --root /mnt/development/landnav-maps \
  --work /tmp/opencode/verify-scratch/parity-run
```

Defaults for `--kit` (`/tmp/opencode/verify-scratch/landnav-kit-release`), `--root`
(`/mnt/development/landnav-maps`) and `--work`
(`/tmp/opencode/verify-scratch/parity-run`) can be overridden. The script exits non-zero on
any mismatch or command failure.

## Checks

1. `verify` batch audit on 29 non-prototype sheets vs the official `target/release/landnav
   verify`: prototype notices, sheet order, summary line, and every official check row
   (label, PASS/FAIL, detail) must match; the kit-only `raster overlay paths` row is ignored
   for comparison (29 extra passing rows, one per sheet).
2. `verify-pipeline --commands`: exit code and stdout equal to the official binary (29
   fixtures).
3. `summarize`: output JSON semantically equal to `scripts/verify_pipeline.py::summarize` for
   29/29 projects.
4. `portabilize`: output bytes idempotent on all 29 committed projects (read/write in a
   mirrored scratch `projects/` + `data/<area>/` layout so relative raster paths match).
5. `fixture`: generated golden command fixtures byte-identical for 29/29 areas.
6. Reports wall time and peak RSS (via `/usr/bin/time -f %M` when available) for
   `verify`, `summarize` and `portabilize` on the largest project.

Current committed-suite result: `verify audit parity: PASS (29 sheets, 637 check rows)`,
`verify-pipeline --commands parity: PASS`, `summarize parity: PASS (29/29)`,
`portabilize byte-idempotence: PASS (29/29)`, `fixture write parity: PASS (29/29)`,
`RESULT: PASS`.

`tools/verify_all.sh` invokes this gate automatically when
`/mnt/development/landnav-maps/areas` exists (override root with `LANDNAV_MAPS_ROOT`); CI does
not carry the `landnav-maps` checkout and therefore does not run it.

```sh
python3 tools/verify/parity.py --help
```
