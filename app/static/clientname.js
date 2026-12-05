// Podpowiedzi kontrahentow z bazy w trakcie pisania (jak wyszukiwarka kontrahenta).
// 1) Pole "Klient" / "Nabywca" / "Odbiorca" (data-client="<id selecta>"): po nazwie, miescie albo cyfrach NIP.
// 2) Pole NIP (data-client-nip="<id selecta>"): po cyfrach NIP (myslniki, spacje i PL sa pomijane).
//    Wybor ustawia "Kontrahent z bazy" i wysyla "change", wiec formularz sam uzupelnia nazwe, adres, e-mail.
// 3) Pole NIP bez selecta (data-client-nip-remote='{"go":1}' albo '{"fill":{"name":"id",...}}'): pyta
//    /kontrahenci/po-nip. "go" = przejscie na karte istniejacego kontrahenta (formularz nowego kontrahenta),
//    "fill" = uzupelnienie pol (np. sprzedawca w koszcie).
// Gdy nazwa/NIP zostanie zmieniona recznie, dokument przestaje byc powiazany z poprzednim kontrahentem
// (inaczej trafilby na zla karte kontrahenta). Przy dokladnym trafieniu NIP pole dostaje data-nip-match,
// zeby nip.js nie pytal GUS o firme, ktora juz jest w bazie.
(function () {
  const norm = (s) => (s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/ł/g, 'l')
    .replace(/[-\s]+/g, ' ');
  const nipDigits = (s) => (s || '').replace(/^\s*PL/i, '').replace(/\D/g, '');

  function dropdown(inp, onChoose) {
    inp.setAttribute('autocomplete', 'off');
    const holder = inp.parentNode;
    holder.style.position = 'relative';
    const list = document.createElement('div');
    list.className = 'picker-list';
    list.hidden = true;
    inp.after(list);
    const st = { found: [], active: -1 };
    st.show = (found) => {
      st.found = found;
      if (st.active >= found.length) st.active = -1;
      list.innerHTML = '';
      found.forEach((o, i) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.textContent = o.label;
        b.className = i === st.active ? 'on' : '';
        b.addEventListener('mousedown', (e) => { e.preventDefault(); onChoose(o); list.hidden = true; });
        list.append(b);
      });
      list.hidden = !found.length;
    };
    st.hide = () => { list.hidden = true; };
    inp.addEventListener('blur', st.hide);
    inp.addEventListener('keydown', (e) => {
      if (list.hidden || !st.found.length) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        st.active = (st.active + (e.key === 'ArrowDown' ? 1 : st.found.length - 1)) % st.found.length;
        st.show(st.found);
      } else if (e.key === 'Enter') {
        e.preventDefault();
        onChoose(st.found[Math.max(st.active, 0)]);
        list.hidden = true;
      } else if (e.key === 'Escape') {
        list.hidden = true;
      }
    });
    return st;
  }

  function optionsOf(sel) {
    return [...sel.options].filter((o) => o.value).map((o) => {
      const nip = nipDigits(o.dataset.nip !== undefined ? o.dataset.nip : (o.dataset.search || '').split(' ')[0]);
      return {
        value: o.value, label: o.textContent.trim(), name: o.dataset.name || o.textContent.trim(), nip,
        nipRaw: o.dataset.nip !== undefined ? o.dataset.nip : (o.dataset.search || '').split(' ')[0],
        city: o.dataset.city || (o.dataset.search || '').split(' ').slice(1).join(' '),
        key: norm(o.textContent + ' ' + (o.dataset.search || '') + ' ' + (o.dataset.short || '')),
        digits: (o.textContent + ' ' + (o.dataset.search || '')).replace(/\D/g, ''),
      };
    });
  }
  const pickerInput = (sel) => { const w = sel.nextElementSibling; return w && w.classList.contains('picker') ? w.querySelector('input') : null; };

  // Pola powiazane z jednym selectem (nazwa + NIP) unieważniaja powiazanie wspolnie.
  function selectLink(sel) {
    if (sel._link) return sel._link;
    const L = { fields: [] };
    L.snapshot = () => { L.fields.forEach((f) => { f.linked = sel.value ? f.key(f.inp.value) : null; }); };
    L.unlinkIfChanged = (f) => {
      if (sel.value && f.linked !== null && f.key(f.inp.value) !== f.linked) {
        sel.value = '';
        sel.dispatchEvent(new Event('change', { bubbles: true }));
        const pi = pickerInput(sel);
        if (pi) pi.value = '';
        L.fields.forEach((x) => { x.linked = null; });
      }
    };
    L.choose = (o, own) => {
      sel.value = o.value;
      sel.dispatchEvent(new Event('change', { bubbles: true }));
      if (own && !own.inp.value) own.inp.value = own.fillWith(o);
      L.fields.forEach((f) => { if (!f.inp.value && f.fillWith(o)) f.inp.value = f.fillWith(o); });
      L.snapshot();
      const pi = pickerInput(sel);
      if (pi) pi.value = o.label;
    };
    sel.addEventListener('change', () => { if (sel.value) L.snapshot(); });
    sel._link = L;
    return L;
  }

  // 1) nazwa
  document.querySelectorAll('input[data-client]').forEach((inp) => {
    const sel = document.getElementById(inp.dataset.client);
    if (!sel) return;
    const opts = optionsOf(sel);
    if (!opts.length) return;
    const L = selectLink(sel);
    const f = { inp, key: (v) => v, fillWith: (o) => o.name, linked: null };
    L.fields.push(f);
    f.linked = sel.value ? inp.value : null;
    const dd = dropdown(inp, (o) => L.choose(o, f));
    inp.addEventListener('input', (e) => {
      if (!e.isTrusted) return;
      dd.active = -1;
      L.unlinkIfChanged(f);
      const q = norm(inp.value).trim(), words = q.split(' ').filter(Boolean), qd = inp.value.replace(/\D/g, '');
      dd.show(q.length < 2 ? [] : opts.filter((o) => words.every((w) => o.key.includes(w)) || (qd.length >= 3 && o.digits.includes(qd))).slice(0, 12));
    });
  });

  // 2) NIP z selectem
  document.querySelectorAll('input[data-client-nip]').forEach((inp) => {
    const sel = document.getElementById(inp.dataset.clientNip);
    if (!sel) return;
    const opts = optionsOf(sel).filter((o) => o.nip);
    if (!opts.length) return;
    opts.forEach((o) => { o.label = o.name + ' · NIP ' + o.nipRaw + (o.city ? ' · ' + o.city : ''); });
    const L = selectLink(sel);
    const f = { inp, key: nipDigits, fillWith: (o) => o.nipRaw, linked: null };
    L.fields.push(f);
    f.linked = sel.value ? nipDigits(inp.value) : null;
    const dd = dropdown(inp, (o) => L.choose(o, f));
    inp.addEventListener('input', (e) => {
      if (!e.isTrusted) return;
      dd.active = -1;
      L.unlinkIfChanged(f);
      const qd = nipDigits(inp.value);
      const found = qd.length < 3 ? [] : opts.filter((o) => o.nip.includes(qd)).slice(0, 12);
      inp.dataset.nipMatch = found.some((o) => o.nip === qd) ? '1' : '';
      dd.show(sel.value && found.length === 1 && found[0].value === sel.value ? [] : found);
    });
  });

  // 3) NIP bez selecta: podpowiedzi z serwera
  document.querySelectorAll('input[data-client-nip-remote]').forEach((inp) => {
    let cfg = {};
    try { cfg = JSON.parse(inp.dataset.clientNipRemote || '{}'); } catch (e) { /* zostaje {} */ }
    const fill = (id, v) => { const el = id && document.getElementById(id); if (el && v) el.value = v; };
    const dd = dropdown(inp, (o) => {
      if (cfg.go) { location.href = '/kontrahenci/' + o.id; return; }
      inp.value = o.nip;
      const m = cfg.fill || {};
      fill(m.name, o.name); fill(m.street, o.street); fill(m.postal, o.postal_code); fill(m.city, o.city);
      fill(m.account, o.bank_account);
      inp.dataset.nipMatch = '1';
    });
    let timer = null, ctl = null, lastQ = '';
    inp.addEventListener('input', (e) => {
      if (!e.isTrusted) return;
      dd.active = -1;
      const qd = nipDigits(inp.value);
      inp.dataset.nipMatch = '';
      clearTimeout(timer);
      if (qd.length < 3) { lastQ = ''; dd.show([]); return; }
      timer = setTimeout(() => {
        if (qd === lastQ) return;
        lastQ = qd;
        if (ctl) ctl.abort();
        ctl = new AbortController();
        const u = '/kontrahenci/po-nip?nip=' + qd + (cfg.skip ? '&pomin=' + cfg.skip : '');
        fetch(u, { signal: ctl.signal, credentials: 'same-origin', headers: { Accept: 'application/json' } })
          .then((r) => (r.ok ? r.json() : []))
          .then((rows) => {
            if (nipDigits(inp.value) !== qd) return;
            inp.dataset.nipMatch = rows.some((r) => nipDigits(r.nip) === qd) ? '1' : '';
            dd.show(rows.map((r) => Object.assign(r, {
              label: (cfg.go ? 'Już w bazie: ' : '') + r.name + ' · NIP ' + r.nip + (r.city ? ' · ' + r.city : ''),
            })));
          })
          .catch(() => {});
      }, 150);
    });
  });
})();
