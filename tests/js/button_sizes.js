// Jeden system przyciskow (wlasciciel 2.12.2026: "ujednolicic wielkosci ... i analogicznie wszedzie").
// Zbiera wysokosc i litery kazdego widocznego .btn na podanych ekranach (takze w podgladzie faktury w ramce).
// Uzycie: node button_sizes.js <adres> <haslo> <szer|phone> <sciezki...>
const { chromium, devices } = require('playwright');
(async () => {
  const [base, password, mode, ...paths] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const ctx = mode === 'phone' ? { ...devices['iPhone 13'] } : { viewport: { width: +mode, height: 900 } };
  const p = await (await b.newContext(ctx)).newPage();
  const errors = []; p.on('pageerror', e => errors.push(e.message));
  await p.goto(base + '/login');
  await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
  await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
  const grab = (f) => f.evaluate(() => [...document.querySelectorAll('.btn')].map((e) => {
    const r = e.getBoundingClientRect(); const cs = getComputedStyle(e);
    return { t: e.textContent.trim().slice(0, 30), h: Math.round(r.height), fs: cs.fontSize, inTd: !!e.closest('td'),
             xs: e.classList.contains('xs'), tag: e.tagName, deco: cs.textDecorationLine, vis: r.width > 0 && r.height > 0,
             disp: cs.display, gap: (() => {  // napis na srodku: odstep od gory minus odstep od dolu (px)
               const w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT); let n, t = 1e9, bo = -1e9;
               while ((n = w.nextNode())) { if (!n.textContent.trim()) continue; const rg = document.createRange(); rg.selectNodeContents(n);
                 for (const q of rg.getClientRects()) { t = Math.min(t, q.top); bo = Math.max(bo, q.bottom); } }
               return t > 1e8 ? 0 : Math.round(((t - r.top) - (r.bottom - bo)) * 10) / 10; })(),
             marker: e.tagName === 'SUMMARY' ? getComputedStyle(e, '::marker').content : '' };
  }).filter((x) => x.vis));
  const out = { pages: {}, errors };
  for (const path of paths) {
    await p.goto(base + path); await p.waitForTimeout(300);
    const frames = {};
    for (const f of p.frames().slice(1)) { try { frames[f.url().replace(base, '')] = await grab(f); } catch (e) { /* inna domena */ } }
    out.pages[path] = { main: await grab(p), frames };
  }
  console.log(JSON.stringify(out));
  await b.close();
})();
