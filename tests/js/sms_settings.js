// INTEGRACJA SMS (4.12.2026): System -> SMS, zapis, przypomnienia o wizytach, test SMS, SMS z karty kontrahenta.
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
    await p.goto(base + '/');
    const r = { errors, menu: await p.evaluate(() => !!document.querySelector('a[href="/ustawienia/sms"]')) };
    await p.goto(base + '/ustawienia/sms');
    r.settings = await p.evaluate(() => ({
      h1: document.querySelector('h1').textContent.trim(), back: !!document.querySelector('a.btn[href="/ustawienia"]'),
      sender: document.querySelector('input[name=sender]').value, modeRadios: document.querySelectorAll('input[name=mode][type=radio]').length,
      remind: !!document.querySelector('input[name=remind]'), testForm: !!document.getElementById('sms-test'), draftTest: !!document.getElementById('sms-test'),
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
    // Wlasne konto klienta (decyzja wlasciciela 5.12: „Oba sposoby”): wybor dostawcy i klucz, co widac po kliknieciu
    await p.goto(base + '/ustawienia/sms');
    r.ownHiddenAtStart = await p.evaluate(() => document.getElementById('sms-own').hidden);
    await p.check('input[name=mode][value=own]');
    await p.check('input[name=provider][value=smsapi]');
    r.ownAfterClick = await p.evaluate(() => ({ own: !document.getElementById('sms-own').hidden,
      keys: [...document.querySelectorAll('[data-sms-key]')].filter(e => !e.hidden).map(e => e.dataset.smsKey),
      tokenVisible: document.querySelector('input[name=smsapi_token]').checkVisibility(),
      wide: document.documentElement.scrollWidth <= window.innerWidth }));
    if (shots) await p.screenshot({ path: `${shots}/4-wlasne-konto-smsapi-${name}.png`, fullPage: true });
    await p.fill('input[name=smsapi_token]', 'token-testowy-smsapi-1234');
    await Promise.all([p.waitForNavigation(), p.click('button:has-text("Zapisz")')]);
    r.ownSaved = await p.evaluate(() => ({ flash: (document.querySelector('.flash') || {}).textContent || '',
      h1: document.querySelector('h1').textContent.trim(), own: !document.getElementById('sms-own').hidden,
      provider: (document.querySelector('input[name=provider]:checked') || {}).value,
      masked: document.body.innerText.includes('(zapisany'), leaked: document.documentElement.innerHTML.includes('token-testowy-smsapi-1234') }));
    if (shots) await p.screenshot({ path: `${shots}/5-wlasne-konto-zapisane-${name}.png`, fullPage: true });
    // powrot do konta Sygnavo: zapisany token zostaje, ale SMS-y znow ida z konta Sygnavo
    await p.check('input[name=mode][value=sygnavo]');
    r.backHidden = await p.evaluate(() => document.getElementById('sms-own').hidden);
    await Promise.all([p.waitForNavigation(), p.click('button:has-text("Zapisz")')]);
    r.backSaved = await p.evaluate(() => ({ flash: (document.querySelector('.flash') || {}).textContent || '',
      own: !document.getElementById('sms-own').hidden }));
    out[name] = r;
    await ctx.close();
  }
  await b.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
