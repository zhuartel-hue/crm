// Przekaz dalej (wlasciciel 3.12.2026): co widac po kazdym kliknieciu. Uzycie:
// node mail_forward.js <adres> <haslo> <id maila z zalacznikiem> <id kontrahenta> <katalog zrzutow lub "">.
// Wynik JSON: kroki z kolorami przyciskow, widocznoscia menu, formularzem, podpowiedziami i ekranem po wyslaniu.
const { chromium, devices } = require('playwright');
const imgs = (frameSel) => (sel) => { const f = document.querySelector(sel); const d = f && f.contentDocument; const o = {};
  ['wide', 'spacer'].forEach((id) => { const i = d && d.getElementById(id); const b = i ? i.getBoundingClientRect() : { width: 0, height: 0 };
    o[id] = { w: Math.round(b.width), h: Math.round(b.height * 10) / 10 }; }); return o; };
(async () => {
  const [base, password, mid, cid, shots] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const out = {};
  const login = async (p) => {
    await p.goto(base + '/login');
    await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
    await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
  };
  const colors = (p) => p.evaluate(() => {
    const c = (s) => { const e = document.querySelector(s); if (!e) return null; const st = getComputedStyle(e), r = e.getBoundingClientRect();
      return { bg: st.backgroundColor, fg: st.color, h: Math.round(r.height), w: Math.round(r.width), top: Math.round(r.top), text: e.textContent.trim() }; };
    return { back: c('.row a.btn.primary.eqw'), reply: c('.btn.reply'), fwd: c('.btn.fwd'), del: c('.btn.del'), arch: c('.btn.arch'),
             page: document.documentElement.scrollWidth, vw: window.innerWidth };
  });
  const shot = async (p, name) => { if (shots) await p.screenshot({ path: `${shots}/${name}.png` }); };
  let r_early = null;
  for (const [name, opt, theme] of [['komputer', { viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2 }, ''],
                                     ['ciemny', { viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2, colorScheme: 'dark' }, 'ciemny'],
                                     ['iphone', { ...devices['iPhone 14'] }, '']]) {
    const ctx = await b.newContext(opt), p = await ctx.newPage();
    const errors = []; p.on('pageerror', (e) => errors.push(String(e)));
    await login(p);
    // Obrazki pobieraja sie wolno (jak 2,3 MB): ramka ma miec wysokosc tresci od razu, nie 150 px.
    await p.route('**/cid/**', async (route) => { await new Promise((res) => setTimeout(res, 2500)); await route.continue().catch(() => {}); });
    await p.goto(`${base}/poczta/${mid}`, { waitUntil: 'domcontentloaded' });
    await p.waitForTimeout(700);
    r_early = await p.evaluate(() => ({ h: Math.round(document.getElementById('mail-frame').getBoundingClientRect().height) }));
    await p.unroute('**/cid/**');
    await p.goto(`${base}/poczta/${mid}`);
    await p.waitForTimeout(500);
    if (theme) { await p.evaluate((t) => document.documentElement.setAttribute('data-theme', t), theme); }
    const r = { errors, before: await colors(p), early: r_early, viewImgs: await p.evaluate(imgs(), '#mail-frame') };
    if (name === 'iphone') await shot(p, '0-mail-obrazki-iphone');
    await shot(p, `1-mail-${name}`);
    await p.click('summary.btn.fwd');
    await p.waitForTimeout(150);
    r.menu = await p.evaluate(() => { const m = document.querySelector('.fwd-menu'); const b = m.getBoundingClientRect();
      return { visible: m.checkVisibility(), l: Math.round(b.left), r: Math.round(b.right), items: [...m.querySelectorAll('a')].map((a) => a.textContent.trim()),
               vw: window.innerWidth, bg: getComputedStyle(m).backgroundColor }; });
    r.menuHit = await p.evaluate(() => [...document.querySelectorAll('.fwd-menu a')].every((a) => {
      const b = a.getBoundingClientRect(); const hit = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
      return hit === a || a.contains(hit); }));
    await shot(p, `2-menu-${name}`);
    await p.click('h1');  // klik obok (tytul maila): menu sie zamyka
    await p.waitForTimeout(100);
    r.menuAfterOutside = await p.evaluate(() => { const m = document.querySelector('.fwd-menu'); return document.querySelector('details.fwd-dd').open || m.checkVisibility(); });
    await p.click('summary.btn.fwd');
    await Promise.all([p.waitForNavigation(), p.click('.fwd-menu a:first-child')]);
    if (theme) { await p.evaluate((t) => document.documentElement.setAttribute('data-theme', t), theme); }
    await p.waitForFunction(() => { const f = document.getElementById('fwd-frame'); const d = f && f.contentDocument;
      const i = d && d.getElementById('logo-jan'); return i && i.complete && i.naturalWidth > 0 && parseInt(f.style.height || '0') > 40; }, null, { timeout: 8000 }).catch(() => {});
    r.compose = await p.evaluate(() => ({ frame: (() => { const f = document.getElementById('fwd-frame'); const d = f && f.contentDocument;
        if (!d) return {}; const i = d.getElementById('logo-jan');
        return { text: d.body.innerText.slice(0, 80), img: i ? i.naturalWidth : 0, h: Math.round(f.getBoundingClientRect().height),
                 imgs: (() => { const o = {}; ['wide', 'spacer'].forEach((id) => { const x = d.getElementById(id); const b = x ? x.getBoundingClientRect() : { width: 0, height: 0 };
                   o[id] = { w: Math.round(b.width), h: Math.round(b.height * 10) / 10 }; }); return o; })() }; })(), h1: document.querySelector('h1').textContent.trim(), subject: document.querySelector('[name=subject]').value,
      to: document.querySelector('#c-to').value, focus: document.activeElement && document.activeElement.id,
      from: (document.querySelector('.c-from-fixed') || {}).value || '', atts: [...document.querySelectorAll('[name=fwd_att]')].map((x) => x.checked),
      quote: !!document.querySelector('.fwd-h') && document.querySelector('.fwd-h').offsetParent !== null,
      page: document.documentElement.scrollWidth, vw: window.innerWidth }));
    if (shots) await p.screenshot({ path: `${shots}/3-formularz-${name}.png`, fullPage: true });
    await p.click('#c-to');
    await p.keyboard.type('dostaw', { delay: 30 });
    await p.waitForTimeout(700);
    r.suggest = await p.evaluate(() => [...document.querySelectorAll('.ls-list *')]
      .filter((e) => e.offsetParent && e.children.length === 0).map((e) => e.textContent.trim()).filter(Boolean).slice(0, 6));
    await shot(p, `4-podpowiedzi-${name}`);
    if (name === 'komputer') {
      // Najpierw blad (brak odbiorcy): zaznaczony zalacznik ma zostac zaznaczony.
      await p.fill('#c-to', '');
      await p.evaluate(() => { document.querySelector('form.compose').noValidate = true; });
      await Promise.all([p.waitForNavigation(), p.click('button[name=action][value=send]')]);
      r.errorAtts = await p.evaluate(() => [...document.querySelectorAll('[name=fwd_att]')].map((x) => x.checked));
      await p.fill('#c-to', 'szef@firma.test');
      await Promise.all([p.waitForNavigation(), p.click('button[name=action][value=send]')]);
      r.after = await p.evaluate(() => ({ url: location.pathname + location.search, text: document.body.innerText.slice(0, 600) }));
      await shot(p, '5-po-wyslaniu-komputer');
      await p.goto(`${base}/kontrahenci/${cid}#maile`);
      await p.waitForTimeout(200);
      await p.click('.kpane:not([hidden]) details summary.ml-row');
      await p.waitForTimeout(150);
      r.card = await p.evaluate(() => { const f = document.querySelector('details[open] .btn.fwd'); const rp = document.querySelector('details[open] .btn.reply');
        const g = (e) => e && { bg: getComputedStyle(e).backgroundColor, h: Math.round(e.getBoundingClientRect().height), top: Math.round(e.getBoundingClientRect().top) };
        return { fwd: g(f), reply: g(rp) }; });
      await p.click('details[open] summary.btn.fwd');
      await p.waitForTimeout(150);
      // Menu nie jest uciete przez liste: w srodku kazdej pozycji klik trafia w te pozycje.
      r.cardMenu = await p.evaluate(() => [...document.querySelectorAll('details.fwd-dd[open] .fwd-menu a')].map((a) => {
        const b = a.getBoundingClientRect(); const hit = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
        return { text: a.textContent.trim(), hit: hit === a || a.contains(hit) }; }));
      await shot(p, '6-karta-kontrahenta-komputer');
      await Promise.all([p.waitForNavigation(), p.click('details.fwd-dd[open] .fwd-menu a:last-child')]);
      r.cardCompose = await p.evaluate(() => ({ url: location.pathname + location.search, h1: document.querySelector('h1').textContent.trim(),
        atts: document.querySelectorAll('[name=fwd_att]').length }));
      // Wyslij bez odbiorcy (pole "Do" puste, omijamy podpowiedz przegladarki): blad, dane i powrot zostaja.
      await p.evaluate(() => { document.querySelector('form.compose').noValidate = true; });
      await Promise.all([p.waitForNavigation(), p.click('button[name=action][value=send]')]);
      r.cardError = await p.evaluate(() => ({ text: document.body.innerText.slice(0, 1500), back: document.querySelector('[name=back]').value }));
      await shot(p, '7-blad-wysylki-komputer');
      await p.fill('#c-to', 'anna@firma.test');
      await Promise.all([p.waitForNavigation(), p.click('button[name=action][value=send]')]);
      r.cardSent = await p.evaluate(() => ({ url: location.pathname, text: document.body.innerText.slice(0, 800) }));
      await shot(p, '8-po-wyslaniu-karta-komputer');
    }
    out[name] = r;
    await ctx.close();
  }
  await b.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
