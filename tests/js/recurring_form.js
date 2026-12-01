// Formularz umowy (faktury cykliczne) w prawdziwej przegladarce: otworz, nic nie zmieniaj, Zapisz.
// Uzycie: node recurring_form.js <adres> <haslo> <id,id,...>. Wynik JSON na stdout:
// dla kazdej umowy i widoku (komputer jasny, iPhone ciemny): widoczne pola, zdanie w naglowku, szerokosc pola e-mail.
const { chromium, devices } = require('playwright');
(async () => {
  const [base, password, ids] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const out = [];
  for (const [view, opt] of [['komputer', { viewport: { width: 1440, height: 900 } }],
                             ['iphone', { ...devices['iPhone 14'], colorScheme: 'dark' }]]) {
    const ctx = await b.newContext(opt), p = await ctx.newPage();
    const errors = []; p.on('pageerror', (e) => errors.push(String(e)));
    await p.goto(base + '/login');
    await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
    await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
    for (const id of ids.split(',')) {
      await p.goto(base + '/umowy/' + id); await p.waitForTimeout(300);
      const info = await p.evaluate(() => {
        const vis = (el) => !!el && el.getClientRects().length > 0;
        const card = document.getElementById('rec-card'), mail = document.getElementById('email_to');
        return {
          summary: document.getElementById('rec-sum-t').textContent.trim(),
          sendVisible: vis(document.getElementById('send-opts')),
          tplVisible: vis(document.getElementById('tpl').closest('div')),
          mailRatio: vis(mail) ? mail.getBoundingClientRect().width / card.getBoundingClientRect().width : null,
          overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
          rule: document.getElementById('pv-rule').textContent.trim(),
        };
      });
      await Promise.all([p.waitForNavigation(), p.click('form button.btn.primary')]);
      out.push(Object.assign({ id, view, url: p.url() }, info));
    }
    out.push({ view, errors });
    await ctx.close();
  }
  await b.close();
  console.log(JSON.stringify(out));
})();
