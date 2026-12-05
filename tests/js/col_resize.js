// Poszerzanie kolumn na /faktury w prawdziwej przegladarce: przeciagniecie krawedzi naglowka zmienia szerokosc,
// zostaje po odswiezeniu, tabela dalej wypelnia karte. Uzycie: node col_resize.js <adres> <haslo> <szerokosc okna>
const { chromium } = require('playwright');
(async () => {
  const [base, password, vw] = process.argv.slice(2);
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const p = await (await b.newContext({ viewport: { width: +vw || 1600, height: 900 } })).newPage();
  const errors = []; p.on('pageerror', e => errors.push(e.message));
  await p.goto(base + '/login');
  await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
  await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
  const col = (name) => p.evaluate((name) => {
    const t = document.querySelector('.card.tbl table'), card = t.parentElement;
    const th = [...t.rows[0].cells].find(c => c.textContent.trim().toUpperCase().startsWith(name));
    return { w: Math.round(th.getBoundingClientRect().width), table: Math.round(t.getBoundingClientRect().width),
             card: Math.round(card.clientWidth) };
  }, name);
  async function drag(name, dx) {
    const th = p.locator('.card.tbl table tr').first().locator('th', { hasText: new RegExp('^' + name, 'i') }).first();
    const g = await th.locator('.col-grip').boundingBox();
    const x = g.x + g.width / 2, y = g.y + g.height / 2;
    await p.mouse.move(x, y); await p.mouse.down();
    for (let i = 1; i <= 10; i++) await p.mouse.move(x + dx * i / 10, y);
    await p.mouse.up(); await p.waitForTimeout(900);  // zapis po 400 ms
  }
  const out = {};
  await p.goto(base + '/faktury'); await p.waitForTimeout(800);
  out.start = { nabywca: await col('NABYWCA'), data: await col('DATA') };
  await drag('Nabywca', 100); out.nabywcaDrag = await col('NABYWCA');
  await drag('Data', 60); out.dataDrag = await col('DATA');
  await p.reload(); await p.waitForTimeout(1000);
  out.reload = { nabywca: await col('NABYWCA'), data: await col('DATA') };
  out.errors = errors;
  console.log(JSON.stringify(out));
  await b.close();
})().catch(e => { console.error(e); process.exit(2); });
