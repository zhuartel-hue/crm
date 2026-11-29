# Wystawianie faktury
Aktualizacja: 2026-11-27

## Do czego służy
Faktura VAT, proforma i zaliczkowa. Korektę i fakturę końcową robisz z istniejącej faktury.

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
4. **Pozycje**: wpisz nazwę (podpowiadają się produkty), ilość, jednostkę, cenę i VAT. Kolejna pozycja:
   **+ Pozycja**. **ceny brutto** przełącza wpisywanie cen netto/brutto.
5. Kliknij **Wystaw fakturę**: faktura dostaje numer. **Zapisz szkic** zapisuje bez numeru, do dokończenia później.
   ![Formularz faktury](../zrzuty/faktura-formularz.png)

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
