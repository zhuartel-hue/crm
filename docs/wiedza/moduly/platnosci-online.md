# Płatności online: BLIK, szybki przelew, karta
Aktualizacja: 2026-11-29 · wersja: gałąź claude/project-thread-lc6cba

## Do czego służy
Klient dostaje w mailu z fakturą (albo SMS-em, czatem) link **„Zapłać online”**. Otwiera stronę z kwotą
do zapłaty i płaci od razu **BLIKIEM**, **szybkim przelewem** (pay-by-link) albo **kartą**.
Gdy bank potwierdzi płatność, Sygnavo samo zapisuje wpłatę na fakturze (metoda „Płatność online”)
albo oznacza zamówienie jako „opłacone”. Dostajesz powiadomienie o wpłacie.

Pieniądze trafiają prosto na **Twoje konto w PayU**, a potem na Twój rachunek bankowy. Sygnavo ich nie przyjmuje
i nie dolicza własnej prowizji.

## Jak zacząć
1. **Finanse → Płatności online.**
2. Kliknij **Włącz tryb testowy PayU**. To publiczne konto testowe PayU: bez rejestracji i bez prawdziwych pieniędzy.
3. Otwórz wystawioną fakturę. W ramce **Płatność online** kliknij **Otwórz stronę płatności**.
4. Wybierz **Zapłać BLIKIEM** i wpisz dowolny kod zaczynający się od 777 (np. 777123) albo wybierz bank testowy.
5. Po powrocie zobaczysz „płatność przyjęta”, a na fakturze wpłatę.

Prawdziwe płatności: załóż konto na poland.payu.com, w panelu PayU skopiuj **Id punktu płatności**,
**Drugi klucz (MD5)**, **client_id** i **client_secret**, wklej w sekcji **Własne konto PayU**, wybierz
tryb **Prawdziwe płatności** i kliknij **Zapisz i sprawdź połączenie**.

## Gdzie jest link
- W mailu z fakturą: dopisujemy sami przed „Pozdrawiam” zielony przycisk **Zapłać online** (pod nim adres na wypadek,
  gdy program pocztowy nie pokaże przycisku). W szablonie możesz wstawić znacznik `{link_platnosci}` w wybranym miejscu.
- Na PDF faktury (tylko przy prawdziwym koncie PayU): zielony przycisk **Zapłać online**, kod QR i adres strony płatności.
  Wszystkie trzy są klikalne, więc klient, który otworzy fakturę na komputerze, klika i płaci; na wydruku skanuje QR
  aparatem telefonu.
  Przycisk jest na każdej wystawionej, nieopłaconej fakturze: w mailu, w pobranym PDF i na wydruku, także gdy faktury
  nikt jeszcze nie wysłał mailem.
- Na stronie faktury: przycisk **Kopiuj link do płatności** w górnym pasku (tylko gdy faktura nie jest opłacona),
  np. żeby wysłać link SMS-em. Opłata online pojawia się w ramce **Wpłaty** jako wpłata „PayU”.
- Na stronie zamówienia: ramka „Płatność online” z linkiem i przyciskami **Kopiuj link** i **Otwórz stronę płatności**.
- Link działa dla wystawionej faktury VAT, zaliczkowej, końcowej i proformy oraz dla zamówienia od klienta, dopóki
  zostało coś do zapłaty. Po zapłacie strona pokazuje „opłacony”.

## Koszty
Prowizja PayU dla małych firm (cennik PayU z 3.11.2026): 1,1% + 0,30 zł od płatności BLIK, przelewem lub kartą,
aktywacja konta 29 zł, bez abonamentu. Źródło: https://poland.payu.com/smb/

## Bezpieczeństwo
- Klucze PayU są zapisane zaszyfrowane. Na stronie widać tylko, że są zapisane.
- Link ma losowy, nie do zgadnięcia kod. Strona pokazuje tylko nazwę firmy, numer dokumentu i kwotę.
- Potwierdzenie z PayU sprawdzamy podpisem (drugi klucz MD5) i dopiero wtedy zapisujemy wpłatę.
  Powtórzone potwierdzenie nie dubluje wpłaty.
- Płatność testowa na prawdziwym koncie Sygnavo nie zapisuje wpłaty na fakturze (to nie są prawdziwe pieniądze).

## Plan i moduł
Moduł „Płatności online” jest w planie **Faktury** i wyższych (wyłączany w Panelu Sygnavo jak inne moduły).
