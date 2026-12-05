// Znaczniki statusu wyslanego maila (Wyslany, Doreczony, Odrzucony, Opozniony) maja jeden rozmiar w kolumnie
// (wlasciciel 3.12.2026: "Wyslany" byl wezszy niz "Doreczony"). Uzycie:
// node mail_status_badges.js <adres> <haslo> <id kontrahenta> [katalog na zrzuty]
// Wynik JSON: po jednym wpisie na ekran: badges [{key, w, h, text, iconL, textL, l, r}], date (godzina w wierszu).
const { chromium, devices } = require('playwright');
(async () => {
  const [base, password, cid, shots] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const out = [];
  const views = [
    { name: 'komputer', vp: { viewport: { width: 1440, height: 900 } } },
    { name: 'komputer-ciemny', vp: { viewport: { width: 1440, height: 900 }, colorScheme: 'dark' }, dark: true },
    { name: 'komputer-litery', vp: { viewport: { width: 1440, height: 900 } }, font: 'najwieksza' },
    { name: 'komputer-1100', vp: { viewport: { width: 1100, height: 800 } } },
    { name: 'iphone', vp: { ...devices['iPhone 14'] } },
    { name: 'iphone-ciemny', vp: { ...devices['iPhone 14'], colorScheme: 'dark' }, dark: true },
  ];
  for (const v of views) {
    const ctx = await b.newContext(shots && !v.vp.isMobile ? { ...v.vp, deviceScaleFactor: 2 } : v.vp), p = await ctx.newPage();
    const errors = []; p.on('pageerror', (e) => errors.push(String(e)));
    await p.goto(base + '/login');
    await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
    await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
    for (const [page, path, sel] of [['poczta', '/poczta?f=wyslane&konto=0', '.mlist'],
                                     ['karta', `/kontrahenci/${cid}#maile`, '.ml-list, details.ml-item'],
                                     ['maile', `/kontrahenci/${cid}/maile`, 'table'],
                                     ['faktury', '/faktury', 'table']]) {
      await p.goto(base + path);
      await p.evaluate(([f, d]) => { if (f) document.documentElement.setAttribute('data-font', f);
                                     if (d) document.documentElement.setAttribute('data-theme', 'ciemny'); }, [v.font || '', v.dark || false]);
      await p.waitForTimeout(150);
      const m = await p.evaluate(() => {
        const r = (e) => e.getBoundingClientRect();
        const badges = [...document.querySelectorAll('.mst')].filter((e) => e.offsetParent).map((e) => {
          const key = [...e.classList].find((c) => c !== 'mst');
          const svg = e.querySelector('svg'), t = e.querySelector('span');
          const row = e.closest('.mrow, .ml-row, tr');
          const d = row && row.querySelector('.mdate, .ml-date, td:last-child');
          const cs = getComputedStyle(e);
          return { key, text: e.textContent.trim(), w: +r(e).width.toFixed(1), h: +r(e).height.toFixed(1),
                   l: Math.round(r(e).left), r: Math.round(r(e).right), iconL: +(r(svg).left - r(e).left).toFixed(1),
                   textL: +(r(t).left - r(e).left).toFixed(1), textR: +(r(e).right - r(t).right).toFixed(1),
                   cut: t.scrollWidth > t.clientWidth + 1, bg: cs.backgroundColor, color: cs.color,
                   rowH: row ? Math.round(r(row).height) : 0, dateR: d && d !== e.closest('td') ? Math.round(r(d).right) : null };
        });
        const inv = [...document.querySelectorAll('.badge.stb')].filter((e) => e.offsetParent).map((e) => ({
          text: e.textContent.trim(), w: +r(e).width.toFixed(1), h: +r(e).height.toFixed(1), l: Math.round(r(e).left),
          cut: e.scrollWidth > e.clientWidth + 1 }));
        return { vw: window.innerWidth, inv, sw: document.documentElement.scrollWidth, badges };
      });
      if (shots) {
        await p.evaluate(() => { const e = [...document.querySelectorAll('.mst')].find((x) => x.offsetParent) || document.querySelector('.badge.stb');
                                 if (e) e.scrollIntoView({ block: 'center' }); });
        await p.screenshot({ path: `${shots}/${page}-${v.name}.png`, fullPage: false });
      }
      out.push({ view: v.name, page, errors, ...m });
    }
    await ctx.close();
  }
  await b.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
