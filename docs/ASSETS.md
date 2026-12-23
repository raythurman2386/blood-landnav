# Repository assets

The `assets/` directory contains banner, logo and social-preview artwork added in commit
`da9bd5e` (`Add pure-Blood project verification, summary, fixture gate and portabilize`).
Per [`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md) §5, the artwork was created for this
project and is provided under the repository's MIT license ([`LICENSE`](../LICENSE)); the
project-level attribution summary is in [`NOTICE`](../NOTICE), with third-party license texts
in [`LICENSES/`](../LICENSES/). The SVG files contain only `<title>` metadata (no embedded
author/license comment); the SVG text attributes reference the `Barlow` / `Barlow Condensed`
font families and no font files are bundled or redistributed.

## Inventory

| File | Format | Dimensions | Bytes | Notes / usage |
|---|---|---:|---:|---|
| `assets/banner.svg` | SVG | viewBox 0 0 1280 320 | 42,282 | Header banner, title “LandNav Field Kit (Blood)” and tagline “Pure-Blood geospatial kernel for landnav-maps” |
| `assets/banner.png` | PNG RGB | 1280×320 | 104,758 | Rasterized banner; used centered at the top of the root README |
| `assets/logo.svg` | SVG | viewBox 0 0 512 512 | 2,438 | Light-background compass/fire logo (`title`: “LandNav Field Kit (Blood) logo”) |
| `assets/logo-128.png` | PNG RGBA | 128×128 | 19,865 | Rasterized light logo; used in root README header |
| `assets/logo-512.png` | PNG RGBA | 512×512 | 55,163 | Rasterized light logo, full size |
| `assets/logo-light-128.png` | PNG RGBA | 128×128 | 19,865 | Byte-identical to `logo-128.png` |
| `assets/logo-light-512.png` | PNG RGBA | 512×512 | 55,163 | Byte-identical to `logo-512.png` |
| `assets/logo-dark.svg` | SVG | viewBox 0 0 512 512 | 2,438 | Dark-background variant (dark README header) |
| `assets/logo-dark-128.png` | PNG RGBA | 128×128 | 21,914 | Rasterized dark logo; used as `<picture>` dark-mode source in README |
| `assets/logo-dark-512.png` | PNG RGBA | 512×512 | 54,680 | Rasterized dark logo, full size |
| `assets/logo-icon-128.png` | PNG RGBA | 128×128 | 23,989 | Icon-only variant (PNG only; no SVG source committed) |
| `assets/logo-icon-512.png` | PNG RGBA | 512×512 | 59,106 | Icon-only variant, full size |
| `assets/social-preview.svg` | SVG | viewBox 0 0 1280 640 | 54,904 | 2:1 social-preview card with title/tagline |
| `assets/social-preview.png` | PNG RGB | 1280×640 | 155,287 | Rasterized social-preview card; intended as the GitHub repository social-preview image |

## Where referenced

- Root [`README.md`](../README.md): centered `banner.png` header and dark/light
  `logo-dark-128.png` / `logo-128.png` `<picture>` mark; link to this page.
- This page: full inventory including `social-preview.*` and all logo variants.
- [`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md) §5: artwork license/provenance note.
- No other docs or demo pages embed assets; `demo/` intentionally makes no external
  requests and loads only its local JS/WASM/samples.
