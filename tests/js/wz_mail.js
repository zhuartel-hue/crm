// WZ "Wyslij mailem": przyciski na WZ i co widac zaraz po kliknieciu (formularz nowej wiadomosci). Nic nie wysyla.
// Uzycie: node wz_mail.js <adres> <haslo> <id WZ> <id PZ> <katalog zrzutow lub "">.
const { chromium, devices } = require('playwright');
(async () => {
  const [base, password, wid, pid, shots] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const out = {};
  const shot = async (p, n) => { if (shots) await p.screenshot({ path: `${shots}/${n}.png`, fullPage: false }); };
  const row = (p) => p.evaluate(() => {
    const r = document.querySelector('h1').closest('.row').nextElementSibling;
    const els = [...r.querySelectorAll('a.btn, button.btn')].filter((x) => x.offsetParent);
    return { buttons: els.map((x) => x.textContent.trim()), heights: els.map((x) => Math.round(x.getBoundingClientRect().height)),
             allVisible: els.every((x) => { const q = x.getBoundingClientRect(); return q.left >= 0 && q.right <= window.innerWidth; }) };
  });
  for (const [name, opt, theme] of [['komputer', { viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2 }, ''],
                                     ['ciemny', { viewport: { width: 1280, height: 800 }, colorScheme: 'dark' }, 'ciemny'],
                                     ['iphone', { ...devices['iPhone 14'] }, '']]) {
    const ctx = await b.newContext(opt), p = await ctx.newPage();
    const errors = []; p.on('pageerror', (e) => errors.push(String(e)));
    await p.goto(base + '/login');
    await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
    await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
    if (theme) await ctx.addInitScript((t) => { try { localStorage.setItem('theme', t); } catch (e) {} }, theme);
    await p.goto(`${base}/wz/${pid}`);
    const pz = await row(p);
    await p.goto(`${base}/wz/${wid}`);
    if (theme) await p.evaluate((t) => document.documentElement.setAttribute('data-theme', t), theme);
    const r = { errors, ...(await row(p)), pzButtons: pz.buttons };
    await shot(p, `1-wz-${name}`);
    await Promise.all([p.waitForNavigation(), p.getByText('Wyślij mailem', { exact: true }).click()]);
    if (theme) await p.evaluate((t) => document.documentElement.setAttribute('data-theme', t), theme);
    r.url = p.url();
    r.to = await p.inputValue('#c-to');
    r.subject = await p.inputValue('input[name=subject]');
    r.tpl = await p.evaluate(() => { const s = document.getElementById('tpl-pick'); return s ? s.options[s.selectedIndex].text : ''; });
    r.body = await p.inputValue('#c-body');
    r.attach = await p.evaluate(() => {
      const box = document.querySelector('input[name=attach_wz]');
      const radios = [...document.querySelectorAll('input[name=wz_prices]')];
      return { checked: box.checked, label: box.closest('label').textContent.trim(),
               prices: (radios.find((x) => x.checked) || {}).value, options: radios.map((x) => x.closest('label').textContent.trim()) };
    });
    r.back = await p.evaluate(() => !!document.querySelector('.docnav a, .docnav button, [data-dn-back]'));
    await p.evaluate(() => document.querySelector('.wz-att').scrollIntoView({ block: 'center' }));
    await shot(p, `3-zalacznik-${name}`);
    await p.evaluate(() => window.scrollTo(0, 0));
    await shot(p, `2-nowa-wiadomosc-${name}`);
    await p.fill('#c-to', '');
    await p.click('#c-to');
    await p.waitForTimeout(500);
    r.people = await p.evaluate(() => {
      const l = [...document.querySelectorAll('.ls-list')].find((x) => !x.hidden);
      return l ? [...l.querySelectorAll('button')].map((x) => x.querySelector('span').textContent) : [];
    });
    await shot(p, `4-do-osoby-${name}`);
    out[name] = r;
    await ctx.close();
  }
  await b.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
