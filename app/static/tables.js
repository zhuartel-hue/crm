// Kolumny tabel: poszerzanie (przeciagnij prawa krawedz naglowka) i zmiana kolejnosci (przeciagnij naglowek).
// Ustawienia zapisywane na serwerze dla zalogowanego uzytkownika i danej listy. Dwuklik na krawedzi = reset.
(function () {
  var cache = {};
  function keyOf(table) {
    var all = Array.prototype.slice.call(document.querySelectorAll('.card.tbl > table'));
    return location.pathname + '#' + all.indexOf(table);
  }
  function headRow(table) { return table.rows[0] && table.rows[0].querySelector('th') ? table.rows[0] : null; }
  function plainRows(table, n) {
    return Array.prototype.filter.call(table.rows, function (r) {
      if (r.cells.length !== n) return false;
      for (var i = 0; i < r.cells.length; i++) if (r.cells[i].colSpan > 1) return false;
      return true;
    });
  }
  function tag(table) {
    var h = headRow(table); if (!h || h.dataset.tagged) return h;
    var n = h.cells.length;
    plainRows(table, n).forEach(function (r) { for (var i = 0; i < n; i++) r.cells[i].dataset.ci = i; });
    h.dataset.tagged = '1';
    return h;
  }
  function applyOrder(table, order) {
    var h = headRow(table), n = h.cells.length;
    if (!order || order.length !== n) return;
    plainRows(table, n).forEach(function (r) {
      var byCi = {}; Array.prototype.forEach.call(r.cells, function (c) { byCi[c.dataset.ci] = c; });
      order.forEach(function (ci) { if (byCi[ci]) r.appendChild(byCi[ci]); });
    });
  }
  // Szerokosci jak w arkuszu: zapisane w px, zmienia sie tylko przeciagana kolumna. Tabela ZAWSZE wypelnia okno
  // (width 100%): kolumna z nazwa (td.cut, np. Nabywca, Klient) nie ma stalej szerokosci i bierze reszte miejsca,
  // wiec poszerzenie jednej kolumny zweza tylko nazwe. Dopiero gdy okno jest wezsze niz suma kolumn + 160 px na nazwe,
  // karta przewija sie w bok. Lista bez kolumny z nazwa: przeglądarka rozklada wolne miejsce proporcjonalnie.
  function visible(c) { return c.getBoundingClientRect().width > 0; }
  function cells(h) { return Array.prototype.filter.call(h.cells, visible); }
  function flexCi(table) {
    var c = table.querySelector('td.cut[data-ci]');
    return c ? c.dataset.ci : null;
  }
  var FLEX_MIN = 140, FLEX_FLOOR = 72;
  function setFixed(table) {
    // Uklad liczony do szerokosci karty: suma kolumn = dostepne miejsce, nigdy wiecej (o ile tresci sie mieszcza).
    // Za malo miejsca: najpierw zweza sie nazwa (do FLEX_MIN), potem kolumny z wlasna szerokoscia (najwyzej do
    // szerokosci tresci), na koncu nazwa do FLEX_FLOOR; dopiero gdy i to za malo, karta przewija sie w bok.
    var h = headRow(table), flex = flexCi(table), card = table.parentElement, cs = getComputedStyle(card);
    var avail = Math.floor(card.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight));
    var cols = [], fth = null, sum = 0, minSum = 0;
    cells(h).forEach(function (c) {
      if (flex !== null && c.dataset.ci === flex) { fth = c; return; }
      var w = +c.dataset.w, m = Math.min(+c.dataset.min || w, w);
      cols.push({ c: c, w: w, m: m }); sum += w; minSum += m;
    });
    var room = avail - (fth ? FLEX_MIN : 0);
    if (sum > room && sum > minSum) {
      var k = Math.max(0, Math.min(1, (sum - Math.max(room, minSum)) / (sum - minSum)));
      sum = 0;
      cols.forEach(function (x) { x.w = Math.round(x.w - (x.w - x.m) * k); sum += x.w; });
    }
    cols.forEach(function (x) { x.c.style.width = x.w + 'px'; });
    var fw = fth ? Math.max(FLEX_FLOOR, avail - sum) : 0;
    if (fth) fth.style.width = fw + 'px';
    table.style.tableLayout = 'fixed'; table.style.width = '100%';
    table.style.minWidth = (sum + fw) + 'px'; table.classList.add('cols-fixed');
  }
  function applyWidths(table, widths) {
    widths = widths || {};
    var h = headRow(table), flex = flexCi(table);
    table.style.tableLayout = ''; table.style.width = ''; table.style.minWidth = ''; table.classList.remove('cols-fixed');
    Array.prototype.forEach.call(h.cells, function (c) { c.style.width = ''; c.dataset.w = ''; });
    var own = Object.keys(widths).filter(function (k) { return k !== flex; });
    if (!own.length) return;
    // pomiar w ukladzie automatycznym = najmniejsza szerokosc, przy ktorej kwota, data czy status sie mieszcza;
    // wezej nie zmniejszamy (uciete kwoty "1 000,…" sa mylace), wezsza robi sie tylko kolumna z nazwa
    table.style.width = 'auto';  // szerokosc tresci (bez rozkladania wolnego miejsca na kolumny)
    cells(h).forEach(function (c) {
      if (c.dataset.ci === flex) return;
      var auto = Math.ceil(c.getBoundingClientRect().width) + 1;  // w gore: ulamek piksela tez ucina kwote
      c.dataset.min = auto;
      c.dataset.w = Math.max(+widths[c.dataset.ci] || 0, auto);
    });
    setFixed(table);
  }
  function state(table) {
    var h = headRow(table), widths = {};
    Array.prototype.forEach.call(h.cells, function (c) { if (c.dataset.w) widths[c.dataset.ci] = Math.round(+c.dataset.w); });
    return { order: Array.prototype.map.call(h.cells, function (c) { return +c.dataset.ci; }), widths: widths };
  }
  var timers = {};
  function save(table) {
    var k = keyOf(table), st = state(table); cache[k] = st;
    clearTimeout(timers[k]);
    timers[k] = setTimeout(function () {
      fetch('/ustawienia/kolumny', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ t: k, order: st.order, widths: st.widths }) });
    }, 400);
  }
  function reset(table) {
    var k = keyOf(table); delete cache[k];
    fetch('/ustawienia/kolumny', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ t: k, reset: true }) }).then(function () { location.reload(); });
  }
  function wire(table) {
    var h = tag(table); if (!h || h.dataset.wired) return; h.dataset.wired = '1';
    Array.prototype.forEach.call(h.cells, function (th) {
      th.classList.add('col-th');
      var g = document.createElement('span'); g.className = 'col-grip'; g.setAttribute('aria-hidden', 'true');
      th.appendChild(g);
    });
    var mode = null, th0 = null, x0 = 0, w0 = 0, rest = 0, moved = false;
    h.addEventListener('pointerdown', function (e) {
      if (e.button !== 0 || e.target.closest('a,input,button,select')) return;
      th0 = e.target.closest('th'); if (!th0) return;
      x0 = e.clientX; moved = false;
      if (e.target.classList.contains('col-grip')) {
        mode = 'resize'; w0 = th0.getBoundingClientRect().width;
        e.preventDefault();
      } else mode = 'move';
      h.setPointerCapture(e.pointerId);
    });
    h.addEventListener('pointermove', function (e) {
      if (!mode) return;
      var dx = e.clientX - x0;
      if (mode === 'resize') {
        if (Math.abs(dx) < 3 && !moved) return;  // zwykle klikniecie przy krawedzi niczego nie zmienia
        // jak w arkuszu: zmienia sie tylko przeciagana kolumna, pozostale zostaja w miejscu (px)
        if (!moved) {
          var flex = flexCi(table);
          cells(h).forEach(function (c) {
            if (c.dataset.ci === flex) return;
            c.dataset.w = Math.ceil(c.getBoundingClientRect().width);
            if (!c.dataset.min && !table.classList.contains('cols-fixed')) c.dataset.min = c.dataset.w;
          });
          document.body.classList.add('col-resizing');
        }
        th0.dataset.w = Math.max(+th0.dataset.min || 40, Math.round(w0 + dx));
        setFixed(table); moved = true;
      } else if (Math.abs(dx) > 8) {
        moved = true; th0.classList.add('col-moving');
        var el = document.elementFromPoint(e.clientX, e.clientY), over = el && el.closest('th');
        if (over && over !== th0 && over.parentNode === h) {
          var r = over.getBoundingClientRect(), after = e.clientX > r.left + r.width / 2;
          var order = Array.prototype.map.call(h.cells, function (c) { return +c.dataset.ci; });
          var from = order.indexOf(+th0.dataset.ci); order.splice(from, 1);
          var to = order.indexOf(+over.dataset.ci) + (after ? 1 : 0); order.splice(to, 0, +th0.dataset.ci);
          applyOrder(table, order); x0 = e.clientX;
        }
      }
    });
    function end() { if (mode && moved) save(table); if (th0) th0.classList.remove('col-moving'); document.body.classList.remove('col-resizing'); mode = null; th0 = null; }
    h.addEventListener('pointerup', end); h.addEventListener('pointercancel', end);
    // dwuklik na krawedzi: ta kolumna wraca do szerokosci domyslnej (gdy zadna nie ma wlasnej, caly uklad domyslny)
    h.addEventListener('dblclick', function (e) {
      // przy przechwyceniu wskaznika celem jest wiersz naglowka, wiec sprawdzamy, co jest pod kursorem
      var el = document.elementFromPoint(e.clientX, e.clientY);
      if (!el || !el.classList.contains('col-grip')) return;
      var th = el.closest('th'), w = state(table).widths; delete w[th.dataset.ci];
      if (!Object.keys(w).length) { reset(table); return; }
      var keep = {}; Object.keys(w).forEach(function (k) { keep[k] = w[k]; });
      applyWidths(table, {});  // pomiar szerokosci automatycznej
      var auto = Math.round(th.getBoundingClientRect().width);
      keep[th.dataset.ci] = auto; applyWidths(table, keep); delete th.dataset.w;
      var flex = flexCi(table);
      cells(h).forEach(function (c) { if (!c.dataset.w && c.dataset.ci !== flex) c.dataset.w = Math.round(c.getBoundingClientRect().width); });
      save(table);
    });
  }
  function apply(root) {
    Array.prototype.forEach.call((root || document).querySelectorAll('.card.tbl > table'), function (table) {
      if (!headRow(table)) return;
      tag(table);
      var k = keyOf(table), done = function (st) {
        if (st) { applyOrder(table, st.order); applyWidths(table, st.widths); }
        wire(table);
      };
      if (k in cache) done(cache[k]);
      else fetch('/ustawienia/kolumny?t=' + encodeURIComponent(k), { credentials: 'same-origin' })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (st) { cache[k] = st && st.order ? st : null; done(cache[k]); })
        .catch(function () { done(null); });
    });
  }
  window.sygnavoTables = { apply: apply };
  // Zmiana szerokosci okna: kolumny chowane na waskim ekranie (hide-md) wracaja z wlasna szerokoscia.
  var rt = null;
  function reapply() {
    Array.prototype.forEach.call(document.querySelectorAll('.card.tbl > table'), function (t) {
      var st = cache[keyOf(t)]; if (st && headRow(t)) applyWidths(t, st.widths);
    });
  }
  window.addEventListener('resize', function () { clearTimeout(rt); rt = setTimeout(reapply, 200); });
  // czcionka laduje sie po pierwszym pomiarze: mierzymy jeszcze raz, zeby kwoty nie byly uciete
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(reapply);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { apply(); });
  else apply();
})();
