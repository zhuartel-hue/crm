// Filtr dat na /faktury w prawdziwej przegladarce: klik w pole otwiera kalendarz, wybor dnia i wpisanie reka filtruja liste.
// Uzycie: node date_filter.js <adres> <haslo>; wynik JSON na stdout.
const { chromium } = require('playwright');
(async () => {
  const [base, password] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const p = await (await b.newContext({ viewport: { width: 1400, height: 900 } })).newPage();
  const errors = []; p.on('pageerror', e => errors.push(e.message));
  await p.goto(base + '/login');
  await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
  await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
  const state = () => p.evaluate(() => ({ url: location.search, od: document.querySelector('input[name=od]').value,
    do: document.querySelector('input[name=do]').value,
    rows: [...document.querySelectorAll('.card.tbl tr')].slice(1).map(r => r.textContent).join('|') }));
  const out = {};
  await p.goto(base + '/faktury'); await p.waitForTimeout(400);
  await p.click('input[name=od]'); await p.waitForTimeout(150);
  out.calendar = await p.evaluate(() => !!document.querySelector('.dp-pop .dp-d'));
  // kalendarz: miesiac z pola "od" = 2026-11 (wpisany), wybor 2. dnia
  await p.keyboard.type('1.11.2026');
  await Promise.all([p.waitForNavigation(), p.click('.dp-pop .dp-d[data-d="2"]')]); await p.waitForTimeout(300);
  out.picked = await state();
  // wpisanie reka z przecinkami (klawiatura iPhone'a) + Enter
  await p.click('input[name=do]'); await p.keyboard.type('4,11,2026');
  await Promise.all([p.waitForNavigation(), p.keyboard.press('Enter')]); await p.waitForTimeout(300);
  out.typed = await state();
  // Wyczysc w kalendarzu
  await p.click('input[name=od]');
  await Promise.all([p.waitForNavigation(), p.click('.dp-pop [data-clear]')]); await p.waitForTimeout(300);
  out.cleared = await state();
  out.errors = errors;
  console.log(JSON.stringify(out));
  await b.close();
})().catch(e => { console.error(e); process.exit(2); });
