#!/usr/bin/env node
/*
 * Deterministic randomized parity/accuracy stress harness for landnav-geo.
 *
 * Compares the WASM module against:
 *   - tools/parity/oracle-rs (mgrs-convert 0.1.0 + geo.rs convergence recipe)
 *   - landnav-maps/web/js/map-core.js pure helpers (evaluated in a vm sandbox)
 *   - local reference transcriptions of src/declination.rs compact DMS / mils rules
 *
 * Usage:
 *   node tools/parity/stress.js [--points N] [--segments N] [--polygons N] [--format N]
 *                         [--zone-cases N] [--seed N] [--wasm PATH] [--oracle PATH]
 *                         [--map-core PATH]
 *
 * Exits 1 if any exact check fails or a numerical error exceeds its stated tolerance.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const cp = require('child_process');

const repoRoot = path.resolve(__dirname, '..', '..');
function arg(name, dflt) {
  const i = process.argv.indexOf('--' + name);
  if (i === -1 || i + 1 >= process.argv.length) return dflt;
  return process.argv[i + 1];
}
const N_POINTS = Number(arg('points', 2500));
const N_SEGMENTS = Number(arg('segments', 800));
const N_POLYGONS = Number(arg('polygons', 250));
const N_FORMAT = Number(arg('format', 5000));
const N_ZONE = Number(arg('zone-cases', 1500));
const SEED = Number(arg('seed', 0x5eed1234)) >>> 0;
const WASM_PATH = path.resolve(arg('wasm', path.join(repoRoot, 'adapters', 'landnav-geo-wasm', 'landnav_geo.wasm')));
const ORACLE = path.resolve(arg('oracle', path.join(__dirname, 'oracle-rs', 'target', 'release', 'landnav-geo-oracle')));
const MAP_CORE = path.resolve(arg('map-core', '/mnt/development/landnav-maps/web/js/map-core.js'));
const geo = require(path.join(repoRoot, 'adapters', 'landnav-geo-wasm', 'landnav_geo.js'));

function makeRng(seed) {
  let s = seed >>> 0 || 1;
  return function () {
    s ^= s << 13; s >>>= 0;
    s ^= s >>> 17;
    s ^= s << 5; s >>>= 0;
    return s / 4294967296;
  };
}
function loadMapCore() {
  const source = fs.readFileSync(MAP_CORE, 'utf8');
  const sandbox = { window: {}, console, URL, setTimeout };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox);
  const core = sandbox.window.LandnavMapCore || sandbox.global.LandnavMapCore;
  if (!core || !core.latLonToUtm) throw new Error('could not load LandnavMapCore from ' + MAP_CORE);
  return core;
}
function runOracle(lines) {
  const input = lines.join('\n') + '\n';
  const res = cp.spawnSync(ORACLE, [], { input, encoding: 'utf8', maxBuffer: 512 * 1024 * 1024 });
  if (res.error) throw res.error;
  if (res.status !== 0) throw new Error('oracle failed: ' + res.stderr);
  return res.stdout.replace(/\n$/, '').split('\n');
}
function fnum(x) { return String(Number(x)); }
function distAngular(a, b) {
  let d = Math.abs(a - b) % 360;
  if (d > 180) d = 360 - d;
  return d;
}
function roundTiesEven(x) {
  const f = Math.floor(x);
  const d = x - f;
  if (d < 0.5) return f;
  if (d > 0.5) return f + 1;
  return (f % 2 === 0) ? f : f + 1;
}
function dmsShortRef(value, precise) {
  const hemi = value >= 0 ? 'E' : 'W';
  const v = Math.abs(value);
  const deg = Math.trunc(v);
  const minutes = (v - deg) * 60;
  let minute = precise ? roundTiesEven(minutes) : Math.trunc(minutes);
  let d = deg;
  if (minute === 60) { d += 1; minute = 0; }
  return `${d}°${String(minute).padStart(2, '0')}′${hemi}`;
}
function gmMilsRef(deg) { return roundTiesEven(Math.abs(deg) * 17.7777778 / 10) * 10; }
function convMilsRef(deg) { return roundTiesEven(Math.abs(deg) * 17.7777778); }

const results = [];
function report(name, cases, failures, maxAbs, note) {
  results.push({ name, cases, failures, maxAbs, note });
  console.log(name.padEnd(44), String(cases).padStart(8), 'cases', String(failures).padStart(5), 'fail', (maxAbs == null ? '' : 'max=' + maxAbs.toExponential(3)).padEnd(16), note || '');
}

(async function main() {
  if (!fs.existsSync(ORACLE)) throw new Error('missing Rust oracle; build tools/parity/oracle-rs first: ' + ORACLE);
  const g = await geo.create(fs.readFileSync(WASM_PATH));
  const core = loadMapCore();
  const r = makeRng(SEED);
  let totalFails = 0;

  // ------------------------------------------------------------------ points
  const edgeFixture = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'edge_cases.json'), 'utf8'));
  const points = [];
  for (const p of edgeFixture.mgrs_latlon || []) points.push([p.lat, p.lon, 'edge:' + p.name]);
  const zoneEdges = [-180, -174, -168, -84, -78, -6, 0, 3, 6, 9, 12, 21, 33, 42, 60, 120, 174, 180];
  const latEdges = [-90, -80, -72, -64, -56, -8, 0, 8, 56, 64, 72, 80, 84, 90];
  for (let i = 0; i < N_POINTS; i++) {
    let lat, lon;
    const mode = i % 10;
    if (mode < 6) {
      lat = -90 + r() * 180;
      lon = -180 + r() * 360;
    } else if (mode < 8) {
      lat = latEdges[Math.floor(r() * latEdges.length)] + (r() - 0.5) * 2e-7;
      if (r() < 0.5) lat = Math.max(-90, Math.min(90, lat));
      lon = zoneEdges[Math.floor(r() * zoneEdges.length)] + (r() - 0.5) * 2e-7;
    } else if (mode === 8) {
      lat = -90 + r() * 180;
      lon = [-180, 180, -180 + 1e-9, 180 - 1e-9][Math.floor(r() * 4)];
    } else {
      // Norway + Svalbard band
      lat = 55 + r() * 30;
      lon = -1 + r() * 44;
    }
    lat = Math.max(-90, Math.min(90, lat));
    points.push([lat, lon, 'random' + i]);
  }
  const lines = points.map(p => `ll ${fnum(p[0])} ${fnum(p[1])}`);
  const out = runOracle(lines);
  function parseMgrsDigits(s) {
    let i = 0;
    while (i < s.length && s[i] >= '0' && s[i] <= '9') i++;
    i += 3; // band + col + row
    const digs = s.slice(i);
    const p = digs.length / 2;
    return { head: s.slice(0, i), e: Number(digs.slice(0, p)), n: Number(digs.slice(p)) };
  }
  function withinOneUm(a, b) {
    if (a.length !== b.length) return false;
    const da = parseMgrsDigits(a), db = parseMgrsDigits(b);
    if (da.head !== db.head) return false;
    return Math.abs(da.e - db.e) <= 1 && Math.abs(da.n - db.n) <= 1 && (da.e !== db.e || da.n !== db.n);
  }
  let fUtm = 0, fMgrs = 0, fZone = 0, maxE = 0, maxN = 0;
  let p11ExactMismatch = 0, p11WithinOneUm = 0;
  const mgrsMismatch = {};
  for (let i = 0; i < points.length; i++) {
    const [lat, lon] = points[i];
    const parts = out[i].split('\t');
    if (parts[0] !== 'ok') { fUtm++; continue; }
    const oZone = +parts[1], oNorth = parts[2] === '1';
    const oE = +parts[3], oN = +parts[4], o0 = parts[5], o5 = parts[6], o11 = parts[7];
    const u = g.utmForward(lat, lon);
    if (!u) { fUtm++; continue; }
    if (u.zone !== oZone || u.north !== oNorth) fZone++;
    const de = Math.abs(u.easting - oE), dn = Math.abs(u.northing - oN);
    maxE = Math.max(maxE, de); maxN = Math.max(maxN, dn);
    if (de > 1e-5 || dn > 1e-5) fUtm++;
    const g0 = g.mgrsSquare(lat, lon), g5 = g.mgrsAt(lat, lon, 5), g11 = g.mgrsAt(lat, lon, 11);
    if (g0 !== o0) { fMgrs++; mgrsMismatch.p0 = (mgrsMismatch.p0 || 0) + 1; }
    if (g5 !== o5) { fMgrs++; mgrsMismatch.p5 = (mgrsMismatch.p5 || 0) + 1; }
    if (g11 !== o11) {
      p11ExactMismatch++;
      if (withinOneUm(g11, o11)) p11WithinOneUm++;
      else { fMgrs++; mgrsMismatch.p11 = (mgrsMismatch.p11 || 0) + 1; }
    }
  }
  report('rust.oracle utm (zone/north/e/n)', points.length, fUtm + fZone, Math.max(maxE, maxN));
  report('rust.oracle mgrs p0/p5 exact', points.length * 2, fMgrs, null, JSON.stringify(mgrsMismatch));
  report('rust.oracle mgrs p11 (1um cell)', points.length, p11ExactMismatch ? p11ExactMismatch - p11WithinOneUm : 0, null,
    `exact_mismatch=${p11ExactMismatch} within_1um=${p11WithinOneUm}`);
  totalFails += fUtm + fZone + fMgrs;

  // --------------------------------------------------------------- from utm
  const utmCases = [];
  const zlines = [];
  for (let i = 0; i < N_ZONE; i++) {
    let zone, north, e, n;
    if (i % 7 === 0) {
      zone = 0; north = r() < 0.5;
      const lo = north ? 1200000 : 700000, hi = north ? 2800000 : 3300000;
      e = lo + r() * (hi - lo); n = lo + r() * (hi - lo);
    } else {
      zone = 1 + Math.floor(r() * 60); north = r() < 0.5;
      e = 50000 + r() * 900000;
      const absN = -9100000 + r() * 18700000;
      n = absN + (north ? 0 : 10000000);
    }
    const p = Math.floor(r() * 12);
    e = +e.toFixed(6); n = +n.toFixed(6);
    utmCases.push({ zone, north, e, n, p });
    zlines.push(`fromutmups ${zone} ${north ? 1 : 0} ${e} ${n} ${p}`);
  }
  const zout = runOracle(zlines);
  let fFrom = 0, fParse = 0, maxPLat = 0, maxPLon = 0;
  const validMgrs = [];
  for (let i = 0; i < utmCases.length; i++) {
    const c = utmCases[i], parts = zout[i].split('\t'), ok = parts[0] === 'ok';
    const got = g.mgrsFromUtm(c.zone, c.north, c.e, c.n, c.p);
    if (ok) {
      if (got !== parts[1]) { fFrom++; } else validMgrs.push(parts[1]);
    } else if (got !== null) fFrom++;
  }
  const mlines = validMgrs.map(s => 'parse\t' + s);
  if (mlines.length) {
    const mout = runOracle(mlines);
    for (let i = 0; i < validMgrs.length; i++) {
      const s = validMgrs[i], parts = mout[i].split('\t');
      if (parts[0] !== 'ok') { fParse++; continue; }
      const pm = g.parseMgrs(s);
      if (!pm || pm.canonical !== parts[1] || pm.zone !== +parts[2] || pm.north !== (parts[3] === '1')) { fParse++; continue; }
      const ll = g.mgrsToLatLon(s);
      if (!ll) { fParse++; continue; }
      const dl = Math.abs(ll.lat - (+parts[6])), dn2 = Math.abs(ll.lon - (+parts[7]));
      maxPLat = Math.max(maxPLat, dl); maxPLon = Math.max(maxPLon, dn2);
      if (dl > 1e-8 || dn2 > 1e-8) fParse++;
    }
  }
  report('rust.oracle mgrs_from_utm exact', utmCases.length, fFrom, null);
  report('rust.oracle parse_mgrs + center', validMgrs.length, fParse, Math.max(maxPLat, maxPLon));
  totalFails += fFrom + fParse;

  // ------------------------------------------------------------ JS points/dms
  let fJsUtm = 0, maxJsE = 0, maxJsN = 0, fJsDms = 0;
  for (let i = 0; i < points.length; i++) {
    const [lat, lon] = points[i];
    const ju = core.latLonToUtm(lon, lat);
    const gu = g.utmForwardJs(lat, lon);
    if (gu.zone !== ju.zone || gu.hemisphere !== ju.hemisphere) fJsUtm++;
    const de = Math.abs(gu.easting - ju.easting), dn = Math.abs(gu.northing - ju.northing);
    maxJsE = Math.max(maxJsE, de); maxJsN = Math.max(maxJsN, dn);
    if (de > 1e-4 || dn > 1e-4) fJsUtm++;
    const jd = core.formatDMS(lon, lat);
    if (g.formatDmsPair(lon, lat) !== jd) fJsDms++;
  }
  report('js map-core latLonToUtm', points.length, fJsUtm, Math.max(maxJsE, maxJsN));
  report('js map-core formatDMS exact', points.length, fJsDms, null);
  totalFails += fJsUtm + fJsDms;

  // --------------------------------------------------------------- segments
  const segments = [];
  const addSeg = (alat, alon, blat, blon, tag) => segments.push({ alat, alon, blat, blon, tag });
  addSeg(0, 0, 0, 0, 'same'); addSeg(0, 0, 0, 1, 'equator'); addSeg(0, 0, 0, -1, 'equator_w');
  addSeg(0, 0, 1, 0, 'meridian'); addSeg(0, 0, 0, 180, 'antipodal');
  addSeg(45, 0, -45, 180, 'antipodal2'); addSeg(89, 0, 90, 0, 'pole');
  addSeg(-89, 0, -90, 0, 'pole_s'); addSeg(0, 179.9, 0, -179.9, 'antimeridian');
  for (let i = 0; i < N_SEGMENTS; i++) {
    addSeg(-90 + r() * 180, -180 + r() * 360, -90 + r() * 180, -180 + r() * 360, 'random' + i);
  }
  let fHav = 0, fBrg = 0, maxHav = 0, maxBrg = 0, checkedBrg = 0;
  for (const s of segments) {
    const jd = core.haversineMeters([s.alon, s.alat], [s.blon, s.blat]);
    const gd = g.haversineMeters(s.alat, s.alon, s.blat, s.blon);
    const err = Math.abs(gd - jd);
    maxHav = Math.max(maxHav, err);
    // Near-antipodal haversine is ill-conditioned (asin(sqrt(h))); use 1e-8 relative tolerance.
    if (!(err <= Math.max(1e-4, Math.abs(jd) * 1e-8))) fHav++;
    const dist = Math.min(jd, Math.PI * 6371008.8 - jd);
    if (s.tag === 'antipodal' || s.tag === 'antipodal2' || dist < 1) continue;
    const jb = core.bearingDegrees([s.alon, s.alat], [s.blon, s.blat]);
    const gb = g.initialBearingDeg(s.alat, s.alon, s.blat, s.blon);
    const berr = distAngular(gb, jb);
    maxBrg = Math.max(maxBrg, berr);
    checkedBrg++;
    if (!(berr <= 1e-7)) fBrg++;
  }
  report('js map-core haversineMeters', segments.length, fHav, maxHav);
  report('js map-core bearing (defined)', checkedBrg, fBrg, maxBrg);
  totalFails += fHav + fBrg;

  // ---------------------------------------------------------------- polygons
  const polygons = [];
  polygons.push([[0, 0], [1, 0], [1, 1], [0, 1]], [[0, 0], [0, 1], [1, 1], [1, 0]], [[0, 0], [1, 0], [0, 1]], [[0, 0], [1, 0]], []);
  for (let i = 0; i < N_POLYGONS; i++) {
    const lat = -85 + r() * 170, lon = -180 + r() * 360;
    const dlat = 0.0001 + r() * 5, dlon = 0.0001 + r() * 5 / Math.max(0.1, Math.cos(lat * Math.PI / 180));
    const n = 3 + Math.floor(r() * 5);
    const poly = [];
    for (let k = 0; k < n; k++) {
      poly.push([Math.max(-180, Math.min(180, lon + (r() - 0.5) * dlon)), Math.max(-90, Math.min(90, lat + (r() - 0.5) * dlat))]);
    }
    polygons.push(poly);
  }
  let fArea = 0, maxArea = 0;
  for (const poly of polygons) {
    const ja = core.polygonAreaMeters2(poly);
    const ga = g.polygonAreaM2(poly);
    const err = Math.abs(ga - ja);
    maxArea = Math.max(maxArea, err);
    if (!(err <= Math.max(1e-3, Math.abs(ja) * 1e-9))) fArea++;
  }
  report('js map-core polygonAreaMeters2', polygons.length, fArea, maxArea);
  totalFails += fArea;

  // ------------------------------------------------------- glue path length
  let fPath = 0, maxPath = 0;
  let pathCases = 0;
  for (let i = 0; i < Math.max(50, N_POLYGONS); i++) {
    const n = i === 0 ? 2 : 2 + Math.floor(r() * 5);
    const poly = [];
    const lat0 = -80 + r() * 160, lon0 = -180 + r() * 360;
    for (let k = 0; k < n; k++) {
      poly.push([Math.max(-180, Math.min(180, lon0 + (r() - 0.5) * 4)), Math.max(-90, Math.min(90, lat0 + (r() - 0.5) * 4))]);
    }
    const got = g.pathLengthM(poly);
    let want = 0;
    for (let k = 1; k < n; k++) {
      const a = poly[k - 1], b = poly[k];
      want += g.haversineMeters(a[1], a[0], b[1], b[0]);
    }
    const err = Math.abs(got - want);
    maxPath = Math.max(maxPath, err);
    pathCases++;
    if (!(err <= Math.max(1e-4, Math.abs(want) * 1e-12))) fPath++;
  }
  report('glue pathLengthM vs haversine sum (m)', pathCases, fPath, maxPath);
  totalFails += fPath;

  // --------------------------------------------------------- format / mils
  const fmtValues = [0, -0, 0.25, 0.75, 1.25, 59.95, 59.949999, -59.95, 59.999, -59.999,
    1 / 60, 2 / 60, 1 - 1e-8, -1 + 1e-8, 89.99999, -89.99999, 179.99999, -179.99999, 60, 120];
  for (let i = 0; i < N_FORMAT; i++) {
    const mode = i % 5;
    let v;
    if (mode === 0) v = -180 + r() * 360;
    else if (mode === 1) v = -720 + r() * 1440;
    else if (mode === 2) {
      // near a minute rounding tie: deg + (m + 0.5)/60
      const deg = Math.floor(-180 + r() * 360);
      v = deg + (Math.floor(r() * 60) + 0.5) / 60;
    } else if (mode === 3) {
      // near seconds rollover
      const deg = Math.floor(r() * 360);
      v = deg + (59 + (59.9 + r() * 0.1) / 60) / 60;
    } else v = r() * 40 - 20;
    fmtValues.push(v);
  }
  let fShort = 0, fMils = 0;
  for (const v of fmtValues) {
    for (const precise of [true, false]) {
      if (g.formatDmsShort(v, precise) !== dmsShortRef(v, precise)) fShort++;
    }
    if (g.gmMils(v) !== gmMilsRef(v)) fMils++;
    if (g.convergenceMils(v) !== convMilsRef(v)) fMils++;
  }
  report('declination dms_short exact', fmtValues.length * 2, fShort, null);
  report('declination mils exact', fmtValues.length * 2, fMils, null);
  totalFails += fShort + fMils;

  // ------------------------------------------------------------- convergence
  const convCases = [];
  const clines = [];
  for (let i = 0; i < 500; i++) {
    const zone = 1 + Math.floor(r() * 60), north = r() < 0.5;
    const e = 150000 + r() * 700000;
    const n = north ? (100000 + r() * 8000000) : (900000 + r() * 9100000);
    convCases.push({ zone, north, e, n });
    clines.push(`conv ${zone} ${north ? 1 : 0} ${e.toFixed(6)} ${n.toFixed(6)}`);
  }
  const cout = runOracle(clines);
  let fConv = 0, maxConv = 0, convChecked = 0;
  for (let i = 0; i < convCases.length; i++) {
    const c = convCases[i], parts = cout[i].split('\t');
    if (parts[0] !== 'ok') continue;
    const got = g.gridConvergence(c.zone, c.north, c.e, c.n);
    if (got === null) { fConv++; continue; }
    const err = Math.abs(got - (+parts[1]));
    maxConv = Math.max(maxConv, err);
    convChecked++;
    if (!(err <= 1e-8)) fConv++;
  }
  report('rust.oracle grid_convergence', convChecked, fConv, maxConv);
  totalFails += fConv;

  g.destroy();
  console.log('');
  console.log(`stress seed=${SEED} wasm=${path.basename(WASM_PATH)} total_failures=${totalFails}`);
  if (totalFails > 0) process.exit(1);
})();
