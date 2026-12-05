# Wyszukiwarka całego programu
Aktualizacja: 2026-12-01 · wersja: (ten commit, faktury, oferty i produkty)

Pole **„Szukaj w całym programie…”** jest na górze każdej strony. Na telefonie otwiera je
ikona lupy w górnym pasku (wyszukiwarka zajmuje wtedy cały ekran, „Anuluj” ją zamyka).

## Co pokazuje
Po wpisaniu 2 liter od razu, bez Enter, pojawiają się wyniki w grupach, zawsze w tej kolejności:

1. **Kontrahenci**: nazwa, NIP i miasto. Kontrahent znajdzie się też po nazwisku albo e-mailu swojej osoby kontaktowej.
2. **Osoby kontaktowe**: imię i nazwisko, stanowisko, kontrahent (kliknięcie nazwy kontrahenta otwiera jego kartę) i e-mail.
3. **Maile**: temat, nadawca albo adresat, skrzynka i data. Szukamy w odebranych, wysłanych i archiwum (także w historii
   z Firmao), bez roboczych, zaplanowanych, spamu i kosza.
4. **Faktury**: numer, nabywca (także po NIP nabywcy), data, rodzaj i kwota brutto.
5. **Oferty**: numer i tytuł, odbiorca, data, status i kwota brutto.
6. **Produkty**: nazwa, kod, EAN i cena netto (tylko aktywne, jak na liście Produkty). Kliknięcie otwiera kartę produktu.

Przy każdej grupie jest liczba wszystkich trafień. Gdy jest ich więcej niż na liście, kliknij **Pokaż wszystkich
kontrahentów**, **Pokaż wszystkie osoby kontaktowe** albo **Pokaż wszystkie maile** (tak samo faktury, oferty, produkty): otworzy się pełna lista
przefiltrowana tą samą frazą (maile: Poczta, wszystkie skrzynki i foldery).

Szukanie działa jak każda wyszukiwarka w Sygnavo: dowolny fragment nazwy, bez znaczenia wielkość liter i polskie
znaki („muz” znajdzie „Mużyk” i „Muzeum”), same cyfry szukają w NIP bez myślników.

## Klawiatura
- **Ctrl+K** (na Macu **⌘K**) albo **/** — przejście do wyszukiwarki z dowolnego miejsca,
- **↑ ↓** — wybór wyniku, **Enter** — otwiera wybrany (bez wyboru: pierwszy wynik),
- **Esc** — zamyka listę, drugi Esc czyści pole.

## Najczęstsze pytania
**Nic nie znajduje, a wiem, że taki klient jest.** Wyszukiwarka szuka w wybranej firmie. Jeśli trafienia są w innej
firmie, zobaczysz przycisk **Pasujące są w firmie …: przełącz**, który zmienia firmę i od razu pokazuje wyniki.

**Nie widzę którejś grupy (np. Maile albo Faktury).** Grupa pokazuje się tylko wtedy, gdy Twoja rola i plan pozwalają
otworzyć tę część programu (np. rola Magazyn widzi tylko Produkty).

**Dla programistów:** `GET /szukaj/wszystko?q=…` (bieżąca firma, grupy wg roli i planu), logika w
`app/global_search.py` (warunki wspólne z listami /kontrahenci, /kontakty, /poczta, /faktury, /oferty, /produkty), przeglądarka:
`static/globalsearch.js`. Nowa grupa = nowy wpis w `GROUPS` i ikona w `static/globalsearch.js`.
