#!/usr/bin/env node
/*
 * Extracts JS-oracle expectations from landnav-maps/web/js/map-core.js.
 * Usage: node extract_js_oracle.js MAP_CORE_JS INPUT_JSON OUTPUT_JSON
 *
 * Loads map-core.js as a classic script in a sandbox (no DOM or MapLibre needed for the
 * pure geodesy helpers), then records latLonToUtm, formatDMS, haversineMeters,
 * bearingDegrees and polygonAreaMeters2 for the requested inputs.
 */
'use strict';
const fs = require('fs');
const vm = require('vm');

if (process.argv.length < 5) {
  console.error('usage: node extract_js_oracle.js MAP_CORE_JS INPUT_JSON OUTPUT_JSON');
  process.exit(2);
}
const [, , mapCorePath, inputPath, outputPath] = process.argv;
const source = fs.readFileSync(mapCorePath, 'utf8');
const sandbox = { window: {}, console, URL, setTimeout };
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(source, sandbox);
const core = sandbox.window.LandnavMapCore || sandbox.global.LandnavMapCore;
if (!core || !core.latLonToUtm) {
  throw new Error('LandnavMapCore pure helpers were not loaded from ' + mapCorePath);
}

const input = JSON.parse(fs.readFileSync(inputPath, 'utf8'));
const out = { source: 'web/js/map-core.js', results: {} };

out.results.points = (input.points || []).map(function (p) {
  const utm = core.latLonToUtm(p.lon, p.lat);
  return {
    name: p.name,
    lat: p.lat,
    lon: p.lon,
    utm: {
      zone: utm.zone,
      hemisphere: utm.hemisphere,
      easting: utm.easting,
      northing: utm.northing
    },
    dms: core.formatDMS(p.lon, p.lat)
  };
});

out.results.segments = (input.segments || []).map(function (s) {
  const a = [s.a_lon, s.a_lat];
  const b = [s.b_lon, s.b_lat];
  const distance = core.haversineMeters(a, b);
  const bearing = core.bearingDegrees(a, b);
  return {
    name: s.name,
    a_lat: s.a_lat,
    a_lon: s.a_lon,
    b_lat: s.b_lat,
    b_lon: s.b_lon,
    distance: Number.isFinite(distance) ? distance : null,
    bearing: Number.isFinite(bearing) ? bearing : null
  };
});

out.results.polygons = (input.polygons || []).map(function (p) {
  const area = core.polygonAreaMeters2(p.points);
  return { name: p.name, points: p.points, area: Number.isFinite(area) ? area : null };
});

out.results.dms_pair = (input.dms_pair || []).map(function (d) {
  return { name: d.name, lon: d.lon, lat: d.lat, expected: core.formatDMS(d.lon, d.lat) };
});

fs.writeFileSync(outputPath, JSON.stringify(out, null, 2) + '\n');
