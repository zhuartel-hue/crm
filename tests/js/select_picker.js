// Kazda lista rozwijana to pole z wyszukiwaniem (picker.js). Przechodzi po stronach programu (podane adresy i po jednym
// linku z kazdego wzoru adresu), na kazdej szuka <select> bez pickera. Potem widok faktury: "logo firmy" i "Forma"
// we Wplatach - wpisywanie bez polskich znakow, wybor, zapis.
// Uzycie: node select_picker.js <adres> <haslo> <id faktury> <sciezka>...
const { chromium } = require('playwright');
(async () => {
  const [base, password, iid, ...start] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const p = await (await b.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
  const errors = [];
  p.on('pageerror', e => errors.push(p.url().replace(base, '') + ': ' + e.message));
  await p.goto(base + '/login');
  await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
  await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
  const seen = new Set(), pat = new Set(), queue = [`/faktury/${iid}`, ...start], bad = [];
  const key = u => u.replace(/\/\d+/g, '/N').replace(/\?.*/, '');
  const skip = /\.(pdf|xml|csv|png|jpg)|\/pdf|\/xml|\/csv|wyloguj|logout|usun|\/plik|\/zalacznik|\/obraz|\/html$/;
  while (queue.length && seen.size < 400) {
    const u = queue.shift();
    if (seen.has(u)) continue;
    seen.add(u);
    let r;
    try { r = await p.goto(base + u, { timeout: 15000 }); } catch (e) { continue; }
    if (!r || !(r.headers()['content-type'] || '').includes('html')) continue;
    const res = await p.evaluate(() => ({
      bad: [...document.querySelectorAll('select')].filter(s => !s.dataset.picker && !s.closest('.picker'))
        .map(s => s.name || s.id || s.getAttribute('aria-label') || '?'),
      links: [...document.querySelectorAll('a[href^="/"]')].map(a => a.getAttribute('href').split('#')[0]),
    }));
    if (res.bad.length) bad.push([p.url().replace(base, ''), res.bad]);
    for (const h of res.links) {
      if (skip.test(h)) continue;
      const k = key(h);
      if (!pat.has(k)) { pat.add(k); queue.push(h); }
    }
  }
  const invoice = {};
  const field = async (name) => {
    const sel = p.locator(`select[name=${name}]`), input = p.locator(`select[name=${name}] + .picker input`);
    return { sel, input, isPicker: await input.count() === 1, selectVisible: await sel.isVisible() };
  };
  await p.goto(base + `/faktury/${iid}`);
  // logo firmy
  let f = await field('brand_id');
  invoice.logo = { isPicker: f.isPicker, selectVisible: f.selectVisible };
  await f.input.click(); await f.input.fill('zolt');
  invoice.logo.found = await p.locator('select[name=brand_id] + .picker .picker-list button').allTextContents();
  await Promise.all([p.waitForNavigation(), p.locator('select[name=brand_id] + .picker .picker-list button').first().dispatchEvent('mousedown')]);
  invoice.logo.after = await p.locator('select[name=brand_id] + .picker input').inputValue();
  // Forma wplaty
  f = await field('method');
  if (!(await f.input.isVisible())) await p.locator('summary', { hasText: 'Dodaj wpłatę' }).click();
  invoice.forma = { isPicker: f.isPicker, selectVisible: await f.sel.isVisible(), default: await f.input.inputValue() };
  await f.input.click(); await f.input.fill('GOTOW');
  invoice.forma.found = await p.locator('select[name=method] + .picker .picker-list button').allTextContents();
  await p.keyboard.press('Enter');
  invoice.forma.value = await f.sel.inputValue();
  invoice.forma.shown = await f.input.inputValue();
  await p.fill('input[name=amount]', '10,00');
  await Promise.all([p.waitForNavigation(), p.click('text=Zapisz wpłatę')]);
  console.log(JSON.stringify({ visited: seen.size, bad, errors, invoice }));
  await b.close();
})();
