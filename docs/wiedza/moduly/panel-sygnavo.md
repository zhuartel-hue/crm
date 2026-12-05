# Panel Sygnavo (obsługa klientów abonamentu)

Dla klientów: nie (strona tylko dla właściciela Sygnavo; nie publikujemy w pomocy).

Strona tylko dla właściciela Sygnavo (`/operator`, link „Panel Sygnavo” w menu). Klienci jej nie widzą (dostają 404).

## Dwie role, dwa miejsca
- **Twoje firmy** (praca na co dzień): faktury, poczta, magazyn itd. w zwykłym menu. W Panelu Sygnavo Twoje konto
  (plan „Wewnętrzny”) jest osobno, na dole listy, z dopiskiem „Twoje własne konto, nie klient”.
- **Klienci Sygnavo** (sprzedaż programu): lista na górze Panelu Sygnavo.

## Lista klientów (5.12.2026)
- Kafelki: liczba klientów, płacący, na okresie próbnym, ile płacą razem miesięcznie netto, ilu czeka na aktywację.
- Wyszukiwarka: fragment nazwy, NIP-u albo loginu, bez wielkich liter i polskich znaków; lista podpowiedzi i tabela
  filtrują się w trakcie pisania (wspólny komponent).
- Kolumny: klient (NIP, od kiedy), plan, płatność (próbny do / opłacony do / darmowy / nieopłacony / zablokowany),
  ile płaci miesięcznie netto (cena planu × płatne konta + Pracownicy + Recepcja; na okresie próbnym 0 zł i kwota
  po okresie), osoby, funkcje dodatkowe włączone ręcznie, ostatnie logowanie.
- „Zarejestrowani, jeszcze nieaktywni”: rejestracje, w których nikt nie kliknął linku z e-maila (znikają po 7 dniach).

## Strona klienta (klik w wiersz)
„← Wróć” do listy, a pod spodem: Plan i dostęp (plan, blokada, pakiet odczytów AI), **Funkcje dodatkowe** (spoza planu:
włącz to, co klient chce lub dokupił), **W planie** (funkcje w cenie; wyłącz, gdy klient ich nie chce, „jak w planie”
cofa ręczne ustawienie), Osoby z dostępem (przywracanie dostępu z kodem 2FA), Funkcje próbne, usunięcie firmy z rejestracji.
Każda zmiana wraca na tę samą stronę, w to samo miejsce, z komunikatem.

## Klient bez opłat (tester), 5.12.2026
Na stronie klienta w „Plan i dostęp” pole **Nie płaci (tester)**. Zaznaczone: klient ma swój plan i dodatki bez opłat,
na liście ma plakietkę „bez opłat” i 0 zł, nie kupuje sam planu ani dodatków (Ustawienia → Plan i płatność pokazuje
„bez opłat”), nie dostaje przypomnień o końcu okresu próbnego (czekające stają się nieaktualne). Zaznaczenie w okresie
próbnym kończy okres próbny i zostawia plan, który klient miał (wybrany przy rejestracji). Odznaczenie: od tego dnia
klient płaci za plan; widzi go do opłacenia w Ustawienia → Plan i płatność, a na liście ma „nieopłacony”, dopóki
nie zapłaci. Każda zmiana jest w dzienniku Sygnavo. Znacznik: klucz `bez_oplat` w Organisation.features.
