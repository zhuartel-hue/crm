# Sortowanie list (kliknij nagłówek kolumny)
Aktualizacja: 2026-11-29 · wersja: (ten commit)

## Do czego służy
Każdą listę (Faktury, Należności, Koszty, WZ, Oferty, Zamówienia, Umowy, Kontrahenci, Kontakty, Produkty, Auta,
Sprzęt, Połączenia) możesz ułożyć według wybranej kolumny, np. od najnowszej do najstarszej daty albo od
najwyższej kwoty.

![Lista faktur ułożona po terminie](../zrzuty/lista-sortowanie.png)

## Jak użyć (krok po kroku)
1. Kliknij nazwę kolumny w nagłówku tabeli, np. **Termin**. Przy nazwie pojawi się strzałka.
2. ▼ znaczy od największej (najnowsza data, najwyższa kwota), ▲ od najmniejszej (najstarsza data, A–Z).
3. Kliknij tę samą kolumnę jeszcze raz, aby odwrócić kolejność.
4. Na telefonie nad tabelą jest pole **Sortuj**: wybierz z listy kolumnę i kierunek.

Program pamięta Twój wybór osobno dla każdej listy. Po powrocie do listy zobaczysz ją ułożoną tak samo.
Sortowanie działa razem z wyszukiwarką i filtrami (miesiąc, rodzaj, status).
Faktury, oferty, zamówienia i WZ z tego samego dnia stoją według numeru (kolejność wystawienia), także w zakładkach
na karcie kontrahenta.

## Szerokość i kolejność kolumn
- **Szerokość**: najedź na pionową kreskę między nagłówkami kolumn (kursor zmieni się na ↔) i przeciągnij.
  Zmienia się tylko ta kolumna, pozostałe zostają na miejscu, jak w arkuszu, a program zapamiętuje Twoją szerokość.
  Lista zawsze wypełnia całe okno: wolne miejsce dostaje kolumna z nazwą (np. Nabywca, Klient). Ją też możesz
  poszerzyć. Gdy kolumny razem są szersze niż okno, tabelę przesuwasz w bok. Kwoty i daty nigdy nie są ucinane.
  Szerokości zapisane przed grudniem 2026 (zanim była ta funkcja) są tylko wskazówką: lista zawsze mieści się
  w oknie. Wystarczy raz przeciągnąć dowolną kolumnę, a od tej chwili program trzyma się dokładnie Twoich szerokości.
- **Dwuklik** na tej kresce przywraca kolumnie domyślną szerokość.
- **Kolejność**: przeciągnij nagłówek kolumny w inne miejsce.
Program zapamiętuje układ dla Ciebie, osobno dla każdej listy.

## Jeden dokument = jeden wiersz
Na listach Oferty, Zamówienia, Faktury, Magazyn WZ/PZ i Umowy każdy dokument zajmuje jeden wiersz.
Długa nazwa kontrahenta albo tytuł skraca się i kończy wielokropkiem (…). Pełną nazwę zobaczysz po najechaniu
myszką, a kliknięcie nazwy otwiera kartę kontrahenta. Na węższym ekranie (poniżej 1200 px) chowają się kolumny
Netto i VAT (zostaje Brutto), a na listach ofert i zamówień także Data. Na telefonie tabelę przesuwasz palcem w bok.

## Najczęstsze pytania
**Jak wrócić do kolejności domyślnej?** Kliknij kolumnę z datą (np. Data) albo wybierz ją w polu Sortuj.
Domyślnie faktury, WZ, oferty i zamówienia są od najnowszych, a należności od najpilniejszego terminu.

**Czy sortowanie widzą inni użytkownicy?** Nie. Każdy użytkownik ma własne ustawienie.

**Dla programistów i API:** kolejność to parametr adresu `sort`, np. `/faktury?sort=-termin`
(minus = malejąco). Ten sam zapis będzie w publicznym API.
