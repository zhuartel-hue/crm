# Recepcja: wizyty i grafik (salony, gabinety)
Aktualizacja: 2026-12-05 · wersja: gałąź claude/project-thread-ildckh

## Do czego służy
Kalendarz wizyt dla salonu kosmetycznego, gabinetu medycyny estetycznej, SPA czy fizjoterapii. Każda osoba,
która przyjmuje klientów, ma w widoku dnia swoją kolumnę. Program pilnuje, żeby ta sama osoba albo ten sam gabinet
nie był zajęty dwa razy w tym samym czasie. Z wizyty jednym przyciskiem powstaje faktura.

Moduł jest dodatkiem: włącza go Sygnavo dla firmy (Panel Sygnavo → firma → moduł „Recepcja: wizyty i grafik”).
Po włączeniu w menu, w grupie „Organizacja”, pojawia się pozycja **Recepcja**.

## Cena
49 zł netto miesięcznie za pierwszą aktywną osobę w grafiku i 29 zł za każdą kolejną, najwyżej 299 zł za firmę
(NIP). Gabinety i urządzenia są bez opłat. Przy płatności rocznej obowiązuje zwykły rabat −10%. Aktualną kwotę widać
w **Ustawienia → Plan i płatność** oraz nad tabelą osób w **Ustawienia → Grafik**. Opłata wchodzi do faktury za plan
jako osobna pozycja „moduł Recepcja”. Konto z rolą „Recepcja” płaci jak zwykły użytkownik planu.

## Pierwsze kroki
1. **Recepcja → Grafik** (albo Ustawienia → Grafik).
2. W sekcji **Osoby** wpisz imię i nazwisko każdej osoby, która przyjmuje klientów, wybierz kolor i godziny pracy
   na każdy dzień, np. `9:00-17:00`. Przerwę wpisz jako dwa zakresy: `9:00-13:00, 14:00-17:00`.
   Puste pole oznacza dzień wolny.
3. W sekcji **Gabinety i urządzenia** możesz dodać np. „Gabinet 1” albo „Laser”. To nie jest obowiązkowe.
   Gdy wybierzesz gabinet przy wizycie, program nie pozwoli zająć go dwa razy w tym samym czasie.
4. Usługi to produkty z zaznaczonym polem **Usługa** (Produkty → Nowy produkt). W Grafiku, w sekcji
   **Czas usług**, wpisz, ile trwa każda usługa (w minutach). Ten czas jest też na karcie produktu.
5. Kliknij **Zapisz grafik**.

## Jak umówić wizytę
- W widoku dnia kliknij wolne miejsce w kolumnie osoby o wybranej godzinie. Formularz ma już dzień, godzinę i osobę.
- Albo kliknij **+ Wizyta** (także „+” obok Recepcji w menu albo **+ Wizyta** na karcie klienta).
- Wybierz klientkę (wpisz fragment imienia, nazwiska albo telefonu) i usługę. Na liście są osoby; najpierw
  te, których imię lub nazwisko zaczyna się od wpisanych liter. Firmy z NIP pokażesz, zaznaczając **pokaż też firmy**. Wpis bez NIP jest zawsze na liście osób,
  nawet gdy w Kontrahentach zostało zaznaczone „firma”.
  Nowej klientki nie trzeba dodawać w Kontrahentach: kliknij **+ Nowa klientka**, wpisz imię, nazwisko i telefon,
  **Dodaj**. Gdy ten numer telefonu ma już ktoś w bazie, program wybierze tę osobę zamiast tworzyć duplikat.
- Usługę wybierz z listy. Cena i czas usługi wpiszą się same,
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

## Przesuwanie wizyty
Chwyć wizytę w kalendarzu i przeciągnij ją w nowe miejsce. Na telefonie przytrzymaj palec na wizycie przez chwilę,
a potem przesuń (zwykłe przesunięcie palcem przewija kalendarz).
- **Widok dnia:** inna godzina i/lub inna osoba (kolumna).
- **Widok tygodnia:** inny dzień i/lub godzina; osoba zostaje ta sama.
Czas trwania wizyty się nie zmienia. Gdy nowy termin jest zajęty, wizyta zostaje na miejscu i pojawia się komunikat.
Po przesunięciu na dole ekranu przez kilka sekund jest **Cofnij**. Przesuwać można wizyty zaplanowane i potwierdzone
bez faktury; odbyte, odwołane i z fakturą zmienia się w formularzu wizyty.

## Przerwy, urlopy i dostępność specjalistów
- **Przerwa:** w Grafiku wpisz godziny dnia jako dwa zakresy, np. `9:00-13:00, 14:00-17:00`. W widoku dnia nagłówek
  osoby pokazuje „9:00–17:00 · przerwa 13:00–14:00”, a w kolumnie przerwa jest zakreskowana.
- **Urlop, choroba, szkolenie:** Recepcja → Grafik → **Urlopy i nieobecności**: osoba, rodzaj, od, do, **Dodaj**.
  W tych dniach w nagłówku osoby jest „urlop do …”, kolumna jest zakreskowana, a w widoku tygodnia przy dniu widać
  „Anna: urlop”. Gdy osoba ma w tym czasie umówione wizyty, program o tym napisze, żeby je przełożyć.
- **Wolne terminy** nie proponują godzin w przerwie ani w urlopie. Wizytę w takim czasie można zapisać ręcznie,
  ale program pokaże ostrzeżenie.

## Wiadomości do klientek (przypomnienia, podziękowania)
**Recepcja → Wiadomości.** Program sam wysyła klientkom wiadomości e-mail albo SMS. Na start są gotowe cztery
(wszystkie **wyłączone**, nic nie wychodzi, dopóki ich nie włączysz):
- Przypomnienie o wizycie (e-mail), dzień przed.
- Przypomnienie o wizycie (SMS), dzień przed. Jeśli firma miała włączone przypomnienie w Ustawieniach → SMS,
  przechodzi ono tutaj z tą samą treścią i godziną (i dalej działa).
- Podziękowanie za wizytę (e-mail), 3 godziny po wizycie.
- Potwierdzenie umówienia wizyty (e-mail), zaraz po umówieniu.

Przełącznik w pierwszej kolumnie włącza i wyłącza wiadomość. **Edytuj** pozwala zmienić nazwę, kanał, skrzynkę
nadawcy, moment (ile godzin przed albo po wizycie, po umówieniu), komu (wszystkie klientki albo tylko wizyty
u wybranej osoby / z wybraną usługą) i treść. Znaczniki, np. `{imie}`, `{data}`, `{godzina}`, `{usluga}`,
`{link_potwierdzenia}`, wstawisz kliknięciem; podgląd obok pokazuje gotową wiadomość z przykładową klientką.
**Wyślij próbną** wysyła ją na Twój e-mail albo telefon.

Zasady wysyłki: tylko między 8:00 a 21:00; każda wiadomość raz na wizytę; przypomnienia tylko do wizyt
zaplanowanych i potwierdzonych; podziękowanie bez wizyt odwołanych i nieobecności; podziękowanie i potwierdzenie
umówienia tylko dla wizyt po włączeniu wiadomości (stare wizyty nie dostaną nagle maili). Lista **Ostatnio wysłane**
pokazuje, co wyszło, a co zostało pominięte i dlaczego (np. „Klientka nie ma e-maila.”).

## Klientka potwierdza albo odwołuje wizytę
Znacznik `{link_potwierdzenia}` wstawia do wiadomości link do strony wizyty. Klientka widzi tam dzień, godzinę
i usługę oraz przyciski **Potwierdzam wizytę** i **Odwołuję wizytę** (bez logowania). Po kliknięciu status wizyty
zmienia się od razu w Recepcji na „potwierdzona” albo „odwołana”, a w notatce wizyty jest dopisek, że odwołała ją
klientka. Po terminie wizyty link już niczego nie zmienia. Recepcja może też sama oznaczyć wizytę przyciskiem
**Potwierdzona**.

## Konto dla recepcji
Właściciel w Ustawieniach → Użytkownicy dodaje osobę z rolą **Recepcja** (rola jest do wyboru, gdy firma ma moduł
Recepcja). Taka osoba po zalogowaniu od razu widzi kalendarz wizyt. Ma dostęp tylko do Recepcji: wizyty, wolne
terminy, klientki przy wizycie, szybkie dodanie klientki, Grafik z urlopami. Nie widzi faktur, banku, kosztów,
kontrahentów ani ustawień firmy. Fakturę z wizyty wystawia osoba z dostępem do faktur.

## Pytania
**Ile kosztuje Recepcja?** 49 zł za pierwszego specjalistę, 29 zł za każdego kolejnego, maksymalnie 299 zł za firmę
(netto, miesięcznie). Zobacz „Cena”.
**Czy Margot i ARI widzą Recepcję?** Nie. Moduł jest branżowy i plan wewnętrzny nie dostaje go sam.
**Czy mogę mieć wizytę bez osoby?** Tak. W widoku dnia trafia do kolumny „Bez osoby”.
**Czy recepcja może przesunąć wizytę myszką?** Tak, zobacz „Przesuwanie wizyty”.
**Czy w recepcji widać, kto jest dostępny?** Tak: godziny pracy, przerwy i urlopy są w nagłówkach kolumn
i na siatce, a **Wolne terminy** pokazują tylko godziny, w których osoba naprawdę przyjmuje.
**Czy jest status „wizyta potwierdzona”?** Tak: ustawia go recepcja albo sama klientka linkiem z przypomnienia.
**Czy jest rezerwacja online?** Jeszcze nie. To kolejne kroki modułu dla salonów.
