// Nowy szablon (3.12.2026): wstawiony znacznik {logo} od razu widac w edytorze jako obrazek, a w polu zostaje {logo}.
// Uzycie: node template_logo_token.js <adres> <haslo>.
const { chromium } = require('playwright');
(async () => {
  const [base, password] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const p = await (await b.newContext({ viewport: { width: 1280, height: 800 } })).newPage();
  const errors = []; p.on('pageerror', (e) => errors.push(String(e)));
  await p.goto(base + '/login');
  await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
  await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
  await p.goto(base + '/szablony/nowy', { waitUntil: 'networkidle' });
  await p.locator('.hed-area').click();
  await p.click('.tag[data-tag="{logo}"]'); await p.waitForTimeout(300);
  const out = await p.evaluate(() => {
    const a = document.querySelector('.hed-area'), i = a.querySelector('img');
    return { img: !!i && i.complete && i.naturalWidth > 0, raw: a.innerText.includes('{logo}'),
             field: document.querySelector('textarea[name=body]').value };
  });
  out.errors = errors;
  await b.close();
  console.log(JSON.stringify(out));
})();
