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
  // Szerokosci zapisane w px traktujemy jako PROPORCJE kolumn: tabela zawsze ma 100% szerokosci okna
  // (procenty + table-layout auto), wiec lista dopasowuje sie do przegladarki takze po poszerzaniu kolumn.
  function visible(c) { return c.getBoundingClientRect().width > 0; }
  function applyWidths(table, widths) {
    widths = widths || {};
    var h = headRow(table), sum = 0;
    table.style.tableLayout = ''; table.style.width = ''; table.classList.remove('cols-fixed');
    Array.prototype.forEach.call(h.cells, function (c) {
      c.dataset.w = widths[c.dataset.ci] || '';
      if (c.dataset.w && visible(c)) sum += +c.dataset.w;
    });
    Array.prototype.forEach.call(h.cells, function (c) {
      c.style.width = c.dataset.w && sum && visible(c) ? (c.dataset.w / sum * 100).toFixed(2) + '%' : '';
    });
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
      var g = document.createElement('span'); g.className = 'col-grip'; g.title = 'Przeciągnij, aby zmienić szerokość (dwuklik: układ domyślny)';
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
        // pozostale widoczne kolumny zachowuja obecne szerokosci jako proporcje; przeciagana kolumna rosnie
        // albo maleje, a reszta dzieli miedzy siebie pozostale miejsce (tabela nadal ma 100% okna)
        if (!moved) {
          rest = 0;
          Array.prototype.forEach.call(h.cells, function (c) {
            if (visible(c) && c !== th0) { c.dataset.w = Math.round(c.getBoundingClientRect().width); rest += +c.dataset.w; }
          });
        }
        // udzial kolumny tak dobrany, zeby jej krawedz szla za kursorem: t / (w0 + rest) = a / (a + rest)
        var total = w0 + rest, t = Math.min(Math.max(40, w0 + dx), total * 0.85);
        th0.dataset.w = Math.max(40, Math.round(t * rest / (total - t)));
        applyWidths(table, state(table).widths); moved = true;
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
    function end() { if (mode && moved) save(table); if (th0) th0.classList.remove('col-moving'); mode = null; th0 = null; }
    h.addEventListener('pointerup', end); h.addEventListener('pointercancel', end);
    h.addEventListener('dblclick', function (e) { if (e.target.classList.contains('col-grip')) reset(table); });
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
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { apply(); });
  else apply();
})();
