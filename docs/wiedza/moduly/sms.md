# SMS do klientów
Aktualizacja: 2026-12-04

SMS z karty kontrahenta (sekcja **SMS**), a w przyszłości także automatyczne przypomnienia o wizytach.

## Włączenie (raz, 1 minuta)
1. Menu **System → SMS** (adres `/ustawienia/sms`). Moduł jest od planu Firma.
2. **Nazwa nadawcy**: to, co klient zobaczy jako nadawcę, np. `SalonAnna`. Do 11 znaków: litery bez polskich znaków,
   cyfry, spacja, kropka, myślnik. Musi zawierać literę.
3. **Zapisz**, potem **Wyślij test** na swój numer.

Nie zakładasz konta u operatora i nie podpisujesz z nim umowy. SMS-y wychodzą z konta Sygnavo (operator JustSend),
a opłata za nie jest w rozliczeniu z Sygnavo: 0,19 zł netto za każdy wysłany SMS (każdą część dłuższej wiadomości).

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
