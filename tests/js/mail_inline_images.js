// Obrazek w tresci nowej wiadomosci (wlasciciel 3.12.2026): przycisk "🖼 Obraz" i wklejenie zrzutu (Ctrl+V) wstawiaja
// obrazek w miejscu kursora; miesci sie w polu na komputerze i telefonie 390 px.
// Uzycie: node mail_inline_images.js <adres> <haslo> <plik png>.
const { chromium, devices } = require('playwright');
const fs = require('fs');
(async () => {
  const [base, password, png] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const out = {};
  for (const [name, opt] of [['komputer', { viewport: { width: 1280, height: 800 } }], ['telefon', { ...devices['iPhone 14'], viewport: { width: 390, height: 664 } }]]) {
    const ctx = await b.newContext(opt), p = await ctx.newPage();
    const errors = []; p.on('pageerror', (e) => errors.push(String(e))); p.on('dialog', (d) => { errors.push('dialog: ' + d.message()); d.dismiss(); });
    await p.goto(base + '/login');
    await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
    await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
    await p.goto(base + '/poczta/nowa');
    await p.locator('.hed-area').click();
    await p.keyboard.press('Control+A'); await p.keyboard.press('Delete');
    await p.keyboard.type('Pierwszy'); await p.keyboard.press('Enter'); await p.keyboard.type('Ostatni');
    await p.keyboard.press('ArrowUp'); await p.keyboard.press('End'); await p.keyboard.press('Enter');
    const [fc] = await Promise.all([p.waitForEvent('filechooser'), p.click('.hed-bar button[title^="Wstaw obrazek"]')]);
    await fc.setFiles(png); await p.waitForTimeout(600);
    await p.keyboard.press('Control+End'); await p.keyboard.press('Enter');
    const b64 = fs.readFileSync(png).toString('base64');
    await p.evaluate((b64) => {
      const bin = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)), dt = new DataTransfer();
      dt.items.add(new File([bin], 'image.png', { type: 'image/png' }));
      document.querySelector('.hed-area').dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }));
    }, b64);
    await p.waitForTimeout(600);
    out[name] = await p.evaluate(() => {
      const a = document.querySelector('.hed-area'), v = document.getElementById('c-body').value, imgs = [...a.querySelectorAll('img')];
      return { n: imgs.length, fit: imgs.every((i) => i.getBoundingClientRect().width <= a.clientWidth),
               order: v.indexOf('Pierwszy') < v.indexOf('data:image/') && v.indexOf('data:image/') < v.indexOf('Ostatni'),
               last: v.lastIndexOf('data:image/') > v.indexOf('Ostatni'), page: document.documentElement.scrollWidth <= window.innerWidth };
    });
    out[name].errors = errors;
    await ctx.close();
  }
  await b.close();
  console.log(JSON.stringify(out));
})();
