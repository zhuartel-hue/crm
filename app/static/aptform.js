/* Apartamenty: formularz rezerwacji (wycena na zywo, szybkie dodanie goscia) i karta sprzatania
   (lista kontrolna zapisuje sie od razu po odhaczeniu, liczba wybranych zdjec). */
(function () {
  var $ = function (id) { return document.getElementById(id); };
  var esc = function (s) { var d = document.createElement('div'); d.textContent = s == null ? '' : String(s); return d.innerHTML; };
  var money = function (s) {
    var n = Number(s); if (!isFinite(n)) return s;
    return n.toFixed(2).replace('.', ',').replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
  };
  var nightsWord = function (n) {
    return n + ' ' + (n === 1 ? 'noc' : (n % 10 >= 2 && n % 10 <= 4 && !(n % 100 >= 12 && n % 100 <= 14)) ? 'noce' : 'nocy');
  };

  // ---------------------------------------------------------------- wycena
  var box = $('ar-quote');
  if (box) {
    var apt = $('ar-apt'), from = $('ar-from'), to = $('ar-to'), g = $('ar-g'), price = $('ar-price');
    var body = $('ar-quote-body'), nights = $('ar-nights'), seq = 0;
    var update = function () {
      // Wyjazd domyslnie dzien po przyjezdzie (i nigdy przed nim).
      if (from.value && (!to.value || to.value <= from.value)) {
        var d = new Date(from.value + 'T00:00:00Z'); d.setUTCDate(d.getUTCDate() + 1);
        to.value = d.toISOString().slice(0, 10);
      }
      to.min = from.value || '';
      if (!apt.value || !from.value || !to.value) return;
      var my = ++seq;
      var u = box.dataset.url + '?apartament=' + encodeURIComponent(apt.value) + '&od=' + from.value + '&do=' + to.value +
              '&osoby=' + encodeURIComponent(g.value || '');
      fetch(u, {credentials: 'same-origin'}).then(function (r) { return r.json(); }).then(function (q) {
        if (my !== seq) return;
        if (!q.ok) { body.innerHTML = '<span class="muted">Sprawdź daty: wyjazd musi być po przyjeździe.</span>'; nights.textContent = ''; return; }
        nights.textContent = nightsWord(q.nights);
        var h = '';
        q.lines.forEach(function (l) { h += '<div class="row apt-ql"><span>' + esc(l[0]) + '</span><span class="spacer"></span><span>' + money(l[1]) + ' zł</span></div>'; });
        h += '<div class="row apt-ql apt-qt"><b>Razem</b><span class="spacer"></span><b>' + (q.total ? money(q.total) + ' zł' : '—') + '</b></div>';
        if (q.local_fee) h += '<div class="muted apt-help">Opłata miejscowa do pobrania od gościa: ' + money(q.local_fee) + ' zł (poza fakturą).</div>';
        q.warnings.forEach(function (w) { h += '<div class="flash warn" style="margin:6px 0 0">' + esc(w) + '</div>'; });
        body.innerHTML = h;
        if (price) price.placeholder = q.total ? money(q.total) : 'wpisz kwotę';
      }).catch(function () { /* wycena wroci przy nastepnej zmianie */ });
    };
    [apt, from, to, g].forEach(function (el) { el.addEventListener('change', update); });
    g.addEventListener('input', update);
    if (apt.value && from.value && to.value) update();
  }

  // ---------------------------------------------------------------- nowy gosc
  var pick = $('ar-guest');
  if (pick && $('ar-newg')) {
    var nb = $('ar-newg-btn'), nbox = $('ar-newg'), nname = $('ar-newg-name'), nphone = $('ar-newg-phone'),
        nmail = $('ar-newg-email'), nmsg = $('ar-newg-msg'), typed = '';
    var openNew = function () {
      nbox.hidden = false;
      if (typed && !nname.value && !nphone.value && !nmail.value) {
        if (/^[+\d][\d\s-]{5,}$/.test(typed)) nphone.value = typed;
        else if (typed.indexOf('@') > 0) nmail.value = typed; else nname.value = typed;
      }
      (nname.value ? nphone : nname).focus();
    };
    pick.addEventListener('picker:empty', function (e) {
      typed = ((e.detail && e.detail.q) || '').trim(); nname.value = ''; nphone.value = ''; nmail.value = '';
      openNew();
    });
    nb.addEventListener('click', function () { if (nbox.hidden) openNew(); else nbox.hidden = true; });
    var add = function () {
      nmsg.textContent = ''; nmsg.classList.remove('err');
      if (!nname.value.trim()) { nmsg.textContent = 'Wpisz imię i nazwisko.'; nmsg.classList.add('err'); nname.focus(); return; }
      var fd = new FormData(); fd.append('name', nname.value); fd.append('phone', nphone.value); fd.append('email', nmail.value);
      fetch('/apartamenty/gosc-nowy', {method: 'POST', body: fd, credentials: 'same-origin'})
        .then(function (r) { return r.json(); }).then(function (d) {
          if (!d.id) { nmsg.textContent = d.error || 'Nie udało się dodać.'; nmsg.classList.add('err'); return; }
          var o = pick.querySelector('option[value="' + d.id + '"]');
          if (!o) { o = document.createElement('option'); o.value = d.id; o.textContent = d.name; o.dataset.search = nphone.value + ' ' + nmail.value; pick.appendChild(o); }
          pick.value = String(d.id); pick.dispatchEvent(new Event('change', {bubbles: true}));
          nname.value = ''; nphone.value = ''; nmail.value = ''; typed = '';
          if (d.existing) nmsg.textContent = 'Ten telefon albo e-mail ma już: ' + d.name + '. Wybrano tę osobę.';
          else nbox.hidden = true;
        }).catch(function () { nmsg.textContent = 'Nie udało się dodać. Spróbuj jeszcze raz.'; nmsg.classList.add('err'); });
    };
    $('ar-newg-save').addEventListener('click', add);
    [nname, nphone, nmail].forEach(function (i) { i.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); add(); } }); });
  }

  // ---------------------------------------------------------------- lista kontrolna sprzatania
  var list = $('ct-list');
  if (list) {
    var count = $('ct-count'), state = $('ct-state');
    list.addEventListener('change', function (e) {
      if (!e.target.matches('input[type=checkbox]')) return;
      var fd = new FormData(list);
      fetch(list.dataset.url, {method: 'POST', body: fd, credentials: 'same-origin', headers: {'x-apt-inline': '1'}})
        .then(function (r) { if (!r.ok) throw new Error(); return r.json(); }).then(function (d) {
          count.textContent = d.done + '/' + d.all;
          if (state && d.label) state.textContent = d.label;
          if (d.status === 'in_progress') {  // pierwsze odhaczenie zaczyna sprzatanie: „Zaczynam” juz niepotrzebne
            var start = document.querySelector('.apt-actions input[name=status][value=in_progress]');
            if (start && !document.querySelector('.apt-actions input[name=status][value=todo]')) start.form.remove();
          }
        }).catch(function () {
          e.target.checked = !e.target.checked;
          count.textContent = 'nie zapisano, spróbuj jeszcze raz';
        });
    });
  }
  var ph = $('ct-photos');
  if (ph) ph.addEventListener('change', function () {
    var n = ph.files.length;
    $('ct-photos-n').textContent = n ? (n === 1 ? '1 zdjęcie wybrane' : n + (n % 10 >= 2 && n % 10 <= 4 && !(n % 100 >= 12 && n % 100 <= 14) ? ' zdjęcia wybrane' : ' zdjęć wybranych')) + ', zapisz zgłoszenie' : '';
  });
})();
