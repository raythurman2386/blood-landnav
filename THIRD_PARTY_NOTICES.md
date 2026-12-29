# Third-party notices and attributions

LandNav Field Kit (Blood) is licensed under the MIT License; see [`LICENSE`](LICENSE).

Several pure-Blood modules are translations, adaptations, or behavior-compatible
reimplementations of open-source code and public-domain scientific models. The original
copyright notices and license terms remain with their authors and are reproduced below and in
[`LICENSES/`](LICENSES/). All upstream projects are used under permissive licenses (MIT,
MIT-style, Apache-2.0, or public domain); nothing in this repository is copied from a
copyleft-only source.

| Component | Used for (Blood files) | License |
|---|---|---|
| [`terrio` 0.15.0 / `terrio-crs` 0.5.0](https://github.com/opengeos/terrio) | Contours, terrain, viewshed, warp/resample, HGT, VRT/mosaic/translate, GeoTIFF behavior, PROJ-compatible Transverse Mercator | MIT; its `ops/dem.rs` is MIT + SunPro. (terrio also contains unrelated MPL-2.0/Apache-2.0 components not used here.) |
| [GDAL](https://github.com/OSGeo/gdal) (3.12 / 3.13) | Behavior and algorithm source for the terrio-derived modules listed below | MIT-style |
| [PROJ](https://github.com/OSGeo/PROJ) (9.8 / 9.9) | Exact Transverse Mercator and projection math behind `proj_tmerc.blood` | MIT-style |
| [`world_magnetic_model` 1.2025.0](https://github.com/budzejko/world_magnetic_model) | WMM2020/WMM2025 spherical-harmonic evaluation | MIT OR Apache-2.0 (selected: MIT) |
| [NOAA NCEI / BGS World Magnetic Model](https://www.ncei.noaa.gov/products/world-magnetic-model) | WMM2020 and WMM2025 coefficient tables | U.S. Government work / public domain (see notice below) |
| [`mgrs-convert` 0.1.0](https://github.com/hey-jj/mgrs-convert) | MGRS formatting/parsing behavior and parity oracle | MIT OR Apache-2.0 (selected: MIT) |
| `landnav-maps` (reference implementation) | Config/defaults/cartography/build command stream, declination, OSM, hydro, terrain science, analysis preparation, project verification/portabilize, provenance registry snapshot, and test fixtures | MIT (declared in its `Cargo.toml`) |
| `assets/` artwork | README banner, logos, social preview | Project artwork, MIT (see note below) |

## 1. terrio 0.15.0 and terrio-crs 0.5.0

Copyright (c) 2026 Qiusheng Wu and Terrio contributors.

License: MIT (full text in [`LICENSES/terrio-MIT.txt`](LICENSES/terrio-MIT.txt)).

The relevant upstream files and their derived Blood files are:

| Upstream file(s) | Blood file(s) |
|---|---|
| `terrio/src/ops/contour.rs` | `packages/landnav-vector/contour.blood` |
| `terrio/src/ops/dem.rs` | `packages/landnav-terrain/dem.blood` |
| `terrio/src/ops/viewshed.rs` | `packages/landnav-viewshed/viewshed.blood` |
| `terrio/src/ops/warp.rs`, `terrio/src/ops/warp/lookup.rs` | `packages/landnav-raster/warp.blood` |
| `terrio/src/drivers/hgt.rs` | `packages/landnav-raster/hgt.blood` |
| `terrio/src/ops/mosaic.rs` | `packages/landnav-raster/mosaic.blood` |
| `terrio/src/ops/translate.rs`, `terrio/src/ops/vrt.rs` | `packages/landnav-raster/ops.blood`, `packages/landnav-raster/mosaic.blood` |
| `terrio/src/drivers/gtiff_write.rs` (behavior reference) | `packages/landnav-raster/tiff_parse.blood`, `packages/landnav-raster/tiff_write.blood` |
| `terrio/src/ops/polygonize.rs` (behavior reference; upstream notes no GDAL code translated) | `packages/landnav-vector/polygonize.blood` |
| `terrio-crs/src/projections.rs`, `terrio-crs/src/math.rs` | `proj_tmerc.blood` |

terrio's `NOTICE` states that its derived files preserve the upstream SPDX notices. The relevant
upstream components and notices are reproduced below.

### 1.1 GDAL (MIT-style)

The terrio modules above are derived from GDAL 3.12.1/3.12.2/3.13.3 source files:

- `alg/marching_squares/{square,utility,level_generator,segment_merger,contour_generator,polygon_ring_appender}.h`, `alg/contour.cpp`
- `apps/gdaldem_lib.cpp`
- `alg/viewshed/viewshed_executor.cpp`, `alg/viewshed/cumulative.cpp`
- `alg/gdaltransformer.cpp`, `alg/gdalwarpoperation.cpp`, `alg/gdalwarpkernel.cpp`, `alg/gdalwarper.cpp`, `apps/gdalwarp_lib.cpp`
- `frmts/srtmhgt/srtmhgtdataset.cpp`
- `apps/gdalbuildvrt_lib.cpp`, `apps/gdal_translate_lib.cpp`, `frmts/vrt/vrtsources.cpp`, `frmts/vrt/vrtdataset.cpp`, `frmts/vrt/vrtsourcedrasterband.cpp`, `frmts/vrt/vrtwarped.cpp`, `frmts/vrt/pixelfunctions.cpp`, `frmts/vrt/vrtfilters.cpp`
- `frmts/gtiff/gtiffdataset_write.cpp` (behavior reference)

Copyright notices of the relevant GDAL source files:

- Copyright (c) 2018, Oslandia <infos at oslandia dot com>
- Copyright (c) 2003, Frank Warmerdam <warmerdam@pobox.com>
- Copyright (c) 2003, Applied Coherent Technology Corporation, www.actgate.com
- Copyright (c) 2006, 2009 Matthew Perry
- Copyright (c) 2009-2013, Even Rouault <even dot rouault at spatialys.com>
- Copyright (c) 2007-2016, Even Rouault <even dot rouault at spatialys dot com>
- Copyright (c) 2007-2015, Even Rouault <even dot rouault at spatialys dot com>
- Copyright (c) 2007-2014, Even Rouault <even dot rouault at spatialys.com>
- Copyright (c) 2007-2013, Even Rouault <even dot rouault at spatialys.com>
- Copyright (c) 2007-2012, Even Rouault <even dot rouault at spatialys.com>
- Copyright (c) 2007-2011, Even Rouault <even dot rouault at spatialys.com>
- Copyright (c) 2007-2010, Even Rouault <even dot rouault at spatialys.com>
- Copyright (c) 2008-2013, Even Rouault <even dot rouault at spatialys.com>
- Copyright (c) 2008-2012, Even Rouault <even dot rouault at spatialys.com>
- Copyright (c) 2002, i3 - information integration and imaging Fort Collin, CO
- Copyright (c) 2002, i3 - information integration and imaging Fort Collins, CO
- Copyright (c) 2021, CLS
- Copyright (c) 2015, Faza Mahamood
- Copyright (c) 1999, Frank Warmerdam
- Copyright (c) 1998, 2001, 2002, Frank Warmerdam
- Copyright (c) 2000, Frank Warmerdam
- Copyright (c) 2001, Frank Warmerdam <warmerdam@pobox.com>
- Copyright (c) 2005, Frank Warmerdam <warmerdam@pobox.com>
- Copyright (c) 2007-2016, Even Rouault <even dot rouault at spatialys dot com>
- Copyright (c) 2024 info@hobu.co

License text: [`LICENSES/GDAL-MIT.txt`](LICENSES/GDAL-MIT.txt).

### 1.2 PROJ (MIT-style)

`proj_tmerc.blood` is ported from `terrio-crs` (MIT), which translates PROJ 9.8.1 source files
including `src/projections/tmerc.cpp` and `src/latitudes.cpp`.

Copyright notices of the relevant PROJ source files:

- PROJ contributors
- Copyright (c) 1995, Gerald Evenden
- Copyright (c) 2003, Gerald I. Evenden
- Copyright (c) 2003, 2006, Gerald I. Evenden
- Copyright (c) 2004, Gerald I. Evenden
- Changes to handle +over are: Copyright 2011-2014 Morelli Informatik
- Copyright (c) 2001, Thomas Flemming, tf@ttqv.com
- Copyright (c) 2012, Martin Raspaud
- Copyright (c) 2011, 2012, Martin Lambers <marlam@marlam.de>
- Copyright (c) 2017-2019, Heidelberg University
- Copyright (c) 2018, Even Rouault <even dot rouault at spatialys dot com>
- Copyright (c) 2025, Javier Jimenez Shaw
- Copyright (c) 2026, Weston James Renoud
- Copyright (c) 2000, Frank Warmerdam
- Copyright (c) 2026 Qiusheng Wu and Terrio contributors

License text: [`LICENSES/PROJ-MIT.txt`](LICENSES/PROJ-MIT.txt).

### 1.3 fdlibm / SunPro notices

`terrio/src/ops/dem.rs` (the source of the terrain behavior ported in
`packages/landnav-terrain/dem.blood`) contains fdlibm-derived `atan`/`atan2` routines. The
Blood implementation uses the Blood standard library's math functions, but the derived-work
notice is preserved here for completeness:

Copyright (C) 1993 by Sun Microsystems, Inc. All rights reserved.

Developed at SunPro, a Sun Microsystems, Inc. business.
Permission to use, copy, modify, and distribute this software is freely granted, provided that
this notice is preserved.

Developed at SunSoft, a Sun Microsystems, Inc. business.
Permission to use, copy, modify, and distribute this software is freely granted, provided that
this notice is preserved.

The Rust `libm` crate (v0.2.16) carrying these notices is available under the MIT license:
Copyright (c) 2018 Jorge Aparicio.

Full text: [`LICENSES/SunPro.txt`](LICENSES/SunPro.txt).

## 2. world_magnetic_model 1.2025.0 and NOAA WMM

`geomag.blood` ports the WMM evaluation in [`world_magnetic_model`
1.2025.0](https://github.com/budzejko/world_magnetic_model) and embeds the WMM2020/WMM2025
coefficients distributed by NOAA NCEI. `world_magnetic_model` is dual-licensed under MIT OR
Apache-2.0; this project uses the **MIT** option for the crate-derived code. License texts:
[`LICENSES/world_magnetic_model-MIT.txt`](LICENSES/world_magnetic_model-MIT.txt),
[`LICENSES/world_magnetic_model-Apache-2.0.txt`](LICENSES/world_magnetic_model-Apache-2.0.txt).

NOAA NCEI / BGS attribution and license statement (from the World Magnetic Model
documentation):

> The World Magnetic Model is produced jointly by NOAA's National Centers for Environmental
> Information (NCEI) and the British Geological Survey (BGS), on behalf of the U.S. National
> Geospatial-Intelligence Agency and the UK Defence Geographic Centre.
>
> The WMM source code is in the public domain and not licensed or under copyright. The
> information and software may be used freely by the public. As required by 17 U.S.C. 403,
> third parties producing copyrighted works consisting predominantly of the material produced
> by U.S. government agencies must provide notice with such work(s) identifying the U.S.
> Government material incorporated and stating that such material is not subject to copyright
> protection.
>
> The WMM model and associated data files are produced by the U.S. Government and are not
> subject to copyright.

Use of WMM data does not imply endorsement by NOAA, NCEI, BGS, NGA, or any government agency.
WMM2020 is valid for 2020–2024 and WMM2025 for 2025–2029.

## 3. mgrs-convert 0.1.0

`mgrs.blood` and `mgrs_parse.blood` implement MGRS conventions matching
[`mgrs-convert` 0.1.0](https://github.com/hey-jj/mgrs-convert), and the parity fixtures use it as
an oracle.

Copyright (c) 2026 Justin Jones. Licensed under MIT OR Apache-2.0; this project uses the
**MIT** option. License texts:
[`LICENSES/mgrs-convert-MIT.txt`](LICENSES/mgrs-convert-MIT.txt),
[`LICENSES/mgrs-convert-Apache-2.0.txt`](LICENSES/mgrs-convert-Apache-2.0.txt).

MGRS grid rules follow NGA Standardization Agreement 8358.1 / GeographicLib rules; MGRS and
UTM/UPS are public standards.

## 4. landnav-maps reference implementation

Copyright (c) 2026 Raymond Thurman. `landnav-maps` declares `license = "MIT"` in its
`Cargo.toml`. The following Blood packages port or match its algorithm/behavior and are
therefore derivative works of that MIT-licensed source (same copyright holder):

- `packages/landnav-build/` — `config.rs`, `defaults.rs`, `cartography.rs`, `build.rs`
- root `declination.blood`, `declination_svg.blood`, `utm.blood`, `measure.blood`, `constants.blood`
- `packages/landnav-osm/` — `osm.rs`, `prep.rs` vectorization
- `packages/landnav-hydro/` — `hydro.rs`
- `packages/landnav-terrain/science.blood`, `packages/landnav-analysis/` — `terrain.rs`, `science.rs`, `hydro.rs`, `config.rs`
- `packages/landnav-verify/` — `verify.rs`, `build.rs::portabilize`
- `packages/landnav-raster/dem_plan.blood` — `dem.rs` source planning
- `tools/parity/build_commands.py`, `tools/verify/parity.py`, `packages/landnav-qa/registry_data.blood`
  (embedded `config/sources_registry.json` snapshot) and parity fixtures read/compare against
  landnav-maps outputs

`landnav-maps` is never modified by this repository. Its license text is the same MIT license
as [`LICENSE`](LICENSE), with the copyright holder named above.

## 5. Assets and documentation

The artwork in `assets/` (banner, logos, icon and social preview SVG/PNG files) was created for
this project and is provided under the repository's MIT license. The SVGs reference the
`Barlow` / `Barlow Condensed` font families for rendering; no font files are bundled or
redistributed. `assets/social-preview.png` is intended as the GitHub repository social preview
image; `assets/banner.svg` is the README banner; `assets/logo*.svg` and `assets/logo-*.png` are
project logos.

## 6. Reproducing notices

The upstream license texts in `LICENSES/` are copied verbatim from the corresponding installed
crates or from terrio's `NOTICE` file. When updating a ported module, update
`THIRD_PARTY_NOTICES.md`, the SPDX headers in the affected `.blood` file, and — if the upstream
file or copyright list changed — the matching file under `LICENSES/`.

The toolchain (`blood` compiler/runtime) and external test tools (`terrio` CLI, GDAL, PROJ,
`rustgis-cli`, Python) are not redistributed in this repository; they are used only to build,
render, or validate parity in development.
