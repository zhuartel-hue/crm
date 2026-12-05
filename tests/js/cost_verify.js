// Koszty: weryfikacja z okna podgladu na liscie. Sprawdza to, co widzi uzytkownik zaraz po kliknieciu (2.12.2026:
// wlasciciel klikal Zweryfikuj i "nic sie nie zmienialo", bo wiersz znikal). Uzycie: node cost_verify.js <adres> <haslo> <szer> <zrzut>
const { chromium } = require('playwright');
(async () => {
  const [base, password, vw, shot] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const p = await (await b.newContext({ viewport: { width: +vw || 1280, height: 900 } })).newPage();
  const errors = []; p.on('pageerror', e => errors.push(e.message));
  await p.goto(base + '/login');
  await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
  await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
  await p.goto(base + '/koszty?status=new'); await p.waitForTimeout(300);
  const state = () => p.evaluate(() => {
    const cnt = (s) => +document.querySelector('.folders a[href="/koszty?status=' + s + '"] .cnt').textContent;
    const rows = [...document.querySelectorAll('.card.tbl table tr')].slice(1).map((tr) => {
      const st = tr.querySelector('.pv-open, .pv-state');
      return { num: tr.querySelector('td a').textContent.trim(), status: st && st.textContent.trim(),
               ok: !!(st && st.classList.contains('ok')), btn: !!tr.querySelector('.pv-open'),
               bg: getComputedStyle(tr.querySelector('td')).backgroundColor };
    });
    const t = document.getElementById('pv-toast');
    return { rows, n: cnt('new'), acc: cnt('accepted'), rej: cnt('rejected'), url: location.href,
             dialog: document.getElementById('pv').open, title: document.getElementById('pv-title').textContent,
             toast: t.hidden ? '' : t.textContent.replace(/\s+/g, ' ').trim(),
             toastVisible: !t.hidden && t.getBoundingClientRect().height > 0 };
  });
  const out = { start: await state() };
  await p.locator('.pv-open').first().click(); await p.waitForTimeout(300);
  out.opened = await state();
  await p.click('#pv-next'); await p.waitForTimeout(800);
  out.afterNext = await state();
  await p.click('#pv-ok'); await p.waitForTimeout(800);
  out.afterOk = await state();
  if (shot) await p.screenshot({ path: shot });
  await p.click('#pv-undo'); await p.waitForTimeout(800);
  out.afterUndo = await state();
  await p.locator('.pv-open').last().click(); await p.waitForTimeout(300);
  await p.click('#pv-form button[value=rejected]'); await p.waitForTimeout(800);
  out.afterReject = await state();
  await p.reload(); await p.waitForTimeout(300);
  out.reload = await state();
  out.errors = errors;
  console.log(JSON.stringify(out));
  await b.close();
})();
