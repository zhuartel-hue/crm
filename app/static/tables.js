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
  // Szerokosci jak w arkuszu: zapisane w px, zmienia sie tylko przeciagana kolumna, a zapisana szerokosc zawsze
  // wygrywa (nigdy wezsza niz tresc, zeby nie ucinac kwot). Tabela ZAWSZE wypelnia okno (width 100%): reszte miejsca
  // bierze kolumna z nazwa (td.cut, np. Nabywca), ktora moze miec tez wlasna szerokosc (wtedy to jej minimum).
  // Za malo miejsca: nazwa zweza sie do FLEX_FLOOR, a dalej karta przewija sie w bok.
  // STARE zapisy (bez "v": 2, z czasow gdy program sam zamrazal wszystkie kolumny) sa tylko wskazowka: nigdy nie
  // wypychaja tabeli poza karte; kolumny zwezaja sie wtedy najwyzej do szerokosci tresci (table.dataset.soft).
  function visible(c) { return c.getBoundingClientRect().width > 0; }
  function cells(h) { return Array.prototype.filter.call(h.cells, visible); }
  function flexCi(table) {
    var c = table.querySelector('td.cut[data-ci]');
    return c ? c.dataset.ci : null;
  }
  var FLEX_FLOOR = 72, FLEX_SOFT = 140;
  function setFixed(table) {
    var h = headRow(table), flex = flexCi(table), card = table.parentElement, cs = getComputedStyle(card);
    var avail = Math.floor(card.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight));
    var fth = null, sum = 0, minSum = 0, cols = [];
    cells(h).forEach(function (c) {
      if (flex !== null && c.dataset.ci === flex) { fth = c; return; }
      var m = +c.dataset.min || 0, w = Math.max(+c.dataset.w || +c.dataset.snap || 0, m);
      cols.push({ c: c, w: w, m: m }); sum += w; minSum += m;
    });
    if (table.dataset.soft === '1') {  // stary zapis: dopasuj do karty, kolumny najwyzej do szerokosci tresci
      var room = avail - (fth ? FLEX_SOFT : 0);
      if (sum > room && sum > minSum) {
        var k = Math.min(1, (sum - Math.max(room, minSum)) / (sum - minSum));
        sum = 0;
        cols.forEach(function (x) { x.w = Math.round(x.w - (x.w - x.m) * k); sum += x.w; });
      }
      // tabela z tekstem w kilku wierszach (bez one-line): tresc sie zawija, wiec reszte nadmiaru oddaja najszersze
      // kolumny (sciete do wspolnego poziomu); waskie (statusy, ikony) zostaja bez zmian
      if (sum > room && !table.classList.contains('one-line')) {
        var ws = cols.map(function (x) { return x.w; }).sort(function (a, b) { return b - a; });
        var over = sum - room, lvl = ws[0];
        for (var i = 0; i < ws.length; i++) {
          var next = i + 1 < ws.length ? ws[i + 1] : 40, cut = (lvl - next) * (i + 1);
          if (cut >= over) { lvl -= over / (i + 1); break; }
          over -= cut; lvl = next;
        }
        lvl = Math.max(40, Math.floor(lvl)); sum = 0;
        cols.forEach(function (x) { x.w = Math.min(x.w, lvl); sum += x.w; });
      }
    }
    cols.forEach(function (x) { x.c.style.width = x.w + 'px'; });
    var fw = 0;
    if (fth) {
      fw = Math.max(FLEX_FLOOR, +fth.dataset.w || 0, avail - sum);
      fth.style.width = fw + 'px';
    }
    table.style.tableLayout = 'fixed'; table.style.width = '100%';
    table.style.minWidth = (sum + fw) + 'px'; table.classList.add('cols-fixed');
  }
  function applyWidths(table, widths, flexW, soft) {
    widths = widths || {};
    table.dataset.soft = soft ? '1' : '';
    var h = headRow(table), flex = flexCi(table);
    table.style.tableLayout = ''; table.style.width = ''; table.style.minWidth = ''; table.classList.remove('cols-fixed');
    Array.prototype.forEach.call(h.cells, function (c) { c.style.width = ''; c.dataset.w = ''; c.dataset.snap = ''; });
    if (!Object.keys(widths).length && !flexW) return;
    // pomiar w ukladzie automatycznym = najmniejsza szerokosc, przy ktorej kwota, data czy status sie mieszcza;
    // wezej nie zmniejszamy (uciete kwoty "1 000,…" sa mylace), wezsza robi sie tylko kolumna z nazwa
    table.style.width = 'auto';  // szerokosc tresci (bez rozkladania wolnego miejsca na kolumny)
    cells(h).forEach(function (c) {
      if (c.dataset.ci === flex) { c.dataset.w = flexW && String(flexW.ci) === flex ? flexW.w : ''; return; }
      var auto = Math.ceil(c.getBoundingClientRect().width) + 1;  // w gore: ulamek piksela tez ucina kwote
      c.dataset.min = auto;
      // tylko kolumny z wlasna szerokoscia; reszta bierze szerokosc tresci (setFixed) i NIE trafia do zapisu,
      // inaczej dwuklik (reset kolumny) zapisywal zmierzone szerokosci wszystkich kolumn i tabela wychodzila za karte
      c.dataset.w = widths[c.dataset.ci] ? Math.max(+widths[c.dataset.ci], auto) : '';
    });
    setFixed(table);
  }
  function state(table) {
    var h = headRow(table), widths = {}, flex = flexCi(table), flexW = null;
    Array.prototype.forEach.call(h.cells, function (c) {
      if (!c.dataset.w) return;
      if (c.dataset.ci === flex) flexW = { ci: +flex, w: Math.round(+c.dataset.w) };
      else widths[c.dataset.ci] = Math.round(+c.dataset.w);
    });
    return { v: 2, order: Array.prototype.map.call(h.cells, function (c) { return +c.dataset.ci; }), widths: widths, flex: flexW };
  }
  var timers = {};
  function save(table) {
    var k = keyOf(table), st = state(table); cache[k] = st;
    clearTimeout(timers[k]);
    timers[k] = setTimeout(function () {
      fetch('/ustawienia/kolumny', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ t: k, v: 2, order: st.order, widths: st.widths, flex: st.flex }) });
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
          var flex = flexCi(table), fixed = table.classList.contains('cols-fixed');
          if (!fixed) {  // najmniejsze szerokosci = tresc (bez rozkladania wolnego miejsca)
            table.style.width = 'auto';
            cells(h).forEach(function (c) { if (c.dataset.ci !== flex) c.dataset.min = Math.ceil(c.getBoundingClientRect().width) + 1; });
            table.style.width = '';
          }
          cells(h).forEach(function (c) {
            if (c.dataset.ci === flex) return;
            if (flex !== null) { c.dataset.w = Math.ceil(c.getBoundingClientRect().width); return; }
            // tabela BEZ kolumny z nazwa (np. Sprzet): pozostale kolumny trzymaja miejsce tylko na czas przeciagania
            // (data-snap) i NIE trafiaja do zapisu. Zamrozone szerokosci zostawaly po resecie dwuklikiem, a ze nikt
            // nie bierze nadmiaru, tabela wychodzila kilka px za karte. Z kolumna z nazwa nadmiar bierze ona.
            if (!c.dataset.w) c.dataset.snap = Math.floor(c.getBoundingClientRect().width);
          });
          table.dataset.soft = '';  // od teraz zapis uzytkownika (v2): szerokosci wygrywaja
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
      var th = el.closest('th'), st = state(table);
      // kolumna rozciagana: jej przeciagniecie zamrozilo szerokosci pozostalych, wiec dwuklik wraca do ukladu domyslnego
      if (st.flex && String(st.flex.ci) === th.dataset.ci) { reset(table); return; }
      delete st.widths[th.dataset.ci];
      if (!Object.keys(st.widths).length && !st.flex) { reset(table); return; }
      applyWidths(table, st.widths, st.flex, st.v !== 2);  // bez wlasnej szerokosci kolumna wraca do szerokosci tresci
      save(table);
    });
  }
  function apply(root) {
    Array.prototype.forEach.call((root || document).querySelectorAll('.card.tbl > table'), function (table) {
      if (!headRow(table)) return;
      tag(table);
      var k = keyOf(table), done = function (st) {
        // zapis z innym zestawem kolumn (np. doszla kolumna Opis): numery kolumn juz nie pasuja, wiec szerokosci
        // trafilyby w zle kolumny; uklad domyslny, az uzytkownik ustawi go od nowa
        if (st && (!st.order || st.order.length !== headRow(table).cells.length)) st = null;
        if (st) { applyOrder(table, st.order); applyWidths(table, st.widths, st.flex, st.v !== 2); }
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
      var st = cache[keyOf(t)]; if (st && headRow(t)) applyWidths(t, st.widths, st.flex, st.v !== 2);
    });
  }
  window.addEventListener('resize', function () { clearTimeout(rt); rt = setTimeout(reapply, 200); });
  // czcionka laduje sie po pierwszym pomiarze: mierzymy jeszcze raz, zeby kwoty nie byly uciete
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(reapply);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { apply(); });
  else apply();
})();
