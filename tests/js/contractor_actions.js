// Karta kontrahenta (wlasciciel 3.12.2026): przyciski akcji pod zakladkami po lewej; co widac zaraz po kliknieciu
// "E-mail" i "SMS". Uzycie: node contractor_actions.js <adres> <haslo> <id kontrahenta>.
const { chromium, devices } = require('playwright');
(async () => {
  const [base, password, cid] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const out = {};
  for (const [name, opt] of [['komputer', { viewport: { width: 1280, height: 800 } }], ['iphone', { ...devices['iPhone 14'] }]]) {
    const ctx = await b.newContext(opt), p = await ctx.newPage();
    const errors = []; p.on('pageerror', (e) => errors.push(String(e)));
    await p.goto(base + '/login');
    await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
    await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
    await p.goto(`${base}/kontrahenci/${cid}`);
    const layout = await p.evaluate(() => {
      const t = document.getElementById('ktabs').getBoundingClientRect(), a = document.getElementById('kactions').getBoundingClientRect();
      const h1 = document.querySelector('h1').closest('.row');
      return { tabsBottom: Math.round(t.bottom), actsTop: Math.round(a.top), actsLeft: Math.round(a.left), tabsLeft: Math.round(t.left),
               headHasNew: !!h1.querySelector('a[href^="/faktury/nowa"]'), page: document.documentElement.scrollWidth, vw: window.innerWidth };
    });
    const url0 = p.url();
    await p.click('#kactions >> text=E-mail');
    await p.waitForTimeout(200);
    const mail = await p.evaluate(() => {
      const d = document.getElementById('napisz'), r = d.getBoundingClientRect();
      const on = document.querySelector('#ktabs a.on');
      return { open: d.open, visible: d.checkVisibility(), inView: r.top >= 0 && r.top < window.innerHeight,
               tab: on && on.getAttribute('href'), hash: location.hash, focus: document.activeElement && document.activeElement.name };
    });
    mail.sameUrl = p.url().split('#')[0] === url0.split('#')[0];
    await p.click('#kactions >> text=SMS');
    await p.waitForTimeout(200);
    const sms = await p.evaluate(() => { const on = document.querySelector('#ktabs a.on'), h = document.getElementById('sms');
      return { tab: on && on.getAttribute('href'), visible: h.checkVisibility() }; });
    // wejscie z linku z adresem #napisz (np. z innego ekranu): od razu otwarta zakladka Maile i formularz
    await p.goto(`${base}/kontrahenci/${cid}#napisz`);
    await p.waitForTimeout(200);
    const deep = await p.evaluate(() => { const d = document.getElementById('napisz'); return { open: d.open, visible: d.checkVisibility() }; });
    out[name] = { errors, layout, mail, sms, deep };
    await ctx.close();
  }
  await b.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
