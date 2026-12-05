// Pole "Do" w "Napisz e-mail" na karcie kontrahenta (wlasciciel 4.12.2026: "powinna sie wyswietlac lista osob
// dostepnych u danego kontrahenta"): co widac zaraz po kliknieciu w pole i po wpisaniu fragmentu nazwiska.
// Uzycie: node contractor_mail_people.js <adres> <haslo> <id kontrahenta> <katalog zrzutow lub "">.
const { chromium, devices } = require('playwright');
(async () => {
  const [base, password, cid, shots, eid] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const out = {};
  const shot = async (p, n) => { if (shots) await p.screenshot({ path: `${shots}/${n}.png` }); };
  // Widoczna lista pod polem: teksty pozycji, czy jest na ekranie i czy nic jej nie zaslania.
  const list = (p, sel) => p.evaluate((sel) => {
    const inp = document.querySelector(sel);
    const l = [...document.querySelectorAll('.ls-list')].find((x) => !x.hidden);
    if (!l) return { visible: false, items: [] };
    const r = l.getBoundingClientRect(), ir = inp.getBoundingClientRect();
    const btns = [...l.querySelectorAll('button')];
    return { visible: true, items: btns.map((x) => x.querySelector('span').textContent + (x.querySelector('small') ? ' | ' + x.querySelector('small').textContent : '')),
             off: btns.map((x) => x.classList.contains('off')),
             below: Math.round(r.top - ir.bottom), inputTop: Math.round(ir.top),
             shown: btns.filter((x) => x.getBoundingClientRect().bottom <= (() => { const t = [...document.querySelectorAll('.tabs')].find((x) => getComputedStyle(x).position === 'fixed');
               return t ? t.getBoundingClientRect().top : window.innerHeight; })()).length, l: Math.round(r.left), r: Math.round(r.right), vw: window.innerWidth,
             hit: btns.every((x) => { const q = x.getBoundingClientRect(); if (q.bottom > window.innerHeight) return true;
               const h = document.elementFromPoint(q.left + 10, q.top + q.height / 2); return h === x || x.contains(h); }) };
  }, sel);
  for (const [name, opt, theme] of [['komputer', { viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2 }, ''],
                                     ['ciemny', { viewport: { width: 1280, height: 800 }, colorScheme: 'dark' }, 'ciemny'],
                                     ['iphone', { ...devices['iPhone 14'] }, '']]) {
    const ctx = await b.newContext(opt), p = await ctx.newPage();
    const errors = []; p.on('pageerror', (e) => errors.push(String(e)));
    await p.goto(base + '/login');
    await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
    await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
    await p.goto(`${base}/kontrahenci/${cid}`);
    if (theme) await p.evaluate((t) => document.documentElement.setAttribute('data-theme', t), theme);
    const r = { errors };
    await p.click('#ktabs a[href="#maile"]');
    await p.click('#napisz > summary');
    const TO = '#napisz input[name=to]';
    r.start = await p.inputValue(TO);
    // 1) samo klikniecie w pole: od razu lista osob kontrahenta (bez wpisywania)
    await p.click(TO);
    await p.waitForTimeout(500);
    r.click = await list(p, TO);
    await shot(p, `1-klik-${name}`);
    // 2) wpisanie fragmentu nazwiska (jak wlasciciel: "kwia") zaweza liste
    await p.fill(TO, '');
    await p.type(TO, 'kwia', { delay: 40 });
    await p.waitForTimeout(600);
    r.typed = await list(p, TO);
    await shot(p, `2-kwia-${name}`);
    // 3) wybor osoby wpisuje jej adres
    await p.click('.ls-list:not([hidden]) button:first-child');
    await p.waitForTimeout(150);
    r.picked = await p.inputValue(TO);
    r.afterPick = await list(p, TO);
    // 4) ponowne klikniecie: lista znowu (do dopisania drugiej osoby); osoba bez e-maila nie da sie wybrac
    await p.click(TO);
    await p.waitForTimeout(500);
    r.again = await list(p, TO);
    const offBtn = await p.$('.ls-list:not([hidden]) button.off');
    if (offBtn) { await offBtn.click({ force: true }); await p.waitForTimeout(150); }
    r.afterOff = await p.inputValue(TO);
    // 5) Esc zamyka liste
    await p.keyboard.press('Escape');
    r.esc = await list(p, TO);
    await shot(p, `3-po-wyborze-${name}`);
    // 6) regresja: pelny edytor z karty (kontrahent w adresie) i zwykla nowa wiadomosc z Poczty
    await p.goto(`${base}/poczta/nowa?kontrahent=${cid}&wroc=/kontrahenci/${cid}`);
    await p.click('#c-to');
    await p.waitForTimeout(500);
    r.fullEditor = await list(p, '#c-to');
    await p.goto(`${base}/poczta/nowa`);
    await p.click('#c-to');
    await p.waitForTimeout(500);
    r.plainClick = await list(p, '#c-to');
    await p.type('#c-to', 'kwia', { delay: 40 });
    await p.waitForTimeout(600);
    r.plainTyped = await list(p, '#c-to');
    // 7) kontrahent bez osob i bez e-maila: zamiast pustki podpowiedz "Dodaj osobe" (nowa karta, mail zostaje)
    await p.goto(`${base}/kontrahenci/${eid}`);
    await p.click('#ktabs a[href="#maile"]');
    await p.click('#napisz > summary');
    await p.click(TO);
    await p.waitForTimeout(500);
    r.empty = await list(p, TO);
    await shot(p, `4-bez-osob-${name}`);
    const [pop] = await Promise.all([ctx.waitForEvent('page'), p.click('.ls-list:not([hidden]) button.ls-add')]);
    r.emptyPopup = pop.url();
    r.emptyValue = await p.inputValue(TO);
    out[name] = r;
    await ctx.close();
  }
  await b.close();
  process.stdout.write(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
