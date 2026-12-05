// Wyszukiwarki list (jeden wspolny element dla calego programu):
// 1) Pole "q" filtruje liste w trakcie pisania, bez Enter. Pobieramy te sama strone z nowym q i podmieniamy
//    wszystko pod formularzem wyszukiwania.
// 2) Pole z data-suggest="kontrahent" albo "produkt" pokazuje od 2 liter liste pasujacych pozycji z bazy
//    (GET /szukaj/podpowiedzi: bez wielkosci liter i polskich znakow, dowolny fragment nazwy albo cyfry NIP).
//    data-suggest-pick mowi, co robi wybor: "filtr" (domyslnie) = wpisuje nazwe i filtruje liste,
//    "karta" = otwiera karte, "maile" = otwiera maile kontrahenta, "fill" = uzupelnia pola formularza
//    (data-suggest-fill='{"name":"id pola","nip":"id",...}'), "email" = dopisuje adres do pola "Do" (kilka po przecinku;
//    podpowiedzi dla ostatniego adresu, typ "email" = kontrahenci i osoby kontaktowe z adresem e-mail).
//    Dziala tez poza wyszukiwarkami list (pola formularzy), wtedy bez filtrowania listy.
//    Gdy w biezacej firmie nic nie ma, a jest w innej firmie, lista mowi o tym i pozwala przelaczyc firme.
//    Pole "Do" z data-suggest-kontrahent="<id>" (mail z karty kontrahenta, z jego faktury, oferty...) pokazuje
//    liste osob tego kontrahenta od razu po kliknieciu, bez wpisywania; wpisany fragment ja zaweza, a od 2 liter
//    pod osobami kontrahenta sa tez inne pasujace adresy. Osoba bez e-maila jest widoczna, ale nie do wybrania.
(function () {
  const fold = (s) => (s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/ł/g, 'l').trim();

  function suggest(inp, refresh, urlNow) {
    const typ = inp.dataset.suggest;
    const pick = inp.dataset.suggestPick || 'filtr';
    const firm = inp.dataset.suggestKontrahent || '';
    const minLen = firm ? 0 : 2;
    inp.setAttribute('autocomplete', 'off');
    // Pole "Do": szukamy po ostatnim adresie po przecinku.
    // Pole "Do" przy kontrahencie z wpisanym z gory adresem: dopoki go nie zmieniasz, lista pokazuje wszystkie osoby
    // (wybor zamienia ten adres na wybrany).
    const initial = inp.value;
    const term = () => (firm && initial && inp.value === initial ? ''
      : (pick === 'email' ? inp.value.split(/[,;]/).pop() : inp.value));
    const list = document.createElement('div');
    list.className = 'picker-list ls-list';
    list.hidden = true;
    list.setAttribute('role', 'listbox');
    document.body.append(list);
    let items = [], active = -1, timer = null, ctl = null, asked = null;

    function place() {
      const r = inp.getBoundingClientRect();
      Object.assign(list.style, {
        position: 'fixed', left: Math.max(8, r.left) + 'px', top: (r.bottom + 2) + 'px', right: 'auto',
        width: Math.min(Math.max(280, r.width), window.innerWidth - 16) + 'px',
      });
      if (r.left + list.offsetWidth > window.innerWidth - 8) list.style.left = Math.max(8, window.innerWidth - 8 - list.offsetWidth) + 'px';
    }
    // Pole nisko na ekranie (telefon, klawiatura): przewijamy strone tak, zeby lista pod polem byla widoczna,
    // ale pole zostaje na ekranie (nie wyjezdza pod gorny pasek).
    function reveal() {
      let vh = window.visualViewport ? window.visualViewport.height : window.innerHeight;
      // dolny pasek na telefonie zaslania dol ekranu
      const bar = [...document.querySelectorAll('.tabs')].find((t) => getComputedStyle(t).position === 'fixed');
      if (bar && bar.getBoundingClientRect().top < vh) vh = bar.getBoundingClientRect().top;
      const over = list.getBoundingClientRect().bottom - (vh - 8);
      const room = inp.getBoundingClientRect().top - 72;
      const by = Math.min(over, room);
      if (by > 4) { window.scrollBy(0, by); place(); }
    }
    function hide() { list.hidden = true; active = -1; }
    function choose(o) {
      if (o.disabled) return;
      hide();
      // "Dodaj osobe" przy kontrahencie bez adresow: nowa karta, zeby nie stracic pisanego maila.
      if (o.go) { window.open(o.go, '_blank'); return; }
      if (pick === 'karta') { location.href = o.url; return; }
      if (pick === 'maile') { location.href = o.url + '/maile'; return; }
      if (pick === 'email') {
        const parts = inp.value.split(/[,;]/).slice(0, -1).map((x) => x.trim()).filter(Boolean);
        parts.push(o.email);
        inp.value = parts.join(', ') + ', ';
        inp.dispatchEvent(new Event('change', { bubbles: true }));
        return;
      }
      if (pick === 'fill') {
        let map = {};
        try { map = JSON.parse(inp.dataset.suggestFill || '{}'); } catch (e) { /* bez mapy */ }
        inp.value = o.label;
        Object.keys(map).forEach((k) => {
          const el = document.getElementById(map[k]);
          if (el && o[k]) { el.value = o[k]; el.dispatchEvent(new Event('input', { bubbles: true })); }
        });
        return;
      }
      inp.value = o.label;
      if (refresh) refresh(true);
    }
    function switchTo(firm) {
      if (urlNow) history.replaceState(null, '', urlNow());
      const f = document.createElement('form');
      f.method = 'post';
      f.action = '/firma/' + firm.id;
      document.body.append(f);
      f.submit();
    }
    function render(data) {
      items = data.items || [];
      list.innerHTML = '';
      items.forEach((o, i) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = (i === active ? 'on' : '') + (o.disabled ? ' off' : '') + (o.add ? ' ls-add' : '');
        b.setAttribute('role', 'option');
        if (o.disabled) b.setAttribute('aria-disabled', 'true');
        const t = document.createElement('span');
        t.textContent = o.label;
        b.append(t);
        if (o.sub) { const s = document.createElement('small'); s.textContent = o.sub; b.append(s); }
        b.addEventListener('mousedown', (e) => { e.preventDefault(); choose(o); });
        list.append(b);
      });
      if (!items.length && urlNow && (data.inne || []).length) {
        const p = document.createElement('div');
        p.className = 'muted';
        p.textContent = 'Brak w firmie ' + data.firma + '. Pasujące są w innej firmie:';
        list.append(p);
        data.inne.forEach((firm) => {
          const b = document.createElement('button');
          b.type = 'button';
          b.className = 'ls-firm';
          b.textContent = 'Przełącz na ' + firm.name + ' (' + firm.n + ') →';
          b.addEventListener('mousedown', (e) => { e.preventDefault(); switchTo(firm); });
          list.append(b);
        });
      }
      list.hidden = !list.children.length || document.activeElement !== inp;
      if (!list.hidden) { place(); reveal(); }
    }
    function ask() {
      const q = term();
      if (fold(q).length < minLen) { asked = null; hide(); return; }
      if (q === asked) { if (list.children.length) { list.hidden = false; place(); } return; }
      asked = q;
      if (ctl) ctl.abort();
      ctl = new AbortController();
      fetch('/szukaj/podpowiedzi?typ=' + encodeURIComponent(typ) + '&q=' + encodeURIComponent(q)
        + (firm ? '&kontrahent=' + encodeURIComponent(firm) : ''),
        { signal: ctl.signal, credentials: 'same-origin', headers: { Accept: 'application/json' } })
        .then((r) => (r.ok ? r.json() : null))
        .then((data) => { if (data && term() === q) { active = -1; render(data); } })
        .catch(() => {});
    }
    inp.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(ask, 150); });
    inp.addEventListener('focus', () => { if (fold(term()).length >= minLen) ask(); });
    // Pole juz aktywne (lista zamknieta Esc albo po wyborze): klikniecie otwiera liste ponownie.
    if (firm) inp.addEventListener('click', () => { if (document.activeElement === inp && list.hidden) ask(); });
    inp.addEventListener('blur', hide);
    inp.addEventListener('keydown', (e) => {
      if (list.hidden || !items.length) { if (e.key === 'Escape') hide(); return; }
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        const step = e.key === 'ArrowDown' ? 1 : items.length - 1;
        if (items.every((o) => o.disabled)) return;
        let i = active;
        do { i = i < 0 ? (step === 1 ? 0 : items.length - 1) : (i + step) % items.length; } while (items[i].disabled);
        active = i;
        [...list.querySelectorAll('button')].forEach((b, i) => { b.className = (i === active ? 'on' : '') + (items[i].disabled ? ' off' : '') + (items[i].add ? ' ls-add' : ''); });
      } else if (e.key === 'Enter' && active >= 0) {
        e.preventDefault();
        choose(items[active]);
      } else if (e.key === 'Escape') {
        hide();
      }
    });
    window.addEventListener('resize', () => { if (!list.hidden) place(); });
    window.addEventListener('scroll', () => { if (!list.hidden) place(); }, true);
  }

  document.querySelectorAll('form input[name="q"]').forEach(function (inp) {
    const form = inp.form;
    if (!form || (form.getAttribute('method') || 'get').toLowerCase() !== 'get') return;
    inp.setAttribute('autocomplete', 'off');
    let timer = null, ctl = null, last = inp.value;
    function urlNow() {
      const url = new URL(form.getAttribute('action') || location.pathname, location.href);
      url.search = new URLSearchParams(new FormData(form)).toString();
      return url;
    }
    function go() {
      if (inp.value === last) return;
      last = inp.value;
      const url = urlNow();
      if (ctl) ctl.abort();
      ctl = new AbortController();
      fetch(url, { signal: ctl.signal, credentials: 'same-origin' }).then(function (r) {
        // Strona przekierowala (np. zeskanowany EAN produktu): przechodzimy tam zamiast podmieniac liste.
        if (r.redirected && new URL(r.url).pathname !== url.pathname) { location.href = r.url; return null; }
        return r.ok ? r.text() : null;
      }).then(function (html) {
        if (html === null) return;
        const doc = new DOMParser().parseFromString(html, 'text/html');
        const idx = Array.prototype.indexOf.call(document.forms, form);
        const nf = doc.forms[idx];
        if (!nf) return;
        const parent = form.parentNode;
        let a = form.nextElementSibling;
        while (a) { const n = a.nextElementSibling; if (a.tagName !== 'SCRIPT') parent.removeChild(a); a = n; }
        let b = nf.nextElementSibling;
        while (b) { const m = b.nextElementSibling; if (b.tagName !== 'SCRIPT') parent.appendChild(document.importNode(b, true)); b = m; }
        history.replaceState(null, '', url);
        if (window.sygnavoTables) window.sygnavoTables.apply(parent);
        if (window.sygnavoPicker) window.sygnavoPicker(parent);
      }).catch(function () {});
    }
    function refresh(now) { clearTimeout(timer); if (now) go(); else timer = setTimeout(go, 250); }
    inp.addEventListener('input', function () { refresh(false); });
    if (inp.dataset.suggest) suggest(inp, refresh, urlNow);
    inp.dataset.suggestOn = '1';
  });
  // Pola formularzy z podpowiedziami (bez filtrowania listy).
  document.querySelectorAll('input[data-suggest]').forEach(function (inp) {
    if (!inp.dataset.suggestOn) { inp.dataset.suggestOn = '1'; suggest(inp, null, null); }
  });
})();
