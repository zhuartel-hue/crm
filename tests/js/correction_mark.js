// Znacznik "K" przy numerze faktury z korekta (3.12.2026): lista faktur (komputer jasny, ciemny, iPhone), podpowiedz,
// klik prowadzi do korekty, sortowanie i uchwyty szerokosci kolumn dzialaja dalej, karta kontrahenta ma ten sam znacznik.
// Uzycie: node correction_mark.js <adres> <haslo> <id faktury z korekta> <id korekty> <id kontrahenta> <katalog zrzutow>
const { chromium, devices } = require('playwright');
(async () => {
  const [base, password, invId, corrId, cid, dir] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const errors = [];
  const page = async (opts) => {
    const ctx = await b.newContext(opts);
    const p = await ctx.newPage(); p.on('pageerror', e => errors.push(e.message));
    await p.goto(base + '/login');
    await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
    await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
    return p;
  };
  const measure = async (p) => { await p.waitForSelector('table.one-line .col-grip', { state: 'attached' }).catch(() => {}); return p.evaluate((id) => {
    const rows = [...document.querySelectorAll('table.one-line tr')].filter(t => t.querySelector('td a[href^="/faktury/"]'));
    const tr = rows.find(t => t.querySelector(`td:first-child > a[href="/faktury/${id}"]`));
    const k = tr && tr.querySelector('a.kor-k');
    const cs = k && getComputedStyle(k);
    const r = k && k.getBoundingClientRect(), n = tr && tr.querySelector('td:first-child > a').getBoundingClientRect();
    const table = document.querySelector('table.one-line'), card = table.closest('.card');
    return {
      heights: rows.map(t => [t.getBoundingClientRect().height, !!t.querySelector('a.kor-k'), t.querySelector('td:first-child > a').textContent]),
      marks: rows.filter(t => t.querySelector('a.kor-k')).length,
      k: k ? { text: k.textContent, href: k.getAttribute('href'), title: k.title, bg: cs.backgroundColor, color: cs.color,
               sameLine: Math.abs((r.top + r.bottom) / 2 - (n.top + n.bottom) / 2) < 4, visible: r.width > 6 && r.height > 8 } : null,
      order: rows.map(t => t.querySelector('td:first-child > a').textContent),
      grips: document.querySelectorAll('table.one-line .col-grip').length,
      overflow: table.getBoundingClientRect().width > card.getBoundingClientRect().width + 1,
      // szerokosc tabeli z K i bez K (K schowane na chwile): znacznik nie poszerza tabeli
      width: table.getBoundingClientRect().width,
      widthNoK: (() => { document.querySelectorAll('a.kor-k').forEach(x => x.style.display = 'none');
                         const w = table.getBoundingClientRect().width;
                         document.querySelectorAll('a.kor-k').forEach(x => x.style.display = ''); return w; })(),
    };
  }, invId); };
  const out = {};

  // komputer, jasny
  let p = await page({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2 });
  await p.goto(base + '/faktury');
  out.desktop = await measure(p);
  await p.screenshot({ path: dir + '/1-lista-komputer.png', clip: { x: 0, y: 0, width: 1280, height: 520 } });
  // sortowanie po numerze (rosnaco) - znacznik zostaje przy tej samej fakturze
  await Promise.all([p.waitForNavigation(), p.locator('table.one-line th a', { hasText: 'Numer' }).first().click()]);
  out.sorted = await measure(p);
  // klik w K otwiera korekte
  await Promise.all([p.waitForNavigation(), p.locator(`tr:has(td:first-child > a[href="/faktury/${invId}"]) a.kor-k`).click()]);
  out.afterClick = { url: new URL(p.url()).pathname, body: (await p.innerText('body')).slice(0, 4000) };
  // karta kontrahenta, zakladka Faktury
  await p.goto(base + '/kontrahenci/' + cid + '#faktury');
  out.card = await measure(p);
  await p.locator('#faktury').scrollIntoViewIfNeeded();
  await p.screenshot({ path: dir + '/4-karta-kontrahenta-komputer.png' });
  await p.context().close();

  // komputer, ciemny (motyw "auto" z systemu)
  p = await page({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2, colorScheme: 'dark' });
  await p.goto(base + '/faktury');
  out.dark = await measure(p);
  await p.screenshot({ path: dir + '/2-lista-ciemny.png', clip: { x: 0, y: 0, width: 1280, height: 520 } });
  await p.context().close();

  // iPhone
  p = await page({ ...devices['iPhone 13'] });
  await p.goto(base + '/faktury');
  out.phone = await measure(p);
  await p.locator('a.kor-k').first().evaluate(e => e.scrollIntoView({ block: 'center' }));
  await p.screenshot({ path: dir + '/3-lista-iphone.png' });
  await p.context().close();

  out.errors = errors;
  console.log(JSON.stringify(out));
  await b.close();
})().catch(e => { console.error(e); process.exit(1); });
