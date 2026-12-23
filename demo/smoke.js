#!/usr/bin/env node
/*
 * Offline Node smoke + terrio-parity runner for demo/landnav_kit.wasm.
 *
 *   node demo/smoke.js
 *   node demo/smoke.js --strict        # exit 1 on any compare.py mismatch
 *   node demo/smoke.js --out DIR       # keep generated GeoTIFFs in DIR
 *   node demo/smoke.js --no-compare    # generate/validate only, skip Python compare
 *
 * With no --out, outputs go to /tmp/opencode/landnav-kit-smoke (or a unique temp dir if
 * /tmp/opencode does not exist). Python 3 and tools/terrio-parity/compare.py are used only
 * for the parity report; no network access is needed.
 */
'use strict';

const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const ROOT = path.resolve(__dirname, '..');
const FIXTURES = path.join(ROOT, 'tools', 'terrio-parity');
const MANIFEST_PATH = path.join(FIXTURES, 'fixtures', 'manifest.json');
const COMPARE_PY = path.join(FIXTURES, 'compare.py');
const WASM_PATH = path.join(__dirname, 'landnav_kit.wasm');

function parseArgs(argv) {
  const opts = { strict: false, compare: true, out: null };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--strict') opts.strict = true;
    else if (a === '--no-compare') opts.compare = false;
    else if (a === '--out') {
      if (i + 1 >= argv.length) throw new Error('--out needs a directory');
      opts.out = path.resolve(argv[++i]);
    } else if (a === '--help' || a === '-h') {
      console.log('usage: node demo/smoke.js [--strict] [--no-compare] [--out DIR]');
      process.exit(0);
    } else {
      throw new Error('unknown argument: ' + a);
    }
  }
  return opts;
}

function runCase(kit, caseDef, inputBytes) {
  const args = caseDef.args || [];
  const sub = caseDef.subcommand.join(' ');
  const has = (flag) => args.includes(flag);
  const value = (flag, fallback) => {
    const i = args.indexOf(flag);
    if (i < 0) return fallback;
    return Number(args[i + 1]);
  };
  if (sub === 'dem hillshade') {
    let flags = 0;
    if (has('--compute-edges')) flags |= 1;
    if (has('--combined')) flags |= 64;
    if (args.includes('ZevenbergenThorne')) flags |= 16;
    return kit.hillshade(inputBytes, {
      azimuth: value('--az', 315),
      altitude: value('--alt', 45),
      zFactor: value('--z', 1),
      computeEdges: has('--compute-edges'),
      combined: has('--combined'),
      alg: args.includes('ZevenbergenThorne') ? 'ZevenbergenThorne' : 'Horn'
    });
  }
  if (sub === 'dem slope') {
    let flags = 0;
    if (has('--compute-edges')) flags |= 1;
    if (has('-p')) flags |= 2;
    if (args.includes('ZevenbergenThorne')) flags |= 16;
    return kit.slope(inputBytes, {
      percent: has('-p'),
      computeEdges: has('--compute-edges'),
      alg: args.includes('ZevenbergenThorne') ? 'ZevenbergenThorne' : 'Horn'
    });
  }
  if (sub === 'dem aspect') {
    let flags = 0;
    if (has('--compute-edges')) flags |= 1;
    if (has('--trigonometric')) flags |= 4;
    if (has('--zero-for-flat')) flags |= 8;
    if (args.includes('ZevenbergenThorne')) flags |= 16;
    return kit.aspect(inputBytes, {
      trigonometric: has('--trigonometric'),
      zeroForFlat: has('--zero-for-flat'),
      computeEdges: has('--compute-edges'),
      alg: args.includes('ZevenbergenThorne') ? 'ZevenbergenThorne' : 'Horn'
    });
  }
  if (sub === 'dem TRI') {
    return kit.tri(inputBytes, {
      computeEdges: has('--compute-edges'),
      alg: args.includes('Wilson') ? 'Wilson' : 'Riley'
    });
  }
  if (sub === 'dem TPI') return kit.tpi(inputBytes, { radius: 1 });
  if (sub === 'dem roughness') return kit.roughness(inputBytes);
  if (sub === 'viewshed') {
    return kit.viewshed(inputBytes, {
      ox: value('--ox', 0),
      oy: value('--oy', 0),
      oz: value('--oz', 2),
      tz: value('--tz', 0),
      md: value('--md', 0)
    });
  }
  throw new Error('unsupported fixture subcommand: ' + sub);
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  const kitApi = require('./landnav_kit.js');
  const wasmBytes = fs.readFileSync(WASM_PATH);
  const kit = await kitApi.create(wasmBytes);
  if (kit.abiVersion() !== 1) throw new Error('unexpected ABI version ' + kit.abiVersion());

  const manifest = JSON.parse(fs.readFileSync(MANIFEST_PATH, 'utf8'));
  const outDir = opts.out || path.join('/tmp/opencode', 'landnav-kit-smoke');
  fs.mkdirSync(outDir, { recursive: true });

  console.log('landnav-kit smoke: wasm=' + wasmBytes.length + ' bytes, abi=' + kit.abiVersion() +
    ', imports=0, cases=' + manifest.cases.length);

  // Basic glue checks: info JSON matches the pure-JS metadata parser, malformed input errors,
  // low-level output-too-small returns -2.
  const sampleBytes = fs.readFileSync(path.join(__dirname, 'samples', 'utm_obstacle_32x32_int16.tif'));
  const info = kit.info(sampleBytes);
  const jsMeta = kit.parseTiff(sampleBytes);
  if (info.cols !== 32 || info.rows !== 32 || info.epsg !== 32617 || info.data_type !== 'Int16' ||
      jsMeta.cols !== 32 || jsMeta.rows !== 32 || jsMeta.epsg !== 32617) {
    throw new Error('info/parseTiff mismatch on bundled sample');
  }
  let badStatus = 0;
  try { kit.hillshade(new Uint8Array([1, 2, 3, 4]), {}); }
  catch (e) { badStatus = e && e.status; }
  if (badStatus !== -1) throw new Error('expected invalid TIFF status -1, got ' + badStatus);
  const e = kit.exports;
  const inPtr = e.blood_alloc(sampleBytes.length, 16) >>> 0;
  const outPtr = e.blood_alloc(8, 16) >>> 0;
  new Uint8Array(e.memory.buffer, inPtr, sampleBytes.length).set(sampleBytes);
  const smallStatus = e.lk_hillshade(inPtr, sampleBytes.length, 315, 45, 1, 0, 0, outPtr, 8) | 0;
  e.blood_free(inPtr, sampleBytes.length);
  e.blood_free(outPtr, 8);
  if (smallStatus !== -2) throw new Error('expected output-too-small status -2, got ' + smallStatus);
  console.log('glue checks: info/parseTiff OK, bad input=-1, small buffer=-2');

  let generated = 0;
  const failures = [];
  for (const caseDef of manifest.cases) {
    const inputPath = path.join(FIXTURES, 'fixtures', caseDef.input);
    const inputBytes = fs.readFileSync(inputPath);
    let out;
    try {
      out = await runCase(kit, caseDef, inputBytes);
    } catch (err) {
      failures.push(caseDef.id + ': ' + (err && err.message ? err.message : String(err)));
      continue;
    }
    if (!out || out.length < 16) {
      failures.push(caseDef.id + ': empty or too-small output');
      continue;
    }
    const outPath = path.join(outDir, caseDef.id + '.tif');
    fs.writeFileSync(outPath, Buffer.from(out));
    // Validate that the output is an uncompressed TIFF the demo can decode and render.
    const decoded = kit.decodeTiff(out);
    if (decoded.values.length !== decoded.metadata.cols * decoded.metadata.rows ||
        decoded.metadata.cols !== caseDef.cols || decoded.metadata.rows !== caseDef.rows) {
      failures.push(caseDef.id + ': decoded output geometry mismatch');
      continue;
    }
    generated += 1;
  }
  console.log('generated ' + generated + '/' + manifest.cases.length + ' outputs in ' + outDir);
  if (failures.length) {
    for (const f of failures) console.error('SMOKE FAIL ' + f);
    process.exitCode = 1;
    return;
  }

  if (!opts.compare) {
    console.log('compare skipped (--no-compare)');
    return;
  }
  const reportPath = path.join(outDir, 'report.json');
  const proc = spawnSync('python3', [COMPARE_PY, 'suite', '--dir', outDir, '--json-report', reportPath], {
    encoding: 'utf8',
    maxBuffer: 32 * 1024 * 1024
  });
  if (proc.error) {
    console.error('failed to run compare.py: ' + proc.error.message);
    process.exitCode = 1;
    return;
  }
  const lines = (proc.stdout || '').trim().split(/\r?\n/);
  if (lines.length) console.log(lines[lines.length - 1]);
  else console.log('compare.py exited ' + proc.status);
  if (proc.status > 1) {
    console.error(proc.stderr || proc.stdout || 'compare.py failed');
    process.exitCode = 1;
    return;
  }
  let report = null;
  try { report = JSON.parse(fs.readFileSync(reportPath, 'utf8')); } catch (_) { /* summary only */ }
  if (report && Array.isArray(report.reports)) {
    const failed = report.reports.filter((r) => !r.ok);
    console.log('parity: ' + (report.reports.length - failed.length) + '/' + report.reports.length +
      ' cases pass' + (failed.length ? '; failed: ' + failed.map((r) => r.label || r.cols).join(', ') : ''));
    for (const r of failed) {
      console.log('  FAIL ' + r.label + ': mismatches=' + r.mismatches + '/' + r.total +
        ' max_abs=' + r.max_abs_error + ' metadata=' + JSON.stringify(r.metadata_errors || []));
    }
  }
  if (opts.strict && proc.status !== 0) {
    process.exitCode = 1;
  } else if (proc.status !== 0) {
    console.log('note: parity mismatches reported above; re-run with --strict to fail the process');
  }
}

main().catch((err) => {
  console.error('smoke error: ' + (err && err.stack ? err.stack : err));
  process.exitCode = 1;
});
