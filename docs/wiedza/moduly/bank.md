# Bank: wpłaty i rozliczanie faktur
Aktualizacja: 2026-12-02

Gdzie: **Finanse → Bank** (`/bank`), połączenie: **Bank → Połączenie z bankiem**.

## Skąd program bierze wpłaty
- **Połączenie z bankiem** (Enable Banking, dostęp tylko do odczytu, zgoda w banku ważna do ok. 180 dni). Każda firma podłącza swój rachunek osobno.
- Program pobiera operacje **co 6 godzin** (oraz chwilę po każdym uruchomieniu programu). Bierze tylko operacje już zaksięgowane przez bank, więc wpłata pojawia się najpóźniej ok. 6 godzin po zaksięgowaniu.
- **Historia wstecz:** zaraz po podłączeniu (albo ponownym podłączeniu) banku program pobiera całą historię, jaką bank udostępni, do 2 lat wstecz. Banki dają pełną historię zwykle tylko przez ok. godzinę po wydaniu zgody, później tylko ostatnie 90 dni. Wpłaty starsze niż 90 dni nie księgują się same, pojawiają się jako propozycje do zatwierdzenia.
- Zamiast połączenia można wczytać plik **MT940** z banku (np. iPKO → Raporty → MT940).
- 14 dni przed końcem zgody program ostrzega na Start i w Banku.

## Jak wpłata trafia na fakturę
1. **Numer faktury w tytule** przelewu: wpłata księguje się sama (także częściowa).
   Program rozumie też zapisy skrócone, np. „2026/10/003,004”, „10,11/09/2026”, „F-a:2026/09/07”, „fakt.26/10/029”, oraz numer sklejony z numerem KSeF. Przy zapisie skróconym musi się zgadzać kwota albo nadawca musi być nabywcą faktury.
2. **Jeden przelew na kilka faktur** („Faktura 2026/11/004,003”): gdy kwota równa się sumie faktur, przelew dzieli się na wszystkie. Faktura z tytułu oznaczona już wcześniej jako zapłacona wlicza się do sumy.
3. **Bez numeru**: ta sama kwota i nazwa albo NIP nabywcy → księguje się sama.
   Abonament (np. co miesiąc 123 zł z tytułem „FAK VAT”, kilka otwartych faktur tego klienta na tę samą kwotę): wpłata idzie na fakturę z miesiąca wpłaty. Gdy faktury z tego miesiąca nie ma, program tylko proponuje najstarszą otwartą z ostatnich 90 dni.
4. **Rozpoznane bez księgowania** (nie czekają „do sprawdzenia”):
   - tytuł wskazuje fakturę już oznaczoną jako zapłaconą (np. z importu z innego programu) i kwota się zgadza → „faktura już zapłacona”, wpłata przypięta do faktury bez ponownego liczenia,
   - przelew z własnego rachunku firmy albo od samej firmy (np. z rachunku VAT) → „własny przelew”,
   - wypłaty z Allegro, Przelewy24, PayU, Stripe, Shopify, PayPal i podobnych → „wypłata z platformy”.
   Widać je w zakładce **Własne i platformy**. Przycisk **To wpłata klienta** przenosi wpłatę z powrotem do sprawdzenia i program już jej sam nie przestawia. Wiersz zostaje na ekranie z opisem „przeniesione do „Do sprawdzenia”” i przyciskiem **Cofnij**. W „Do sprawdzenia” każdą wpłatę można też oznaczyć ręcznie jako **Własny przelew** albo **Wypłata z platformy**.
5. **Propozycja** do zatwierdzenia jednym kliknięciem: tylko kwota albo tylko nabywca (faktura z ostatnich 90 dni). Nie ma propozycji, gdy tytuł wskazuje fakturę już zapłaconą albo gdy przelew wysłał wyraźnie inny klient.
6. Reszta zostaje „bez dopasowania”: można przypisać ręcznie (pole „Numer faktury”) albo pominąć.

Program co pobranie sprawdza jeszcze raz wpłaty i propozycje z ostatnich 120 dni (np. gdy faktura powstała po wpłacie).
Każde zaksięgowanie można cofnąć (**Cofnij**); kwota wraca do „do zapłaty”.

## Czego program nie rozliczy sam
- Przedpłata za kilka miesięcy bez numerów faktur.
- Tytuł bez roku i miesiąca, np. „FAKTURY 8,9”.
- Przelew „wg zestawienia” bez numerów.
- Niedopłata (np. 408,32 zamiast 408,36): faktura zostaje z kwotą do zapłaty.
Takie wpłaty widać w Banku jako „bez dopasowania” i przypisuje się je ręcznie.
