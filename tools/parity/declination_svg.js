#!/usr/bin/env node
/*
 * Exact parity check for declination_svg against landnav-maps/scripts/declination_*.svg.
 * Skips cleanly (exit 0) when the landnav-maps checkout is not present.
 * Usage: node tools/parity/declination_svg.js [--wasm PATH] [--landnav-maps DIR]
 */
'use strict';
const fs = require('fs');
const path = require('path');
const repoRoot = path.resolve(__dirname, '..', '..');
function arg(name, dflt) {
  const i = process.argv.indexOf('--' + name);
  return i >= 0 && i + 1 < process.argv.length ? process.argv[i + 1] : dflt;
}
const WASM = path.resolve(arg('wasm', path.join(repoRoot, 'adapters', 'landnav-geo-wasm', 'landnav_geo.wasm')));
const MAPS = path.resolve(arg('landnav-maps', '/mnt/development/landnav-maps'));
const geo = require(path.join(repoRoot, 'adapters', 'landnav-geo-wasm', 'landnav_geo.js'));
function deep(a, b) {
  if (a && b && typeof a === 'object' && typeof b === 'object' && !Array.isArray(a)) {
    const out = { ...a };
    for (const k of Object.keys(b)) out[k] = deep(out[k], b[k]);
    return out;
  }
  return b;
}
function loadCfg(slug, cache) {
  if (cache[slug]) return cache[slug];
  const raw = JSON.parse(fs.readFileSync(path.join(MAPS, 'areas', slug + '.json'), 'utf8'));
  const merged = raw.extends ? deep(loadCfg(raw.extends, cache), raw) : raw;
  cache[slug] = merged;
  return merged;
}
(async () => {
  if (!fs.existsSync(MAPS) || !fs.existsSync(path.join(MAPS, 'areas'))) {
    console.log('landnav-maps checkout not found; skipping declination SVG parity');
    return;
  }
  const g = await geo.create(fs.readFileSync(WASM));
  const cache = {};
  const seen = new Set();
  let checked = 0, bad = 0;
  for (const f of fs.readdirSync(path.join(MAPS, 'areas')).filter(x => x.endsWith('.json')).sort()) {
    const cfg = loadCfg(f.slice(0, -5), cache);
    const d = cfg.declination;
    if (!d || d.decl == null || d.conv == null || d.gm == null || d.year == null) continue;
    if (seen.has(d.asset)) continue;
    seen.add(d.asset);
    const stem = d.asset.replace(/\.png$/, '');
    const svgPath = path.join(MAPS, 'scripts', stem + '.svg');
    if (!fs.existsSync(svgPath)) continue;
    const want = fs.readFileSync(svgPath, 'utf8');
    const got = g.declinationSvg(d.decl, d.conv, d.gm, String(d.year));
    checked++;
    if (got !== want) {
      bad++;
      console.log('MISMATCH', stem, got == null ? 'null' : got.length, want.length);
    }
  }
  g.destroy();
  console.log(`declination SVG parity: ${checked - bad}/${checked} exact`);
  if (bad) process.exit(1);
})();
