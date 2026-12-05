// Umowy: umowa po dacie konca (wygasla sama). Sprawdza ekran listy i karty oraz zapis karty po kliknieciu
// (2.12.2026: zapis blokowal blad "Data końca umowy jest przed najbliższą fakturą", lista pokazywala nastepna fakture).
// Uzycie: node contract_expired.js <adres> <haslo> <id umowy> <zrzut>
const { chromium } = require('playwright');
(async () => {
  const [base, password, rid, shot] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const p = await (await b.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
  const errors = []; p.on('pageerror', e => errors.push(e.message));
  await p.goto(base + '/login');
  await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
  await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
  const row = async () => {
    await p.goto(base + '/umowy?status=wszystkie');
    return p.evaluate((id) => {
      const tr = [...document.querySelectorAll('tr')].find(t => t.querySelector(`a[href="/umowy/${id}"]`));
      const sel = tr.querySelector('select.status-pick');
      const td = [...tr.querySelectorAll('td')];
      return { status: sel.options[sel.selectedIndex].text, text: tr.innerText.replace(/\s+/g, ' ').trim(),
               next: td[td.length - 2].innerText.trim() };
    }, rid);
  };
  const out = { list: await row() };
  await p.goto(base + '/umowy/' + rid);
  const card = () => p.evaluate(() => {
    const s = document.querySelector('select[name=contract_status]');
    return { url: location.href, status: s ? s.options[s.selectedIndex].text : null,
             error: (document.querySelector('.error') || {}).innerText || '',
             flash: (document.querySelector('.flash') || {}).innerText || '',
             ended: document.body.innerText.includes('Wznów umowę'), make: document.body.innerText.includes('Utwórz teraz') };
  });
  out.card = await card();
  // reczna zmiana statusu na "aktywna" i Zapisz
  await p.evaluate(() => { const s = document.querySelector('select[name=contract_status]'); s.value = 'active'; });
  await Promise.all([p.waitForNavigation(), p.locator('button.btn.primary', { hasText: 'Zapisz' }).first().click()]);
  out.afterSave = await card();
  if (shot) await p.screenshot({ path: shot, fullPage: true });
  out.listAfter = await row();
  out.errors = errors;
  console.log(JSON.stringify(out));
  await b.close();
})().catch(e => { console.error(e); process.exit(1); });
