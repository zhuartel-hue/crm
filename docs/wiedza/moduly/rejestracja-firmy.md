# Rejestracja nowej firmy i okres próbny
Aktualizacja: 2026-11-30 · wersja: migracja 0113

## Do czego służy
Każda firma może sama założyć konto w Sygnavo przyciskiem **Wypróbuj za darmo** na sygnavo.com albo linkiem
**Zarejestruj firmę** na stronie logowania (adres: `/rejestracja`, np. `/rejestracja?plan=firma&okres=rok`).
Nowa firma dostaje pusty program: bez kontrahentów, faktur i ustawień innych klientów.

## Jak się zarejestrować
1. Wpisz **NIP** i kliknij **Pobierz dane**. Nazwę, adres i rachunek uzupełnimy z GUS (REGON) i białej listy VAT.
   Sprawdź je i popraw, jeśli trzeba.
2. Podaj imię i nazwisko, **e-mail** (to będzie login) i hasło (co najmniej 10 znaków).
3. Wybierz plan, który chcesz testować i potem używać (Start, Faktury, Firma, Handel, Biznes) i sposób płatności:
   miesięcznie albo rocznie (płacisz za 10 miesięcy, 2 miesiące gratis).
4. Odpowiedz na proste pytanie zabezpieczające i zaakceptuj Regulamin oraz Umowę powierzenia
   przetwarzania danych.
5. Kliknij link z e-maila „Sygnavo: potwierdź rejestrację firmy” (działa 48 godzin), a potem **Aktywuj konto**.
   Od razu jesteś zalogowany jako właściciel firmy.

## Okres próbny
- Przez **14 dni** korzystasz za darmo z planu wybranego przy rejestracji, bez karty.
- 3 dni i 1 dzień przed końcem dostajesz e-mail z przypomnieniem i linkiem do Ustawienia → Plan i płatność.
- Po okresie próbnym, jeśli nie opłacisz planu, konto samo przechodzi na darmowy plan **Start**.
  Żadne dane nie są usuwane; moduły spoza planu Start tylko znikają z menu, dopóki nie wybierzesz planu.
- Okres próbny przysługuje raz na NIP.

## Bezpieczeństwo
- Firma z tym samym NIP-em albo e-mail, który ma już konto, nie założy drugiego konta.
  Pracownicy firmy dostają dostęp od właściciela (Ustawienia → Użytkownicy).
- Zabezpieczenie przed robotami (pytanie albo Cloudflare Turnstile) i limity prób: 5 rejestracji na godzinę
  z jednego miejsca, 3 na dobę na jeden e-mail, 30 sprawdzeń NIP-u na godzinę.
- Hasło zapisujemy tylko jako skrót. Przy organizacji zapisujemy wersję zaakceptowanego Regulaminu,
  datę i e-mail osoby, która go zaakceptowała.
- Niepotwierdzone zgłoszenia usuwamy po 7 dniach.

## Dla obsługi Sygnavo
- W Panelu Sygnavo przy firmie widać „próbny do …” i plan wybrany przy rejestracji.
- **Usunięcie firmy z rejestracji** (np. testowej): Panel Sygnavo → firma → „Usuń tę firmę całkowicie”.
  Trzeba wpisać dokładną nazwę i kod 2FA. Znika organizacja, jej firmy, konta i wszystkie dane (faktury,
  kontrahenci, maile, pliki). Działa tylko dla firm założonych przez rejestrację, nigdy dla planu wewnętrznego
  ani własnej organizacji. Po usunięciu ten sam NIP i e-mail mogą zarejestrować się od nowa.
- Rejestracja na produkcji działa dopiero po ustawieniu `REJESTRACJA=tak` w `.env` (gdy dokumenty prawne
  są gotowe). W panelu testowym działa zawsze, a link aktywacyjny pokazuje się na ekranie (bez maili).
- Inne ustawienia: `OKRES_PROBNY_DNI` (14), `WERSJA_REGULAMINU`, `REGULAMIN_URL`, `UMOWA_POWIERZENIA_URL`,
  `POLITYKA_PRYWATNOSCI_URL`, `TURNSTILE_SITE_KEY` i `TURNSTILE_SECRET` (Cloudflare Turnstile, opcjonalnie).
- **Powiadomienia dla właściciela Sygnavo** (Panel Sygnavo → Powiadomienia): e-mail z info@sygnavo.com, gdy
  nowa firma założy konto, klient zmieni plan albo dokupi miejsce i gdy skończy się okres próbny bez opłaty.
  Adresy (kilka po przecinku) ustawiasz na tej stronie; bez zapisu idą na `SYGNAVO_POWIADOMIENIA`
  albo info@sygnavo.com. Na tej samej stronie są wzory wszystkich maili (Twoich i klienta), przycisk
  „Wyślij powiadomienia testowe” (temat z [TEST]) i lista ostatnich powiadomień z ich stanem.
  Klient tych powiadomień nie dostaje ani nie widzi.
- **Maile do klientów** (Panel Sygnavo → Maile do klientów), wszystkie z info@sygnavo.com:
  link aktywacyjny (zawsze od razu), powitanie po aktywacji, przypomnienia 3 dni i 1 dzień przed końcem
  okresu próbnego, mail na koniec okresu próbnego i faktura z PDF po zmianie planu albo dokupieniu miejsca.
  Każdy wzór edytujesz (edytor Grafika/HTML, znaczniki {firma}, {osoba}, {plan}, {data_konca}, {link_planu}…,
  podgląd na przykładowej firmie) i ustawiasz „Wysyłaj dopiero po moim zatwierdzeniu”. Domyślnie po zatwierdzeniu
  idą: powitanie, przypomnienia 3 dni i 1 dzień przed końcem, koniec okresu próbnego i faktura.
  Przypomnienie, które straciło sens (okres próbny już minął, klient opłacił plan albo przyszedł czas na
  „jutro”), nie wyjdzie: dostaje stan „nieaktualny”. Zatwierdzone później bez zmian w treści liczy dni na nowo. Mail do zatwierdzenia czeka na
  stronie (możesz poprawić temat i treść, potem Wyślij albo Nie wysyłaj), a w powiadomieniu dla Ciebie jest o nim
  zdanie z linkiem. „Przywróć domyślną treść” cofa zmiany wzoru.
- **Własne maile do firm**: „Napisz do klientów” (albo własny szablon → Wyślij). Adresaci: zaznaczone firmy
  (wyszukiwanie po nazwie i e-mailu), wszyscy klienci, firmy w okresie próbnym, po okresie próbnym bez opłaty
  albo na danym planie. Tylko firmy z rejestracji (Margot i ARI nigdy). Najpierw „Wyślij test do mnie”
  (przykładowa firma, temat z [TEST], na adresy z Powiadomień), potem lista adresatów do potwierdzenia
  i dopiero wtedy wysyłka. Każda firma dostaje swoją wersję. Historia wysłanych maili jest na dole strony.
- Opłacenie planu (PayU) podłączamy w osobnym kroku; wtedy plan firmy zmienia się na wybrany.

## FAQ
**Czy muszę podawać kartę?** Nie. Okres próbny jest bez karty.

**Co się stanie po 14 dniach?** Konto przechodzi na darmowy plan Start. Dane zostają.

**Nie dostałem e-maila.** Sprawdź spam. Link działa 48 godzin; możesz zarejestrować się jeszcze raz tym samym
adresem (poprzednie zgłoszenie przestaje działać).

## Plan i płatność (zmiana planu)
Właściciel firmy w **Ustawienia → Plan i płatność** widzi swój plan, okres próbny albo datę „opłacony do”,
i może przejść na **wyższy plan**:
- W okresie próbnym albo na darmowym Start: płacisz za cały okres (miesiąc albo rok, jak przy rejestracji)
  za każdą aktywną osobę w firmie.
- Na opłaconym planie: dopłacasz tylko różnicę cen za pozostałe dni opłaconego okresu.
- Nowy plan działa od razu. Faktura VAT pojawia się na tej samej stronie (PDF). Zapłacisz ją BLIKIEM,
  szybkim przelewem, kodem QR w aplikacji banku albo zwykłym przelewem, w ciągu 7 dni.
- Zmniejszenie planu: przez obsługę Sygnavo (info@sygnavo.com).

Dla obsługi Sygnavo: faktury wystawia firma z `SYGNAVO_SPRZEDAWCA_NIP` (marka „Sygnavo”, jeśli jest). Każdy klient
ma tam umowę „Sygnavo – nazwa firmy” w zakładce Umowy (wyłączona, bez automatycznych faktur); po zmianie planu
dostaje status „aktywna”, nowy plan i datę następnej płatności. Do KSeF faktura idzie tak jak inne faktury tej firmy
(ręcznie albo automatycznie, jeśli kontrahent ma to włączone).

## Kod QR do przelewu
Na każdej wystawionej fakturze płatnej przelewem (PDF, podgląd i strona „Zapłać”) jest kod QR w standardzie
banków polskich (ZBP): numer konta, kwota do zapłaty, tytuł (numer faktury) i odbiorca. Klient skanuje go
w aplikacji banku i ma gotowy przelew. Kod nie pojawia się, gdy faktura jest zapłacona, firma nie ma polskiego
numeru konta albo kwota przekracza 9 999,99 zł (ograniczenie standardu).
