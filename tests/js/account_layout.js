// Konto w prawdziwej przegladarce: uklad kart, jeden wybrany kafelek w kazdej grupie, najechanie myszą nie wyglada
// jak wybor, a klikniecia nadal zapisuja (motyw, wielkosc liter, zapasowy e-mail, zmiana hasla).
// Uzycie: node account_layout.js <adres>. Wynik JSON na stdout.
const { chromium, devices } = require('playwright');
async function login(ctx, base, pass) {
  const p = await ctx.newPage();
  await p.goto(base + '/login');
  await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', pass);
  await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
  return p;
}
const rect = (p, sel) => p.evaluate(s => { const r = document.querySelector(s).getBoundingClientRect(); return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) }; }, sel);
(async () => {
  const base = process.argv[2];
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const res = {};
  // komputer
  let ctx = await b.newContext({ viewport: { width: 1440, height: 900 } });
  let p = await login(ctx, base, 'test-haslo');
  await p.goto(base + '/konto');
  res.on_theme = await p.$$eval('#motyw .theme-opt.on', e => e.length);
  res.on_font = await p.$$eval('#litery .theme-opt.on', e => e.length);
  // kafelki w jednym rzedzie i rownej wysokosci
  res.theme_tops = await p.$$eval('#motyw .theme-opt', e => [...new Set(e.map(x => Math.round(x.getBoundingClientRect().top)))]);
  res.theme_heights = await p.$$eval('#motyw .theme-opt', e => [...new Set(e.map(x => Math.round(x.getBoundingClientRect().height)))]);
  res.font_tops = await p.$$eval('#litery .theme-opt', e => [...new Set(e.map(x => Math.round(x.getBoundingClientRect().top)))]);
  res.font_heights = await p.$$eval('#litery .theme-opt', e => [...new Set(e.map(x => Math.round(x.getBoundingClientRect().height)))]);
  // stary blad: najechanie na niewybrany kafelek dawalo niebieska ramke jak przy wybranym (dwa "zaznaczone" naraz)
  const accent = await p.evaluate(() => { const d = document.createElement('i'); d.style.color = 'var(--accent)'; document.body.append(d); const c = getComputedStyle(d).color; d.remove(); return c; });
  await p.hover('#litery .theme-opt:not(.on)');
  await p.waitForTimeout(250);
  res.hover_is_accent = await p.$eval('#litery .theme-opt:not(.on):hover', (e, a) => getComputedStyle(e).borderTopColor === a, accent);
  res.hover_has_check = await p.$eval('#litery .theme-opt:not(.on):hover', e => getComputedStyle(e, '::after').content !== 'none');
  res.on_has_check = await p.$eval('#litery .theme-opt.on', e => getComputedStyle(e, '::after').content.includes('✓'));
  // karty: wyglad na cala szerokosc, haslo obok weryfikacji i odzyskiwania
  const m = await rect(p, '#motyw'), l = await rect(p, '#litery'), h = await rect(p, '#haslo'), f = await rect(p, '[id="2fa"]'), o = await rect(p, '#odzyskiwanie');
  res.desk = { same_width: m.w === l.w, pass_left: h.x === m.x, fa_right: f.x > h.x + h.w - 2, rec_under_fa: o.x === f.x && o.y > f.y,
    right_edge: f.x + f.w === m.x + m.w, pass_height: h.h === (o.y + o.h - f.y) };
  // klikniecia zapisuja i pokazuja wybor od razu
  await Promise.all([p.waitForNavigation(), p.click('label:has(input[value=ciemny])')]);
  res.theme_after = await p.evaluate(() => [document.documentElement.dataset.theme, [...document.querySelectorAll('#motyw .theme-opt.on input')].map(i => i.value)]);
  await Promise.all([p.waitForNavigation(), p.click('label:has(input[value=wieksza])')]);
  res.font_after = await p.evaluate(() => [document.documentElement.dataset.font, [...document.querySelectorAll('#litery .theme-opt.on input')].map(i => i.value)]);
  await p.fill('#odzyskiwanie input[name=email]', 'zapas@przyklad.pl');
  await Promise.all([p.waitForNavigation(), p.click('#odzyskiwanie button')]);
  res.recovery_after = await p.inputValue('#odzyskiwanie input[name=email]');
  await p.fill('#haslo input[name=old]', 'test-haslo');
  await p.fill('#haslo input[name=new]', 'nowe-haslo-123');
  await p.fill('#haslo input[name=repeat]', 'nowe-haslo-123');
  await Promise.all([p.waitForNavigation(), p.click('#haslo button')]);
  res.pass_flash = await p.evaluate(() => document.body.innerText.includes('Hasło zmienione') || document.body.innerText.toLowerCase().includes('hasło zostało'));
  await p.request.post(base + '/konto/litery', { form: { size: 'standard' } });
  await p.request.post(base + '/konto/motyw', { form: { theme: 'auto' } });
  res.wyloguj = await p.$$eval('.acct-head form[action="/logout"] button', e => e.length);
  await ctx.close();
  // telefon, najwieksze litery: nic nie wychodzi poza ekran, kafelki jeden pod drugim
  ctx = await b.newContext({ ...devices['iPhone 13'] });
  p = await login(ctx, base, 'nowe-haslo-123');
  res.new_pass_login = !p.url().includes('/login');
  await p.request.post(base + '/konto/litery', { form: { size: 'najwieksza' } });
  await p.goto(base + '/konto', { waitUntil: 'networkidle' });
  res.phone_overflow = await p.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1);
  res.phone_theme_cols = await p.$$eval('#motyw .theme-opt', e => new Set(e.map(x => Math.round(x.getBoundingClientRect().left))).size);
  await ctx.close();
  await b.close();
  console.log(JSON.stringify(res));
})().catch(e => { console.error(e); process.exit(1); });
