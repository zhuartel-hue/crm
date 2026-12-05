# Magazyn: WZ i PZ
Aktualizacja: 2026-12-03

WZ to wydanie towaru albo usługi klientowi, PZ to przyjęcie od dostawcy (menu **Zakupy i magazyn → Magazyn WZ / PZ**).
Wystawienie WZ zmniejsza stan produktów, PZ go zwiększa. Usługi (np. dojazd, roboczogodziny) stanu nie zmieniają.

## Lista dokumentów
- Filtr obok tytułu: **WZ i PZ**, **tylko WZ**, **tylko PZ** albo **WZ bez faktury** (wystawione WZ, do których nie
  ma jeszcze faktury). Szukanie po numerze, odbiorcy albo opisie działa w trakcie pisania.
- Kolumna **Opis** to krótki opis dokumentu dla Ciebie, np. „2026.10.26 Szafy RACK” (tak jak tytuł oferty). Wpisujesz
  go od razu w wierszu listy (zapis po wyjściu z pola), także przy wystawionej WZ, albo w polu **Opis** w formularzu
  nowej WZ / PZ. Opis nie drukuje się na PDF i odbiorca go nie widzi. Ta sama kolumna jest w sekcji **WZ i PZ** na
  karcie kontrahenta. Dokumenty przeniesione z Firmao mają tu nazwę WZ z Firmao.
- Kolumna **Zapłata** pokazuje stan faktury do tej WZ:
  - **zapłacono**: faktura jest w całości opłacona,
  - **częściowo**: część wpłacona (kwota do zapłaty w podpowiedzi),
  - **nie zapłacono**: faktura wystawiona, brak wpłaty,
  - **szkic faktury**: faktura jest jeszcze szkicem,
  - **bez faktury**: do WZ nie ma faktury.
  Zapłatę zaznacza się na fakturze (ręcznie albo automatycznie z banku), WZ bierze ją z faktury.
- Ostatnia kolumna **Zapłacone** to ptaszek przy każdej wystawionej WZ. Zaznacza się sam, gdy faktura do tej WZ
  zostanie wystawiona (szkic faktury go nie zaznacza). Możesz go też zaznaczyć albo odznaczyć sam jednym kliknięciem,
  np. przy starych WZ rozliczonych poza Sygnavo. Wiersz zostaje na miejscu, a na dole pojawia się pasek z przyciskiem
  **Cofnij** (6 sekund). Ptaszek to tylko informacja dla Ciebie: nie tworzy faktury ani wpłaty, nie zmienia magazynu
  ani zapłaty faktury, a WZ z ręcznym ptaszkiem nadal można zafakturować. Podpowiedź po najechaniu na ptaszek mówi,
  skąd się wziął (z faktury albo ręcznie). Ta sama kolumna jest na karcie kontrahenta.
- Kolejność: najnowsze na górze, a dokumenty z tego samego dnia według numeru (kolejność wystawienia), tak samo na
  liście **Magazyn** i na karcie kontrahenta. Kliknięcie w nagłówek kolumny sortuje jak dotąd.

## Pasek na górze dokumentu
Na podglądzie, nowej WZ / PZ i edycji jest pasek z niebieskim **← Wróć**, ścieżką, przyciskami kontrahenta i
zakładkami jego karty. Szczegóły: [Jak wrócić z dokumentu](../faq/jak-wrocic-z-dokumentu.md).

## Zmiana wystawionej WZ albo PZ
Na wystawionej WZ / PZ jest przycisk **Edytuj**. Zmienisz odbiorcę (dostawcę), adres, datę, opis, uwagi, pozycje,
ilości i ceny, potem **Zapisz zmiany**.
- Numer dokumentu zostaje. Datę można zmienić tylko w tym samym miesiącu (roku przy numeracji rocznej), z którego jest
  numer, żeby numer pasował do daty.
- Stan magazynu zmienia się tylko o różnicę: np. WZ na 10 szt. zmieniona na 12 szt. zdejmuje jeszcze 2 szt. Na karcie
  produktu ruch ma dopisek „zmiana dokumentu”.
- Podpis odbiorcy zostaje po każdej zmianie.
- Gdy do WZ jest już faktura, formularz to pokazuje. Faktura nie zmienia się sama: przy wystawionej fakturze
  ewentualną różnicę robi się korektą faktury, szkic faktury poprawiasz ręcznie.
- Każda zmiana zapisuje się w dzienniku zmian.

## Wydruk WZ z cenami albo bez cen
Na WZ są dwa przyciski: **PDF** (z cenami, VAT i wartościami) oraz **PDF bez cen** (sam towar, ilości i jednostki,
np. dla kierowcy albo odbiorcy, który nie powinien widzieć cen). Przycisk **PDF bez cen** pojawia się, gdy WZ ma ceny.

## Wysyłka WZ mailem
Na wystawionej WZ przycisk **Wyślij mailem** (widoczny, gdy firma ma skrzynkę pocztową) otwiera nową wiadomość:
- **Do**: adres kontrahenta z WZ; kliknięcie w pole pokazuje osoby kontrahenta,
- **Od**: domyślna skrzynka firmy, szablon **Wysyłka WZ** (zmienisz go w Szablonach),
- załącznik **PDF WZ** z wyborem **z cenami** albo **bez cen** (gdy WZ nie ma cen, jest jedna wersja).
Nic nie wychodzi samo: mail idzie dopiero po kliknięciu **Wyślij** (albo **Zaplanuj**). Po wysyłce wracasz na WZ,
a w historii zmian WZ zostaje wpis. Szkic WZ i PZ (przyjęcie od dostawcy) nie mają tego przycisku.

## Faktura z jednej WZ
Na WZ wybierz, co ma być na fakturze (**wszystkie pozycje z WZ** albo **jedna pozycja zbiorcza**), i kliknij
**Wystaw fakturę z WZ**. Powstaje szkic faktury VAT.

## Jedna faktura z kilku WZ
1. Zaznacz pola przy wystawionych WZ jednego odbiorcy: na liście **Magazyn WZ / PZ** (najwygodniej z filtrem
   **WZ bez faktury**) albo na karcie kontrahenta w sekcji **WZ i PZ**.
2. Wybierz, co ma być na fakturze:
   - **wszystkie pozycje z WZ**: każda pozycja WZ to osobny wiersz faktury, w kolejności dat WZ,
   - **jedna pozycja zbiorcza**: np. 3 WZ z 50 pozycjami dają na fakturze jeden wiersz (ilość 1, j.m. kpl.) o wartości
     wszystkich pozycji. Nazwę wiersza wpisujesz sam (domyślnie „Sprzedaż towarów wg dokumentów WZ”). Gdy w WZ są
     różne stawki VAT, powstaje jeden wiersz na każdą stawkę, bo stawek na jednej pozycji łączyć nie wolno.
3. Kliknij **Faktura z zaznaczonych WZ**.
4. Sprawdź szkic i wystaw fakturę. Do wysyłki klientowi i do KSeF faktura idzie dopiero po Twoim wystawieniu.

## Adnotacja i historia dokumentów
- Na fakturze, w **Informacjach widocznych na dokumencie**, jest adnotacja „Wystawiono na podstawie dokumentów WZ:”
  z numerami WZ. Widać ją na PDF, w mailu z fakturą i w KSeF. Na szkicu możesz ją zmienić.
- Na fakturze w Sygnavo jest ramka **Na podstawie WZ** z linkami do każdej WZ.
- Na WZ jest **Zafakturowano:** z linkiem do faktury (przy szkicu faktury dodatkowo znaczek „szkic faktury”), a na
  PDF WZ „Do faktury: numer”. Na liście WZ kolumna **Faktura** pokazuje numer faktury.

Zasady:
- WZ muszą mieć tego samego odbiorcę (tego samego kontrahenta z bazy albo tę samą nazwę) i być z tej samej firmy.
- Wszystkie WZ muszą mieć ceny netto albo wszystkie brutto.
- WZ, która ma już fakturę, nie ma pola do zaznaczenia.
- Na fakturze jest sama nazwa pozycji. Kod produktu zostaje wewnątrz Sygnavo.
- Po utworzeniu szkicu każda WZ pokazuje link do faktury. Gdy usuniesz szkic faktury, WZ znów są „bez faktury”.

![Faktura z kilku WZ](../zrzuty/wz-faktura.png)
