// Pozycje dokumentu jak w arkuszu (faktura, oferta, zamowienie, WZ/PZ, umowa cykliczna): pod ostatnia
// pozycja zawsze czeka pusty wiersz, wiec nazwe nastepnego produktu wpisuje sie od razu, bez "Dodaj pozycje".
// Gdy w pustym wierszu pojawi sie nazwa, pod nim od razu robi sie kolejny pusty. Pusty wiersz serwer pomija
// (pozycje bez nazwy nie sa zapisywane). Enter w pozycji przechodzi do nastepnego pola, a z ostatniego pola
// wiersza do nazwy w nastepnym wierszu (nigdy nie wysyla formularza); Tab dziala jak zwykle.
// Uzycie: sygItemRows.init(items, blank), gdzie blank() dokleja na koniec nowy, wyczyszczony wiersz.
(function () {
  const reg = new WeakMap();
  const nameOf = (r) => r.querySelector('[name=item_name]');
  const isEmpty = (r) => !nameOf(r).value.trim();
  const rows = (items) => [...items.querySelectorAll('.item')];
  const visible = (el) => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  const fields = (r) => [...r.querySelectorAll('input:not([type=hidden]), select')].filter(visible);

  // Pilnuje, zeby ostatni wiersz byl pusty.
  function ensure(items) {
    const o = reg.get(items);
    if (!o) return;
    const all = rows(items);
    const last = all[all.length - 1];
    if (!last || !isEmpty(last)) o.blank();
  }

  // Pusty wiersz na koncu (tworzy go, gdy go nie ma).
  function blank(items) {
    ensure(items);
    const all = rows(items);
    return all[all.length - 1];
  }

  function focus(el) {
    el.focus();
    if (el.select && el.tagName === 'INPUT') el.select();
  }

  // Nazwa w nastepnym wierszu (pusty wiersz dochodzi sam, gdy trzeba).
  function next(row) {
    const items = row.closest('#items') || row.parentNode;
    ensure(items);
    let n = row.nextElementSibling;
    while (n && !n.classList.contains('item')) n = n.nextElementSibling;
    if (!n) n = blank(items);
    focus(nameOf(n));
  }

  function init(items, makeBlank) {
    if (!items || reg.has(items)) return;
    reg.set(items, { blank: makeBlank });
    items.addEventListener('input', (e) => { if (e.target.name === 'item_name') ensure(items); });
    // Po usunieciu wiersza (X) ostatni znow musi byc pusty; skrypt formularza usuwa wiersz w tym samym kliknieciu.
    items.addEventListener('click', (e) => { if (e.target.closest('.remove')) setTimeout(() => ensure(items), 0); });
    // Enter: nastepne pole, z konca wiersza nazwa w nastepnym. Lista produktow i czytnik kodow obsluguja
    // Enter wczesniej (faza przechwytywania), wtedy tu nic nie robimy.
    items.addEventListener('keydown', (e) => {
      if (e.key !== 'Enter' || e.isComposing || e.defaultPrevented || e.shiftKey || e.altKey || e.ctrlKey || e.metaKey) return;
      const el = e.target;
      if (el.tagName !== 'INPUT' && el.tagName !== 'SELECT') return;
      const row = el.closest('.item');
      if (!row) return;
      e.preventDefault();
      if (el.name === 'item_name' && isEmpty(row)) return;
      const f = fields(row);
      const i = f.indexOf(el);
      if (i >= 0 && i < f.length - 1) focus(f[i + 1]);
      else next(row);
    });
    ensure(items);
  }

  window.sygItemRows = { init, ensure, blank, next, isEmpty };
})();
