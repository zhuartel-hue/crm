// Adres w trzech polach (ulica, kod, miasto). window.sygAddr.fill(name, {street, postal, city}) wpisuje dane
// kontrahenta; kod pocztowy dostaje myslnik sam (8 9 6 0 0 -> 89-600), takze z klawiatury numerycznej iPhone'a.
(function () {
  function split(text) {
    const lines = String(text || '').split('\n').map((s) => s.trim()).filter(Boolean);
    const out = { street: '', postal: '', city: '' };
    for (let i = lines.length - 1; i >= 0; i--) {
      const m = lines[i].match(/^(.*?)(\d{2}-\d{3})\s*(.*)$/);
      if (m) {
        out.street = lines.slice(0, i).concat(m[1].replace(/[,\s]+$/, '') ? [m[1].replace(/[,\s]+$/, '')] : []).join(', ');
        out.postal = m[2]; out.city = m[3] || lines[i + 1] || '';
        return out;
      }
    }
    out.street = lines[0] || ''; out.city = lines.slice(1).join(', ');
    return out;
  }
  function fill(name, a, country) {
    if (typeof a === 'string') a = split(a);
    ['street', 'postal', 'city'].forEach((k) => {
      const el = document.getElementById(name + '_' + k);
      if (el) el.value = (a && a[k]) || '';
    });
    const wrap = document.querySelector('[data-addr="' + name + '"]');
    const cf = wrap && wrap.dataset.countryField ? document.getElementById(wrap.dataset.countryField) : null;
    const cc = String(country || (a && a.country) || 'PL').toUpperCase();
    if (cf) {
      if (![...cf.options].some((o) => o.value === cc)) cf.add(new Option(cc, cc));
      cf.value = cc;
    }
    const box = wrap && wrap.querySelector('.addr-warn');
    if (box) box.remove();
  }
  document.addEventListener('input', (e) => {
    const el = e.target;
    if (!el.matches || !el.matches('[data-postal]')) return;
    if (/^\d{3,5}$/.test(el.value)) el.value = el.value.slice(0, 2) + '-' + el.value.slice(2);
  });
  window.sygAddr = { split, fill };
})();
