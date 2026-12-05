# SMS do klientów
Aktualizacja: 2026-12-05

SMS z karty kontrahenta (sekcja **SMS**), a w przyszłości także automatyczne przypomnienia o wizytach.

## Włączenie (raz, 1 minuta)
1. Menu **System → SMS** (adres `/ustawienia/sms`). Moduł jest od planu Firma.
2. **Nazwa nadawcy**: to, co klient zobaczy jako nadawcę, np. `SalonAnna`. Do 11 znaków: litery bez polskich znaków,
   cyfry, spacja, kropka, myślnik. Musi zawierać literę.
3. **Zapisz**, potem **Wyślij test** na swój numer.

Nie zakładasz konta u operatora i nie podpisujesz z nim umowy. SMS-y wychodzą z konta Sygnavo (operator JustSend),
a opłata za nie jest w rozliczeniu z Sygnavo: 0,19 zł netto za każdy wysłany SMS (każdą część dłuższej wiadomości).

## Własne konto u dostawcy SMS (opcja)
Jeśli masz już konto u **SMSAPI**, **SerwerSMS.pl** albo **JustSend** (np. używałeś go w innym programie), możesz
wysyłać z niego zamiast z konta Sygnavo:
1. **System → SMS → Skąd wysyłać: Z mojego konta u dostawcy SMS**.
2. Wybierz dostawcę i wklej klucz z jego panelu:
   - SMSAPI: **token API (OAuth)**, panel SMSAPI → Ustawienia API → Tokeny API → Generuj token, uprawnienia SMS
     i Profil. Token jest widoczny tylko raz, skopiuj go od razu.
   - SerwerSMS.pl: **token API**, panel klienta → Ustawienia interfejsów → HTTPS API → Tokeny API.
   - JustSend: **klucz App-Key** z panelu JustSend.
3. **Nazwa nadawcy** musi być wcześniej dodana i zatwierdzona w panelu dostawcy (tak samo napisana).
4. **Zapisz**: Sygnavo sprawdzi połączenie i pokaże saldo konta. Potem **Wyślij test** na swój numer.

Za SMS-y płacisz wtedy bezpośrednio dostawcy według jego cennika, Sygnavo nic do nich nie dolicza. Klucz jest
zapisany zaszyfrowany i nie pokazuje się na ekranie (widać tylko jego początek i koniec). Powrót do konta Sygnavo:
zaznacz **Z konta SMS Sygnavo** i kliknij **Zapisz**.

## Długość SMS-a
- Bez polskich liter: 160 znaków w jednym SMS-ie, dłuższy dzieli się na części po 153 znaki.
- Z polskimi literami (ą, ę, ł…): 70 znaków w jednym SMS-ie, dłuższy po 67 znaków. Każda część to osobny SMS.
- Najwyżej 640 znaków w jednej wiadomości.

## Statusy
- **czeka na bramkę SMS**: SMS nie jest jeszcze włączony w System → SMS albo nie ma go w planie firmy.
- **wysłany**: operator przyjął SMS. **doręczony / niedoręczony**: odpowiedź telefonu odbiorcy, zwykle w ciągu kilku
  minut (Sygnavo sprawdza co 5 minut przez 48 godzin).
- **błąd**: SMS nie wyszedł. Powód widać po najechaniu na status, np. błędny numer albo odbiorca wypisał się z SMS-ów.
- **wysłany (test)**: tylko na panelu testowym; nic naprawdę nie wyszło.

## Zgody
SMS-y reklamowe (promocje, oferty) wysyłaj tylko do osób, które wcześniej się na nie zgodziły. Tego wymaga prawo
i regulamin operatora SMS.
