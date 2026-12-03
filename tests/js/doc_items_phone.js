// Pozycje dokumentu na telefonie (390 px, dotyk). Wlasciciel/panel testowy 3.12.2026: dlugi kod zwezal nazwe prawie
// do zera, a podpowiedz „Brak takiego produktu” zaslaniala cene; tapniecie w cene dopisywalo tekst do nazwy.
// Uzycie: node doc_items_phone.js <adres> <haslo> <sciezka formularza,...> <katalog zrzutow>
const { chromium, devices } = require('playwright');
(async () => {
  const [base, password, paths, shots] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const ctx = await b.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
  const p = await ctx.newPage();
  const errors = []; p.on('pageerror', e => errors.push(e.message));
  await p.goto(base + '/login');
  await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
  await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
  const out = { errors, pages: [] };
  for (const path of paths.split(',')) {
    await p.goto(base + path); await p.waitForTimeout(300);
    const r = { path };
    // 1. szerokosc pola nazwy w kazdym wierszu z kodem
    r.rows = await p.evaluate(() => [...document.querySelectorAll('#items .item')].map((it) => {
      const n = it.querySelector('[name=item_name]'), c = it.querySelector('.di-code');
      return { name: n.value, nameW: Math.round(n.getBoundingClientRect().width),
               code: c ? c.textContent : '', codeW: c ? Math.round(c.getBoundingClientRect().width) : 0,
               rowW: Math.round(it.querySelector('.di-name').getBoundingClientRect().width) };
    }));
    r.scrollW = await p.evaluate(() => document.documentElement.scrollWidth);
    await p.locator('.di').scrollIntoViewIfNeeded(); await p.screenshot({ path: `${shots}/${path.replace(/\W+/g, '-')}-1-pozycje.png` });
    // 2. nieznany produkt w pustym wierszu, potem tapniecie w cene tego wiersza
    const n1 = await p.locator('#items .item').count();
    const row = p.locator('#items .item').nth(n1 - 1);
    const name = row.locator('[name=item_name]');
    await name.tap(); await name.type('Xqz nieznany towar', { delay: 5 }); await p.waitForTimeout(150);
    r.listAfterUnknown = await p.evaluate(() => { const l = document.querySelector('.pp-list'); return !!l && !l.hidden && l.getBoundingClientRect().height > 0; });
    await p.screenshot({ path: `${shots}/${path.replace(/\W+/g, '-')}-2-nieznany.png` });
    const price = row.locator('[data-p=net]');
    try { await price.tap({ timeout: 3000 }); } catch (e) { r.priceTapBlocked = true; await price.tap({ force: true }); }
    await p.keyboard.type('50'); await p.waitForTimeout(150);
    r.afterPriceTap = await row.evaluate((it) => ({ name: it.querySelector('[name=item_name]').value,
      price: it.querySelector('[data-p=net]').value, focus: document.activeElement.getAttribute('data-p') }));
    // 3. znany produkt: lista jest, tapniecie w inne pole zamyka ja i przenosi kursor
    const n2 = await p.locator('#items .item').count();
    const row2 = p.locator('#items .item').nth(n2 - 1);
    const name2 = row2.locator('[name=item_name]');
    await name2.tap(); await name2.type('kab', { delay: 5 }); await p.waitForTimeout(150);
    r.listKnown = await p.evaluate(() => { const l = document.querySelector('.pp-list'); return !!l && !l.hidden; });
    await p.locator('h1').tap(); await p.waitForTimeout(150);
    r.listAfterTapOutside = await p.evaluate(() => { const l = document.querySelector('.pp-list'); return !!l && !l.hidden; });
    await p.screenshot({ path: `${shots}/${path.replace(/\W+/g, '-')}-3-po-tapnieciu.png` });
    out.pages.push(r);
  }
  console.log(JSON.stringify(out));
  await b.close();
})();
