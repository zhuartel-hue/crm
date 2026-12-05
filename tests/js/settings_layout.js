// Ustawienia w prawdziwej przegladarce po nowym ukladzie: Wyloguj w naglowku, wzor faktury jako kafelki (jeden wybrany),
// "Dodaj marke" i "Dodaj konto" w jednej linii z polami, a zapis dalej dziala. Uzycie: node settings_layout.js <adres>.
const { chromium, devices } = require('playwright');
async function login(ctx, base) {
  const p = await ctx.newPage();
  await p.goto(base + '/login');
  await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', 'test-haslo');
  await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
  return p;
}
const box = (p, sel) => p.$eval(sel, e => { const r = e.getBoundingClientRect(); return { x: r.x, y: r.y, b: r.bottom, r: r.right }; });
(async () => {
  const base = process.argv[2];
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const res = {};
  let ctx = await b.newContext({ viewport: { width: 1440, height: 900 } });
  let p = await login(ctx, base);
  await p.goto(base + '/ustawienia');
  res.wyloguj_head = await p.$$eval('.page-head form[action="/logout"] button', e => e.length);
  res.wyloguj_all = await p.$$eval('form[action="/logout"]', e => e.length);
  res.tpl_checked = await p.$$eval('.inv-tpl input:checked', e => e.length);
  const t = await p.$$eval('.inv-tpl .theme-opt', e => [...new Set(e.map(x => Math.round(x.getBoundingClientRect().top)))]);
  res.tpl_one_row = t.length === 1;
  // przycisk "Dodaj marke" tuz obok pola logo i rowno do dolu pol
  const logo = await box(p, '#marki form.form-line .fp'), add = await box(p, '#marki form.form-line button.primary');
  res.brand_btn_next = add.x - logo.r < 40 && Math.abs(add.b - logo.b) <= 4;
  const acc = await box(p, '#f_account'), addAcc = await box(p, '#konta form.form-line button.primary');
  res.acc_btn_bottom = Math.abs(addAcc.b - acc.b) <= 4;
  // zapis wzoru faktury: klik kafelka + Zapisz, po przeladowaniu wybrany ten sam (z ✓)
  await p.click('.inv-tpl label:nth-child(2)');
  res.tpl_check_moves = await p.$eval('.inv-tpl label:nth-child(2)', e => getComputedStyle(e, '::after').content.includes('✓'));
  const val = await p.$eval('.inv-tpl label:nth-child(2) input', e => e.value);
  await Promise.all([p.waitForNavigation(), p.click('#wyglad button.primary')]);
  res.tpl_saved = (await p.$eval('.inv-tpl input:checked', e => e.value)) === val;
  res.flash_wyglad = (await p.textContent('body')).includes('Zapisano wygląd faktury.');
  // nowa marka i nowe konto dalej sie zapisuja
  await p.fill('#marki form.form-line input[name=name]', 'Marka Testowa');
  await Promise.all([p.waitForNavigation(), p.click('#marki form.form-line button.primary')]);
  res.brand_saved = await p.$$eval('#marki input[name=name]', (e) => e.some(i => i.value === 'Marka Testowa'));
  await p.fill('#konta form.form-line input[name=label]', 'EUR');
  await p.fill('#f_account', 'PL61109010140000071219812874');
  await Promise.all([p.waitForNavigation(), p.click('#konta form.form-line button.primary')]);
  res.acc_saved = await p.$$eval('#konta .bank-acc input[name=account]', e => e.some(i => i.value.replace(/\s/g, '').includes('61109010140000071219812874')));
  await ctx.close();
  ctx = await b.newContext({ ...devices['iPhone 13'] });
  p = await login(ctx, base);
  await p.goto(base + '/ustawienia', { waitUntil: 'networkidle' });
  res.phone_overflow = await p.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1);
  await ctx.close();
  await b.close();
  console.log(JSON.stringify(res));
})().catch(e => { console.error(e); process.exit(1); });
