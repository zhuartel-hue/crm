// Koszt ze zdjecia (app/koszty_ai.py): zdjecie / PDF -> POST /koszty/odczytaj -> pola formularza do sprawdzenia.
// Plik zostaje w polu "files" i zapisuje sie razem z kosztem jako zalacznik. Nic nie zapisuje sie bez klikniecia.
(function () {
  const box = document.querySelector('[data-ocr]');
  if (!box) return;
  const inp = document.getElementById('ocr_file');
  const out = document.getElementById('ocr_out');
  const st = document.getElementById('ocr_status');
  const wl = document.getElementById('ocr_warn');
  const img = document.getElementById('ocr_prev');
  const link = document.getElementById('ocr_prev_link');
  const pick = box.querySelector('label[for="ocr_file"]');
  const map = { invoice_number: 'p_number', seller_nip: 'p_nip', seller_name: 'p_name', issue_date: 'p_issue',
    due_date: 'p_due', net: 'p_net', vat: 'p_vat', gross: 'p_gross', currency: 'p_cur', bank_account: 'p_acc', notes: 'p_notes' };
  let url = null;

  function warnings(list, dup) {
    wl.innerHTML = '';
    if (dup) {
      const li = document.createElement('li');
      li.append('Ten dokument już jest w kosztach' + (dup.ksef ? ' (z KSeF)' : '') + ': ');
      const a = document.createElement('a'); a.href = '/koszty/' + dup.id; a.textContent = dup.label; a.target = '_blank';
      li.append(a, '. Nie dodawaj go drugi raz.');
      wl.append(li);
    }
    (list || []).forEach((t) => { const li = document.createElement('li'); li.textContent = t; wl.append(li); });
    wl.hidden = !wl.children.length;
  }

  function fill(f) {
    Object.keys(map).forEach((k) => {
      const el = document.getElementById(map[k]);
      if (!el || f[k] === undefined) return;
      el.value = f[k] || (k === 'currency' ? 'PLN' : '');
      el.classList.toggle('ocr-filled', !!f[k]);
    });
    const g = document.getElementById('p_gross'); if (g) g.dataset.touched = 1; // brutto z dokumentu, nie z sumy
    const nip = document.getElementById('p_nip'); // kontrahent z bazy / GUS i biala lista: te same skrypty co przy wpisaniu
    if (nip && f.seller_nip) nip.dispatchEvent(new Event('input', { bubbles: true }));
  }

  async function read(file) {
    if (!file) return;
    if (url) URL.revokeObjectURL(url);
    url = URL.createObjectURL(file);
    out.hidden = false;
    link.href = url;
    img.hidden = !/^image\//.test(file.type);
    if (!img.hidden) img.src = url;
    wl.hidden = true;
    st.className = 'ocr-busy'; st.textContent = 'Czytam dokument… (kilka sekund)';
    pick.setAttribute('aria-disabled', 'true'); pick.style.pointerEvents = 'none';
    const fd = new FormData(); fd.append('file', file);
    try {
      const r = await fetch('/koszty/odczytaj', { method: 'POST', body: fd, headers: { 'X-Requested-With': 'fetch' } });
      const d = await r.json().catch(() => ({ ok: false, error: 'Nie udało się odczytać dokumentu.' }));
      st.className = '';
      if (!d.ok) { st.textContent = d.error || 'Nie udało się odczytać dokumentu.'; warnings([], null); return; }
      fill(d.fields);
      st.textContent = 'Odczytano' + (d.kind === 'paragon' ? ' paragon' : ' dokument') +
        '. Sprawdź podświetlone pola i kliknij „Dodaj do weryfikacji”. Zdjęcie zapisze się przy koszcie.';
      warnings(d.warnings, d.duplicate);
    } catch (e) {
      st.className = ''; st.textContent = 'Brak połączenia. Spróbuj ponownie.';
    } finally {
      pick.removeAttribute('aria-disabled'); pick.style.pointerEvents = '';
      pick.textContent = 'Zrób inne zdjęcie';
    }
  }

  inp.addEventListener('change', () => read(inp.files && inp.files[0]));
  Object.values(map).forEach((id) => { const el = document.getElementById(id); if (el) ['input', 'change'].forEach((t) =>
    el.addEventListener(t, (e) => { if (e.isTrusted) el.classList.remove('ocr-filled'); })); });
  // Komputer: upuszczenie pliku na ramke
  box.addEventListener('dragover', (e) => { e.preventDefault(); box.classList.add('drag'); });
  box.addEventListener('dragleave', () => box.classList.remove('drag'));
  box.addEventListener('drop', (e) => {
    e.preventDefault(); box.classList.remove('drag');
    const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (!f) return;
    try { const dt = new DataTransfer(); dt.items.add(f); inp.files = dt.files; } catch (err) { /* stary Safari */ }
    read(f);
  });
  if (location.hash === '#zdjecie') box.scrollIntoView({ block: 'start' });
})();
