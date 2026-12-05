# Mapa programu: gdzie co jest
Aktualizacja: 2026-11-27

Menu po lewej (na telefonie: **Więcej** na dolnym pasku). Co widzisz, zależy od roli użytkownika.
**+** po prawej stronie pozycji menu (Faktury, Oferty, Zamówienia, Koszty, Magazyn WZ, Produkty, Kontrahenci, Zadania i inne) od razu otwiera nowy dokument lub wpis, np. nową fakturę.

- **Start** (`/`): sprzedaż dnia z wykresem (Dziś / 7 dni / 30 dni), alert z przyciskiem i lista „Czeka na Ciebie” (koszty do zatwierdzenia, nowe zamówienia, faktury po terminie); niżej kafelki: zadania, ostatnie faktury, maile, WZ, oferty. **Dostosuj** zmienia układ kafelków. Opis: [start.md](start.md).
- **Sprzedaż**
  - **Faktury** (`/faktury`): faktury VAT, proformy, zaliczkowe, korekty. [Wystawianie](faktury-wystawianie.md)
  - **Należności** (`/naleznosci`): kto ile winien i co jest po terminie.
  - **Oferty** (`/oferty`): oferty dla klientów z PDF. Nowa: **+ Oferta**.
  - **Umowy i cykliczne** (`/umowy`): umowy i faktury wystawiane co miesiąc. [Umowy](umowy.md)
  - **Zamówienia** (`/zamowienia`). [Zamówienia](zamowienia.md)
- **Zakupy i magazyn**
  - **Koszty (KSeF)** (`/koszty`): faktury kosztowe. [Koszty](koszty.md)
  - **Magazyn WZ / PZ** (`/wz`). [Magazyn](magazyn-wz.md)
  - **Produkty** (`/produkty`). [Produkty](produkty.md). [Czytnik kodów kreskowych](czytnik-kodow.md)
- **Klienci**: **Kontrahenci** (`/kontrahenci`), **Osoby kontaktowe** (`/kontakty`), **Auta** (`/auta`),
  **Sprzęt i serwis** (`/sprzet`), **Poczta** (`/poczta`), **Połączenia** (`/polaczenia`).
- **Organizacja**: **Pracownicy** (`/pracownicy`, dodatek: kartoteka, urlopy, czas pracy; pracownik ma **Mój panel** `/moj`) [Pracownicy](pracownicy.md), **Wizyty** (`/wizyty`, dodatek dla salonów i gabinetów) [Wizyty](wizyty.md), **Apartamenty** (`/apartamenty`, dodatek: rezerwacje apartamentów i sprzątanie; osoba sprzątająca ma **Moje sprzątania** `/sprzatanie`) [Apartamenty](apartamenty.md), **Dokumenty** (`/dokumenty`, foldery i pliki firmy, od planu Firma albo dodatek) [Dokumenty](dokumenty.md), **Zadania** (`/zadania`), **Kalendarz** (`/kalendarz`), **Raporty** (`/raporty`). [Raporty](raporty.md)
- **Finanse**: **Bank** (`/bank`): połączenie z bankiem (pobieranie co 6 h) albo wyciąg MT940 i dopasowanie wpłat do faktur, zob. [bank.md](bank.md).
  **Płatności online** (`/ustawienia/platnosci`): konto PayU, link „Zapłać online” (BLIK, szybki przelew, karta) w mailu z fakturą.
- **System**: **Ustawienia** (`/ustawienia`), **Szablony maili** (`/szablony`), **Przeniesienie danych** (Ustawienia → Przeniesienie danych, `/ustawienia/import`: przejście z innego programu, dziś iFirma i Firmao; [import-danych.md](import-danych.md)),
  **Claude** (`/dostep`: połączenie z Claude), **Dziennik zmian** (`/dziennik`), **Użytkownicy** (`/ustawienia/uzytkownicy`),
  **Powiadomienia** (`/konto/powiadomienia`: powiadomienia na telefon i komputer, [powiadomienia.md](powiadomienia.md)),
  **Konto** (`/konto`: motyw kolorów, wielkość liter, hasło i weryfikacja dwuetapowa; [wielkość liter](../faq/jak-powiekszyc-litery.md)).

Na karcie kontrahenta przyciski Oś czasu, Notatki, Maile, Faktury, WZ/PZ, Oferty, Zamówienia i inne działają jak zakładki: treść zmienia się pod nimi, strona się nie przewija.
Przełącznik firm jest u góry menu. Nowy kontrahent: **Kontrahenci → + Kontrahent**. Dane firmy pobierają się po NIP z GUS i białej listy VAT: [Dane firmy po NIP](gus-biala-lista.md).
![Nowy kontrahent](../zrzuty/kontrahent-nowy.png)
