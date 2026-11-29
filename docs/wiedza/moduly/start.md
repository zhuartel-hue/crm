# Start (pulpit)
Aktualizacja: 2026-11-29

## Do czego służy
Pierwsza strona po zalogowaniu. Na górze widać, ile firma dziś sprzedała i co czeka na decyzję.
Niżej są kafelki (zadania, ostatnie faktury, maile, WZ i inne), które każdy ustawia po swojemu przyciskiem **Dostosuj**.
Wszystko dotyczy firmy wybranej w przełączniku na górze menu.

![Start: sprzedaż dnia i sprawy do załatwienia](../zrzuty/start-pulpit.png)

## Sprzedaż dnia (duża liczba i wykres)
- Przełącznik **Dziś / 7 dni / 30 dni** w prawym górnym rogu zmienia okres.
- Duża liczba to suma brutto wystawionych faktur w okresie (bez proform i szkiców), wg daty wystawienia.
- Obok jest porównanie: **Dziś** z tym samym dniem tygodnia tydzień temu, **7 dni** i **30 dni** z poprzednim
  takim samym okresem. Zielony znaczek to wzrost, czerwony spadek.
- Pod liczbą: liczba faktur, średnia faktura, ile jest nieopłacone i najlepszy dzień.
- Wykres: każda kolumna kropek to jeden dzień. Czarne kropki to sprzedaż, puste kółka to sprzedaż w ten sam dzień
  tydzień wcześniej (widać je, gdy było wtedy więcej). Najedź na kolumnę, żeby zobaczyć kwoty.
- **Raport sprzedaży →** otwiera pełny raport dla księgowej.

## Alert z przyciskiem
Pasek pod wykresem pokazuje jedną najważniejszą sprawę, w tej kolejności:
1. Faktury po terminie: **Przypomnij klientom** otwiera listę należności po terminie, skąd wysyłasz przypomnienia.
2. Zgoda banku, która się kończy: **Odnów zgodę**.
3. Faktury do wysłania do KSeF.
4. Koszty do weryfikacji: **Weryfikuj po kolei**.
Gdy nic z tego nie ma, pasek pisze „Wszystko w porządku”.

## Czeka na Ciebie
Lista spraw, które potrzebują Twojej decyzji (po 3 najstarsze z każdego rodzaju, liczba przy tytule to wszystkie):
- **Koszt** (faktura kosztowa do weryfikacji): **Zatwierdź** przenosi ją do Zweryfikowanych, **Odrzuć** do Odrzuconych.
  Obie decyzje można cofnąć na karcie kosztu.
- **Zamówienie** (nowe zamówienie od klienta): **Potwierdź** zmienia status na „potwierdzone”.
- **Po terminie** (nieopłacona faktura): **Przypomnij** otwiera gotowy szkic maila z przypomnieniem.
  Nic nie wysyła się samo, mail wysyłasz dopiero po sprawdzeniu.
- **Otwórz** przy każdej sprawie przechodzi do jej karty.
- Skróty na komputerze: **Enter** wykonuje pierwszą akcję pierwszej sprawy, **Esc** odrzuca pierwszy koszt.
- Linki nad listą (Koszty, Zamówienia, Po terminie) prowadzą do pełnych list.

## Kafelki niżej
**Dostosuj** pozwala przestawiać, powiększać, chować i dodawać kafelki. Układ jest zapisany osobno dla każdej
osoby i każdej firmy. **Przywróć domyślny** wraca do ustawień startowych.
