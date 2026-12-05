# Kontrahenci i karta kontrahenta
Aktualizacja: 2026-12-02 (przycisk KSeF na karcie, nazwa skrócona, nabywca na fakturach)

## Link do kontrahenta na każdej liście
Na listach faktur, należności, WZ, ofert, zamówień, umów, kosztów, zadań, połączeń, poczty, sprzętu i w kalendarzu
nazwa kontrahenta jest linkiem (po najechaniu myszką pogrubia się). Kliknięcie otwiera jego kartę. Tak samo na podglądzie faktury,
WZ, oferty, zamówienia i faktury kosztowej. Gdy dokument nie jest powiązany z kontrahentem z bazy (np. jednorazowy
nabywca), nazwa jest zwykłym tekstem.

## Co jest na karcie
- Na górze: nazwa, NIP, adres, telefon, e-mail i szybkie przyciski **+ Faktura**, **+ WZ**, **+ Oferta**, **E-mail**.
- W danych kontrahenta są dwa adresy e-mail: **E-mail kontaktowy** (zwykła korespondencja) i **E-mail do faktur**
  (np. księgowość klienta). Faktury, przypomnienia o płatności i faktury cykliczne podpowiadają e-mail do faktur,
  a gdy jest pusty, kontaktowy. **Kraj** wybierasz z listy (domyślnie Polska); idzie na faktury i do KSeF.
- Podsumowanie: **Do zapłaty** (wszystkie nieopłacone faktury), **Po terminie**, **Sprzedaż razem**.
  Kliknięcie **Do zapłaty** lub **Po terminie** otwiera Należności wyszukane po NIP kontrahenta; sumy u góry
  (Nieopłacone, Po terminie) dotyczą wtedy tylko tego kontrahenta, tak jak na karcie. Bez wyszukiwania
  Należności pokazują sumy całej firmy.
- Pasek skrótów z liczbami, który przenosi do sekcji: Notatki, Maile, Faktury, WZ/PZ, Oferty, Zamówienia, Umowy,
  Zadania, Sprzęt, Koszty, Rozmowy, SMS, Pliki, Osoby, Historia.
- Sekcje w kolejności: notatki, faktury, WZ i PZ (z kolumną zapłaty), maile, rozmowy telefoniczne, oferty,
  zamówienia, umowy, zadania, sprzęt, koszty (faktury od tego kontrahenta, także dopasowane po NIP), osoby
  kontaktowe, historia zmian (kto i kiedy wystawił, zmienił albo zapłacił dokumenty tego kontrahenta).
- Dane kontrahenta edytujesz wprost w nagłówku karty (opis niżej) albo wszystkie naraz w zakładce **Dane**.

## Edycja pól wprost na karcie

- Przy każdej danej w nagłówku karty (nazwa, typ, następny kontakt, NIP, REGON, KRS, adres, telefon, e-mail,
  e-mail do faktur, strona www, adres do korespondencji, numer konta) jest mały ołówek **✎**. Kliknij go: pod
  nagłówkiem otwiera się pole tylko tej danej, wpisz nową wartość i kliknij **Zapisz** (Esc albo **Anuluj** zamyka bez zmian).
- Puste pola uzupełnisz przez **+ dodaj** na końcu linii z danymi: pojawia się lista brakujących pól do wyboru.
- Kliknięcie samego numeru telefonu dalej dzwoni, e-maila otwiera nową wiadomość, a strony www otwiera stronę.
- Adres zmienia się razem: ulica i numer, kod, miasto i kraj. Kraj i typ wybierasz, wpisując fragment nazwy.
- Przy zmianie NIP program podpowiada, jeśli taki NIP ma już inny kontrahent w bazie, a po zapisie od nowa sprawdza
  białą listę VAT i GUS.
- Każda zmiana trafia do zakładki **Historia** i na **Oś czasu**: co zmieniono, z jakiej wartości na jaką i kto.

## Faktury do KSeF automatycznie
Na liście kontrahentów pierwsza kolumna **KSeF** pokazuje, czy faktury dla kontrahenta idą do KSeF same:
- **zielony ptaszek**: faktura idzie do KSeF automatycznie zaraz po wystawieniu (także cykliczna),
- **pusty kwadracik**: faktura czeka, wysyłasz ją ręcznie (zaznacz na liście faktur i kliknij „Wyślij zaznaczone do KSeF”).
Kliknięcie ikony przełącza ustawienie. To samo pole jest w edycji danych kontrahenta.

Na **karcie kontrahenta** obok nazwy jest przycisk **KSeF**:
- zielony **✓ KSeF auto**: faktury tego kontrahenta idą do KSeF automatycznie po wystawieniu,
- czerwony **KSeF ręcznie**: każda faktura czeka na liście faktur, aż zaznaczysz ją w kolumnie KSeF i klikniesz
  „Wyślij zaznaczone do KSeF”.
Jedno kliknięcie przełącza. Na dole pojawia się krótki komunikat z przyciskiem **Cofnij** (kilka sekund), gdyby
kliknięcie było przypadkowe. Gdy firma nie ma jeszcze podłączonego KSeF, przycisk jest wyszarzony, ale ustawienie
i tak się zapisuje i zadziała po podłączeniu.

## Nazwa skrócona
Kontrahent może mieć **nazwę skróconą** (np. „Gryf Ochrona” zamiast pełnej nazwy spółki), jak w Firmao.
- Na karcie i na liście kontrahentów widać nazwę skróconą; pełna nazwa jest na karcie pod spodem i po najechaniu
  myszką na liście. Lista sortuje się po nazwie skróconej.
- Każda wyszukiwarka i każde pole wyboru kontrahenta (faktura, oferta, zamówienie, WZ, umowa, zadanie, sprzęt,
  wyszukiwarka całego programu) znajduje kontrahenta także po nazwie skróconej.
- Na fakturze, PDF i w KSeF zawsze jest **pełna nazwa**.
- Dodajesz ją przez **+ dodaj → nazwa skrócona** albo ołówkiem przy nazwie; jest też w zakładce **Dane**.
- Przy przenoszeniu danych z Firmao nazwa skrócona przechodzi razem z kontrahentem.

## Nabywca na fakturach (np. szkoła, za którą płaci powiat)
Gdy jednostka (szkoła, MOPS, ośrodek) dostaje faktury, ale nabywcą jest gmina lub powiat, wpisz na karcie jednostki
**+ dodaj → nabywca na fakturach**: wybierz nabywcę (np. POWIAT CHOJNICKI) i rolę odbiorcy (zwykle „JST – odbiorca”).
Potem **+ Faktura** z karty szkoły sama wpisuje powiat jako nabywcę, a szkołę jako odbiorcę. Gdy na nowej
fakturze wybierzesz szkołę jako nabywcę, program podpowie jednym przyciskiem, żeby nabywcą był powiat.
Więcej: [Odbiorca na fakturze](faktury-wystawianie.md#odbiorca-inny-niż-nabywca-gmina-powiat-szkoła).
Nowy kontrahent (dodany ręcznie, z faktury albo przez asystenta) ma ptaszek zaznaczony od razu, gdy firma ma włączony
KSeF (Ustawienia → KSeF). Możesz go odznaczyć.

## Dane jak w Firmao
Przy wpisywaniu NIP-u nowego kontrahenta rozwija się lista „Już w bazie: …” z kontrahentami o pasującym NIP-ie;
kliknięcie otwiera ich kartę, więc łatwo uniknąć dubla. Tak samo podpowiadają pola NIP na fakturze, w umowie
cyklicznej i w koszcie (sprzedawca). Po wpisaniu NIP-u nazwa, adres, REGON i KRS pobierają się same z GUS, a karta pokazuje status VAT i rachunki
z białej listy ([Dane firmy po NIP i biała lista](gus-biala-lista.md)). Oprócz nazwy, NIP i adresu: **typ** (klient, dostawca, partner, podwykonawca, producent, inwestor, konkurencja, inny),
**REGON**, **KRS**, **numer konta**, **adres do korespondencji** i **następny kontakt**. Te pola wczytują się też
z Firmao przy ponownym imporcie. Na liście kontrahentów filtr **skontaktować się dziś** pokazuje tych, z którymi
kontakt wypada dziś lub wcześniej, a filtr typu zawęża listę np. do dostawców.

## Notatki: wpisz i zmień od razu na karcie
![Notatki na karcie kontrahenta](../zrzuty/kontrahent-notatki.png)

1. **Stała notatka** (na górze sekcji Notatki): kliknij w pole i pisz, np. warunki współpracy albo kto decyduje.
   Zapisuje się sama, gdy klikniesz gdzie indziej (albo przyciskiem **Zapisz**). To ta sama notatka, co pole
   „Notatki” w danych kontrahenta.
2. **Nowa notatka**: wpisz treść i kliknij **Dodaj notatkę** (albo Ctrl+Enter / Cmd+Enter). Dostaje datę i autora
   i trafia na oś czasu.
3. **Zmiana notatki**: kliknij **Edytuj** albo wprost w treść notatki. Treść zamienia się w pole do pisania,
   **Zapisz** (Ctrl+Enter) zapisuje, **Anuluj** (Esc) odrzuca zmiany. Data i autor zostają, a zmiana trafia do
   historii zmian. Pustej notatki nie da się zapisać: żeby ją skasować, użyj **Usuń**.

## Oś czasu
Pierwsza sekcja karty. Jedna lista, od najnowszych: notatki, maile, SMS-y, rozmowy, faktury, WZ, oferty,
zamówienia, zadania, koszty i zmiany z dziennika. Kliknięcie wpisu otwiera dokument.

## Maile z karty
- **Napisz e-mail** (na górze albo w sekcji Maile) otwiera formularz na karcie: skrzynka, adresat (podpowiedzi z
  adresów kontrahenta i jego osób), temat, treść, załączniki. Po wysłaniu wracasz na kartę. **Pełny edytor /
  szablony** otwiera zwykłe okno poczty.
- Lista ostatnich 25 maili. Kliknięcie rozwija treść, pokazuje załączniki do pobrania i przycisk **Odpowiedz**.
  Wszystkie wiadomości są pod **Cała historia**.
- Maile pojawiają się, gdy firma ma podłączoną skrzynkę (Ustawienia → Poczta). Program łączy je z kontrahentem po
  adresach e-mail kontrahenta i jego osób kontaktowych, a także po domenie firmy (np. każdy adres @zremb.pl).
  Darmowe poczty (gmail.com, wp.pl, onet.pl i podobne) nie łączą się po domenie, tylko po pełnym adresie.
- Zakładka Maile na karcie kontrahenta pokazuje maile z całą firmą. Maile z jedną osobą są na stronie tej
  osoby (Osoby → kliknij osobę): sekcja **Maile z tą osobą** pod jej danymi.

## Osoba kontaktowa
- Kliknięcie osoby (lista Osoby kontaktowe albo sekcja Osoby na karcie) otwiera jej dane do edycji.
- Nazwa firmy przy polu **Firma** jest linkiem do karty kontrahenta.
- Pod danymi: **Maile z tą osobą**, tylko wiadomości z jej adresu i do niego, z podglądem, załącznikami
  i przyciskiem **Odpowiedz**.

## SMS
Sekcja **SMS**: numer (podpowiedzi z telefonów kontrahenta i osób), treść do 640 znaków, **Wyślij SMS**. Każdy SMS
trafia do historii kontrahenta i na oś czasu. Dopóki bramka SMS (np. SMSAPI) nie jest podłączona, SMS ma status
„czeka na bramkę SMS” i nie wychodzi do odbiorcy. Po podłączeniu bramki oczekujące SMS-y zostaną wysłane.

## Umowa PDF z karty kontrahenta
W zakładce **Umowy** kliknij **+ Umowa PDF** (albo rozwiń „Dodaj podpisaną umowę (PDF)”). Wybierz plik (PDF, JPG, PNG,
do 25 MB), wpisz numer, datę zawarcia i okres (od, do; puste „do” = bezterminowo) i kliknij **Dodaj umowę**.
Program tworzy umowę w module Umowy, bez faktur cyklicznych (włączysz je później w umowie, jeśli trzeba), i podpina
plik. Na liście umów przy kontrahencie jest przycisk **PDF**, który otwiera podgląd.

Gdy kontrahent ma już umowę, w polu **Do umowy** wybierz ją i rodzaj dokumentu (aneks, wypowiedzenie, protokół):
plik dołączy się do tej umowy zamiast tworzyć nową.

Umowa z datą końca dostaje plakietkę „kończy się za N dni” (30 dni przed końcem) albo „wygasła”. Jeśli masz
włączone powiadomienia, przychodzi też przypomnienie 30 i 7 dni przed końcem umowy.

Przyjmowane są tylko prawdziwe pliki PDF i zdjęcia (program sprawdza zawartość, nie tylko nazwę). Pliki są
w bazie danych firmy, więc wchodzą do kopii zapasowej i widzi je tylko ta firma.

## Pliki
Sekcja **Pliki**: dodajesz skany, zdjęcia i dokumenty (kilka naraz, do 25 MB każdy, z opcjonalnym opisem). W tej samej
liście widać też skany umów tego kontrahenta i załączniki z jego maili. PDF i zdjęcia otwierają się w przeglądarce,
resztę pobierasz. Pliki są w bazie, więc wchodzą do kopii zapasowej.

## Dokumenty na karcie kontrahenta (Oferty, Zamówienia, WZ/PZ, Umowy, Faktury)
Zakładki z dokumentami pokazują te same wiersze co główne listy: nagłówki kolumn, **tytuł** (można go wpisać
lub poprawić od razu w wierszu) i **status** do zmiany z listy rozwijanej. Po zmianie zostajesz na karcie,
w tej samej zakładce. Kolumny Klient nie ma, bo to zawsze ten kontrahent. Pozostałe tabelki karty (oś czasu,
SMS, rozmowy, sprzęt, koszty, osoby, pliki, historia) też mają nagłówki kolumn.
Oferta po terminie ważności i zamówienie po terminie mają datę w kolorze (bez napisu „minęła”), opis w dymku.
