#!/usr/bin/env node
/*
 * Comprehensive, reproducible benchmark matrix for landnav-geo vs its oracles.
 *
 * Usage:
 *   node run.js [--out results.json]
 *
 * Backends:
 *   - blood-native:  native Blood executable (../native-blood/bench-native)
 *   - blood-wasm:    adapters/landnav-geo-wasm/{landnav_geo.wasm,landnav_geo.js} glue (in Node)
 *   - map-core-js:   landnav-maps/web/js/map-core.js evaluated in Node `vm`
 *   - rust-native:   Rust bench using mgrs-convert 0.1.0 + hand-written parity mirrors
 *
 * Methodology: same points/inputs, WARMUP=5000 iterations, 5 timed trials per op,
 * checksum accumulated and reported (prevents dead-code elimination), median of the
 * 5 trials as the headline number, plus min/raw trials in JSON. No file in either
 * source repo is modified.
 */
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { spawnSync } = require('child_process');

const ROOT = path.resolve(__dirname);
const BLOOD_REPO = path.resolve(ROOT, '..');
const MAPS_REPO = process.env.LANDNAV_MAPS || '/mnt/development/landnav-maps';

const NATIVE_BIN = path.join(ROOT, 'native', 'bench-native');
const RUST_BIN = path.join(ROOT, 'rust-oracle', 'target', 'release', 'landnav-rust-bench');
const WASM_PATH = path.join(BLOOD_REPO, 'adapters', 'landnav-geo-wasm', 'landnav_geo.wasm');
const GLUE_PATH = path.join(BLOOD_REPO, 'adapters', 'landnav-geo-wasm', 'landnav_geo.js');
const MAP_CORE_PATH = process.env.LANDNAV_MAP_CORE || path.join(MAPS_REPO, 'web', 'js', 'map-core.js');

const WARM = 5000;
const TRIALS = 5;

const PTS = [
  [37.860342945, -83.597444784],
  [-13.163413425, -72.550732725],
  [19.416750963, -155.261765003],
  [64.237628226, -21.123720684],
  [-33.939744173, 18.408708237],
  [27.984582462, 86.883054676],
  [43.178227211, -79.025184647],
  [-25.34275612, 131.061767081],
];
const DMS_TEXTS = ['37°51′37.2″N', '83°35′50.8″W', '33°51′46.6″ S', '98°35′03.6″ W'];
const DEG_TEXTS = ['37.860342945', '-83.597444784', '33.8629444444', '-98.5843333333'];
const LL_DMS_TEXTS = [
  '37°54′47.1″ N  83°39′22.2″ W',
  '33°51′46.6″S  151°12′33.4″E',
  '19°25′00.3″N  155°15′42.4″W',
  '-13°09′48.3″N  72°33′02.6″W',
];
const MGRS_TEXTS = ['5Q KB', '05QKB', '17s kb', '18LYL'];
const MGRS_FULL_TEXTS = ['17SKB7150093499', '05QKB6249948499', '18LYL6549943500', '32VJM6564066593'];
const MGRS_NORM_TEXTS = [' 17skb7150093499 ', '05qkb', '17SKB', 'ZAH0000000000'];
const PTS_LONLAT = PTS.map(([lat, lon]) => [lon, lat]);
const POLYS_LONLAT = [];
for (let r = 0; r < 8; r++) {
  const poly = [];
  for (let k = 0; k < 4; k++) poly.push(PTS_LONLAT[(r + k) % 8]);
  POLYS_LONLAT.push(poly);
}

// Per-op iteration counts: grid convergence mirrors the existing bench.js N/2.
const N = {
  utm_forward: 100000,
  utm_forward_js: 100000,
  utm_inverse: 100000,
  mgrs_square: 100000,
  mgrs_at_5: 100000,
  mgrs_from_utm: 100000,
  parse_mgrs: 100000,
  normalize_mgrs: 100000,
  mgrs_to_utm: 100000,
  mgrs_to_latlon: 100000,
  normalize_mgrs_square: 100000,
  grid_convergence: 50000,
  format_dms_pair: 100000,
  format_dms: 100000,
  format_dms_short: 100000,
  parse_dms: 100000,
  parse_degrees: 100000,
  parse_latlon_dms: 100000,
  gm_angle: 100000,
  gm_mils: 100000,
  convergence_mils: 100000,
  format_gm_text: 100000,
  format_gm_angle: 100000,
  haversine_m: 100000,
  initial_bearing_deg: 100000,
  polygon_area_m2: 100000,
  path_length_m: 100000,
};
const OP_ORDER = Object.keys(N);

function median(values) {
  const a = values.slice().sort((x, y) => x - y);
  const m = a.length >> 1;
  return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2;
}

function statsFor(n, trials) {
  const med = median(trials);
  const min = Math.min(...trials);
  const nsPerOp = med / n;
  const minNsPerOp = min / n;
  return {
    n,
    trials_ns: trials,
    median_ns: med,
    min_ns: min,
    ns_per_op: nsPerOp,
    min_ns_per_op: minNsPerOp,
    ops_per_s: 1e9 / nsPerOp,
    max_ops_per_s: 1e9 / minNsPerOp,
  };
}

function parseTsv(text, prefix) {
  const out = {};
  for (const line of text.split(/\r?\n/)) {
    if (!line.startsWith(prefix + '\t')) continue;
    const p = line.split('\t');
    const name = p[1];
    const n = Number(p[2]);
    const trials = p.slice(3, 3 + TRIALS).map(Number);
    const checksum = Number(p[3 + TRIALS]);
    out[name] = { ...statsFor(n, trials), checksum };
  }
  return out;
}

function runChild(bin, args, label) {
  const t0 = process.hrtime.bigint();
  const r = spawnSync(bin, args, { encoding: 'utf8', maxBuffer: 16 * 1024 * 1024 });
  const wallMs = Number(process.hrtime.bigint() - t0) / 1e6;
  if (r.status !== 0) {
    throw new Error(label + ' exited ' + r.status + ': ' + r.stderr);
  }
  return { stdout: r.stdout, wallMs };
}

function measureSpawn(bin, runs) {
  const times = [];
  for (let i = 0; i < runs; i++) {
    const t0 = process.hrtime.bigint();
    const r = spawnSync(bin, ['startup'], { encoding: 'utf8' });
    const ms = Number(process.hrtime.bigint() - t0) / 1e6;
    if (r.status !== 0 || !String(r.stdout).includes('startup-ok')) {
      throw new Error('startup check failed for ' + bin + ': ' + r.status + ' ' + r.stderr);
    }
    times.push(ms);
  }
  return { runs, samples_ms: times, median_ms: median(times), min_ms: Math.min(...times) };
}

function bench(label, n, fn) {
  for (let i = 0; i < Math.min(WARM, n); i++) fn(i);
  const trials = [];
  let last = 0;
  for (let t = 0; t < TRIALS; t++) {
    let chk = 0;
    const t0 = process.hrtime.bigint();
    for (let i = 0; i < n; i++) chk += fn(i);
    const dt = Number(process.hrtime.bigint() - t0);
    last = chk;
    trials.push(dt);
  }
  return { ...statsFor(n, trials), checksum: last };
}

function loadMapCore(mapCorePath) {
  const source = fs.readFileSync(mapCorePath, 'utf8');
  const sandbox = { window: {}, console, URL, setTimeout };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox);
  return sandbox.window.LandnavMapCore || sandbox.global.LandnavMapCore;
}

(async function main() {
  const outArgIndex = process.argv.indexOf('--out');
  const outPath = outArgIndex >= 0 ? path.resolve(process.argv[outArgIndex + 1]) : path.join(ROOT, 'results.json');

  // ---------- native children ----------
  const nativeRun = runChild(NATIVE_BIN, [], 'blood-native');
  const rustRun = runChild(RUST_BIN, [], 'rust-native');
  const native = parseTsv(nativeRun.stdout, 'BENCH');
  const rust = parseTsv(rustRun.stdout, 'RUST');

  const startup = {
    'blood-native': measureSpawn(NATIVE_BIN, 7),
    'rust-native': measureSpawn(RUST_BIN, 7),
  };
  startup['blood-native'].full_run_ms = nativeRun.wallMs;
  startup['rust-native'].full_run_ms = rustRun.wallMs;

  // ---------- WASM ----------
  const geo = require(GLUE_PATH);
  const wasmBytes = fs.readFileSync(WASM_PATH);
  const wasmInitTrials = [];
  for (let t = 0; t < 5; t++) {
    const t0 = process.hrtime.bigint();
    const inst = await geo.create(wasmBytes);
    const ms = Number(process.hrtime.bigint() - t0) / 1e6;
    if (inst.abiVersion() !== 1) throw new Error('unexpected ABI');
    inst.destroy();
    wasmInitTrials.push(ms);
  }
  const tGlue0 = process.hrtime.bigint();
  require(GLUE_PATH);
  const glueRequireMs = Number(process.hrtime.bigint() - tGlue0) / 1e6;

  const tWasm0 = process.hrtime.bigint();
  const g = await geo.create(wasmBytes);
  const wasmReadyMs = Number(process.hrtime.bigint() - tWasm0) / 1e6;

  const wasm = {};
  wasm.utm_forward = bench('wasm utm_forward', N.utm_forward, i => {
    const p = PTS[i % 8]; const u = g.utmForward(p[0], p[1]); return u.easting + u.northing;
  });
  wasm.utm_forward_js = bench('wasm utm_forward_js', N.utm_forward_js, i => {
    const p = PTS[i % 8]; const u = g.utmForwardJs(p[0], p[1]); return u.easting + u.northing;
  });
  const wasmUtms = PTS.map(p => g.utmForward(p[0], p[1]));
  wasm.utm_inverse = bench('wasm utm_inverse', N.utm_inverse, i => {
    const u = wasmUtms[i % 8]; const ll = g.utmInverse(u.zone, u.north, u.easting, u.northing); return ll.lat + ll.lon;
  });
  wasm.mgrs_square = bench('wasm mgrs_square', N.mgrs_square, i => {
    const p = PTS[i % 8]; return g.mgrsSquare(p[0], p[1]).length;
  });
  wasm.mgrs_at_5 = bench('wasm mgrs_at_5', N.mgrs_at_5, i => {
    const p = PTS[i % 8]; return g.mgrsAt(p[0], p[1], 5).length;
  });
  wasm.mgrs_from_utm = bench('wasm mgrs_from_utm', N.mgrs_from_utm, i => {
    const u = wasmUtms[i % 8]; const s = g.mgrsFromUtm(u.zone, u.north, u.easting, u.northing, 5);
    return s ? s.length : 0;
  });
  wasm.parse_mgrs = bench('wasm parse_mgrs', N.parse_mgrs, i => {
    const p = g.parseMgrs(MGRS_FULL_TEXTS[i % 4]); return p ? p.precision : 0;
  });
  wasm.normalize_mgrs = bench('wasm normalize_mgrs', N.normalize_mgrs, i => {
    const s = g.normalizeMgrs(MGRS_NORM_TEXTS[i % 4]); return s ? s.length : 0;
  });
  wasm.mgrs_to_utm = bench('wasm mgrs_to_utm', N.mgrs_to_utm, i => {
    const u = g.mgrsToUtm(MGRS_FULL_TEXTS[i % 4]); return u ? u.easting + u.northing : 0;
  });
  wasm.mgrs_to_latlon = bench('wasm mgrs_to_latlon', N.mgrs_to_latlon, i => {
    const ll = g.mgrsToLatLon(MGRS_FULL_TEXTS[i % 4]); return ll ? ll.lat + ll.lon : 0;
  });
  wasm.normalize_mgrs_square = bench('wasm normalize_mgrs_square', N.normalize_mgrs_square, i => {
    return g.normalizeMgrsSquare(MGRS_TEXTS[i % 4]).length;
  });
  wasm.grid_convergence = bench('wasm grid_convergence', N.grid_convergence, i => {
    return g.gridConvergence(17, true, 271500.0, 4193500.0 + (i % 100));
  });
  wasm.format_dms_pair = bench('wasm format_dms_pair', N.format_dms_pair, i => {
    const p = PTS[i % 8]; return g.formatDmsPair(p[1], p[0]).length;
  });
  wasm.format_dms = bench('wasm format_dms', N.format_dms, i => {
    const p = PTS[i % 8]; return g.formatDms(p[1], 'lon', 1).length;
  });
  wasm.format_dms_short = bench('wasm format_dms_short', N.format_dms_short, i => {
    const p = PTS[i % 8]; return g.formatDmsShort(p[1], true).length;
  });
  wasm.parse_dms = bench('wasm parse_dms', N.parse_dms, i => g.parseDms(DMS_TEXTS[i % 4]) ?? 0.0);
  wasm.parse_degrees = bench('wasm parse_degrees', N.parse_degrees, i => g.parseDegrees(DEG_TEXTS[i % 4]) ?? 0.0);
  wasm.parse_latlon_dms = bench('wasm parse_latlon_dms', N.parse_latlon_dms, i => {
    const ll = g.parseLatLonDms(LL_DMS_TEXTS[i % 4]); return ll ? ll.lat + ll.lon : 0.0;
  });
  wasm.gm_angle = bench('wasm gm_angle', N.gm_angle, i => {
    return g.gmAngle(-6.0 - (i % 100) * 0.01, -1.5 - (i % 50) * 0.01);
  });
  wasm.gm_mils = bench('wasm gm_mils', N.gm_mils, i => g.gmMils(-5.0 - (i % 100) * 0.01));
  wasm.convergence_mils = bench('wasm convergence_mils', N.convergence_mils, i => {
    return g.convergenceMils(-1.5 - (i % 100) * 0.01);
  });
  wasm.format_gm_text = bench('wasm format_gm_text', N.format_gm_text, i => {
    return g.formatGmText(-4.0 - (i % 100) * 0.01, -6.6).length;
  });
  wasm.format_gm_angle = bench('wasm format_gm_angle', N.format_gm_angle, i => {
    return g.formatGmAngle(-4.0 - (i % 100) * 0.01).length;
  });
  wasm.haversine_m = bench('wasm haversine_m', N.haversine_m, i => {
    const a = PTS[i % 8]; const b = PTS[(i + 1) % 8];
    return g.haversineMeters(a[0], a[1], b[0], b[1]);
  });
  wasm.initial_bearing_deg = bench('wasm initial_bearing_deg', N.initial_bearing_deg, i => {
    const a = PTS[i % 8]; const b = PTS[(i + 1) % 8];
    return g.initialBearingDeg(a[0], a[1], b[0], b[1]);
  });
  wasm.polygon_area_m2 = bench('wasm polygon_area_m2', N.polygon_area_m2, i => {
    return g.polygonAreaM2(POLYS_LONLAT[i % 8]);
  });
  wasm.path_length_m = bench('wasm path_length_m', N.path_length_m, i => {
    return g.pathLengthM(POLYS_LONLAT[i % 8]);
  });
  g.destroy();

  // ---------- map-core.js in vm ----------
  const jsLoadTrials = [];
  for (let t = 0; t < 5; t++) {
    const t0 = process.hrtime.bigint();
    loadMapCore(MAP_CORE_PATH);
    jsLoadTrials.push(Number(process.hrtime.bigint() - t0) / 1e6);
  }
  const core = loadMapCore(MAP_CORE_PATH);
  const js = {};
  js.utm_forward_js = bench('js utm_forward_js', N.utm_forward_js, i => {
    const p = PTS[i % 8]; const u = core.latLonToUtm(p[1], p[0]); return u.easting + u.northing;
  });
  js.format_dms_pair = bench('js format_dms_pair', N.format_dms_pair, i => {
    const p = PTS[i % 8]; return core.formatDMS(p[1], p[0]).length;
  });
  js.haversine_m = bench('js haversine_m', N.haversine_m, i => {
    return core.haversineMeters(PTS_LONLAT[i % 8], PTS_LONLAT[(i + 1) % 8]);
  });
  js.initial_bearing_deg = bench('js initial_bearing_deg', N.initial_bearing_deg, i => {
    return core.bearingDegrees(PTS_LONLAT[i % 8], PTS_LONLAT[(i + 1) % 8]);
  });
  js.polygon_area_m2 = bench('js polygon_area_m2', N.polygon_area_m2, i => {
    return core.polygonAreaMeters2(POLYS_LONLAT[i % 8]);
  });

  // ---------- metadata ----------
  const sizes = {
    'blood-native': fs.statSync(NATIVE_BIN).size,
    'blood-wasm': fs.statSync(WASM_PATH).size,
    'blood-wasm-glue-js': fs.statSync(GLUE_PATH).size,
    'map-core-js': fs.statSync(MAP_CORE_PATH).size,
    'rust-native': fs.statSync(RUST_BIN).size,
  };
  const loading = {
    'blood-native': startup['blood-native'],
    'rust-native': startup['rust-native'],
    'blood-wasm': {
      wasm_bytes: sizes['blood-wasm'],
      compile_instantiate_samples_ms: wasmInitTrials,
      compile_instantiate_median_ms: median(wasmInitTrials),
      ready_ms: wasmReadyMs,
      glue_require_ms: glueRequireMs,
    },
    'map-core-js': {
      source_bytes: sizes['map-core-js'],
      load_eval_samples_ms: jsLoadTrials,
      load_eval_median_ms: median(jsLoadTrials),
    },
  };

  const results = {
    meta: {
      node: process.version,
      platform: process.platform + '/' + process.arch,
      warmup_iters: WARM,
      timed_trials: TRIALS,
      metric: 'median of 5 trials; ops/s = 1e9 / (median_ns / n)',
      source_repo_untouched: true,
      caveats: [
        'Rust ops utm_forward, utm_inverse, mgrs_square, mgrs_at_5, mgrs_from_utm, parse_mgrs, normalize_mgrs, mgrs_to_utm, mgrs_to_latlon and grid_convergence use mgrs-convert 0.1.0; other Rust rows are hand-written parity mirrors, not crate APIs.',
        'WASM numbers go through adapters/landnav-geo-wasm/landnav_geo.js glue (object/string/UTF-8 marshalling and polygon buffer alloc included).',
        'JS map-core runs inside Node vm; only latLonToUtm/formatDMS/haversine/bearing/area exist there (no inverse, MGRS, DMS parser, G-M/mils, convergence).',
        'Blood polygon_area_m2/path_length_m take Vec<LatLon> by value, so native Rust mirror and Blood build a 4-point Vec per call; JS map-core uses a prebuilt array.',
        'Blood native/Rust timers use monotonic ns clocks inside the process with same 5000-iter warmup and 5 trials; JS/WASM use process.hrtime.bigint().',
        'map-core.js formatDMS string lengths are UTF-16 code units; Blood/Rust use UTF-8 bytes (checksums differ; timing workload is equivalent).',
      ],
    },
    sizes_bytes: sizes,
    loading,
    results: {
      'blood-native': native,
      'blood-wasm': wasm,
      'map-core-js': js,
      'rust-native': rust,
    },
  };
  fs.writeFileSync(outPath, JSON.stringify(results, null, 2));

  // ---------- report ----------
  const fmt = (v, d = 1) => (v === undefined ? '–' : v.toFixed(d));
  console.log('Node ' + process.version + ' on ' + process.platform + '/' + process.arch +
    ' | warmup ' + WARM + ' | ' + TRIALS + ' trials | median ns/op (ops/s)');
  console.log('');
  console.log('| op | Blood native | Blood WASM (glue) | JS map-core | Rust native |');
  console.log('|---|---:|---:|---:|---:|');
  function cell(r) {
    if (!r) return '–';
    return fmt(r.ns_per_op) + ' (' + Math.round(r.ops_per_s).toLocaleString('en-US') + '/s)';
  }
  for (const op of OP_ORDER) {
    console.log('| ' + op + ' | ' + cell(native[op]) + ' | ' + cell(wasm[op]) + ' | ' + cell(js[op]) + ' | ' + cell(rust[op]) + ' |');
  }
  console.log('');
  console.log('Sizes (bytes):', JSON.stringify(sizes));
  console.log('Startup/load (median ms):');
  for (const [k, v] of Object.entries(loading)) {
    if (k === 'blood-native' || k === 'rust-native') {
      console.log('  ' + k.padEnd(14), 'startup=' + fmt(v.median_ms, 2), 'min=' + fmt(v.min_ms, 2), 'full-bench-wall=' + fmt(v.full_run_ms, 1));
    } else if (k === 'blood-wasm') {
      console.log('  ' + k.padEnd(14), 'compile+instantiate=' + fmt(v.compile_instantiate_median_ms, 2), 'ready=' + fmt(v.ready_ms, 2), 'glue require=' + fmt(v.glue_require_ms, 3));
    } else {
      console.log('  ' + k.padEnd(14), 'load+eval=' + fmt(v.load_eval_median_ms, 2));
    }
  }
  console.log('');
  console.log('Wrote', outPath);
})().catch(err => { console.error(err); process.exit(1); });
