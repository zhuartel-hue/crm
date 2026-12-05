/* Przycisk KSeF na karcie kontrahenta: jedno klikniecie przelacza (zapis od razu), pasek "Cofnij" przez 6 s.
   Serwer dostaje stan docelowy (set=1/0), wiec podwojne klikniecie ani "Cofnij" nie przelaczaja przypadkiem dwa razy.
   Bez JS formularz dziala zwyklym POST-em. */
(function () {
  var f = document.querySelector('form.ksef-tg-f');
  if (!f) return;
  var btn = f.querySelector('button'), setIn = f.querySelector('input[name=set]'), toast = null, timer = null;

  function paint(on) {
    btn.classList.toggle('on', on); btn.classList.toggle('off', !on);
    btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    btn.setAttribute('aria-label', 'KSeF: ' + (on ? 'automatycznie' : 'do zatwierdzenia'));
    btn.title = (on ? 'KSeF: automatycznie. ' + btn.dataset.on : 'KSeF: do zatwierdzenia. ' + btn.dataset.off);
    btn.querySelector('.s').textContent = on ? 'auto' : 'ręcznie';
    setIn.value = on ? '0' : '1';
  }
  function send(on) {
    var body = new FormData(); body.append('set', on ? '1' : '0');
    btn.setAttribute('aria-busy', 'true');
    return fetch(f.action, {method: 'POST', body: body, headers: {'Accept': 'application/json'}, credentials: 'same-origin'})
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (d) { paint(!!d.ksef_auto); return !!d.ksef_auto; })
      .finally(function () { btn.removeAttribute('aria-busy'); });
  }
  function hide() { if (toast) { toast.remove(); toast = null; } clearTimeout(timer); }
  function show(on) {
    hide();
    toast = document.createElement('div'); toast.className = 'ksef-toast'; toast.setAttribute('role', 'status');
    var t = document.createElement('span');
    t.textContent = 'KSeF: faktury ' + f.dataset.name + (on ? ' idą automatycznie.' : ' czekają na zatwierdzenie na liście faktur.');
    var u = document.createElement('button'); u.type = 'button'; u.textContent = 'Cofnij';
    u.addEventListener('click', function () { hide(); send(!on).catch(function () { f.submit(); }); });
    toast.appendChild(t); toast.appendChild(u); document.body.appendChild(toast);
    timer = setTimeout(hide, 6000);
  }
  f.addEventListener('submit', function (e) {
    e.preventDefault();
    if (btn.getAttribute('aria-busy')) return;
    var want = setIn.value === '1';
    send(want).then(show).catch(function () { HTMLFormElement.prototype.submit.call(f); });
  });
})();
