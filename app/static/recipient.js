/* Sekcja "Odbiorca" na fakturze i w umowie (templates/_recipient.html).
   1) Ptaszek pokazuje/ukrywa pola. 2) Wybor odbiorcy z bazy wypelnia NIP, nazwe, adres i role.
   3) Gdy jako nabywce wybrano jednostke, ktora ma na karcie "nabywca na fakturach" (np. szkola -> powiat),
      pod nabywca pojawia sie podpowiedz z jednym przyciskiem: nabywca = powiat, odbiorca = szkola. */
(function () {
  const on = document.getElementById('odb_on');
  if (!on) return;
  const body = document.getElementById('odb-body');
  const sel = document.getElementById('odb_contractor');
  const $ = (id) => document.getElementById(id);
  on.addEventListener('change', () => { body.hidden = !on.checked; });

  function fillFrom(o) {
    if (!o || !o.value) return;
    $('odb_name').value = o.dataset.name || o.textContent.trim();
    $('odb_nip').value = o.dataset.nip || '';
    if (window.sygAddr) window.sygAddr.fill('odb_address', {street: o.dataset.street || '', postal: o.dataset.postal || '', city: o.dataset.city || ''}, o.dataset.country || 'PL');
    if (o.dataset.role) $('odb_role').value = o.dataset.role;
  }
  sel.addEventListener('change', () => fillFrom(sel.selectedOptions[0]));

  const buyer = document.getElementById('contractor');
  const hint = document.getElementById('odb-hint');
  if (!buyer || !hint) return;
  function check() {
    const o = buyer.selectedOptions[0];
    const payerId = o && o.dataset.payer;
    const payer = payerId && buyer.querySelector('option[value="' + payerId + '"]');
    hint.hidden = !payer;
    if (!payer) return;
    hint.innerHTML = '';
    const t = document.createElement('span');
    t.textContent = (o.dataset.name || o.textContent.trim()) + ' ma na fakturach nabywcę: ' + (payer.dataset.name || payer.textContent.trim()) + '.';
    const b = document.createElement('button'); b.type = 'button'; b.className = 'btn small';
    b.textContent = 'Ustaw: nabywca ' + (payer.dataset.name || payer.textContent.trim()) + ', odbiorca ta jednostka';
    b.addEventListener('click', () => {
      const unit = sel.querySelector('option[value="' + o.value + '"]');
      sel.value = o.value; fillFrom(unit);
      sel.dispatchEvent(new Event('change', {bubbles: true}));  // pole wyszukiwania pokazuje wybrana jednostke
      on.checked = true; body.hidden = false;
      buyer.value = payer.value;
      buyer.dispatchEvent(new Event('change', {bubbles: true}));
      hint.hidden = true;
    });
    hint.append(t, b);
  }
  buyer.addEventListener('change', check);
})();
