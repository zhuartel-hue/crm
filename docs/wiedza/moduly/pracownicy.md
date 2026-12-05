# Pracownicy: kartoteka, urlopy, czas pracy
Aktualizacja: 2026-12-04 · wersja: gałąź claude/project-thread-j77ea0

## Do czego służy
Moduł prowadzi kartotekę pracowników, wnioski o urlop i inne nieobecności oraz ewidencję czasu pracy.
Program sam liczy dni robocze, święta, wymiar czasu pracy w miesiącu, saldo urlopu i godziny ponad normę.
Każdy pracownik może mieć własny panel (na telefonie albo komputerze), w którym zaznacza początek i koniec pracy
i składa wnioski o urlop. **Pracownik nie zmieni wpisu po zapisaniu**: poprawia tylko szef, a każda poprawka
zostaje w historii (kto, kiedy, dlaczego, co było, co jest).

Moduł jest płatnym dodatkiem: **9 zł netto miesięcznie za każdego pracownika w kartotece**. Konto pracownika do
jego panelu nie płaci ceny planu. Włącza go Sygnavo (Panel Sygnavo → firma → moduł „Pracownicy”). Po włączeniu
w menu, w grupie „Organizacja”, pojawia się pozycja **Pracownicy**.

Kto widzi moduł: właściciel i księgowość. Handlowiec i magazyn nie widzą kartoteki, ale jeśli ich konto jest
połączone z kartą pracownika, mają w menu „Mój panel”.

## Pierwsze kroki (szef)
1. **Pracownicy → + Pracownik**: imię, nazwisko, stanowisko, rodzaj umowy (o pracę, zlecenie, B2B), daty umowy,
   wymiar etatu (1 = pełny, 0,5 = pół) i norma dzienna (pełny etat: 8 h).
2. **Wcześniejszy staż** (lata i miesiące u poprzednich pracodawców i za szkołę) decyduje o urlopie: 20 dni,
   a od 10 lat stażu 26 dni. Przy niepełnym etacie i w roku przyjęcia lub odejścia program liczy proporcjonalnie
   i zaokrągla w górę do pełnego dnia.
3. Na karcie pracownika, w sekcji **Urlop**, sprawdź wymiar na ten rok i urlop zaległy. Możesz je poprawić;
   przycisk „Przywróć wyliczenie” wraca do liczby z programu.
4. **Panel pracownika → Załóż konto**: e-mail (to będzie login) i hasło startowe. Przekaż hasło osobiście;
   przy pierwszym logowaniu pracownik ustawi własne.

Zaznaczenie **Bez ewidencji godzin** (zadaniowy czas pracy, kadra kierownicza, ryczałt za nadgodziny) wyłącza
start/stop i wpisy godzin dla tej osoby; urlopy i nieobecności działają normalnie.

## Panel pracownika („Mój panel”)
- **Zaczynam pracę / Kończę pracę**: jeden klik zapisuje godzinę.
- **Dopisz czas pracy**: gdy pracownik zapomniał kliknąć, wpisuje dzień, od, do i przerwę. Tylko po fakcie,
  nie na przyszłość, i bez nakładania się na inne wpisy.
- **Moje nieobecności**: przyciski **+ Urlop**, **+ L4 / choroba**, **+ Oddaję krew** i **+ Inny wniosek**
  (otwierają wniosek z wybranym rodzajem) oraz trzy listy: **Czekają na decyzję szefa**, **Zaplanowane
  i trwające** (zaakceptowane, które jeszcze się nie skończyły) i zwinięte **Wcześniejsze**.
- **Wniosek**: rodzaj, daty, opcjonalnie godziny (dla rodzajów, które można brać w godzinach),
  komentarz i załącznik (np. zaświadczenie z centrum krwiodawstwa, zdjęcie L4). Wniosek, który czeka,
  pracownik może anulować; zaakceptowany cofa tylko szef.
- **Mój czas pracy**: miesiąc dzień po dniu, suma godzin, wymiar, godziny ponad normę, karta PDF.
  Przy dniu jest przycisk **Poprawka**: pracownik pisze, co jest źle, a szef dostaje powiadomienie.
- Saldo urlopu i limity (na żądanie, opieka nad dzieckiem, siła wyższa, opiekuńczy).

Pracownik widzi tylko swój panel i swoje konto: żadnych faktur, klientów, wyszukiwarki ani innych pracowników.
Widzi też tylko firmę, w której ma kartę pracownika: gdy organizacja ma kilka firm, inne firmy nigdzie mu się
nie pokazują (także w Konto → Powiadomienia).

## Wnioski i nieobecności (szef)
- **Pracownicy → Wnioski**: wnioski czekające na decyzję i prośby o poprawkę czasu. **Akceptuj** albo **Odrzuć**
  (z odpowiedzią dla pracownika). Pracownik dostaje powiadomienie w panelu i na telefonie, jeśli je włączył.
- Wnioski czekają też na Start, w kafelku „Czeka na Ciebie”.
- Na karcie pracownika szef wpisuje nieobecność od razu zaakceptowaną (np. L4, nieobecność nieusprawiedliwiona).
- Program liczy tylko dni robocze (bez sobót, niedziel i świąt), pilnuje salda urlopu, rocznych limitów
  i nakładania się wpisów.

Rodzaje: urlop wypoczynkowy, na żądanie (do 4 dni z puli wypoczynkowego), okolicznościowy, opieka nad dzieckiem
do 14 lat (2 dni albo 16 h), siła wyższa (2 dni albo 16 h), urlop opiekuńczy (5 dni), bezpłatny, odbiór
nadgodzin, dzień wolny za święto w sobotę, krwiodawstwo, L4, badania lekarskie, szkolenie, inna usprawiedliwiona,
nieusprawiedliwiona (tylko szef). Przy L4 wpisuje się tylko daty, bez choroby.

**Krwiodawstwo**: w ustawieniach modułu wybierasz, czy wolny jest tylko dzień oddania krwi, czy też następny
dzień (domyślnie dwa dni). Źródła podają różnie, więc ustal to z księgową.

## Czas pracy (szef)
- **Pracownicy → Czas pracy**: miesiąc wszystkich pracowników: przepracowane godziny, wymiar, ponad normę,
  pora nocna, niedziele i święta, nieobecności. **CSV dla księgowej** i **karta PDF** każdego pracownika
  (z miejscem na podpisy i listą poprawek).
- Klik w pracownika: miesiąc dzień po dniu. **Popraw** przy wpisie zmienia godziny; trzeba wpisać powód.
  **+** przy dniu dodaje wpis (też z powodem). Usunięcie też wymaga powodu. Pod tabelą jest historia zmian.
- **Zamknij miesiąc**: po sprawdzeniu nikt (ani pracownik, ani szef) nie zmieni czasu pracy ani nieobecności
  w tym miesiącu. Można go otworzyć ponownie. Miesiąca z wpisem bez godziny zakończenia nie da się zamknąć.

Jak liczymy: wymiar = dni robocze × norma dzienna (święto w sobotę też obniża wymiar o jeden dzień).
Godziny ponad normę liczymy dzień po dniu (powyżej normy dziennej albo w dniu wolnym). Pora nocna to 8 godzin
od 22:00 (albo od 21:00, w ustawieniach). To podsumowanie do kontroli; wypłaty i nadgodziny rozlicza księgowa.

## Kalendarz urlopów
**Pracownicy → Kalendarz urlopów**: cały zespół w miesiącu, kto kiedy jest nieobecny. Obramowany znak oznacza
wniosek, który czeka na decyzję. Weekendy i święta są wyróżnione.
- **+ Dodaj nieobecność** (u góry) otwiera formularz z wyborem pracownika. Klik w pusty dzień w wierszu pracownika
  otwiera ten sam formularz z wybraną osobą i datą. Wpis jest od razu zaakceptowany, po zapisie wracasz do kalendarza.
- **Rok**: cały rok do wglądu. Dla każdej osoby 12 wierszy (miesiące) po 31 dni i suma dni według rodzaju
  (np. urlop wypoczynkowy, L4). Można wybrać jednego pracownika albo wszystkich; przełącznik **Miesiąc / Rok**.

## Koniec współpracy
Na karcie pracownika: **Zakończ** z datą. Konto pracownika zostaje wyłączone, a dane i ewidencja zostają do wglądu.
Od tej chwili nie płacisz za tę osobę. **Przywróć pracownika** cofa zakończenie (konto włączasz osobno).

## Czego moduł nie robi (etap 1)
Nie liczy wypłat, składek ZUS ani PIT i nie prowadzi e-akt osobowych. Delegacje, przypomnienia o badaniach
i szkoleniach BHP oraz dokumenty do potwierdzenia przez pracownika są w planie na etap 2.

## FAQ
**Czy pracownik może poprawić swój wpis?** Nie. Pisze prośbę o poprawkę, a zmienia szef, z powodem w historii.

**Czy za konto pracownika płacę jak za użytkownika?** Nie. Płacisz 9 zł netto miesięcznie za każdego pracownika
w kartotece, z kontem albo bez. Konto pracownika nie wlicza się do ceny planu.

**Skąd program zna święta?** Liczy je sam na każdy rok (w tym Wielkanoc i Boże Ciało, a od 2025 Wigilię).
Lista jest w Pracownicy → Ustawienia.

**Czy mogę wpisać urlop wstecz?** Szef tak. Pracownik może złożyć wniosek wstecz, ale nie urlop na żądanie.

**Jak dodać urlop?** Szef: Pracownicy → Kalendarz urlopów → **+ Dodaj nieobecność** albo klik w dzień w wierszu
pracownika (albo na karcie pracownika ramka „Wpisz nieobecność”). Pracownik: Mój panel → **+ Urlop** (wniosek czeka
na decyzję szefa).

**Dlaczego pracownik widział dwie firmy?** Konto należy do organizacji, a ekran Powiadomienia pokazywał wszystkie
jej firmy. Od 5.12.2026 pracownik widzi tylko firmę ze swoją kartą.
