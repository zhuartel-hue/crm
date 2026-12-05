# Apartamenty: rezerwacje i sprzątanie
Aktualizacja: 2026-12-05 · wersja: gałąź claude/project-thread-qycybp

## Do czego służy
Moduł dla firm, które wynajmują apartamenty na doby (najem krótkoterminowy). W jednym miejscu jest:
kalendarz zajętości wszystkich apartamentów, rezerwacje z ceną liczoną z cennika i sezonów, faktura albo proforma
na zaliczkę z rezerwacji oraz **sprzątanie**: po każdym wyjeździe gościa program sam zakłada sprzątanie
i przydziela je osobie przypisanej do apartamentu. Osoba sprzątająca ma własny, prosty panel na telefonie.

Moduł jest płatnym dodatkiem: **99 zł netto miesięcznie za pierwszy apartament i 39 zł za każdy kolejny**
(aktywny apartament). Konta osób sprzątających są bezpłatne. Przy płatności rocznej jest rabat jak dla planu
(−10%). Włącza go Sygnavo (Panel Sygnavo → firma → moduł „Apartamenty”). Po włączeniu w menu, w grupie
„Organizacja”, pojawia się **Apartamenty**.

## Pierwsze kroki
1. **Apartamenty → Apartamenty → + Apartament**: nazwa, adres, liczba osób, łóżka, kolor w kalendarzu,
   numer z Centralnego Wykazu Obiektów Turystycznych (CWTON; bez numeru kalendarz pokazuje „!”),
   godziny zameldowania i wymeldowania, instrukcja dojazdu i wejścia (kod do skrytki, Wi-Fi).
2. **Ceny**: cena za noc, cena weekendowa (noce piątek–sobota), minimalna liczba nocy, sprzątanie końcowe
   (doliczane raz), liczba osób w cenie i dopłata za każdą kolejną osobę za noc, rabat za dłuższy pobyt
   (np. od 7 nocy −10%), stawka VAT (zwykle 8%) i opłata miejscowa za osobę za noc (pokazywana osobno,
   poza fakturą).
3. **Sprzątanie i właściciel**: kto zwykle sprząta ten apartament i lista kontrolna (każda linia to jeden punkt,
   np. „Pościel i ręczniki”, „Łazienka”). Właściciel apartamentu (kontrahent) jest opcjonalny.
4. **Ceny i sezony**: okresy z inną ceną (np. Sylwester, wakacje) dla wszystkich apartamentów albo dla jednego,
   z własnym minimalnym pobytem. Sezon jednego apartamentu ma pierwszeństwo przed sezonem dla wszystkich.
5. **Ustawienia → Użytkownicy**: konto z rolą **Sprzątanie** dla każdej osoby sprzątającej (bezpłatne).
   Recepcja (rola „Recepcja”) też może prowadzić rezerwacje i sprzątanie.

## Kalendarz
Każdy apartament to jeden wiersz, każdy dzień to kolumna (2 tygodnie albo miesiąc). Rezerwacja to pasek od
popołudnia dnia przyjazdu do rana dnia wyjazdu, więc wyjazd i przyjazd tego samego dnia stoją obok siebie.
- Kliknięcie wolnego dnia otwiera nową rezerwację z tym apartamentem i datą.
- Pasek można **przeciągnąć** na inny dzień albo apartament (na telefonie: przytrzymaj palec ~pół sekundy).
  Liczba nocy i cena zostają. Program nie pozwoli nałożyć dwóch rezerwacji; przez 8 s jest „Cofnij”.
  Przeciągać można rezerwacje wstępne i potwierdzone bez faktury.
- U góry: przyjazdy, wyjazdy i sprzątanie na dziś. Czerwony alarm, gdy gość przyjeżdża dziś, a apartament
  nie jest posprzątany.
- Pasek kreskowany = rezerwacja wstępna, mocniejszy kolor = gość zameldowany, blady = wymeldowany.

## Rezerwacja
Apartament, przyjazd, wyjazd, liczba osób, status (wstępna, potwierdzona, zameldowany, wymeldowany, odwołana,
nie przyjechał) i źródło (telefon, e-mail, strona, Booking.com, Airbnb, inne). Gość to kontrahent: pole ma
podpowiedzi po imieniu, nazwisku, telefonie albo NIP; gdy gościa nie ma, „+ Nowy gość” dodaje go bez wychodzenia
z rezerwacji (ten sam telefon albo e-mail = ta sama osoba, bez duplikatu).

**Wycena z cennika** liczy się na bieżąco przy zmianie apartamentu, dat i liczby osób (noce według sezonów,
weekendów i ceny podstawowej, dopłata za osoby, rabat, sprzątanie). Puste pole „Cena pobytu” = cena z cennika;
wpisana kwota ją zastępuje. Program ostrzega o minimalnym pobycie i o zbyt wielu osobach.

Płatność: zaliczka, wpłacono, kaucja zwrotna; „Do zapłaty” liczy się samo.
**Proforma na zaliczkę** i **Wystaw fakturę** tworzą szkic dokumentu (usługa noclegowa z numerem CWTON
i sprzątanie końcowe), który sprawdzasz i wystawiasz jak zwykłą fakturę. Do faktury potrzebny jest gość.
Odwołana rezerwacja zwalnia termin i usuwa nierozpoczęte sprzątanie.

## Sprzątanie
**Apartamenty → Sprzątanie** (szef i recepcja): stan każdego apartamentu dziś (alarm, do sprzątania, w trakcie,
gotowe, bez sprzątania), lista zaległych i na 7 dni z terminem („gość dziś o 15:00”), przydział osoby z listy
z wyszukiwaniem, przycisk „Sprawdzone” po kontroli i ręczne dodanie sprzątania (np. generalne).
**Zestawienie miesiąca** pokazuje, kto ile sprzątań zrobił (do rozliczenia osób sprzątających), z wydrukiem.

**Panel osoby sprzątającej** (`/sprzatanie`, rola „Sprzątanie”): tylko jej sprzątania na dziś i jutro oraz
nieprzydzielone („Biorę to sprzątanie”). Na karcie: adres, termin, instrukcja wejścia, lista kontrolna
(zapisuje się od razu po odhaczeniu; pierwsze odhaczenie = „w trakcie”), „✓ Gotowe” i zgłoszenie usterki albo
braku ze zdjęciami z aparatu. Osoba sprzątająca nie widzi cen, gości, faktur ani innych części programu;
„Sprawdzone” zaznacza tylko szef albo recepcja. Zdjęcia liczą się do miejsca na pliki firmy.

## Czego jeszcze nie ma (kolejne etapy)
Strona rezerwacji online dla gości, automatyczne wiadomości i mailing do gości, synchronizacja kalendarzy
z Booking.com i Airbnb (iCal, potem channel manager).

## FAQ
- **Czy mogę mieć wyjazd i przyjazd tego samego dnia?** Tak. Kolizja jest tylko przy wspólnej nocy.
- **Ile kosztuje osoba sprzątająca?** Nic. Płacisz 99 zł za pierwszy apartament i 39 zł za każdy kolejny.
- **Usunąłem apartament, a on nadal jest na liście.** Apartament z rezerwacjami tylko się wyłącza (zostaje
  w historii i na fakturach). Wyłączony nie liczy się do opłaty.
- **Recepcja nie widzi zakładek „Apartamenty” i „Ceny i sezony”.** Celowo: apartamenty i cennik zmienia szef.
