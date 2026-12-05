# Skrzynki pocztowe
Aktualizacja: 2026-11-30

## Do czego służy
Podłączona skrzynka pozwala wysyłać faktury, oferty i maile z adresu firmy, a odebrane maile pokazują się
w **Poczta** i na kartach kontrahentów. Każda skrzynka należy do jednej firmy.

## Jak podłączyć skrzynkę (krok po kroku)
1. Menu **System → Ustawienia**, przycisk **Skrzynki pocztowe** na górze strony.
   ![Ustawienia](../zrzuty/ustawienia-poczta.png)
2. W sekcji **Nowa skrzynka** wpisz **Adres e-mail**, **Nazwa nadawcy**, **Login** (zwykle adres e-mail) i **Hasło**.
3. Wpisz **Serwer IMAP** i **Port IMAP (SSL)**, **Serwer SMTP**, **Port SMTP** i **Szyfrowanie SMTP**
   (SSL/TLS zwykle port 465, STARTTLS zwykle 587). Te dane podaje dostawca poczty.
4. Kliknij **Zapisz skrzynkę**, potem **Test** przy skrzynce na liście.
   ![Nowa skrzynka](../zrzuty/poczta-skrzynka.png)

## Gmail
Dla Gmaila potrzebne jest „hasło aplikacji” z ustawień konta Google. Serwery: imap.gmail.com port 993,
smtp.gmail.com port 465.

## Foldery poczty
W **Poczta → Wiadomości** po lewej (na telefonie u góry) są foldery: **Odebrane**, **Wysłane**, **Zaplanowane**, **Robocze**,
**Archiwum** i **Spam**. Lista pokazuje jeden mail w wierszu: nadawca, temat z początkiem treści i godzina
(starsze: data). Nieprzeczytane są pogrubione, a liczba przy Odebranych to nieprzeczytane.
- Otwarcie maila oznacza go jako przeczytany: po powrocie (**← Wróć do listy** albo Wstecz w przeglądarce) nie jest
  już pogrubiony, a licznik Odebranych jest mniejszy. Rozwinięcie maila na karcie kontrahenta też go oznacza.
- Niebieski przycisk **← Wróć do listy** stoi w wierszu przycisków pod tematem, pierwszy od lewej, przed **Odpowiedz**.
- Przeczytanie przenosi się na skrzynkę na serwerze (np. w Gmailu mail też będzie przeczytany) przy najbliższym
  pobraniu poczty, a mail przeczytany w innym programie (np. Gmail na telefonie) staje się przeczytany w Sygnavo.
  Maile z historii Firmao są tylko w Sygnavo, więc tam nic się nie zmienia na serwerze.
- Nieprzeczytane w Sygnavo są tylko te maile, które są nieprzeczytane w Odebranych na serwerze poczty (tak liczy Gmail
  i telefon). Stary mail dociągnięty z historii skrzynki albo zarchiwizowany w Gmailu nie wisi jako nieprzeczytany.
- **Czerwona cyfra przy „Poczta” w menu** (po lewej, na każdym ekranie; na telefonie po otwarciu menu) to ta sama
  liczba nieprzeczytanych maili w Odebranych wybranej firmy (bez skrzynek archiwalnych, np. historii z Firmao).
- **Czerwona cyfra przy nazwie firmy** (u góry menu, na telefonie obok nazwy firmy w górnym pasku) to liczba
  nieprzeczytanych maili w Odebranych tej firmy, ta sama co licznik Odebranych. Kliknięcie otwiera Pocztę.
  Na przełączniku firm każda firma ma swoją cyfrę, więc widać nowe maile w drugiej firmie bez przełączania;
  na telefonie czerwona kropka na przycisku menu oznacza nowe maile w innej firmie. Liczba odświeża się sama co minutę
  (nowa poczta jest pobierana z serwera co kilka minut). Gdy nie ma nieprzeczytanych, cyfra znika. Osoby bez dostępu
  do Poczty (np. rola Magazyn) jej nie widzą.
- **Archiwizuj** przy mailu przenosi go do Archiwum w Sygnavo (na serwerze poczty nic się nie zmienia); **Przywróć z archiwum** cofa.
- **Zapisz roboczą** w nowej wiadomości zapisuje ją w Robocze (bez załączników z dysku); po wysłaniu robocza znika.
- **Spam** przenosi mail do folderu Spam (w Sygnavo i na serwerze). **To nie spam** przywraca go do Odebranych w Sygnavo.

## Kolumna Kontrahent na liście maili
Na liście maili (Odebrane, Wysłane i pozostałe foldery) obok nadawcy lub odbiorcy jest kolumna z kontrahentem.
- Odebrany mail: kontrahent rozpoznany po adresie nadawcy. Wysłany: po adresach odbiorców (Do, potem DW).
- Pasuje adres e-mail kontrahenta, adres do faktur albo adres jego osoby kontaktowej (wielkość liter bez znaczenia).
- Nazwa jest linkiem do karty kontrahenta. Długa nazwa kończy się „…”, pełna pojawia się po najechaniu.
- Gdy adres nie pasuje do żadnego kontrahenta tej firmy, komórka jest pusta. Wystarczy dopisać adres u
  kontrahenta, a kolumna od razu pokaże go także przy starszych mailach.
- Kontrahenci innej firmy nigdy się tu nie pojawiają.
- Na telefonie kontrahent jest w pierwszej linii, między nadawcą a godziną.

## Zaplanowana wysyłka (Zaplanuj)
Mail napisany wieczorem może wyjść rano. Piszesz całą wiadomość jak zwykle, a na końcu obok **Wyślij** klikasz
**🕓 Zaplanuj**. W okienku „Kiedy wysłać?” wpisujesz **datę i godzinę** albo klikasz gotowy termin (Jutro 8:00,
Jutro 13:00, Pon. 8:00, Za 1 godz.; po północy zamiast „Jutro” jest „Dziś”). Przycisk **Zaplanuj: pt. 4 gru, 8:00**
zapisuje wysyłkę.
- Działa wszędzie, gdzie wysyłasz maila: nowa wiadomość, odpowiedź, faktura (**Wyślij e-mailem**, **Przypomnij
  o płatności**), oferta (**Wyślij mailem**), zamówienie (**Wyślij do dostawcy**) i szybki mail na karcie kontrahenta.
- Godziny są w czasie polskim. Mail wychodzi ze skrzynki wybranej w polu **Od**, z treścią i stopką z szablonu.
- Załączniki (też PDF faktury, oferty, zamówienia) zapisują się w chwili planowania: wyjdzie dokładnie to, co widzisz.
- Zaplanowane maile są w folderze **Zaplanowane** z terminem przy każdym. Po otwarciu: **Wyślij teraz**,
  **Zmień termin**, **Edytuj** (treść, adresy, załączniki) albo **Anuluj wysyłkę** (mail wraca do Roboczych).
- Na fakturze, ofercie i zamówieniu widać pasek „E-mail do … zaplanowany na …”.
- Mail wychodzi najpóźniej pół minuty po terminie i trafia do Wysłanych. Oferta dostaje status „wysłana”,
  a przypomnienie o płatności liczy się dopiero w chwili wysyłki.
- Gdy wysyłka się nie uda (np. złe hasło skrzynki), mail zostaje w Zaplanowanych z czerwonym „nie wysłano” i opisem
  błędu. Sygnavo nie ponawia sam, żeby mail nie poszedł dwa razy: popraw skrzynkę i kliknij **Wyślij teraz**.

## Popraw tekst (AI)
Przy polu **Treść** w nowej wiadomości jest przycisk **✨ Popraw tekst**. Piszesz maila po swojemu, klikasz,
a po kilku sekundach w polu jest ten sam mail poprawiony: bez literówek, z polskimi znakami i przecinkami,
ułożony w czytelne akapity i napisany uprzejmie.
- AI nie dodaje nowych informacji i nie zmienia kwot, dat, numerów ani nazw. Linki, obrazki, logo, znaczniki
  (np. {numer}) i kolory zostają na swoim miejscu. Pozdrowienie na dole i cytowana wiadomość zostają bez zmian.
- Nic nie wysyła się samo. Przeczytaj tekst i kliknij **Wyślij** jak zwykle. **Cofnij poprawkę** przywraca
  Twój tekst (przycisk znika, gdy zaczniesz dalej pisać).
- Każdy użytkownik ma miesięczny limit poprawek (obok przycisku widać „zostało … w tym miesiącu”). Limit
  odnawia się 1. dnia miesiąca. Nieudana poprawka się nie liczy.
- Gdy AI nie utrzyma układu maila (np. zgubi link), Sygnavo niczego nie podmienia i pokazuje komunikat.
  Kliknij jeszcze raz.
- Prywatność: tekst maila trafia do dostawcy AI (Anthropic, model Claude) tylko po kliknięciu przycisku.
  Dostawca nie uczy modeli na tych danych, a Sygnavo nie zapisuje treści poprawianych maili.
- Przycisk jest w planach od **Faktury** wzwyż; dostępność dla firmy ustawia Sygnavo.

## Maile z grafiką (newslettery, powiadomienia o paczkach)
Mail, który nadawca wysłał z grafiką (np. InPost, Allegro, hurtownie), pokazuje się od razu tak jak u nadawcy:
z kolorami, układem, przyciskami i obrazkami wysłanymi w samym mailu (np. **kod QR do odbioru paczki**).
- **Obrazy z internetu** (logo, ikony, zdjęcia produktów) są na początku ukryte. Nadawca nie dowie się wtedy, że mail
  został otwarty. Nad mailem jest pasek z przyciskiem **Pokaż obrazy**.
- **Zawsze pokazuj od …** zapamiętuje nadawcę (osobno dla każdej firmy): od niego obrazy pokazują się od razu. Cofniesz
  to przyciskiem **Nie pokazuj automatycznie od …** przy mailu albo w **Poczta → Skrzynki**, sekcja **Zawsze pokazuj obrazy od**.
- Obrazy pobiera serwer Sygnavo, a nie Twój komputer czy telefon. Nadawca nie widzi Twojego adresu IP ani urządzenia.
  Niewidoczne „piksele śledzące” (obrazki 1×1, którymi nadawcy liczą otwarcia) Sygnavo zawsze usuwa.
- **Pokaż jako tekst** nad mailem pokazuje samą treść bez grafiki, a **Pokaż wygląd oryginalny** wraca do grafiki.
- Mail dopasowuje się do szerokości telefonu. W ciemnym motywie zostaje na białym tle, tak jak go zaprojektował nadawca.
- Zwykły mail z Gmaila, Outlooka czy telefonu, w którym nadawca nie wybrał czcionki, pokazuje się czytelną czcionką
  bezszeryfową (jak w Gmailu). Gdy nadawca ustawił własną czcionkę, rozmiar lub kolory, widać dokładnie jego wygląd.
  Drobny dopisek pod podpisem (np. klauzula poufności) jest mały, bo tak ustawił go nadawca.
- Skrypty, formularze i ukryte przekierowania z maili są zawsze wyłączone. Linki otwierają się w nowej karcie.
- Obrazki z treści maila nie są pokazywane na liście **Załączniki**, bo widać je w samym mailu.
- Starsze maile pobrane przed tą zmianą: przy pierwszym otwarciu Sygnavo raz doczytuje z serwera poczty brakujące
  obrazki z treści (tylko odczyt, nic się nie zmienia w skrzynce). Maile z historii Firmao mają zwykle sam tekst,
  bo Firmao nie przechowuje grafiki.

## Status wysłanego maila: doręczony, odrzucony, klient otworzył link
Przy każdym wysłanym mailu po prawej stronie wiersza (Poczta, maile kontrahenta, otwarty mail) widać status:
- **Wysłany**: serwer poczty wysłał maila, przez pierwsze 30 minut czekamy na odpowiedź serwera odbiorcy.
- **Doręczony**: minęło 30 minut i serwer odbiorcy nie odesłał zwrotu. Zły adres serwery odrzucają zwykle od razu,
  więc to bardzo pewna informacja, ale nie znaczy, że ktoś już przeczytał maila. Gdy zwrot przyjdzie później,
  status sam zmieni się na „Odrzucony”.
- **Odrzucony**: serwer odbiorcy odesłał maila. Obok powód po polsku (nie ma takiego adresu, skrzynka pełna,
  blokada) i link „Pokaż zwrot od serwera”. Popraw adres u kontrahenta i wyślij ponownie.
- **Opóźniony**: serwer odbiorcy chwilowo nie przyjmuje maili, poczta próbuje dalej.
- **Otwarto 14:05** / **Zapłacono 14:07** (maile z fakturą i linkiem „Zapłać”): klient wszedł na stronę płatności
  albo zapłacił online. Ten sam link jest w PDF faktury i w kodzie QR, więc nie wiemy, czy kliknął w mailu.

Wszystkie statusy doręczenia mają ten sam rozmiar i stoją w jednej linii, więc kolumnę czyta się jednym spojrzeniem;
różnią się kolorem i ikoną (szary Wysłany, zielony Doręczony, czerwony Odrzucony, pomarańczowy Opóźniony).
„Otwarto” / „Zapłacono” stoi obok (na telefonie i w kolumnie Poczty pod spodem).

Skąd to wiemy: zwroty (maile od „Mail Delivery System”) program łączy z wysłanym mailem. Otwarcia maila nie
śledzimy (bez niewidocznych obrazków). Wejście na stronę płatności liczy się dopiero, gdy na stronie jest człowiek
(ruch myszy, dotyk albo kilka sekund oglądania), więc skanery linków w poczcie klienta go nie wywołują. Twoje własne
wejścia, gdy jesteś zalogowany, się nie liczą. Zapisujemy tylko godzinę i typ urządzenia, bez adresu IP.
Status mają maile wysłane od 1 grudnia 2026; starsze zostają bez statusu. Oferty idą jako PDF w załączniku,
więc przy nich widać tylko status doręczenia.

### FAQ
- **Czy „Doręczony” znaczy, że klient przeczytał?** Nie. Znaczy, że serwer klienta przyjął maila.
- **Dlaczego klient mówi, że nie dostał, a jest „Doręczony”?** Najczęściej mail trafił do spamu u klienta.

## Historia starszych maili
Po podłączeniu skrzynki Sygnavo najpierw pobiera ostatnie maile, a potem w tle dociąga całą starszą historię, paczka co
kilka minut (w Gmailu także maile zarchiwizowane). Postęp widać w **Poczta → Skrzynki** przy dacie pobrania („pobieram
starszą historię…” albo „cała historia pobrana”). Dzięki temu na karcie kontrahenta i osoby kontaktowej widać też
dawną korespondencję. Załączniki starych maili pobierają się z serwera poczty dopiero przy pierwszym otwarciu.

## Kilka skrzynek w jednej firmie
- W Poczcie po lewej jest **Wszystkie skrzynki**, a pod nim każda skrzynka z własnym kolorem, nazwą i adresem.
  Kliknij skrzynkę, żeby zobaczyć tylko jej foldery (Odebrane, Wysłane, Spam, Kosz…) z licznikiem nieprzeczytanych.
- W widoku „Wszystkie skrzynki” przy każdym mailu jest kolorowa etykieta skrzynki (na telefonie kolorowy pasek z lewej).
- Program pamięta ostatnio otwartą skrzynkę. **Nowa wiadomość** wysyła z tej skrzynki, którą masz otwartą.

## Usuwanie, kosz i zaznaczanie ptaszkami
- W mailu przycisk **🗑 Usuń** przenosi go do folderu **Kosz** w Sygnavo i do kosza na serwerze poczty (jak „Usuń” w Gmailu).
- W Koszu: **Przywróć** odkłada mail na miejsce (też na serwerze), **Usuń na zawsze** kasuje go z Sygnavo i z kosza
  na serwerze. Tego nie da się cofnąć. Gmail sam opróżnia kosz po 30 dniach.
- Na liście zaznacz maile ptaszkami (ptaszek u góry zaznacza wszystkie) i wybierz: Usuń, Archiwizuj, Przeczytane albo
  Nieprzeczytane. Przeczytane/nieprzeczytane zmienia się też na serwerze, więc Gmail i telefon pokazują to samo.
- Gdy serwer poczty nie przyjmie zmiany, w Sygnavo nic się nie zmienia i pokaże się komunikat z przyczyną.

## Szablony maili
Wszystkie szablony są w **Poczta → Szablony** (zakładki u góry: Wiadomości, Szablony, Skrzynki). Rodzaje: ogólny mail,
wysyłka faktury, przypomnienie o płatności, WZ, oferta, **zamówienie do dostawcy** i **faktura cykliczna** (automatyczny mail z umowy).
- W **Nowej wiadomości** u góry jest pole **Szablon**: wybierz szablon, a temat i treść wypełnią się same. W zwykłym mailu
  lista pokazuje szablony ogólne (np. „Ogólny mail”); szablony faktury czy oferty pojawiają się przy wysyłce tego dokumentu,
  bo potrzebują jego numeru i kwoty. Przy dokumencie od razu wchodzi szablon domyślny.
- Gwiazdka ★ oznacza szablon domyślny danego rodzaju; kliknij ☆ przy innym, żeby był domyślny.
- Domyślny szablon faktury cyklicznej wysyła się sam; w umowie (pole „Szablon maila”) możesz wybrać inny.
- Szablon może mieć **markę**: jej logo wstawi się w miejscu {logo}, gdy dokument nie ma własnej marki.

## Stopka maila i logo
- Pole **Stopka maila** przy skrzynce dopisuje się pod każdym mailem z tej skrzynki.
- Logo nie dochodzi do maili samo. Wpisz znacznik **{logo}** w stopce albo w szablonie maila (Szablony),
  a w tym miejscu pojawi się logo. W treści pisanego maila ten sam znacznik wygląda tak: **[logo firmy]**.
- Które logo: wybrana przy wysyłce **marka**, inaczej marka skrzynki (pole „Marka” przy skrzynce), inaczej logo firmy
  z Ustawień. Marka faktury lub oferty podpowiada się sama przy wysyłce.

## Alias jako osobna skrzynka (Google Workspace)
Gdy firma ma drugą domenę jako alias na tym samym koncie Google (np. info@druga-domena.pl przychodzi do
info@pierwsza-domena.pl), alias może być osobną skrzynką w Sygnavo:
1. W Gmailu dodaj alias w **Ustawienia → Konta → Wyślij pocztę jako** (inaczej Gmail podmieni nadawcę).
2. W Sygnavo dodaj nową skrzynkę: **Adres e-mail** = alias, **Login** = główny adres konta, **Hasło** = to samo
   hasło aplikacji, serwery Gmaila jak wyżej.
3. Na liście skrzynek alias ma plakietkę „alias konta …”.

W skrzynce aliasu są tylko maile wysłane na alias (oraz wysłane z aliasu), a odpowiedzi idą z aliasu.
Skrzynka główna pomija maile, które trafiły tylko na alias, więc każdy mail jest w jednym miejscu
(mail wysłany na oba adresy widać w obu). Skrzynka główna i alias mogą należeć do różnych firm tej samej organizacji.

## Spam i blokowanie nadawców
- Sygnavo pobiera tylko **Odebrane** i **Wysłane**. Filtr spamu dostawcy poczty (np. Gmaila) działa więc przed Sygnavo.
- Przycisk **Spam** przy mailu przenosi go do folderu spamu na serwerze poczty (Gmail uczy się na tym filtra) i usuwa z Sygnavo.
- **Blokuj nadawcę** lub **Blokuj domenę**: kolejne maile od tego adresu albo z tej domeny nie są pobierane,
  a dotychczasowe znikają z Sygnavo (na serwerze poczty zostają). Listę blokad i **Odblokuj** znajdziesz w Poczta → Skrzynki.

## Historia maili z poprzedniego programu (Firmao)
- Dawne maile z Firmao (odebrane i wysłane, z treścią) można przenieść do Sygnavo. Trafiają do skrzynki o tym
  samym adresie. Jeśli takiej skrzynki jeszcze nie ma, powstaje **skrzynka-archiwum**: widać w niej historię,
  ale nic się z niej nie wysyła ani nie pobiera.
- Maile od razu widać na karcie kontrahenta w zakładce **Maile**: z jego adresów, od jego osób kontaktowych
  i od wszystkich ludzi z jego domeny (cała firma). Osoba kontaktowa pokazuje tylko swoje maile.
- Powiązanie z kontrahentem bierze się z Firmao, a gdy go nie ma, z adresu e-mail.
- Przeniesienie można powtarzać: niczego nie dubluje. Maile oznaczone w Firmao jako spam trafiają do folderu Spam,
  wersje robocze są pomijane.
- Załączników Firmao nie udostępnia. Gdy później podłączysz tę skrzynkę (Poczta → Skrzynki, ten sam adres),
  Sygnavo dopisze treść i załączniki z serwera poczty do tych samych wiadomości, bez duplikatów.

## Dobrze wiedzieć
- Sygnavo pobiera pocztę co kilka minut i niczego nie usuwa ani nie zmienia na serwerze poczty.
- Hasło jest zapisane w postaci zaszyfrowanej.
- **Usuń** odłącza skrzynkę od Sygnavo; poczta na serwerze zostaje.

## Co zrobić, gdy coś nie działa
Przy skrzynce na liście widać ostatni błąd. Najczęściej: złe hasło (w Gmailu zwykłe hasło nie działa, potrzebne
hasło aplikacji), zły serwer albo port.

## Duplikuj szablon

- Na liście szablonów (Poczta → Szablony) przy każdym szablonie jest „Duplikuj”, a w edycji szablonu „Duplikuj szablon”. Powstaje kopia „Kopia – nazwa” z tą samą treścią, tematem, rodzajem i skrzynką; od razu otwiera się jej edycja.
- Kopia nie jest domyślna. Żeby jej używać zamiast oryginału, kliknij „☆ ustaw”.
- Niezapisane zmiany w otwartym szablonie nie trafiają do kopii: najpierw Zapisz, potem Duplikuj.

## Szablony z grafiką (Grafika / HTML) i domyślny szablon skrzynki

- Treść szablonu i nowej wiadomości piszesz w edytorze z przełącznikiem **Grafika** (pogrubienie, kursywa, lista, link, kolor, obraz z adresu https, logo) albo **HTML** (kod). Podgląd jest pod formularzem, na całą szerokość strony, i pokazuje maila tak, jak zobaczy go klient: z przykładowymi danymi, stopką i logo wybranej skrzynki oraz linkiem „zapłać online”, gdy firma ma włączone płatności online (program dopisuje go sam do maili z fakturą). Gdy szablon nie ma stopki ani logo, nad podglądem pojawia się czerwone ostrzeżenie.
- Stopkę (logo, dane firmy, link) wpisujesz na dole szablonu. Osobnej stopki nie ma: każda skrzynka ma swoje szablony, więc marki się nie mieszają.
- W szablonie zaznacz „Domyślny w swojej skrzynce”. Nowa wiadomość i odpowiedź z tej skrzynki zaczynają się od tego szablonu. Inny wybierasz z listy „Szablon”.
- Odbiorca dostaje maila w dwóch wersjach: z grafiką (HTML) i tekstową. Program usuwa z HTML skrypty i niebezpieczne elementy.

## Odpowiedź na maila

- Odpowiedź idzie zawsze z adresu, na który przyszła wiadomość. Pole „Od” jest wtedy zablokowane. Dotyczy to też wiadomości z archiwum: program wybiera aktywną skrzynkę o tym adresie.
- Piszesz na górze. Cytat oryginału jest zwinięty pod „… pokaż cytowaną wiadomość”. Odbiorca widzi go pod odpowiedzią z oryginalnym formatowaniem (szara linia z lewej, jak w Gmailu). Cytat możesz odznaczyć.

### FAQ
- **Czy mogę odpowiedzieć z innego adresu?** Nie. Odpowiedź idzie z adresu, na który klient napisał, żeby nie pomylić marek. Nowego maila z innego adresu wyślesz przez „Nowa wiadomość”.
- **Gdzie zmienić stopkę?** W Poczta → Szablony, w domyślnym szablonie skrzynki.

## Cała rozmowa przy mailu
Aktualizacja: 2026-12-05

Po otwarciu maila pod jego treścią jest sekcja **Cała rozmowa**: wszystkie maile tej samej wymiany, odebrane
(niebieski pasek) i wysłane (zielony pasek, lekko wcięte), od najstarszego. Nie trzeba przełączać się na Wysłane.
Pod nadawcą jest odnośnik „Cała rozmowa: N wiadomości”, który przewija do tej sekcji. Otwarty mail ma dopisek
„ten mail”, pozostałe przycisk „Otwórz”. Cytat poprzedniej wiadomości jest schowany pod „Pokaż cytowany tekst”.

Jak program składa rozmowę:
- odpowiedź z Sygnavo, Gmaila czy telefonu ma w nagłówku odnośnik do maila, na który odpowiada, więc łączy się
  z nim nawet po zmianie tematu i między skrzynkami tej samej firmy;
- odpowiedź bez takiego odnośnika („Re:”, „Odp:”, np. stare maile z Firmao) dołącza do najbliższego wcześniejszego
  maila o tym samym temacie i z tą samą osobą po drugiej stronie;
- nowy mail bez „Re:” zawsze zaczyna nową rozmowę, nawet gdy temat jest ten sam (dwa osobne „Zapytanie” od tej
  samej osoby to dwie rozmowy).

W rozmowie są maile z Odebranych, Wysłanych i Archiwum tej firmy. Nie ma w niej spamu, kosza, roboczych
i zaplanowanych ani maili innej firmy. Mail bez odpowiedzi wygląda jak dotąd, bez tej sekcji.

### FAQ
- *Wysłałem odpowiedź z telefonu lub Gmaila, czy będzie w rozmowie?* Tak, gdy skrzynka jest podłączona do Sygnavo:
  program pobiera folder Wysłane z serwera poczty i dołącza odpowiedź do rozmowy przy najbliższym sprawdzeniu poczty.

## Jak często program sprawdza pocztę

- Program pobiera nowe maile ze wszystkich skrzynek co minutę. Otwarta lista wiadomości sama się odświeża, gdy przyjdzie nowy mail (sprawdza co 30 sekund; nie odświeża, gdy coś zaznaczasz albo wpisujesz).
- Od razu: przycisk ↻ obok wyszukiwarki pobiera pocztę natychmiast.

## Maile z historii Firmao i ich załączniki

- Maile sprzed przejścia na Sygnavo przyszły z Firmao z treścią, ale bez plików załączników: Firmao nie udostępnia ich na zewnątrz, a serwer poczty trzyma tylko najnowsze wiadomości.
- Gdy taki mail miał załącznik, w miejscu załączników widać: „Ten mail miał załącznik w Firmao…”. Plik otworzysz w Firmao (Poczta, ten sam nadawca i data).
- Ważny plik możesz dodać do Sygnavo sam: pobierz go z Firmao i dołącz w karcie kontrahenta albo prześlij sobie mailem.

## Kolory przycisków

- W Poczcie i przy mailach na kartach kontrahenta i osoby: **Odpowiedz** jest zielony, **Usuń** czerwony, **Archiwizuj** bladoczerwony, **← Wróć do listy** niebieski, **↪ Przekaż dalej** biały (od 3.12.2026). Kolory są te same w jasnym i ciemnym motywie.

## Stopka i podpis są w treści szablonu

- Osobnej stopki ani podpisu nie ma (od 2.12.2026). Pozdrowienie, imię i nazwisko, logo i dane firmy piszesz na dole treści szablonu. Program nic nie dokleja przy wysyłce: klient dostaje dokładnie to, co widzisz w podglądzie szablonu.
- Gotowy blok z logo i danymi wstawisz przyciskiem „Wstaw A”, „Wstaw B” albo „Wstaw C” nad znacznikami. Wpisze się on jako zwykły tekst z danymi wybranej skrzynki (nazwa nadawcy, marka, adres, e-mail, strona) i możesz go poprawić. Logo zostaje znacznikiem {logo}: przy wysyłce wstawia się logo marki.
- Każda skrzynka ma swoje szablony, więc marki się nie mieszają. Gdy maile piszą różne osoby, zrób dwa szablony (np. „Faktura – Monika” i „Faktura – Arkadiusz”) i wybierz właściwy przy pisaniu.
- Lista szablonów (Poczta → Szablony) to jedna tabela: nazwa, rodzaj, skrzynka, domyślny, temat. Nad tabelą filtry: rodzaj i skrzynka („wspólne” to szablony dla każdej skrzynki). „☆ ustaw” zmienia szablon domyślny.
- Szablon z „wszystkie skrzynki” zaznaczony jako domyślny działa w każdej skrzynce, która nie ma własnego domyślnego szablonu tego rodzaju. Własny domyślny skrzynki ma pierwszeństwo.
- Link „Zapłać online” program wstawia nad „Pozdrawiam”, gdy szablon nie ma znacznika {link_platnosci}.
- Starsze szablony ze znacznikami {stopka} albo {podpis} działają jak dawniej, dopóki ich treść nie zostanie wpisana do szablonu (robi to obsługa Sygnavo jednym poleceniem; mail dla klienta wygląda tak samo).

### FAQ
- **Gdzie zmienić stopkę albo podpis?** W Poczta → Szablony, na dole treści szablonu skrzynki.
- **Gdzie zniknęło pole „Podpis” przy skrzynce i w nowej wiadomości?** Usunęliśmy je, żeby wszystko było w jednym miejscu, w szablonie.

## Domyślna skrzynka nowej wiadomości

- W Poczcie przy skrzynce jest ☆ (pojawia się po najechaniu, na telefonie zawsze). Kliknięcie ustawia skrzynkę jako domyślną: przy niej widać „★ domyślna” i z niej startuje „Nowa wiadomość”.
- Drugie miejsce: Poczta → Ustawienia (zakładka Skrzynki), pole „Domyślna skrzynka” na górze i przycisk „Ustaw jako domyślną”. W tabeli skrzynek domyślna ma znaczek „★ domyślna”.
- Domyślna skrzynka obowiązuje wszędzie, gdzie zaczyna się nowy mail: „Nowa wiadomość”, „Napisz e-mail” i przycisk „E-mail” na karcie kontrahenta, „Napisz e-mail” na karcie osoby. W polu „Od” jest oznaczona „★”. Inną skrzynkę dla jednego maila wybierasz w tym polu.
- Ustawienie jest osobne dla każdej osoby i firmy (np. właściciel pisze z ipkam.pl, pracownik z innej skrzynki). Bez wyboru domyślna jest pierwsza skrzynka w kolejności.
- **Zamiast adresu e-mail widzę „[email protected]”. Co to znaczy?** To była ochrona adresów przed robotami po stronie pośrednika sieciowego (Cloudflare), która w treści maila w programie zostawała zamiast adresu. Mail u odbiorcy miał prawdziwe adresy. Sygnavo wyłącza tę podmianę dla swoich stron, więc adresy widać normalnie.
- **Gdzie ustawić domyślną skrzynkę?** Poczta → Ustawienia → „Domyślna skrzynka” albo ☆ przy skrzynce w Poczcie.
- Nowa wiadomość otwarta z konkretnej skrzynki wychodzi z tej skrzynki. Odpowiedź zawsze idzie z adresu, na który przyszła wiadomość.

## Obrazek w treści maila (np. zrzut ekranu)

- W „Nowej wiadomości” i w odpowiedzi obrazek wstawisz w miejscu kursora na trzy sposoby: wklej zrzut ekranu (Ctrl+V, na Macu ⌘V), przeciągnij plik w treść albo kliknij „🖼 Obraz” i wybierz plik (PNG, JPEG, GIF, WEBP, do 10 MB).
- Odbiorca widzi obrazek w treści, w tym samym miejscu (jak w Gmailu), a nie jako załącznik. Tak samo w folderze Wysłane.
- Duży zrzut (np. z ekranu Retina) jest zmniejszany do 1600 px szerokości, a w mailu wyświetla się najwyżej na 640 px; na telefonie odbiorcy dopasowuje się do ekranu.
- „🌐 Obraz z adresu” wstawia obrazek z adresu https (jak dotąd).
- Wersja robocza i mail zaplanowany zachowują obrazki.
- **Dlaczego obrazek nie jest załącznikiem?** Bo jest częścią treści. Jeśli klient ma dostać plik do pobrania, dodaj go przez „Wybierz pliki”.

## Dlaczego w nowej wiadomości jest mało szablonów

- W „Nowej wiadomości” bez dokumentu są tylko szablony rodzaju „Ogólny” (wspólne i przypisane do wybranej skrzynki). Szablony faktury, oferty, WZ i przypomnienia mają znaczniki dokumentu ({numer}, {kwota}), więc pojawiają się, gdy wysyłasz dokument przyciskiem „Wyślij e-mailem”.
- Nowa wiadomość bez odbiorcy: kursor od razu stoi w polu „Do”. Wpisz fragment nazwy kontrahenta, osoby kontaktowej, adresu albo NIP, a lista podpowie adresy. Przy odpowiedzi i mailu z dokumentu (adres już wpisany) kursor zostaje bez zmian.

## Wyślij załączniki

- W otwartym mailu przy „Załączniki” jest przycisk „Wyślij załączniki do…”. Gdy plików jest kilka, zaznaczasz, które wysłać.
- Otwiera się nowa wiadomość z samymi plikami: bez treści i bez cytatu oryginalnego maila, więc odbiorca nie widzi, od kogo i po co przyszły pliki. Temat podpowiada się z nazwy pliku, kursor stoi w polu „Do”.
- Mail wychodzi ze skrzynki, na którą przyszedł oryginał (można zmienić), z domyślnym szablonem tej skrzynki. Trafia do historii kontrahenta, do którego go wysłano. Można go też zaplanować albo zapisać jako roboczy (pliki zostają).

## Przekaż dalej

- Przy mailu (w Poczcie oraz na kartach kontrahenta i osoby) jest biały przycisk **↪ Przekaż dalej**. Gdy mail ma załączniki, po kliknięciu wybierasz **Z załącznikami** albo **Bez załączników**. Mail bez załączników od razu otwiera formularz.
- Formularz „Przekaż dalej”: temat „Fwd: …”, kursor w polu „Do” (wpisz fragment nazwy kontrahenta, osoby, adresu albo NIP, lista podpowie adresy), na górze piszesz swój tekst. Pod spodem widać przekazywaną wiadomość (od kogo, kiedy, do kogo, treść) i listę załączników do odznaczenia.
- Odbiorca dostaje Twój tekst, pod nim „Przekazana wiadomość” z nagłówkiem (Od, Data, Temat, Do, DW) i pełną treścią oryginału z jego wyglądem i obrazkami, oraz zaznaczone załączniki.
- Mail wychodzi ze skrzynki, do której należy przekazywana wiadomość, z domyślnym szablonem tej skrzynki. Można go zaplanować albo zapisać jako roboczy.
- Pliki, których nie ma w Sygnavo (za duże, albo maile przeniesione z Firmao, które nie oddało załączników), formularz wymienia z nazwy z informacją, że nie zostaną dołączone.

### FAQ
- **Czym różni się „Przekaż dalej” od „Wyślij załączniki do…”?** „Przekaż dalej” wysyła cały mail z treścią i nadawcą. „Wyślij załączniki do…” wysyła same pliki, bez treści oryginału.

## Odpowiedzi wysyłane przez asystenta (konektor Claude)

- Asystent podłączony do Sygnavo może wysłać maila ze skrzynki firmy (narzędzie `send_email`), tylko po potwierdzeniu użytkownika albo według zasad ustalonych przez właściciela firmy.
- Z opcją `template` treść trafia w domyślny szablon ogólny skrzynki (Poczta → Szablony): powitanie, logo i stopka marki są z szablonu, a treść odpowiedzi stoi w miejscu pustych linii, tak jak przy „Odpowiedz” w Poczcie.
- Opcja `dry_run` daje podgląd gotowego maila bez wysyłki, żeby pokazać go do akceptacji.
- Zrzuty ekranu idą w treści maila (nie jako załącznik), w miejscu znacznika `[obraz: nazwa]`.
