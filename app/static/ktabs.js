// Karta kontrahenta: przyciski sekcji (Oś czasu, Notatki, Faktury...) dzialaja jak zakladki.
// Klikniecie podmienia tresc pod przyciskami, bez przewijania strony. #adres w pasku zostaje (link #notatki otwiera Notatki).
(function () {
  var tabs = document.getElementById('ktabs'), card = document.querySelector('.kcard');
  if (!tabs || !card) return;
  var panes = {}, cur = null, order = [];
  Array.prototype.slice.call(card.children).forEach(function (el) {
    var h = el.matches('h2[id]') ? el : el.querySelector(':scope > h2[id]');
    if (h) {
      cur = document.createElement('div'); cur.className = 'kpane'; cur.dataset.k = h.id;
      panes[h.id] = cur; order.push(h.id); card.insertBefore(cur, el);
    }
    if (cur && el !== cur) cur.appendChild(el);
  });
  var dane = document.getElementById('dane'), del = document.querySelector('form.kdel');
  function show(k, push) {
    // #napisz, #sms...: element wewnatrz zakladki -> pokaz te zakladke, rozwin i przewin do niego
    var target = null;
    if (k && k !== 'dane' && !panes[k]) {
      var el = document.getElementById(k), p = el && el.closest('.kpane');
      if (p) { target = el; k = p.dataset.k; }
    }
    if (k !== 'dane' && !panes[k]) k = order[0];
    order.forEach(function (id) { panes[id].hidden = id !== k; });
    if (dane) { dane.open = k === 'dane'; dane.hidden = k !== 'dane'; }
    if (del) del.hidden = k !== 'dane';
    tabs.querySelectorAll('a[href^="#"]').forEach(function (a) { a.classList.toggle('on', a.getAttribute('href') === '#' + k); });
    if (push) history.replaceState(null, '', '#' + (target ? target.id : k));
    if (target) {
      if (target.tagName === 'DETAILS') target.open = true;
      target.scrollIntoView({block: 'start'});
      // Kursor w pierwszym pustym polu (np. Temat), nie w polu wyboru skrzynki: pole wyboru po kliknieciu czysci
      // podglad i wygladaloby na puste, choc domyslna skrzynka jest wybrana.
      var fs = [].slice.call(target.querySelectorAll('input:not([type=hidden]):not([type=file]),textarea')).filter(function (x) { return !x.closest('.picker'); });
      var f = fs.filter(function (x) { return !x.value; })[0] || fs[0];
      if (f && target.open !== false) try { f.focus({preventScroll: true}); } catch (e) {}
    }
    return target;
  }
  function onClick(e) {
    var a = e.target.closest('a[href^="#"]'); if (!a) return;
    e.preventDefault(); show(a.getAttribute('href').slice(1), true);
  }
  tabs.addEventListener('click', onClick);
  var acts = document.getElementById('kactions'); if (acts) acts.addEventListener('click', onClick);
  window.addEventListener('hashchange', function () { show(location.hash.slice(1), false); });
  // Powrot z pamieci przegladarki (bfcache, np. „← Wróć”/Wstecz): zakladka zawsze wedlug adresu.
  window.addEventListener('pageshow', function (e) { if (e.persisted && location.hash) show(location.hash.slice(1), false); });
  card.classList.add('tabbed');
  var t0 = show(location.hash.slice(1) || order[0], false);
  if (location.hash && !t0) window.scrollTo(0, 0);
})();
