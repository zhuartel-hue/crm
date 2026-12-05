# Dokumenty: foldery i pliki firmy
Aktualizacja: 2026-12-05 · wersja: gałąź claude/project-thread-ji1ooq

## Do czego służy
Jedno miejsce na wszystkie pliki firmy: umowy, polisy, pisma z urzędów, kadry, skany, zdjęcia. Pliki układasz
w foldery (np. „Umowy”, „Kadry / Umowy o pracę”, „Faktury kosztowe 2026”), a każdy plik możesz powiązać
z kontrahentem i umową. Plik powiązany z kontrahentem widać też na jego karcie, w zakładce **Pliki**.

Pliki są szyfrowane i trzymane w centrum danych w Niemczech, tak jak wszystkie inne pliki w Sygnavo.
Zajmują miejsce na dane Twojej firmy (Ustawienia → Plan i płatność → „Miejsce na dane”, pozycja „Dokumenty”).

## W jakim planie
Moduł jest w cenie od planu **Firma** (Firma, Handel, Biznes). W planach **Start** i **Faktury** możesz go włączyć
jako dodatek: **19 zł netto miesięcznie za firmę (NIP)**. Włączasz go sam w Ustawienia → Plan i płatność →
„Moduły dodatkowe” → **Włącz Dokumenty**. Działa od razu, a faktura pojawia się poniżej na tej samej stronie.
Po przejściu na plan Firma lub wyższy dodatek znika z rachunku, bo moduł jest już w planie.

## Jak korzystać
1. Menu **Organizacja → Dokumenty**.
2. Wpisz nazwę i kliknij **+ Folder**. Wejdź do folderu, żeby założyć w nim podfolder (najwyżej 6 poziomów).
3. Żeby dodać pliki: opcjonalnie wpisz nazwę i wybierz kontrahenta, kliknij **Dodaj pliki** i zaznacz jeden albo
   kilka plików (do 25 MB każdy). Pliki od razu się wgrają do otwartego folderu.
4. Kliknij nazwę pliku, żeby zobaczyć podgląd (PDF i zdjęcia) i zmienić nazwę, folder, kontrahenta, umowę
   albo opis. Pod opisem jest historia zmian pliku.
5. Żeby przenieść kilka plików naraz, zaznacz je na liście, wybierz folder i kliknij **Przenieś**.
6. Wyszukiwarka nad listą szuka we wszystkich folderach: w nazwie, nazwie pliku, opisie i nazwie kontrahenta,
   bez względu na wielkość liter i polskie znaki.

## Kosz
Usunięty plik trafia do **Kosza** i przez 30 dni przywrócisz go jednym kliknięciem (**Przywróć**). Po 30 dniach
program usuwa go na stałe sam. Właściciel może usunąć plik z kosza na stałe od razu albo opróżnić cały kosz.
Folder można usunąć tylko wtedy, gdy jest pusty.

## Kto ma dostęp
Właściciel, księgowość i handlowiec. Konto magazynowe i konto pracownika nie widzą modułu. Na stałe usuwa tylko
właściciel. Każda firma (NIP) ma swoje własne foldery: po przełączeniu firmy widzisz tylko jej dokumenty.

## Gdy skończy się miejsce
Nowy plik nie zostanie dodany, a program powie, których plików nie dodał. Dokup miejsce w Ustawienia → Plan
i płatność albo usuń niepotrzebne pliki (pamiętaj o koszu: pliki w koszu nadal zajmują miejsce).

## Po okresie próbnym
Jeśli po 14 dniach konto przejdzie na darmowy plan Start bez dodatku, dokumenty zostają i możesz je przeglądać
i pobierać, ale nie dodasz nowych (moduł tylko do odczytu).

## API
`GET /api/v1/documents?company=<firma>&q=<szukaj>&folder_id=<id>&contractor_id=<id>` zwraca listę plików
i folderów, a `GET /api/v1/documents/<id>/file` pobiera plik (uprawnienie „read”).
