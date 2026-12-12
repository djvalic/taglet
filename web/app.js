/* taglet: the name tag page. Pick a template (and a theme), type the
   names, pick size, font and colours; the preview comes from the printer
   (the same shapes the G-code is made from). Print, save, or download a
   3MF or STL. Plain browser JavaScript, no libraries, nothing from the
   internet. GPLv3 like the rest of the plugin. */
(function () {
  'use strict';

  var BASE = '/server/taglet/';
  var ROLE_TITLES = {plate: 'Plate', text: 'Letters', from: 'From line', deco: 'Decoration'};
  var S = {state: null, view: 'top', preview: null, busy: false, timer: null, seq: 0,
           d: {template: 'gift', size: null, font: null, text: {}, raise: null,
               border: false, hole: true, mount: 'screws', labels: true,
               holiday: '', theme: '', material: 'PLA', purge_volume: 80,
               ironing: {on: true, plate: true, plate_all: true, text: true, deco: true},
               wipe: true,
               colours: {mode: 'single', plate: 0, text: 0, from: 0, deco: 0}}};

  function $(id) { return document.getElementById(id); }
  function show(id, on) { $(id).classList.toggle('hidden', !on); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c];
    });
  }
  function api(path, body) {
    var opt = body === undefined ? {} : {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body)
    };
    return fetch(BASE + path, opt).then(function (r) {
      return r.text().then(function (t) {
        var j = null;
        try { j = JSON.parse(t); } catch (e) { /* not JSON */ }
        if (!r.ok) {
          var m = j && j.error ? (j.error.message || j.error) : (t || r.statusText);
          throw new Error(typeof m === 'string' ? m : JSON.stringify(m));
        }
        return j && j.result !== undefined ? j.result : j;
      });
    });
  }
  function say(text, level) {
    var m = $('msg');
    m.textContent = text || '';
    m.className = 'msg ' + (level || '');
  }
  function tpl() {
    var t = null;
    S.state.templates.forEach(function (x) { if (x.id === S.d.template) t = x; });
    return t;
  }
  function has(opt) { return tpl().options.indexOf(opt) >= 0; }

  // ---------- Kiln OS: what the printer has ----------
  // /machine/kiln_os/info (plugin API 1.22): the printer's features; the
  // page only uses it for the header, the plugin's own state decides.
  function kilnInfo() {
    return fetch('/machine/kiln_os/info').then(function (r) {
      return r.ok ? r.json() : null;
    }).then(function (j) { return j && (j.result || j); }).catch(function () { return null; });
  }

  // ---------- header ----------
  function renderChips(info) {
    var st = S.state, c = [];
    c.push('<span class="chip">Nozzle ' + st.nozzle + ' mm</span>');
    c.push('<span class="chip">Bed ' + Math.round(st.bed[2] - st.bed[0]) + ' x ' +
           Math.round(st.bed[3] - st.bed[1]) + ' mm</span>');
    c.push(st.multi.available ? '<span class="chip ok">More colours</span>'
                              : '<span class="chip off">One colour</span>');
    var dev = info && info.device;
    if (dev && dev.name) c.push('<span class="chip">' + esc(dev.name) + '</span>');
    if (st.printing) c.push('<span class="chip warn">Printing</span>');
    if (!st.api_ok) c.push('<span class="chip warn">Needs Kiln OS plugin API 1.22</span>');
    $('chips').innerHTML = c.join('');
    $('ver').textContent = st.version;
  }

  // ---------- 1: templates ----------
  function renderTemplates() {
    $('templates').innerHTML = S.state.templates.map(function (t) {
      return '<button class="pickcard' + (t.id === S.d.template ? ' sel' : '') + '" data-t="' +
        t.id + '"><b>' + esc(t.title) + '</b><span>' + esc(t.about) + '</span></button>';
    }).join('');
  }
  function setTemplate(id) {
    var keepText = S.d.text;
    S.d.template = id;
    var t = tpl();
    S.d.size = t.size;
    S.d.raise = t.raise;
    S.d.text = keepText;
    if (!has('theme')) { S.d.holiday = ''; S.d.theme = ''; }
    if (has('stripes')) candyDefaults();
    renderAll();
  }
  // a candy cane: white plate, red stripes, green (else red) name, from
  // the loaded slots' colours when there are such
  function candyDefaults() {
    var sl = (S.state.slots || []).filter(ready);
    if (sl.length < 2) return;
    function rgb(s) {
      var h = (s.color || '').replace('#', '');
      if (h.length < 6) return null;
      return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
    }
    function best(score, not) {
      var b = null, bs = -1e9;
      sl.forEach(function (s) {
        var c = rgb(s);
        if (!c || not.indexOf(s.n) >= 0) return;
        var v = score(c);
        if (v > bs) { bs = v; b = s.n; }
      });
      return b;
    }
    var white = best(function (c) { return c[0] + c[1] + c[2] - 2 * (Math.max.apply(null, c) - Math.min.apply(null, c)); }, []);
    var red = best(function (c) { return c[0] - (c[1] + c[2]) / 2; }, [white]);
    var green = best(function (c) { return c[1] - (c[0] + c[2]) / 2; }, [white, red]);
    if (white) S.d.colours.plate = white;
    if (red) S.d.colours.deco = red;
    var name = green || red;
    if (name) S.d.colours.text = name;
  }

  // ---------- 2: themes ----------
  function sketchSvg(sk, cls) {
    if (!sk) return '';
    var pad = 2, w = sk.w + 2 * pad, h = sk.h + 2 * pad;
    return '<svg class="' + cls + '" viewBox="' + (-pad) + ' ' + (-pad) + ' ' + w + ' ' + h +
      '"><g transform="translate(0 ' + sk.h + ') scale(1 -1)">' +
      '<path class="sk-plate" fill-rule="nonzero" d="' + sk.plate + '"/>' +
      (sk.deco ? '<path class="sk-deco" d="' + sk.deco + '"/>' : '') + '</g></svg>';
  }
  function renderThemes() {
    var on = has('theme');
    show('theme-card', on);
    if (!on) return;
    $('theme-help').textContent = S.d.template === 'gift'
      ? 'Pick a holiday, then a shape or decoration. Decorations stand up like the letters and can have their own colour.'
      : 'Pick a holiday: its decoration goes in the corners of the sign.';
    var hs = S.state.holidays;
    $('holidays').innerHTML = '<button class="btn ghost small' + (!S.d.holiday ? ' sel' : '') +
      '" data-h="">No theme</button>' + hs.map(function (h) {
        return '<button class="btn ghost small' + (h.id === S.d.holiday ? ' sel' : '') +
          '" data-h="' + h.id + '">' + esc(h.title) + '</button>';
      }).join('');
    var hol = null;
    hs.forEach(function (h) { if (h.id === S.d.holiday) hol = h; });
    if (!hol) { $('themes').innerHTML = ''; return; }
    var sk = S.state.sketches[S.d.template] || {};
    $('themes').innerHTML = hol.themes.map(function (t) {
      return '<button class="theme' + (t.id === S.d.theme ? ' sel' : '') + '" data-th="' + t.id +
        '">' + sketchSvg((sk[hol.id] || {})[t.id], 'sketch') + '<span>' + esc(t.title) +
        '</span></button>';
    }).join('');
  }

  // ---------- 3: the words ----------
  function renderFields() {
    var t = tpl();
    $('fields').innerHTML = t.fields.map(function (f) {
      var v = S.d.text[f.id] || '';
      if (f.batch) {
        return '<label class="field"><span>' + esc(f.title) +
          ' <span class="muted small">(one per line: a tag for each)</span></span>' +
          '<textarea rows="2" data-f="' + f.id + '" maxlength="600">' + esc(v) + '</textarea></label>';
      }
      return '<label class="field"><span>' + esc(f.title) + ' <span class="muted small">(optional)</span></span>' +
        '<input type="text" data-f="' + f.id + '" maxlength="40" value="' + esc(v) + '"></label>';
    }).join('');
    show('labels-row', has('labels'));
    $('labels').checked = S.d.labels;
  }

  // ---------- 4: the look ----------
  function renderLook() {
    var t = tpl();
    var shaped = S.d.template === 'gift' && themeShape() !== 'tag';
    $('sizes').innerHTML = t.sizes.map(function (s) {
      return '<button class="btn ghost small' + (s.id === S.d.size ? ' sel' : '') + '" data-s="' +
        s.id + '">' + esc(s.label) + (shaped ? '' : ' <span class="muted">' +
        (t.fit_width ? s.h + ' mm tall' : s.w + ' x ' + s.h + ' mm') + '</span>') + '</button>';
    }).join('');
    $('fonts').innerHTML = S.state.fonts.map(function (f) {
      return '<button class="fontcard' + (f.id === S.d.font ? ' sel' : '') + '" data-font="' + f.id +
        '" title="' + esc(f.about) + '"><svg viewBox="0 -1 60 18"><g transform="translate(0 16) scale(1 -1)">' +
        '<path d="' + f.sample + '"/></g></svg><span>' + esc(f.name) + '</span></button>';
    }).join('');
    $('raise').value = S.d.raise;
    show('border-row', has('border'));
    $('border').checked = S.d.border;
    show('hole-row', has('hole'));
    $('hole').checked = S.d.hole;
    show('mount-row', has('mount'));
    $('mount').value = S.d.mount;
  }
  function themeShape() {
    var shape = 'tag';
    S.state.holidays.forEach(function (h) {
      if (h.id !== S.d.holiday) return;
      h.themes.forEach(function (t) { if (t.id === S.d.theme) shape = t.shape; });
    });
    return shape;
  }

  // ---------- 5: colours ----------
  function roles() {
    var r = ['plate', 'text'];
    if (S.d.template === 'gift') r.push('from');
    if (S.d.theme || has('stripes')) r.push('deco');
    return r;
  }
  function ready(s) { return s.material && s.inserted; }
  function renderColours() {
    var st = S.state, multi = st.multi.available;
    if (!multi) S.d.colours.mode = 'single';
    $('mode-multi').disabled = !multi;
    $('mode-single').classList.toggle('sel', S.d.colours.mode === 'single');
    $('mode-multi').classList.toggle('sel', S.d.colours.mode === 'multi');
    $('multi-why').textContent = multi ? 'Plate in one colour, letters (and decorations) in others: the colour changes only on the top layers.' : st.multi.reason;
    var slots = st.slots;
    show('material-row', !slots.length);
    if (!slots.length) { $('roles').innerHTML = ''; return; }
    var list = S.d.colours.mode === 'multi' ? roles() : ['plate'];
    $('roles').innerHTML = list.map(function (role) {
      var cur = S.d.colours[role] || 0;
      var opts = role === 'from' || role === 'deco'
        ? '<button class="slotbtn' + (!cur ? ' sel' : '') + '" data-role="' + role +
          '" data-n="0"><span class="swatch same"></span>Same as the letters</button>' : '';
      opts += slots.map(function (s) {
        var col = s.color ? '#' + s.color : 'transparent';
        return '<button class="slotbtn' + (cur === s.n ? ' sel' : '') + '"' +
          (ready(s) ? '' : ' disabled') + ' data-role="' + role + '" data-n="' + s.n + '">' +
          '<span class="swatch" style="background:' + col + '"></span>' +
          (s.source === 'ifs' ? 'Slot ' + s.n : 'T' + s.tool) + ' ' +
          '<span class="muted">' + esc(s.material || 'empty') + '</span></button>';
      }).join('');
      var title = S.d.colours.mode === 'single' ? 'Filament'
        : (role === 'deco' && has('stripes') ? 'Stripes' : ROLE_TITLES[role]);
      return '<div class="role"><span class="role-t">' + title + '</span><div class="row wrap">' +
        opts + '</div></div>';
    }).join('') + accentRow();
  }
  // a theme whose decoration has accents (holly's berries): plate colour
  // (one layer, no colour change of their own) or the letters' colour
  function curTheme() {
    var th = null;
    (S.state.holidays || []).forEach(function (h) {
      if (h.id === S.d.holiday) h.themes.forEach(function (t) { if (t.id === S.d.theme) th = t; });
    });
    return th;
  }
  function accentRow() {
    var th = curTheme();
    if (S.d.colours.mode !== 'multi' || !th || !th.accent) return '';
    var cur = S.d.colours.accent === 'text' ? 'text' : 'plate';
    var name = th.accent.charAt(0).toUpperCase() + th.accent.slice(1);
    return '<div class="role"><span class="role-t">' + esc(name) + '</span><div class="row wrap">' +
      [['plate', 'Plate colour (flat, no extra change)'], ['text', 'Letters colour (raised)']]
        .map(function (o) {
          return '<button class="slotbtn' + (cur === o[0] ? ' sel' : '') + '" data-accent="' +
            o[0] + '">' + o[1] + '</button>';
        }).join('') + '</div></div>';
  }
  function defaultSlots() {
    var sl = S.state.slots.filter(ready);
    if (!sl.length) return;
    var loaded = sl.filter(function (s) { return s.loaded; })[0] || sl[0];
    if (!S.d.colours.plate) S.d.colours.plate = loaded.n;
    if (!S.d.colours.text) {
      var other = sl.filter(function (s) { return s.n !== S.d.colours.plate; })[0];
      S.d.colours.text = other ? other.n : loaded.n;
    }
  }

  // ---------- the preview ----------
  function design() {
    var d = JSON.parse(JSON.stringify(S.d));
    var keep = {};
    tpl().fields.forEach(function (f) { keep[f.id] = d.text[f.id] || ''; });
    d.text = keep;
    if (d.colours.mode === 'single') d.colours = {mode: 'single', plate: d.colours.plate};
    return d;
  }
  function schedule() {
    clearTimeout(S.timer);
    S.timer = setTimeout(updatePreview, 350);
  }
  function updatePreview() {
    var seq = ++S.seq;
    api('preview', {design: design()}).then(function (p) {
      if (seq !== S.seq) return;
      S.preview = p;
      say('');
      drawPreview();
    }).catch(function (e) {
      if (seq !== S.seq) return;
      S.preview = null;
      $('preview').innerHTML = '<p class="muted small empty">' + esc(e.message) + '</p>';
      $('notes').innerHTML = '';
      $('summary').textContent = '';
      show('purge-why', false);
      show('purge-row', false);
      $('print-btn').disabled = true;
      $('save-btn').disabled = true;
    });
  }
  function colourOf(role) {
    var p = S.preview;
    var c = p.colours[role] || S.state.default_colours[role] || '#cccccc';
    return c.charAt(0) === '#' ? c : '#' + c;
  }
  function shade(hex, f) {
    var n = parseInt(hex.slice(1, 7), 16);
    var r = Math.round(((n >> 16) & 255) * f), g = Math.round(((n >> 8) & 255) * f),
        b = Math.round((n & 255) * f);
    return 'rgb(' + Math.min(255, r) + ',' + Math.min(255, g) + ',' + Math.min(255, b) + ')';
  }
  function lighter(hex) {
    var n = parseInt(hex.slice(1, 7), 16), out = [16, 8, 0].map(function (sh) {
      var v = (n >> sh) & 255;
      return Math.round(v + (255 - v) * 0.35);
    });
    if (out[0] + out[1] + out[2] > 700) out = out.map(function (v) { return Math.round(v * 0.8); });
    return 'rgb(' + out.join(',') + ')';
  }
  function tagSvg(t, x, y, mode) {
    // one tag at (x, y) in mm, Y up
    var g = '<g transform="translate(' + x + ' ' + y + ')">';
    if (mode === '3d') {
      var depth = t.thick * 2.2;
      for (var k = depth; k > 0; k -= 0.6) {
        g += '<path transform="translate(0 ' + (-k) + ')" fill="' + shade(colourOf('plate'), 0.55) +
          '" d="' + t.plate + '"/>';
      }
    }
    var plateC = colourOf('plate');
    g += '<path fill="' + plateC + '" stroke="rgba(0,0,0,.35)" stroke-width="0.3" d="' +
      t.plate + '"/>';
    t.parts.forEach(function (p) {
      var c = colourOf(p.role);
      // one colour: the raised parts a little lighter, so they show
      // (a plate-colour accent keeps the plate's colour, outlined)
      var accent = p.role === 'plate';
      if (!accent && c.toLowerCase() === plateC.toLowerCase()) c = lighter(c);
      if (mode === '3d') {
        var h = p.height * 2.2;
        for (var k2 = h; k2 > 0; k2 -= 0.4) {
          g += '<path transform="translate(0 ' + (k2 - h) + ')" fill="' + shade(c, 0.6) + '" d="' +
            p.path + '"/>';
        }
        g += '<path fill="' + c + '"' + (accent ? ' stroke="rgba(0,0,0,.35)" stroke-width="0.25"' : '') +
          ' d="' + p.path + '"/>';
      } else {
        g += '<path fill="' + c + '" stroke="rgba(0,0,0,.45)" stroke-width="0.25" d="' + p.path + '"/>';
      }
    });
    return g + '</g>';
  }
  function towerSvg(tw) {
    if (!tw) return '';
    var g = '', sw = (tw.x1 - tw.x0) / tw.strips, cols = [];
    Object.keys(S.preview.colours).forEach(function (r) {
      if (r !== 'plate') cols.push(colourOf(r));
    });
    for (var i = 0; i < tw.strips; i++) {
      g += '<rect class="towerrect" x="' + (tw.x0 + i * sw) + '" y="' + tw.y0 + '" width="' + sw +
        '" height="' + (tw.y1 - tw.y0) + '" fill="' + (cols[i] || colourOf('plate')) + '"/>';
    }
    return g;
  }
  function renderIron() {
    var p = S.preview, ir = S.d.ironing;
    show('iron-parts', ir.on);
    show('iron-deco-row', !!(p && p.tools && p.tools.deco));
    var m = p && p.ironing ? p.ironing.minutes : 0;
    $('iron-time').textContent = ir.on && m ? 'Adds about ' + Math.max(1, Math.round(m)) +
      ' min.' : '';
  }
  function renderPurge() {
    var p = S.preview, pg = p && p.purge;
    show('purge-why', !!(pg && pg.method !== 'none'));
    show('purge-row', !!(pg && pg.method === 'tower'));
    if (!pg) return;
    $('purge-why').textContent = (pg.method === 'tower' ? 'Purge tower: ' :
      pg.method === 'box' ? 'Purge box: ' : '') + pg.why;
  }
  function drawPreview() {
    var p = S.preview, svg;
    if (!p) return;
    if (S.view === 'bed') {
      var b = p.bed, bw = b[2] - b[0], bh = b[3] - b[1];
      svg = '<svg viewBox="' + (b[0] - 2) + ' ' + (-b[3] - 2) + ' ' + (bw + 4) + ' ' + (bh + 4) +
        '"><g transform="scale(1 -1)"><rect class="bedrect" x="' + b[0] + '" y="' + b[1] +
        '" width="' + bw + '" height="' + bh + '" rx="3"/>' +
        p.tags.map(function (t) { return tagSvg(t, t.x, t.y, 'top'); }).join('') +
        towerSvg(p.tower) + '</g></svg>';
    } else {
      // the first tag, big (and how many more)
      var t = p.tags[0], pad = 4, tall = S.view === '3d' ? t.thick * 2.2 + 3 : 0;
      svg = '<svg viewBox="' + (-pad) + ' ' + (-t.h - pad - tall) + ' ' + (t.w + 2 * pad) + ' ' +
        (t.h + 2 * pad + tall) + '"><g transform="scale(1 -1)' +
'">' + tagSvg(t, 0, 0, S.view) +
        '</g></svg>';
    }
    $('preview').innerHTML = svg;
    renderPurge();
    renderIron();
    var n = p.tags.length;
    var notes = p.notes.slice();
    $('notes').innerHTML = notes.map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('');
    var t0 = p.tags[0];
    var tools = Object.keys(p.tools).map(function (r) {
      var tl = p.tools[r];
      return ROLE_TITLES[r] + ': ' + (tl.slot ? 'slot ' + tl.slot + ' ' : '') + tl.material + ' ' +
        tl.temp + ' °C';
    });
    // widths differ when they follow the names (candy cane)
    var ws = p.tags.map(function (t) { return Math.round(t.w); });
    var wmin = Math.min.apply(null, ws), wmax = Math.max.apply(null, ws);
    $('summary').textContent = (n > 1 ? n + ' tags, ' : '') +
      (wmin === wmax ? wmax : wmin + '-' + wmax) + ' x ' + Math.round(t0.h) + ' mm. ' + (p.mode === 'multi' ? tools.join('; ') : tools[0]) +
      (p.tower ? '. Purge tower ' + Math.round(p.tower.x1 - p.tower.x0) + ' x ' +
       Math.round(p.tower.y1 - p.tower.y0) + ' mm beside the tags (see "On the bed")' : '');
    $('print-btn').disabled = S.state.printing || !S.state.api_ok;
    $('save-btn').disabled = false;
    renderDownloads();
  }
  function renderDownloads() {
    var p = S.preview, extra = '';
    if (p && p.mode === 'multi') {
      var seen = {};
      // plate-colour accents (holly berries) come with the plate's STL
      p.tags[0].parts.forEach(function (x) { if (x.role !== 'plate') seen[x.role] = 1; });
      extra = ['plate'].concat(Object.keys(seen)).map(function (r) {
        return '<button class="btn ghost small" data-fmt="stl" data-role="' + r + '">STL: ' +
          ROLE_TITLES[r].toLowerCase() + '</button>';
      }).join('');
    }
    $('downloads').innerHTML =
      '<button class="btn ghost small" data-fmt="3mf">3MF (all colours)</button>' +
      '<button class="btn ghost small" data-fmt="stl">STL (all)</button>' + extra;
  }

  // ---------- print, save, download ----------
  function make(start) {
    if (S.busy) return;
    S.busy = true;
    say(start ? 'Making the G-code and starting…' : 'Making the G-code…');
    api('make', {design: design(), start: start}).then(function (r) {
      var s = r.summary;
      say((start ? 'Printing ' : 'Saved as ') + r.filename + ': ' + s.layers + ' layers, about ' +
          s.minutes + ' min' + (s.ironing && s.ironing.minutes ? ' (ironing ' +
          Math.max(1, Math.round(s.ironing.minutes)) + ')' : '') + (s.changes ? ', ' + s.changes + ' colour change' +
          (s.changes > 1 ? 's' : '') : '') + '.', 'ok');
      showBack();
    }).catch(function (e) { say(e.message, 'error'); })
      .then(function () { S.busy = false; });
  }
  // After a print or a save: a way back to the printer's own page
  // (Mainsail or Fluidd, whichever serves /), the page the user came from
  // when that was one of the printer's own
  function backTarget() {
    var r = document.referrer;
    try {
      var u = new URL(r);
      if (u.host === location.host && u.pathname.indexOf('/server/taglet') !== 0) return r;
    } catch (e) { /* no referrer */ }
    return '/';
  }
  function showBack() {
    var a = $('back-ui');
    a.href = backTarget();
    show('back-row', true);
    if (S.uiName) return;
    fetch('/', {cache: 'no-store'}).then(function (r) { return r.ok ? r.text() : ''; })
      .then(function (html) {
        var t = (/<title>([^<]*)/i.exec(html) || [])[1] || '';
        S.uiName = /mainsail/i.test(t) ? 'Mainsail' : /fluidd/i.test(t) ? 'Fluidd' : '';
        if (S.uiName) a.textContent = 'Back to ' + S.uiName;
      }).catch(function () { /* keeps "Back to the printer" */ });
  }
  function confirmPrint() {
    var p = S.preview;
    if (!p) return;
    var tools = Object.keys(p.tools).map(function (r) {
      var tl = p.tools[r];
      return ROLE_TITLES[r].toLowerCase() + ' from ' + (tl.slot ? 'slot ' + tl.slot : tl.material);
    });
    $('confirm-text').textContent = 'Print ' + (p.tags.length > 1 ? p.tags.length + ' tags' : 'the tag') +
      (p.mode === 'multi' ? ' (' + tools.join(', ') + ')' : '') +
      (p.tower ? ', with a purge tower beside it' : '') +
      (p.ironing && p.ironing.roles.length ? ', ironing the tops' : '') +
      '? The bed should be clean and empty.';
    show('confirm', true);
  }
  function download(fmt, role) {
    say('Making the ' + fmt.toUpperCase() + '…');
    api('model', {design: design(), format: fmt, role: role || null}).then(function (r) {
      var bin = atob(r.data), buf = new Uint8Array(bin.length);
      for (var i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);
      var blob = new Blob([buf], {type: fmt === '3mf'
        ? 'application/vnd.ms-package.3dmanufacturing-3dmodel+xml' : 'model/stl'});
      var a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = r.filename;
      document.body.appendChild(a);
      a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
      say('');
    }).catch(function (e) { say(e.message, 'error'); });
  }

  // ---------- wiring ----------
  function renumber() {
    var n = 1;
    var hs = document.querySelectorAll('.form > section');
    for (var i = 0; i < hs.length; i++) {
      if (hs[i].classList.contains('hidden')) continue;
      var h = hs[i].querySelector('h2');
      h.textContent = h.textContent.replace(/^\d+\. /, n + '. ');
      n++;
    }
  }
  function renderAll() {
    renderTemplates();
    renderThemes();
    renderFields();
    renderLook();
    renderColours();
    renumber();
    schedule();
  }
  function wire() {
    document.body.addEventListener('click', function (ev) {
      var b = ev.target.closest('button');
      if (!b || b.disabled) return;
      if (b.dataset.t) { setTemplate(b.dataset.t); return; }
      if (b.dataset.h !== undefined) {
        S.d.holiday = b.dataset.h;
        S.d.theme = '';
        if (b.dataset.h) {
          S.state.holidays.forEach(function (h) {
            if (h.id === b.dataset.h) S.d.theme = h.themes[0].id;
          });
        }
        renderAll();
        return;
      }
      if (b.dataset.th) { S.d.theme = b.dataset.th; renderAll(); return; }
      if (b.dataset.s) { S.d.size = b.dataset.s; renderLook(); schedule(); return; }
      if (b.dataset.font) { S.d.font = b.dataset.font; renderLook(); schedule(); return; }
      if (b.dataset.mode) {
        S.d.colours.mode = b.dataset.mode;
        renderColours();
        schedule();
        return;
      }
      if (b.dataset.accent) {
        S.d.colours.accent = b.dataset.accent;
        renderColours();
        schedule();
        return;
      }
      if (b.dataset.role) {
        S.d.colours[b.dataset.role] = parseInt(b.dataset.n, 10);
        renderColours();
        schedule();
        return;
      }
      if (b.dataset.fmt) { download(b.dataset.fmt, b.dataset.role); return; }
      if (b.id === 'view-top' || b.id === 'view-3d' || b.id === 'view-bed') {
        S.view = b.id.slice(5);
        ['top', '3d', 'bed'].forEach(function (v) {
          $('view-' + v).classList.toggle('sel', v === S.view);
        });
        drawPreview();
        return;
      }
      if (b.id === 'print-btn') { confirmPrint(); return; }
      if (b.id === 'confirm-yes') { show('confirm', false); make(true); return; }
      if (b.id === 'confirm-no') { show('confirm', false); return; }
      if (b.id === 'save-btn') { make(false); return; }
    });
    document.body.addEventListener('input', function (ev) {
      var el = ev.target;
      if (el.dataset && el.dataset.f) { S.d.text[el.dataset.f] = el.value; schedule(); }
    });
    document.body.addEventListener('change', function (ev) {
      var el = ev.target;
      if (el.id === 'labels') S.d.labels = el.checked;
      else if (el.id === 'border') S.d.border = el.checked;
      else if (el.id === 'hole') S.d.hole = el.checked;
      else if (el.id === 'mount') S.d.mount = el.value;
      else if (el.id === 'raise') S.d.raise = el.value;
      else if (el.id === 'material') S.d.material = el.value;
      else if (el.id === 'purge-volume') S.d.purge_volume = parseFloat(el.value) || 80;
      else if (el.id === 'iron-on') S.d.ironing.on = el.checked;
      else if (el.id === 'iron-plate') S.d.ironing.plate = el.checked;
      else if (el.id === 'iron-band') S.d.ironing.plate_all = !el.checked;
      else if (el.id === 'iron-text') S.d.ironing.text = el.checked;
      else if (el.id === 'iron-deco') S.d.ironing.deco = el.checked;
      else if (el.id === 'wipe') S.d.wipe = el.checked;
      else return;
      schedule();
    });
  }

  function start() {
    wire();
    Promise.all([api('state'), kilnInfo()]).then(function (r) {
      S.state = r[0];
      S.d.font = S.state.fonts[0].id;
      S.d.text = {to: 'Annabel', from: 'Grandpa', name: 'Annabel'};
      $('material').innerHTML = S.state.materials.map(function (m) {
        return '<option>' + esc(m) + '</option>';
      }).join('');
      defaultSlots();
      setTemplate('gift');
      renderChips(r[1]);
    }).catch(function (e) { say('Could not read the printer: ' + e.message, 'error'); });
  }
  start();
})();
