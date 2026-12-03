# Lista faktur sprzedaży
Aktualizacja: 2026-12-03 (znacznik K przy fakturze z korektą)

Menu **Sprzedaż → Faktury**. W jednym wierszu nad listą: wyszukiwarka (działa w trakcie pisania), daty
wystawienia **od – do** (kliknij pole: otworzy się kalendarz, wybierz dzień; na komputerze datę można też wpisać, np. 1.11.2026 i Enter; **Wyczyść** usuwa datę), szybki wybór **okres…** (ten miesiąc, poprzedni miesiąc, kwartał, rok, cały okres), rodzaj
faktury i filtr KSeF, a po prawej **+ Faktura** (VAT) i **+ inna…** (proforma, zaliczkowa).

## Zakładki: Wszystkie, Niezapłacone, Po terminie, Zapłacone
Pod filtrami są zakładki z liczbą faktur. Niezapłacone, Po terminie i Zapłacone liczą wystawione faktury VAT,
zaliczkowe i końcowe (tak samo jak lista Należności); szkice, proformy i korekty są tylko w zakładce
Wszystkie. Zakładki łączą się z pozostałymi filtrami, np. niezapłacone za październik dla jednego nabywcy.

## Zestawienie do druku, PDF i Excel
Przyciski **Zestawienie: drukuj**, **PDF** i **Excel** po prawej od zakładek robią zestawienie dokładnie z tego, co
widać na liście (te same filtry i kolejność, wszystkie faktury, także ponad 200): numer, rodzaj, daty, nabywca, NIP,
netto, VAT, brutto, zapłacono, do zapłaty i dni po terminie, z sumą na dole. Przykład: zakładka **Niezapłacone**,
okres **Poprzedni miesiąc**, potem **Zestawienie: drukuj**. Szkice i proformy są na zestawieniu szare i nie wchodzą do sum. Plik **PDF** powstaje dla najwyżej 500 faktur;
przy większej liczbie zawęź okres albo użyj **Drukuj** (w oknie drukowania można zapisać PDF) lub **Excel**.

## Szerokość listy
Lista zawsze wypełnia szerokość okna. Kolumnę można poszerzyć, przeciągając prawą krawędź nagłówka: program zapamięta
proporcje kolumn, a nie stałe piksele, więc po zmianie okna tabela nadal się dopasowuje. Dwuklik na krawędzi nagłówka
przywraca układ domyślny.

## Znacznik K: faktura ma korektę
Przy numerze faktury, do której wystawiono korektę, stoi czerwona litera **K**. Najedź na nią (na telefonie przytrzymaj),
a zobaczysz numer korekty; kliknij, a otworzy się korekta (gdy jest kilka, najnowsza, a podpowiedź wymienia wszystkie).
Gdy korekta jest dopiero **szkicem** (niewystawiona), K jest tylko obrysowane na czerwono. Dzięki temu łatwo sprawdzić,
czy faktura była już korygowana, zanim zrobisz kolejną korektę. Ten sam znacznik jest na zakładce **Faktury** w karcie
kontrahenta i w karcie auta. Numer faktury, PDF i dane w KSeF się nie zmieniają.

## Kolumna KSeF
Jedna ikona przy każdej fakturze:
- **zielony ptaszek**: faktura przyjęta w KSeF (numer KSeF w podpowiedzi po najechaniu),
- **puste pole do zaznaczenia**: faktura jeszcze niewysłana do KSeF. Zaznacz i kliknij **Wyślij zaznaczone do KSeF**,
- **…**: wysłana, KSeF jeszcze przetwarza,
- **–**: faktura wystawiona poza Sygnavo (np. w Firmao).

Samo zaznaczenie niczego nie wysyła. Faktura idzie do KSeF dopiero po kliknięciu przycisku i to od razu (zwykle po
kilku sekundach jest ptaszek). Bez klikania faktura idzie do KSeF tylko w chwili wystawienia, gdy kontrahent ma
włączoną automatyczną wysyłkę do KSeF (także faktury cykliczne). Nie ma wysyłki opóźnionej ani nocnej.

## Usuwanie faktury
Na końcu każdego wiersza jest ikona kosza, a na podglądzie faktury przycisk **Usuń**.
- Fakturę, której **nie ma w KSeF**, usuwasz po jednym potwierdzeniu. Potwierdzenie ostrzega, gdy w numeracji zostanie
  dziura (usuwasz numer ze środka), gdy faktura poszła już mailem do klienta, gdy ma wpłaty (usuwają się razem z nią)
  albo powiązany przelew lub WZ (zostają, tylko odłączone od faktury).
- Gdy usuwasz **ostatni numer** w serii, numer wraca do puli: następna faktura dostanie ten sam numer.
- Fakturę, która **jest w KSeF** (albo mogła tam trafić: wysyłka w trakcie, błąd wysyłki, faktura z Firmao), można
  tylko skorygować, bo z KSeF nie da się jej usunąć. Kosz proponuje wtedy **korektę do zera**: program tworzy szkic
  korekty ze wszystkimi pozycjami na ilość 0 i przyczyną „faktura wystawiona omyłkowo”. Sprawdzasz go i klikasz Wystaw.
- Najpierw trzeba usunąć dokument zależny: korektę do faktury albo fakturę końcową, która rozlicza zaliczkę.
- Każde usunięcie jest w **dzienniku zmian** z pełnym opisem: numer, data, nabywca, NIP, kwoty i pozycje.
