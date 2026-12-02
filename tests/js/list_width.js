// Pomiar list w prawdziwej przegladarce: czy tabela wypelnia karte (szerokosc okna) i nic nie wystaje.
// Uzycie: node list_width.js <adres> <haslo> <sciezka,sciezka> <szerokosc,szerokosc> [szerokosci-JSON];
// z piatym argumentem kazda lista dostaje najpierw STARY zapis szerokosci (bez "v": 2), jak u uzytkownikow sprzed v7.
// Wynik JSON na stdout.
const { chromium } = require('playwright');
(async () => {
  const [base, password, paths, widths, legacy] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const p = await (await b.newContext({ viewport: { width: 1400, height: 900 } })).newPage();
  await p.goto(base + '/login');
  await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
  await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
  const out = [];
  for (const path of paths.split(',')) for (const w of widths.split(',').map(Number)) {
    if (legacy && w === Number(widths.split(',')[0])) {
      await p.goto(base + path);
      const n = await p.evaluate(() => { const t = document.querySelector('.card.tbl > table'); return t && t.rows[0] ? t.rows[0].cells.length : 0; });
      const all = JSON.parse(legacy), ws = {}; for (let i = 0; i < n; i++) ws[i] = all[i % all.length];
      await p.evaluate(([t, n, ws]) => fetch('/ustawienia/kolumny', { method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ t, order: [...Array(n).keys()], widths: ws }) }), [path + '#0', n, ws]);
    }
    await p.setViewportSize({ width: w, height: 900 });
    await p.goto(base + path); await p.waitForTimeout(800);
    out.push(Object.assign({ path, w }, await p.evaluate(() => {
      const t = document.querySelector('.card.tbl > table');
      if (!t) return { missing: true };
      const card = t.parentElement, r = card.getBoundingClientRect();
      const cells = [...t.rows[0].cells].filter(c => c.getBoundingClientRect().width > 0);
      const cuts = [...t.querySelectorAll('td.cut')].map(c => c.getBoundingClientRect().width).filter(x => x > 0);
      return { card: Math.round(r.width), table: Math.round(t.getBoundingClientRect().width),
               scroll: card.scrollWidth - card.clientWidth,              // > 0 = karta przewija sie w bok
               cut: cuts.length ? Math.round(Math.min(...cuts)) : null,  // najwezsza kolumna z nazwa/tytulem
               overflow: Math.round(cells[cells.length - 1].getBoundingClientRect().right - r.right),
               // uciete kwoty, daty, statusy (poza kolumna z nazwa, ktora celowo konczy sie wielokropkiem)
               truncated: [...t.querySelectorAll('td')].filter(c => c.getBoundingClientRect().width > 0
                 && !c.classList.contains('cut') && (() => {
                   const st = getComputedStyle(c), rg = document.createRange(); rg.selectNodeContents(c);
                   return rg.getBoundingClientRect().width > c.clientWidth - parseFloat(st.paddingLeft) - parseFloat(st.paddingRight) + 0.5;
                 })()).map(c => c.textContent.trim()) };
    })));
  }
  console.log(JSON.stringify(out));
  await b.close();
})().catch(e => { console.error(e); process.exit(2); });
