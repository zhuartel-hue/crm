// Jedna wspolna wyszukiwarka zamiast rozwijanej listy (zasada wlasciciela: kazde pole wyboru dziala jak pole
// produktu: wpisujesz fragment, od razu widzisz podpowiedzi, bez znaczenia wielkosc liter i polskie znaki).
// Kazdy <select> dostaje pole tekstowe z lista; wybor ustawia ukryty select i wysyla "change", wiec reszta
// formularza (i onchange="this.form.submit()") dziala jak dawniej. Wyjatki: multiple, size, data-native.
// - select[name=contractor_id]: szukanie po nazwie, NIP albo miescie, lista dopiero po wpisaniu.
// - select.searchable: maly wariant (np. status w tabeli).
// - pozostale: po kliknieciu pokazuje wszystkie opcje, wpisywanie zaweza.
// - data-rank: wyniki zaczynajace sie od wpisanych liter na gorze; data-empty: wlasny tekst, gdy nic nie pasuje.
(function () {
  const norm = s => (s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/ł/g, 'l')
    .replace(/[-\s]+/g, ' ');
  const SEL = 'select:not([multiple]):not([size]):not([data-native])';
  function init(root) {
  (root || document).querySelectorAll(SEL).forEach(sel => {
    if (sel.dataset.picker || sel.closest('.picker')) return;
    sel.dataset.picker = '1';
    const contractor = (sel.name === 'contractor_id' || 'kontrahent' in sel.dataset) && !sel.classList.contains('searchable');
    const all = !contractor;
    const small = sel.classList.contains('searchable');
    const opts = () => [...sel.options].filter(o => o.value || (all && o.textContent.trim())).map(o => ({
      value: o.value, label: o.textContent.trim(), key: norm(o.textContent + ' ' + (o.dataset.search || '') + ' ' + (o.dataset.short || '')),
      digits: (o.textContent + ' ' + (o.dataset.search || '')).replace(/\D/g, ''), disabled: o.disabled
    })).filter(o => !o.disabled);
    const empty = sel.querySelector('option[value=""]');
    const wrap = document.createElement('div');
    wrap.className = 'picker' + (small ? ' picker-sm' : ' picker-all');
    if (sel.getAttribute('style')) wrap.setAttribute('style', sel.getAttribute('style'));
    const input = document.createElement('input');
    input.type = 'search';
    input.autocomplete = 'off';
    input.placeholder = sel.dataset.placeholder || (contractor ? 'wpisz nazwę, NIP albo miasto' : 'wybierz albo wpisz, aby wyszukać');
    input.setAttribute('aria-label', sel.getAttribute('aria-label') || (sel.labels && sel.labels[0] ? sel.labels[0].textContent.trim() : 'Wybierz'));
    if (!contractor) sel.classList.forEach(c => c !== 'searchable' && input.classList.add(c));
    if (sel.id && sel.labels && sel.labels.length) { sel.labels.forEach(l => l.htmlFor = (input.id = sel.id + '-q')); }
    if (sel.required) { input.required = true; sel.required = false; }
    if (sel.disabled) input.disabled = true;
    const list = document.createElement('div');
    list.className = 'picker-list';
    list.hidden = true;
    wrap.append(input, list);
    sel.hidden = true;
    sel.after(wrap);
    const current = () => opts().find(o => o.value === sel.value && o.value);
    const ph = input.placeholder;
    const show = () => {
      const o = [...sel.options].find(x => x.value === sel.value);
      if (o && o.value) { input.value = o.textContent.trim(); input.placeholder = ph; }
      else { input.value = ''; input.placeholder = (o && o.textContent.trim()) || ph; }
    };
    show();
    sel.addEventListener('change', show);
    let items = [], active = -1;
    const choose = o => {
      const v = o ? o.value : '';
      if (sel.value !== v) { sel.value = v; sel.dispatchEvent(new Event('change', { bubbles: true })); }
      show();
      list.hidden = true;
    };
    const render = () => {
      const q = norm(input.value).trim();
      const words = q.split(' ').filter(Boolean);
      // Telefon wpisany z +48 / 0048 znajduje tez numer zapisany bez prefiksu (i odwrotnie dziala samo).
      const qd0 = input.value.replace(/\D/g, ''), qd = qd0.length > 9 ? qd0.replace(/^(00)?48/, '') : qd0;
      const os = opts();
      items = !q ? (all ? os : []) : os.filter(o => words.every(w => o.key.includes(w)) || (qd.length >= 3 && (o.digits.includes(qd) || o.digits.includes(qd0))));
      if (q && 'rank' in sel.dataset) {  // data-rank: najpierw nazwy zaczynajace sie od wpisanych liter, potem slowa
        const lab = o => norm(o.label), w0 = words[0] || '';
        const score = o => lab(o).startsWith(q) ? 0 : lab(o).split(' ').some(w => w.startsWith(w0)) ? 1 : 2;
        items = items.map((o, i) => [score(o), i, o]).sort((a, b) => a[0] - b[0] || a[1] - b[1]).map(x => x[2]);
      }
      items = items.slice(0, all ? 100 : 15);
      list.innerHTML = '';
      items.forEach((o, i) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.textContent = o.label;
        b.className = (i === active ? 'on' : '') + (o.value === sel.value ? ' cur' : '');
        b.addEventListener('mousedown', e => { e.preventDefault(); choose(o); });
        list.append(b);
      });
      if (q && !items.length && 'emptyAction' in sel.dataset) {
        // data-empty-action: brak wyniku = przycisk (np. „+ Nowa klientka” z wpisanym tekstem), zdarzenie picker:empty
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'picker-add';
        b.textContent = sel.dataset.empty || 'Dodaj';
        b.addEventListener('mousedown', e => {
          e.preventDefault();
          const typed = input.value;
          list.hidden = true;
          input.blur();
          sel.dispatchEvent(new CustomEvent('picker:empty', { detail: { q: typed } }));
        });
        list.append(b);
      } else if (q && !items.length) {
        const p = document.createElement('div');
        p.className = 'muted';
        p.textContent = sel.dataset.empty || all ? sel.dataset.empty || 'Brak takiej pozycji.' : 'Nie ma w bazie: ' + (empty ? 'wpisz dane ręcznie poniżej albo pobierz po NIP.' : 'dodaj go w Kontrahentach.');
        list.append(p);
      }
      list.hidden = !q && !all;
      if (!list.hidden) {  // lista przypieta do okna: nie chowa sie w tabeli z przewijaniem ani w karcie
        const r = input.getBoundingClientRect();
        Object.assign(list.style, { position: 'fixed', left: r.left + 'px', top: (r.bottom + 2) + 'px',
          width: Math.max(220, r.width) + 'px', right: 'auto',
          maxHeight: Math.max(160, Math.min(320, window.innerHeight - r.bottom - 12)) + 'px' });
      }
    };
    input.addEventListener('input', () => {
      active = -1;
      if (!input.value.trim() && sel.value && !all) choose(null);
      render();
    });
    input.addEventListener('focus', () => { if (all) { input.dataset.prev = input.value; input.value = ''; render(); } else if (current()) input.select(); });
    input.addEventListener('blur', () => { list.hidden = true; show(); });
    // Lista zamyka sie tylko na dotkniecie poza nia (nie przy przewijaniu: na telefonie klawiatura przewija strone).
    document.addEventListener('pointerdown', e => { if (!list.hidden && !wrap.contains(e.target)) input.blur(); }, true);
    input.addEventListener('keydown', e => {
      if (e.key === 'ArrowDown' && list.hidden && all) { render(); }
      if (list.hidden || !items.length) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        active = (active + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length;
        render();
      } else if (e.key === 'Enter') {
        e.preventDefault();
        choose(items[Math.max(active, 0)]);
      } else if (e.key === 'Escape') {
        list.hidden = true;
      }
    });
  });
  }
  // Wiersz skopiowany cloneNode niesie martwa kopie pola wyszukiwania (bez obslugi): usun ja i zbuduj od nowa.
  function refresh(root) {
    root.querySelectorAll('.picker').forEach(w => w.remove());
    root.querySelectorAll('select[data-picker]').forEach(s => { delete s.dataset.picker; s.hidden = false; });
    init(root);
  }
  window.sygnavoPicker = init;
  window.sygnavoPickerRefresh = refresh;
  init();
})();
