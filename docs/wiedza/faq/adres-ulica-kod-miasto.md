# Czy ulica, kod pocztowy i miasto są w osobnych polach?
Moduł: faktury, magazyn, zamówienia, oferty, umowy · Aktualizacja: 2026-11-29


Tak. Kontrahent i Twoja firma zawsze miały je w osobnych polach. Od tej wersji także faktura, WZ/PZ, zamówienie,
oferta i umowa cykliczna mają osobne pola: **ulica i numer**, **kod pocztowy**, **miejscowość** i **kraj**
(domyślnie Polska).

- Po wybraniu kontrahenta z bazy albo pobraniu danych po NIP pola wypełniają się same.
- W kodzie pocztowym myślnik dopisuje się sam (89600 → 89-600), także z klawiatury numerycznej telefonu.
- Na wydruku i w KSeF adres wygląda tak samo jak wcześniej: ulica w pierwszej linii, kod i miasto w drugiej.
- Kraj idzie do KSeF (pole KodKraju) i pojawia się na wydruku, gdy nabywca jest z zagranicy.
- Gdy stary dokument miał adres bez kodu pocztowego, pod polami pojawia się **Sprawdź adres** z dawnym zapisem.

## Gdzie wpisać telefon i e-mail nabywcy?

Na fakturze, pod adresem nabywcy, są pola **E-mail** i **Telefon**. Zapisują się na karcie kontrahenta
(Kontrahenci → karta → Edytuj ma te same pola). Kilka adresów e-mail oddziel przecinkiem.

## Czy klient może mieć osobny e-mail do faktur?

Tak. Na karcie kontrahenta wpisz **E-mail do faktur** (np. księgowość@firma.pl). Faktury, przypomnienia i umowy
cykliczne podpowiadają ten adres, a gdy jest pusty, e-mail kontaktowy. W umowie cyklicznej pole **Wyślij fakturę na e-mail**
możesz zmienić tylko dla tej jednej umowy.
