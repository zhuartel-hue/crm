# Odzyskiwanie dostępu do konta
Aktualizacja: 2026-11-29 · wersja: migracja 0111

## Do czego służy
Zabezpieczenie na wypadek, gdy zapomnisz hasła albo zgubisz telefon z aplikacją do kodów.
Działa dla każdego użytkownika każdej firmy, nie tylko dla właściciela.

## Zapomniałem hasła
1. Na stronie logowania kliknij **Nie pamiętam hasła**.
2. Wpisz e-mail, którym się logujesz, i kliknij **Wyślij link**.
3. Otwórz e-mail „Sygnavo: zmiana hasła” i kliknij link. Działa jeden raz, przez 30 minut.
4. Wpisz nowe hasło (co najmniej 10 znaków) dwa razy i zaloguj się nim.

Link przychodzi na adres konta (login) i na **zapasowy e-mail**, jeśli go ustawisz w **Konto → Odzyskiwanie
dostępu**. Warto wpisać tam adres prywatny, inny niż firmowy: gdy firmowa skrzynka nie działa, link i tak dojdzie.

Zmiana hasła linkiem nie wyłącza weryfikacji dwuetapowej. Jeśli ją masz, przy logowaniu nadal podasz kod
z telefonu albo kod zapasowy. Dzięki temu ktoś, kto przejmie Twoją skrzynkę, nie wejdzie sam do Sygnavo.

## Weryfikacja dwuetapowa i kody zapasowe
Każdy użytkownik może sam włączyć weryfikację dwuetapową w **Konto → Weryfikacja dwuetapowa**
(aplikacja Google Authenticator, Microsoft Authenticator, 1Password itp.).

Zaraz po włączeniu program pokazuje **10 kodów zapasowych** (np. `abcde-23456`). Pokazuje je tylko raz:
kliknij **Pobierz kody (.txt)** i trzymaj plik w bezpiecznym miejscu (menedżer haseł, wydruk w sejfie),
nie w tym samym telefonie co aplikacja do kodów.

- Zgubiłeś telefon: przy logowaniu kliknij **Nie masz telefonu? Użyj kodu zapasowego** i wpisz jeden kod.
  Każdy kod działa raz. Potem w Konto wyłącz i włącz weryfikację na nowym telefonie.
- W Konto widać, ile kodów zostało. **Nowe kody zapasowe** (wymaga kodu z telefonu) tworzy nowy komplet,
  a stare przestają działać.

## Nie mam ani telefonu, ani kodów
- Pracownik: właściciel firmy wyłącza mu weryfikację w **System → Użytkownicy** („Wyłącz 2FA”) i może
  ustawić nowe hasło.
- Właściciel: jeśli w firmie jest drugi właściciel, on robi to samo. Jeśli nie, pomaga obsługa Sygnavo.

## Najczęstsze pytania
- **E-mail z linkiem nie przyszedł.** Sprawdź spam. Po 2 minutach możesz poprosić o nowy link. Link idzie
  tylko na adresy zapisane w koncie.
- **Czy link zdradza, że konto istnieje?** Nie. Strona odpowiada tak samo dla każdego adresu.
- **Panel testowy.** Tam maile nie wychodzą, więc link nie przyjdzie. Hasło zmieniasz w prawdziwym programie.
