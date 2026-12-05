/* Recepcja: przesuwanie wizyt przeciagnieciem (wlasciciel 5.12.2026: „klient musi miec mozliwosc przesuwania sobie”).
   Mysz: chwyc wizyte i przeciagnij. Telefon: przytrzymaj palec ~0,35 s, potem przeciagnij (zwykle przesuniecie palcem
   dalej przewija kalendarz). Widok dnia: inna godzina i/lub osoba (kolumna). Widok tygodnia: inny dzien i/lub godzina.
   Serwer sprawdza kolizje; po zapisie kalendarz odswieza sie w miejscu i przez 8 s jest „Cofnij”.
   Klikniecie bez przeciagania dziala jak dawniej (otwiera wizyte). */
(function () {
  if (!document.querySelector('[data-move-grid]')) return;
  var st = null, suppress = false, toast = null, timer = null;
  var pad = function (n) { return String(n).padStart(2, '0'); };
  var fmt = function (m) { return pad(Math.floor(m / 60)) + ':' + pad(m % 60); };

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

  // Kalendarz odswiezany w miejscu (bez przeladowania strony, przewiniecie zostaje).
  function refresh() {
    return fetch(location.href, {credentials: 'same-origin'}).then(function (r) { return r.text(); }).then(function (h) {
      var doc = new DOMParser().parseFromString(h, 'text/html');
      ['.appt-wrap', '.appt-sum'].forEach(function (sel) {
        var a = document.querySelector(sel), b = doc.querySelector(sel);
        if (a && b) a.innerHTML = b.innerHTML;
      });
    }).catch(function () { location.reload(); });
  }

  function send(id, data) {
    var fd = new FormData();
    Object.keys(data).forEach(function (k) { if (data[k] !== undefined) fd.append(k, data[k]); });
    return fetch('/wizyty/' + id + '/przesun', {method: 'POST', body: fd, credentials: 'same-origin',
      headers: {'Accept': 'application/json'}})
      .then(function (r) { return r.json().catch(function () { return {error: 'Nie udało się przesunąć wizyty.'}; }); });
  }

  function move(id, data) {
    return send(id, data).then(function (d) {
      if (!d.ok) { showToast(d.error || 'Nie udało się przesunąć wizyty.', null, true); return refresh(); }
      return refresh().then(function () {
        showToast(d.message + (d.warn ? ' Uwaga: ' + d.warn : ''), function () {
          send(id, d.undo).then(function (u) {
            refresh();
            showToast(u.ok ? 'Cofnięto: wizyta wróciła na ' + d.undo.time + '.' : (u.error || 'Nie udało się cofnąć.'), null, !u.ok);
          });
        });
      });
    }).catch(function () { showToast('Brak połączenia. Wizyta nie została przesunięta.', null, true); refresh(); });
  }

  function cols(grid) { return Array.prototype.slice.call(grid.querySelectorAll('.appt-col[data-day]')); }

  function place(x, y) {
    var g = st.grid, list = cols(g), col = null, best = 1e9;
    list.forEach(function (c) {
      var r = c.getBoundingClientRect(), dx = x < r.left ? r.left - x : x > r.right ? x - r.right : 0;
      if (dx < best) { best = dx; col = c; }
    });
    if (!col) return;
    var rc = col.getBoundingClientRect(), slots = Math.floor(col.offsetHeight / st.px);
    var n = Math.max(0, Math.min(slots - 1, Math.round((y - rc.top - st.offY) / st.px)));
    if (st.ghost.parentNode !== col) col.appendChild(st.ghost);
    st.ghost.style.top = (n * st.px) + 'px';
    st.col = col; st.min = st.start + n * st.slotMin;
    st.label.textContent = fmt(st.min) + '–' + fmt(st.min + st.len) + ' · ' + (col.dataset.label || '');
    // przewijanie przy krawedziach okna i siatki
    var wrap = g.closest('.appt-wrap');
    if (y < 50) window.scrollBy(0, -12); else if (y > window.innerHeight - 50) window.scrollBy(0, 12);
    if (wrap) {
      var rw = wrap.getBoundingClientRect();
      if (x < rw.left + 40) wrap.scrollLeft -= 12; else if (x > rw.right - 40) wrap.scrollLeft += 12;
    }
  }

  function begin() {
    var box = st.box, g = st.grid;
    st.active = true;
    st.px = +g.dataset.slotPx; st.slotMin = +g.dataset.slotMin;
    var hm = (g.dataset.start || '08:00').split(':'); st.start = (+hm[0]) * 60 + (+hm[1]);
    st.len = +box.dataset.min || 30;
    var ghost = box.cloneNode(true);
    ghost.removeAttribute('href'); ghost.removeAttribute('data-move');
    ghost.className += ' appt-ghost';
    ghost.style.left = '3px'; ghost.style.right = '3px'; ghost.style.width = 'auto';
    st.label = document.createElement('span'); st.label.className = 'appt-ghost-time';
    ghost.insertBefore(st.label, ghost.firstChild);
    st.ghost = ghost;
    box.classList.add('appt-dragging');
    document.documentElement.classList.add('appt-moving');
    if (navigator.vibrate) { try { navigator.vibrate(15); } catch (e) { /* bez wibracji */ } }
    place(st.x, st.y);
  }

  function stop() {
    if (!st) return;
    clearTimeout(st.timer);
    if (st.ghost) st.ghost.remove();
    st.box.classList.remove('appt-dragging');
    document.documentElement.classList.remove('appt-moving');
    st = null;
  }

  document.addEventListener('pointerdown', function (e) {
    var box = e.target.closest && e.target.closest('.appt-box[data-move]');
    if (!box || (e.pointerType === 'mouse' && e.button !== 0)) return;
    var grid = box.closest('[data-move-grid]'), r = box.getBoundingClientRect();
    st = {box: box, grid: grid, x0: e.clientX, y0: e.clientY, x: e.clientX, y: e.clientY, offY: e.clientY - r.top,
          touch: e.pointerType !== 'mouse', active: false};
    if (st.touch) st.timer = setTimeout(function () { if (st && !st.active) begin(); }, 350);
  });
  document.addEventListener('pointermove', function (e) {
    if (!st) return;
    st.x = e.clientX; st.y = e.clientY;
    var far = Math.abs(e.clientX - st.x0) + Math.abs(e.clientY - st.y0) > 6;
    if (!st.active) {
      if (st.touch) { if (far) stop(); return; }  // palec ruszyl przed przytrzymaniem: to przewijanie
      if (far) begin(); else return;
    }
    e.preventDefault();
    place(e.clientX, e.clientY);
  });
  document.addEventListener('pointerup', function () {
    if (!st) return;
    if (!st.active) { stop(); return; }
    suppress = true; setTimeout(function () { suppress = false; }, 400);
    var s = st, col = s.col, id = s.box.dataset.move;
    var data = {day: col.dataset.day, time: fmt(s.min)};
    if (col.dataset.staff !== undefined) data.staff = col.dataset.staff;
    var box = s.box, oldCol = box.closest('.appt-col');
    var same = col === oldCol && box.querySelector('b') && box.querySelector('b').textContent.trim() === data.time;
    if (same) { stop(); return; }
    // wizyta od razu w nowym miejscu (serwer potwierdza albo odrzuca, potem odswiezenie)
    s.ghost.classList.add('appt-ghost-wait');
    box.style.visibility = 'hidden';
    s.ghost = null; stop();
    move(id, data);
  });
  document.addEventListener('pointercancel', stop);
  // Po przeciagnieciu nie otwieramy wizyty; dlugie przytrzymanie nie pokazuje menu linku.
  document.addEventListener('click', function (e) { if (suppress) { e.preventDefault(); e.stopPropagation(); suppress = false; } }, true);
  document.addEventListener('contextmenu', function (e) { if (st || (e.target.closest && e.target.closest('.appt-box[data-move]'))) e.preventDefault(); });
  document.addEventListener('dragstart', function (e) { if (e.target.closest && e.target.closest('.appt-box[data-move]')) e.preventDefault(); });
  document.addEventListener('touchmove', function (e) { if (st && st.active) e.preventDefault(); }, {passive: false});
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && st) stop(); });
})();
