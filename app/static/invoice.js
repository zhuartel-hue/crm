// Formularz faktury: pozycje, podglad kwot, wybor kontrahenta i auta.
(function () {
  const items = document.getElementById('items');
  const num = (s) => { const v = parseFloat(String(s || '').replace(/\s/g, '').replace(',', '.')); return isNaN(v) ? 0 : v; };
  const r2 = (v) => Math.round((v + Number.EPSILON) * 100) / 100;
  const fmt = (v) => v.toLocaleString('pl-PL', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const grossBox = document.getElementById('prices_gross');

  const form = document.getElementById('invoice-form');
  const marginSel = document.getElementById('margin_procedure');
  const isMargin = () => form.classList.contains('is-margin');

  function recalc() {
    let net = 0, vat = 0, gross = 0, margin = 0;
    const mrg = isMargin();
    const isGross = mrg || (grossBox && grossBox.checked);
    items.querySelectorAll('.item').forEach((row) => {
      const q = num(row.querySelector('[name=item_qty]').value);
      const p = num(row.querySelector('[name=item_price]').value);
      const value = r2(q * p);
      let n, v, g, info;
      const rate = row.querySelector('[name=item_rate]').value;
      const pct = /^\d+$/.test(rate) ? +rate : 0;
      if (mrg) {
        // Procedura marzy: VAT "w srodku" marzy (marza * s / (100 + s)), przy marzy ujemnej 0.
        const pp = row.querySelector('[name=item_purchase]');
        const m = r2(value - num(pp ? pp.value : 0));
        g = value; v = m > 0 ? r2(m * pct / (100 + pct)) : 0; n = m > 0 ? r2(m - v) : 0; margin += m;
        info = `Marża ${fmt(m)} zł · VAT od marży ${fmt(v)} zł (nie drukuje się na fakturze)`;
      } else if (isGross) { g = value; v = r2(g * pct / (100 + pct)); n = r2(g - v); }
      else { n = value; v = r2(n * pct / 100); g = r2(n + v); }
      if (!mrg) info = `Netto ${fmt(n)} · VAT ${fmt(v)} · Brutto ${fmt(g)}`;
      const all = items.querySelectorAll('.item');
      const blank = all.length > 1 && row === all[all.length - 1] && !row.querySelector('[name=item_name]').value.trim();
      row.classList.toggle('blank', blank);
      row.querySelector('.calc').textContent = blank ? '' : info;
      net += n; vat += v; gross += g;
    });
    document.getElementById('totals').innerHTML = mrg
      ? `Do zapłaty: <b>${fmt(gross)} zł</b> · marża razem ${fmt(margin)} zł · VAT od marży ${fmt(vat)} zł`
      : `Netto ${fmt(net)} · VAT ${fmt(vat)} · <b>Brutto ${fmt(gross)} zł</b>`;
    document.querySelectorAll('.price-label').forEach((l) => { l.textContent = isGross ? 'Cena brutto' : 'Cena netto'; });
    document.querySelectorAll('.rate-label').forEach((l) => { l.textContent = mrg ? 'VAT od marży' : 'VAT'; });
  }

  // Wybor procedury marzy: pokazuje cene nabycia, wymusza ceny brutto i stawki 23/8/5.
  function applyMargin() {
    const mrg = !!(marginSel && marginSel.value);
    if (marginSel) form.classList.toggle('is-margin', mrg);
    const carSel = document.getElementById('car');
    const opt = carSel && carSel.selectedOptions[0];
    const first = items.querySelector('[name=item_purchase]');
    if (isMargin() && opt && opt.dataset.purchase && first && !first.value) first.value = opt.dataset.purchase;
    items.querySelectorAll('[name=item_rate]').forEach((sel) => {
      sel.querySelectorAll('option').forEach((o) => { o.disabled = isMargin() && !o.hasAttribute('data-margin-ok'); });
      if (isMargin() && sel.selectedOptions[0] && sel.selectedOptions[0].disabled) sel.value = '23';
    });
    recalc();
  }
  if (marginSel) marginSel.addEventListener('change', applyMargin);

  // Pod ostatnia pozycja zawsze pusty wiersz na nastepny produkt (itemrows.js); pusty serwer pomija.
  function appendBlank() {
    const tpl = items.querySelector('.item').cloneNode(true);
    tpl.querySelectorAll('input').forEach((i) => { i.value = i.name === 'item_qty' ? '1' : i.name === 'item_unit' ? 'szt.' : ''; });
    tpl.querySelector('[name=item_rate]').value = '23';
    tpl.querySelectorAll('.pp-list').forEach((x) => x.remove());
    delete tpl.dataset.pname;
    items.appendChild(tpl); applyMargin();
    return tpl;
  }
  items.addEventListener('click', (e) => {
    if (!e.target.classList.contains('remove')) return;
    const rows = items.querySelectorAll('.item');
    if (rows.length > 1) e.target.closest('.item').remove();
    else e.target.closest('.item').querySelectorAll('input').forEach((i) => { i.value = ''; });
    recalc();
  });
  // Produkt z katalogu: wybor z listy wypelnia nazwe, jednostke, cene i VAT.
  items.addEventListener('input', (e) => {
    const el = e.target;
    if (el.name === 'item_name' && typeof PRODUCTS !== 'undefined') {
      const row = el.closest('.item');
      const hidden = row.querySelector('[name=item_product]');
      const p = PRODUCTS[el.value];
      if (p) {
        el.value = p.name;
        row.dataset.pname = p.name;
        hidden.value = p.id;
        row.querySelector('[name=item_unit]').value = p.unit;
        const price = grossBox && grossBox.checked ? p.gross : p.net;
        if (price !== null) row.querySelector('[name=item_price]').value = price.replace('.', ',');
        row.querySelector('[name=item_rate]').value = p.vat;
      } else if (hidden.value && el.value !== row.dataset.pname) {
        hidden.value = '';
      }
    }
    recalc();
  });
  if (grossBox) grossBox.addEventListener('change', recalc);

  const contractor = document.getElementById('contractor');
  const saveWrap = document.getElementById('save-wrap');
  contractor.addEventListener('change', () => {
    const c = CONTRACTORS[contractor.value];
    saveWrap.style.display = c ? 'none' : '';
    if (!c) return;
    document.getElementById('buyer_name').value = c.name;
    document.getElementById('buyer_nip').value = c.nip;
    window.sygAddr.fill('buyer_address', c, c.country);
    document.getElementById('buyer_email').value = c.email || '';
    document.getElementById('buyer_invoice_email').value = c.invoice_email || '';
    document.getElementById('buyer_phone').value = c.phone || '';
  });
  saveWrap.style.display = contractor.value ? 'none' : '';

  // Wybor auta na nowej fakturze przeladowuje formularz z danymi auta.
  const car = document.getElementById('car');
  const isNew = !/\/edytuj$/.test(location.pathname);
  if (car) car.addEventListener('change', () => {
    if (isNew && car.value) {
      const u = new URL(location.href); u.searchParams.set('auto', car.value);
      if (marginSel) { if (marginSel.value) u.searchParams.set('marza', marginSel.value); else u.searchParams.delete('marza'); }
      location.href = u;
    }
  });
  applyMargin();
  if (window.sygItemRows) window.sygItemRows.init(items, appendBlank);
})();
