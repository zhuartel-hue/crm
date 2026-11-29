// Pole "Klient" / "Nabywca" / "Odbiorca" podpowiada kontrahentow z bazy w trakcie pisania (jak wyszukiwarka
// kontrahenta). Wybor ustawia "Kontrahent z bazy" (select o id z data-client) i wysyla "change", wiec formularz
// sam uzupelnia adres, e-mail, NIP. Gdy nazwa zostanie zmieniona recznie, dokument przestaje byc powiazany
// z poprzednim kontrahentem (inaczej trafilby na zla karte kontrahenta).
(function () {
  const norm = (s) => (s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/ł/g, 'l')
    .replace(/[-\s]+/g, ' ');
  document.querySelectorAll('input[data-client]').forEach((inp) => {
    const sel = document.getElementById(inp.dataset.client);
    if (!sel) return;
    const opts = [...sel.options].filter((o) => o.value).map((o) => ({
      value: o.value, label: o.textContent.trim(), name: o.dataset.name || o.textContent.trim(),
      key: norm(o.textContent + ' ' + (o.dataset.search || '')),
      digits: (o.textContent + ' ' + (o.dataset.search || '')).replace(/\D/g, ''),
    }));
    if (!opts.length) return;
    inp.setAttribute('autocomplete', 'off');
    const holder = inp.parentNode;
    holder.style.position = 'relative';
    const list = document.createElement('div');
    list.className = 'picker-list';
    list.hidden = true;
    inp.after(list);
    let found = [], active = -1, linked = sel.value ? inp.value : null;
    const pickerInput = () => { const w = sel.nextElementSibling; return w && w.classList.contains('picker') ? w.querySelector('input') : null; };

    function choose(o) {
      sel.value = o.value;
      sel.dispatchEvent(new Event('change', { bubbles: true }));
      if (!inp.value) inp.value = o.name;
      linked = inp.value;
      const pi = pickerInput();
      if (pi) pi.value = o.label;
      list.hidden = true;
    }
    function render() {
      const q = norm(inp.value).trim(), words = q.split(' ').filter(Boolean), qd = inp.value.replace(/\D/g, '');
      found = q.length < 2 ? [] : opts.filter((o) => words.every((w) => o.key.includes(w)) || (qd.length >= 3 && o.digits.includes(qd))).slice(0, 12);
      list.innerHTML = '';
      found.forEach((o, i) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.textContent = o.label;
        b.className = i === active ? 'on' : '';
        b.addEventListener('mousedown', (e) => { e.preventDefault(); choose(o); });
        list.append(b);
      });
      list.hidden = !found.length;
    }
    inp.addEventListener('input', (e) => {
      if (!e.isTrusted) return;
      active = -1;
      if (sel.value && linked !== null && inp.value !== linked) {
        sel.value = '';
        sel.dispatchEvent(new Event('change', { bubbles: true }));
        const pi = pickerInput();
        if (pi) pi.value = '';
        linked = null;
      }
      render();
    });
    sel.addEventListener('change', () => { if (sel.value) linked = inp.value; });
    inp.addEventListener('blur', () => { list.hidden = true; });
    inp.addEventListener('keydown', (e) => {
      if (list.hidden || !found.length) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        active = (active + (e.key === 'ArrowDown' ? 1 : found.length - 1)) % found.length;
        render();
      } else if (e.key === 'Enter') {
        e.preventDefault();
        choose(found[Math.max(active, 0)]);
      } else if (e.key === 'Escape') {
        list.hidden = true;
      }
    });
  });
})();
