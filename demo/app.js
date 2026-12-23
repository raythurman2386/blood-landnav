/* Offline LandNav Field Kit demo UI. Classic script; no network/CDN dependencies. */
(function () {
  'use strict';

  var TOOL_INFO = {
    hillshade: { label: 'Hillshade', output: 'Byte · nodata 0' },
    slope: { label: 'Slope', output: 'Float32 · nodata -9999 (unless flat handling)' },
    aspect: { label: 'Aspect', output: 'Float32 · nodata -9999 (zero-for-flat removes nodata)' },
    tri: { label: 'TRI', output: 'Float32 · nodata -9999' },
    tpi: { label: 'TPI', output: 'Float32 · nodata -9999' },
    roughness: { label: 'Roughness', output: 'Float32 · nodata -9999' },
    viewshed: { label: 'Viewshed (NORMAL)', output: 'Byte · no nodata' }
  };

  var TOOL_ORDER = ['hillshade', 'slope', 'aspect', 'tri', 'tpi', 'roughness', 'viewshed'];

  var SEQ_STOPS = [
    [0.0, [24, 30, 52]],
    [0.2, [42, 86, 130]],
    [0.4, [46, 146, 140]],
    [0.6, [140, 190, 120]],
    [0.8, [244, 208, 110]],
    [1.0, [246, 128, 76]]
  ];
  var DIV_STOPS = [
    [0.0, [64, 112, 196]],
    [0.5, [238, 236, 220]],
    [1.0, [202, 76, 58]]
  ];
  var ASPECT_STOPS = [
    [0.0, [232, 86, 62]],
    [0.25, [240, 214, 86]],
    [0.5, [96, 196, 128]],
    [0.75, [84, 148, 226]],
    [1.0, [232, 86, 62]]
  ];
  var INVALID_COLOR = [43, 49, 45];
  var VIEWSHED_HIDDEN = [28, 36, 44];
  var VIEWSHED_VISIBLE = [126, 242, 157];

  var kit = null;
  var wasmReady = false;
  var selectedTool = 'hillshade';
  var current = null;
  var lastResult = null;
  var messageTimer = null;

  function $(id) { return document.getElementById(id); }

  function formatBytes(n) {
    if (n < 1024) return n + ' B';
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + ' KiB (' + n + ' B)';
    return (n / (1024 * 1024)).toFixed(2) + ' MiB (' + n + ' B)';
  }

  function formatStat(v) {
    if (!isFinite(v)) return String(v);
    var a = Math.abs(v);
    if (a === 0) return '0';
    if (a >= 1000) return v.toFixed(1);
    if (a >= 1) return v.toFixed(3).replace(/\.?0+$/, '');
    return v.toPrecision(4).replace(/\.?0+$/, '');
  }

  function formatCoord(v) {
    if (!isFinite(v)) return String(v);
    if (Math.abs(v) >= 1e9 || (Math.abs(v) > 0 && Math.abs(v) < 1e-6)) return v.toPrecision(12);
    return String(Number(v.toPrecision(12)));
  }

  function clamp01(t) { return t < 0 ? 0 : (t > 1 ? 1 : t); }

  function lerpColor(a, b, t) {
    return [
      Math.round(a[0] + (b[0] - a[0]) * t),
      Math.round(a[1] + (b[1] - a[1]) * t),
      Math.round(a[2] + (b[2] - a[2]) * t)
    ];
  }

  function rampColor(stops, t) {
    t = clamp01(t);
    for (var i = 0; i < stops.length - 1; i++) {
      var a = stops[i], b = stops[i + 1];
      if (t <= b[0] || i === stops.length - 2) {
        var span = b[0] - a[0];
        var local = span <= 0 ? 0 : (t - a[0]) / span;
        return lerpColor(a[1], b[1], clamp01(local));
      }
    }
    return stops[stops.length - 1][1];
  }

  function rgbCss(c) { return 'rgb(' + c[0] + ',' + c[1] + ',' + c[2] + ')'; }

  function stopsToCss(stops) {
    return 'linear-gradient(90deg, ' + stops.map(function (s) {
      return rgbCss(s[1]) + ' ' + (s[0] * 100).toFixed(1) + '%';
    }).join(', ') + ')';
  }

  function crsLabel(epsg) {
    if (epsg === null || epsg === undefined) return 'unknown CRS';
    var code = Number(epsg);
    if (code === 4326) return 'EPSG:4326 — WGS 84 (geographic, degrees)';
    if (code >= 32601 && code <= 32660) return 'EPSG:' + code + ' — WGS 84 / UTM zone ' + (code - 32600) + 'N (projected, metres)';
    if (code >= 32701 && code <= 32760) return 'EPSG:' + code + ' — WGS 84 / UTM zone ' + (code - 32700) + 'S (projected, metres)';
    if (code === 3857) return 'EPSG:3857 — WGS 84 / Pseudo-Mercator (projected)';
    if (code >= 4000 && code <= 4999) return 'EPSG:' + code + ' — geographic CRS';
    return 'EPSG:' + code + ' — projected / other CRS';
  }

  function isGeographicEpsg(epsg) {
    if (epsg === null || epsg === undefined) return false;
    var code = Number(epsg);
    return code >= 4000 && code <= 4999;
  }

  function viewshedSupported(info) {
    if (!info) return false;
    if (info.epsg === null || info.epsg === undefined) return false;
    if (isGeographicEpsg(info.epsg)) return false;
    var gt = info.geo_transform;
    if (!gt || gt.length !== 6) return false;
    return isFinite(gt[1]) && gt[1] > 0 && isFinite(gt[5]) && gt[5] < 0 &&
      gt[2] === 0 && gt[4] === 0;
  }

  function addMeta(dl, term, value) {
    var dt = document.createElement('dt');
    dt.textContent = term;
    var dd = document.createElement('dd');
    dd.textContent = value;
    dl.appendChild(dt);
    dl.appendChild(dd);
  }

  function showMessage(text, ok) {
    var box = $('message');
    box.textContent = text;
    box.className = 'message' + (ok ? ' ok' : '');
    box.hidden = false;
    if (messageTimer) clearTimeout(messageTimer);
    if (ok) messageTimer = setTimeout(function () { box.hidden = true; }, 3200);
  }

  function clearMessage() {
    $('message').hidden = true;
  }

  function updateRunAvailability() {
    var run = $('run');
    var hint = $('run-hint');
    if (!wasmReady) {
      run.disabled = true;
      hint.textContent = 'WASM is not loaded.';
      return;
    }
    if (!current) {
      run.disabled = true;
      hint.textContent = 'Load a DEM to run an analysis.';
      return;
    }
    if (selectedTool === 'viewshed' && !viewshedSupported(current.info)) {
      run.disabled = true;
      hint.textContent = 'Viewshed is unavailable for this CRS.';
      return;
    }
    run.disabled = false;
    hint.textContent = 'Runs ' + TOOL_INFO[selectedTool].label + ' in WebAssembly.';
  }

  function updateToolUI() {
    var support = current ? viewshedSupported(current.info) : true;
    var toolButtons = document.querySelectorAll('.tool');
    for (var i = 0; i < toolButtons.length; i++) {
      var b = toolButtons[i];
      var tool = b.getAttribute('data-tool');
      b.classList.toggle('active', tool === selectedTool);
      if (!wasmReady) b.disabled = true;
      else if (tool === 'viewshed') b.disabled = !support;
      else b.disabled = false;
    }
    var groups = document.querySelectorAll('.option-group');
    for (var j = 0; j < groups.length; j++) {
      groups[j].hidden = groups[j].getAttribute('data-for') !== selectedTool;
    }
    var note = $('viewshed-note');
    if (current && !support) {
      note.hidden = false;
      note.textContent = 'Viewshed needs a projected, north-up DEM (metres). ' +
        (isGeographicEpsg(current.info.epsg)
          ? 'This file is geographic, so Viewshed is disabled; terrain tools auto-scale degrees on the WGS 84 ellipsoid.'
          : 'This file has an unknown CRS or non-north-up transform, so Viewshed is disabled.');
    } else if (!current) {
      note.hidden = true;
    } else {
      note.hidden = true;
    }
    updateRunAvailability();
  }

  function renderInputMetadata() {
    var dl = $('meta');
    while (dl.firstChild) dl.removeChild(dl.firstChild);
    if (!current) {
      addMeta(dl, 'Status', 'No DEM loaded');
      return;
    }
    var info = current.info;
    var tm = current.tiffMeta;
    addMeta(dl, 'File', current.name);
    addMeta(dl, 'Size', formatBytes(current.bytes.length));
    addMeta(dl, 'Raster', info.cols + ' × ' + info.rows + ' · ' + info.data_type);
    addMeta(dl, 'CRS', crsLabel(info.epsg));
    addMeta(dl, 'Nodata', info.nodata === null || info.nodata === undefined ? 'none' : String(info.nodata));
    var gt = info.geo_transform;
    if (gt) {
      var ppu = (isGeographicEpsg(info.epsg) || (info.epsg && info.epsg >= 4000 && info.epsg <= 4999)) ? '°' : 'units';
      addMeta(dl, 'Pixel size', formatCoord(gt[1]) + ' × ' + formatCoord(Math.abs(gt[5])) + ' ' + ppu);
      if (gt[2] === 0 && gt[4] === 0 && gt[1] > 0 && gt[5] < 0) {
        var minX = gt[0], maxX = gt[0] + info.cols * gt[1];
        var maxY = gt[3], minY = gt[3] + info.rows * gt[5];
        addMeta(dl, 'Extent', '[' + formatCoord(minX) + ', ' + formatCoord(minY) + '] → [' +
          formatCoord(maxX) + ', ' + formatCoord(maxY) + ']');
      }
      addMeta(dl, 'GeoTransform', '[' + gt.map(formatCoord).join(', ') + ']');
    }
    if (tm) {
      var comp = tm.compression === 8 ? 'DEFLATE' : (tm.compression === 1 ? 'uncompressed' : 'compression ' + tm.compression);
      addMeta(dl, 'TIFF', 'classic · ' + tm.bitsPerSample + '-bit · ' + comp);
    }
  }

  function setObserverDefaults(info, name) {
    if (!info) return;
    var gt = info.geo_transform;
    var ox = gt[0] + info.cols * gt[1] / 2;
    var oy = gt[3] + info.rows * gt[5] / 2;
    if (/utm_obstacle/i.test(name) && info.epsg === 32617) {
      ox = 500045;
      oy = 4000155;
    }
    $('vs-ox').value = formatCoord(ox);
    $('vs-oy').value = formatCoord(oy);
    $('vs-oz').value = '2';
    $('vs-tz').value = '0';
    $('vs-md').value = '0';
  }

  function numInput(id, fallback) {
    var el = $(id);
    if (!el) return fallback;
    var raw = el.value.trim();
    if (raw === '') return fallback;
    return Number(raw);
  }

  function checked(id) {
    var el = $(id);
    return !!(el && el.checked);
  }

  function buildOptions(tool) {
    if (tool === 'hillshade') {
      return {
        azimuth: numInput('hs-az', 315),
        altitude: numInput('hs-alt', 45),
        zFactor: numInput('hs-z', 1),
        computeEdges: checked('hs-edges')
      };
    }
    if (tool === 'slope') {
      return { percent: checked('sl-percent'), computeEdges: checked('sl-edges') };
    }
    if (tool === 'aspect') {
      return { zeroForFlat: checked('as-zero'), computeEdges: checked('as-edges') };
    }
    if (tool === 'tri') {
      return { alg: checked('tri-wilson') ? 'Wilson' : 'Riley', computeEdges: checked('tri-edges') };
    }
    if (tool === 'tpi') {
      var r = numInput('tpi-radius', 1);
      return { radius: isFinite(r) ? Math.max(1, Math.floor(r)) : 1 };
    }
    if (tool === 'roughness') return {};
    if (tool === 'viewshed') {
      return {
        ox: numInput('vs-ox', 0),
        oy: numInput('vs-oy', 0),
        oz: numInput('vs-oz', 2),
        tz: numInput('vs-tz', 0),
        md: numInput('vs-md', 0)
      };
    }
    throw new Error('unknown tool ' + tool);
  }

  function aspectColor(deg) {
    var norm = ((deg % 360) + 360) % 360;
    return rampColor(ASPECT_STOPS, norm / 360);
  }

  function analyzeValues(tool, meta, values) {
    var ignoreNodata = tool === 'hillshade'; // hillshade nodata 0 is also a valid black shade
    var nodata = ignoreNodata ? null : meta.nodata;
    var min = Infinity, max = -Infinity, sum = 0, count = 0, invalid = 0;
    for (var i = 0; i < values.length; i++) {
      var v = values[i];
      var valid = isFinite(v) && !(nodata !== null && nodata !== undefined && v === nodata);
      if (!valid) { invalid += 1; continue; }
      if (v < min) min = v;
      if (v > max) max = v;
      sum += v;
      count += 1;
    }
    if (count === 0) { min = NaN; max = NaN; }
    return {
      nodata: nodata,
      min: min,
      max: max,
      mean: count ? sum / count : NaN,
      count: count,
      invalid: invalid
    };
  }

  function renderResult(result) {
    var tool = result.tool;
    var meta = result.meta;
    var values = result.values;
    var cols = meta.cols, rows = meta.rows;
    var stats = analyzeValues(tool, meta, values);
    var i, r, g, b;

    // Determine color mapping.
    var isDiverging = tool === 'tpi';
    var maxAbs = isDiverging ? Math.max(Math.abs(stats.min), Math.abs(stats.max)) : 0;
    var off = document.createElement('canvas');
    off.width = cols;
    off.height = rows;
    var octx = off.getContext('2d');
    var image = octx.createImageData(cols, rows);
    var data = image.data;
    for (i = 0; i < values.length; i++) {
      var v = values[i];
      var valid = isFinite(v) && !(stats.nodata !== null && stats.nodata !== undefined && v === stats.nodata);
      if (!valid) {
        r = INVALID_COLOR[0]; g = INVALID_COLOR[1]; b = INVALID_COLOR[2];
      } else if (tool === 'hillshade') {
        var gv = Math.max(0, Math.min(255, Math.round(v)));
        r = gv; g = gv; b = gv;
      } else if (tool === 'viewshed') {
        var vt = clamp01(v / 255);
        var vc = lerpColor(VIEWSHED_HIDDEN, VIEWSHED_VISIBLE, vt);
        r = vc[0]; g = vc[1]; b = vc[2];
      } else if (tool === 'aspect') {
        var ac = aspectColor(v);
        r = ac[0]; g = ac[1]; b = ac[2];
      } else if (isDiverging) {
        var dt = maxAbs === 0 ? 0.5 : (v + maxAbs) / (2 * maxAbs);
        var dc = rampColor(DIV_STOPS, dt);
        r = dc[0]; g = dc[1]; b = dc[2];
      } else {
        var st = stats.max === stats.min ? 0.5 : (v - stats.min) / (stats.max - stats.min);
        var sc = rampColor(SEQ_STOPS, st);
        r = sc[0]; g = sc[1]; b = sc[2];
      }
      var at = i * 4;
      data[at] = r;
      data[at + 1] = g;
      data[at + 2] = b;
      data[at + 3] = 255;
    }
    octx.putImageData(image, 0, 0);

    var display = $('view');
    var scale = Math.max(1, Math.floor(600 / Math.max(cols, rows)));
    display.width = cols * scale;
    display.height = rows * scale;
    var dctx = display.getContext('2d');
    dctx.imageSmoothingEnabled = false;
    dctx.clearRect(0, 0, display.width, display.height);
    dctx.drawImage(off, 0, 0, display.width, display.height);
    display.style.display = 'block';
    $('canvas-empty').style.display = 'none';

    // Legend
    var legend = $('legend');
    while (legend.firstChild) legend.removeChild(legend.firstChild);
    legend.hidden = false;
    if (tool === 'hillshade') {
      var bar = document.createElement('div');
      bar.className = 'legend-bar';
      bar.style.background = 'linear-gradient(90deg, rgb(0,0,0), rgb(255,255,255))';
      legend.appendChild(bar);
      var labels = document.createElement('div');
      labels.className = 'legend-labels';
      labels.innerHTML = '<span>0 dark</span><span>255 lit</span>';
      legend.appendChild(labels);
    } else if (tool === 'viewshed') {
      var wrap = document.createElement('div');
      wrap.className = 'legend-swatches';
      wrap.innerHTML =
        '<span class="swatch"><i style="background:' + rgbCss(VIEWSHED_HIDDEN) + '"></i>Hidden</span>' +
        '<span class="swatch"><i style="background:' + rgbCss(VIEWSHED_VISIBLE) + '"></i>Visible (255)</span>';
      legend.appendChild(wrap);
    } else if (tool === 'aspect') {
      var abar = document.createElement('div');
      abar.className = 'legend-bar';
      abar.style.background = stopsToCss(ASPECT_STOPS);
      legend.appendChild(abar);
      var alab = document.createElement('div');
      alab.className = 'legend-labels';
      alab.innerHTML = '<span>N 0°</span><span>E 90°</span><span>S 180°</span><span>W 270°</span><span>N 360°</span>';
      legend.appendChild(alab);
    } else if (isDiverging) {
      var dbar = document.createElement('div');
      dbar.className = 'legend-bar';
      dbar.style.background = stopsToCss(DIV_STOPS);
      legend.appendChild(dbar);
      var dlab = document.createElement('div');
      dlab.className = 'legend-labels';
      dlab.innerHTML = '<span>' + formatStat(-maxAbs) + '</span><span>0</span><span>+' + formatStat(maxAbs) + '</span>';
      legend.appendChild(dlab);
    } else {
      var sbar = document.createElement('div');
      sbar.className = 'legend-bar';
      sbar.style.background = stopsToCss(SEQ_STOPS);
      legend.appendChild(sbar);
      var slab = document.createElement('div');
      slab.className = 'legend-labels';
      var unit = tool === 'slope' ? (checked('sl-percent') ? '%' : '°') : '';
      slab.innerHTML = '<span>' + formatStat(stats.min) + unit + '</span><span>' + formatStat(stats.max) + unit + '</span>';
      legend.appendChild(slab);
    }

    // Result metadata
    var dl = $('result-meta');
    while (dl.firstChild) dl.removeChild(dl.firstChild);
    var outGt = meta.geoTransform;
    addMeta(dl, 'Tool', TOOL_INFO[tool].label);
    addMeta(dl, 'Output', meta.dataType + ' · ' + meta.cols + ' × ' + meta.rows +
      ' · nodata ' + (meta.nodata === null || meta.nodata === undefined ? 'none' : meta.nodata));
    addMeta(dl, 'Compute', result.elapsed.toFixed(1) + ' ms');
    addMeta(dl, 'GeoTIFF size', formatBytes(result.bytes.length));
    addMeta(dl, 'Cells', stats.count + ' valid' + (stats.invalid ? ' · ' + stats.invalid + ' nodata/invalid' : ''));
    if (stats.count > 0) {
      addMeta(dl, 'Range', formatStat(stats.min) + ' … ' + formatStat(stats.max) +
        ' (mean ' + formatStat(stats.mean) + ')');
    }
    addMeta(dl, 'Output CRS', meta.epsg === null || meta.epsg === undefined ? 'none' : 'EPSG:' + meta.epsg);
    if (outGt) addMeta(dl, 'Output transform', '[' + outGt.map(formatCoord).join(', ') + ']');

    var download = $('download');
    download.disabled = false;
    download.textContent = 'Download GeoTIFF (' + formatBytes(result.bytes.length) + ')';
  }

  function selectTool(tool, autoRun) {
    if (TOOL_ORDER.indexOf(tool) < 0) return;
    if (!wasmReady) return;
    if (tool === 'viewshed' && current && !viewshedSupported(current.info)) return;
    selectedTool = tool;
    updateToolUI();
    if (autoRun && current) runSelected();
  }

  async function runSelected() {
    if (!wasmReady || !current) return;
    if (selectedTool === 'viewshed' && !viewshedSupported(current.info)) {
      showMessage('Viewshed needs a projected, north-up DEM (metres).');
      return;
    }
    clearMessage();
    var tool = selectedTool;
    var started = performance.now();
    var outBytes;
    try {
      outBytes = kit[tool](current.bytes, buildOptions(tool));
    } catch (err) {
      var suffix = (err && err.status === -4)
        ? ' (viewshed requires a projected, north-up DEM in metres)'
        : '';
      showMessage(TOOL_INFO[tool].label + ' failed: ' + (err && err.message ? err.message : String(err)) + suffix);
      return;
    }
    var elapsed = performance.now() - started;
    try {
      var decoded = kit.decodeTiff(outBytes);
      var result = {
        tool: tool,
        bytes: outBytes,
        meta: decoded.metadata,
        values: decoded.values,
        elapsed: elapsed,
        sourceName: current.name
      };
      lastResult = result;
      renderResult(result);
    } catch (err) {
      showMessage('Could not decode result GeoTIFF: ' + (err && err.message ? err.message : String(err)));
    }
  }

  async function loadTiffBytes(bytes, name) {
    if (!kit || !wasmReady) {
      showMessage('The WebAssembly module is still loading. Please try again in a moment.');
      return;
    }
    clearMessage();
    try {
      var info = kit.info(bytes);
      var tiffMeta = kit.parseTiff(bytes);
      current = { name: name, bytes: bytes, info: info, tiffMeta: tiffMeta };
      renderInputMetadata();
      setObserverDefaults(info, name);
      if (selectedTool === 'viewshed' && !viewshedSupported(info)) {
        selectedTool = 'hillshade';
      }
      updateToolUI();
      await runSelected();
    } catch (err) {
      current = null;
      lastResult = null;
      renderInputMetadata();
      updateToolUI();
      $('download').disabled = true;
      $('legend').hidden = true;
      $('view').style.display = 'none';
      $('canvas-empty').style.display = 'block';
      showMessage('Could not read "' + name + '": ' + (err && err.message ? err.message : String(err)));
    }
  }

  async function loadFile(file) {
    if (!file) return;
    try {
      var buffer = await file.arrayBuffer();
      await loadTiffBytes(new Uint8Array(buffer), file.name);
    } catch (err) {
      showMessage('Could not open file: ' + (err && err.message ? err.message : String(err)));
    }
  }

  async function loadSample(path) {
    clearMessage();
    try {
      var res = await fetch(path, { cache: 'no-store' });
      if (!res.ok) throw new Error('HTTP ' + res.status);
      var buffer = await res.arrayBuffer();
      var name = path.split('/').pop();
      await loadTiffBytes(new Uint8Array(buffer), name);
    } catch (err) {
      showMessage('Could not load sample "' + path + '": ' + (err && err.message ? err.message : String(err)));
    }
  }

  function bindEvents() {
    var fileInput = $('file-input');
    var dropzone = $('dropzone');

    fileInput.addEventListener('change', function () {
      if (fileInput.files && fileInput.files[0]) {
        loadFile(fileInput.files[0]);
        fileInput.value = '';
      }
    });

    dropzone.addEventListener('click', function (e) {
      if (e.target.closest('label') || e.target.closest('input')) return;
      fileInput.click();
    });
    dropzone.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        fileInput.click();
      }
    });
    ['dragenter', 'dragover'].forEach(function (ev) {
      dropzone.addEventListener(ev, function (e) {
        e.preventDefault();
        e.stopPropagation();
        dropzone.classList.add('dragover');
      });
    });
    ['dragleave', 'dragend'].forEach(function (ev) {
      dropzone.addEventListener(ev, function (e) {
        e.preventDefault();
        dropzone.classList.remove('dragover');
      });
    });
    dropzone.addEventListener('drop', function (e) {
      e.preventDefault();
      e.stopPropagation();
      dropzone.classList.remove('dragover');
      var files = e.dataTransfer && e.dataTransfer.files;
      if (files && files.length) loadFile(files[0]);
    });
    window.addEventListener('dragover', function (e) { e.preventDefault(); });
    window.addEventListener('drop', function (e) { e.preventDefault(); });

    var samples = document.querySelectorAll('.sample');
    for (var i = 0; i < samples.length; i++) {
      samples[i].addEventListener('click', function () {
        loadSample(this.getAttribute('data-sample'));
      });
    }

    var tools = document.querySelectorAll('.tool');
    for (var j = 0; j < tools.length; j++) {
      tools[j].addEventListener('click', function () {
        selectTool(this.getAttribute('data-tool'), true);
      });
    }

    $('run').addEventListener('click', runSelected);
    $('vs-defaults').addEventListener('click', function () {
      if (current) setObserverDefaults(current.info, current.name);
    });
    $('download').addEventListener('click', function () {
      if (!lastResult) return;
      var base = (lastResult.sourceName || 'landnav').replace(/\.(tif|tiff)$/i, '');
      var blob = new Blob([lastResult.bytes], { type: 'image/tiff' });
      var url = URL.createObjectURL(blob);
      var a = document.createElement('a');
      a.href = url;
      a.download = base + '_' + lastResult.tool + '.tif';
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(function () { URL.revokeObjectURL(url); }, 1500);
    });
  }

  async function init() {
    bindEvents();
    updateToolUI();
    renderInputMetadata();
    var badge = $('wasm-badge');
    var abi = $('abi-badge');
    try {
      var wasmUrl = new URL('landnav_kit.wasm', window.location.href).href;
      kit = await window.LandnavKitWasm.create(wasmUrl);
      wasmReady = true;
      badge.textContent = 'WASM ready · 0 imports';
      badge.className = 'badge badge-ok';
      abi.textContent = 'ABI ' + kit.abiVersion();
      $('footer-status').textContent = 'landnav_kit.wasm · ' + kit.abiVersion() +
        ' · ' + (kit.exports ? 'self-contained' : '');
      clearMessage();
      updateToolUI();
      var params = new URLSearchParams(window.location.search || '');
      var qTool = params.get('tool');
      if (qTool && TOOL_INFO[qTool]) selectedTool = qTool;
      var qSample = params.get('sample');
      var samples = {
        'stone_mountain_64x64_float32': 'samples/stone_mountain_64x64_float32.tif',
        'utm_obstacle_32x32_int16': 'samples/utm_obstacle_32x32_int16.tif'
      };
      if (qSample && samples[qSample]) {
        updateToolUI();
        loadSample(samples[qSample]);
      }
    } catch (err) {
      wasmReady = false;
      badge.textContent = 'WASM failed';
      badge.className = 'badge badge-err';
      techFail(err);
    }
  }

  function techFail(err) {
    var hint = '';
    if (window.location.protocol === 'file:') {
      hint = ' This page must be served over HTTP: run "python3 -m http.server 8000" in the demo folder and open http://localhost:8000/.';
    }
    showMessage('Could not load landnav_kit.wasm: ' + (err && err.message ? err.message : String(err)) + '.' + hint);
    updateToolUI();
  }

  document.addEventListener('DOMContentLoaded', init);
})();
