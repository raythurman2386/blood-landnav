/*
 * landnav-kit WASM glue (classic script, no build step, zero external dependencies).
 *
 * Loads a freestanding landnav_kit.wasm built from the pure-Blood LandNav field kernel
 * packages, verifies that it has zero imports, and exposes a small terrain / viewshed API.
 * All inputs are copied into WASM-owned scratch via blood_alloc/blood_free; results are
 * written into caller-owned buffers and returned as independent Uint8Array GeoTIFFs.
 * Also includes a tiny classic-TIFF metadata/decoder used by the offline demo to render
 * the uncompressed GeoTIFFs that the kernel writes.
 */
(function (global) {
  'use strict';

  var MAX_OUTPUT_BYTES = 512 * 1024 * 1024;
  var STATUS_MESSAGES = {
    '-1': 'invalid TIFF input',
    '-2': 'output buffer too small',
    '-3': 'invalid options or parameters',
    '-4': 'unsupported CRS or raster geometry for this operation',
    '-5': 'computation failed (non-finite elevations or invalid grid)'
  };

  function kitError(message, status) {
    var err = new Error('landnav-kit: ' + message);
    err.name = 'LandnavKitError';
    if (status !== undefined) err.status = status;
    return err;
  }

  function statusError(status) {
    var message = STATUS_MESSAGES[String(status)] || ('WASM export returned status ' + status);
    return kitError(message, status);
  }

  async function resolveBytes(source) {
    var value = source;
    if (value && typeof value.then === 'function') value = await value;
    if (typeof Response !== 'undefined' && value instanceof Response) {
      if (!value.ok) throw kitError('failed to fetch wasm: HTTP ' + value.status);
      return value.arrayBuffer();
    }
    if (typeof value === 'string' || (typeof URL !== 'undefined' && value instanceof URL)) {
      if (typeof fetch !== 'function') throw kitError('fetch is unavailable for ' + value);
      var res = await fetch(String(value));
      if (!res.ok) throw kitError('failed to fetch wasm: HTTP ' + res.status);
      return res.arrayBuffer();
    }
    if (value instanceof ArrayBuffer) return value;
    if (ArrayBuffer.isView(value)) {
      return value.buffer.slice(value.byteOffset, value.byteOffset + value.byteLength);
    }
    throw kitError('expected ArrayBuffer, typed array, Response, URL or Promise');
  }

  function asU8(input) {
    if (input instanceof ArrayBuffer) return new Uint8Array(input);
    if (ArrayBuffer.isView(input)) {
      return new Uint8Array(input.buffer, input.byteOffset, input.byteLength);
    }
    throw kitError('expected TIFF bytes as ArrayBuffer or typed array');
  }

  function pick() {
    if (arguments.length === 0) return undefined;
    for (var i = 0; i < arguments.length - 1; i++) {
      var value = arguments[i];
      if (value !== undefined && value !== null && value !== '') return value;
    }
    return arguments[arguments.length - 1];
  }

  function asNumber(value, fallback) {
    if (value === undefined || value === null || value === '') return fallback;
    var n = Number(value);
    return n;
  }

  function gradientFlag(alg) {
    if (alg === undefined || alg === null) return 0;
    var s = String(alg).toLowerCase().replace(/[-_\s]/g, '');
    if (s === 'horn' || s === '') return 0;
    if (s === 'zevenbergenthorne' || s === 'zt') return 16;
    throw kitError('unknown gradient algorithm "' + alg + '" (use Horn or ZevenbergenThorne)');
  }

  function triFlag(alg) {
    if (alg === undefined || alg === null) return 0;
    var s = String(alg).toLowerCase().replace(/[-_\s]/g, '');
    if (s === 'riley' || s === '') return 0;
    if (s === 'wilson') return 32;
    throw kitError('unknown TRI algorithm "' + alg + '" (use Riley or Wilson)');
  }

  function decodeAscii(bytes) {
    if (typeof TextDecoder !== 'undefined') return new TextDecoder('utf-8').decode(bytes);
    var out = '';
    for (var i = 0; i < bytes.length; i++) out += String.fromCharCode(bytes[i]);
    return out;
  }

  // -------------------------------------------------------------------------
  // Tiny classic-TIFF metadata parser and uncompressed raster decoder
  // -------------------------------------------------------------------------

  function readU16(view, offset, little) {
    if (offset < 0 || offset + 2 > view.byteLength) throw kitError('truncated TIFF');
    return view.getUint16(offset, little);
  }

  function readU32(view, offset, little) {
    if (offset < 0 || offset + 4 > view.byteLength) throw kitError('truncated TIFF');
    return view.getUint32(offset, little);
  }

  function tiffTypeSize(type) {
    switch (type) {
      case 1: case 2: case 6: case 7: return 1;
      case 3: case 8: return 2;
      case 4: case 9: case 11: return 4;
      case 5: case 10: case 12: return 8;
      default: return 0;
    }
  }

  function readTiffTag(view, little, entryOffset, type, count) {
    var size = tiffTypeSize(type);
    if (!size) return null;
    var total = size * count;
    if (!isFinite(total) || total < 0) throw kitError('invalid TIFF tag size');
    var dataOffset = total <= 4 ? entryOffset + 8 : readU32(view, entryOffset + 8, little);
    if (dataOffset + total > view.byteLength) throw kitError('truncated TIFF tag data');
    if (type === 2) {
      var s = '';
      for (var i = 0; i < count; i++) {
        var c = view.getUint8(dataOffset + i);
        if (c === 0) break;
        s += String.fromCharCode(c);
      }
      return s;
    }
    var values = new Array(count);
    for (var j = 0; j < count; j++) {
      var at = dataOffset + j * size;
      if (type === 1 || type === 6 || type === 7) values[j] = view.getUint8(at);
      else if (type === 3 || type === 8) values[j] = view.getUint16(at, little);
      else if (type === 4 || type === 9) values[j] = view.getUint32(at, little);
      else if (type === 11) values[j] = view.getFloat32(at, little);
      else if (type === 12) values[j] = view.getFloat64(at, little);
      else if (type === 5 || type === 10) {
        var a = view.getUint32(at, little), b = view.getUint32(at + 4, little);
        values[j] = b === 0 ? NaN : a / b;
      }
    }
    return values;
  }

  function dataTypeMeta(bits, format) {
    if (format === 1) {
      if (bits === 8) return { name: 'Byte', signed: false, float: false };
      if (bits === 16) return { name: 'UInt16', signed: false, float: false };
      if (bits === 32) return { name: 'UInt32', signed: false, float: false };
    } else if (format === 2) {
      if (bits === 8) return { name: 'Int8', signed: true, float: false };
      if (bits === 16) return { name: 'Int16', signed: true, float: false };
      if (bits === 32) return { name: 'Int32', signed: true, float: false };
    } else if (format === 3) {
      if (bits === 32) return { name: 'Float32', signed: true, float: true };
      if (bits === 64) return { name: 'Float64', signed: true, float: true };
    }
    return { name: 'Unknown(' + bits + '/' + format + ')', signed: format === 2, float: format === 3 };
  }

  function parseTiff(input) {
    var bytes = asU8(input);
    var view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    if (bytes.length < 8) throw kitError('not a TIFF (file too small)');
    var b0 = bytes[0], b1 = bytes[1], little;
    if (b0 === 0x49 && b1 === 0x49) little = true;
    else if (b0 === 0x4d && b1 === 0x4d) little = false;
    else throw kitError('not a TIFF (bad byte-order marker)');
    var magic = readU16(view, 2, little);
    if (magic === 43) throw kitError('BigTIFF is not supported by the demo TIFF reader');
    if (magic !== 42) throw kitError('not a classic TIFF');
    var ifdOffset = readU32(view, 4, little);
    if (ifdOffset < 8 || ifdOffset + 2 > view.byteLength) throw kitError('truncated TIFF IFD');
    var count = readU16(view, ifdOffset, little);
    var entriesStart = ifdOffset + 2;
    if (entriesStart + count * 12 > view.byteLength) throw kitError('truncated TIFF IFD');
    var tags = {};
    for (var i = 0; i < count; i++) {
      var e = entriesStart + i * 12;
      var tag = readU16(view, e, little);
      var type = readU16(view, e + 2, little);
      var n = readU32(view, e + 4, little);
      if (tag === 0) continue;
      var value = readTiffTag(view, little, e, type, n);
      if (value !== null) tags[tag] = value;
    }
    function one(tag, fallback) {
      var v = tags[tag];
      if (v === undefined) return fallback;
      return Array.isArray(v) ? v[0] : v;
    }
    var cols = one(256, 0), rows = one(257, 0);
    if (!cols || !rows) throw kitError('TIFF is missing image dimensions');
    var bits = one(258, 1);
    var compression = one(259, 1);
    var photometric = one(262, 1);
    var samplesPerPixel = one(277, 1);
    var rowsPerStrip = one(278, rows);
    var predictor = one(317, 1);
    var sampleFormat = one(339, 1);
    var dt = dataTypeMeta(bits, sampleFormat);
    var nodata = null;
    if (typeof tags[42113] === 'string') {
      var txt = tags[42113].trim();
      if (txt !== '') {
        var nd = Number(txt);
        nodata = isNaN(nd) ? null : nd;
      }
    }
    var epsg = null;
    var geokeys = tags[34735];
    if (geokeys && geokeys.length >= 4) {
      var nkeys = geokeys[3];
      var projected = null, geographic = null;
      for (var k = 0; k < nkeys; k++) {
        var base = 4 + k * 4;
        if (base + 4 > geokeys.length) break;
        var keyId = geokeys[base], loc = geokeys[base + 1], cnt = geokeys[base + 2], val = geokeys[base + 3];
        if (loc === 0 && cnt >= 1 && val !== 0 && val !== 32767) {
          if (keyId === 3072) projected = val;
          else if (keyId === 2048) geographic = val;
        }
      }
      epsg = projected !== null ? projected : geographic;
    }
    var geoTransform = null;
    if (tags[34264] && tags[34264].length >= 16) {
      var m = tags[34264];
      geoTransform = [m[3], m[0], m[1], m[7], m[4], m[5]];
    } else if (tags[33550] && tags[33922] && tags[33550].length >= 2 && tags[33922].length >= 6) {
      var scale = tags[33550], tie = tags[33922];
      var sx = scale[0], sy = scale[1];
      if (!(sx === 0 && sy === 0)) {
        geoTransform = [tie[3] - tie[0] * sx, sx, 0.0, tie[4] + tie[1] * sy, 0.0, -sy];
      }
    }
    return {
      cols: cols,
      rows: rows,
      dataType: dt.name,
      bitsPerSample: bits,
      sampleFormat: sampleFormat,
      sampleBytes: Math.ceil(bits / 8),
      samplesPerPixel: samplesPerPixel,
      compression: compression,
      predictor: predictor,
      photometric: photometric,
      rowsPerStrip: rowsPerStrip,
      nodata: nodata,
      epsg: epsg,
      geoTransform: geoTransform,
      stripOffsets: tags[273] || null,
      stripByteCounts: tags[279] || null,
      tileOffsets: tags[324] || null,
      littleEndian: little,
      fileSize: bytes.length,
      unsigned: dt.signed === false && dt.float === false,
      isFloat: dt.float,
      isSigned: dt.signed
    };
  }

  function decodeTiff(input) {
    var bytes = asU8(input);
    var meta = parseTiff(bytes);
    if (meta.compression !== 1) {
      throw kitError('demo decoder supports uncompressed TIFF only (compression ' + meta.compression + ')');
    }
    if (meta.samplesPerPixel !== 1) throw kitError('demo decoder supports single-band rasters only');
    if (meta.predictor !== 1) throw kitError('demo decoder supports predictor 1 only');
    if (meta.tileOffsets) throw kitError('demo decoder supports strip TIFFs only');
    if (!meta.stripOffsets || !meta.stripByteCounts) throw kitError('TIFF has no strip table');
    var view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    var little = meta.littleEndian;
    var cols = meta.cols, rows = meta.rows;
    var values = new Float64Array(cols * rows);
    var bps = meta.sampleBytes;
    var stripRows = meta.rowsPerStrip || rows;
    var row = 0, strip = 0;
    while (row < rows) {
      if (strip >= meta.stripOffsets.length || strip >= meta.stripByteCounts.length) {
        throw kitError('TIFF strip table is shorter than the raster');
      }
      var off = meta.stripOffsets[strip];
      var count = meta.stripByteCounts[strip];
      var nrows = Math.min(stripRows, rows - row);
      var need = nrows * cols * bps;
      if (count < need || off + need > bytes.length) throw kitError('truncated TIFF strip');
      for (var r = 0; r < nrows; r++) {
        var rowBase = off + r * cols * bps;
        for (var c = 0; c < cols; c++) {
          var at = rowBase + c * bps;
          var v;
          if (meta.isFloat) {
            if (meta.bitsPerSample === 32) v = view.getFloat32(at, little);
            else if (meta.bitsPerSample === 64) v = view.getFloat64(at, little);
            else throw kitError('unsupported float width ' + meta.bitsPerSample);
          } else if (!meta.isSigned) {
            if (meta.bitsPerSample === 8) v = view.getUint8(at);
            else if (meta.bitsPerSample === 16) v = view.getUint16(at, little);
            else if (meta.bitsPerSample === 32) v = view.getUint32(at, little);
            else throw kitError('unsupported unsigned width ' + meta.bitsPerSample);
          } else {
            if (meta.bitsPerSample === 8) v = view.getInt8(at);
            else if (meta.bitsPerSample === 16) v = view.getInt16(at, little);
            else if (meta.bitsPerSample === 32) v = view.getInt32(at, little);
            else throw kitError('unsupported signed width ' + meta.bitsPerSample);
          }
          values[(row + r) * cols + c] = v;
        }
      }
      row += nrows;
      strip += 1;
    }
    return { metadata: meta, values: values };
  }

  // -------------------------------------------------------------------------
  // WASM wrapper
  // -------------------------------------------------------------------------

  function estimateOutput(inputBytes, floatOutput) {
    try {
      var meta = parseTiff(inputBytes);
      var bytesPer = floatOutput ? 4 : 1;
      var estimate = meta.cols * meta.rows * bytesPer + 8192;
      if (isFinite(estimate) && estimate > 0) return Math.max(16384, Math.min(estimate, MAX_OUTPUT_BYTES));
    } catch (e) {
      // Let the WASM parser report malformed TIFFs with its status code.
    }
    return Math.max(65536, Math.min(inputBytes.length * 4 + 65536, MAX_OUTPUT_BYTES));
  }

  async function create(source) {
    var wasmBytes = await resolveBytes(source);
    var compiled;
    try {
      compiled = await WebAssembly.compile(wasmBytes);
    } catch (e) {
      throw kitError('invalid WebAssembly module: ' + (e && e.message ? e.message : e));
    }
    var imports = WebAssembly.Module.imports(compiled);
    if (imports.length !== 0) {
      throw kitError('expected a self-contained wasm module, found imports: ' +
        imports.map(function (i) { return i.module + '.' + i.name; }).join(', '));
    }
    var instance = await WebAssembly.instantiate(compiled, {});
    var e = instance.exports;
    if (e.__wasm_call_ctors) e.__wasm_call_ctors();
    if (typeof e.memory !== 'object' || typeof e.blood_alloc !== 'function' ||
        typeof e.blood_free !== 'function' || typeof e.lk_abi_version !== 'function') {
      throw kitError('wasm module is missing the LandNav field-kit ABI exports');
    }
    var abiVersion = e.lk_abi_version() >>> 0;
    if (abiVersion !== 1) throw kitError('unsupported landnav-kit ABI version ' + abiVersion + ' (expected 1)');

    var destroyed = false;
    function requireAlive() {
      if (destroyed) throw kitError('kit instance has been destroyed');
    }

    function invoke(exportName, input, scalars, initialSize) {
      requireAlive();
      if (typeof e[exportName] !== 'function') throw kitError('wasm export not found: ' + exportName);
      var bytes = asU8(input);
      var inSize = Math.max(bytes.length, 1);
      var inPtr = 0, outPtr = 0, outCap = 0, trapped = false;
      try {
        inPtr = e.blood_alloc(inSize, 16) >>> 0;
        if (inPtr === 0) throw kitError('wasm input allocation failed (' + bytes.length + ' bytes)');
        new Uint8Array(e.memory.buffer, inPtr, bytes.length).set(bytes);
        outCap = initialSize;
        for (var attempt = 0; attempt < 28; attempt++) {
          outPtr = e.blood_alloc(outCap, 16) >>> 0;
          if (outPtr === 0) throw kitError('wasm output allocation failed (' + outCap + ' bytes)');
          var args = [inPtr, bytes.length].concat(scalars, [outPtr, outCap]);
          var status = e[exportName].apply(null, args) | 0;
          if (status === -2) {
            e.blood_free(outPtr, outCap);
            outPtr = 0;
            if (outCap >= MAX_OUTPUT_BYTES) {
              throw kitError('output buffer exceeded ' + MAX_OUTPUT_BYTES + ' bytes');
            }
            outCap = Math.min(MAX_OUTPUT_BYTES, outCap * 2);
            continue;
          }
          if (status < 0) throw statusError(status);
          var result = new Uint8Array(status);
          if (status > 0) result.set(new Uint8Array(e.memory.buffer, outPtr, status));
          return result;
        }
        throw kitError('output buffer too small even after retries');
      } catch (err) {
        if (typeof WebAssembly.RuntimeError === 'function' && err instanceof WebAssembly.RuntimeError) trapped = true;
        throw err;
      } finally {
        // Blood 0.0.27+ retires a wasm instance after a trap, so blood_free would trap
        // again and hide the original error. Skip cleanup once the instance has trapped.
        if (!trapped) {
          if (outPtr !== 0) e.blood_free(outPtr, outCap);
          if (inPtr !== 0) e.blood_free(inPtr, inSize);
        }
      }
    }

    function info(input) {
      requireAlive();
      var bytes = asU8(input);
      var out = invoke('lk_info', bytes, [], 4096);
      return JSON.parse(decodeAscii(out));
    }

    function hillshade(input, opts) {
      opts = opts || {};
      var flags = 0;
      if (opts.computeEdges) flags |= 1;
      if (opts.combined) flags |= 64;
      flags |= gradientFlag(pick(opts.alg, opts.gradient, undefined));
      var az = asNumber(pick(opts.azimuth, opts.az, undefined), 315);
      var alt = asNumber(pick(opts.altitude, opts.alt, undefined), 45);
      var zf = asNumber(pick(opts.zFactor, opts.z_factor, opts.z, undefined), 1);
      var scale = asNumber(opts.scale, 0);
      var bytes = asU8(input);
      return invoke('lk_hillshade', bytes, [az, alt, zf, scale, flags], estimateOutput(bytes, false));
    }

    function slope(input, opts) {
      opts = opts || {};
      var flags = 0;
      if (opts.computeEdges) flags |= 1;
      if (opts.percent) flags |= 2;
      flags |= gradientFlag(pick(opts.alg, opts.gradient, undefined));
      var scale = asNumber(opts.scale, 0);
      var bytes = asU8(input);
      return invoke('lk_slope', bytes, [scale, flags], estimateOutput(bytes, true));
    }

    function aspect(input, opts) {
      opts = opts || {};
      var flags = 0;
      if (opts.computeEdges) flags |= 1;
      if (opts.trigonometric) flags |= 4;
      if (pick(opts.zeroForFlat, opts.zero_for_flat, false)) flags |= 8;
      flags |= gradientFlag(pick(opts.alg, opts.gradient, undefined));
      var bytes = asU8(input);
      return invoke('lk_aspect', bytes, [flags], estimateOutput(bytes, true));
    }

    function tri(input, opts) {
      opts = opts || {};
      var flags = 0;
      if (opts.computeEdges) flags |= 1;
      flags |= triFlag(opts.alg);
      var bytes = asU8(input);
      return invoke('lk_tri', bytes, [flags], estimateOutput(bytes, true));
    }

    function tpi(input, opts) {
      opts = opts || {};
      var radius = asNumber(pick(opts.radius, opts.windowRadius, undefined), 1);
      var bytes = asU8(input);
      return invoke('lk_tpi', bytes, [Math.max(1, Math.floor(radius))], estimateOutput(bytes, true));
    }

    function roughness(input) {
      var bytes = asU8(input);
      return invoke('lk_roughness', bytes, [], estimateOutput(bytes, true));
    }

    function viewshed(input, opts) {
      opts = opts || {};
      var ox = asNumber(pick(opts.ox, opts.observerX, opts.observer_x, opts.easting, opts.x, undefined), 0);
      var oy = asNumber(pick(opts.oy, opts.observerY, opts.observer_y, opts.northing, opts.y, undefined), 0);
      var oz = asNumber(pick(opts.oz, opts.observerHeight, opts.observer_height, opts.height, opts.z, undefined), 2);
      var tz = asNumber(pick(opts.tz, opts.targetHeight, opts.target_height, opts.target, undefined), 0);
      var md = asNumber(pick(opts.md, opts.maxDistance, opts.max_distance, opts.distance, undefined), 0);
      var bytes = asU8(input);
      return invoke('lk_viewshed', bytes, [ox, oy, oz, tz, md], estimateOutput(bytes, false));
    }

    function genericTerrain(input, opts) {
      opts = opts || {};
      if (!opts.mode) throw kitError('generic terrain call needs opts.mode (0..5)');
      var bytes = asU8(input);
      var floatOut = opts.mode !== 0;
      var args = [
        Number(opts.mode),
        Number(opts.flags || 0),
        asNumber(opts.azimuth, 315),
        asNumber(opts.altitude, 45),
        asNumber(pick(opts.zFactor, opts.z_factor, undefined), 1),
        asNumber(opts.scale, 0),
        Number(pick(opts.radius, undefined) || 1)
      ];
      return invoke('lk_terrain', bytes, args, estimateOutput(bytes, floatOut));
    }

    return {
      abiVersion: function () { return abiVersion; },
      info: info,
      hillshade: hillshade,
      slope: slope,
      aspect: aspect,
      tri: tri,
      tpi: tpi,
      roughness: roughness,
      viewshed: viewshed,
      terrain: genericTerrain,
      parseTiff: parseTiff,
      decodeTiff: decodeTiff,
      exports: e,
      statusMessages: STATUS_MESSAGES,
      destroy: function () {
        if (!destroyed) {
          destroyed = true;
          try { if (typeof e.blood_free === 'function') { /* all buffers are per-call */ } } catch (_) {}
        }
      }
    };
  }

  var api = {
    create: create,
    load: create,
    parseTiff: parseTiff,
    decodeTiff: decodeTiff,
    statusMessages: STATUS_MESSAGES,
    resolveBytes: resolveBytes
  };
  global.LandnavKitWasm = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
