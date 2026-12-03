// Rejestracja firmy: dane po NIP (/rejestracja/nip) i ceny miesiecznie/rocznie przy planach.
(function () {
  const $ = (id) => document.getElementById(id);
  const btn = $('nip-btn'), msg = $('nip-msg');
  async function fetchNip() {
    const nip = ($('nip').value || '').replace(/\D/g, '');
    if (nip.length !== 10) { msg.textContent = 'NIP ma 10 cyfr.'; return; }
    btn.disabled = true; msg.textContent = 'Sprawdzam w GUS i na białej liście…';
    try {
      const r = await fetch('/rejestracja/nip?nip=' + nip, { headers: { Accept: 'application/json' } });
      const d = await r.json();
      if (!r.ok) { msg.textContent = d.error || 'Nie udało się pobrać danych. Wpisz je ręcznie.'; return; }
      for (const k of ['name', 'street', 'postal_code', 'city', 'bank_account']) if (d[k]) $(k).value = d[k];
      msg.textContent = d.taken ? 'Ta firma ma już konto w Sygnavo. Poproś właściciela o dodanie Cię jako użytkownika.'
        : 'Dane uzupełnione. Sprawdź je i popraw, jeśli trzeba.';
    } catch (e) { msg.textContent = 'Nie udało się pobrać danych. Wpisz je ręcznie.'; }
    finally { btn.disabled = false; }
  }
  if (btn) btn.addEventListener('click', fetchNip);
  function prices() {
    const year = document.querySelector('input[name=okres]:checked')?.value === 'rok';
    document.querySelectorAll('.plan .price').forEach((el) => {
      const m = +el.dataset.m, y = +el.dataset.y;
      el.textContent = !m ? '0 zł' : year ? y.toFixed(2).replace('.', ',') + ' zł / os. / rok' : m + ' zł / os. / mies.';
    });
  }
  document.querySelectorAll('input[name=okres]').forEach((r) => r.addEventListener('change', prices));
  prices();
})();
