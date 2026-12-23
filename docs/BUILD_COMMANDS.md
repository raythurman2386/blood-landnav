# LandNav build command stream (pure Blood)

`packages/landnav-build` is a pure-Blood (`caps: []`) port of the `landnav-maps`
`build --dry-run` command stream. `packages/landnav-kit` is the thin host that reads
the area configs and directory names and writes the stream.

## CLI

```sh
export PATH=/tmp/opencode/blood-toolchain:/tmp/opencode/clang-root/bin:$PATH
export LD_LIBRARY_PATH=/tmp/opencode/clang-root/usr/lib64
export BLOOD_CC=/tmp/opencode/clang-root/bin/clang
export HOME=/tmp/opencode/blood-home

blood build landnav_kit.main -o /tmp/opencode/bin/landnav-kit

landnav-kit build slade \
  --root /mnt/development/landnav-maps \
  --dry-run --cmds-out /tmp/slade_commands.txt

# or point at the repo root through the environment
LANDNAV_REPO_ROOT=/mnt/development/landnav-maps \
  landnav-kit build slade --dry-run --cmds-out /tmp/slade_commands.txt
```

Options:

- `<slug>` — area slug under `<root>/areas/<slug>.json` (required).
- `--root DIR` — `landnav-maps` repo root (default: `LANDNAV_REPO_ROOT`, else search upward from the current directory for `areas/`, `scripts/`, `tests/fixtures/`).
- `--data-dir DIR` — override the prepared data directory.
- `--project PATH` — override the output project path (only affects the normalized
  `project.save` command here).
- `--cmds-out PATH` — write the command stream; without it the stream goes to stdout.
- `--dry-run` — required. Without it the CLI refuses: creating/portabilizing the
  `.rgis` project needs `rustgis-cli` and is a separate host step.

`--root` must contain `areas/`, `scripts/` and (for `dem_source.json` lookups)
`data/`; nothing is copied.

## Output

The stream matches `landnav-maps/tests/fixtures/<slug>_commands.txt` byte-for-byte,
with the official verification placeholders:

- `<DATA>/...` — the resolved data directory (`<root>/data/<data_area-or-slug>`)
- `<SCRIPTS>/...` — `<root>/scripts`
- `<PROJECT>/<filename>` — the `project.save` basename

## Verification

```sh
python3 parity/build_commands.py \
  --kit /tmp/opencode/bin/landnav-kit \
  --root /mnt/development/landnav-maps --all-configs
```

- 29/29 non-prototype `*_commands.txt` fixtures byte-exact (`--root` or `--via-env`).
- `--all-configs` also compares all 33 area configs (including the 4 prototypes)
  against the official `target/release/landnav` command stream.

## Limitations

- `.rgis` saving / `portabilize` is not implemented in Blood (host step).
- Config validation error formatting is ported for the checks, but only the valid
  config command streams and typed pure-validation tests are parity-pinned.
- Graticule projection uses WGS 84 UTM zone helpers added to `landnav-geo`
  (`utm_forward_zone`, `utm_inverse_fixed_zone`); all current sheets are UTM.
