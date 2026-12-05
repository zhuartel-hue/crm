// Formularz WZ: pozycje z listy produktow, kontrahent z bazy.
(function () {
  const items = document.getElementById('items');
  // Oferta, zamowienie i WZ maja pozycje w jednej linii (docitems.js); tu zostaje tylko kontrahent.
  if (items && !items.closest('.di')) itemsForm(items);
  const sel = document.getElementById('contractor');
  if (sel) sel.addEventListener('change', () => {
    const o = sel.selectedOptions[0];
    if (!o || !o.value) return;
    document.getElementById('recipient_name').value = o.dataset.name || '';
    const nip = document.querySelector('input[data-client-nip="' + sel.id + '"]');
    if (nip && o.dataset.nip !== undefined) nip.value = o.dataset.nip;
    window.sygAddr.fill('recipient_address', o.dataset.address || '', o.dataset.country);
  });
})();

function itemsForm(items) {
  const gross = document.getElementById('prices_gross');
  const num = (s) => { const v = parseFloat(String(s || '').replace(/\s/g, '').replace(',', '.')); return isNaN(v) ? null : v; };
  const fmt = (v) => v.toFixed(2).replace('.', ',').replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
  // Pod ostatnia pozycja zawsze pusty wiersz na nastepny produkt (itemrows.js); pusty serwer pomija.
  function appendBlank() {
    const tpl = items.querySelector('.item').cloneNode(true);
    if (window.sygnavoPickerRefresh) window.sygnavoPickerRefresh(tpl);
    tpl.querySelectorAll('input').forEach((i) => { i.value = i.name === 'item_qty' ? '1' : i.name === 'item_unit' ? 'szt.' : ''; });
    tpl.querySelector('[name=item_rate]').value = '23';
    tpl.querySelector('[name=item_rate]').dispatchEvent(new Event('change', { bubbles: true }));
    tpl.querySelectorAll('.pp-list').forEach((x) => x.remove());
    items.appendChild(tpl);
    return tpl;
  }
  function newRow(name, unit) {
    const R = window.sygItemRows;
    const all = items.querySelectorAll('.item');
    const lastRow = all[all.length - 1];
    const tpl = R ? R.blank(items) : (lastRow && !lastRow.querySelector('[name=item_name]').value ? lastRow : appendBlank());
    tpl.querySelectorAll('input').forEach((i) => { i.value = i.name === 'item_qty' ? '1' : i.name === 'item_unit' ? (unit || 'szt.') : ''; });
    tpl.querySelector('[name=item_rate]').value = '23';
    tpl.querySelector('[name=item_rate]').dispatchEvent(new Event('change', { bubbles: true }));
    if (name) { tpl.querySelector('[name=item_name]').value = name; if (R) R.ensure(items); }
    const f = tpl.querySelector(name ? '[name=item_qty]' : '[name=item_name]');
    f.focus(); if (name) f.select();
    total();
  }
  function total() {
    let sum = 0, any = false;
    items.querySelectorAll('.item').forEach((r) => {
      const q = num(r.querySelector('[name=item_qty]').value), p = num(r.querySelector('[name=item_price]').value);
      const rate = r.querySelector('[name=item_rate]').value, pct = /^\d+$/.test(rate) ? +rate : 0;
      if (q === null || p === null) return;
      any = true;
      const v = Math.round(q * p * 100) / 100;
      sum += gross && gross.checked ? v : v + Math.round(v * pct) / 100;
    });
    document.getElementById('total').textContent = any ? 'Razem brutto: ' + fmt(sum) + ' zł' : '';
  }
  const addBtn = document.getElementById('add');
  if (addBtn) addBtn.addEventListener('click', () => newRow());
  document.querySelectorAll('[data-quick]').forEach((b) => b.addEventListener('click', () => newRow(b.dataset.quick, b.dataset.unit)));
  items.addEventListener('input', total);
  items.addEventListener('change', total);
  if (gross) gross.addEventListener('change', total);
  items.addEventListener('click', (e) => {
    if (!e.target.classList.contains('remove')) return;
    const rows = items.querySelectorAll('.item');
    if (rows.length > 1) e.target.closest('.item').remove();
    else e.target.closest('.item').querySelectorAll('input').forEach((i) => { i.value = ''; });
  });
  items.addEventListener('input', (e) => {
    const el = e.target;
    if (el.name !== 'item_name') return;
    const row = el.closest('.item');
    const p = PRODUCTS[el.value];
    const hidden = row.querySelector('[name=item_product]');
    if (p) {
      hidden.value = p.id; el.value = p.name; row.querySelector('[name=item_unit]').value = p.unit || 'szt.';
      if (p.vat) row.querySelector('[name=item_rate]').value = p.vat;
      const price = gross && gross.checked ? p.gross : p.net;
      if (price) row.querySelector('[name=item_price]').value = String(price).replace('.', ',');
    }
    else if (!el.value) hidden.value = '';
  });
  if (window.sygItemRows) window.sygItemRows.init(items, appendBlank);
  total();
}
