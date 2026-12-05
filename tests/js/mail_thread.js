// Cala rozmowa przy mailu (wlasciciel 5.12.2026): co widac zaraz po otwarciu maila i po kazdym kliknieciu.
// Uzycie: node mail_thread.js <adres> <haslo> <id odebranego> <id wyslanej odpowiedzi> <katalog zrzutow lub "">.
const { chromium, devices } = require('playwright');
(async () => {
  const [base, password, qid, aid, shots] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const out = {};
  const state = (p) => p.evaluate(() => {
    const c = (s) => { const e = document.querySelector(s); if (!e) return null; const st = getComputedStyle(e);
      return { bg: st.backgroundColor, text: e.textContent.trim() }; };
    const msgs = [...document.querySelectorAll('#rozmowa .mt-msg')].map((e) => { const r = e.getBoundingClientRect();
      return { id: +e.dataset.mid, dir: e.querySelector('.mt-dir').textContent.trim(), cur: e.classList.contains('cur'),
               body: e.querySelector('.mt-body').textContent.trim().slice(0, 60), l: Math.round(r.left), r: Math.round(r.right),
               open: !!e.querySelector('a.mt-open') }; });
    const t = document.getElementById('rozmowa'); const tr = t ? t.getBoundingClientRect() : null;
    const jump = document.querySelector('.mt-jump a');
    return { back: c('.row a.btn.primary.eqw'), reply: c('.btn.reply'), del: c('.btn.del'), arch: c('.btn.arch'),
             jump: jump ? jump.textContent.trim() : null, jumpVisible: jump ? jump.getBoundingClientRect().top < window.innerHeight : false,
             msgs, talkTop: tr ? Math.round(tr.top) : null, vh: window.innerHeight,
             page: document.documentElement.scrollWidth, vw: document.documentElement.clientWidth, url: location.pathname,
             fs: getComputedStyle(document.body).fontSize };
  });
  const shot = async (p, name, full) => { if (shots) await p.screenshot({ path: `${shots}/${name}.png`, fullPage: !!full }); };
  const variants = [
    ['1024', { viewport: { width: 1024, height: 768 } }, '', 'standard'],
    ['1280', { viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2 }, '', 'standard'],
    ['1920', { viewport: { width: 1920, height: 1000 } }, '', 'standard'],
    ['ciemny', { viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2, colorScheme: 'dark' }, 'ciemny', 'standard'],
    ['iphone', { ...devices['iPhone 14'] }, '', 'standard'],
    ['duze-1280', { viewport: { width: 1280, height: 800 } }, '', 'najwieksza'],
    ['duze-iphone', { ...devices['iPhone 14'] }, '', 'najwieksza'],
  ];
  for (const [name, opt, theme, size] of variants) {
    const ctx = await b.newContext(opt), p = await ctx.newPage();
    const errors = []; p.on('pageerror', (e) => errors.push(String(e)));
    await p.goto(base + '/login');
    await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
    await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
    await p.request.post(base + '/konto/litery', { form: { size } });
    await p.goto(base + '/poczta');  // komunikat po zmianie liter znika tutaj, nie na zrzucie maila
    await p.goto(`${base}/poczta/${qid}`);
    if (theme) await p.evaluate((t) => document.documentElement.setAttribute('data-theme', t), theme);
    const r = { errors, opened: await state(p) };
    await shot(p, `${name}-1-otwarty-mail`);
    await p.click('.mt-jump a');
    await p.waitForTimeout(300);
    r.afterJump = await state(p);
    await shot(p, `${name}-2-cala-rozmowa`);
    await p.click(`#rozmowa .mt-msg[data-mid="${aid}"] details.mt-q summary`);
    r.quoteOpen = await p.evaluate((id) => { const d = document.querySelector(`#rozmowa .mt-msg[data-mid="${id}"] details.mt-q`);
      const q = d.querySelector('div'); return { open: d.open, visible: q.getBoundingClientRect().height > 0, text: q.textContent.trim().slice(0, 40) }; }, aid);
    await shot(p, `${name}-3-cytat`);
    await Promise.all([p.waitForNavigation(), p.click(`#rozmowa .mt-msg[data-mid="${aid}"] a.mt-open`)]);
    r.reply = await state(p);
    await shot(p, `${name}-4-odpowiedz-otwarta`);
    out[name] = r;
    await ctx.close();
  }
  await b.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
