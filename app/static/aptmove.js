/* Apartamenty: przesuwanie rezerwacji przeciagnieciem paska w kalendarzu (jak w Recepcji).
   Mysz: chwyc pasek i przeciagnij na inny dzien i/lub apartament. Telefon: przytrzymaj palec ~0,35 s, potem przeciagnij.
   Liczba nocy i cena zostaja. Serwer sprawdza kolizje; po zapisie kalendarz odswieza sie w miejscu i przez 8 s jest
   „Cofnij”. Klikniecie bez przeciagania otwiera rezerwacje jak dawniej. */
(function () {
  var grid = document.querySelector('[data-apt-grid]');
  if (!grid) return;
  var st = null, suppress = false, toast = null, timer = null;
  var DAY = 86400000;
  var iso = function (t) { return new Date(t).toISOString().slice(0, 10); };
  var parse = function (s) { return Date.parse(s + 'T00:00:00Z'); };
  var dm = function (s) { return s.slice(8, 10) + '.' + s.slice(5, 7); };

  function hideToast() { if (toast) { toast.remove(); toast = null; } clearTimeout(timer); }
  function showToast(text, undo, isErr) {
    hideToast();
    toast = document.createElement('div');
    toast.className = 'ksef-toast appt-move-toast' + (isErr ? ' err' : '');
    toast.setAttribute('role', isErr ? 'alert' : 'status');
    var t = document.createElement('span'); t.textContent = text; toast.appendChild(t);
    if (undo) {
      var b = document.createElement('button'); b.type = 'button'; b.textContent = 'Cofnij';
      b.addEventListener('click', function () { hideToast(); undo(); });
      toast.appendChild(b);
    }
    document.body.appendChild(toast);
    timer = setTimeout(hideToast, isErr ? 7000 : 8000);
  }

  // Odswiezenie siatki w miejscu (przewiniecie zostaje).
  function refresh() {
    return fetch(location.href, {credentials: 'same-origin'}).then(function (r) { return r.text(); }).then(function (h) {
      var doc = new DOMParser().parseFromString(h, 'text/html');
      ['.apt-wrap', '.apt-today'].forEach(function (sel) {
        var a = document.querySelector(sel), b = doc.querySelector(sel);
        if (a && b) a.innerHTML = b.innerHTML;
      });
      grid = document.querySelector('[data-apt-grid]');
    }).catch(function () { location.reload(); });
  }

  function send(id, data) {
    var fd = new FormData();
    Object.keys(data).forEach(function (k) { fd.append(k, data[k]); });
    return fetch('/apartamenty/rezerwacje/' + id + '/przesun', {method: 'POST', body: fd, credentials: 'same-origin',
      headers: {'Accept': 'application/json'}})
      .then(function (r) { return r.json().catch(function () { return {error: 'Nie udało się przesunąć rezerwacji.'}; }); });
  }

  function move(id, data) {
    return send(id, data).then(function (d) {
      if (!d.ok) { showToast(d.error || 'Nie udało się przesunąć rezerwacji.', null, true); return refresh(); }
      return refresh().then(function () {
        showToast(d.message, function () {
          send(id, d.undo).then(function (u) {
            refresh();
            showToast(u.ok ? 'Cofnięto: rezerwacja wróciła na ' + dm(d.undo.day) + '.' : (u.error || 'Nie udało się cofnąć.'), null, !u.ok);
          });
        });
      });
    }).catch(function () { showToast('Brak połączenia. Rezerwacja nie została przesunięta.', null, true); refresh(); });
  }

  // Komorka dnia pod palcem/kursorem (paski leza nad komorkami).
  function cellAt(x, y) {
    var els = document.elementsFromPoint(x, y);
    for (var i = 0; i < els.length; i++) if (els[i].classList && els[i].classList.contains('apt-cell')) return els[i];
    return null;
  }

  function place(x, y) {
    var c = cellAt(x, y);
    var wrap = grid.closest('.apt-wrap');
    if (y < 50) window.scrollBy(0, -12); else if (y > window.innerHeight - 50) window.scrollBy(0, 12);
    if (wrap) {
      var rw = wrap.getBoundingClientRect();
      if (x < rw.left + 50) wrap.scrollLeft -= 14; else if (x > rw.right - 50) wrap.scrollLeft += 14;
    }
    if (!c) return;
    var from = parse(c.dataset.day) - st.grabOff * DAY;
    var start = parse(grid.dataset.start), days = +grid.dataset.days;
    var s = Math.round((from - start) / DAY), e = s + st.nights;
    var c1 = s >= 0 ? 3 + 2 * s : 2, c2 = e < days ? 3 + 2 * e : 2 + 2 * days;
    if (c2 <= c1) return;  // poza widocznym okresem
    st.ghost.style.gridRow = c.style.gridRow;
    st.ghost.style.gridColumn = c1 + ' / ' + c2;
    st.day = iso(from); st.apt = c.dataset.apt;
    var to = iso(from + st.nights * DAY);
    st.label.textContent = dm(st.day) + '–' + dm(to);
  }

  function begin() {
    var bar = st.bar;
    st.active = true;
    var ghost = bar.cloneNode(true);
    ghost.removeAttribute('href'); ghost.removeAttribute('data-move');
    ghost.classList.add('apt-ghost');
    st.label = document.createElement('span'); st.label.className = 'apt-ghost-time';
    ghost.insertBefore(st.label, ghost.firstChild);
    grid.appendChild(ghost);
    st.ghost = ghost;
    bar.classList.add('apt-dragging');
    document.documentElement.classList.add('appt-moving');
    if (navigator.vibrate) { try { navigator.vibrate(15); } catch (e) { /* bez wibracji */ } }
    place(st.x, st.y);
  }

  function stop() {
    if (!st) return;
    clearTimeout(st.timer);
    if (st.ghost) st.ghost.remove();
    st.bar.classList.remove('apt-dragging');
    document.documentElement.classList.remove('appt-moving');
    st = null;
  }

  document.addEventListener('pointerdown', function (e) {
    var bar = e.target.closest && e.target.closest('.apt-bar[data-move]');
    if (!bar || (e.pointerType === 'mouse' && e.button !== 0)) return;
    var c = cellAt(e.clientX, e.clientY);
    if (!c) return;
    // ktory dzien pobytu zlapano (zeby pasek nie „skakal” pod kursorem)
    var off = Math.round((parse(c.dataset.day) - parse(bar.dataset.from)) / DAY);
    st = {bar: bar, x0: e.clientX, y0: e.clientY, x: e.clientX, y: e.clientY, nights: +bar.dataset.nights || 1,
          grabOff: Math.max(0, off), touch: e.pointerType !== 'mouse', active: false};
    if (st.touch) st.timer = setTimeout(function () { if (st && !st.active) begin(); }, 350);
  });
  document.addEventListener('pointermove', function (e) {
    if (!st) return;
    st.x = e.clientX; st.y = e.clientY;
    var far = Math.abs(e.clientX - st.x0) + Math.abs(e.clientY - st.y0) > 6;
    if (!st.active) {
      if (st.touch) { if (far) stop(); return; }  // palec ruszyl przed przytrzymaniem: przewijanie
      if (far) begin(); else return;
    }
    e.preventDefault();
    place(e.clientX, e.clientY);
  });
  document.addEventListener('pointerup', function () {
    if (!st) return;
    if (!st.active) { stop(); return; }
    suppress = true; setTimeout(function () { suppress = false; }, 400);
    var s = st, id = s.bar.dataset.move;
    if (!s.day || (s.day === s.bar.dataset.from && s.apt === s.bar.dataset.apt)) { stop(); return; }
    s.ghost.classList.add('apt-ghost-wait');
    s.bar.style.visibility = 'hidden';
    var data = {day: s.day, apartment: s.apt};
    s.ghost = null; stop();
    move(id, data);
  });
  document.addEventListener('pointercancel', stop);
  document.addEventListener('click', function (e) { if (suppress) { e.preventDefault(); e.stopPropagation(); suppress = false; } }, true);
  document.addEventListener('contextmenu', function (e) { if (st && st.touch) e.preventDefault(); });
  // link przeglądarka chce przeciagac jak plik: blokujemy, przesuwamy sami
  document.addEventListener('dragstart', function (e) { if (e.target.closest && e.target.closest('.apt-bar[data-move]')) e.preventDefault(); });
})();
