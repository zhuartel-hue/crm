/* Przycisk „Popraw tekst” w nowej wiadomosci (app/ai_text.py). Wysyla tresc bez podpisu osoby ([data-podpis])
   i bez tego, co pod nim; poprawiony tekst wstawia w edytor, a „Cofnij poprawkę” przywraca poprzedni.
   Niczego nie wysyla ani nie zapisuje. */
(function () {
  'use strict';
  const btn = document.getElementById('aifix'), ta = document.getElementById('c-body');
  if (!btn || !ta) return;
  const note = document.getElementById('aifix-note'), msg = document.getElementById('aifix-msg');
  const undo = document.getElementById('aifix-undo'), left = document.getElementById('aifix-left');
  let before = null, putting = false;
  const current = () => ta.value;
  const put = (v) => {
    putting = true;
    if (ta._hed) ta._hed.set(v); else ta.value = v;
    ta.dispatchEvent(new Event('input', { bubbles: true }));
    putting = false;
  };
  // Po wlasnych zmianach uzytkownika „Cofnij” by je skasowal, wiec chowamy przycisk.
  ta.addEventListener('input', () => { if (!putting && before !== null) { before = null; undo.hidden = true; } });
  function split(html) {
    // Glowna tresc i reszta od podpisu osoby w dol (podpis, stopka) - reszta wraca bez zmian.
    const box = document.createElement('div'); box.innerHTML = html;
    let sig = box.querySelector('[data-podpis]');
    if (!sig) return [html, ''];
    while (sig.parentNode !== box) sig = sig.parentNode;
    const tail = document.createElement('div');
    while (sig) { const next = sig.nextSibling; tail.appendChild(sig); sig = next; }
    let main = box.innerHTML;
    // <br><br> przed podpisem zostaje z podpisem, zeby odstep sie nie zmienial.
    const m = main.match(/((?:<br\s*\/?>|\s|&nbsp;)*)$/i);
    const gap = m ? m[1] : '';
    if (gap) main = main.slice(0, main.length - gap.length);
    return [main, gap + tail.innerHTML];
  }
  // Obrazki wklejone w tresc (data:, nawet kilka MB) nie ida do AI: w ich miejscu krotki znacznik, potem wracaja.
  let imgs = [];
  const hide = (h) => { imgs = []; return h.replace(/src="(data:image\/[^"]+)"/g, (m, d) => { imgs.push(d); return 'src="sg-img:' + (imgs.length - 1) + '"'; }); };
  const unhide = (h) => h.replace(/src="sg-img:(\d+)"/g, (m, i) => 'src="' + (imgs[+i] || '') + '"');
  function show(text, ok) {
    note.hidden = false; note.classList.toggle('err', !ok); msg.textContent = text; undo.hidden = !ok;
  }
  btn.addEventListener('click', async () => {
    const all = current(), parts = split(all);
    btn.disabled = true; const label = btn.textContent; btn.textContent = 'Poprawiam…';
    try {
      const r = await fetch('/poczta/popraw-tekst', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ html: hide(parts[0]) }),
      });
      const j = r.ok ? await r.json() : { ok: false, error: 'Nie udało się poprawić tekstu (błąd ' + r.status + ').' };
      if (j.ok) {
        before = all;
        put(unhide(j.html) + parts[1]);
        show('Tekst poprawiony przez AI. Przeczytaj go przed wysłaniem.', true);
      } else {
        show(j.error || 'Nie udało się poprawić tekstu.', false);
      }
      if (typeof j.left === 'number' && left) left.textContent = 'zostało ' + j.left + ' w tym miesiącu';
    } catch (e) {
      show('Brak połączenia. Spróbuj ponownie.', false);
    }
    btn.disabled = false; btn.textContent = label;
  });
  undo.addEventListener('click', () => {
    if (before === null) return;
    put(before); before = null;
    show('Przywrócono tekst sprzed poprawki.', true); undo.hidden = true;
  });
})();
