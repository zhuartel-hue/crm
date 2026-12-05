# Wizyty i grafik (salony, gabinety)
Aktualizacja: 2026-12-04 · wersja: gałąź claude/project-thread-ildckh

## Do czego służy
Kalendarz wizyt dla salonu kosmetycznego, gabinetu medycyny estetycznej, SPA czy fizjoterapii. Każda osoba,
która przyjmuje klientów, ma w widoku dnia swoją kolumnę. Program pilnuje, żeby ta sama osoba albo ten sam gabinet
nie był zajęty dwa razy w tym samym czasie. Z wizyty jednym przyciskiem powstaje faktura.

Moduł jest dodatkiem: włącza go Sygnavo dla firmy (Panel Sygnavo → firma → moduł „Wizyty i grafik”).
Po włączeniu w menu, w grupie „Organizacja”, pojawia się pozycja **Wizyty**.

## Pierwsze kroki
1. **Wizyty → Grafik** (albo Ustawienia → Grafik).
2. W sekcji **Osoby** wpisz imię i nazwisko każdej osoby, która przyjmuje klientów, wybierz kolor i godziny pracy
   na każdy dzień, np. `9:00-17:00`. Puste pole oznacza dzień wolny.
3. W sekcji **Gabinety i urządzenia** możesz dodać np. „Gabinet 1” albo „Laser”. To nie jest obowiązkowe.
   Gdy wybierzesz gabinet przy wizycie, program nie pozwoli zająć go dwa razy w tym samym czasie.
4. Usługi to produkty z zaznaczonym polem **Usługa** (Produkty → Nowy produkt). W Grafiku, w sekcji
   **Czas usług**, wpisz, ile trwa każda usługa (w minutach). Ten czas jest też na karcie produktu.
5. Kliknij **Zapisz grafik**.

## Jak umówić wizytę
- W widoku dnia kliknij wolne miejsce w kolumnie osoby o wybranej godzinie. Formularz ma już dzień, godzinę i osobę.
- Albo kliknij **+ Wizyta** (także „+” obok Wizyt w menu albo **+ Wizyta** na karcie klienta).
- Wybierz klienta (wpisz fragment nazwiska, telefonu albo NIP) i usługę. Cena i czas usługi wpiszą się same,
  możesz je zmienić. Przyciskiem **+ pozycja** dodasz kolejną usługę albo produkt sprzedany przy wizycie
  (np. krem). Pozycję bez katalogu wpiszesz w polu „albo wpisz nazwę”.
- Czas wizyty liczy się z czasu usług. Gdy chcesz inny, wpisz go w polu **Czas (minuty)**.
- Szare tło w kolumnie oznacza godziny poza grafikiem osoby. Wizytę w tym czasie można zapisać, a program
  pokaże ostrzeżenie.

## Kolizje
Gdy osoba albo gabinet ma już wizytę w tym czasie, program nie zapisze nowej i pokaże komunikat, np.
„Termin zajęty: Anna ma o 13:00–14:00 wizytę „Magdalena Zielińska”. Zmień godzinę, osobę albo gabinet.”
Wizyty odwołane nie blokują terminu. Wizyty jednej osoby mogą stykać się końcem i początkiem (10:00–11:00 i 11:00).

## Statusy
zaplanowana, potwierdzona, odbyta, nieobecność, odwołana. Na wizycie są przyciski **Potwierdzona**, **✓ Odbyta**,
**Odwołaj**, **Nieobecność** i **Przywróć wizytę**. Odwołana wizyta zostaje w widoku dnia jako przekreślona.

## Faktura z wizyty
Na wizycie kliknij **Wystaw fakturę**. Powstaje szkic faktury: nabywca to klient wizyty, pozycje to usługi
i produkty z cenami brutto, data sprzedaży to dzień wizyty, płatność kartą. Sprawdź szkic i wystaw go jak zwykłą
fakturę. Wizyta dostaje status „odbyta” i link do faktury, więc drugiej faktury do tej samej wizyty nie da się
przez pomyłkę utworzyć.

## Karta klienta
Na karcie klienta jest zakładka **Wizyty**: wszystkie wizyty z datą, usługami, osobą, statusem i kwotą.
W formularzu wizyty z prawej strony widać telefon klienta i jego ostatnie wizyty.

## Widok tygodnia

Przełącznik **Dzień | Tydzień** u góry. Tydzień pokazuje dni od poniedziałku do niedzieli w kolumnach. Wizyty różnych
osób o tej samej godzinie stoją obok siebie, kolor paska to kolor osoby. Pole „Wszystkie osoby” zawęża tydzień do grafiku
jednej osoby. Kliknięcie nazwy dnia otwiera widok tego dnia, kliknięcie pustej godziny dodaje wizytę.

## Wolne terminy

Przycisk **Wolne terminy** pomaga recepcji znaleźć termin: wybierz osobę (albo „każda osoba”), gabinet lub urządzenie
i usługę (czas usługi podpowiada się sam, można go zmienić). Program pokazuje na 7 dni naprzód godziny, w których wizyta
mieści się w godzinach pracy i nie zderza się z innymi wizytami tej osoby ani wybranego gabinetu. Proponuje pełne
i wpół do godziny oraz godzinę tuż po każdej wizycie. Kliknięcie godziny otwiera nową wizytę z osobą, gabinetem
i usługą (z ceną). „Następne 7 dni” przesuwa okres.

## Klientka przy wizycie

Po wybraniu klientki w formularzu wizyty po prawej widać: telefony, ile wizyt odbyła, ile odwołała, ile razy nie
przyszła i ile ma zaplanowanych, stałą notatkę i ostatnie notatki z karty oraz ostatnie wizyty. Pole „Notatka o klientce”
zapisuje notatkę od razu na karcie klientki (zakładka Notatki), bez utraty tego, co wpisano w wizycie.
Notatka w samej wizycie (np. „alergia na …”) dotyczy tylko tej wizyty.

## Szukanie klientki po telefonie

Pole Klient szuka po imieniu i nazwisku, NIP, mieście oraz po obu numerach telefonu. Spacje, myślniki i +48 nie
przeszkadzają: „512345678”, „512 345 678” i „+48 512 345 678” znajdą tę samą osobę. Drugi numer dopisujesz na karcie
klienta (kliknij telefon w nagłówku albo „Dane”).

## Pytania
**Czy Margot i ARI widzą Wizyty?** Nie. Moduł jest branżowy i plan wewnętrzny nie dostaje go sam.
**Czy mogę mieć wizytę bez osoby?** Tak. W widoku dnia trafia do kolumny „Bez osoby”.
**Czy jest rezerwacja online i przypomnienia SMS?** Jeszcze nie. To kolejne kroki modułu dla salonów.
