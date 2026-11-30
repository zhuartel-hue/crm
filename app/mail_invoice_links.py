"""Kontrola powiazan mail -> faktura (zakladka Korespondencja na fakturze). Tylko baza, nic nie jest wysylane.

    python -m app.mail_invoice_links [--napraw]

Dla kazdego maila z faktura: "(tid N)" w temacie (Firmao) musi wskazywac te fakture (firmao:N), inaczej przepinamy;
bez tid odebrany mail zostaje przy fakturze tylko, gdy jego nadawca jest nabywca faktury (albo mail nie ma kontrahenta),
inaczej odpinamy (zbiezny numer, np. faktura dostawcy). Wyslane przez nas zostaja (np. kopia do ksiegowej). Bez --napraw tylko raport.
"""
from __future__ import annotations

import argparse
import re
import sys

from sqlalchemy import select

from .models import Invoice, MailAccount, MailMessage

TID = re.compile(r"\(tid (\d+)\)")


def check(db, fix: bool = False) -> dict:
    out = {"sprawdzone": 0, "przepiete": 0, "odpiete": 0, "przyklady": []}
    rows = db.execute(select(MailMessage, Invoice, MailAccount.company_id).join(Invoice, Invoice.id == MailMessage.invoice_id)
                      .join(MailAccount, MailAccount.id == MailMessage.account_id)).all()
    by_ref = {r: i for r, i in db.execute(select(Invoice.source_ref, Invoice.id).where(Invoice.source_ref.like("firmao:%")))}
    comp = {i: c for i, c in db.execute(select(Invoice.id, Invoice.company_id))}
    for m, inv, company_id in rows:
        out["sprawdzone"] += 1
        t = TID.search(m.subject or "")
        target = by_ref.get(f"firmao:{t.group(1)}") if t else None
        if target is not None and comp.get(target) != company_id:
            target = None
        if target is not None:
            if target != inv.id:
                out["przepiete"] += 1
                if len(out["przyklady"]) < 20:
                    out["przyklady"].append(f"mail {m.id} „{m.subject}”: {inv.number} -> faktura {target}")
                if fix:
                    m.invoice_id = target
            continue
        if m.direction == "in" and m.contractor_id and inv.contractor_id and m.contractor_id != inv.contractor_id:
            out["odpiete"] += 1
            if len(out["przyklady"]) < 20:
                out["przyklady"].append(f"mail {m.id} „{m.subject}” odpięty od {inv.number} (inny kontrahent)")
            if fix:
                m.invoice_id = None
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--napraw", action="store_true")
    a = ap.parse_args(argv)
    from .db import SessionLocal
    with SessionLocal() as db:
        r = check(db, a.napraw)
        if a.napraw:
            db.commit()
        else:
            db.rollback()
    print(f"Sprawdzone: {r['sprawdzone']}, przepięte: {r['przepiete']}, odpięte: {r['odpiete']}"
          + ("" if a.napraw else " (tylko raport; zapis: --napraw)"))
    for x in r["przyklady"]:
        print(" ", x)
    return 0


if __name__ == "__main__":
    sys.exit(main())
