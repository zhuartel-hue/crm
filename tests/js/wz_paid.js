// Kolumna "Zaplacone" na listach WZ (wlasciciel 3.12.2026): co widac zaraz po kliknieciu ptaszka. Uzycie:
// node wz_paid.js <adres> <haslo> <id kontrahenta> <id WZ bez faktury> <id WZ z wystawiona faktura> <katalog zrzutow lub "">.
// Wynik JSON: dla komputera, ciemnego motywu i iPhone'a stan ptaszkow, pozycja wiersza, pasek z Cofnij, stan po odswiezeniu.
const { chromium, devices } = require('playwright');
(async () => {
  const [base, password, cid, wFree, wInv, shots] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const out = {};
  const login = async (p) => {
    await p.goto(base + '/login');
    await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
    await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
  };
  const state = (p, id) => p.evaluate((id) => {
    const f = document.querySelector(`form[action="/wz/${id}/zaplacone"]`);
    if (!f) return null;
    const cb = f.querySelector('input.wz-paid'), tr = f.closest('tr'), r = cb.getBoundingClientRect();
    const rows = [...tr.parentElement.querySelectorAll('tr')];
    const last = tr.lastElementChild;
    const toast = document.querySelector('.wz-paid-toast');
    const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return { checked: cb.checked, title: cb.title, rowIndex: rows.indexOf(tr), top: Math.round(tr.getBoundingClientRect().top),
             lastCell: last.contains(cb), visible: cb.checkVisibility(), hit: hit === cb, w: Math.round(r.width),
             head: [...tr.closest('table').querySelectorAll('th')].map((t) => t.textContent.trim()).filter(Boolean).slice(-3),
             toast: toast ? toast.textContent.trim() : null, url: location.pathname + location.hash,
             page: document.documentElement.scrollWidth, vw: window.innerWidth };
  }, id);
  const shot = async (p, name) => { if (shots) await p.screenshot({ path: `${shots}/${name}.png` }); };
  for (const [name, opt, theme, path] of [
      ['komputer', { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 }, '', '/wz'],
      ['karta', { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 }, '', `/kontrahenci/${cid}#wz`],
      ['ciemny', { viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2, colorScheme: 'dark' }, 'ciemny', '/wz'],
      ['iphone', { ...devices['iPhone 14'] }, '', `/kontrahenci/${cid}#wz`]]) {
    const ctx = await b.newContext(opt), p = await ctx.newPage();
    const errors = []; p.on('pageerror', (e) => errors.push(String(e)));
    await login(p);
    await p.goto(base + path);
    if (theme) await p.evaluate((t) => document.documentElement.setAttribute('data-theme', t), theme);
    await p.locator(`form[action="/wz/${wFree}/zaplacone"] input.wz-paid`).scrollIntoViewIfNeeded();
    const r = { errors, before: await state(p, wFree), inv: await state(p, wInv) };
    await shot(p, `1-przed-${name}`);
    await p.click(`form[action="/wz/${wFree}/zaplacone"] input.wz-paid`);
    await p.waitForSelector('.wz-paid-toast');
    await p.waitForTimeout(250);
    r.after = await state(p, wFree);
    await shot(p, `2-po-kliknieciu-${name}`);
    await p.click('.wz-paid-toast button');
    await p.waitForTimeout(500);
    r.undo = await state(p, wFree);
    await p.click(`form[action="/wz/${wFree}/zaplacone"] input.wz-paid`);  // znowu zaznacz i sprawdz po odswiezeniu
    await p.waitForSelector('.wz-paid-toast');
    await p.reload();
    r.reload = await state(p, wFree);
    await p.click(`form[action="/wz/${wFree}/zaplacone"] input.wz-paid`);  // przywroc
    await p.waitForSelector('.wz-paid-toast');
    await p.waitForTimeout(300);
    // regresja: Opis z listy dalej sie zapisuje, zaznaczenie do faktury dalej jest
    if (name === 'komputer') {
      const op = `form[action="/wz/${wFree}/opis"] input[name=title]`;
      await p.fill(op, 'Opis po zmianie');
      await Promise.all([p.waitForNavigation(), p.press(op, 'Tab')]);
      r.opis = await p.inputValue(op);
      r.invBox = await p.evaluate((id) => !!document.querySelector(`input[name=ids][value="${id}"]`), wFree);
    }
    out[name] = r;
    await ctx.close();
  }
  await b.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
