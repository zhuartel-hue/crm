# Ustawienia firmy: dane, numeracja, logo, wzór faktury
Aktualizacja: 2026-12-01

## Do czego służy
Dane, które drukują się na fakturach, numeracja dokumentów i wygląd faktury. Każda firma ma własne ustawienia:
najpierw wybierz firmę przełącznikiem u góry menu. Menu **System → Ustawienia**.

## Dane na fakturze
1. Wpisz **Nazwa krótka** (widać ją w przełączniku firm), **Pełna nazwa**, **NIP** i adres. Konto bankowe jest w osobnej sekcji **Konta bankowe** (niżej).
2. **Miejsce wystawienia** jest opcjonalne; puste = miasto firmy.
3. Kliknij **Zapisz** pod sekcją **Numeracja**.
![Dane firmy](../zrzuty/ustawienia-dane-firmy.png)

## Konta bankowe (kilka kont, jedno domyślne)
1. Sekcja **Konta bankowe**: wpisz **opis** (np. PLN, EUR), **Bank** i **Numer konta**, kliknij **Dodaj konto**.
2. Jedno konto jest **domyślne**: podpowiada się na nowych fakturach, proformach, ofertach i umowach cyklicznych.
   Inne konto ustawisz przyciskiem **Ustaw domyślne**.
3. Gdy kont jest kilka, na fakturze, proformie, ofercie i umowie cyklicznej pojawia się pole **Konto do przelewu**
   (wpisz fragment nazwy, banku albo numeru i wybierz z listy).
4. Wybrane konto drukuje się na PDF, trafia do kodu QR do przelewu, na stronę **Zapłać**, do przypomnienia o płatności i do KSeF.
5. Wystawiona faktura zachowuje konto z dnia wystawienia: zmiana konta domyślnego albo usunięcie konta jej nie zmienia.
6. Umowa cykliczna bez wybranego konta wystawia faktury na konto domyślne z dnia faktury. Po usunięciu konta wybranego w umowie
   umowa przechodzi na konto domyślne.
7. Wpłaty z banku rozpoznają firmę po każdym z jej kont.

## Numeracja
- Wzór numeru dla każdego rodzaju dokumentu: faktura VAT, faktura VAT marża (domyślnie `FM/{nr}/{MM}/{RRRR}`), korygująca, zaliczkowa, proforma, WZ, PZ, oferta.
- `{nr}` to kolejny numer, `{MM}` miesiąc, `{RRRR}` rok. Przykład: `FV/{nr}/{MM}/{RRRR}` daje `FV/1/11/2026`.
- **Numeracja od 1**: co miesiąc albo co rok.
- **Domyślny termin płatności (dni)** podpowiada się na nowych fakturach.

## Logo i wzór faktury
1. Sekcja **Wygląd faktury**: przy **Logo (PNG albo JPG)** wybierz plik z logo.
2. Wybierz **Wzór**: Klasyczny, Nowoczesny (niebieski) albo Elegancki. **podgląd PDF** pokazuje przykład.
3. Kliknij **Zapisz wygląd**. Logo pojawi się na fakturach w PDF.
4. Żeby usunąć logo: zaznacz **usuń logo** i **Zapisz wygląd**.
![Logo i wzór](../zrzuty/ustawienia-logo.png)

## Inne ustawienia (przyciski na górze strony)
**Skrzynki pocztowe**, **Wzory ofert**, **Statusy ofert**, **Statusy umów**, **Statusy zamówień**.

## Co zrobić, gdy coś nie działa
- Logo się nie wgrywa: użyj pliku PNG albo JPG (nie PDF, nie SVG).
- Zła firma na fakturze: sprawdź, która firma jest wybrana w przełączniku u góry menu.

## Marki (kilka logo w jednej firmie)
Gdy firma sprzedaje pod kilkoma markami, w **Ustawienia → Marki** dodaj każdą markę z nazwą i logo.
- Przy tworzeniu faktury i oferty wybierz markę w polu **Marka** (obok terminu płatności, daty i konta); PDF i mail pokażą jej logo. Puste pole = logo firmy.
- Po zapisaniu markę zmienisz też obok przycisku **PDF**.
- Na **WZ** pole **Marka** jest w formularzu i obok przycisku **PDF**. Bez marki WZ jest bez logo, jak dotąd. WZ z faktury i z oferty dostaje ich markę, a faktura z kilku WZ dostaje markę, gdy wszystkie WZ mają tę samą. PZ (przyjęcie od dostawcy) nie ma marki.
- W **zamówieniu** pole **Marka** jest w formularzu i obok przycisku **PDF**; bez marki logo firmy, jak dotąd. Faktura, WZ, mail i kopia z zamówienia dostają jego markę; zamówienie z oferty dostaje markę oferty.
- Korekta, faktura z proformy, faktura z oferty i kopia oferty dostają markę dokumentu, z którego powstały.
- W umowie cyklicznej pole **Marka** ustawia logo na wystawianych fakturach i w wysyłanych mailach.
- Przy skrzynce pocztowej pole **Marka** ustawia domyślne logo w mailach z tej skrzynki.
- Usunięcie marki przywraca na jej dokumentach logo firmy.
- Przy każdym polu **Marka** widać małe logo, które naprawdę pójdzie na PDF i do maila. Gdy logo firmy jest takie samo jak logo marki, pusty wybór nazywa się np. „logo firmy (IPKAM)”.

## Logo firmy w programie
Po zalogowaniu w lewym górnym rogu menu (na telefonie na górnym pasku) jest logo Twojej firmy z sekcji **Wygląd faktury**,
a bez logo nazwa firmy. Logo Sygnavo jest tylko na stronie logowania i na ikonie aplikacji.

