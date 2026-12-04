// INTEGRACJA SMS (4.12.2026): Integracje -> + SMS, zapis, przypomnienia o wizytach, test SMS, SMS z karty kontrahenta.
// Co widac zaraz po kazdym kliknieciu. Uzycie: node sms_settings.js <adres> <haslo> <id kontrahenta> [katalog zrzutow]
const { chromium, devices } = require('playwright');
(async () => {
  const [base, password, cid, shots] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const out = {};
  const views = [['komputer', { viewport: { width: 1280, height: 900 } }],
                 ['ciemny', { viewport: { width: 1280, height: 900 }, colorScheme: 'dark' }],
                 ['iphone', { ...devices['iPhone 14'] }]];
  for (const [name, opt] of views) {
    const ctx = await b.newContext({ ...opt, ...(shots && name !== 'iphone' ? { deviceScaleFactor: 2 } : {}) });
    const p = await ctx.newPage();
    const errors = []; p.on('pageerror', (e) => errors.push(String(e)));
    await p.goto(base + '/login');
    await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
    await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
    if (name === 'ciemny') await p.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'));
    await p.goto(base + '/ustawienia/integracje');
    await Promise.all([p.waitForNavigation(), p.click('button:has-text("+ SMS")')]);
    const r = { errors };
    r.settings = await p.evaluate(() => ({
      h1: document.querySelector('h1').textContent.trim(), back: !!document.querySelector('a.btn[href="/ustawienia/integracje"]'),
      sender: document.querySelector('input[name=sender]').value, modeRadios: document.querySelectorAll('input[name=mode][type=radio]').length,
      remind: !!document.querySelector('input[name=remind]'), testForm: !!document.getElementById('sms-test'),
      wide: document.documentElement.scrollWidth <= window.innerWidth }));
    await p.fill('input[name=sender]', 'SalonDemo');
    await p.check('input[name=remind]');
    await Promise.all([p.waitForNavigation(), p.click('button:has-text("Zapisz")')]);
    r.afterSave = await p.evaluate(() => ({ flash: (document.querySelector('.flash') || {}).textContent || '',
      sender: document.querySelector('input[name=sender]').value, remindOn: document.querySelector('input[name=remind]').checked }));
    if (shots) await p.screenshot({ path: `${shots}/1-ustawienia-sms-${name}.png`, fullPage: true });
    await p.fill('#sms-test input[name=phone]', '600 100 200');
    await Promise.all([p.waitForNavigation(), p.click('button:has-text("Wyślij test")')]);
    r.afterTest = await p.evaluate(() => { const t = document.getElementById('sms-test').getBoundingClientRect();
      return { flash: (document.querySelector('.flash') || {}).textContent || '', rows: [...document.querySelectorAll('.tbl tr')].slice(1).map(tr => tr.innerText),
               testInView: t.top < window.innerHeight && t.bottom > 0 }; });
    if (shots) await p.screenshot({ path: `${shots}/2-test-sms-${name}.png` });
    await p.goto(`${base}/kontrahenci/${cid}`);
    await p.click('#kactions >> text=SMS'); await p.waitForTimeout(200);
    await p.fill('form[action$="/sms"] input[name=body]', 'Dzień dobry, zapraszamy na wizytę.');
    await Promise.all([p.waitForNavigation(), p.click('form[action$="/sms"] button')]);
    r.card = await p.evaluate(() => { const h = document.getElementById('sms');
      const row = h && h.parentElement.nextElementSibling && h.parentElement.nextElementSibling.nextElementSibling;
      return { flash: (document.querySelector('.flash') || {}).textContent || '', hash: location.hash,
               smsVisible: !!h && h.checkVisibility(), hint: document.body.innerText.includes('Bramka SMS nie jest jeszcze podłączona'),
               lastRow: row ? row.innerText.split('\n').slice(0, 3).join(' | ') : '' }; });
    if (shots) await p.screenshot({ path: `${shots}/3-karta-kontrahenta-po-wyslaniu-${name}.png` });
    out[name] = r;
    // kolejny widok zaczyna od czystej konfiguracji: usun ustawienia przez cofniecie stanu nie jest potrzebne,
    // bo "+ SMS" otwiera istniejace ustawienia
    await ctx.close();
  }
  await b.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
