// Podpowiedzi produktow w pozycjach dokumentu (faktura, WZ, zamowienie, oferta, umowa): po wpisaniu
// fragmentu nazwy, kodu albo EAN pod polem "Nazwa" pojawia sie lista jak przy wyszukiwaniu kontrahenta.
// Wybor wpisuje etykiete produktu i wysyla "input", a reszte (cena, VAT, jednostka) uzupelnia skrypt formularza.
// Dziala tez na iPhonie, gdzie natywna lista <datalist> sie nie pokazuje.
(function () {
  const items = document.getElementById('items');
  if (!items || typeof PRODUCTS === 'undefined') return;
  const norm = (s) => (s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/ł/g, 'l')
    .replace(/[-\s·]+/g, ' ');
  const money = (v) => (v === null || v === undefined || v === '') ? '' :
    Number(v).toLocaleString('pl-PL', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const all = Object.keys(PRODUCTS).map((label) => {
    const p = PRODUCTS[label];
    return { label, p, key: norm(label + ' ' + (p.ean || '') + ' ' + (p.code || '')) };
  });
  if (!all.length) return;

  const list = document.createElement('div');
  list.className = 'picker-list pp-list';
  list.hidden = true;
  let input = null, found = [], active = -1;

  const strip = (root) => root.querySelectorAll('[name=item_name][list]').forEach((el) => el.removeAttribute('list'));
  strip(items);

  function render() {
    const words = norm(input.value).trim().split(' ').filter(Boolean);
    if (!words.length || PRODUCTS[input.value]) { list.hidden = true; return; }
    found = all.filter((o) => words.every((w) => o.key.includes(w))).slice(0, 15);
    list.innerHTML = '';
    found.forEach((o, i) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = i === active ? 'on' : '';
      const price = money(o.p.gross);
      b.innerHTML = '<span></span>' + (price ? '<span class="muted pp-price">' + price + ' zł brutto</span>' : '');
      b.firstChild.textContent = o.label;
      b.addEventListener('mousedown', (e) => { e.preventDefault(); choose(o); });
      list.append(b);
    });
    // Brak produktu: nic nie pokazujemy. Podpowiedz „Brak takiego produktu” zaslaniala na telefonie cene i brutto,
    // a tapniecie w nia zostawialo kursor w nazwie (iPhone), wiec wpisana cena dopisywala sie do nazwy.
    if (!found.length) { list.hidden = true; return; }
    const holder = input.parentNode;
    if (list.parentNode !== holder) { holder.style.position = 'relative'; holder.append(list); }
    list.hidden = false;
  }

  function choose(o) {
    input.value = o.label;
    list.hidden = true;
    active = -1;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    const q = input.closest('.item').querySelector('[name=item_qty]');
    if (q) { q.focus(); q.select(); }
  }

  items.addEventListener('input', (e) => {
    if (e.target.name !== 'item_name' || !e.isTrusted) return;
    input = e.target;
    active = -1;
    render();
  });
  items.addEventListener('focusin', (e) => {
    if (e.target.name === 'item_name') strip(items);
  });
  items.addEventListener('focusout', (e) => {
    if (e.target === input) list.hidden = true;
  });
  // Tapniecie albo klikniecie poza lista i polem nazwy zamyka liste od razu (iPhone nie zawsze zdejmuje fokus).
  document.addEventListener('pointerdown', (e) => {
    if (list.hidden || list.contains(e.target) || e.target === input) return;
    list.hidden = true;
  }, true);
  // Na dokumencie (faza przechwytywania), zeby Enter z listy nie wyslal formularza i nie trafil do skanera.
  document.addEventListener('keydown', (e) => {
    if (e.target !== input || list.hidden || !found.length) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      active = (active + (e.key === 'ArrowDown' ? 1 : found.length - 1)) % found.length;
      render();
    } else if (e.key === 'Enter') {
      // Kod z czytnika (same cyfry, bez wybierania strzalkami) obsluguje modul czytnika: ilosc +1 itd.
      if (active < 0 && /^\d{6,14}$/.test(input.value.trim()) && window.sygnavoScanner) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      choose(found[Math.max(active, 0)]);
    } else if (e.key === 'Escape') {
      list.hidden = true;
    }
  }, true);
})();
