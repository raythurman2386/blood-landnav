# Vendored Blood 0.0.26 UI/image/color/gpu/motion subset

This directory carries the minimum local workspace members from Blood `v0.0.26`
(commit `5e39bf1df33b6f948a10ad29dc8060682bf0233d`) needed to build the native
studio offline:

- `pkg/abi` — layout/ABI derive support
- `pkg/color` — pure color science helpers used by `ui`
- `pkg/gpu` — pure GPU-host contracts used by `ui.render_plan` and `ui`
- `pkg/motion` — pure motion tokens and spring helpers used by `ui` and Studio
- `pkg/image` — pure-Blood PNG/JPEG decode and resize (used for cached preview sheets)
- `pkg/ui` + `pkg/ui/{authority,doc,handoff,render_plan,tokens}` — retained UI toolkit,
  wgpu-native Linux/macOS/Windows host, and pure support kernels

Upstream is MIT licensed; see `LICENSE` in this directory.

## Why vendored

In Blood, packages fetched with `source: .Blood` are mounted under `.blood/pkgs/`
and compiled as *external* FFI packages. Linux external compiles add
`-fno-gnu-inline-asm`, while `ui/linux/ui_linux.h` uses a small `__asm__` section
(`UI_LINUX_DEP_LIB`, `.deplibs`) to declare optional Wayland/X11/wgpu/HarfBuzz link
libraries. Keeping the UI subset as local workspace members lets the pinned compiler
build it unmodified and keeps the studio workspace self-contained.

## Modifications from upstream

- Test files (`*_tests.blood`, `*_test.c`, `image/fixtures/`, examples) and sibling
  packages not needed by the desktop app (`ui/terminal`, `ui/web`, `ui/android`,
  `ui/ios`, `ui/desktop`, `ui/app`, `ui/examples`, `ui/inbox`, `image/cabi`) were
  removed.
- Package manifests were reduced to the fields needed for building (test metadata
  and `verify` test deps removed because upstream batch paths are relative to Blood's
  own repository root). The `ui` FFI link blocks are otherwise unchanged.
