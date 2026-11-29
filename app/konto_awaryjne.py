"""Awaryjny dostep do konta, gdy nie dziala nic w przegladarce (zgubione haslo, telefon i kody zapasowe).

Uruchamiane tylko na serwerze, przez osobe z dostepem SSH (to jest zabezpieczenie: kto ma serwer, ma baze).
Instrukcja: docs/wiedza/moduly/odzyskiwanie-dostepu.md

    python -m app.konto_awaryjne lista                 # wlasciciele: login, e-mail, 2FA, blokada
    python -m app.konto_awaryjne haslo <e-mail>        # nowe haslo tymczasowe (wypisane raz), zdejmuje blokade
    python -m app.konto_awaryjne wylacz-2fa <e-mail>   # wylacza 2FA i kody zapasowe
    python -m app.konto_awaryjne odblokuj <e-mail>     # zdejmuje blokade po 5 zlych probach

Kazda zmiana trafia do Dziennika zdarzen. Nowe haslo trzeba zmienic przy pierwszym logowaniu.
"""
from __future__ import annotations

import secrets
import sys

from sqlalchemy import select

from . import password as pw
from .db import SessionLocal
from .models import Organisation, User
from .services import audit

ACTOR = "serwer (konto_awaryjne)"
_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _find(db, login: str) -> User | None:
    from .users import _by_login

    return _by_login(db, login)


def _lista(db) -> int:
    rows = db.scalars(select(User).where(User.role == "wlasciciel").order_by(User.organisation_id, User.id)).all()
    for u in rows:
        org = db.get(Organisation, u.organisation_id)
        print(f"#{u.id}  {u.login}  e-mail: {u.email or '-'}  zapasowy: {u.recovery_email or '-'}  "
              f"2FA: {'tak' if u.totp_secret_enc else 'nie'}  aktywny: {'tak' if u.active else 'nie'}  "
              f"blokada: {u.locked_until or '-'}  organizacja: {org.name if org else '?'} (#{u.organisation_id})")
    if not rows:
        print("Brak kont właścicieli.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] not in ("lista", "haslo", "wylacz-2fa", "odblokuj") or (args[0] != "lista" and len(args) < 2):
        print(__doc__)
        return 2
    cmd = args[0]
    with SessionLocal() as db:
        if cmd == "lista":
            return _lista(db)
        user = _find(db, args[1])
        if user is None:
            print(f"Nie ma konta {args[1]}. Sprawdź: python -m app.konto_awaryjne lista")
            return 1
        user.failed_logins, user.locked_until = 0, None
        if cmd == "haslo":
            new = "".join(secrets.choice(_ALPHABET) for _ in range(16))
            user.password_hash = pw.hash_password(new)
            user.must_change_password = True
            user.reset_nonce, user.reset_expires, user.reset_mail_pending = "", None, False
            audit(db, ACTOR, "user.password", f"Awaryjnie nadano hasło tymczasowe: {user.login}")
            db.commit()
            print(f"Konto: {user.login}\nNowe hasło: {new}\n"
                  "Zaloguj się nim i od razu ustaw własne. Hasła nie zapisujemy nigdzie indziej.")
            if user.totp_secret_enc:
                print("Uwaga: 2FA nadal włączona. Bez telefonu i kodów: python -m app.konto_awaryjne wylacz-2fa "
                      + user.login)
        elif cmd == "wylacz-2fa":
            user.totp_secret_enc, user.recovery_codes = "", ""
            audit(db, ACTOR, "user.2fa", f"Awaryjnie wyłączono weryfikację dwuetapową: {user.login}")
            db.commit()
            print(f"Weryfikacja dwuetapowa wyłączona: {user.login}. Po zalogowaniu włącz ją ponownie w Konto.")
        else:
            audit(db, ACTOR, "user.unlock", f"Awaryjnie zdjęto blokadę logowania: {user.login}")
            db.commit()
            print(f"Blokada zdjęta: {user.login}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
