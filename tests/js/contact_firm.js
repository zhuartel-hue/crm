// Osoba kontaktowa: pole Firma w pierwszym wierszu obok nazwiska (wlasciciel 2.12.2026). Sprawdza uklad na ekranie
// oraz to, co widac po kazdym kliknieciu: zmiana firmy z podpowiedzi, zapis, zapis bez firmy.
// Uzycie: node contact_firm.js <adres> <haslo> <id osoby> <fragment nowej firmy> <katalog zrzutow>
const { chromium } = require('playwright');
(async () => {
  const [base, password, pid, query, dir] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 } });
  const p = await ctx.newPage();
  const errors = []; p.on('pageerror', e => errors.push(e.message));
  await p.goto(base + '/login');
  await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
  await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
  const layout = () => p.evaluate(() => {
    const box = n => { const el = document.querySelector('input[name=' + n + ']').closest('div'); const r = el.getBoundingClientRect(); return { top: Math.round(r.top), left: Math.round(r.left), right: Math.round(r.right), w: Math.round(r.width) }; };
    const f = document.getElementById('k-firma'); const r = f.getBoundingClientRect();
    const lab = f.querySelector('label');
    return { imie: box('first_name'), nazwisko: box('last_name'), stanowisko: box('position'), telefon2: box('phone2'),
      firma: { top: Math.round(r.top), left: Math.round(r.left), right: Math.round(r.right), w: Math.round(r.width) },
      label: lab.textContent.replace(/\s+/g, ' ').trim(), link: (lab.querySelector('a') || {}).href || '',
      value: f.querySelector('.picker input').value, selectHidden: f.querySelector('select').hidden,
      pageW: document.documentElement.scrollWidth, viewW: innerWidth,
      flash: (document.querySelector('.flash, .toast, [role=status]') || {}).textContent || '', url: location.pathname };
  });
  const out = {};
  await p.goto(base + '/kontakty/' + pid); await p.waitForTimeout(200);
  out.desk = await layout();
  await p.screenshot({ path: dir + '/1-komputer.png' });
  await p.click('#k-firma .picker input'); await p.keyboard.type(query); await p.waitForTimeout(200);
  out.sugg = await p.$$eval('#k-firma .picker-list:not([hidden]) button', bs => bs.map(x => x.textContent));
  await p.click('#k-firma .picker-list button >> nth=0'); await p.waitForTimeout(100);
  out.afterPick = await layout();
  await Promise.all([p.waitForNavigation(), p.click('button.primary')]); await p.waitForTimeout(200);
  out.afterSave = { url: await p.evaluate(() => location.pathname), text: (await p.textContent('body')).replace(/\s+/g, ' ') };
  await p.goto(base + '/kontakty/' + pid); await p.waitForTimeout(200);
  out.reopened = await layout();
  await p.fill('#k-firma .picker input', ''); await p.waitForTimeout(100);
  await Promise.all([p.waitForNavigation(), p.click('button.primary')]); await p.waitForTimeout(200);
  out.afterClear = { url: await p.evaluate(() => location.pathname), text: (await p.textContent('body')).replace(/\s+/g, ' ') };
  await p.goto(base + '/kontakty/' + pid); await p.waitForTimeout(200);
  out.noFirm = await layout();
  for (const [w, name] of [[1000, '2-1000'], [390, '3-telefon']]) {
    await p.setViewportSize({ width: w, height: 900 }); await p.waitForTimeout(150);
    out['w' + w] = await layout();
    await p.screenshot({ path: dir + '/' + name + '.png' });
  }
  out.errors = errors;
  console.log(JSON.stringify(out));
  await b.close();
})();
