# Lista faktur sprzedaży
Aktualizacja: 2026-11-30

Menu **Sprzedaż → Faktury**. W jednym wierszu nad listą: wyszukiwarka (działa w trakcie pisania), daty
wystawienia **od – do**, szybki wybór **okres…** (ten miesiąc, poprzedni miesiąc, kwartał, rok, cały okres), rodzaj
faktury i filtr KSeF, a po prawej **+ Faktura** (VAT) i **+ inna…** (proforma, zaliczkowa).

## Zakładki: Wszystkie, Niezapłacone, Po terminie, Zapłacone
Pod filtrami są zakładki z liczbą faktur. Niezapłacone, Po terminie i Zapłacone liczą wystawione faktury VAT,
zaliczkowe i końcowe (tak samo jak lista Należności); szkice, proformy i korekty są tylko w zakładce
Wszystkie. Zakładki łączą się z pozostałymi filtrami, np. niezapłacone za październik dla jednego nabywcy.

## Zestawienie do druku, PDF i Excel
Przyciski **Zestawienie: drukuj**, **PDF** i **Excel** po prawej od zakładek robią zestawienie dokładnie z tego, co
widać na liście (te same filtry i kolejność, wszystkie faktury, także ponad 200): numer, rodzaj, daty, nabywca, NIP,
netto, VAT, brutto, zapłacono, do zapłaty i dni po terminie, z sumą na dole. Przykład: zakładka **Niezapłacone**,
okres **Poprzedni miesiąc**, potem **Zestawienie: drukuj**. Szkice i proformy są na zestawieniu szare i nie wchodzą do sum.

## Szerokość listy
Lista zawsze wypełnia szerokość okna. Kolumnę można poszerzyć, przeciągając prawą krawędź nagłówka: program zapamięta
proporcje kolumn, a nie stałe piksele, więc po zmianie okna tabela nadal się dopasowuje. Dwuklik na krawędzi nagłówka
przywraca układ domyślny.

## Kolumna KSeF
Jedna ikona przy każdej fakturze:
- **zielony ptaszek**: faktura przyjęta w KSeF (numer KSeF w podpowiedzi po najechaniu),
- **czerwony krzyżyk z polem do zaznaczenia**: faktura jeszcze niewysłana albo odrzucona. Zaznacz i kliknij
  **Wyślij zaznaczone do KSeF**,
- **…**: wysłana, KSeF jeszcze przetwarza,
- **–**: faktura wystawiona poza Sygnavo (np. w Firmao).
