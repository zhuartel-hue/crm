---
title: "Umowa powierzenia przetwarzania danych osobowych"
subtitle: "Załącznik nr 2 do Regulaminu Sygnavo · PROJEKT z 29.11.2026, do sprawdzenia przez prawnika"
---

> **PROJEKT.** Dokument nie jest jeszcze obowiązujący. Przed publikacją musi go sprawdzić radca prawny lub adwokat.

zawarta wraz z akceptacją Regulaminu Sygnavo pomiędzy:

**Klientem** (dane z Konta Firmy), zwanym dalej **Administratorem**,

a **ARI ERDMANN WORLDS sp. z o.o.** z siedzibą w Chojnicach, ul. Prochowa 5, 89‑600 Chojnice, NIP 5552144076, KRS 0001179031, zwaną dalej **Podmiotem przetwarzającym**,

na podstawie art. 28 rozporządzenia Parlamentu Europejskiego i Rady (UE) 2016/679 (RODO).

# § 1. Przedmiot i czas

1. Administrator powierza Podmiotowi przetwarzającemu przetwarzanie danych osobowych w celu i zakresie potrzebnym do świadczenia Usług opisanych w Regulaminie.
2. Umowa obowiązuje przez czas trwania Umowy o świadczenie Usług oraz okres potrzebny do zwrotu i usunięcia danych zgodnie z § 9.
3. W sprawach nieuregulowanych stosuje się Regulamin. W razie sprzeczności w zakresie ochrony danych osobowych pierwszeństwo ma niniejsza umowa.

# § 2. Charakter, cel, rodzaj danych i kategorie osób

1. **Charakter przetwarzania:** przechowywanie, porządkowanie, wyszukiwanie, przeglądanie, wysyłanie i odbieranie (np. e‑mail, KSeF, SMS, integracje), tworzenie kopii zapasowych, usuwanie, a dla włączonego asystenta AI także analiza treści zapytań, a przy poprawianiu tekstu maila przez AI (przycisk „Popraw tekst”, na polecenie użytkownika Administratora) analiza i redakcja treści tego maila.
2. **Cel:** udostępnienie Programu do wystawiania faktur, obsługi kosztów, CRM, ofert, umów, zamówień, magazynu, wysyłki i integracji.
3. **Kategorie osób:** kontrahenci Administratora (osoby fizyczne prowadzące działalność, osoby kontaktowe, odbiorcy, klienci sklepów internetowych), pracownicy i współpracownicy Administratora, Użytkownicy, osoby z korespondencji e‑mail i SMS, inne osoby, których dane Administrator wprowadzi.
4. **Rodzaje danych:** imię, nazwisko, nazwa firmy, NIP, PESEL (jeśli Administrator go wpisze, np. na fakturze marży lub umowie), adres, e‑mail, telefon, numer rachunku bankowego, dane transakcji i płatności, treść korespondencji i załączników, notatki, dane pojazdów (moduł Auta), dane z zamówień i przesyłek.
5. Administrator nie powinien wprowadzać szczególnych kategorii danych (art. 9 RODO) ani danych o wyrokach (art. 10 RODO). Jeżeli to zrobi, odpowiada za podstawę prawną i poinformuje o tym Podmiot przetwarzający.

# § 3. Obowiązki Podmiotu przetwarzającego

Podmiot przetwarzający:

1. przetwarza dane wyłącznie na udokumentowane polecenie Administratora; poleceniem są Regulamin, niniejsza umowa i działania Użytkowników w Programie (np. wysłanie faktury, włączenie integracji); jeżeli polecenie jego zdaniem narusza prawo, niezwłocznie informuje o tym Administratora,
2. zapewnia, że osoby upoważnione do przetwarzania zobowiązały się do zachowania poufności,
3. stosuje środki z art. 32 RODO opisane w § 5,
4. korzysta z dalszych podmiotów przetwarzających na zasadach § 6,
5. pomaga Administratorowi, w miarę możliwości, w realizacji praw osób (dostęp, sprostowanie, usunięcie, przenoszenie), głównie przez funkcje Programu (edycja, usuwanie, eksport); prośby osób skierowane bezpośrednio do Podmiotu przetwarzającego przekazuje Administratorowi bez zbędnej zwłoki,
6. pomaga Administratorowi w wywiązaniu się z obowiązków z art. 32–36 RODO, uwzględniając charakter przetwarzania i dostępne informacje,
7. udostępnia informacje potrzebne do wykazania spełnienia obowiązków z art. 28 RODO i umożliwia audyty na zasadach § 8,
8. nie przetwarza danych do własnych celów, w szczególności nie sprzedaje ich, nie używa do reklamy i nie przekazuje do trenowania modeli AI.

# § 4. Obowiązki Administratora

Administrator oświadcza, że ma podstawę prawną do przetwarzania danych, które powierza, spełnia obowiązki informacyjne wobec osób, których dane dotyczą, i nadaje Użytkownikom uprawnienia odpowiednie do ich zadań.

# § 5. Środki bezpieczeństwa

1. Szyfrowanie transmisji (TLS/HTTPS) między przeglądarką, aplikacją mobilną, API a serwerem.
2. Logowanie loginem i hasłem przechowywanym jako skrót (hash), logowanie dwuetapowe (2FA), role i uprawnienia Użytkowników, klucze API z własnymi uprawnieniami.
3. Logiczne oddzielenie danych każdej organizacji w bazie danych (każde zapytanie ograniczone do danych danej organizacji), z testami automatycznymi.
4. Szyfrowanie haseł i tokenów do usług zewnętrznych (skrzynki pocztowe, KSeF, bank, sklepy).
5. Szyfrowane kopie zapasowe, wykonywane co najmniej raz dziennie (obecnie co godzinę), przechowywane w odrębnej lokalizacji, z testami odtwarzania.
6. Serwery w centrach danych w Unii Europejskiej (Niemcy), z zaporą sieciową, aktualizacjami bezpieczeństwa i dostępem administracyjnym tylko przez klucze SSH.
7. Dostęp personelu Podmiotu przetwarzającego do danych produkcyjnych tylko w razie potrzeby (np. zgłoszenie wsparcia, awaria), rejestrowany; nowe wersje Programu testowane na odrębnym środowisku testowym na danych zanonimizowanych, bez wysyłki e‑maili i faktur.
8. Historia logowań i działań Użytkowników.
9. Procedura reagowania na incydenty i regularny przegląd środków bezpieczeństwa.

# § 6. Dalsze podmioty przetwarzające

1. Administrator udziela ogólnej zgody na korzystanie przez Podmiot przetwarzający z dalszych podmiotów przetwarzających. Na dzień zawarcia umowy są to:

| Podmiot | Usługa | Miejsce przetwarzania | Kiedy |
|--------|-------|-----|----|
| Hetzner Online GmbH, Industriestr. 25, 91710 Gunzenhausen, Niemcy | serwery (hosting) i Storage Box (kopie zapasowe) | Niemcy (UE) | zawsze |
| Google Ireland Ltd., Gordon House, Barrow Street, Dublin 4, Irlandia | poczta e‑mail (wysyłka wiadomości systemowych, faktur z adresu Sygnavo, wsparcie) | UE; możliwy dostęp z USA (DPF / SCC) | zawsze |
| Anthropic (Anthropic PBC lub Anthropic Ireland, Limited) | model językowy dla asystenta AI i poprawiania tekstu maili | USA / UE (SCC lub DPF) | tylko gdy Administrator włączy Moduł Asystent AI albo użytkownik Administratora użyje przycisku „Popraw tekst” |
| [Cloudflare, Inc.] | DNS i ochrona przed atakami | globalnie (DPF / SCC) | jeżeli ruch jest przez nią przekierowany |
| [SMSAPI / LINK Mobility Poland sp. z o.o.] | wysyłka SMS | Polska (UE) | tylko gdy Administrator włączy Moduł SMS |
| [Enable Banking Oy, Finlandia] | odczyt historii rachunku bankowego | Finlandia (UE) | tylko gdy Administrator włączy automatyczne sprawdzanie płatności |

2. Nie są dalszymi podmiotami przetwarzającymi, lecz odbiorcami, do których dane trafiają na polecenie Administratora: **Ministerstwo Finansów (KSeF)**, banki, operator płatności online Administratora (np. PayU, na podstawie umowy Administratora z PayU, gdy Administrator włączy płatności online za swoje faktury i zamówienia), operatorzy sklepów (Shopify, Allegro), firmy kurierskie i brokerzy (Apaczka, Furgonetka), Meta (gdy Administrator podłączy własne formularze reklamowe Lead Ads), dostawcy skrzynek pocztowych Administratora. Administrator korzysta z nich na podstawie własnych umów lub przepisów prawa.
3. Podmiot przetwarzający informuje Administratora e‑mailem i na stronie sygnavo.com o zamiarze dodania lub zmiany dalszego podmiotu co najmniej 14 dni wcześniej. Administrator może w tym czasie zgłosić uzasadniony sprzeciw. Jeżeli strony nie dojdą do porozumienia, Administrator może wypowiedzieć Umowę ze skutkiem natychmiastowym i otrzymać zwrot proporcjonalnej części opłaty.
4. Podmiot przetwarzający nakłada na dalsze podmioty te same obowiązki ochrony danych i odpowiada za ich działania jak za własne.
5. Przekazanie danych poza EOG następuje tylko na podstawie rozdziału V RODO (decyzja stwierdzająca odpowiedni stopień ochrony, w tym EU‑US Data Privacy Framework, albo standardowe klauzule umowne).

# § 7. Naruszenia ochrony danych

1. Podmiot przetwarzający zgłasza Administratorowi naruszenie ochrony danych bez zbędnej zwłoki, nie później niż w ciągu **36 godzin** od jego stwierdzenia, na adres e‑mail Administratora Konta.
2. Zgłoszenie zawiera, w miarę możliwości: opis naruszenia, kategorie i przybliżoną liczbę osób i rekordów, możliwe skutki, podjęte i proponowane środki, dane osoby do kontaktu. Informacje niedostępne od razu są przekazywane etapami.
3. Zgłoszenie naruszenia do Prezesa UODO i zawiadomienie osób należy do Administratora.

# § 8. Audyt

1. Administrator może sprawdzić przestrzeganie umowy w pierwszej kolejności przez pisemne pytania, na które Podmiot przetwarzający odpowiada w ciągu 14 dni, albo przez dokumentację (np. opis środków, raporty).
2. Audyt na miejscu jest możliwy nie częściej niż raz w roku, po zawiadomieniu z co najmniej 14‑dniowym wyprzedzeniem, w Dni Robocze, bez zakłócania działalności i bez dostępu do danych innych klientów. Audytor musi zobowiązać się do poufności. Koszty audytu ponosi Administrator, chyba że audyt wykaże istotne naruszenie.
3. Audyt u dalszych podmiotów (np. Hetzner, Google) odbywa się przez ich certyfikaty i raporty (np. ISO 27001, SOC 2).

# § 9. Zakończenie przetwarzania

1. Po zakończeniu Umowy o świadczenie Usług Administrator ma 30 dni na pobranie danych z Programu (eksport). Na prośbę Administratora Podmiot przetwarzający przekazuje pełny eksport w ciągu 14 dni.
2. Następnie Podmiot przetwarzający usuwa dane z systemu produkcyjnego, a z kopii zapasowych w ciągu kolejnych 90 dni, w miarę rotacji kopii, chyba że prawo Unii lub prawo polskie nakazuje ich dalsze przechowywanie. Na prośbę potwierdza usunięcie e‑mailem.

# § 10. Odpowiedzialność i postanowienia końcowe

1. Odpowiedzialność stron wobec osób, których dane dotyczą, określa art. 82 RODO. We wzajemnych relacjach stron stosuje się ograniczenia odpowiedzialności z § 11 Regulaminu, w zakresie dopuszczalnym przez RODO.
2. Zmiany umowy następują w trybie zmiany Regulaminu.
3. Prawem właściwym jest prawo polskie.
