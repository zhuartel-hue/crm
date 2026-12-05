# Jak przenieść dane z Firmao do Sygnavo
Aktualizacja: 2026-12-05 · wersja: claude/project-thread-h0r2hk

## Do czego służy
Przenosisz z Firmao do Sygnavo całą historię firmy. Wpisujesz dane dostępu do API Firmao, a Sygnavo samo
odczytuje dane w tle. W Firmao nic się nie zmienia.

**Przenosimy:** faktury sprzedaży i kosztów z pozycjami, płatnościami i numerami KSeF; oferty, zamówienia, WZ i PZ,
umowy; klientów, osoby kontaktowe i produkty; notatki i zadania; numerację (następna faktura dostaje kolejny numer).
Faktury cykliczne przenosimy jako szkice: włączasz je, gdy przestaniesz wystawiać w Firmao, więc nic nie wystawi
się podwójnie.

**Nie przenosimy:** maili i historii połączeń, załączników do dokumentów ani ustawień Firmao.

## Jak zacząć (krok po kroku)
**Krok 1. API w Firmao**
1. Zaloguj się do Firmao jako administrator firmy.
2. Kliknij swój awatar → **„Ustawienia firmy” → „Integracje” → zakładka „API”**.
3. Zaznacz **„API włączone”**, odczytaj **login** i wygeneruj **hasło**.
4. Identyfikator firmy jest w adresie strony po zalogowaniu: `system.firmao.pl/identyfikator/…`.

API zależy od pakietu Firmao. Jeśli nie widzisz zakładki „API”, zapytaj Firmao (kontakt@firmao.pl) albo napisz do nas.

**Krok 2. Sygnavo**
1. Ustawienia → **Przeniesienie danych** → **Przenieś dane z Firmao →**.
2. Wpisz:

| Pole w Sygnavo | Co wpisać |
|---|---|
| Identyfikator firmy w Firmao | identyfikator z adresu strony (możesz wkleić cały adres) |
| Login API | login z zakładki „API” w Firmao (nie Twój zwykły login) |
| Hasło API | hasło wygenerowane w zakładce „API” |

3. Kliknij **Przenieś dane z Firmao**. Firmao pozwala na 60 zapytań na minutę, więc duża firma czeka kilkanaście
   minut. Możesz zamknąć stronę.

Masz już pliki eksportu z Firmao (JSON)? Na tej samej stronie rozwiń „Masz już pliki eksportu z Firmao”.

## Najczęstsze pytania
- **Czy mogę przenieść jeszcze raz?** Tak. Nic się nie zdubluje, dokumenty z Firmao się zaktualizują.
- **Czy hasło API zostaje w Sygnavo?** Nie. Po zakończeniu jest kasowane.

## Co zrobić, gdy coś nie działa
- „Firmao nie przyjęło loginu albo hasła API” – sprawdź login i wygeneruj hasło jeszcze raz.
- „Firmao nie zna takiego identyfikatora firmy” – skopiuj go z adresu strony po zalogowaniu.
- Potrzebujesz pomocy? Napisz do nas: info@sygnavo.com.
