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
- **Urlop {rok}: zostało X z Y dni**: pasek na samej górze panelu (pod powitaniem). „Zostało” jest już po odjęciu
  wniosków, które czekają na decyzję; ile czeka, widać obok. Niżej pełne saldo (przysługuje, zaległy,
  wykorzystane) i limity (na żądanie, opieka nad dzieckiem, siła wyższa, opiekuńczy).

Pracownik widzi tylko swój panel i swoje konto: żadnych faktur, klientów, wyszukiwarki ani innych pracowników.
Widzi też tylko firmę, w której ma kartę pracownika: gdy organizacja ma kilka firm, inne firmy nigdzie mu się
nie pokazują (także w Konto → Powiadomienia).

## Wnioski i nieobecności (szef)
- **Pracownicy → Wnioski**: wnioski czekające na decyzję i prośby o poprawkę czasu. **Akceptuj** albo **Odrzuć**
  (z odpowiedzią dla pracownika). Pracownik dostaje powiadomienie w panelu i na telefonie, jeśli je włączył.
- Wnioski czekają też na Start, w kafelku „Czeka na Ciebie”, a w menu przy **Pracownicy** jest czerwona cyfra:
  tyle wniosków i próśb o poprawkę czasu czeka na decyzję. Widzą ją osoby, które mogą otwierać Pracowników;
  znika, gdy wszystko jest załatwione.
- Na karcie pracownika szef wpisuje nieobecność od razu zaakceptowaną (np. L4, nieobecność nieusprawiedliwiona).
- Program liczy tylko dni robocze (bez sobót, niedziel i świąt), pilnuje salda urlopu, rocznych limitów
  i nakładania się wpisów.

Rodzaje: urlop wypoczynkowy, na żądanie (do 4 dni z puli wypoczynkowego), okolicznościowy, opieka nad dzieckiem
do 14 lat (2 dni albo 16 h), siła wyższa (2 dni albo 16 h), urlop opiekuńczy (5 dni), bezpłatny, odbiór
nadgodzin, dzień wolny za święto w sobotę, krwiodawstwo, L4, badania lekarskie, szkolenie, inna usprawiedliwiona,
nieusprawiedliwiona (tylko szef). Przy L4 wpisuje się tylko daty, bez choroby.

**Krwiodawstwo**: zawsze 2 dni płatnego wolnego, czyli dzień oddania krwi i dzień następny (art. 9 ust. 1 ustawy
o publicznej służbie krwi, Dz.U. 2024 poz. 281, na stałe od 20.04.2023). Pracodawca nie może odmówić. Dokumentem
jest zaświadczenie z centrum krwiodawstwa: pracownik robi mu zdjęcie telefonem przy wniosku, także później.

**Czego nie można odmówić**: krwiodawstwo, L4, opieka nad dzieckiem (art. 188 KP), siła wyższa (art. 148¹ KP),
urlop okolicznościowy, urlop opiekuńczy (art. 173¹ KP). Przy nich szef ma **Przyjmij** i **Poproś o zaświadczenie**
zamiast **Odrzuć**. Urlopu na żądanie co do zasady trzeba udzielić (odmowa tylko wyjątkowo, wyrok SN II PK 123/09).

## Zmiana dat wniosku i saldo urlopu
- **Zmiana dat**: wniosek, który czeka, zmienia pracownik (Mój panel → **Zmień daty**) albo szef przed decyzją,
  np. w czasie rozmowy (Wnioski → **Zmień daty**); wniosek dalej czeka. Przy zaakceptowanej nieobecności pracownik
  klika **Poproś o zmianę dat**: do decyzji szefa obowiązują stare daty, w Wnioskach szef ma **Zgadzam się na nowe
  daty** albo **Zostają stare daty**, a pracownik może prośbę wycofać. Każda zmiana zostaje w historii przy wniosku
  (stare i nowe daty, kto, kiedy, powód) i jest liczona w licznikach „czeka na decyzję”.
- Przy wniosku urlopowym widać saldo: „Urlop {rok}: zostało X z Y dni, licząc też czekające wnioski”. Gdy dni
  brakuje, jest znaczek „brakuje dni”.
- Ile urlopu zostało, szef widzi też na liście (kolumna „Urlop {rok}: zostało”, z liczbą dni czekających
  na decyzję) i na górze karty osoby.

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

## System czasu pracy
Na karcie pracownika (Edytuj dane) wybierasz system:
- **Podstawowy** (art. 129 KP): 8 h dziennie, przeciętnie 40 h tygodniowo; każda godzina ponad normę dnia to nadgodzina.
- **Równoważny** (art. 135 KP): w jedne dni do 12 h, w inne krócej; nadgodziny program liczy w miesiącu (ponad wymiar
  miesiąca) oraz ponad 12 h w dniu.
- **Ruchomy rozkład** (art. 140¹ KP): różne godziny rozpoczęcia; liczenie jak w podstawowym.
- **Zadaniowy** (art. 140 KP): bez ewidencji godzin (art. 149 § 2 KP).
„Nienormowany czas pracy” nie jest pojęciem z Kodeksu pracy; zwykle chodzi o system zadaniowy.
Pracownik sam zapisuje start i koniec pracy w Moim panelu; po zapisaniu nie może tego zmienić, zmienia tylko szef
(ręcznie albo na prośbę o poprawkę), z powodem w historii.

## Potwierdzenie godzin przez pracownika
Po zamknięciu miesiąca pracownik dostaje powiadomienie i w Mój czas pracy potwierdza godziny: zaznacza, że się
zgadzają, i podpisuje się palcem na ekranie (telefon) albo myszką. Program zapisuje datę, godzinę, urządzenie i podpis;
podpis jest na karcie PDF, a w Czas pracy kolumna **Potwierdził**. Gdy szef zmieni godziny po potwierdzeniu, program
prosi o ponowne potwierdzenie. To potwierdzenie w Sygnavo, nie kwalifikowany podpis elektroniczny.

## Dokumenty pracownika
Na karcie pracownika sekcja **Dokumenty**: CV, badania lekarskie (wstępne, okresowe, kontrolne), szkolenia BHP,
umowa i aneksy, uprawnienia (SEP, UDT, prawo jazdy, sanepid) i inne, pogrupowane według części akt osobowych
(rozporządzenie w sprawie dokumentacji pracowniczej, Dz.U. 2024 poz. 535, § 3). Przy dokumentach z terminem wpisujesz
**Ważny do**: program pokazuje „kończy się” (30 dni przed) i „po terminie”, na liście pracowników i na Start
w „Czeka na Ciebie”. Nowszy dokument tego samego rodzaju zastępuje starszy. Plik (zdjęcie albo PDF do 10 MB) jest
nieobowiązkowy. Dokumenty widzi szef i księgowość; pracownik w Moim panelu widzi tylko **Moje terminy** (rodzaj
i datę ważności), bez plików.
Okresowe BHP: stanowiska robotnicze co najmniej co 3 lata (szczególnie niebezpieczne co rok), kierownicy
i inżynieryjno-techniczni co 5 lat, administracyjno-biurowi co 6 lat. Termin badań wpisuje lekarz w orzeczeniu.

## Święta i zmiany w przepisach
Święta program liczy z art. 1 ustawy o dniach wolnych od pracy (Dz.U. 2025 poz. 296), w tym Wigilię od 2025 r.
Lista jest w Pracownicy → Ustawienia i w Moim panelu. Raz w tygodniu program sprawdza w wyszukiwarce aktów Sejmu
(API ELI), czy pojawiła się zmiana ustawy o dniach wolnych od pracy albo ustawy o publicznej służbie krwi, i wysyła
alarm do Sygnavo.

## Kalendarz urlopów
**Pracownicy → Kalendarz urlopów** to zwykły kalendarz miesiąca: tygodnie w wierszach, w każdym dniu nieobecności
z imieniem i nazwiskiem (albo, gdy wybierzesz jedną osobę, z pełną nazwą rodzaju, np. „Urlop wypoczynkowy”).
Soboty, niedziele i święta są na czerwono, przy święcie jest jego nazwa. Przerywana ramka = wniosek czeka na decyzję.
Pod kalendarzem lista nieobecności w miesiącu pełnymi słowami (pracownik, rodzaj, kiedy, status) i legenda tylko
z rodzajami, które w tym miesiącu są. Wszystko mieści się w szerokości okna, także na telefonie.
- Pole **Pracownik** (wpisz nazwisko): wszyscy albo jedna osoba.
- **+ Dodaj nieobecność** (u góry) albo klik w numer dnia otwiera formularz z tą datą (i wybraną osobą).
  Wpis jest od razu zaakceptowany, po zapisie wracasz do kalendarza.
- **Rok**: dla wybranej osoby 12 małych kalendarzy miesięcy (dni nieobecności w kolorze rodzaju) i suma dni według
  rodzaju. Dla „Wszyscy” zestawienie: ile dni każdej nieobecności miała każda osoba w roku.

## Koniec współpracy
Na karcie pracownika: **Zakończ** z datą. Konto pracownika zostaje wyłączone, a dane i ewidencja zostają do wglądu.
Od tej chwili nie płacisz za tę osobę. **Przywróć pracownika** cofa zakończenie (konto włączasz osobno).

## Czego moduł nie robi (etap 1)
Nie liczy wypłat, składek ZUS ani PIT i nie prowadzi e-akt osobowych. Delegacje, przypomnienia o badaniach
i szkoleniach BHP oraz dokumenty do potwierdzenia przez pracownika są w planie na etap 2.

## FAQ
**Czy pracownik może poprawić swój wpis?** Nie. Pisze prośbę o poprawkę, a zmienia szef, z powodem w historii.

**Czy konto do Mojego panelu kosztuje tyle co zwykłe konto w programie?** Nie. Płacisz 9 zł netto miesięcznie
za każdą osobę w kartotece, z kontem albo bez. Konto do Mojego panelu nie wlicza się do ceny planu.

**Skąd program zna święta?** Liczy je sam na każdy rok (w tym Wielkanoc i Boże Ciało, a od 2025 Wigilię).
Lista jest w Pracownicy → Ustawienia.

**Czy mogę wpisać urlop wstecz?** Szef tak. Pracownik może złożyć wniosek wstecz, ale nie urlop na żądanie.

**Gdzie wpisuje się urlop?** Szef: Pracownicy → Kalendarz urlopów → **+ Dodaj nieobecność** albo klik w dzień w wierszu
pracownika (albo na karcie pracownika ramka „Wpisz nieobecność”). Pracownik: Mój panel → **+ Urlop** (wniosek czeka
na decyzję szefa).
