# Jak odzyskać konto właściciela, gdy nic nie działa?
Moduł: użytkownicy · Aktualizacja: 2026-11-29
Dla klientów: nie (procedura obsługi Sygnavo)

Kolejność, od najprostszego:
1. **Nie pamiętam hasła** na stronie logowania. Link przychodzi na e-mail konta i na zapasowy e-mail.
   Maile systemowe wychodzą ze skrzynki **info@sygnavo.com** (ustawienie `SYSTEM_MAIL_FROM`), podłączonej
   w Poczcie dowolnej firmy. Bez niej linki nie wychodzą.
2. **Kod zapasowy** zamiast kodu z telefonu (plik `sygnavo-kody-zapasowe.txt` pobrany przy włączaniu 2FA).
3. **Drugi właściciel** w tej samej organizacji: System → Użytkownicy → nowe hasło / Wyłącz 2FA.
4. **Panel Sygnavo → firma klienta → Użytkownicy** (obsługa Sygnavo, dla każdego klienta): wyślij link,
   ustaw hasło tymczasowe (pokazane raz) albo wyłącz 2FA. Wymaga 2FA na koncie operatora, jego kodu i powodu.
   Wpis trafia do dziennika operatora i klienta, osoba dostaje e-mail.
5. **Komenda awaryjna na serwerze** (wymaga klucza SSH do serwera, z iMaca):

```
ssh sygnavo-1 'bash /opt/sygnavo-serwer/konto-awaryjne.sh lista'
ssh sygnavo-1 'bash /opt/sygnavo-serwer/konto-awaryjne.sh haslo <e-mail>'
ssh sygnavo-1 'bash /opt/sygnavo-serwer/konto-awaryjne.sh wylacz-2fa <e-mail>'
ssh sygnavo-1 'bash /opt/sygnavo-serwer/konto-awaryjne.sh odblokuj <e-mail>'
```

`lista` pokazuje konta właścicieli (login, e-mail, zapasowy e-mail, 2FA, blokada). `haslo` wypisuje raz
nowe hasło tymczasowe; przy logowaniu program każe ustawić własne. Każda zmiana trafia do Dziennika zdarzeń.

Gdzie są dane dostępowe: hasło do programu w `~/Documents/AI/crm-dostep.txt` na iMacu, klucz SSH do
serwera w `~/.ssh` na iMacu, hasło kopii zapasowych w `~/Documents/AI/sygnavo-restic-haslo.txt`.
Gdy padnie też iMac: konsola Hetzner (Rescue) daje dostęp do serwera bez klucza SSH.
