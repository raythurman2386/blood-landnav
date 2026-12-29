#!/usr/bin/env node
/*
 * Independent PROJ accuracy check for grid convergence, UTM forward and UTM inverse.
 * Uses the installed `cs2cs` CLI (PROJ) as a second geodesy oracle besides mgrs-convert.
 *
 * Usage: node tools/parity/accuracy_proj.js [--wasm PATH] [--cs2cs cs2cs]
 * Skips cleanly (exit 0) if cs2cs is unavailable. Exits 1 if errors exceed tolerances.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const cp = require('child_process');
const repoRoot = path.resolve(__dirname, '..', '..');
function arg(name, dflt) {
  const i = process.argv.indexOf('--' + name);
  return i >= 0 && i + 1 < process.argv.length ? process.argv[i + 1] : dflt;
}
const WASM = path.resolve(arg('wasm', path.join(repoRoot, 'adapters', 'landnav-geo-wasm', 'landnav_geo.wasm')));
const CS2CS = arg('cs2cs', 'cs2cs');
const geo = require(path.join(repoRoot, 'adapters', 'landnav-geo-wasm', 'landnav_geo.js'));
const TOL_CONV = 1e-8, TOL_UTM = 1e-4, TOL_INV = 1e-8;
function projUtm(zone, north) {
  return `+proj=utm +zone=${zone} ${north ? '' : '+south '}+datum=WGS84 +units=m +no_defs`;
}
const LL = '+proj=longlat +datum=WGS84 +no_defs';
function cs(source, target, input) {
  const r = cp.spawnSync(CS2CS, [source, '+to', target, '-f', '%.12f'], { input, encoding: 'utf8' });
  if (r.error) return null;
  if (r.status !== 0) throw new Error('cs2cs failed: ' + r.stderr);
  return r.stdout.trim().split(/\s+/).map(Number);
}
(async function main() {
  const probe = cp.spawnSync(CS2CS, [LL, '+to', LL], { input: '0 0\n', encoding: 'utf8' });
  if (probe.error || probe.status !== 0) {
    console.log('cs2cs unavailable; skipping PROJ accuracy check');
    return;
  }
  const sheets = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'sheets.json'), 'utf8')).sheets;
  const g = await geo.create(fs.readFileSync(WASM));
  let n = 0, maxConv = 0, maxFwd = 0, maxInv = 0, worst = '';
  for (const s of sheets) {
    if (!s.north && s.center.lat > 0) continue;
    const c = s.center, p = projUtm(s.zone, s.north);
    const ll = cs(p, LL, `${c.e} ${c.n}\n`);
    const fwd = cs(LL, p, `${c.lon} ${c.lat}\n`);
    if (!ll || !fwd) continue;
    const projLon = ll[0], projLat = ll[1];
    const back = cs(LL, p, `${projLon} ${projLat + 0.05}\n`);
    const projConv = -Math.atan2(back[0] - c.e, back[1] - c.n) * 180 / Math.PI;
    const oursConv = g.gridConvergence(s.zone, s.north, c.e, c.n);
    const errConv = Math.abs(oursConv - projConv);
    const oursFwd = g.utmForward(c.lat, c.lon);
    const errFwd = Math.max(Math.abs(oursFwd.easting - fwd[0]), Math.abs(oursFwd.northing - fwd[1]));
    const oursInv = g.utmInverse(s.zone, s.north, c.e, c.n);
    const errInv = Math.max(Math.abs(oursInv.lat - projLat), Math.abs(oursInv.lon - projLon));
    if (errConv > maxConv) { maxConv = errConv; worst = s.slug + ':convergence'; }
    if (errFwd > maxFwd) { maxFwd = errFwd; if (errFwd > TOL_UTM) worst = s.slug + ':forward'; }
    if (errInv > maxInv) { maxInv = errInv; if (errInv > TOL_INV) worst = s.slug + ':inverse'; }
    n++;
  }
  g.destroy();
  console.log(`PROJ(cs2cs) accuracy over ${n} sheet centers:`);
  console.log(`  grid_convergence max abs error: ${maxConv.toExponential(3)} deg (tol ${TOL_CONV})`);
  console.log(`  utm_forward      max abs error: ${maxFwd.toExponential(3)} m   (tol ${TOL_UTM})`);
  console.log(`  utm_inverse      max abs error: ${maxInv.toExponential(3)} deg (tol ${TOL_INV})`);
  if (maxConv > TOL_CONV || maxFwd > TOL_UTM || maxInv > TOL_INV) {
    console.log('  FAILED near ' + worst);
    process.exit(1);
  }
  console.log('  OK');
})();
