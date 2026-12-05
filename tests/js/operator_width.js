// Panel Sygnavo w prawdziwej przegladarce: kazda tabela miesci sie w oknie (1024/1280/1920 i telefon), takze przy
// najwiekszych literach; strona nie przewija sie w bok; kwoty, daty i statusy nie sa uciete (nazwy: "…" + dymek).
// Uzycie: node operator_width.js <adres> <sciezka,sciezka>. Wynik JSON na stdout.
const { chromium, devices } = require('playwright');
(async () => {
  const [base, paths] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const out = [];
  const sizes = [['1024', { viewport: { width: 1024, height: 900 } }], ['1280', { viewport: { width: 1280, height: 900 } }],
    ['1920', { viewport: { width: 1920, height: 1000 } }], ['iphone', { ...devices['iPhone 13'] }]];
  for (const [name, opts] of sizes) {
    const ctx = await b.newContext(opts);
    const p = await ctx.newPage();
    await p.goto(base + '/login');
    await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', 'test-haslo');
    await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
    for (const fs of ['standard', 'najwieksza']) {
      await p.request.post(base + '/konto/litery', { form: { size: fs } });
      for (const path of paths.split(',')) {
        await p.goto(base + path, { waitUntil: 'networkidle' });
        await p.waitForTimeout(300);
        out.push(Object.assign({ path, size: name, fs }, await p.evaluate(() => {
          const de = document.documentElement;
          const tables = [...document.querySelectorAll('.card.tbl > table, .tbl-wrap > table')].map(t => {
            const card = t.parentElement, r = card.getBoundingClientRect();
            return { test: t.dataset.testid || t.className, card: Math.round(r.width), table: Math.round(t.getBoundingClientRect().width),
              scroll: card.classList.contains('tbl-wrap') ? 0 : card.scrollWidth - card.clientWidth,
              truncated: [...t.querySelectorAll('td')].filter(c => c.getBoundingClientRect().width > 0 && !c.classList.contains('cut')
                && getComputedStyle(c).whiteSpace === 'nowrap' && (() => {
                  const st = getComputedStyle(c), rg = document.createRange(); rg.selectNodeContents(c);
                  return rg.getBoundingClientRect().width > c.clientWidth - parseFloat(st.paddingLeft) - parseFloat(st.paddingRight) + 0.5;
                })()).map(c => c.textContent.trim()) };
          });
          return { page: de.scrollWidth - de.clientWidth, tables };
        })));
      }
    }
    await p.request.post(base + '/konto/litery', { form: { size: 'standard' } });
    await ctx.close();
  }
  console.log(JSON.stringify(out));
  await b.close();
})().catch(e => { console.error(e); process.exit(2); });
