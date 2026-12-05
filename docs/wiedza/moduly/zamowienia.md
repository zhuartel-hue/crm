# Zamówienia
Aktualizacja: 2026-11-26 · wersja: 737b428

Zamówienie to zobowiązanie: klient zamówił, my realizujemy. Sygnavo trzyma zamówienia od klientów i zamówienia do
dostawców w jednym miejscu (menu **Sprzedaż → Zamówienia**).

## Jak dodać zamówienie
1. **+ Zamówienie** (od klienta) albo **+ Do dostawcy**.
2. Wybierz kontrahenta z bazy (wyszukiwarka po nazwie, NIP, mieście). Adres, e-mail i telefon wpiszą się same.
3. Ustaw **termin realizacji**. Po terminie zamówienie świeci na czerwono na liście, na karcie klienta i na Start.
4. Wpisz pozycje: produkt z bazy (kod albo nazwa), ilość, cena. Pod ostatnią pozycją zawsze czeka pusty wiersz na następną. W zamówieniu do dostawcy cena może zostać pusta.
5. Opcjonalnie wpisz **numer zamówienia klienta** (np. jego PO). Trafi do uwag na fakturze.

Numer nadaje się sam przy zapisie, w formacie jak w Firmao: `2026/11/001/Z/S`. Wzór zmienisz w Ustawieniach.

## Zamówienie z oferty
W ofercie kliknij **Zamówienie z oferty**. Pozycje, klient i tytuł przechodzą do zamówienia, a oferta dostaje status
„zamówiona”.

## Co dalej z zamówieniem
- **Faktura z zamówienia**: szkic faktury VAT z pozycji. Sprawdzasz i wystawiasz.
- **WZ z zamówienia** (od klienta) albo **PZ z zamówienia** (do dostawcy): szkic dokumentu magazynowego.
- Po utworzeniu faktury albo WZ zamówienie samo przechodzi w „w realizacji”.
- Status zmieniasz prosto z listy (pole z wyszukiwarką). Listę statusów edytujesz w **Ustawienia → Statusy zamówień**.
- Zamówienia, z którego jest faktura albo WZ, nie usuniesz (zostaje w historii). Zmień mu status, np. na „anulowane”.

## Wysyłka zamówienia do dostawcy
Na karcie zamówienia kliknij **Wyślij do dostawcy** (przy zamówieniu sprzedaży: **Wyślij mailem**). Otworzy się mail
z domyślnym szablonem „Zamówienie do dostawcy” (zmienisz go w **Poczta → Szablony**, ★ = domyślny) i załączonym PDF.
- Zamówienia do dostawców zwykle wysyła się **bez cen**, więc przy zamówieniu zakupu pole „z cenami” jest odznaczone.
- Sam PDF pobierzesz przyciskami **PDF** albo **PDF bez cen**.
- Wysłany mail zostaje w historii kontrahenta.

## Kafelek na Start
„Zamówienia z terminem” pokazuje otwarte zamówienia na najbliższe 3 dni i te po terminie. Kafelek dodasz w **Start →
Dostosuj**.

## Z Firmao
Zamówienia z Firmao (w eksporcie to oferty z typem ORDER) przenosi import z Firmao, razem z numerami, statusami,
pozycjami i powiązaniem z ofertą.

## Ze sklepu i z Allegro
Zamówienia ze sklepu Shopify i z Allegro wpadają same, a z każdego zamówienia nadasz paczkę przyciskiem
**Nadaj paczkę**. Szczegóły: [Integracje](integracje.md).
