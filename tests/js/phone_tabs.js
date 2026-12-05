// iPhone: wszystkie zakladki zaplaty na /faktury mieszcza sie na ekranie. Uzycie: node phone_tabs.js <adres> <haslo>
const { chromium, devices } = require('playwright');
(async () => {
  const [base, password] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const p = await (await b.newContext({ ...devices['iPhone 13'] })).newPage();
  await p.goto(base + '/login');
  await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
  await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
  await p.goto(base + '/faktury'); await p.waitForTimeout(600);
  console.log(JSON.stringify(await p.evaluate(() => ({
    vw: document.documentElement.clientWidth, page: document.documentElement.scrollWidth,
    tabs: [...document.querySelectorAll('.inv-tabs .folders a')].map(a => {
      const r = a.getBoundingClientRect(); return { t: a.textContent.trim(), left: Math.round(r.left), right: Math.round(r.right) };
    }) }))));
  await b.close();
})().catch(e => { console.error(e); process.exit(2); });
