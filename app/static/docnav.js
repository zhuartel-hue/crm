// Pasek nawigacji dokumentu (_doc_nav.html, wlasciciel 3.12.2026 wariant 2).
// 1) Kazda zwykla strona (lista, karta kontrahenta, szukanie...) zapamietuje sie przy wyjsciu jako „skad przyszedl”.
// 2) Na dokumencie „← Wróć” prowadzi tam (z filtrami i zakladka karty); bez zapamietanej strony: zakladka kontrahenta albo lista.
// 3) Formularz z niezapisanymi zmianami: przed wyjsciem z paska pytanie „Zapisz i wyjdź / Wyjdź bez zapisu / Zostań”.
(function () {
  var KEY = 'syg.back', AFTER = 'syg.after';
  function get(k) { try { return JSON.parse(sessionStorage.getItem(k) || 'null'); } catch (e) { return null; } }
  function put(k, v) { try { if (v === null) sessionStorage.removeItem(k); else sessionStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }

  // Po „Zapisz i wyjdź”: zapis sie udal (serwer przekierowal) -> idz tam, gdzie mial isc. Blad zapisu -> zostan przy formularzu.
  var after = get(AFTER);
  if (after) {
    put(AFTER, null);
    var nav = performance.getEntriesByType && performance.getEntriesByType('navigation')[0];
    if (after.t && Date.now() - after.t < 120000 && nav && nav.redirectCount > 0 && /^\/(?!\/)/.test(after.to || '')) {
      location.replace(after.to);
      return;
    }
  }

  var bar = document.getElementById('docnav');
  if (!bar) {
    if (/^\/(login|logout|rejestracja)/.test(location.pathname)) return;
    var remember = function () {
      var h1 = document.querySelector('main h1, h1'), on = document.querySelector('#ktabs a.on');
      var label = (h1 ? h1.textContent : document.title).replace(/\s+/g, ' ').trim().slice(0, 80);
      if (on) label += ' › ' + on.textContent.replace(/\s*\(\d+\+?\)\s*$/, '').trim();
      put(KEY, { url: location.pathname + location.search + location.hash, label: label });
    };
    document.addEventListener('click', function (e) { if (e.target.closest && e.target.closest('a[href]')) remember(); }, true);
    window.addEventListener('pagehide', remember);
    return;
  }

  var back = document.getElementById('dn-back'), prev = get(KEY);
  // Karta INNEGO kontrahenta nie jest powrotem z tego dokumentu (sciezka pokazuje jego kontrahenta): wtedy zakladka
  // kontrahenta dokumentu. Lista, szukanie, Start albo karta tego samego kontrahenta: tam, skad przyszedl.
  var card = bar.getAttribute('data-card') || '', m = prev && /^\/kontrahenci\/\d+(?=[#?]|$)/.exec(prev.url || '');
  if (card && m && m[0] !== card) prev = null;
  if (bar.hasAttribute('data-fixed')) prev = null;  // podstrona sekcji: zawsze do jej strony glownej
  if (back && prev && /^\/(?!\/)/.test(prev.url || '') && prev.url.split('#')[0] !== location.pathname + location.search) {
    back.href = prev.url;
    back.title = 'Wróć do: ' + (prev.label || prev.url);
    back.textContent = '← Wróć';
  }

  // Niezapisane zmiany w formularzu dokumentu
  var form = document.querySelector('form[data-dn-form]');
  if (!form) return;
  var dirty = false;
  function mark(e) { if (e.isTrusted) dirty = true; }
  form.addEventListener('input', mark, true);
  form.addEventListener('change', mark, true);
  form.addEventListener('submit', function () { dirty = false; });
  var saveBtn = form.querySelector('[data-dn-save]');

  var dlg = null, target = '';
  function dialog() {
    if (dlg) return dlg;
    dlg = document.createElement('dialog');
    dlg.className = 'dn-dlg';
    dlg.innerHTML = '<h3>Niezapisane zmiany</h3><p class="dn-q"></p><div class="row">' +
      (saveBtn ? '<button type="button" class="btn small primary" data-a="save"></button>' : '') +
      '<button type="button" class="btn small danger" data-a="leave">Wyjdź bez zapisu</button>' +
      '<button type="button" class="btn small" data-a="stay">Zostań</button></div>';
    var s = dlg.querySelector('[data-a=save]');
    if (s) s.textContent = saveBtn.textContent.replace(/\s+/g, ' ').trim() + ' i wyjdź';
    dlg.addEventListener('click', function (e) {
      var b = e.target.closest('button[data-a]');
      if (!b) { if (e.target === dlg) dlg.close(); return; }
      var a = b.dataset.a;
      dlg.close();
      if (a === 'leave') { dirty = false; location.href = target; }
      else if (a === 'save') {
        put(AFTER, { to: target, t: Date.now() });
        if (form.requestSubmit) form.requestSubmit(saveBtn); else saveBtn.click();
        // walidacja przegladarki zatrzymala wysylke (np. puste wymagane pole): zostajemy, bez przekierowania
        if (!saveBtn.formNoValidate) setTimeout(function () { if (!form.checkValidity()) put(AFTER, null); }, 0);
      }
    });
    document.body.appendChild(dlg);
    return dlg;
  }
  bar.addEventListener('click', function (e) {
    var a = e.target.closest('a[href]');
    if (!a || !dirty || e.ctrlKey || e.metaKey || e.shiftKey || a.target === '_blank') return;
    e.preventDefault();
    target = a.getAttribute('href');
    var d = dialog(), label = a === back ? (back.title || '').replace(/^Wróć do:\s*/, '') : a.textContent.trim();
    d.querySelector('.dn-q').textContent = 'Masz zmiany, których jeszcze nie zapisano. Co zrobić przed przejściem do „' + label + '”?';
    d.showModal();
  });
})();
