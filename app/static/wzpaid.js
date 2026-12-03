/* Kolumna "Zaplacone" na listach WZ (Magazyn i karta kontrahenta): klikniecie zapisuje w tle, wiersz zostaje na miejscu,
   pasek z "Cofnij" przez 6 s. Serwer dostaje stan docelowy (set=tak/nie/auto), wiec "Cofnij" przywraca dokladnie poprzedni
   stan (takze "automatycznie z faktury"). Bez JS formularz dziala zwyklym POST-em z powrotem na te sama strone. */
(function () {
  var toast = null, timer = null;
  function hide() { if (toast) { toast.remove(); toast = null; } clearTimeout(timer); }
  function paint(f, d) {
    var cb = f.querySelector('input.wz-paid');
    cb.checked = !!d.checked; cb.title = d.hint || '';
    f.dataset.mark = d.mark;
    f.querySelector('input[name=set]').value = d.checked ? 'nie' : 'tak';
  }
  function send(f, want) {
    var cb = f.querySelector('input.wz-paid'), body = new FormData();
    body.append('set', want); cb.setAttribute('aria-busy', 'true'); cb.disabled = true;
    return fetch(f.action, {method: 'POST', body: body, headers: {'Accept': 'application/json'}, credentials: 'same-origin'})
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (d) { paint(f, d); var tr = f.closest('tr'); if (tr) { tr.classList.add('wz-paid-flash'); setTimeout(function () { tr.classList.remove('wz-paid-flash'); }, 900); } return d; })
      .finally(function () { cb.removeAttribute('aria-busy'); cb.disabled = false; });
  }
  function show(f, d, prev) {
    hide();
    toast = document.createElement('div'); toast.className = 'ksef-toast wz-paid-toast'; toast.setAttribute('role', 'status');
    var t = document.createElement('span');
    t.textContent = (f.dataset.number || 'WZ') + (d.checked ? ': zaznaczono „Zapłacone”.' : ': odznaczono „Zapłacone”.');
    var u = document.createElement('button'); u.type = 'button'; u.textContent = 'Cofnij';
    u.addEventListener('click', function () { hide(); send(f, prev).catch(function () { location.reload(); }); });
    toast.appendChild(t); toast.appendChild(u); document.body.appendChild(toast);
    timer = setTimeout(hide, 6000);
  }
  document.addEventListener('submit', function (e) {
    var f = e.target;
    if (!f.classList || !f.classList.contains('wz-paid-f')) return;
    e.preventDefault();
    var cb = f.querySelector('input.wz-paid');
    if (cb.getAttribute('aria-busy')) return;
    var prev = f.dataset.mark || 'auto';
    send(f, cb.checked ? 'tak' : 'nie').then(function (d) { show(f, d, prev); })
      .catch(function () { HTMLFormElement.prototype.submit.call(f); });
  });
})();
