// Poczta -> Wyslane ze statusem po prawej: lista nie moze byc szersza niz okno (wlasciciel 2.12: przy 1024 px
// temat znikal, a godzina byla ucieta). Uzycie: node mail_status_width.js <adres> <haslo> <szerokosci po przecinku>.
// Wynik JSON: po jednym wpisie na szerokosc i adres: vw, page (scrollWidth), card (prawa krawedz listy),
// rows: [{sub, date, st, who, kt}] (kt: kolumna Kontrahent, wlasciciel 3.12.2026).
const { chromium, devices } = require('playwright');
(async () => {
  const [base, password, widths] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const out = [];
  for (const w of widths.split(',').map(Number)) {
    const opt = w < 500 ? { ...devices['iPhone 14'], viewport: { width: w, height: 844 } } : { viewport: { width: w, height: 800 } };
    const ctx = await b.newContext(opt), p = await ctx.newPage();
    const errors = []; p.on('pageerror', (e) => errors.push(String(e)));
    await p.goto(base + '/login');
    await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
    await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
    for (const [path, font] of [['/poczta?f=wyslane&konto=1', ''], ['/poczta?f=wyslane&konto=0', ''], ['/poczta?f=wyslane&konto=0', 'najwieksza'],
                                 ['/poczta?f=odebrane&konto=1', ''], ['/poczta?f=odebrane&konto=0', '']]) {
      await p.goto(base + path);
      if (font) { await p.evaluate((f) => document.documentElement.setAttribute('data-font', f), font); await p.waitForTimeout(100); }
      const m = await p.evaluate(() => {
        const card = document.querySelector('.mlist').getBoundingClientRect();
        const rows = [...document.querySelectorAll('.mlist .mrow')].map((r) => {
          const box = (s) => { const e = r.querySelector(s); if (!e || !e.offsetParent) return null; const b = e.getBoundingClientRect(); return { l: Math.round(b.left), r: Math.round(b.right), w: Math.round(b.width) }; };
          const st = r.querySelector('.mstat .mst-wrap');
          const k = box('.mkt');
          if (k) { const e = r.querySelector('.mkt'); k.text = e.textContent.trim(); k.full = e.title; k.cut = e.scrollWidth > e.clientWidth + 1; }
          return { subj: r.querySelector('.mt').textContent, sub: box('.msub'), date: box('.mdate'), who: box('.mwho'), kt: k, st: st && st.offsetParent ? { r: Math.round(st.getBoundingClientRect().right), w: Math.round(st.scrollWidth), cw: Math.round(st.parentElement.getBoundingClientRect().width) } : null,
                   rowR: Math.round(r.getBoundingClientRect().right) };
        });
        return { vw: window.innerWidth, page: document.documentElement.scrollWidth, card: Math.round(card.right), cls: document.querySelector('.mlist').className, rows };
      });
      out.push({ w, path, font, errors, ...m });
    }
    await ctx.close();
  }
  await b.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
