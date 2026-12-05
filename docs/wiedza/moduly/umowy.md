# Umowy: statusy, faktury cykliczne i dokumenty
Aktualizacja: 2026-12-02 · wersja: status „wygasła” ustawia się sam po dacie końca

Umowa w Sygnavo ma trzy niezależne części.

## 1. Status umowy (informacja dla zespołu)
Statusy jak w Firmao: nowa, wysłana, zaakceptowana, aktywna, wygasła. Status zmieniasz prosto z listy umów albo
w umowie. Listę statusów edytujesz pod przyciskiem **Statusy**.

**Status nie zatrzymuje ani nie włącza faktur.** To wyłącznie informacja.

**Po dacie końca status ustawia się sam.** Dzień po dacie końca umowy program sam zmienia status na „wygasła”
i zapisuje to w historii zmian („system (umowy)”). Robi to raz: jeśli potem ręcznie przywrócisz inny status,
program go nie nadpisze. Umowa z własnym statusem z grupy „zakończona” zostaje bez zmian. Faktury nie zmieniają
się przez to w żaden sposób: kończy je sama data końca albo „Zakończ umowę”.

**Po dacie końca nie powstanie żadna faktura.** Jeśli najbliższy termin faktury wypada po dacie końca umowy,
program nie wystawi już faktury, a umowa przechodzi do zakończonych (lista i karta pokazują „—” zamiast
następnej faktury). Żeby fakturować dalej, przedłuż datę końca albo kliknij „Wznów umowę”.

## 2. Faktury cykliczne (osobno)
W umowie, w sekcji **Faktury cykliczne**, włączasz przełącznik „Wystawiaj faktury cykliczne z tej umowy”.
Sekcja jest podzielona na cztery kroki:
1. **Kiedy**: co ile miesięcy, którego dnia (0 = ostatni dzień miesiąca) i data najbliższej faktury,
2. **Płatność**: sposób i termin płatności, marka (logo) i konto do przelewu, gdy firma ma ich kilka,
3. **Co program ma zrobić w tym dniu**: tworzy szkic do sprawdzenia, wystawia fakturę, albo wystawia i wysyła mailem,
4. **Wysyłka mailem**: skrzynka i szablon maila; adres klienta, temat i treść maila pokazują się, gdy wybierzesz
   „wystawia i wysyła mailem”.

Obok tytułu sekcji jedno zdanie mówi, co się stanie, np. „Najbliższa faktura: 20.12.2026, potem co miesiąc,
20. dnia”. Zmienia się od razu, gdy zmieniasz pola. Datę końca umowy (albo bezterminowo) ustawiasz wyżej,
w „Obowiązuje do”. Pozycje faktury są w osobnej sekcji **Pozycje**.

Gdy firma ma włączony KSeF (Ustawienia → KSeF), a kontrahent ma na karcie zaznaczone „wysyłaj faktury do KSeF
automatycznie”, wystawiona faktura cykliczna od razu idzie do KSeF, a dopiero potem mailem do klienta. Bez tego
ptaszka faktura idzie tylko mailem, a do KSeF wysyłasz ją ręcznie. Jeśli KSeF nie przyjmie faktury, mail do klienta nie wychodzi, a umowa pokazuje błąd: wyślij
fakturę do KSeF ręcznie i potem mailem. Program nigdy nie tworzy drugiej faktury za ten sam termin.

Po prawej stronie formularza jest **Podgląd faktury**: nabywca, pozycje, netto, VAT, brutto, termin płatności i data
pierwszej faktury. Odświeża się przy każdej zmianie. Pierwsza faktura nigdy nie wypada przed „Obowiązuje od”
(np. umowa od 02.12, faktura 1. dnia miesiąca, więc pierwsza faktura 01.01) ani po „Obowiązuje do”.

Na liście umów kolumna „Faktury” pokazuje „faktury wstrzymane”, gdy umowa trwa, ale faktury są wyłączone.
Filtr listy: trwające umowy (domyślnie), wystawiają faktury, faktury wstrzymane, zakończone, wszystkie, albo status umowy.
**Zakończ umowę** zatrzymuje faktury i ustawia status „wygasła”. **Wznów** robi odwrotnie.

## 3. Dokumenty umowy
Po prawej stronie umowy, w sekcji **Dokumenty umowy**, dodajesz skany: umowę, aneksy, wypowiedzenie, protokół.
Wybierz rodzaj, datę dokumentu i opis, potem kliknij **Dodaj plik**: otworzy się wybór plików, a po wybraniu pliki od razu się wgrywają. Możesz dodać kilka plików naraz albo zdjęcie z telefonu (PDF, JPG, PNG,
Word, do 25 MB). Pliki są w bazie, więc wchodzą do kopii zapasowej. Widzi je tylko firma, do której należy umowa.

## 4. Umowa PDF prosto z karty kontrahenta
Na karcie kontrahenta, w zakładce **Umowy**, przycisk **+ Umowa PDF** tworzy umowę bez faktur z podpisanym plikiem
(numer, data zawarcia, od, do) albo dołącza aneks do istniejącej umowy. Opis: [kontrahenci.md](kontrahenci.md).
Przypomnienie push 30 i 7 dni przed końcem umowy: [powiadomienia.md](powiadomienia.md).

## Wystawione z tej umowy
Na stronie umowy, pod podglądem faktury, jest tabelka faktur wystawionych z tej umowy: **Numer** (kliknij, aby
otworzyć fakturę), **Data**, **Brutto**, **Zapłata** (szkic / do zapłaty / zapłacona) i **KSeF** (✓ = przyjęta,
czerwony wykrzyknik = błąd lub odrzucona, kreska = nie wysłana albo wystawiona poza Sygnavo; szczegóły po najechaniu
myszką). Tabelka mieści się w szerokości kolumny; długi numer skraca się „…”, pełny widać po najechaniu. Od najnowszej.
