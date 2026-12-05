---
title: "Sygnavo i Allegro REST API"
subtitle: "Dokumentacja techniczna integracji Sygnavo z Allegro. Aktualizacja: 2026-12-05."
---

## 1. Opis i cel aplikacji

Sygnavo (app.sygnavo.com) to program w abonamencie dla małych firm: faktury z KSeF, klienci (CRM), oferty,
magazyn i zamówienia. Dostawcą jest ARI ERDMANN WORLDS sp. z o.o.

Aplikacja Allegro „Sygnavo” jest przeznaczona do **obsługi kont innych sprzedawców**, czyli klientów Sygnavo.
Każdy klient łączy w Sygnavo swoje własne konto Allegro. Sygnavo pobiera jego zamówienia z Allegro do modułu
Zamówienia, łączy oferty z produktami w magazynie i na wyraźne kliknięcie użytkownika ustawia w ofercie stan
magazynowy. Dzięki temu sprzedawca wystawia fakturę i wydanie z magazynu do zamówienia z Allegro bez przepisywania.

## 2. Zakres funkcjonalny

| Funkcja | Status |
|---|---|
| Połączenie konta Allegro (OAuth, przekierowanie do Allegro) | dostępna |
| Pobieranie zamówień (opłacone i gotowe do realizacji) co ok. 10 minut i przyciskiem „Pobierz teraz” | dostępna |
| Pobieranie listy ofert i łączenie z produktami w magazynie (po sygnaturze oferty = kod produktu) | dostępna |
| Dodanie produktu do magazynu z oferty Allegro | dostępna (bez zapisu na Allegro) |
| Ustawienie stanu (liczby sztuk) w ofercie przyciskiem „Wyślij stan” | dostępna, tylko po kliknięciu użytkownika |
| Przesyłki „Wysyłam z Allegro” | planowana, jeszcze niedostępna |

Sygnavo nie tworzy, nie zamyka i nie zmienia ofert w inny sposób niż stan magazynowy, nie zmienia cen,
nie pisze do kupujących i nie zmienia statusów zamówień.

## 3. Sposób połączenia z Allegro

Authorization Code flow z PKCE (`code_challenge_method=S256`) i parametrem `state`.

1. Użytkownik Sygnavo otwiera **Ustawienia → Integracje → Allegro** i klika **Połącz z Allegro**.
2. Sygnavo przekierowuje go na `https://allegro.pl/auth/oauth/authorize`. Użytkownik loguje się na swoje konto
   Allegro i zatwierdza dostęp dla aplikacji „Sygnavo”.
3. Allegro wraca na adres `https://app.sygnavo.com/ustawienia/integracje/allegro/powrot`. Sygnavo sprawdza `state`,
   wymienia kod na token (z `code_verifier`), pobiera login konta (`GET /me`) i pokazuje status „działa”.
4. Po połączeniu użytkownik nic więcej nie musi robić. Zamówienia pobierają się same. Oferty pobiera przyciskiem
   **Oferty i produkty → Pobierz oferty**.

Użytkownik nie podaje żadnego Client ID ani Client Secret. Wszyscy klienci używają jednej aplikacji Sygnavo.
Token dostępu jest odświeżany automatycznie refresh tokenem. Dostęp odwołuje się w Sygnavo przyciskiem
**Usuń integrację** albo na Allegro w ustawieniach konta (powiązane aplikacje).

## 4. Wykorzystanie Allegro API i uprawnienia

| Scope | Funkcja w Sygnavo | Wykorzystanie |
|---|---|---|
| `allegro:api:profile:read` | Połączenie konta | `GET /me`: login konta, pokazywany w Sygnavo jako nazwa połączenia |
| `allegro:api:orders:read` | Zamówienia | `GET /order/checkout-forms`: zamówienia, kupujący, adres dostawy, dane do faktury, pozycje i płatność |
| `allegro:api:sale:offers:read` | Oferty i produkty | `GET /sale/offers`: id, nazwa, sygnatura, cena, stan i status ofert do powiązania z magazynem |
| `allegro:api:sale:offers:write` | Wyślij stan | `PATCH /sale/product-offers/{offerId}` z polem `stock.available`, tylko po kliknięciu użytkownika |

Każde zapytanie ma nagłówek `User-Agent: Sygnavo/1.0 (+https://sygnavo.com/allegro-api)`. Sygnavo przestrzega
limitów: zamówienia pobiera przyrostowo (od ostatniego pobrania), a po odpowiedzi 429 czeka zgodnie z `Retry-After`.

## 5. Dostęp i bezpieczeństwo danych

- Dostęp do Sygnavo: konto użytkownika z hasłem, opcjonalnie logowanie dwuskładnikowe, połączenie wyłącznie HTTPS.
  Integracje może ustawiać tylko użytkownik danej firmy z dostępem do ustawień.
- Tokeny OAuth (access i refresh) oraz klucz aplikacji są przechowywane w bazie **zaszyfrowane** (Fernet,
  AES-128 + HMAC) i nie trafiają do logów.
- **Rozdzielenie klientów:** każde połączenie Allegro należy do jednej firmy w Sygnavo. Tokeny, zamówienia
  i oferty są zapisane z identyfikatorem tej firmy, a każdy adres w programie sprawdza, czy rekord należy do firmy
  zalogowanego użytkownika. Automatyczny test po każdej zmianie sprawdza, że firma A nie widzi danych firmy B
  na żadnym adresie programu.
- Serwery w Unii Europejskiej (Hetzner, Niemcy), kopie zapasowe szyfrowane.

## 6. Status aplikacji i ograniczenia

Sygnavo działa produkcyjnie. Integracja z Allegro jest w pilotażu: używa jej pierwsza grupa klientów.
Przesyłki „Wysyłam z Allegro” nie są jeszcze dostępne. Do Sygnavo trafiają tylko zamówienia opłacone i gotowe
do realizacji (status `READY_FOR_PROCESSING`), zamówienia anulowane są oznaczane jako anulowane.

## 7. Jak uzyskać dostęp do aplikacji

1. Załóż bezpłatne konto firmy na <https://app.sygnavo.com/rejestracja>. Przez 14 dni okresu próbnego dostępne są
   wszystkie moduły, także Integracje. Nie trzeba podawać karty.
2. Zespołowi Allegro możemy też przygotować gotowe konto testowe z przykładowymi produktami w magazynie.
   Napisz na adres z punktu 10.

## 8. Scenariusze weryfikacji

**Połączenie i zamówienia**

1. Zaloguj się w Sygnavo i otwórz **Ustawienia → Integracje**, dodaj **Allegro**.
2. Kliknij **Połącz z Allegro**, zaloguj się kontem sprzedawcy i zatwierdź dostęp.
3. Po powrocie status integracji to „działa”, a w nazwie widać login konta Allegro.
4. Kliknij **Pobierz teraz**. Zamówienia pojawią się w menu **Zamówienia**.

**Oferty i stan magazynowy**

1. W integracji Allegro kliknij **Oferty i produkty → Pobierz oferty**.
2. Oferta z sygnaturą równą kodowi produktu w magazynie łączy się sama. Inną ofertę dodaj do magazynu przyciskiem.
3. Przy powiązanej ofercie kliknij **Wyślij stan** i potwierdź. Liczba sztuk w ofercie zmieni się na stan
   z magazynu Sygnavo.

## 9. Wymagania do weryfikacji

- Konto sprzedawcy Allegro z co najmniej jedną aktywną ofertą (do scenariusza ofert).
- Do scenariusza zamówień: co najmniej jedno opłacone zamówienie na tym koncie.
- Do automatycznego łączenia oferty z produktem: sygnatura oferty (pole „Sygnatura” / `external.id`) taka sama
  jak kod produktu w magazynie Sygnavo.

## 10. Kontakt

ARI ERDMANN WORLDS sp. z o.o., KRS 0001179031, NIP 5552144076.
E-mail w sprawach integracji z Allegro: **info@sygnavo.com**.
