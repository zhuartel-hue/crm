# Jak połączyć Allegro z Sygnavo
Aktualizacja: 2026-11-30 · wersja: gałąź claude/project-thread-0vet8o

## Do czego służy
Po połączeniu zamówienia z Allegro same trafiają do **Zamówień** w Sygnavo, oferty łączą się z produktami
w magazynie, a stan magazynu wyślesz do oferty jednym przyciskiem. Połączenie robisz raz i zajmuje około 10 minut.

Allegro wymaga, żeby każdy sprzedawca założył u siebie małą „aplikację”. To tylko formularz na stronie Allegro.
Niczego nie programujesz. Poniżej jest dokładnie, co wpisać w każde pole.

## Krok 1. Formularz na Allegro
**Masz już aplikację na Allegro**, np. z poprzedniego programu? Nie zakładaj nowej, użyj tej, którą masz.
Allegro często odrzuca kolejną aplikację, gdy poprzednia nie była używana. Sygnavo działa z oboma typami aplikacji
Allegro: z przeglądarką i **Device** (typ widać w szczegółach aplikacji, pole „Typ”). Przy aplikacji z przeglądarką
dopisz adres przekierowania z tabeli poniżej. Przy aplikacji Device niczego nie dopisujesz (Allegro nie ma tam pola
na adres). W obu przypadkach skopiuj jej **Client ID** i **Client Secret** do Sygnavo.

Zaloguj się na swoje konto Allegro, otwórz [apps.developer.allegro.pl](https://apps.developer.allegro.pl)
i dodaj nową aplikację. Wypełnij pola tak:

| Pole na Allegro | Co wpisać albo zaznaczyć |
|---|---|
| **Nazwa aplikacji** | `Sygnavo`. Allegro nie pozwala jej później zmienić. |
| **Opis aplikacji** | `Połączenie konta Allegro z programem Sygnavo: pobieranie zamówień i ofert oraz aktualizacja stanów magazynowych.` |
| **Uzasadnienie utworzenia kolejnej aplikacji** | To pole pojawia się tylko wtedy, gdy masz już inną aplikację, np. od poprzedniego programu. Wpisz: `Nowy program do obsługi firmy (Sygnavo), który zastępuje poprzednią integrację.` |
| **Wybierz rodzaj aplikacji** | Pierwsza opcja: **Aplikacja ma dostęp do przeglądarki, w której użytkownik loguje się do Allegro** (authorization_code). |
| **Adresy URI do przekierowania** | Wklej adres z Sygnavo: **Ustawienia → Integracje → Allegro**, przycisk **Kopiuj**. Możesz podać kilka adresów, każdy w nowej linii. |
| **Wybierz cel Twojej aplikacji** | **Tworzę aplikację tylko na swoje potrzeby**. |
| **Link do dokumentacji** | `https://sygnavo.com/pomoc/allegro` (Allegro wymaga tu dowolnego adresu zaczynającego się od https://). |
| **Uprawnienia aplikacji** | Zaznacz: odczyt danych konta, odczyt zamówień, odczyt ofert i edycję ofert. Edycja ofert służy tylko do przycisku „Wyślij stan”. |

Zaakceptuj regulamin Allegro i zapisz aplikację. Allegro pokaże **Client ID** i **Client Secret**.

## Krok 2. Klucze w Sygnavo
1. W Sygnavo otwórz **Ustawienia → Integracje → + Allegro**.
2. Wklej **Client ID** i **Client Secret** z Allegro i kliknij **Zapisz**.
3. Kliknij **Połącz z Allegro**.
   - Aplikacja z przeglądarką: otworzy się strona Allegro z pytaniem o zgodę. Zatwierdź dostęp, wrócisz do Sygnavo.
   - Aplikacja Device: Sygnavo pokaże kod i przycisk **Otwórz Allegro i zatwierdź**. Kliknij go, zaloguj się na
     Allegro i potwierdź kod. Nie zamykaj strony Sygnavo: sama zauważy zgodę po kilku sekundach. Kod jest ważny godzinę.
4. Status zmieni się na „działa”, a w nazwie pojawi się login konta Allegro.

## Krok 3. Oferty i zamówienia
- **Oferty i produkty → Pobierz oferty**: oferta łączy się z produktem w magazynie, gdy sygnatura oferty jest równa
  kodowi produktu. Pozostałe oferty wybierasz z listy albo dodajesz do magazynu jednym przyciskiem.
- Zamówienia pobierają się same co kilka minut. Do Sygnavo trafiają zamówienia opłacone i gotowe do realizacji.

## Najczęstsze problemy
- **„Podaj poprawny adres URL” przy linku do dokumentacji**: pole przyjmuje tylko pełny adres z https://.
  Wpisz `https://sygnavo.com/pomoc/allegro`.
- **Allegro pokazuje błąd przekierowania po kliknięciu „Połącz z Allegro”**: adres w polu „Adresy URI do
  przekierowania” musi być identyczny z adresem z Sygnavo (przycisk **Kopiuj**). Popraw go na
  apps.developer.allegro.pl. Nie musisz zakładać nowej aplikacji.
- **Allegro odrzuciło wniosek o nową aplikację** (np. z powodu braku ruchu w innej aplikacji na koncie): użyj
  aplikacji, którą już masz. Na apps.developer.allegro.pl wybierz ją, przy aplikacji z przeglądarką dopisz w nowej
  linii adres przekierowania z Sygnavo, i wklej jej Client ID i Client Secret do Sygnavo.
  Możesz też usunąć starą aplikację i dopiero wtedy założyć nową.
- **Po „Połącz z Allegro” Allegro pokazuje `unauthorized_client` i `OAuth 2.0 Parameter: client_id`**: aplikacja nie
  pozwala na logowanie przez przekierowanie (np. jest typu Device). Aktualne Sygnavo samo rozpoznaje typ Device
  i pokazuje kod do zatwierdzenia. Jeśli ten błąd się powtarza, sprawdź, czy wklejony Client ID należy do właściwej
  aplikacji, a nie do odrzuconej (status „Odrzucone” na apps.developer.allegro.pl).
- **„Allegro nie przyjęło Client ID albo Client Secret”**: klucze nie pasują do siebie. Skopiuj oba jeszcze raz z tej
  samej aplikacji (przycisk **Pokaż** przy Client Secret) i kliknij **Zapisz**.
- **„Uzasadnienie utworzenia kolejnej aplikacji” jest wymagane**: masz już inną aplikację na koncie Allegro. Wpisz
  zdanie z tabeli powyżej.
- **Połączenie przestało działać**: Sygnavo odświeża dostęp samo. Jeśli przez około 3 miesiące nic się nie pobierało,
  kliknij jeszcze raz **Połącz z Allegro**.

## Bezpieczeństwo
Client Secret i klucze dostępu są zapisane w Sygnavo w postaci zaszyfrowanej. Sygnavo niczego nie zmienia na Twoim
Allegro bez Twojego kliknięcia. Jedyny zapis to stan magazynowy po kliknięciu **Wyślij stan**. Dostęp odwołasz
w każdej chwili w ustawieniach konta Allegro, usuwając dostęp dla aplikacji „Sygnavo”.
