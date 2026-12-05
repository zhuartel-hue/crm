# Jak połączyć Allegro z Sygnavo
Aktualizacja: 2026-12-05

## Do czego służy
Po połączeniu zamówienia z Allegro same trafiają do **Zamówień** w Sygnavo, oferty łączą się z produktami
w magazynie, a stan magazynu wyślesz do oferty jednym przyciskiem. Połączenie robisz raz i zajmuje około minuty.
Moduł jest w planach Handel i Biznes.

Na Allegro niczego nie zakładasz i nie wklejasz żadnych kluczy. Sygnavo łączy się przez swoją aplikację
„Sygnavo”, a Ty tylko logujesz się na swoje konto Allegro i zatwierdzasz dostęp.

## Połączenie
1. W Sygnavo otwórz **Ustawienia → Integracje → + Allegro**.
2. Kliknij **Połącz z Allegro**.
3. Zaloguj się na Allegro kontem, z którego sprzedajesz, i zatwierdź dostęp dla aplikacji **Sygnavo**.
4. Wrócisz do Sygnavo. Status zmieni się na „działa”, a w nazwie pojawi się login konta Allegro.

Opcjonalnie przed połączeniem ustaw, z ilu ostatnich dni pobrać zamówienia przy pierwszym pobraniu
(domyślnie 30), i kliknij **Zapisz**.

## Oferty i zamówienia
- **Oferty i produkty → Pobierz oferty**: oferta łączy się z produktem w magazynie, gdy sygnatura oferty jest równa
  kodowi produktu. Pozostałe oferty wybierasz z listy albo dodajesz do magazynu jednym przyciskiem.
- Zamówienia pobierają się same co kilka minut albo od razu przyciskiem **Pobierz teraz**. Do Sygnavo trafiają
  zamówienia opłacone i gotowe do realizacji.
- **Wyślij stan** przy ofercie ustawia w niej liczbę sztuk z magazynu Sygnavo. To jedyna rzecz, którą Sygnavo
  zmienia na Allegro, i robi to tylko po Twoim kliknięciu.

## Masz starsze połączenie z własnym kluczem Allegro
Jeśli kiedyś wpisywałeś w Sygnavo własny Client ID i Client Secret, połączenie dalej działa. Na stronie integracji
zobaczysz przycisk **Przejdź na aplikację Sygnavo**. Usuwa on Twój klucz z Sygnavo. Potem kliknij
**Połącz z Allegro** i zatwierdź dostęp. Pobrane zamówienia i powiązania ofert zostają.

## Najczęstsze problemy
- **„Połączenie z Allegro nie jest jeszcze dostępne”**: aplikacja Sygnavo na Allegro nie jest jeszcze włączona
  dla Twojej firmy. Napisz do nas.
- **„Allegro: nie udzielono zgody”**: na Allegro kliknięto „Anuluj”. Kliknij **Połącz z Allegro** jeszcze raz.
- **„Nie rozpoznano powrotu z Allegro”**: połączenie zaczęto w innej karcie albo na innym koncie Sygnavo.
  Kliknij **Połącz z Allegro** jeszcze raz w tej samej karcie.
- **Połączono złe konto Allegro**: kliknij **Połącz ponownie z Allegro**. Allegro pokaże, na jakim koncie jesteś
  zalogowany. Jeśli to nie to konto, wybierz zmianę konta i zaloguj się właściwym.
- **Połączenie przestało działać**: Sygnavo odświeża dostęp samo. Jeśli przez około 3 miesiące nic się nie pobierało
  albo cofnąłeś zgodę na Allegro, kliknij jeszcze raz **Połącz z Allegro**.

## Bezpieczeństwo
Klucze dostępu do Allegro są zapisane w Sygnavo w postaci zaszyfrowanej, osobno dla każdej firmy. Sygnavo niczego
nie zmienia na Twoim Allegro bez Twojego kliknięcia. Dostęp odwołasz w każdej chwili: w Sygnavo przyciskiem
**Usuń integrację** albo w ustawieniach konta Allegro, usuwając dostęp dla aplikacji „Sygnavo”.
Dokumentacja techniczna integracji: [sygnavo.com/allegro-api](https://sygnavo.com/allegro-api).
