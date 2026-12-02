// "Zaplanuj" w prawdziwej przegladarce, na komputerze i na iPhonie (390x844, dolny pasek menu).
// Uzycie: node mail_schedule.js <adres> <haslo> <id faktury>. Wynik JSON na stdout, po jednym wpisie na widok:
// - coversGo: czy dolny pasek menu zaslania przycisk "Zaplanuj: ..." (ma byc false),
// - typedUrl: godzina "830" (iPhone "930") wpisana i od razu klik Zaplanuj (pole ma fokus) -> url po zapisie,
// - enterUrl: Enter w polu godziny -> ma zaplanowac (nie zapisac roboczej),
// - burst: url po 6 szybkich kliknieciach.
const { chromium, devices } = require('playwright');
(async () => {
  const [base, password, inv] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const out = [];
  const views = [['komputer', { viewport: { width: 1280, height: 800 } }, '10'],
                 ['iphone', { ...devices['iPhone 14'], viewport: { width: 390, height: 844 } }, '11']];
  for (const [view, opt, hh] of views) {
    const ctx = await b.newContext(opt), p = await ctx.newPage();
    const errors = []; p.on('pageerror', (e) => errors.push(String(e)));
    await p.goto(base + '/login');
    await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
    await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
    const r = { view, errors };
    const openSheet = async (url) => {
      await p.goto(base + url);
      if (await p.locator('input[name=to]').inputValue() === '') await p.fill('input[name=to]', 'klient@example.invalid');
      await p.click('.sched-open'); await p.waitForTimeout(150);
    };
    // 1) przycisk Zaplanuj nie jest pod dolnym paskiem
    await openSheet('/poczta/nowa?faktura=' + inv);
    r.coversGo = await p.evaluate(() => {
      const go = document.querySelector('.sched-go').getBoundingClientRect();
      const x = go.left + go.width / 2, y = go.top + go.height / 2;
      const hit = document.elementFromPoint(x, y);
      return !(hit && hit.closest('.sched-go')) || go.bottom > window.innerHeight;
    });
    // 2) "830" i od razu klik (bez opuszczania pola)
    await p.fill('input[name=send_date]', '05.03.2027');
    await p.click('input[name=send_time]'); await p.fill('input[name=send_time]', view === 'iphone' ? '930' : '830');
    await Promise.all([p.waitForNavigation(), p.locator('.sched-go').click({ force: true })]);
    r.typedUrl = p.url();
    // 3) Enter w polu godziny
    await openSheet('/poczta/nowa');
    await p.fill('input[name=subject]', 'Enter ' + view);
    await p.fill('input[name=send_date]', '05.03.2027');
    await p.click('input[name=send_time]'); await p.fill('input[name=send_time]', hh + '15');
    await Promise.all([p.waitForNavigation(), p.press('input[name=send_time]', 'Enter')]);
    r.enterUrl = p.url();
    // 4) seria klikniec
    await openSheet('/poczta/nowa');
    await p.fill('input[name=subject]', 'Seria ' + view);
    await p.fill('input[name=send_date]', '05.03.2027'); await p.fill('input[name=send_time]', hh + ':45');
    await Promise.all([p.waitForNavigation(), p.evaluate(async () => {
      const g = document.querySelector('.sched-go');
      for (let i = 0; i < 6; i++) { g.click(); await new Promise((res) => setTimeout(res, 30)); }
    }).catch(() => {})]);
    r.burstUrl = p.url();
    out.push(r);
    await ctx.close();
  }
  await b.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
