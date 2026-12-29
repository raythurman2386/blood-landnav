#!/usr/bin/env node
/*
 * Small reproducible microbenchmark for landnav-geo WASM vs map-core.js pure helpers.
 *
 * Usage: node bench/bench.js [path/to/landnav_geo.wasm] [path/to/map-core.js]
 * Defaults use ../adapters/landnav-geo-wasm/landnav_geo.wasm and /mnt/development/landnav-maps/web/js/map-core.js.
 * Numbers are machine- and Node-version-dependent; use for relative sanity, not absolute performance claims.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const geo = require('../adapters/landnav-geo-wasm/landnav_geo.js');

function loadMapCore(mapCorePath) {
  const source = fs.readFileSync(mapCorePath, 'utf8');
  const sandbox = { window: {}, console, URL, setTimeout };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox);
  return sandbox.window.LandnavMapCore || sandbox.global.LandnavMapCore;
}

function bench(label, n, fn) {
  for (let i = 0; i < Math.min(n, 2000); i++) fn(i);
  const t0 = process.hrtime.bigint();
  let sink = 0;
  for (let i = 0; i < n; i++) {
    const v = fn(i);
    sink += typeof v === 'number' ? v : (v ? String(v).length : 0);
  }
  const dt = Number(process.hrtime.bigint() - t0) / 1e9;
  const ops = n / dt;
  console.log(label.padEnd(38), String(n).padStart(9), 'ops', (dt * 1000).toFixed(1).padStart(9), 'ms', ops.toFixed(0).padStart(12), 'ops/s', (1e9 / ops).toFixed(1).padStart(8), 'ns/op', 'sink=' + (sink % 1000));
  return ops;
}

(async function main() {
  const wasmPath = path.resolve(process.argv[2] || path.join(__dirname, '..', 'adapters', 'landnav-geo-wasm', 'landnav_geo.wasm'));
  const mapCorePath = path.resolve(process.argv[3] || '/mnt/development/landnav-maps/web/js/map-core.js');
  const t0 = process.hrtime.bigint();
  const g = await geo.create(fs.readFileSync(wasmPath));
  const initMs = Number(process.hrtime.bigint() - t0) / 1e6;
  const core = loadMapCore(mapCorePath);
  const pts = [
    [37.860342945, -83.597444784],
    [-13.163413425, -72.550732725],
    [19.416750963, -155.261765003],
    [64.237628226, -21.123720684],
    [-33.939744173, 18.408708237],
    [27.984582462, 86.883054676],
    [43.178227211, -79.025184647],
    [-25.34275612, 131.061767081],
  ];
  console.log('wasm bytes:', fs.statSync(wasmPath).size, '| instantiate+compile ms:', initMs.toFixed(2));
  console.log('node:', process.version, '| platform:', process.platform + '/' + process.arch);
  console.log('');
  const N = 100000;
  const wasmUtm = bench('wasm utmForward (Karney)', N, i => g.utmForward(pts[i % pts.length][0], pts[i % pts.length][1]).easting);
  const wasmUtmJs = bench('wasm utmForwardJs (Snyder)', N, i => g.utmForwardJs(pts[i % pts.length][0], pts[i % pts.length][1]).easting);
  const jsUtm = bench('js map-core latLonToUtm', N, i => { const p = pts[i % pts.length]; return core.latLonToUtm(p[1], p[0]).easting; });
  const wasmMgrs = bench('wasm mgrsSquare (Karney)', N, i => g.mgrsSquare(pts[i % pts.length][0], pts[i % pts.length][1]));
  bench('wasm mgrsAt precision 5', N, i => g.mgrsAt(pts[i % pts.length][0], pts[i % pts.length][1], 5));
  const wasmHav = bench('wasm haversineMeters', N, i => { const a = pts[i % pts.length]; const b = pts[(i + 1) % pts.length]; return g.haversineMeters(a[0], a[1], b[0], b[1]); });
  const jsHav = bench('js map-core haversineMeters', N, i => { const a = pts[i % pts.length]; const b = pts[(i + 1) % pts.length]; return core.haversineMeters([a[1], a[0]], [b[1], b[0]]); });
  const wasmDms = bench('wasm formatDmsPair', N, i => { const p = pts[i % pts.length]; return g.formatDmsPair(p[1], p[0]); });
  const jsDms = bench('js map-core formatDMS', N, i => { const p = pts[i % pts.length]; return core.formatDMS(p[1], p[0]); });
  const wasmConv = bench('wasm gridConvergence', N / 2, i => g.gridConvergence(17, true, 271500, 4193500 + (i % 100)));
  bench('wasm gmMils', N, i => g.gmMils(-5.0 - (i % 100) * 0.01));
  g.destroy();
  console.log('');
  console.log('ratios (wasm/js): utmForwardJs', (wasmUtmJs / jsUtm).toFixed(2), '| haversine', (wasmHav / jsHav).toFixed(2), '| formatDMS', (wasmDms / jsDms).toFixed(2), '| utmForward(Karney)', (wasmUtm / jsUtm).toFixed(2), '| mgrsSquare', (wasmMgrs / jsUtm).toFixed(2));
})();
