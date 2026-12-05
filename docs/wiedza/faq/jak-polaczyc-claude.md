# Jak połączyć Claude z Sygnavo i co Claude wtedy widzi?
Moduł: api · Aktualizacja: 2026-12-05

Połączenie z Claude jest w planie Biznes, a w planach Firma i Handel jako dodatek (moduł „API i połączenie
z Claude”). Zakładka **Ustawienia → Dostęp dla Claude** pokazuje adres do wpisania w Claude.

Krok po kroku:
1. W Claude: **Ustawienia → Konektory → Dodaj własny konektor**, nazwa „Sygnavo”, adres
   `https://app.sygnavo.com/mcp`, potem **Połącz**.
2. Otwiera się strona logowania Sygnavo. Logujesz się swoim loginem i hasłem (i kodem, jeśli masz
   weryfikację dwuetapową).
3. Strona zgody pokazuje, do których firm Claude dostanie dostęp: tylko firmy Twojej organizacji.
   Zaznaczasz, co Claude może robić: odczyt (faktury, kontrahenci, produkty, auta, poczta), zmiany (szkice,
   nowi kontrahenci, płatności) i wystawianie (numer faktury, wysyłka do KSeF, wysyłka maili).
4. Klikasz **Zezwól** i wracasz do Claude. Połączenie widać w zakładce Dostęp dla Claude.

Najczęstsze pytania:
- **Czy Claude zobaczy dane innych firm z Sygnavo?** Nie. Połączenie jest przypięte do Twojej organizacji;
  każde zapytanie jest ograniczone do jej firm.
- **Kto może połączyć Claude?** Tylko właściciel konta. Recepcja, handlowiec, księgowość i magazyn nie mogą
  zatwierdzić połączenia ani utworzyć klucza API.
- **Jak odłączyć?** Zakładka Dostęp dla Claude → **Cofnij**. Dostęp znika od razu.
- **Nie mam zakładki albo Claude pisze, że połączenie nie jest w planie.** Zmień plan w Ustawienia → Plan
  i płatność albo napisz do nas.
- **Wyłączyłem konto osoby, która odeszła.** Połączenia zatwierdzone przez właściciela działają dalej,
  bo należą do organizacji; cofnij je w zakładce Dostęp dla Claude, jeśli trzeba.
