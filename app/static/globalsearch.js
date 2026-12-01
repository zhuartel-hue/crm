// Wyszukiwarka calego programu (gorny pasek; na telefonie ikona lupy otwiera ja na calym ekranie).
// Od 2 znakow pyta GET /szukaj/wszystko (te same zasady co kazda wyszukiwarka: fragment nazwy albo cyfry NIP,
// bez wielkosci liter i polskich znakow) i pokazuje grupy w stalej kolejnosci: kontrahenci, osoby kontaktowe,
// maile, faktury, oferty, produkty. Pod grupa "Pokaz wszystkich ..." otwiera pelna liste przefiltrowana ta sama fraza.
// Klawiatura: Ctrl+K / Cmd+K albo "/" = szukaj, strzalki = wybor, Enter = otworz, Esc = zamknij.
(function () {
  const root = document.getElementById('gs');
  const inp = document.getElementById('gs-q');
  const panel = document.getElementById('gs-panel');
  if (!root || !inp || !panel) return;
  const mobile = () => window.matchMedia('(max-width:900px)').matches;
  const mac = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
  const kbd = root.querySelector('.gs-kbd');
  if (kbd && mac) kbd.textContent = '⌘K';

  // Litera po literze bez ogonkow i malymi literami (dlugosc bez zmian, wiec indeksy pasuja do oryginalu).
  const fch = (c) => (c === 'ł' || c === 'Ł' ? 'l' : c.normalize('NFD').charAt(0).toLowerCase());
  const fold = (s) => String(s || '').split('').map(fch).join('');
  const AV = ['#2563eb', '#7c3aed', '#db2777', '#0891b2', '#059669', '#d97706', '#4f46e5', '#be123c', '#0d9488', '#9333ea'];
  const ICON = {
    in: '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="4" width="20" height="16" rx="2"/><path d="M2 6l10 7 10-7"/></svg>',
    out: '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 2L11 13"/><path d="M22 2l-7 20-4-9-9-4z"/></svg>',
    faktury: '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 2h9l5 5v15H6z"/><path d="M14 2v6h6"/><path d="M9 13h7M9 17h7M9 9h2"/></svg>',
    oferty: '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6v20h12V6z"/><path d="M14 2v4h4"/><path d="M9 12h6M9 16h6"/></svg>',
    produkty: '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 12l-8 8-9-9V3h8z"/><circle cx="7.5" cy="7.5" r="1.5"/></svg>',
  };

  let timer = null, ctl = null, shown = '', active = -1, links = [];
  const cache = new Map();

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function terms(q) {
    const t = String(q).trim();
    const digits = t.replace(/\D/g, '');
    if (digits.length >= 3 && /^(pl)?[\d\s-]+$/i.test(t)) return { digits };
    return { words: fold(t).split(/\s+/).filter(Boolean) };
  }
  // Tekst z podswietlonymi fragmentami pasujacymi do frazy.
  function hl(text, tm) {
    const s = String(text || '');
    const frag = document.createDocumentFragment();
    const on = new Array(s.length).fill(false);
    if (tm.digits) {
      // Cyfry NIP/telefonu: dopasowanie z pominieciem myslnikow i spacji.
      const idx = [], ds = [];
      s.split('').forEach((c, i) => { if (/\d/.test(c)) { idx.push(i); ds.push(c); } });
      const at = ds.join('').indexOf(tm.digits);
      if (at >= 0) for (let i = idx[at]; i <= idx[at + tm.digits.length - 1]; i++) on[i] = true;
    } else {
      const f = fold(s);
      tm.words.forEach((w) => {
        let from = 0, at;
        while (w && (at = f.indexOf(w, from)) >= 0) { for (let i = at; i < at + w.length; i++) on[i] = true; from = at + w.length; }
      });
    }
    let i = 0;
    while (i < s.length) {
      let j = i;
      while (j < s.length && on[j] === on[i]) j++;
      const part = s.slice(i, j);
      frag.append(on[i] ? el('mark', '', part) : document.createTextNode(part));
      i = j;
    }
    return frag;
  }
  function initials(name) {
    const ws = String(name || '').replace(/["'„”()]/g, ' ').split(/\s+/).filter((w) => /[\p{L}\d]/u.test(w));
    const skip = /^(sp|z|o\.?o\.?|s\.?a\.?|s\.?c\.?|sp\.|ppuh|phu|fhu|p\.?h\.?u\.?)$/i;
    const good = ws.filter((w) => !skip.test(w));
    const src = good.length ? good : ws;
    return ((src[0] || '?').charAt(0) + (src[1] ? src[1].charAt(0) : (src[0] || '').charAt(1) || '')).toUpperCase();
  }
  function color(key) {
    let h = 0;
    for (const c of String(key)) h = (h * 31 + c.charCodeAt(0)) >>> 0;
    return AV[h % AV.length];
  }

  function row(g, o, tm) {
    const a = el('a', 'gs-i g-' + g.key + (o.unread ? ' u' : ''));
    a.href = o.url;
    a.setAttribute('role', 'option');
    let av;
    if (g.key === 'maile') {
      av = el('span', 'gs-av m' + (o.unread ? ' u' : ''));
      av.innerHTML = o.out ? ICON.out : ICON.in;
      av.title = o.out ? 'Wysłany' : 'Odebrany';
    } else if (ICON[g.key]) {
      av = el('span', 'gs-av m d-' + g.key);
      av.innerHTML = ICON[g.key];
    } else {
      av = el('span', 'gs-av' + (g.key === 'kontakty' ? ' p' : ''), initials(o.label));
      av.style.background = color(o.label);
    }
    av.setAttribute('aria-hidden', 'true');
    const t = el('span', 'gs-t');
    const title = el('span');
    title.append(hl(o.label, tm));
    t.append(title);
    if (o.sub) {
      const sub = el('small');
      if (g.key === 'kontakty' && o.firm_url && o.sub) {
        // Nazwa kontrahenta przy osobie: osobny link do karty (jak wszedzie w programie).
        const parts = o.sub.split(' · ');
        const firm = parts.pop();
        if (parts.length) { sub.append(hl(parts.join(' · '), tm)); sub.append(document.createTextNode(' · ')); }
        const k = el('span', 'klink');
        k.dataset.href = o.firm_url;
        k.append(hl(firm, tm));
        sub.append(k);
      } else {
        sub.append(hl(o.sub, tm));
      }
      t.append(sub);
    }
    a.append(av, t);
    if (o.meta) { const m = el('span', 'gs-m'); m.append(hl(o.meta, tm)); a.append(m); }
    return a;
  }

  function render(data) {
    panel.innerHTML = '';
    const tm = terms(data.q);
    const groups = (data.groups || []).filter((g) => g.total > 0);
    groups.forEach((g) => {
      const box = el('div', 'gs-g');
      box.setAttribute('role', 'group');
      box.setAttribute('aria-label', g.title);
      const h = el('div', 'gs-h', g.title);
      h.append(el('b', '', g.capped ? '1000+' : String(g.total)));
      box.append(h);
      g.items.forEach((o) => box.append(row(g, o, tm)));
      if (g.all_url && g.total > g.items.length) {
        const all = el('a', 'gs-all');
        all.href = g.all_url;
        all.setAttribute('role', 'option');
        all.append(el('span', '', g.all_label), el('em', '', g.capped ? '1000+' : String(g.total)), document.createTextNode('→'));
        box.append(all);
      }
      panel.append(box);
    });
    if (!groups.length) {
      const e = el('div', 'gs-empty');
      e.append(document.createTextNode('Nic nie znaleziono dla „'), el('b', '', data.q), document.createTextNode('” w firmie ' + data.firma + '.'));
      (data.inne || []).forEach((firm) => {
        e.append(el('br'));
        const b = el('button', 'btn small', 'Pasujące są w firmie ' + firm.name + ' (' + firm.n + '): przełącz →');
        b.type = 'button';
        b.addEventListener('click', () => switchTo(firm, data.q));
        e.append(b);
      });
      panel.append(e);
    }
    if (!mobile()) {
      const f = el('div', 'gs-f');
      f.innerHTML = '<span><kbd>↑</kbd><kbd>↓</kbd>wybór</span><span><kbd>Enter</kbd>otwórz</span><span><kbd>Esc</kbd>zamknij</span><span class="spacer"></span>';
      f.append(el('span', '', 'Firma: ' + data.firma));
      panel.append(f);
    }
    links = Array.from(panel.querySelectorAll('.gs-i, .gs-all'));
    links.forEach((a, i) => {
      a.id = 'gs-o' + i;
      a.addEventListener('mousemove', () => { if (active !== i) setActive(i, false); });
      a.addEventListener('mousedown', (e) => e.preventDefault()); // pole nie traci fokusu przed klikiem
    });
    active = -1;
    shown = data.q;
    open();
  }
  function setActive(i, scroll) {
    active = i;
    links.forEach((a, j) => a.classList.toggle('on', j === i));
    if (i >= 0) { inp.setAttribute('aria-activedescendant', links[i].id); if (scroll) links[i].scrollIntoView({ block: 'nearest' }); }
    else inp.removeAttribute('aria-activedescendant');
  }
  function open() { panel.hidden = false; inp.setAttribute('aria-expanded', 'true'); }
  function close() { panel.hidden = true; inp.setAttribute('aria-expanded', 'false'); setActive(-1); }

  function switchTo(firm, q) {
    try { sessionStorage.setItem('gs-q', q); } catch (e) { /* bez pamieci */ }
    const f = document.createElement('form');
    f.method = 'post';
    f.action = '/firma/' + firm.id;
    document.body.append(f);
    f.submit();
  }

  function ask() {
    const q = inp.value.trim();
    if (fold(q).replace(/\s/g, '').length < 2) { if (ctl) ctl.abort(); root.classList.remove('busy'); shown = ''; close(); panel.innerHTML = ''; return; }
    if (q === shown && panel.children.length) { open(); return; }
    if (cache.has(q)) { render(cache.get(q)); return; }
    if (ctl) ctl.abort();
    ctl = new AbortController();
    root.classList.add('busy');
    fetch('/szukaj/wszystko?q=' + encodeURIComponent(q), { signal: ctl.signal, credentials: 'same-origin', headers: { Accept: 'application/json' } })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        root.classList.remove('busy');
        if (!data) return;
        cache.set(q, data);
        if (cache.size > 40) cache.delete(cache.keys().next().value);
        if (inp.value.trim() === q) render(data);
      })
      .catch(() => {});
  }

  function go(a, e) {
    if (!a) return;
    if (e && (e.metaKey || e.ctrlKey)) { window.open(a.href, '_blank'); return; }
    location.href = a.href;
  }

  inp.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(ask, 140); });
  inp.addEventListener('focus', () => { if (inp.value.trim()) ask(); });
  inp.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      if (panel.hidden) { ask(); return; }
      if (!links.length) return;
      e.preventDefault();
      const n = links.length;
      setActive(active < 0 ? (e.key === 'ArrowDown' ? 0 : n - 1) : (active + (e.key === 'ArrowDown' ? 1 : n - 1)) % n, true);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      clearTimeout(timer);
      if (!panel.hidden && links.length) go(links[active >= 0 ? active : 0], e);
      else ask();
    } else if (e.key === 'Escape') {
      e.preventDefault();
      if (!panel.hidden && inp.value) close();
      else { inp.value = ''; close(); hideMobile(); inp.blur(); }
    }
  });
  document.addEventListener('mousedown', (e) => { if (!root.contains(e.target) && !mobile()) close(); });
  inp.addEventListener('blur', () => { if (!mobile()) setTimeout(() => { if (document.activeElement !== inp) close(); }, 120); });

  // Telefon: ikona lupy w gornym pasku otwiera wyszukiwarke na calym ekranie.
  function showMobile() {
    document.body.classList.add('gs-open');
    inp.focus();
    if (inp.value.trim()) ask();
  }
  function hideMobile() { document.body.classList.remove('gs-open'); }
  const openBtn = document.getElementById('gs-open');
  if (openBtn) openBtn.addEventListener('click', showMobile);
  const cancel = document.getElementById('gs-cancel');
  if (cancel) cancel.addEventListener('click', () => { inp.value = ''; close(); hideMobile(); });

  function focusSearch() {
    if (mobile()) { showMobile(); return; }
    if (inp.getBoundingClientRect().bottom < 0) window.scrollTo({ top: 0 });
    inp.focus();
    inp.select();
  }
  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && (e.key === 'k' || e.key === 'K')) { e.preventDefault(); focusSearch(); return; }
    if (e.key === '/' && !e.ctrlKey && !e.metaKey && !e.altKey) {
      const t = e.target;
      const typing = t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
      if (!typing) { e.preventDefault(); focusSearch(); }
    }
  });

  // Po przelaczeniu firmy z wyszukiwarki: od razu wyniki w nowej firmie.
  let after = null;
  try { after = sessionStorage.getItem('gs-q'); sessionStorage.removeItem('gs-q'); } catch (e) { /* bez pamieci */ }
  if (after) { inp.value = after; if (mobile()) showMobile(); else { inp.focus(); ask(); } }
})();
