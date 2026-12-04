# Co jest na stronie sygnavo.com?

Strona sprzedażowa Sygnavo: hasło „Sygnavo. Cała firma w jednym miejscu.”, funkcje programu,
cennik (Start 0 zł, Faktury 24 zł, Firma 89 zł, Handel 139 zł, Biznes 199 zł za osobę miesięcznie),
bezpieczeństwo, częste pytania i dokumenty: regulamin, polityka prywatności, umowa powierzenia (RODO).

- Przycisk **Zaloguj** prowadzi do programu: app.sygnavo.com.
- **Wypróbuj za darmo**: do czasu uruchomienia samodzielnej rejestracji otwiera e-mail do nas.
- Dokumenty prawne są oznaczone jako projekt, dopóki nie sprawdzi ich prawnik.

Pliki strony są w repozytorium w katalogu `strona/` (instrukcja w `strona/README.md`).

## Jak działa formularz kontaktowy na sygnavo.com/kontakt?
- To główna droga kontaktu ze strony. Pola: imię i nazwisko, firma, e-mail, telefon (opcjonalnie), temat,
  wiadomość, pod spodem informacja RODO. Linki „napisz do nas” na stronie prowadzą do formularza.
- Wiadomość przychodzi mailem na adresy z **Panel Sygnavo → Powiadomienia** (domyślnie info@sygnavo.com).
  **Odpowiedz** w tym mailu trafia od razu do nadawcy formularza.
- W firmie sprzedającej Sygnavo powstaje kontrahent (albo uzupełnia się istniejący, po e-mailu lub telefonie)
  z notatką „Wiadomość ze strony sygnavo.com” i kontaktem na dziś.
- Ochrona przed botami bez cookies: ukryte pole-pułapka, minimalny czas wypełniania, limit 5 wiadomości na godzinę
  z jednego miejsca. Cloudflare Turnstile włącza się sam, gdy na serwerze są klucze TURNSTILE_SITE_KEY i TURNSTILE_SECRET.
- Adres info@sygnavo.com zostaje widoczny w stopce i w „Dane firmy”, bo wymaga tego art. 5 ust. 2 pkt 1 ustawy
  o świadczeniu usług drogą elektroniczną. Nie ma linku mailto, a adres jest zapisany tak, żeby automaty trudniej go zbierały.
