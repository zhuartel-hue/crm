// Pozycje dokumentu w jednej linii (_doc_items.html): oferta, zamowienie, WZ/PZ. Dziala w formularzu "Edytuj"/"Nowa"
// i prosto na podgladzie dokumentu (#di-form). Dodaj / usun pozycje, produkt z listy uzupelnia cene,
// jednostke i VAT, wartosci netto / VAT / brutto i suma licza sie od razu. Na podgladzie po pierwszej zmianie
// pokazuje sie "Zapisz zmiany", a wyjscie ze strony z niezapisanymi zmianami pyta o potwierdzenie.
// Pod ostatnia pozycja zawsze pusty wiersz na nastepny produkt (itemrows.js).
// Przycisk ⋮ w naglowku: wybor kolumn (zapis per uzytkownik, /ustawienia/kolumny-pozycji).
(function () {
  const box = document.querySelector('.di');
  if (!box) return;
  const items = document.getElementById('items');
  const P = typeof PRODUCTS === 'undefined' ? {} : PRODUCTS;
  const grossBox = document.getElementById('prices_gross');
  const isGross = () => (grossBox ? grossBox.checked : box.dataset.gross === '1');
  const num = (s) => { const v = parseFloat(String(s || '').replace(/\s/g, '').replace(',', '.')); return isNaN(v) ? null : v; };
  const r2 = (v) => Math.round(v * 100) / 100;
  const fmt = (v) => v.toFixed(2).replace('.', ',').replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
  const rows = () => [...items.querySelectorAll('.item')];
  const form = box.closest('form');
  const inline = form && form.id === 'di-form';

  function calcRow(r) {
    const q = num(r.querySelector('[name=item_qty]').value), p = num(r.querySelector('[name=item_price]').value);
    const rate = r.querySelector('[name=item_rate]').value, pct = /^\d+$/.test(rate) ? +rate : 0;
    const cells = ['.di-net', '.di-vat', '.di-gross'].map((c) => r.querySelector(c));
    if (q === null || p === null) { cells.forEach((c) => { c.textContent = ''; }); return null; }
    let net, gross;
    if (isGross()) { gross = r2(q * p); net = r2(gross - r2(gross * pct / (100 + pct))); }
    else { net = r2(q * p); gross = r2(net + r2(net * pct / 100)); }
    const vat = r2(gross - net);
    cells[0].textContent = fmt(net); cells[1].textContent = fmt(vat); cells[2].textContent = fmt(gross);
    return { net, vat, gross };
  }

  function total() {
    let n = 0, v = 0, g = 0, any = false;
    const all = rows();
    all.forEach((r, i) => {
      const blank = i === all.length - 1 && i > 0 && !r.querySelector('[name=item_name]').value.trim();
      r.classList.toggle('di-blank', blank);
      r.querySelector('.di-lp').textContent = blank ? '' : i + 1;
      const t = calcRow(r);
      if (!t) return;
      any = true; n += t.net; v += t.vat; g += t.gross;
    });
    const mode = box.querySelector('.di-mode');
    if (mode) mode.textContent = isGross() ? 'brutto' : 'netto';
    const el = document.getElementById('total');
    el.innerHTML = any ? '<span class="muted">Netto ' + fmt(n) + ' · VAT ' + fmt(v) + '</span> <b>Razem ' + fmt(g) + ' zł</b>' : '';
  }

  let dirty = false;
  function changed() {
    if (!inline || dirty) return;
    dirty = true;
    const bar = form.querySelector('.di-save');
    if (bar) bar.hidden = false;
  }
  window.addEventListener('beforeunload', (e) => { if (dirty) { e.preventDefault(); e.returnValue = ''; } });

  function clearRow(r) {
    r.querySelectorAll('input').forEach((i) => { i.value = i.name === 'item_qty' ? '1' : i.name === 'item_unit' ? 'szt.' : ''; });
    r.querySelector('[name=item_rate]').value = '23';
    r.querySelectorAll('.di-code, .pp-list').forEach((x) => x.remove());
    r.classList.remove('bad');
  }

  // Pusty wiersz na koncu listy (itemrows.js pilnuje, zeby zawsze byl).
  function appendBlank() {
    const r = rows()[0].cloneNode(true);
    clearRow(r);
    items.appendChild(r);
    total();
    return r;
  }

  // Szybkie pozycje (Dojazd, Roboczogodziny) wpisuja sie w pusty wiersz, a pod nimi zostaje nowy pusty.
  function newRow(name, unit) {
    const R = window.sygItemRows;
    const all = rows();
    const last = all[all.length - 1];
    const r = R ? R.blank(items) : (last && !last.querySelector('[name=item_name]').value.trim() ? last : appendBlank());
    clearRow(r);
    if (unit) r.querySelector('[name=item_unit]').value = unit;
    if (name) {
      r.querySelector('[name=item_name]').value = name;
      if (R) R.ensure(items);
      const q = r.querySelector('[name=item_qty]'); q.focus(); q.select();
    } else r.querySelector('[name=item_name]').focus();
    total();
    changed();
    return r;
  }

  const addBtn = document.getElementById('add');
  if (addBtn) addBtn.addEventListener('click', () => newRow());
  box.querySelectorAll('[data-quick]').forEach((b) => b.addEventListener('click', () => newRow(b.dataset.quick, b.dataset.unit)));
  if (window.sygItemRows) window.sygItemRows.init(items, appendBlank);

  items.addEventListener('click', (e) => {
    const b = e.target.closest('.remove');
    if (!b) return;
    const r = b.closest('.item');
    if (rows().length > 1) r.remove(); else clearRow(r);
    total();
    changed();
  });

  items.addEventListener('input', (e) => {
    const el = e.target;
    if (el.name === 'item_name') {
      const r = el.closest('.item');
      const hidden = r.querySelector('[name=item_product]');
      const p = P[el.value];
      const code = r.querySelector('.di-code');
      if (p) {
        hidden.value = p.id; el.value = p.name;
        r.querySelector('[name=item_unit]').value = p.unit || 'szt.';
        if (p.vat) r.querySelector('[name=item_rate]').value = p.vat;
        const price = isGross() ? p.gross : p.net;
        if (price) r.querySelector('[name=item_price]').value = String(price).replace('.', ',');
        if (p.code) {
          const c = code || document.createElement('span');
          c.className = 'di-code muted'; c.textContent = p.code;
          if (!code) el.after(c);
        } else if (code) code.remove();
      } else if (hidden.value) {
        // Nazwa zmieniona recznie: to juz nie ten produkt z bazy.
        hidden.value = '';
        if (code) code.remove();
      }
    }
    total();
    changed();
  });
  items.addEventListener('change', () => { total(); changed(); });
  if (grossBox) grossBox.addEventListener('change', total);

  // Oferta wymaga ceny: zaznacz brakujace, zamiast tracic zmiany na bledzie z serwera.
  if (form) form.addEventListener('submit', (e) => {
    if (box.dataset.requirePrice !== '1') { dirty = false; return; }
    const miss = rows().filter((r) => r.querySelector('[name=item_name]').value.trim() && num(r.querySelector('[name=item_price]').value) === null);
    rows().forEach((r) => r.classList.toggle('bad', miss.includes(r)));
    if (miss.length) {
      e.preventDefault();
      if (box.classList.contains('di-hide-price')) setCol('price', true);
      miss[0].querySelector('[name=item_price]').focus();
      return;
    }
    dirty = false;
  });

  // Wybor kolumn.
  const colsBtn = box.querySelector('.di-cols-btn'), colsBox = box.querySelector('.di-cols');
  function saveCols() {
    const cols = [...colsBox.querySelectorAll('input:checked')].map((i) => i.value);
    fetch('/ustawienia/kolumny-pozycji', { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ cols }) }).catch(() => {});
  }
  function setCol(k, on) {
    box.classList.toggle('di-hide-' + k, !on);
    const cb = colsBox && colsBox.querySelector('input[value="' + k + '"]');
    if (cb && cb.checked !== on) { cb.checked = on; saveCols(); }
  }
  if (colsBtn && colsBox) {
    colsBtn.addEventListener('click', () => {
      colsBox.hidden = !colsBox.hidden;
      colsBtn.setAttribute('aria-expanded', String(!colsBox.hidden));
    });
    colsBox.addEventListener('change', (e) => {
      e.stopPropagation();
      box.classList.toggle('di-hide-' + e.target.value, !e.target.checked);
      saveCols();
    });
    document.addEventListener('click', (e) => {
      if (!colsBox.hidden && !e.target.closest('.di-cols-wrap')) { colsBox.hidden = true; colsBtn.setAttribute('aria-expanded', 'false'); }
    });
  }

  total();
})();
