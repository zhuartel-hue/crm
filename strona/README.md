# Strona sprzedażowa sygnavo.com

Statyczna strona (bez bazy, bez skryptów po stronie serwera). Serwuje ją Caddy na sygnavo-1
z katalogu `strona/public` (blok `SITE_DOMAIN` w `deploy/serwer/Caddyfile`).

- `src/index.html`, `src/cennik.html`: treść stron, `src/_plany.html`: karty planów (wspólne).
- `prawne/*.md`: regulamin, polityka prywatności, umowa powierzenia (kopie projektów z
  `sygnavo/umowy-prawne/zrodla`). Na stronie oznaczone jako projekt i `noindex`, dopóki nie sprawdzi ich prawnik.
- `public/`: gotowe pliki. Po każdej zmianie uruchom `python3 build.py` (potrzebny `pandoc`) i zatwierdź `public/`.
- Linki do programu: stałe `APP`, `LOGIN`, `TRIAL` w `build.py`. Samodzielnej rejestracji jeszcze nie ma,
  więc „Wypróbuj za darmo” otwiera e-mail. Gdy powstanie `/rejestracja`, zmień `TRIAL`.

Włączenie na serwerze: w `/etc/sygnavo/serwer.env` ustaw `SITE_DOMAIN=sygnavo.com, www.sygnavo.com`,
w Cloudflare rekordy A `@` i `www` na 188.245.222.137 (bez proxy, żeby Caddy dostał certyfikat),
potem `zainstaluj.sh` i `docker compose up -d caddy` (nowa zmienna i katalog w kontenerze).
