// Pole daty w stylu Sygnavo: <input type="text" data-datepick> pokazuje po kliknieciu maly kalendarz
// (miesiac, strzalki, Dzis, Wyczysc), a date mozna tez wpisac reka: 1.11.2026, 1,11,2026 albo 2026-11-01.
// Wybor dnia wpisuje dd.mm.rrrr i wywoluje zdarzenie "change" (np. filtr listy wysyla formularz).
(function () {
  var MONTHS = ['styczeń', 'luty', 'marzec', 'kwiecień', 'maj', 'czerwiec', 'lipiec', 'sierpień', 'wrzesień',
    'październik', 'listopad', 'grudzień'];
  var DAYS = ['Pn', 'Wt', 'Śr', 'Cz', 'Pt', 'So', 'Nd'];
  var pop = null, cur = null, view = null;
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function fmt(d) { return pad(d.getDate()) + '.' + pad(d.getMonth() + 1) + '.' + d.getFullYear(); }
  function parse(v) {
    v = (v || '').trim();
    var m = v.match(/^(\d{1,2})[.,\-\/ ](\d{1,2})[.,\-\/ ](\d{4})$/), d;
    if (m) d = new Date(+m[3], +m[2] - 1, +m[1]);
    else if ((m = v.match(/^(\d{4})-(\d{2})-(\d{2})$/))) d = new Date(+m[1], +m[2] - 1, +m[3]);
    return d && !isNaN(d) ? d : null;
  }
  function close() { if (pop) { pop.remove(); pop = null; cur = null; } }
  function pick(d) {
    var input = cur; close();
    input.value = d ? fmt(d) : '';
    input.dispatchEvent(new Event('change', { bubbles: true }));
  }
  function render() {
    var sel = parse(cur.value), today = new Date(), y = view.getFullYear(), mo = view.getMonth();
    var first = (new Date(y, mo, 1).getDay() + 6) % 7, n = new Date(y, mo + 1, 0).getDate();
    var h = '<div class="dp-head"><button type="button" class="dp-nav" data-m="-1" aria-label="Poprzedni miesiąc">‹</button>'
      + '<b>' + MONTHS[mo] + ' ' + y + '</b><button type="button" class="dp-nav" data-m="1" aria-label="Następny miesiąc">›</button></div>'
      + '<div class="dp-grid">' + DAYS.map(function (d) { return '<span class="dp-dn">' + d + '</span>'; }).join('');
    for (var i = 0; i < first; i++) h += '<span></span>';
    for (var d = 1; d <= n; d++) {
      var cls = 'dp-d';
      if (sel && sel.getFullYear() === y && sel.getMonth() === mo && sel.getDate() === d) cls += ' on';
      if (today.getFullYear() === y && today.getMonth() === mo && today.getDate() === d) cls += ' today';
      h += '<button type="button" class="' + cls + '" data-d="' + d + '">' + d + '</button>';
    }
    h += '</div><div class="dp-foot"><button type="button" class="btn small" data-today="1">Dziś</button>'
      + '<button type="button" class="btn small" data-clear="1">Wyczyść</button></div>';
    pop.innerHTML = h;
  }
  function place() {
    var r = cur.getBoundingClientRect(), w = pop.offsetWidth;
    var left = Math.max(8, Math.min(r.left + window.scrollX, window.scrollX + document.documentElement.clientWidth - w - 8));
    pop.style.left = left + 'px'; pop.style.top = (r.bottom + window.scrollY + 4) + 'px';
  }
  function open(input) {
    if (cur === input && pop) return;
    close(); cur = input;
    view = parse(input.value) || new Date(); view = new Date(view.getFullYear(), view.getMonth(), 1);
    pop = document.createElement('div'); pop.className = 'dp-pop'; pop.setAttribute('role', 'dialog');
    pop.setAttribute('aria-label', 'Wybierz datę');
    pop.addEventListener('mousedown', function (e) { e.preventDefault(); });  // pole zostaje aktywne
    pop.addEventListener('click', function (e) {
      e.stopPropagation();  // render() podmienia przyciski, wiec klikniecie nie moze dojsc do 'klik poza kalendarzem'
      var t = e.target.closest('button'); if (!t) return;
      if (t.dataset.m) { view = new Date(view.getFullYear(), view.getMonth() + +t.dataset.m, 1); render(); }
      else if (t.dataset.d) pick(new Date(view.getFullYear(), view.getMonth(), +t.dataset.d));
      else if (t.dataset.today) pick(new Date());
      else if (t.dataset.clear) pick(null);
    });
    document.body.appendChild(pop); render(); place();
  }
  document.addEventListener('focusin', function (e) { if (e.target.matches && e.target.matches('input[data-datepick]')) open(e.target); });
  document.addEventListener('click', function (e) {
    if (e.target.matches && e.target.matches('input[data-datepick]')) { open(e.target); return; }
    if (pop && !pop.contains(e.target)) close();
  });
  document.addEventListener('keydown', function (e) {
    if (!pop) return;
    if (e.key === 'Escape') close();
    else if (e.key === 'Enter' && cur && e.target === cur) close();  // wpisana reka data: formularz wysle sie sam
  });
  document.addEventListener('focusout', function (e) { if (pop && e.target === cur) setTimeout(function () { if (document.activeElement !== cur) close(); }, 150); });
  // wpisywanie: kalendarz pokazuje wpisany miesiac
  document.addEventListener('input', function (e) {
    if (!pop || e.target !== cur) return;
    var d = parse(cur.value); if (d) { view = new Date(d.getFullYear(), d.getMonth(), 1); render(); }
  });
  window.addEventListener('resize', function () { if (pop) place(); });
  // telefon/tablet: sam kalendarz, bez klawiatury, ktora zaslanialaby dni
  function touch() {
    if (!(window.matchMedia && matchMedia('(pointer: coarse)').matches)) return;
    document.querySelectorAll('input[data-datepick]').forEach(function (i) { i.setAttribute('inputmode', 'none'); });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', touch); else touch();
})();

// Pole godziny w stylu Sygnavo: <input type="text" data-timepick> pokazuje siatke godzin co 30 min (6:00-22:00),
// a godzine mozna tez wpisac reka: 8, 830, 8.30, 8:30 -> 08:30. Wybor wywoluje zdarzenie "change".
(function () {
  var pop = null, cur = null;
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function norm(v) {
    v = (v || '').trim().replace(/[.,\- h]/g, ':');
    var m = v.match(/^(\d{1,2})(?::?(\d{2}))?$/) || v.match(/^(\d{1,2}):(\d{1,2})$/);
    if (!m) return null;
    var h = +m[1], mi = m[2] === undefined ? 0 : +m[2];
    return h < 24 && mi < 60 ? pad(h) + ':' + pad(mi) : null;
  }
  window.sygnavoTime = norm;  // wspolne: formularz normalizuje godzine tez przy wysylce (pole moze miec jeszcze fokus)
  function close() { if (pop) { pop.remove(); pop = null; cur = null; } }
  function pick(v) { var i = cur; close(); i.value = v; i.dispatchEvent(new Event('change', { bubbles: true })); }
  function open(input) {
    if (cur === input && pop) return;
    close(); cur = input;
    pop = document.createElement('div'); pop.className = 'dp-pop tp-pop'; pop.setAttribute('role', 'dialog');
    pop.setAttribute('aria-label', 'Wybierz godzinę');
    var sel = norm(input.value), h = '<div class="tp-grid">';
    for (var t = 6 * 60; t <= 22 * 60; t += 30) {
      var v = pad(Math.floor(t / 60)) + ':' + pad(t % 60);
      h += '<button type="button" class="dp-d' + (v === sel ? ' on' : '') + '" data-t="' + v + '">' + v + '</button>';
    }
    pop.innerHTML = h + '</div>';
    pop.addEventListener('mousedown', function (e) { e.preventDefault(); });
    pop.addEventListener('click', function (e) {
      e.stopPropagation();
      var b = e.target.closest('button[data-t]'); if (b) pick(b.dataset.t);
    });
    document.body.appendChild(pop);
    var r = input.getBoundingClientRect(), w = pop.offsetWidth;
    var left = Math.max(8, Math.min(r.left + window.scrollX, window.scrollX + document.documentElement.clientWidth - w - 8));
    var top = r.bottom + window.scrollY + 4;
    if (r.bottom + pop.offsetHeight + 8 > window.innerHeight) top = r.top + window.scrollY - pop.offsetHeight - 4;  // nad polem
    pop.style.left = left + 'px'; pop.style.top = Math.max(window.scrollY + 8, top) + 'px';
    var on = pop.querySelector('.on');  // przewin tylko liste godzin (scrollIntoView przesunalby cala strone)
    if (on) pop.scrollTop = on.offsetTop - pop.clientHeight / 2 + on.offsetHeight / 2;
  }
  document.addEventListener('focusin', function (e) { if (e.target.matches && e.target.matches('input[data-timepick]')) open(e.target); });
  document.addEventListener('click', function (e) {
    if (e.target.matches && e.target.matches('input[data-timepick]')) { open(e.target); return; }
    if (pop && !pop.contains(e.target) && !(cur && e.target.contains(cur))) close();  // BODY: nacisniecie w polu, puszczenie obok
  });
  document.addEventListener('keydown', function (e) { if (pop && (e.key === 'Escape' || (e.key === 'Enter' && e.target === cur))) close(); });
  document.addEventListener('focusout', function (e) {
    if (!e.target.matches || !e.target.matches('input[data-timepick]')) return;
    var i = e.target, v = norm(i.value);
    if (v && v !== i.value) { i.value = v; i.dispatchEvent(new Event('change', { bubbles: true })); }
    if (pop && i === cur) setTimeout(function () { if (document.activeElement !== i) close(); }, 150);
  });
})();
