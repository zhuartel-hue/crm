// Pasek nawigacji dokumentu (wlasciciel 3.12.2026, wariant 2): co widac zaraz po kliknieciu.
// Uzycie: node doc_nav.js <adres> <haslo> <id kontrahenta> <id WZ> <id innego kontrahenta>. Wynik JSON na stdout.
const { chromium, devices } = require('playwright');
(async () => {
  const [base, password, cid, wid, other] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const out = {};
  async function login(p) {
    await p.goto(base + '/login');
    await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
    await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
  }
  const backHref = (p) => p.evaluate(() => document.getElementById('dn-back').getAttribute('href'));
  for (const [name, opt] of [['komputer', { viewport: { width: 1280, height: 800 } }], ['iphone', { ...devices['iPhone 14'] }],
                              ['ciemny', { viewport: { width: 1280, height: 800 }, colorScheme: 'dark' }]]) {
    const ctx = await b.newContext(opt), p = await ctx.newPage();
    const errors = []; p.on('pageerror', (e) => errors.push(String(e)));
    p.on('dialog', (d) => { errors.push('natywne okno: ' + d.message()); d.dismiss(); });
    await login(p);
    const r = { errors };
    // 1. wejscie prosto w dokument (nic zapamietane): Wroc = zakladka WZ/PZ kontrahenta
    const p0 = await ctx.newPage(); // nowa karta przegladarki: nic nie zapamietane
    await p0.goto(`${base}/wz/${wid}`);
    r.direct = await backHref(p0);
    await p0.close();
    await p.goto(`${base}/wz/${wid}`);
    r.bar = await p.evaluate(() => {
      const n = document.getElementById('docnav'), t = n.querySelector('.dn-tabs'), on = t.querySelector('a.on');
      const h1 = document.querySelector('h1').getBoundingClientRect();
      return { tabs: [...t.querySelectorAll('a')].map((a) => a.textContent.trim()), on: on && on.textContent.trim(),
               acts: [...n.querySelectorAll('.dn-acts a')].map((a) => a.textContent.trim()),
               crumb: n.querySelector('.dn-crumb').textContent.replace(/\s+/g, ' ').trim(),
               tabsOneRow: new Set([...t.querySelectorAll('a')].map((a) => Math.round(a.getBoundingClientRect().top))).size === 1,
               barAboveH1: n.getBoundingClientRect().bottom <= h1.top + 1,
               page: document.documentElement.scrollWidth, vw: window.innerWidth,
               backBg: getComputedStyle(document.getElementById('dn-back')).backgroundColor,
               back: (() => { const a = document.getElementById('dn-back'), cs = getComputedStyle(a), r = a.getBoundingClientRect(),
                 c = a.nextElementSibling.getBoundingClientRect(), f = document.querySelector('.dn-acts .btn.primary'), probe = document.createElement('i');
                 probe.style.cssText = 'color:var(--accent);background:var(--accent-weak)'; document.body.appendChild(probe);
                 const pc = getComputedStyle(probe), o = { bg: cs.backgroundColor, fg: cs.color, weakBg: pc.backgroundColor, accent: pc.color,
                   fullBg: getComputedStyle(f).backgroundColor, h: Math.round(r.height), gap: Math.round(c.left - r.right),
                   midDiff: Math.abs((r.top + r.height / 2) - (c.top + c.height / 2)) }; probe.remove(); return o; })() };
    });
    // 2. z karty kontrahenta, zakladka WZ/PZ -> dokument -> Wroc wraca na te zakladke
    await p.goto(`${base}/kontrahenci/${cid}`);
    await p.click('#ktabs >> text=WZ/PZ');
    await Promise.all([p.waitForNavigation(), p.click(`.kpane[data-k=wz] a[href="/wz/${wid}"]`)]);
    r.fromCard = await backHref(p);
    await Promise.all([p.waitForNavigation(), p.click('#dn-back')]);
    r.afterBack = await p.evaluate(() => ({ url: location.pathname + location.hash, on: (document.querySelector('#ktabs a.on') || {}).textContent }));
    // 3. z listy z filtrem
    await p.goto(`${base}/wz?q=Zremb`);
    await Promise.all([p.waitForNavigation(), p.click(`a[href="/wz/${wid}"]`)]);
    r.fromList = await backHref(p);
    // 3b. prosto z karty INNEGO kontrahenta: Wroc nie prowadzi do niego, tylko do kontrahenta dokumentu
    await p.goto(`${base}/kontrahenci/${other}`);
    await p.goto(`${base}/wz/${wid}`);
    r.fromOtherCard = await backHref(p);
    await p.goto(`${base}/kontrahenci/${other}`);
    await p.goto(`${base}/wz/nowa`);
    r.fromOtherCardNoCtr = (await backHref(p)).split('#')[0];
    await p.goto(`${base}/wz/${wid}`);
    // 4. zakladka z paska otwiera karte na tej zakladce
    await Promise.all([p.waitForNavigation(), p.click('#docnav .dn-tabs >> text=Faktury')]);
    r.tabClick = await p.evaluate(() => ({ url: location.pathname + location.hash, on: (document.querySelector('#ktabs a.on') || {}).textContent }));
    // 5. edycja bez zmian: Wroc od razu, bez pytania
    await p.goto(`${base}/wz/${wid}/edytuj`);
    await Promise.all([p.waitForNavigation(), p.click('#dn-back')]);
    r.cleanLeave = await p.evaluate(() => location.pathname);
    // 6. zmiana i Wroc: pytanie; Zostan zostawia; Wyjdz bez zapisu nie zapisuje; Zapisz i wyjdz zapisuje i wychodzi
    await p.goto(`${base}/wz/${wid}/edytuj`);
    await p.fill('input[name=title]', 'Zmiana bez zapisu');
    await p.click('#dn-back');
    await p.waitForTimeout(150);
    r.dlg = await p.evaluate(() => { const d = document.querySelector('dialog.dn-dlg');
      return d && { open: d.open, buttons: [...d.querySelectorAll('button')].map((x) => x.textContent.trim()), text: d.querySelector('p').textContent }; });
    await p.click('dialog.dn-dlg >> text=Zostań');
    r.stay = await p.evaluate(() => ({ url: location.pathname, val: document.querySelector('input[name=title]').value, open: document.querySelector('dialog.dn-dlg').open }));
    await p.click('#docnav .dn-tabs >> text=Notatki');
    await Promise.all([p.waitForNavigation(), p.click('dialog.dn-dlg >> text=Wyjdź bez zapisu')]);
    r.leave = await p.evaluate(() => location.pathname + location.hash);
    r.leaveSaved = (await (await p.request.get(`${base}/wz/${wid}`)).text()).includes('Zmiana bez zapisu');
    await p.goto(`${base}/kontrahenci/${cid}`);
    await p.click('#ktabs >> text=WZ/PZ');
    await Promise.all([p.waitForNavigation(), p.click(`.kpane[data-k=wz] a[href="/wz/${wid}"]`)]);
    await Promise.all([p.waitForNavigation(), p.click('a[href$="/edytuj"]')]);
    const title = 'Opis ' + name;
    await p.fill('input[name=title]', title);
    await p.click('#dn-back');
    await p.waitForTimeout(150);
    await p.click('dialog.dn-dlg >> text=Zapisz zmiany i wyjdź');
    await p.waitForURL((u) => u.pathname === `/kontrahenci/${cid}`, { timeout: 15000 });
    await p.waitForTimeout(200);
    r.saveLeave = await p.evaluate(() => ({ url: location.pathname + location.hash, on: (document.querySelector('#ktabs a.on') || {}).textContent }));
    r.saved = (await (await p.request.get(`${base}/wz/${wid}`)).text()).includes(title);
    // 7. pasek zostaje u gory przy przewijaniu (komputer); na telefonie przewija sie z trescia
    await p.goto(`${base}/wz/${wid}/edytuj`);
    await p.evaluate(() => window.scrollTo(0, 400));
    await p.waitForTimeout(100);
    r.sticky = await p.evaluate(() => Math.round(document.getElementById('docnav').getBoundingClientRect().top));
    // 8. nowa wiadomosc: Wroc wraca do poczty (z listy), z wiadomosci: do wiadomosci
    await p.goto(`${base}/poczta`);
    await p.goto(`${base}/poczta/nowa`);
    r.mail = await p.evaluate(() => ({ href: document.getElementById('dn-back').getAttribute('href'), txt: document.getElementById('dn-back').textContent.trim(),
                                         crumb: document.querySelector('#docnav .dn-crumb').textContent.replace(/\s+/g, ' ').trim() }));
    out[name] = r;
    await ctx.close();
  }
  await b.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
