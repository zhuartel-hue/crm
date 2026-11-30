"""Pelna historia skrzynki z serwera poczty (IMAP), jednorazowo i tylko do odczytu.

    python -m app.mail_backfill info@ipkam.pl --firma 5551859956 [--partia 300] [--dry-run]

Po co: zwykla synchronizacja bierze tylko ostatnie dni. Tu przechodzimy wszystkie wiadomosci z Odebranych
i Wyslanych (od najstarszych), a mail, ktory juz jest z historii Firmao, dostaje tresc i zalaczniki
(app/mail/service.store laczy je po nadawcy, temacie i czasie), wiec nic sie nie dubluje.

Tylko odczyt: folder otwierany jako readonly, wiadomosci pobierane BODY.PEEK (nie zmienia sie "przeczytane"),
nic nie jest wysylane ani usuwane. Skrzynka moze zostac nieaktywna (archiwum): komenda dziala niezaleznie od tego.
Postep jest zapisywany w sync_state["backfill"], wiec przerwana komende mozna uruchomic ponownie.
"""
from __future__ import annotations

import argparse
import json
import re
import sys

from sqlalchemy import select

from .mail import service as mail
from .models import Company, MailAccount


def _uids(m, folder: str) -> tuple[str, list[int]]:
    typ, _ = m.select(mail._quote(folder), readonly=True)
    if typ != "OK":
        return "", []
    _, data = m.response("UIDVALIDITY")
    v = data[0] if data else None
    validity = v.decode() if isinstance(v, bytes) else str(v or "")
    typ, data = m.uid("SEARCH", None, "ALL")
    return validity, sorted(int(x) for x in (data[0].split() if typ == "OK" and data and data[0] else []))


def backfill(db, acc: MailAccount, batch: int = 300, commit: bool = True, log=print) -> dict:
    out = {"pobrane": 0, "uzupelnione_z_firmao": 0, "nowe": 0, "pominiete": 0}
    state = mail._state(acc)
    done = state.setdefault("backfill", {})
    m = mail.connect_imap(acc)
    try:
        folders = [("INBOX", "in")]
        sent = mail.sent_folder(m)
        if sent:
            folders.append((sent, "out"))
        aliases = mail.sibling_aliases(db, acc)
        for folder, direction in folders:
            validity, uids = _uids(m, folder)
            st = done.get(folder) or {}
            last = int(st.get("last") or 0) if st.get("validity") == validity else 0
            todo = [u for u in uids if u > last]
            log(f"{folder}: {len(uids)} wiadomości na serwerze, do przejścia {len(todo)}")
            for n, uid in enumerate(todo, 1):
                typ, data = m.uid("FETCH", str(uid), "(FLAGS BODY.PEEK[])")
                raw = flags = None
                for item in data or []:
                    if isinstance(item, tuple) and len(item) >= 2:
                        flags, raw = item[0], item[1]
                        break
                last = uid
                if typ != "OK" or raw is None:
                    out["pominiete"] += 1
                    continue
                out["pobrane"] += 1
                msg = mail.store(db, acc, raw, folder, uid, direction, seen=b"\\Seen" in (flags or b""),
                                 aliases=aliases)
                if msg is None:
                    out["pominiete"] += 1
                elif msg.folder == "firmao":
                    out["uzupelnione_z_firmao"] += 1
                else:
                    out["nowe"] += 1
                if n % batch == 0 or n == len(todo):
                    done[folder] = {"validity": validity, "last": last}
                    acc.sync_state = json.dumps(state)
                    db.commit() if commit else db.flush()
                    log(f"  {folder}: {n}/{len(todo)} {out}")
            done[folder] = {"validity": validity, "last": last}
            acc.sync_state = json.dumps(state)
    finally:
        try:
            m.logout()
        except Exception:  # noqa: BLE001
            pass
    db.flush()
    return out


def main(argv=None) -> int:
    from .db import SessionLocal

    ap = argparse.ArgumentParser(prog="python -m app.mail_backfill")
    ap.add_argument("adres", help="adres skrzynki w Sygnavo, np. info@ipkam.pl")
    ap.add_argument("--firma", required=True, help="NIP firmy w Sygnavo")
    ap.add_argument("--partia", type=int, default=300)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    nip = re.sub(r"\D", "", a.firma)
    with SessionLocal() as db:
        company = db.scalar(select(Company).where(Company.nip == nip))
        acc = company and db.scalar(select(MailAccount).where(MailAccount.company_id == company.id,
                                                              MailAccount.email == a.adres.strip().lower()))
        if acc is None:
            print(f"Nie ma skrzynki {a.adres} w firmie {nip}.", file=sys.stderr)
            return 2
        if not acc.imap_host or not acc.password_enc:
            print("Skrzynka nie ma serwera IMAP albo hasła (Poczta → Skrzynki).", file=sys.stderr)
            return 2
        try:
            out = backfill(db, acc, a.partia, commit=not a.dry_run)
        except mail.MailError as e:
            db.rollback()
            print(str(e), file=sys.stderr)
            return 2
        print(f"Wynik: {out}")
        if a.dry_run:
            db.rollback()
            print("PROBA: nic nie zapisano.")
        else:
            db.commit()
            print("Zapisano.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
