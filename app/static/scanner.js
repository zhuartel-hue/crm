// Czytnik kodow kreskowych (modul "czytnik_kodow"). Czytnik USB/Bluetooth dziala jak klawiatura:
// wpisuje kod i wciska Enter. Na formularzach z pozycjami (faktura, WZ, zamowienie, oferta, umowa)
// zeskanowany EAN albo kod produktu dodaje pozycje (ten sam kod drugi raz = ilosc +1), a Enter
// z czytnika nigdy nie wysyla formularza. Na karcie produktu/sprzetu Enter w polu kodu tez nie zapisuje.
(function () {
  const norm = (s) => String(s || '').replace(/\s+/g, '').toUpperCase();
  const isCode = (s) => /^[0-9A-Z][0-9A-Z.\-_/]{3,19}$/.test(norm(s));

  // Karta produktu / sprzetu: Enter w polu kodu przechodzi dalej zamiast zapisywac.
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter') return;
    const el = e.target;
    if (el.tagName === 'INPUT' && (el.name === 'ean' || el.name === 'barcode')) {
      e.preventDefault();
      el.value = norm(el.value);
      const f = [...el.form.elements].filter((x) => !x.disabled && x.type !== 'hidden' && x.offsetParent !== null);
      const nx = f[f.indexOf(el) + 1];
      if (nx) nx.focus();
    }
  }, true);

  const items = document.getElementById('items');
  if (!items || typeof PRODUCTS === 'undefined') return;
  window.sygnavoScanner = true;

  const byCode = {};
  Object.keys(PRODUCTS).forEach((label) => {
    const p = PRODUCTS[label];
    if (p.ean) byCode[norm(p.ean)] = label;
  });
  Object.keys(PRODUCTS).forEach((label) => {
    const c = norm(PRODUCTS[label].code);
    if (c && !byCode[c]) byCode[c] = label;
  });

  // Pole "Skanuj kod" nad pozycjami.
  const box = document.createElement('div');
  box.className = 'scan-box no-print';
  box.innerHTML = '<label for="scan-code">Skanuj kod (czytnik albo wpisz EAN i Enter)</label>' +
    '<input id="scan-code" type="search" inputmode="numeric" autocomplete="off" placeholder="EAN albo kod produktu">' +
    '<div class="scan-msg muted" aria-live="polite"></div>';
  items.before(box);
  const scan = box.querySelector('input');
  const msg = box.querySelector('.scan-msg');

  const rows = () => [...items.querySelectorAll('.item')];
  const fire = (el) => el.dispatchEvent(new Event('input', { bubbles: true }));
  const qtyNum = (s) => { const v = parseFloat(String(s || '').replace(/\s/g, '').replace(',', '.')); return isNaN(v) ? 0 : v; };
  const qtyFmt = (v) => String(Math.round(v * 1000) / 1000).replace('.', ',');

  function say(html, bad) {
    msg.innerHTML = html;
    msg.classList.toggle('bad', !!bad);
  }

  // Dodaje produkt do pozycji; zwraca wiersz. skip = wiersz, w ktorym zeskanowano (nie liczy sie jako duplikat).
  function addProduct(label, skip) {
    const p = PRODUCTS[label];
    const same = rows().find((r) => r !== skip && r.querySelector('[name=item_product]').value === String(p.id));
    if (same) {
      const q = same.querySelector('[name=item_qty]');
      q.value = qtyFmt(qtyNum(q.value) + 1);
      fire(q);
      say('Dodano +1: <b>' + esc(p.name) + '</b> (razem ' + esc(q.value) + ')');
      flash(same);
      return same;
    }
    let row = skip || rows().find((r) => !r.querySelector('[name=item_name]').value.trim());
    if (!row) {
      if (window.sygItemRows) row = window.sygItemRows.blank(items);
      else { const add = document.getElementById('add'); if (add) add.click(); row = rows()[rows().length - 1]; }
    }
    const name = row.querySelector('[name=item_name]');
    const q = row.querySelector('[name=item_qty]');
    if (q && !qtyNum(q.value)) q.value = '1';
    name.value = label;
    fire(name);
    say('Dodano: <b>' + esc(p.name) + '</b>');
    flash(row);
    return row;
  }

  function unknown(code) {
    const c = encodeURIComponent(code);
    say('Kodu <b>' + esc(code) + '</b> nie ma w produktach. ' +
      '<a href="/produkty?przypisz=' + c + '" target="_blank" rel="noopener">Przypisz do produktu</a> · ' +
      '<a href="/produkty/nowy?ean=' + c + '" target="_blank" rel="noopener">Nowy produkt</a>', true);
  }

  function esc(s) { return String(s).replace(/[&<>"]/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[ch])); }
  function flash(row) { row.classList.add('scan-hit'); setTimeout(() => row.classList.remove('scan-hit'), 900); }

  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' || e.isComposing) return;
    const el = e.target;
    if (el === scan) {
      e.preventDefault();
      const raw = scan.value.trim();
      const code = norm(raw);
      scan.value = '';
      if (!code) return;
      if (byCode[code]) addProduct(byCode[code]);
      else if (PRODUCTS[raw]) addProduct(raw);
      else unknown(code);
      scan.focus();
      return;
    }
    if (el.tagName !== 'INPUT' || !items.contains(el)) return;
    // Enter w pozycjach nigdy nie wysyla formularza (czytnik zawsze konczy kod Enterem).
    e.preventDefault();
    if (el.name === 'item_name') {
      const code = norm(el.value);
      const label = byCode[code];
      const row = el.closest('.item');
      if (label && !PRODUCTS[el.value]) {
        const hit = addProduct(label, row);
        if (hit !== row) { el.value = ''; row.querySelector('[name=item_product]').value = ''; fire(el); }
        const pl = row.querySelector('.pp-list'); if (pl) pl.hidden = true;
        scan.focus();
        return;
      }
      if (!PRODUCTS[el.value] && /^\d{8,14}$/.test(code)) { unknown(code); return; }
    }
    const f = [...el.closest('.item').querySelectorAll('input:not([type=hidden]), select')].filter((x) => x.getClientRects().length);
    const nx = f[f.indexOf(el) + 1];
    if (nx) nx.focus();
    else if (window.sygItemRows) window.sygItemRows.next(el.closest('.item'));
  }, true);

  // Czytnik bez Entera (niektore ustawienia wysylaja Tab): kod wpisany w pole skanu i opuszczenie pola.
  scan.addEventListener('change', () => {
    const code = norm(scan.value);
    if (code && isCode(code)) {
      scan.value = '';
      if (byCode[code]) addProduct(byCode[code]); else unknown(code);
    }
  });
})();
