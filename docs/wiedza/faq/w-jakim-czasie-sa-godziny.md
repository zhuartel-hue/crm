# W jakim czasie Sygnavo pokazuje godziny i daty?
Moduł: cały program · Aktualizacja: 2026-12-04

Zawsze w czasie polskim (Warszawa), z automatyczną zmianą na czas letni i zimowy. Serwer liczy czas w UTC,
ale program przelicza go za Ciebie, więc:

- godzina na stronie **Start**, w **Dzienniku zmian**, przy logowaniach użytkowników, synchronizacji banku,
  integracji i plików to godzina z Twojego zegarka;
- **„dziś”** zaczyna się o północy w Polsce: zadania na dziś, faktury po terminie, kalendarz i filtry;
- faktura wystawiona tuż po północy (np. 1 stycznia o 00:30) dostaje datę i numer z nowego dnia i miesiąca;
- faktury cykliczne za dany dzień powstają raz, po północy czasu polskiego, i nigdy podwójnie.

## Widzę godzinę przesuniętą o godzinę. Co to znaczy?

Wpisy zapisane przed 4 grudnia 2026 w kilku miejscach (np. „wysłano ofertę”, „zweryfikowano koszt”,
zapisana rozmowa telefoniczna, notatka przy kontrahencie) mogą pokazywać godzinę o 1 wcześniejszą
(latem o 2). Nowe wpisy mają już właściwą godzinę.
