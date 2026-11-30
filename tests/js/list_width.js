// Pomiar list w prawdziwej przegladarce: czy tabela wypelnia karte (szerokosc okna) i nic nie wystaje.
// Uzycie: node list_width.js <adres> <haslo> <sciezka,sciezka> <szerokosc,szerokosc>; wynik JSON na stdout.
const { chromium } = require('playwright');
(async () => {
  const [base, password, paths, widths] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const p = await (await b.newContext({ viewport: { width: 1400, height: 900 } })).newPage();
  await p.goto(base + '/login');
  await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
  await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
  const out = [];
  for (const path of paths.split(',')) for (const w of widths.split(',').map(Number)) {
    await p.setViewportSize({ width: w, height: 900 });
    await p.goto(base + path); await p.waitForTimeout(800);
    out.push(Object.assign({ path, w }, await p.evaluate(() => {
      const card = document.querySelector('.card.tbl'), t = card.querySelector('table'), r = card.getBoundingClientRect();
      const cells = [...t.rows[0].cells].filter(c => c.getBoundingClientRect().width > 0);
      return { card: Math.round(r.width), table: Math.round(t.getBoundingClientRect().width),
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
