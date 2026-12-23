# Vendored Blood 0.0.19 UI/image subset

This directory carries the minimum local workspace members from Blood `v0.0.19`
(commit `2d107f137191b2c89b36998034017627a48fbf34`) needed to build the native
studio offline:

- `pkg/abi` — layout/ABI derive support
- `pkg/image` — pure-Blood PNG/JPEG decode and resize (used for cached preview sheets)
- `pkg/ui` + `pkg/ui/{authority,doc,handoff,render_plan,tokens}` — retained UI toolkit,
  wgpu-native Linux/macOS/Windows host, and pure support kernels

Upstream is MIT licensed; see `LICENSE` in this directory.

## Why vendored

In Blood 0.0.19, packages fetched with `source: .Blood` are mounted under
`.blood/pkgs/` and compiled as *external* FFI packages. Linux external compiles add
`-fno-gnu-inline-asm`, while `ui/linux/ui_linux.h` uses a small `__asm__` section
(`UI_LINUX_DEP_LIB`, `.deplibs`) to declare optional Wayland/X11/wgpu/HarfBuzz link
libraries. Keeping the UI subset as local workspace members lets the pinned compiler
build it unmodified and keeps the studio workspace self-contained.

## Modifications from upstream

- Test files (`*_tests.blood`), fixtures, examples, and sibling packages not needed
  by the desktop app (`ui/terminal`, `ui/web`, `ui/desktop`, `ui/android`, `ui/ios`)
  were removed.
- Package manifests were reduced to the fields needed for building (tests/batches
  removed because upstream batch paths are relative to Blood's own repository root).
  The `ui` FFI link blocks are otherwise unchanged.
