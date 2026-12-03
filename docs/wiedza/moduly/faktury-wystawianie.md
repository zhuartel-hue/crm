# Wystawianie faktury
Aktualizacja: 2026-12-03

## Do czego służy
Faktura VAT, faktura VAT marża, proforma i zaliczkowa. Korektę i fakturę końcową robisz z istniejącej faktury.

Wystawioną **proformę** można zmienić przyciskiem **Edytuj** (numer zostaje, data w tym samym miesiącu), bo proforma
nie jest fakturą VAT i nie idzie do KSeF. Wystawionej faktury VAT, zaliczkowej i końcowej nie zmienia się:
różnicę robi się fakturą korygującą.

## Jak wystawić fakturę (krok po kroku)
1. Menu **Sprzedaż → Faktury**, kliknij **+ Faktura**. Proformę albo zaliczkową wybierzesz obok, w **+ inna…**.
   ![Nowa faktura](../zrzuty/faktura-nowa.png)
2. Sprawdź daty, **Płatność** i **Termin płatności**.
3. **Nabywca**: zacznij pisać nazwę w **Kontrahent z bazy (szukaj)** albo wpisz **NIP** i kliknij **Pobierz po NIP**:
   nazwa i adres uzupełnią się z GUS i białej listy VAT (zob. [Dane firmy po NIP](gus-biala-lista.md)). Dla osoby prywatnej zostaw NIP pusty.
   Już przy wpisywaniu NIP-u (od 3 cyfr, myślniki i spacje nie mają znaczenia) rozwija się lista kontrahentów z bazy,
   tak jak przy nazwie. Wybór uzupełnia nazwę, adres i e-maile. GUS jest pytany tylko o NIP, którego nie ma w bazie.
   Zaznaczone **zapisz jako nowego kontrahenta** doda nabywcę do bazy.
   Adres wpisujesz w trzech polach: **ulica i numer**, **kod pocztowy** (myślnik dopisuje się sam, np. 89600 → 89-600)
   i **miejscowość**. Na fakturze i w KSeF adres drukuje się jak zwykle w dwóch liniach.
   Obok są **E-mail** i **Telefon** nabywcy. Zapisują się na karcie kontrahenta, więc zmiana na fakturze poprawia też kartę.
   Gdy stary dokument miał adres w jednym polu bez kodu pocztowego, program rozdziela go sam i pokazuje pod polami
   **Sprawdź adres** z dawnym zapisem.
4. **Pozycje** (każda w jednej linii): wpisz nazwę (podpowiadają się produkty), ilość, jednostkę, cenę netto albo brutto
   (druga przelicza się sama) i VAT. Pod ostatnią pozycją
   zawsze jest pusty wiersz na następną (Enter przechodzi dalej, pusty wiersz się nie zapisuje). **ceny brutto** przełącza wpisywanie cen netto/brutto.
5. Pod pozycjami są dwa pola informacji (jak w Firmao):
   - **Informacje (widoczne na dokumencie)**: drukują się na fakturze (PDF, także w mailu do klienta) i idą do KSeF
     w stopce faktury. Tu wpisujesz np. oświadczenie o czynnym podatniku VAT albo „Mechanizm podzielonej płatności”.
   - **Informacje (niewidoczne na dokumencie)**: tylko dla Ciebie w programie. Nie ma ich na PDF, w mailu ani w KSeF.
   Na podglądzie faktury oba pola są do kliknięcia i dopisania (przycisk **Zapisz informacje**).
   Niewidoczne zmienisz zawsze. Widoczne zmienisz w szkicu, proformie i wystawionej fakturze, dopóki nie poszła do KSeF.
   Po wysłaniu do KSeF treść faktury jest już ustalona przepisami: widocznych informacji nie da się zmienić,
   zmianę robi się korektą.
6. Kliknij **Wystaw fakturę**: faktura dostaje numer. **Zapisz szkic** zapisuje bez numeru, do dokończenia później.
   ![Formularz faktury](../zrzuty/faktura-formularz.png)

## Faktura VAT marża (komis, towary używane)
Dla sprzedaży w procedurze marży (art. 120 ustawy o VAT: towary używane, dzieła sztuki, przedmioty kolekcjonerskie
i antyki; art. 119: biura podróży).
1. **Sprzedaż → Faktury → + inna… → VAT marża**, albo na karcie auta **Wystaw VAT marża** (na liście aut **Marża**).
   Na każdej fakturze VAT i proformie możesz też wybrać **Procedura** na górze formularza.
2. W pozycji wpisz **cenę brutto** dla nabywcy i **cenę nabycia (łącznie)**. Przy aucie z placu cena nabycia
   wpisuje się sama z karty auta (pole **Auto z placu** w sekcji Pozycje widać tylko w firmie, która ma auta).
   **VAT od marży** to stawka towaru (zwykle 23%).
3. Program liczy: marża = cena brutto − cena nabycia, VAT od marży = marża × 23/123. Gdy marża jest ujemna,
   VAT wynosi 0 (nie zmniejsza VAT z innych pozycji).
4. Na PDF dla klienta jest tylko cena i kwota do zapłaty oraz adnotacja, np. **„procedura marży – towary używane”**.
   Marża, VAT od marży i cena nabycia są tylko na podglądzie w programie (do Twojej ewidencji).
- Numeracja: osobna seria, domyślnie **FM/{nr}/{MM}/{RRRR}**, zmienisz w [Ustawieniach firmy](ustawienia-firmy.md).
- Korekta faktury marży zostaje w procedurze marży (cena nabycia przechodzi z faktury).
- KSeF: faktura idzie jako zwykła faktura VAT z oznaczeniem procedury marży (P_PMarzy) i kwotą sprzedaży
  w polu P_13_11, bez stawki i kwoty VAT w wierszach.
- Raport sprzedaży pokazuje marżę osobno („marża 23%”): netto = podstawa opodatkowania (marża bez VAT),
  VAT = podatek od marży, brutto = kwota od nabywcy.
- Faktury marży nie da się ustawić jako cyklicznej.

## Odbiorca inny niż nabywca (gmina, powiat, szkoła)
Przykład: nabywcą (płaci, jego NIP) jest POWIAT CHOJNICKI, a towar lub usługę dostaje szkoła.
1. W sekcji **Nabywca** wybierz powiat.
2. Zaznacz **Odbiorca inny niż nabywca** i wybierz szkołę z bazy (wpisz fragment nazwy, nazwy skróconej albo NIP)
   albo wpisz jej dane ręcznie.
3. Wybierz **rolę odbiorcy w KSeF**:
   - **JST – odbiorca**: jednostka gminy, powiatu lub województwa (szkoła, MOPS, ośrodek kultury),
   - **Członek grupy VAT – odbiorca**: gdy nabywca jest grupą VAT,
   - **Odbiorca**: oddział lub jednostka wewnętrzna nabywcy.
4. Wystaw fakturę.

Na fakturze i PDF odbiorca jest pod nabywcą. W KSeF nabywca dostaje znacznik JST (albo GV), a odbiorca idzie
w części „Podmiot3” z wybraną rolą, więc szkoła też widzi fakturę w swoim KSeF. Jednostka samorządu i członek grupy
VAT muszą mieć NIP, inaczej program nie wystawi faktury (ani nie zapisze umowy cyklicznej) i powie dlaczego; szkic zapiszesz bez NIP. Podstawa: broszura Ministerstwa Finansów
o strukturze FA(3), lipiec 2025, s. 17-18 i 27-28.

Odbiorca przechodzi na korektę, fakturę końcową, kopię („Kopiuj jako nową”) i do umowy cyklicznej (ta sama sekcja
jest w formularzu umowy).

## Co dalej z wystawioną fakturą
Na podglądzie faktury: **PDF**, **Wyślij e-mailem**, **Wyślij do KSeF**, **Oznacz jako zapłaconą**,
**Przypomnij o płatności**, **Wystaw korektę**, **Kopiuj jako nową**, **Powtarzaj cyklicznie**, **Wystaw WZ**.
Z proformy: **Wystaw fakturę VAT**. Z zaliczkowej: **Wystaw fakturę końcową**.

## Najczęstsze pytania
- Jak poprawić wystawioną fakturę? **Wystaw korektę**. Szkic (bez numeru) zmienisz przyciskiem **Edytuj**.
- Jedna faktura do kilku WZ: [Magazyn: WZ i PZ](magazyn-wz.md).
- Faktura co miesiąc dla tego samego klienta: **Powtarzaj cyklicznie** albo [Umowy](umowy.md).

## Co zrobić, gdy coś nie działa
- Na fakturze są złe dane sprzedawcy albo brak logo: [Ustawienia firmy](ustawienia-firmy.md).
- Wysyłka e-mailem nie działa: podłącz skrzynkę, [Skrzynki pocztowe](poczta-skrzynki.md).
