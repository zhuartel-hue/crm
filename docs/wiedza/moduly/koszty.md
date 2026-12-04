# Koszty (faktury zakupowe)
Aktualizacja: 2026-11-27

## Do czego służy
Wszystkie faktury, na których Twoja firma jest nabywcą, w jednym miejscu. Każdą sprawdzasz (weryfikujesz) przed
przekazaniem do księgowej. Menu **Zakupy i magazyn → Koszty (KSeF)**.

## Foldery
- **Wszystkie**: wszystkie faktury kosztowe, także już zweryfikowane. Otwiera się domyślnie; przy każdej widać status.
- **Do weryfikacji**: tu trafia każda nowa faktura kosztowa (z KSeF albo dodana ręcznie).
- **Zweryfikowane**: faktury sprawdzone. Widać, kto i kiedy zweryfikował.
- Z prawej: **Nieopłacone** i **Odrzucone** (np. duplikat, faktura nie dla nas).

Przy każdym folderze jest liczba faktur. Pomarańczowa liczba przy „Do weryfikacji” znaczy, że coś czeka.

## Jak zweryfikować fakturę (krok po kroku)
1. Wejdź w **Do weryfikacji** i otwórz najstarszą fakturę.
2. Po lewej widzisz podgląd: **Faktura z KSeF** (czytelna wersja pliku z KSeF) albo załączony skan/PDF.
   Przyciskami nad podglądem przełączasz między nimi. **Otwórz w nowej karcie** pokazuje dokument na cały ekran
   (wygodne na telefonie).
3. Po prawej sprawdź sprzedawcę, daty, kwoty i konto.
4. Kliknij **Zweryfikuj i dalej**: faktura przechodzi do Zweryfikowanych, a program od razu otwiera następną.
   **Pomiń** odkłada ją na później, **Odrzuć** przenosi do Odrzuconych.
5. Pomyłka? Na zweryfikowanej fakturze jest **Cofnij do weryfikacji**.

### Szybka weryfikacja z listy
Na liście **Do weryfikacji** kliknij pomarańczowy znaczek „do weryfikacji” przy fakturze. Otworzy się okno z całą
fakturą. Kliknij **Zweryfikuj** albo **Zweryfikuj i następna** (od razu pokazuje kolejną fakturę). Wiersz zostaje na
liście z zielonym „zweryfikowana”, liczniki folderów zmieniają się od razu, a na dole ekranu pojawia się komunikat
z przyciskiem **Cofnij**. Po odświeżeniu strony zweryfikowane faktury są już tylko w folderze Zweryfikowane.

## Załączniki
Do każdej faktury kosztowej możesz dodać skan albo PDF (do 25 MB, kilka naraz): pole **Dodaj załącznik** pod
podglądem. Pliki są w bazie, więc są też w kopii zapasowej. Ikona spinacza na liście pokazuje, że faktura ma załącznik.

## Faktura spoza KSeF
Przycisk **Dodaj koszt**: wpisz numer, NIP (nazwa uzupełni się sama z GUS / białej listy VAT), daty i kwoty
(brutto liczy się samo z netto i VAT), dodaj skan. Koszt trafia do **Do weryfikacji**. W kolumnie KSeF ma czerwony
krzyżyk z podpowiedzią „Dodana ręcznie, spoza KSeF”.
Pomyłkę w takim koszcie (numer, sprzedawca, daty, kwoty, konto) poprawisz przyciskiem **Edytuj** na stronie kosztu.
Po zmianie NIP albo konta białą listę trzeba sprawdzić od nowa. Kosztu z KSeF nie da się zmienić: to dokument
sprzedawcy, możesz dopisać uwagi.

![Dodaj koszt](../zrzuty/koszty-dodaj.png)

## Koszt ze zdjęcia (odczyt AI)
Przycisk **Dodaj ze zdjęcia** na liście kosztów albo **Odczytaj ze zdjęcia** na formularzu **Dodaj koszt**.
Na telefonie zrób zdjęcie faktury lub paragonu, na komputerze wybierz plik (JPG, PNG, PDF) albo upuść go na ramkę.
Po kilku sekundach program wypełnia numer, sprzedawcę, NIP, daty, netto, VAT, brutto, walutę, konto i krótki opis.
Wypełnione pola są podświetlone. Sprawdź je i kliknij **Dodaj do weryfikacji**: nic nie zapisuje się samo,
a zdjęcie zapisuje się przy koszcie jako załącznik (liczy się do miejsca na dysku firmy).

Program ostrzega pod zdjęciem, gdy: NIP albo numer konta ma złą sumę kontrolną, netto + VAT nie daje brutto,
dokument jest wystawiony na inny NIP nabywcy, data jest nietypowa albo ten sam dokument już jest w kosztach
(np. przyszedł z KSeF). Faktury z KSeF przychodzą same, zdjęcie przydaje się przy paragonach, fakturach
zagranicznych i od sprzedawców spoza KSeF.

Odczyt ze zdjęcia to płatny dodatek: pakiet odczytów na miesiąc dla firmy, który odnawia się 1. dnia miesiąca.
Nie potrzebujesz własnego konta AI. Odczyt robi Claude (Anthropic) jako podmiot przetwarzający; zdjęcia nie służą
do uczenia modeli.

Zdjęcie służy do szybkiego wpisania danych i jest kopią dokumentu. Zachowaj oryginał (papier albo PDF od sprzedawcy)
do końca przedawnienia zobowiązania podatkowego (art. 112 ustawy o VAT) i zapytaj księgową, czy przyjmuje kopie.

## KSeF
Gdy KSeF jest włączony (certyfikat albo token w Ustawieniach), faktury kosztowe pobierają się same co kilka godzin
albo przyciskiem **Pobierz z KSeF**. Dopóki KSeF jest wyłączony, dodawaj koszty ręcznie ze skanem.
KSeF przyjmuje najwyżej 8 zapytań na sekundę, więc program pyta najwyżej 2 razy na sekundę, a po odmowie KSeF
(„Too Many Requests”) chwilę czeka i próbuje ponownie. Jeśli pobieranie mimo to się przerwie, faktury już pobrane
zostają, a następna próba zaczyna od miejsca przerwania.
Na karcie faktury z KSeF są też **PDF z KSeF** (czytelna wersja do druku) i **XML** (oryginalny plik).

## Kolumny listy
- **KSeF**: zielony ptaszek, gdy faktura ma numer KSeF (numer w podpowiedzi), czerwony krzyżyk, gdy go nie ma.
- **Zał.**: spinacz, gdy jest załącznik (liczba, gdy więcej niż jeden).
- **Zapłacona**: pole do odhaczenia. Zaznaczenie zapisuje zapłatę z dzisiejszą datą, odznaczenie ją cofa.
  Przydaje się, gdy płacisz fakturę prywatnie albo kartą i bank firmy tego nie pokaże.
  Inną datę zapłaty ustawisz na karcie faktury kosztowej.

## Raport kosztów
Przycisk **Raport kosztów** (albo menu **Raporty → Koszty**): zestawienie za miesiąc lub dowolny okres, do druku,
PDF i Excela. Opis w [raporty.md](raporty.md).

Każda zmiana zapisuje się w Dzienniku zmian.

## Biała lista VAT przy zapłacie
Konto z faktury jest sprawdzane na białej liście sprzedawcy; ostrzeżenie i dowód sprawdzenia: [Dane firmy po NIP i biała lista](gus-biala-lista.md#koszty-sprawdzenie-konta-przed-zapłatą).
