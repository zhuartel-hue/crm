// Dane firmy po NIP: pyta /nip/<nip> (GUS/REGON + biala lista VAT) i uzupelnia pola formularza.
// Przycisk nadpisuje pola. Z "auto": po wpisaniu poprawnego NIP-u dane pobieraja sie same, ale tylko do pustych pol.
(function () {
  function validNip(n) {
    if (!/^\d{10}$/.test(n)) return false;
    const w = [6, 5, 7, 2, 3, 4, 5, 6, 7];
    let s = 0; for (let i = 0; i < 9; i++) s += +n[i] * w[i];
    return s % 11 === +n[9];
  }
  function fmtAcc(a) { return a.length === 26 ? a.slice(0, 2) + ' ' + a.slice(2).replace(/(\d{4})/g, '$1 ').trim() : a; }
  document.querySelectorAll('[data-nip-lookup]').forEach((btn) => {
    const cfg = JSON.parse(btn.dataset.nipLookup);
    const $ = (id) => (id ? document.getElementById(id) : null);
    const info = $(cfg.info), nipEl = $(cfg.nip);
    let last = '';
    async function run(overwrite) {
      const nip = (nipEl.value || '').replace(/^PL/i, '').replace(/\D/g, '');
      if (nip.length !== 10) { if (info) info.textContent = 'Wpisz 10 cyfr NIP.'; return; }
      last = nip;
      btn.disabled = true; if (info) info.textContent = 'Sprawdzam w GUS i na białej liście VAT…';
      const set = (id, v) => { const el = $(id); if (el && v && (overwrite || !el.value.trim())) el.value = v; };
      try {
        const r = await fetch('/nip/' + nip, { headers: { Accept: 'application/json' } });
        const d = await r.json();
        if (!r.ok) { if (info) info.textContent = d.error || 'Błąd'; return; }
        nipEl.value = d.nip;
        set(cfg.name, d.name); set(cfg.street, d.street); set(cfg.postal, d.postal_code); set(cfg.city, d.city);
        set(cfg.regon, d.regon); set(cfg.krs, d.krs);
        if (d.accounts.length) set(cfg.account, fmtAcc(d.accounts[0]));
        set(cfg.address, [d.street, [d.postal_code, d.city].join(' ').trim()].filter(Boolean).join('\n'));
        if ($(cfg.company)) $(cfg.company).checked = true;
        if (info) {
          const parts = ['Źródło: ' + (d.sources.join(' + ') || '—'),
            'VAT: ' + (d.status_vat === 'brak' || !d.status_vat ? 'brak w wykazie' : d.status_vat)];
          if (d.regon) parts.push('REGON ' + d.regon);
          if (d.krs) parts.push('KRS ' + d.krs);
          if (d.ended) parts.push('działalność zakończona ' + d.ended);
          parts.push(d.accounts.length ? 'rachunki na białej liście: ' + d.accounts.length : 'brak rachunków w wykazie');
          if (d.warnings && d.warnings.length) parts.push('uwaga: ' + d.warnings.join('; '));
          info.textContent = parts.join(' · ');
        }
      } catch (e) {
        if (info) info.textContent = 'Brak połączenia.';
      } finally { btn.disabled = false; }
    }
    btn.addEventListener('click', () => run(true));
    if (cfg.auto && nipEl) {
      nipEl.addEventListener('input', () => {
        const nip = (nipEl.value || '').replace(/^PL/i, '').replace(/\D/g, '');
        // Chwila zwloki: clientname.js sprawdza, czy ten NIP jest juz w bazie kontrahentow (wtedy bez GUS).
        if (validNip(nip) && nip !== last) setTimeout(() => {
          const now = (nipEl.value || '').replace(/^PL/i, '').replace(/\D/g, '');
          if (now === nip && nip !== last && nipEl.dataset.nipMatch !== '1') run(false);
        }, 500);
      });
    }
  });
})();
