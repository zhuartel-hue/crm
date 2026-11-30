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
    if (k !== 'dane' && !panes[k]) k = order[0];
    order.forEach(function (id) { panes[id].hidden = id !== k; });
    if (dane) { dane.open = k === 'dane'; dane.hidden = k !== 'dane'; }
    if (del) del.hidden = k !== 'dane';
    tabs.querySelectorAll('a[href^="#"]').forEach(function (a) { a.classList.toggle('on', a.getAttribute('href') === '#' + k); });
    if (push) history.replaceState(null, '', '#' + k);
  }
  tabs.addEventListener('click', function (e) {
    var a = e.target.closest('a[href^="#"]'); if (!a) return;
    e.preventDefault(); show(a.getAttribute('href').slice(1), true);
  });
  window.addEventListener('hashchange', function () { show(location.hash.slice(1), false); });
  card.classList.add('tabbed');
  show(location.hash.slice(1) || order[0], false);
  if (location.hash) window.scrollTo(0, 0);
})();
