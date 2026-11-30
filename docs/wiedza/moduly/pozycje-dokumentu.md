# Pozycje dokumentu: dodawanie, usuwanie i zmiany od razu na podglądzie
Moduł: oferty, zamówienia, magazyn WZ/PZ, faktury, umowy cykliczne · Aktualizacja: 2026-11-30

Pusty wiersz na następną pozycję działa tak samo w ofertach, zamówieniach, WZ/PZ, fakturach i umowach cyklicznych.

Pozycje faktury, oferty, zamówienia i szkicu WZ są w jednej niskiej linii: Lp., nazwa, ilość, jednostka,
**cena netto**, **cena brutto**, VAT, wartość brutto i **×** do usunięcia (wartość netto i kwotę VAT włączysz
przyciskiem **⋮**). Wygląda to tak samo na podglądzie dokumentu i w formularzu **Edytuj**. Na telefonie nazwa jest
w pierwszej linii, a ilość, ceny i VAT pod nią.

## Cena netto i cena brutto
Możesz wpisać cenę netto albo brutto, druga przelicza się sama według stawki VAT (dokładnie do grosza).
Zmiana stawki VAT też przelicza drugą cenę. Która cena jest podstawą do sumy, decyduje pole **ceny brutto**:
- odznaczone: liczy się od ceny netto (np. 33,33 zł netto × 3 szt. = 99,99 zł netto, VAT 23,00 zł),
- zaznaczone: liczy się od ceny brutto (41,00 zł brutto × 3 szt. = 123,00 zł brutto).
Gdy wpiszesz cenę w tej drugiej kolumnie, program ustawia z niej cenę podstawową, zaokrągloną do grosza.
Suma na ekranie jest taka sama jak na fakturze, w PDF i w KSeF. W fakturze VAT marża jest cena brutto
i cena nabycia zamiast ceny netto.

![Pozycje na podglądzie oferty](img/pozycje-na-podgladzie.png)

## Zmiana pozycji bez wchodzenia w „Edytuj”
1. Otwórz dokument (np. ofertę z listy Oferty).
2. Kliknij w nazwę, ilość albo cenę i popraw. Wartości i suma przeliczają się od razu.
3. Pod ostatnią pozycją zawsze czeka **pusty wiersz** na następny produkt, jak w arkuszu: nie trzeba niczego klikać.
   Wpisz fragment nazwy, kod albo EAN produktu i wybierz go z listy: cena, jednostka i VAT uzupełnią się same.
   Gdy wpiszesz nazwę, pod spodem od razu pojawia się kolejny pusty wiersz. Pusty wiersz nie zapisuje się na dokumencie.
   Działa też czytnik kodów kreskowych.
   **Enter** przechodzi do następnego pola (nazwa → ilość → cena…), a z ostatniego pola do nazwy w następnym wierszu.
   Enter w pozycjach nigdy nie zapisuje dokumentu. **Tab** działa jak zwykle.
   **+ Dojazd (km)** i **+ Roboczogodziny** wpisują gotową pozycję w pusty wiersz i ustawiają kursor na ilości.
4. **×** na końcu wiersza usuwa pozycję.
5. Po pierwszej zmianie na dole pojawia się **Zapisz zmiany** (i **Cofnij**). Bez zapisania nic się nie zmienia.

![Dodawanie produktu](img/pozycje-dodaj-produkt.png)

Oferta wymaga ceny w każdej pozycji. W zamówieniu i WZ cena może zostać pusta.
Wystawionej WZ (i wystawionych faktur) nie da się tak zmieniać. Szkic faktury zmieniasz przez **Edytuj**.

## Wybór kolumn
Przycisk **⋮** w nagłówku pozycji pokazuje listę kolumn. Zaznacz, co ma być widać (np. wartość netto, kwota VAT),
odznacz, czego nie potrzebujesz. Nazwa i ilość są zawsze. Wybór zapamiętuje się dla Ciebie (każdy użytkownik
ustawia swoje kolumny) i działa w ofertach, zamówieniach i WZ. Schowana kolumna dalej ma swoją wartość
(np. VAT 23%), więc dokument liczy się tak samo.

## Klient z bazy
W polu **Klient** (oferta, zamówienie), **Odbiorca** (WZ) i **Nabywca** (faktura, umowa) wpisz 2 litery nazwy albo
kawałek NIP: pokaże się lista kontrahentów z bazy. Wybór uzupełnia adres i e-mail. Gdy wpiszesz nazwę ręcznie,
dokument nie jest powiązany z kontrahentem z bazy.

## Wygląd PDF oferty
Na podglądzie oferty obok przycisku **PDF** jest lista szablonów (np. Katalog, Zwięzła). Zmiana zapisuje się od razu.
Wzór faktur wybierasz w Ustawieniach firmy, w sekcji Wygląd.
