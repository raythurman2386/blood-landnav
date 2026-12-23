/*
 * landnav-geo WASM glue (no build step).
 *
 * Loads landnav_geo.wasm (built from the nested `landnav-geo.wasm` Blood package) and
 * exposes the pure geospatial API to browser or Node. All string results are written by
 * WASM into caller-owned buffers; this glue owns allocation, memory-growth handling and
 * decoding. No network requests happen after the module is loaded.
 */
(function (global) {
  'use strict';

  var TEXT_DECODER = typeof TextDecoder !== 'undefined' ? new TextDecoder('utf-8') : null;

  async function resolveBytes(source) {
    var value = source;
    if (value && typeof value.then === 'function') value = await value;
    if (typeof Response !== 'undefined' && value instanceof Response) {
      if (!value.ok) throw new Error('landnav-geo: failed to fetch wasm: HTTP ' + value.status);
      return value.arrayBuffer();
    }
    if (typeof value === 'string' || (typeof URL !== 'undefined' && value instanceof URL)) {
      if (typeof fetch !== 'function') throw new Error('landnav-geo: fetch is unavailable for ' + value);
      var res = await fetch(String(value));
      if (!res.ok) throw new Error('landnav-geo: failed to fetch wasm: HTTP ' + res.status);
      return res.arrayBuffer();
    }
    if (value instanceof ArrayBuffer) return value;
    if (ArrayBuffer.isView(value)) {
      return value.buffer.slice(value.byteOffset, value.byteOffset + value.byteLength);
    }
    throw new Error('landnav-geo: expected ArrayBuffer, typed array, Response, URL or Promise');
  }

  function decodeUtf8(bytes) {
    if (TEXT_DECODER) return TEXT_DECODER.decode(bytes);
    var text = '';
    for (var i = 0; i < bytes.length; i++) text += String.fromCharCode(bytes[i]);
    return text;
  }

  function encodeUtf8(text) {
    if (typeof TextEncoder !== 'undefined') return new TextEncoder().encode(text);
    var out = [];
    for (var i = 0; i < text.length; i++) {
      var c = text.charCodeAt(i);
      if (c < 0x80) out.push(c);
      else if (c < 0x800) out.push(0xc0 | (c >> 6), 0x80 | (c & 0x3f));
      else out.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 0x3f), 0x80 | (c & 0x3f));
    }
    return new Uint8Array(out);
  }

  async function create(source) {
    var bytes = await resolveBytes(source);
    var compiled = await WebAssembly.compile(bytes);
    var imports = WebAssembly.Module.imports(compiled);
    if (imports.length !== 0) {
      throw new Error('landnav-geo: expected a self-contained wasm module, found imports: ' + imports.map(function (i) { return i.module + '.' + i.name; }).join(', '));
    }
    var instance = await WebAssembly.instantiate(compiled, {});
    var e = instance.exports;
    if (e.__wasm_call_ctors) e.__wasm_call_ctors();

    var STR_CAP = 8192;
    var strPtr = e.blood_alloc(STR_CAP, 16) >>> 0;
    var inPtr = e.blood_alloc(STR_CAP, 16) >>> 0;
    var F64_CAP = 32;
    var f64Ptr = e.blood_alloc(F64_CAP * 8, 8) >>> 0;
    if (!strPtr || !inPtr || !f64Ptr) throw new Error('landnav-geo: wasm scratch allocation failed');

    function viewU8(ptr, len) {
      return new Uint8Array(e.memory.buffer, ptr, len);
    }
    function viewF64(ptr, len) {
      return new Float64Array(e.memory.buffer, ptr, len);
    }
    function readStr(status) {
      if (status < 0) return null;
      return decodeUtf8(viewU8(strPtr, status));
    }
    function callStr(exportFn, args) {
      var status = e[exportFn].apply(null, args.concat([strPtr, STR_CAP]));
      return readStr(status | 0);
    }
    function callInputStr(exportFn, text, outCount) {
      var encoded = encodeUtf8(String(text));
      if (encoded.length > STR_CAP) return null;
      viewU8(inPtr, encoded.length).set(encoded);
      var status = e[exportFn].apply(null, [inPtr, encoded.length, f64Ptr, outCount]);
      status = status | 0;
      if (status < 0) return null;
      return Array.from(viewF64(f64Ptr, outCount));
    }
    function callF64(exportFn, args, outCount) {
      var status = e[exportFn].apply(null, args.concat([f64Ptr, outCount]));
      status = status | 0;
      if (status < 0) return null;
      return Array.from(viewF64(f64Ptr, outCount));
    }
    function flatCoords(points) {
      var flat = [];
      for (var i = 0; i < points.length; i++) {
        var p = points[i];
        if (Array.isArray(p) || ArrayBuffer.isView(p)) flat.push(Number(p[0]), Number(p[1]));
        else flat.push(Number(p.lon), Number(p.lat));
      }
      return flat;
    }
    function callCoords(exportFn, points) {
      var flat = flatCoords(points);
      if (flat.length < 2) return 0;
      var ptr = e.blood_alloc(flat.length * 8, 8) >>> 0;
      if (!ptr) throw new Error('landnav-geo: wasm allocation failed');
      viewF64(ptr, flat.length).set(flat);
      var result = e[exportFn](ptr, flat.length);
      e.blood_free(ptr, flat.length * 8);
      return result;
    }
    function utmResult(values) {
      if (!values) return null;
      return {
        zone: values[0],
        north: values[1] !== 0,
        hemisphere: values[1] !== 0 ? 'N' : 'S',
        easting: values[2],
        northing: values[3]
      };
    }

    function normalizeMgrsText(text) {
      var encoded = encodeUtf8(String(text));
      if (encoded.length > STR_CAP) return null;
      viewU8(inPtr, encoded.length).set(encoded);
      return readStr(e.lg_normalize_mgrs(inPtr, encoded.length, strPtr, STR_CAP) | 0);
    }
    function mgrsToUtmText(text) {
      var encoded = encodeUtf8(String(text));
      if (encoded.length > STR_CAP) return null;
      viewU8(inPtr, encoded.length).set(encoded);
      var status = e.lg_mgrs_to_utm(inPtr, encoded.length, f64Ptr, F64_CAP) | 0;
      if (status < 0) return null;
      var values = Array.from(viewF64(f64Ptr, 4));
      return {
        zone: values[0],
        north: values[1] !== 0,
        hemisphere: values[1] !== 0 ? 'N' : 'S',
        easting: values[2],
        northing: values[3]
      };
    }
    function mgrsToLatLonText(text) {
      var encoded = encodeUtf8(String(text));
      if (encoded.length > STR_CAP) return null;
      viewU8(inPtr, encoded.length).set(encoded);
      var status = e.lg_mgrs_to_latlon(inPtr, encoded.length, f64Ptr, F64_CAP) | 0;
      if (status < 0) return null;
      var values = Array.from(viewF64(f64Ptr, 2));
      return { lat: values[0], lon: values[1] };
    }

    return {
      abiVersion: function () { return e.lg_abi_version() >>> 0; },
      exports: e,
      destroy: function () {
        e.blood_free(strPtr, STR_CAP);
        e.blood_free(inPtr, STR_CAP);
        e.blood_free(f64Ptr, F64_CAP * 8);
      },
      utmForward: function (lat, lon) {
        return utmResult(callF64('lg_utm_forward', [Number(lat), Number(lon)], 4));
      },
      utmInverse: function (zone, north, easting, northing) {
        var values = callF64('lg_utm_inverse', [Number(zone), north ? 1 : 0, Number(easting), Number(northing)], 2);
        return values ? { lat: values[0], lon: values[1] } : null;
      },
      utmForwardJs: function (lat, lon) {
        return utmResult(callF64('lg_utm_forward_js', [Number(lat), Number(lon)], 4));
      },
      mgrsAt: function (lat, lon, precision) {
        var p = precision === undefined ? 5 : Number(precision);
        return callStr('lg_mgrs_at', [Number(lat), Number(lon), p]) || null;
      },
      mgrsSquare: function (lat, lon) {
        return callStr('lg_mgrs_square', [Number(lat), Number(lon)]) || null;
      },
      normalizeMgrsSquare: function (text) {
        var encoded = encodeUtf8(String(text));
        if (encoded.length > STR_CAP) return null;
        viewU8(inPtr, encoded.length).set(encoded);
        return readStr(e.lg_normalize_mgrs_square(inPtr, encoded.length, strPtr, STR_CAP) | 0);
      },
      mgrsFromUtm: function (zone, north, easting, northing, precision) {
        var p = precision === undefined ? 5 : Number(precision);
        return callStr('lg_mgrs_from_utm', [Number(zone), north ? 1 : 0, Number(easting), Number(northing), p]) || null;
      },
      normalizeMgrs: function (text) { return normalizeMgrsText(text); },
      mgrsToUtm: function (text) { return mgrsToUtmText(text); },
      mgrsToLatLon: function (text) { return mgrsToLatLonText(text); },
      parseMgrs: function (text) {
        var canonical = normalizeMgrsText(text);
        if (!canonical) return null;
        var digits = canonical.length - (canonical[0] >= '0' && canonical[0] <= '9' && canonical[1] >= '0' && canonical[1] <= '9' ? 5 : 3);
        var precision = Math.floor(digits / 2);
        var utm = mgrsToUtmText(canonical);
        var ll = mgrsToLatLonText(canonical);
        if (!utm || !ll) return null;
        return {
          canonical: canonical,
          zone: utm.zone,
          north: utm.north,
          hemisphere: utm.hemisphere,
          easting: utm.easting,
          northing: utm.northing,
          lat: ll.lat,
          lon: ll.lon,
          precision: precision,
          band: canonical.charAt(utm.zone === 0 ? 0 : 2),
          col: canonical.charAt(utm.zone === 0 ? 1 : 3),
          row: canonical.charAt(utm.zone === 0 ? 2 : 4)
        };
      },
      formatDmsPair: function (lon, lat) {
        return callStr('lg_format_dms_pair', [Number(lon), Number(lat)]);
      },
      formatDms: function (value, axis, secondsDecimals) {
        var ax = axis === 'lon' || axis === 'Lon' || axis === 1 ? 1 : 0;
        var d = secondsDecimals === undefined ? 1 : Number(secondsDecimals);
        return callStr('lg_format_dms', [Number(value), ax, d]);
      },
      formatDmsShort: function (value, precise) {
        return callStr('lg_format_dms_short', [Number(value), precise === false ? 0 : 1]);
      },
      parseDms: function (text) {
        var out = callInputStr('lg_parse_dms', text, 1);
        return out ? out[0] : null;
      },
      parseDegrees: function (text) {
        var out = callInputStr('lg_parse_degrees', text, 1);
        return out ? out[0] : null;
      },
      parseLatLonDms: function (text) {
        var out = callInputStr('lg_parse_latlon_dms', text, 2);
        return out ? { lat: out[0], lon: out[1] } : null;
      },
      gridConvergence: function (zone, north, easting, northing) {
        var out = callF64('lg_grid_convergence', [Number(zone), north ? 1 : 0, Number(easting), Number(northing)], 1);
        return out ? out[0] : null;
      },
      gmAngle: function (declDeg, convDeg) { return e.lg_gm_angle(Number(declDeg), Number(convDeg)); },
      gmMils: function (deg) { return e.lg_gm_mils(Number(deg)) | 0; },
      convergenceMils: function (deg) { return e.lg_convergence_mils(Number(deg)) | 0; },
      formatGmText: function (gmDeg, declDeg) {
        return callStr('lg_format_gm_text', [Number(gmDeg), Number(declDeg)]);
      },
      formatGmAngle: function (deg) {
        return callStr('lg_format_gm_angle', [Number(deg)]);
      },
      declinationSvg: function (decl, conv, gm, year) {
        var encoded = encodeUtf8(String(year === undefined ? 2026 : year));
        if (encoded.length > STR_CAP) return null;
        viewU8(inPtr, encoded.length).set(encoded);
        var status = e.lg_declination_svg(Number(decl), Number(conv), Number(gm), inPtr, encoded.length, strPtr, STR_CAP) | 0;
        return readStr(status);
      },
      haversineMeters: function (aLat, aLon, bLat, bLon) {
        return e.lg_haversine(Number(aLat), Number(aLon), Number(bLat), Number(bLon));
      },
      initialBearingDeg: function (aLat, aLon, bLat, bLon) {
        return e.lg_initial_bearing(Number(aLat), Number(aLon), Number(bLat), Number(bLon));
      },
      polygonAreaM2: function (points) {
        return callCoords('lg_polygon_area', points || []);
      },
      pathLengthM: function (points) {
        if (!points || points.length < 2) return 0;
        return callCoords('lg_path_length', points);
      }
    };
  }

  var api = { create: create, load: create };
  global.LandnavGeoWasm = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
