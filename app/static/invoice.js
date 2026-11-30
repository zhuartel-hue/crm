// Formularz faktury: procedura marzy, wybor kontrahenta i auta. Pozycje (jeden wiersz, cena netto i brutto,
// sumy, pusty wiersz na nastepny produkt) obsluguje wspolny docitems.js, tak jak w ofercie i zamowieniu.
(function () {
  const items = document.getElementById('items');
  const form = document.getElementById('invoice-form');
  const marginSel = document.getElementById('margin_procedure');
  const isMargin = () => form.classList.contains('is-margin');
  const redo = () => { if (window.sygDocItems) window.sygDocItems.modeChanged(); };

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
    redo();
  }
  if (marginSel) marginSel.addEventListener('change', applyMargin);
  // nowy pusty wiersz (itemrows.js) dostaje ograniczenie stawek w procedurze marzy
  new MutationObserver(() => { if (isMargin()) applyMargin(); }).observe(items, { childList: true });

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
})();
