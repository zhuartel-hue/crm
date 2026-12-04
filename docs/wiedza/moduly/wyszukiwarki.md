# Wyszukiwarki i podpowiedzi kontrahentów
Aktualizacja: 2026-12-04 · wersja: (ten commit)

## Do czego służy
Każda wyszukiwarka nad listą (Faktury, Należności, Koszty, WZ/PZ, Oferty, Zamówienia, Umowy, Kontrahenci,
Kontakty, Połączenia, Zadania, Sprzęt, Poczta, Produkty) działa tak samo:
- lista filtruje się w trakcie pisania, bez Enter;
- od 2 liter pod polem pojawia się lista pasujących kontrahentów (w Produktach: produktów);
- wielkość liter i polskie znaki nie mają znaczenia: „muz” znajdzie „Muzeum” i „MUŻYK”, „lodz” znajdzie „Łódź”;
- wystarczy dowolny fragment nazwy; kilka słów może być w dowolnej kolejności („chojnice muzeum”);
- cyfry NIP można wpisać z myślnikami albo bez („555-173” i „555173” znajdą to samo).
- kontrahenta znajdziesz też po telefonie, także po drugim numerze, ze spacjami albo bez („512 345 678”
  i „512345678” znajdą to samo; aktualizacja 4.12.2026). W polu Klient wizyty działa też numer wpisany z +48.

## Jak użyć (krok po kroku)
1. Zacznij pisać nazwę, miasto albo NIP kontrahenta.
2. Wybierz kontrahenta z listy (myszką, strzałkami i Enter albo palcem na telefonie).
3. Na listach dokumentów wybór zostawia tylko dokumenty tego kontrahenta. W Kontrahentach i Produktach
   otwiera kartę, w Poczcie otwiera maile kontrahenta.

Te same podpowiedzi są w polach formularzy: Klient/Nabywca w fakturach, ofertach, zamówieniach, WZ i umowach,
Sprzedawca w kosztach (uzupełnia też NIP i konto) oraz Do i DW przy nowym mailu (dopisuje adres e-mail).

**Pole „Do” przy kontrahencie** (aktualizacja 4.12.2026): w „Napisz e-mail” na karcie kontrahenta, w pełnym
edytorze otwartym z karty, z karty osoby oraz w mailu z faktury, oferty i zamówienia samo kliknięcie w pole
pokazuje wszystkie osoby tego kontrahenta (zakładka Osoby) z adresami, bez wpisywania. Wpisany fragment imienia,
nazwiska, stanowiska albo adresu (np. „kwia”) zawęża listę, a od 2 liter pod osobami kontrahenta są też inne
pasujące adresy. Osoba bez adresu e-mail jest na końcu listy, szara, z podpowiedzią „uzupełnij w karcie osoby”.
Wybór wpisuje adres; kolejne kliknięcie pozwala dopisać następną osobę.
Gdy kontrahent nie ma żadnej osoby z adresem ani własnego e-maila, lista pokazuje „+ Dodaj osobę z adresem
e-mail” (otwiera nową kartę z formularzem osoby, pisany mail zostaje).

## Najczęstsze pytania
**Wpisuję nazwę i nic nie wychodzi.** Każda firma ma swoich kontrahentów i dokumenty. Jeśli pasujący kontrahent
jest w innej firmie, lista pokaże „Brak w firmie … Pasujące są w innej firmie” i przycisk **Przełącz na …**,
który zmienia firmę i zostawia wpisaną frazę.

**Od ilu liter pojawia się lista?** Od 2 liter. Same cyfry NIP szukane są od 3 cyfr.

**Dla programistów:** podpowiedzi zwraca `GET /szukaj/podpowiedzi?typ=kontrahent|produkt|email&q=…` (przy `typ=email` opcjonalnie `&kontrahent=<id>`: osoby kontrahenta, także bez wpisywania; na polu atrybut `data-suggest-kontrahent`)
(tylko bieżąca firma). Wspólne dopasowanie tekstu jest w `app/search.py`, a lista pod polem w
`static/livesearch.js` (atrybut `data-suggest` na polu). Każde nowe pole wyszukiwania lub kontrahenta musi z nich korzystać.

Wyszukiwarka całego programu (górny pasek: kontrahenci, osoby kontaktowe, maile naraz) jest opisana w
[wyszukiwarka-calego-programu.md](wyszukiwarka-calego-programu.md).
