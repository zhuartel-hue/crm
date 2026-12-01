// Wielkosc liter w prawdziwej przegladarce: rozmiar tekstu i brak przewijania strony w bok przy najwiekszych literach.
// Uzycie: node font_size.js <adres>. Wynik JSON na stdout: {std, big, overflow: [..]}.
const { chromium, devices } = require('playwright');
const PAGES = ['/', '/faktury', '/oferty', '/zamowienia', '/kontrahenci', '/kontrahenci/1', '/kontrahenci/nowy', '/faktury/1',
  '/faktury/nowa', '/oferty/nowa', '/poczta', '/konto', '/ustawienia', '/operator', '/naleznosci', '/umowy', '/produkty'];
async function login(ctx, base) {
  const p = await ctx.newPage();
  await p.goto(base + '/login');
  await p.fill('input[name=login]', 'admin'); await p.fill('input[name=password]', 'test-haslo');
  await Promise.all([p.waitForNavigation(), p.press('input[name=password]', 'Enter')]);
  return p;
}
(async () => {
  const base = process.argv[2];
  const b = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const res = { overflow: [] };
  for (const [name, opts] of [['1280', { viewport: { width: 1280, height: 900 } }], ['iphone', { ...devices['iPhone 13'] }]]) {
    const ctx = await b.newContext(opts);
    const p = await login(ctx, base);
    await p.request.post(base + '/konto/litery', { form: { size: 'standard' } });
    await p.goto(base + '/faktury');
    res.std = await p.evaluate(() => getComputedStyle(document.body).fontSize);
    // stary blad: na telefonie pole NIP w Ustawieniach mialo ok. 18 px szerokosci (pusta druga kolumna siatki)
    await p.goto(base + '/ustawienia');
    res['nip_' + name] = await p.evaluate(() => Math.round(document.getElementById('f_nip').getBoundingClientRect().width));
    await p.request.post(base + '/konto/litery', { form: { size: 'najwieksza' } });
    for (const u of PAGES) {
      await p.goto(base + u, { waitUntil: 'networkidle' });
      const o = await p.evaluate(() => {
        const de = document.documentElement;
        return { fs: getComputedStyle(document.body).fontSize, sw: de.scrollWidth, cw: de.clientWidth };
      });
      res.big = o.fs;
      if (o.sw > o.cw + 1) res.overflow.push(`${name} ${u}: ${o.sw} > ${o.cw}`);
    }
    await ctx.close();
  }
  console.log(JSON.stringify(res));
  await b.close();
})();
