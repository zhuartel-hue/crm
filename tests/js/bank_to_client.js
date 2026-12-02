// Bank: "To wpłata klienta" w zakladce Wlasne i platformy. Sprawdza ekran zaraz po kliknieciu (2.12.2026: wiersz
// znikal bez slowa). Uzycie: node bank_to_client.js <adres> <haslo> <szer> <zrzut>
const { chromium } = require('playwright');
(async () => {
  const [base, password, vw, shot] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const p = await (await b.newContext({ viewport: { width: +vw || 1280, height: 900 } })).newPage();
  const errors = []; p.on('pageerror', e => errors.push(e.message));
  await p.goto(base + '/login');
  await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
  await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
  const state = () => p.evaluate(() => {
    const cnt = (k) => { const e = document.querySelector('a[data-tab="' + k + '"] .cnt'); return e ? +e.textContent : null; };
    const rows = [...document.querySelectorAll('tr[id^=tx-]')].map((tr) => ({
      id: tr.id, state: tr.dataset.state, text: tr.textContent.replace(/\s+/g, ' ').trim(),
      hl: tr.classList.contains('just-changed'), visible: tr.getBoundingClientRect().height > 0,
      undo: !!tr.querySelector('button.undo'), toClient: !!tr.querySelector('button.to-client'),
      markOwn: !!tr.querySelector('button.mark-own') }));
    return { url: location.href, review: cnt('do-sprawdzenia'), other: cnt('inne'), rows,
             flash: document.body.innerText.includes('przeniesiona do „Do sprawdzenia”') };
  });
  await p.goto(base + '/bank?pokaz=inne');
  const out = { start: await state() };
  await Promise.all([p.waitForNavigation(), p.locator('button.to-client').first().click()]);
  out.afterClick = await state();
  if (shot) await p.screenshot({ path: shot, fullPage: true });
  await Promise.all([p.waitForNavigation(), p.locator('button.undo').first().click()]);
  out.afterUndo = await state();
  await Promise.all([p.waitForNavigation(), p.locator('button.to-client').first().click()]);
  await p.goto(base + '/bank?pokaz=do-sprawdzenia');
  out.review = await state();
  await Promise.all([p.waitForNavigation(), p.locator('tr[data-state=check] button.mark-payout').first().click()]);
  out.afterMark = await state();
  out.errors = errors;
  console.log(JSON.stringify(out));
  await b.close();
})();
