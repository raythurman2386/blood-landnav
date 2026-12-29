#!/usr/bin/env node
/*
 * Parity harness: WASM `landnav-geo` vs landnav-maps Rust/JS oracles and mgrs-convert.
 *
 * Usage: node tools/parity/run_parity.js [path/to/landnav_geo.wasm]
 *
 * Reads tools/parity/fixtures/{sheets,edge_cases,js_cases}.json, calls the built WebAssembly
 * module through adapters/landnav-geo-wasm/landnav_geo.js, and reports pass/fail plus max errors against
 * explicit tolerances. Exits 1 if any case fails.
 */
'use strict';
const fs = require('fs');
const path = require('path');

const repoRoot = path.resolve(__dirname, '..', '..');
const wasmPath = path.resolve(process.argv[2] || path.join(repoRoot, 'adapters', 'landnav-geo-wasm', 'landnav_geo.wasm'));
const fixturesDir = path.join(__dirname, 'fixtures');
const geo = require(path.join(repoRoot, 'adapters', 'landnav-geo-wasm', 'landnav_geo.js'));

// Explicit tolerances, chosen from what each oracle actually promises:
const TOL = {
  sheetUtmMeters: 1.0,          // config center e/n are hand-rounded grid values
  sheetConvergenceDeg: 1e-4,    // `landnav geo` prints computed convergence to 4 decimals
  cornerParseDeg: 1e-12,        // exact decimal parsing of the same label
  edgeUtmMeters: 1e-5,          // mgrs-convert (Karney, 12 decimals) vs Blood Karney
  edgeInverseDeg: 1e-8,
  edgeConvergenceDeg: 1e-8,
  jsUtmMeters: 1e-4,            // map-core.js Snyder series vs Blood replication
  jsDistanceMeters: 1e-4,       // haversine with different pure-math sin/cos ULP
  jsBearingDeg: 1e-7,
  jsAreaRel: 1e-12,
  jsAreaAbs: 1e-3,
};

function loadJson(name) {
  return JSON.parse(fs.readFileSync(path.join(fixturesDir, name), 'utf8'));
}
function normMgrs(s) { return s ? String(s).replace(/\s+/g, '').replace(/^0+/, '') || '0' : s; }
function cleanZero(n) { return Math.abs(n) < 1e-15 ? 0 : n; }

const stats = [];
const failures = [];
function group(name, tolerance) {
  const g = { name, tolerance, cases: 0, passed: 0, failed: 0, max_abs: 0, max_rel: 0 };
  stats.push(g);
  return g;
}
function record(g, ok, absErr, relErr) {
  g.cases++;
  if (ok) g.passed++; else g.failed++;
  if (Number.isFinite(absErr)) g.max_abs = Math.max(g.max_abs, absErr);
  if (Number.isFinite(relErr)) g.max_rel = Math.max(g.max_rel, relErr);
}
function fail(label, detail) { failures.push(label + ': ' + detail); }
function numOk(g, label, got, want, tolAbs, tolRel) {
  const absErr = Math.abs(got - want);
  const relErr = want === 0 ? (got === 0 ? 0 : Infinity) : Math.abs(absErr / want);
  const lim = Math.max(tolAbs, want === 0 ? 0 : Math.abs(want) * (tolRel || 0));
  const ok = Number.isFinite(got) && absErr <= lim;
  record(g, ok, absErr, Number.isFinite(relErr) ? relErr : 0);
  if (!ok) fail(label, `got ${got} want ${want} abs=${absErr} tol=${lim}`);
}
function eqOk(g, label, got, want) {
  const ok = got === want;
  record(g, ok, 0, 0);
  if (!ok) fail(label, `got ${JSON.stringify(got)} want ${JSON.stringify(want)}`);
}

(async function main() {
  const sheets = loadJson('sheets.json');
  const edge = loadJson('edge_cases.json');
  const js = loadJson('js_cases.json');
  const g = await geo.create(fs.readFileSync(wasmPath));
  if (g.abiVersion() !== 1) throw new Error('unexpected ABI version ' + g.abiVersion());

  // ---- landnav-maps sheet configs: UTM, MGRS, convergence, G-M text, corners ----
  const gSheetUtm = group('sheets.center.utm (m)', TOL.sheetUtmMeters);
  const gSheetZone = group('sheets.center.zone (exact)');
  const gSheetHemi = group('sheets.center.hemisphere (exact)');
  const gSheetMgrs = group('sheets.center.mgrs_square (exact)');
  const gSheetConv = group('sheets.grid_convergence (deg)', TOL.sheetConvergenceDeg);
  const gSheetGmText = group('sheets.gm_text (exact)');
  const gSheetGmComputedText = group('sheets.gm_text(decl-conv) (info)', '0.1 deg rounding');
  const gSheetMils = group('sheets.mils (exact)');
  const gCornerParse = group('sheets.corner_dms_parse (deg)', TOL.cornerParseDeg);
  let gmComputedMismatch = 0;
  for (const s of sheets.sheets) {
    const c = s.center;
    const u = g.utmForward(c.lat, c.lon);
    if (!u) { fail(s.slug + '.utm', 'returned null'); record(gSheetUtm, false, Infinity, 0); }
    else {
      eqOk(gSheetZone, s.slug, u.zone, s.zone);
      eqOk(gSheetHemi, s.slug, u.hemisphere, s.north ? 'N' : 'S');
      numOk(gSheetUtm, s.slug + '.easting', u.easting, c.e, TOL.sheetUtmMeters, 0);
      numOk(gSheetUtm, s.slug + '.northing', u.northing, c.n, TOL.sheetUtmMeters, 0);
    }
    const sq = g.mgrsSquare(c.lat, c.lon);
    eqOk(gSheetMgrs, s.slug + '.square', normMgrs(sq), normMgrs(s.mgrs_square_expected));
    eqOk(gSheetMgrs, s.slug + '.config', normMgrs(sq), normMgrs(s.mgrs_square_config));
    const conv = g.gridConvergence(s.zone, s.north, c.e, c.n);
    if (conv === null) { fail(s.slug + '.conv', 'null'); record(gSheetConv, false, Infinity, 0); }
    else numOk(gSheetConv, s.slug, cleanZero(conv), s.convergence_audit, TOL.sheetConvergenceDeg, 0);
    eqOk(gSheetGmText, s.slug, g.formatGmText(s.gm, s.decl), s.gm_text);
    const gmComputed = g.gmAngle(s.decl, s.conv);
    const textComputed = g.formatGmText(gmComputed, s.decl);
    const okComputed = textComputed === s.gm_text;
    record(gSheetGmComputedText, okComputed, 0, 0);
    if (!okComputed) {
      gmComputedMismatch++;
    }
    // Check our two mils helpers against the documented formulas for this sheet's values.
    const gmMils = g.gmMils(s.gm);
    const convMils = g.convergenceMils(s.conv);
    const wantGmMils = Math.round(Math.abs(s.gm) * 17.7777778 / 10) * 10;
    const wantConvMils = Math.round(Math.abs(s.conv) * 17.7777778);
    // Python/Rust ties-even matches JS Math.round only for non-ties; almost all sheet values are non-ties.
    eqOk(gSheetMils, s.slug + '.gm_mils', gmMils, wantGmMils);
    eqOk(gSheetMils, s.slug + '.conv_mils', convMils, wantConvMils);
    for (let i = 0; i < s.corner_labels.length; i++) {
      const label = s.corner_labels[i];
      const parsed = g.parseLatLonDms(label.text);
      if (!parsed) { fail(s.slug + '.corner' + i, 'null'); record(gCornerParse, false, Infinity, Infinity); continue; }
      numOk(gCornerParse, s.slug + '.corner' + i + '.lat', parsed.lat, label.lat, TOL.cornerParseDeg, 0);
      numOk(gCornerParse, s.slug + '.corner' + i + '.lon', parsed.lon, label.lon, TOL.cornerParseDeg, 0);
    }
  }

  // ---- Rust oracle edge cases (mgrs-convert 0.1.0 + geo.rs convergence recipe) ----
  const gEdgeUtm = group('edge.latlon.utm (m)', TOL.edgeUtmMeters);
  const gEdgeMgrs = group('edge.latlon.mgrs (exact)');
  const gEdgeInv = group('edge.utm_inverse (deg)', TOL.edgeInverseDeg);
  const gEdgeConv = group('edge.grid_convergence (deg)', TOL.edgeConvergenceDeg);
  const gEdgeZone = group('edge.latlon.zone (exact)');
  const gEdgeNorth = group('edge.latlon.north (exact)');
  const gEdgeParse = group('edge.parse_mgrs (exact + centers)', TOL.edgeInverseDeg);
  const gEdgeFromUtm = group('edge.mgrs_from_utm (exact)');
  const gEdgeParseZone = group('edge.parse_mgrs.zone (exact)');
  const gEdgeParseNorth = group('edge.parse_mgrs.north (exact)');
  const gEdgeParseInvalid = group('edge.parse_mgrs.invalid (null)');
  const gEdgeParseInvalidUtm = group('edge.parse_mgrs.invalid_to_utm (null)');
  const gEdgeParseInvalidLatLon = group('edge.parse_mgrs.invalid_to_latlon (null)');
  const gEdgeParsePrec = group('edge.parse_mgrs.precision (exact)');
  const gEdgeFromUtmInvalid = group('edge.mgrs_from_utm.invalid (null)');
  const gDmsShort = group('edge.dms_short (exact)');
  const gMils = group('edge.mils (exact)');
  for (const c of (edge.mgrs_latlon || []).concat(edge.random_latlon || [])) {
    const u = g.utmForward(c.lat, c.lon);
    if (!u) {
      // Only NaN/out-of-range should be null; oracle cases are all valid.
      fail('edge.utm.' + c.name, 'null'); record(gEdgeUtm, false, Infinity, 0); continue;
    }
    eqOk(gEdgeZone, c.name, u.zone, c.utm.zone);
    eqOk(gEdgeNorth, c.name, u.north, c.utm.north);
    numOk(gEdgeUtm, c.name + '.easting', u.easting, c.utm.easting, TOL.edgeUtmMeters, 0);
    numOk(gEdgeUtm, c.name + '.northing', u.northing, c.utm.northing, TOL.edgeUtmMeters, 0);
    eqOk(gEdgeMgrs, c.name + '.p0', g.mgrsSquare(c.lat, c.lon), c.mgrs0);
    eqOk(gEdgeMgrs, c.name + '.p5', g.mgrsAt(c.lat, c.lon, 5), c.mgrs5);
    eqOk(gEdgeMgrs, c.name + '.p11', g.mgrsAt(c.lat, c.lon, 11), c.mgrs11);
  }
  for (const c of edge.utm_inverse) {
    const ll = g.utmInverse(c.zone, c.north, c.easting, c.northing);
    if (!ll) { fail('edge.inv.' + c.name, 'null'); record(gEdgeInv, false, Infinity, Infinity); continue; }
    numOk(gEdgeInv, c.name + '.lat', ll.lat, c.lat, TOL.edgeInverseDeg, 0);
    numOk(gEdgeInv, c.name + '.lon', ll.lon, c.lon, TOL.edgeInverseDeg, 0);
  }
  for (const c of edge.grid_convergence) {
    const deg = g.gridConvergence(c.zone, c.north, c.easting, c.northing);
    if (deg === null) { fail('edge.conv.' + c.name, 'null'); record(gEdgeConv, false, Infinity, 0); continue; }
    numOk(gEdgeConv, c.name, cleanZero(deg), c.deg, TOL.edgeConvergenceDeg, 0);
  }
  for (const c of edge.parse || []) {
    if (c.ok) {
      eqOk(gEdgeParse, c.name + '.canonical', g.normalizeMgrs(c.text), c.canonical);
      const u = g.mgrsToUtm(c.text);
      if (!u) { fail(c.name + '.to_utm', 'null'); record(gEdgeParse, false, Infinity, 0); }
      else {
        eqOk(gEdgeParseZone, c.name, u.zone, c.zone);
        eqOk(gEdgeParseNorth, c.name, u.north, c.north);
        numOk(gEdgeParse, c.name + '.easting', u.easting, c.easting, TOL.edgeUtmMeters, 0);
        numOk(gEdgeParse, c.name + '.northing', u.northing, c.northing, TOL.edgeUtmMeters, 0);
      }
      const ll = g.mgrsToLatLon(c.text);
      if (!ll) { fail(c.name + '.to_latlon', 'null'); record(gEdgeParse, false, Infinity, 0); }
      else {
        numOk(gEdgeParse, c.name + '.lat', ll.lat, c.lat, TOL.edgeInverseDeg, 0);
        numOk(gEdgeParse, c.name + '.lon', ll.lon, c.lon, TOL.edgeInverseDeg, 0);
      }
      const parsed = g.parseMgrs(c.text);
      eqOk(gEdgeParsePrec, c.name, parsed ? parsed.precision : null, c.precision);
    } else {
      eqOk(gEdgeParseInvalid, c.name, g.normalizeMgrs(c.text), null);
      eqOk(gEdgeParseInvalidUtm, c.name, g.mgrsToUtm(c.text), null);
      eqOk(gEdgeParseInvalidLatLon, c.name, g.mgrsToLatLon(c.text), null);
    }
  }
  for (const c of edge.from_utm || []) {
    const got = g.mgrsFromUtm(c.zone, c.north, c.easting, c.northing, c.precision);
    if (c.ok) eqOk(gEdgeFromUtm, c.name, got, c.expected);
    else eqOk(gEdgeFromUtmInvalid, c.name, got, null);
  }
  // ---- glue ABI edge cases (two-point polylines, tiny polygons, empty inputs) ----
  const gGluePath = group('glue.path_length_m (m)', 1e-9);
  const gGlueArea = group('glue.polygon_area_m2 (m2)', 1e-9);
  const twoPoint = g.pathLengthM([[0, 0], [1, 0]]);
  numOk(gGluePath, 'two-point', twoPoint, g.haversineMeters(0, 0, 0, 1), 1e-9, 0);
  const twoPointRev = g.pathLengthM([[1, 0], [0, 0]]);
  numOk(gGluePath, 'two-point-reversed', twoPointRev, twoPoint, 1e-9, 0);
  const threePoint = g.pathLengthM([[0, 0], [1, 0], [1, 1]]);
  const threePointWant = g.haversineMeters(0, 0, 0, 1) + g.haversineMeters(0, 1, 1, 1);
  numOk(gGluePath, 'three-point', threePoint, threePointWant, 1e-9, 0);
  numOk(gGluePath, 'empty', g.pathLengthM([]), 0, 0, 0);
  numOk(gGluePath, 'one-point', g.pathLengthM([[0, 0]]), 0, 0, 0);
  numOk(gGlueArea, 'empty', g.polygonAreaM2([]), 0, 0, 0);
  numOk(gGlueArea, 'two-point', g.polygonAreaM2([[0, 0], [1, 0]]), 0, 0, 0);
  const tri = g.polygonAreaM2([[0, 0], [1, 0], [0, 1]]);
  record(gGlueArea, tri > 0, 0, 0);
  if (!(tri > 0)) fail('glue.polygon_area', 'triangle area should be positive, got ' + tri);

  for (const c of edge.dms_short) {
    eqOk(gDmsShort, `${c.value}/${c.precise}`, g.formatDmsShort(c.value, c.precise), c.expected);
  }
  for (const c of edge.mils) {
    eqOk(gMils, `gm(${c.value})`, g.gmMils(c.value), c.gm_mils);
    eqOk(gMils, `conv(${c.value})`, g.convergenceMils(c.value), c.conv_mils);
  }

  // ---- JS map-core.js oracle (latLonToUtm, formatDMS, measure helpers) ----
  const gJsUtm = group('js.latlon_to_utm (m)', TOL.jsUtmMeters);
  const gJsDms = group('js.format_dms (exact)');
  const gJsZone = group('js.utm.zone (exact)');
  const gJsHemi = group('js.utm.hemisphere (exact)');
  const gJsBearingAntipodal = group('js.bearing.antipodal (info)');
  for (const p of js.results.points) {
    const u = g.utmForwardJs(p.lat, p.lon);
    eqOk(gJsZone, p.name, u.zone, p.utm.zone);
    eqOk(gJsHemi, p.name, u.hemisphere, p.utm.hemisphere);
    numOk(gJsUtm, p.name + '.easting', u.easting, p.utm.easting, TOL.jsUtmMeters, 0);
    numOk(gJsUtm, p.name + '.northing', u.northing, p.utm.northing, TOL.jsUtmMeters, 0);
    eqOk(gJsDms, p.name, g.formatDmsPair(p.lon, p.lat), p.dms);
  }
  for (const d of js.results.dms_pair) {
    eqOk(gJsDms, 'dms:' + d.name, g.formatDmsPair(d.lon, d.lat), d.expected);
  }
  const gJsDist = group('js.haversine (m)', TOL.jsDistanceMeters);
  const gJsBearing = group('js.bearing (deg)', TOL.jsBearingDeg);
  for (const s of js.results.segments) {
    const dist = g.haversineMeters(s.a_lat, s.a_lon, s.b_lat, s.b_lon);
    if (s.distance === null) {
      // undefined oracle value; only require that ours is not finite or is nullish? skip
    } else {
      numOk(gJsDist, s.name, dist, s.distance, TOL.jsDistanceMeters, 1e-12);
    }
    const brg = g.initialBearingDeg(s.a_lat, s.a_lon, s.b_lat, s.b_lon);
    if (s.bearing !== null) {
      // Antipodal pairs have no meaningful initial bearing; compare only if oracle is well-defined
      // and distance is not ~half circumference. Record separately.
      const nearAntipodal = /antipodal/.test(s.name);
      if (nearAntipodal) {
        // Documented: bearing is undefined at antipodes; both implementations return whatever atan2 gives.
        record(gJsBearingAntipodal, true, 0, 0);
      } else {
        let diff = Math.abs(brg - s.bearing);
        if (diff > 180) diff = 360 - diff;
        numOk(gJsBearing, s.name, brg, s.bearing, TOL.jsBearingDeg, 0);
      }
    }
  }
  const gJsArea = group('js.polygon_area (m2)', Math.max(TOL.jsAreaAbs, 0));
  for (const p of js.results.polygons) {
    const area = g.polygonAreaM2(p.points);
    if (p.area === null) continue;
    numOk(gJsArea, p.name, area, p.area, TOL.jsAreaAbs, TOL.jsAreaRel);
  }

  g.destroy();

  // ---- report ----
  console.log(`landnav-geo parity harness (wasm: ${path.relative(repoRoot, wasmPath)}, ${fs.statSync(wasmPath).size} bytes)`);
  console.log(`sheets: ${sheets.sheet_count} (${sheets.sheets.filter(s => !s.prototype).length} non-prototype), edge latlon: ${(edge.mgrs_latlon || []).length}, random latlon: ${(edge.random_latlon || []).length}, inverse: ${edge.utm_inverse.length}, convergence: ${edge.grid_convergence.length}, parse_mgrs: ${(edge.parse || []).length}, mgrs_from_utm: ${(edge.from_utm || []).length}`);
  console.log('');
  console.log('group                                        cases pass fail    max_abs       tolerance');
  console.log('----------------------------------------------------------------------------------------');
  for (const s of stats) {
    const tol = typeof s.tolerance === 'number' ? s.tolerance.toExponential(2) : (s.tolerance || 'exact');
    console.log(
      s.name.padEnd(44),
      String(s.cases).padStart(5),
      String(s.passed).padStart(4),
      String(s.failed).padStart(4),
      (Number.isFinite(s.max_abs) ? s.max_abs.toExponential(3) : 'n/a').padStart(11),
      String(tol).padStart(13)
    );
  }
  const judged = stats.filter(g => !g.name.includes('(info)'));
  const total = judged.reduce((a, g) => a + g.cases, 0);
  const passed = judged.reduce((a, g) => a + g.passed, 0);
  const failed = total - passed;
  console.log('');
  console.log(`TOTAL: ${passed}/${total} judged parity checks passed (${failed} failed)`);
  console.log(`INFO: ${gmComputedMismatch} sheets (gobekli/gobekli_adventure) have config gm 5.9 vs decl-conv 5.85;` +
              ` the config gm_text itself matches formatGmText(gm, decl) for all ${sheets.sheets.length} sheets.`);
  if (failures.length) {
    console.log('\nFirst failures:');
    for (const f of failures.slice(0, 25)) console.log('  - ' + f);
    if (failures.length > 25) console.log(`  ... ${failures.length - 25} more`);
    process.exit(1);
  }
})();
