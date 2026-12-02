// Dwuklik na krawedzi naglowka (reset kolumny) po wczesniejszym poszerzeniu: tabela bez kolumny z nazwa (np. Sprzet)
// po odswiezeniu dalej miesci sie w karcie (bez przewijania w bok). Uzycie: node col_reset.js <adres> <haslo> <szer> <sciezka>
const { chromium } = require('playwright');
(async () => {
  const [base, password, vw, path, colsArg, keyArg] = process.argv.slice(2);
  const cols = (colsArg || 'Klient:100,Lokalizacja:60').split(',').map(x => x.split(':')), key = keyArg || '/sprzet#0';
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const p = await (await b.newContext({ viewport: { width: +vw || 1280, height: 900 } })).newPage();
  const errors = []; p.on('pageerror', e => errors.push(e.message));
  await p.goto(base + '/login');
  await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', password);
  await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
  const fit = () => p.evaluate(() => {
    const t = document.querySelector('.card.tbl table'), card = t.parentElement;
    return { table: Math.round(t.getBoundingClientRect().width), card: card.clientWidth, scroll: card.scrollWidth };
  });
  const grip = async (name) => {
    const th = p.locator('.card.tbl table tr').first().locator('th', { hasText: new RegExp('^' + name, 'i') }).first();
    const g = await th.locator('.col-grip').boundingBox();
    return { x: g.x + g.width / 2, y: g.y + g.height / 2 };
  };
  async function drag(name, dx) {
    const { x, y } = await grip(name);
    await p.mouse.move(x, y); await p.mouse.down();
    for (let i = 1; i <= 10; i++) await p.mouse.move(x + dx * i / 10, y);
    await p.mouse.up(); await p.waitForTimeout(900);
  }
  async function dbl(name) { const { x, y } = await grip(name); await p.mouse.dblclick(x, y); await p.waitForTimeout(900); }
  const out = {};
  await p.goto(base + path); await p.waitForTimeout(800);
  out.start = await fit();
  for (const [n, dx] of cols) await drag(n, +dx);
  out.dragged = await fit();
  out.savedDragged = await p.evaluate(async (t) => (await fetch('/ustawienia/kolumny?t=' + encodeURIComponent(t))).json(), key);
  for (const [n] of cols) { await dbl(n); await p.waitForLoadState('load'); await p.waitForTimeout(600); }
  out.reset = await fit();
  await p.reload(); await p.waitForTimeout(1000);
  out.reload = await fit();
  out.errors = errors;
  console.log(JSON.stringify(out));
  await b.close();
})().catch(e => { console.error(e); process.exit(2); });
