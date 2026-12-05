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
  // Procedura marzy (faktura): ceny zawsze brutto, VAT od marzy (formularz ma klase is-margin).
  const isMargin = () => !!(box.closest('.is-margin'));
  const isGross = () => isMargin() || (grossBox ? grossBox.checked : box.dataset.gross === '1');
  const num = (s) => { const v = parseFloat(String(s || '').replace(/\s/g, '').replace(',', '.')); return isNaN(v) ? null : v; };
  const r2 = (v) => Math.round((v + (v < 0 ? -Number.EPSILON : Number.EPSILON)) * 100) / 100;
  const pctOf = (r) => { const rate = r.querySelector('[name=item_rate]').value; return /^\d+$/.test(rate) ? +rate : 0; };
  const str = (v) => (v === null ? '' : v.toFixed(2).replace('.', ','));
  // Cena netto i brutto w wierszu: zrodlem do zapisu jest ta wg "ceny brutto" (ma name=item_price), druga sie przelicza.
  const priceEl = (r) => r.querySelector(isGross() ? '.di-pgross' : '.di-pnet');
  const otherEl = (r) => r.querySelector(isGross() ? '.di-pnet' : '.di-pgross');
  function setNames(r) {
    const g = isGross();
    if (!g) r.querySelector('.di-pnet').setAttribute('name', 'item_price'); else r.querySelector('.di-pnet').removeAttribute('name');
    if (g) r.querySelector('.di-pgross').setAttribute('name', 'item_price'); else r.querySelector('.di-pgross').removeAttribute('name');
  }
  // Wpisana cena (netto albo brutto) -> cena zrodlowa; druga pokazuje wartosc, ktora bedzie na dokumencie.
  function fromTyped(r, el) {
    const v = num(el.value), pct = pctOf(r);
    const net = r.querySelector('.di-pnet'), gross = r.querySelector('.di-pgross');
    if (el === net) gross.value = v === null ? '' : str(r2(v * (100 + pct) / 100));
    else net.value = v === null ? '' : str(r2(v * 100 / (100 + pct)));
  }
  // Pokaz drugiej ceny wyliczony ze zrodlowej (po zmianie stawki, trybu albo po wyjsciu z pola).
  function syncOther(r) {
    const v = num(priceEl(r).value), pct = pctOf(r), o = otherEl(r);
    if (document.activeElement === o) return;
    o.value = v === null ? '' : str(isGross() ? r2(v * 100 / (100 + pct)) : r2(v * (100 + pct) / 100));
  }
  const fmt = (v) => v.toFixed(2).replace('.', ',').replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
  const rows = () => [...items.querySelectorAll('.item')];
  const form = box.closest('form');
  const inline = form && form.id === 'di-form';

  function calcRow(r) {
    const q = num(r.querySelector('[name=item_qty]').value), p = num(priceEl(r).value);
    const pct = pctOf(r);
    const cells = ['.di-net', '.di-vat', '.di-gross'].map((c) => r.querySelector(c));
    if (q === null || p === null) { cells.forEach((c) => { c.textContent = ''; }); return null; }
    let net, gross;
    if (isMargin()) {
      // jak calc.margin_line: marza = brutto - nabycie, VAT "w srodku" marzy, przy marzy <= 0 zero
      const pp = r.querySelector('[name=item_purchase]');
      gross = r2(q * p);
      const m = r2(gross - (num(pp ? pp.value : '') || 0));
      const vat = m > 0 ? r2(m * pct / (100 + pct)) : 0;
      cells[0].textContent = fmt(m); cells[1].textContent = fmt(vat); cells[2].textContent = fmt(gross);
      return { net: m > 0 ? r2(m - vat) : 0, vat, gross, margin: m };
    }
    if (isGross()) { gross = r2(q * p); net = r2(gross - r2(gross * pct / (100 + pct))); }
    else { net = r2(q * p); gross = r2(net + r2(net * pct / 100)); }
    const vat = r2(gross - net);
    cells[0].textContent = fmt(net); cells[1].textContent = fmt(vat); cells[2].textContent = fmt(gross);
    return { net, vat, gross };
  }

  function total() {
    let n = 0, v = 0, g = 0, mg = 0, any = false;
    const all = rows();
    all.forEach((r, i) => {
      const blank = i === all.length - 1 && i > 0 && !r.querySelector('[name=item_name]').value.trim();
      r.classList.toggle('di-blank', blank);
      r.querySelector('.di-lp').textContent = blank ? '' : i + 1;
      const t = calcRow(r);
      if (!t) return;
      any = true; n += t.net; v += t.vat; g += t.gross; mg += t.margin || 0;
    });
    const head = box.querySelector('.di-head .di-net');
    if (head) head.textContent = isMargin() ? 'Marża' : 'Netto';
    const vh = box.querySelector('.di-head .di-vat');
    if (vh) vh.textContent = isMargin() ? 'VAT od marży' : 'Kwota VAT';
    const el = document.getElementById('total');
    el.innerHTML = !any ? '' : isMargin()
      ? '<span class="muted">Marża razem ' + fmt(r2(mg)) + ' · VAT od marży ' + fmt(r2(v)) + ' (nie drukuje się na fakturze)</span> <b>Do zapłaty ' + fmt(r2(g)) + ' zł</b>'
      : '<span class="muted">Netto ' + fmt(r2(n)) + ' · VAT ' + fmt(r2(v)) + '</span> <b>Razem ' + fmt(r2(g)) + ' zł</b>';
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
    const rate = r.querySelector('[name=item_rate]');
    rate.value = '23';
    rate.dispatchEvent(new Event('change', { bubbles: true }));  // pole wyszukiwania stawki pokazuje znow 23%
    r.querySelectorAll('.di-code, .pp-list').forEach((x) => x.remove());
    r.classList.remove('bad');
  }

  // Pusty wiersz na koncu listy (itemrows.js pilnuje, zeby zawsze byl).
  function appendBlank() {
    const r = rows()[0].cloneNode(true);
    if (window.sygnavoPickerRefresh) window.sygnavoPickerRefresh(r);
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
        if (price) { priceEl(r).value = String(price).replace('.', ','); syncOther(r); }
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
    if (el.classList.contains('di-pnet') || el.classList.contains('di-pgross')) {
      const r = el.closest('.item');
      fromTyped(r, el);
      // wpisana cena "nie zrodlowa": zrodlowa przeliczona z niej (do zapisu), wpisana zostaje do wyjscia z pola
      if (el !== priceEl(r)) {
        const v = num(el.value), pct = pctOf(r);
        priceEl(r).value = v === null ? '' : str(isGross() ? r2(v * (100 + pct) / 100) : r2(v * 100 / (100 + pct)));
      }
    }
    total();
    changed();
  });
  items.addEventListener('focusout', (e) => {
    if (e.target.classList && (e.target.classList.contains('di-pnet') || e.target.classList.contains('di-pgross'))) {
      setTimeout(() => syncOther(e.target.closest('.item')), 0);
    }
  });
  items.addEventListener('change', (e) => {
    if (e.target.name === 'item_rate') syncOther(e.target.closest('.item'));
    total(); changed();
  });
  // Przelacznik "ceny brutto": zmienia tylko, ktora cena jest zrodlem (obie juz sa wpisane).
  function modeChanged() { rows().forEach((r) => { setNames(r); syncOther(r); }); total(); }
  if (grossBox) grossBox.addEventListener('change', modeChanged);
  window.sygDocItems = { total, modeChanged };

  // Oferta wymaga ceny: zaznacz brakujace, zamiast tracic zmiany na bledzie z serwera.
  if (form) form.addEventListener('submit', (e) => {
    if (box.dataset.requirePrice !== '1') { dirty = false; return; }
    const miss = rows().filter((r) => r.querySelector('[name=item_name]').value.trim() && num(priceEl(r).value) === null);
    rows().forEach((r) => r.classList.toggle('bad', miss.includes(r)));
    if (miss.length) {
      e.preventDefault();
      if (box.classList.contains('di-hide-price')) setCol('price', true);
      priceEl(miss[0]).focus();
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
