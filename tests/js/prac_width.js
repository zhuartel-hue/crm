// Strony Pracownikow mieszcza sie w szerokosci okna (zasada wlasciciela 5.12.2026): telefon, 1024 px,
// takze z wiekszymi literami (Konto -> Wielkosc liter, data-font + --fs). Wynik: JSON z przekroczeniami.
const {chromium} = require('playwright');
const [base, pass, ...urls] = process.argv.slice(2);
(async () => {
  const b = await chromium.launch();
  const out = [];
  const errors = [];
  for (const vp of [{width: 390, height: 844, mobile: true}, {width: 1024, height: 900}]) {
    const ctx = await b.newContext(vp.mobile ? {viewport: {width: 390, height: 844}, hasTouch: true, isMobile: true}
                                             : {viewport: {width: vp.width, height: vp.height}});
    const pg = await ctx.newPage();
    pg.on('pageerror', e => errors.push(e.message));
    await pg.goto(base + '/login');
    await pg.fill('input[name=login]', 'admin');
    await pg.fill('input[name=password]', pass);
    await pg.press('input[name=password]', 'Enter');
    await pg.waitForLoadState();
    for (const fs of ['1', '1.3']) {
      for (const u of urls) {
        await pg.goto(base + u);
        await pg.evaluate(f => { if (f !== '1') document.documentElement.setAttribute('data-font', '130');
                                 document.documentElement.style.setProperty('--fs', f); }, fs);
        await pg.waitForTimeout(80);
        const m = await pg.evaluate(() => {
          const bad = [];
          if (document.documentElement.scrollWidth > innerWidth) bad.push('strona ' + document.documentElement.scrollWidth);
          document.querySelectorAll('main table').forEach(t => {
            const p = t.parentElement;
            if (t.offsetParent && t.scrollWidth > p.clientWidth + 1) bad.push((t.className || 'table') + ' ' + t.scrollWidth + '>' + p.clientWidth);
          });
          return bad;
        });
        if (m.length) out.push({w: vp.width, fs, url: u, bad: m});
      }
    }
  }
  console.log(JSON.stringify({over: out, errors}));
  await b.close();
})();
