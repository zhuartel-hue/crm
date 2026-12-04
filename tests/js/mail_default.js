// Domyslna skrzynka (wlasciciel 3.12.2026): wybor w Poczta -> Ustawienia, karta kontrahenta "E-mail" startuje z niej,
// pola pokazuja caly adres z ★ (komputer i telefon 390), lista wyboru nie zamyka sie przy przewijaniu.
// Uzycie: node mail_default.js <adres> <haslo> <id kontrahenta> <adres domyslnej skrzynki>.
const { chromium, devices } = require('playwright');
(async () => {
  const [base, password, cid, want] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const out = {};
  for (const [name, opt] of [['komputer', { viewport: { width: 1280, height: 800 } }], ['telefon', { ...devices['iPhone 14'], viewport: { width: 390, height: 664 } }]]) {
    const ctx = await b.newContext(opt), p = await ctx.newPage();
    const errors = []; p.on('pageerror', (e) => errors.push(String(e)));
    await p.goto(base + '/login');
    await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
    await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
    const fits = (s) => p.evaluate((s) => {
      const i = document.querySelector(s); if (!i) return null;
      const c = document.createElement('canvas').getContext('2d'), cs = getComputedStyle(i); c.font = cs.font;
      const need = c.measureText(i.value).width + parseFloat(cs.paddingLeft) + parseFloat(cs.paddingRight);
      return { value: i.value, fits: need <= i.clientWidth };
    }, s);
    await p.goto(base + '/ustawienia/poczta');
    const box = p.locator('.mail-default-box .picker input');
    await box.click(); await box.fill(want.split('@')[1].split('.')[0]);
    await p.locator('.mail-default-box .picker-list button', { hasText: want }).first().dispatchEvent('mousedown');
    await Promise.all([p.waitForNavigation(), p.click('text=Ustaw jako domyślną')]);
    const settings = { url: p.url(), flash: await p.locator(`text=Nowe wiadomości będą wychodzić z ${want}`).count(), pick: await fits('.mail-default-box .picker input') };
    await p.goto(`${base}/kontrahenci/${cid}`);
    await p.click('#kactions >> text=E-mail');
    await p.waitForTimeout(300);
    const card = { pick: await fits('#napisz .picker input'), focus: await p.evaluate(() => document.activeElement && document.activeElement.name),
                   page: await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth) };
    const inp = p.locator('#napisz .picker input');
    await inp.click(); await p.waitForTimeout(150);
    await p.evaluate(() => window.scrollBy(0, 100)); await p.waitForTimeout(250);
    card.openAfterScroll = await p.locator('#napisz .picker-list').isVisible();
    await p.locator('#napisz textarea[name=body]').click(); await p.waitForTimeout(150);
    card.openAfterOutside = await p.locator('#napisz .picker-list').isVisible();
    card.after = await inp.inputValue();
    out[name] = { errors, settings, card };
    await ctx.close();
  }
  await b.close();
  console.log(JSON.stringify(out));
})();
