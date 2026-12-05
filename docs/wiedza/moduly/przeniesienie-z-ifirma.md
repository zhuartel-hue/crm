# Jak przenieść dane z iFirma do Sygnavo
Aktualizacja: 2026-12-05 · wersja: claude/project-thread-h0r2hk

## Do czego służy
Przenosisz z iFirma do Sygnavo faktury sprzedaży z płatnościami i terminami oraz kontrahentów. Zajmuje Ci to
około 2 minut: bierzesz klucz z iFirma i wklejasz go w Sygnavo. Resztę robi Sygnavo. W iFirma nic się nie zmienia.

**Przenosimy:**
- faktury sprzedaży i rachunki: numer, daty, kwota,
- ile klient zapłacił i do kiedy ma zapłacić, więc należności zgadzają się od pierwszego dnia,
- kontrahentów z faktur z pełnymi danymi: adres, NIP, e-mail, telefon, konto,
- pozycje faktur z KSeF (faktury od lutego 2026 r.), gdy masz włączony KSeF w Ustawienia → KSeF.

**Nie przenosimy:** kosztów sprzed KSeF (koszty z KSeF pobiera zakładka Koszty), księgowości (KPiR, deklaracje,
JPK), szkiców faktur ani kontrahentów bez żadnej faktury.

## Jak zacząć (krok po kroku)
**Krok 1. Klucz w iFirma**
1. Zaloguj się do ifirma.pl na koncie głównym firmy.
2. Wejdź w **Konfiguracja → Rozszerzenia i integracje → API**.
3. Kliknij **„Aktywuj dostęp podstawowy”**. Dostęp podstawowy jest dla firm, które wystawiają mniej niż
   1000 faktur miesięcznie.
4. Przy kluczu **„faktura”** kliknij **„wygeneruj”** i skopiuj klucz.

**Krok 2. Sygnavo**
1. Ustawienia → **Przeniesienie danych** → **Przenieś dane z iFirma →**.
2. Wpisz:

| Pole w Sygnavo | Co wpisać |
|---|---|
| Login do iFirma | login, którym logujesz się do ifirma.pl |
| Klucz „faktura” | klucz skopiowany w kroku 1 (cyfry i litery A–F) |
| Od dnia | od kiedy przenieść faktury, np. 1 stycznia ubiegłego roku |

3. Kliknij **Przenieś dane z iFirma**. Strona pokazuje postęp; możesz ją zamknąć.

## Najczęstsze pytania
- **Czy faktura wystawiona w Sygnavo pojawi się w iFirma?** Nie. To przeniesienie w jedną stronę, przy
  przejściu do Sygnavo.
- **Czy mogę przenieść jeszcze raz?** Tak. Nic się nie zdubluje, dojdą nowe faktury i płatności.
- **Czy klucz zostaje w Sygnavo?** Nie. Po zakończeniu jest kasowany.

## Co zrobić, gdy coś nie działa
- „iFirma nie przyjęła loginu albo klucza” – sprawdź login i skopiuj klucz „faktura” jeszcze raz.
- Potrzebujesz pomocy? Napisz do nas: info@sygnavo.com. Pomożemy przejść krok po kroku.
