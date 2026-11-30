"""Szablon "Faktura cykliczna" dla kazdej aktywnej skrzynki firmy: tresc domyslnego szablonu faktury cyklicznej
i stopka wzoru A (dane firmy i skrzynki, logo marki). Oznaczony jako domyslny w tej skrzynce. Jednorazowo, bez wysylki.

    python -m app.mail_seed_templates --firma 5551859956 --firma 5552144076 [--wzor A] [--dry-run]

Powtorne uruchomienie niczego nie dubluje (szablon o tej nazwie w skrzynce zostaje bez zmian).
"""
from __future__ import annotations

import argparse
import re
import sys

from sqlalchemy import select, update

from . import mail_templates
from .models import Company, EmailTemplate, MailAccount


def seed(db, company: Company, variant: str = "A", dry_run: bool = False) -> list[str]:
    mail_templates.ensure_defaults(db, company)
    base = next((t for t in mail_templates.for_kind(db, company, "recurring") if t.account_id is None), None)
    subject = base.subject if base else "{rodzaj} {numer} – {firma}"
    body = mail_templates.body_html(base) if base else "Dzień dobry,<br><br>w załączniku {rodzaj_b} {numer}.<br><br>Pozdrawiam"
    out = []
    idx = "ABC".index(variant.upper())
    for acc in db.scalars(select(MailAccount).where(MailAccount.company_id == company.id, MailAccount.active)
                          .order_by(MailAccount.id)):
        label = (acc.brand.name if acc.brand else "") or acc.display_name or acc.email
        name = f"Faktura cykliczna – {label}"[:120]
        if db.scalar(select(EmailTemplate).where(EmailTemplate.company_id == company.id, EmailTemplate.account_id == acc.id,
                                                 EmailTemplate.name == name)):
            out.append(f"{acc.email}: jest już „{name}”")
            continue
        footer = mail_templates.footer_presets(company, acc)[idx][1]
        # nazwa firmy jest w stopce, wiec bez powtorzonego "{firma}" pod "Pozdrawiam"
        html = re.sub(r"(<br>)?\{firma\}\s*$", "", body.rstrip()) + footer
        out.append(f"{acc.email}: nowy „{name}” (domyślny w skrzynce)")
        if dry_run:
            continue
        db.execute(update(EmailTemplate).where(EmailTemplate.company_id == company.id, EmailTemplate.kind == "recurring",
                                               EmailTemplate.account_id == acc.id).values(is_default=False))
        from .mail.service import html_to_text
        db.add(EmailTemplate(company_id=company.id, kind="recurring", name=name, subject=subject, body_html=html,
                             body=html_to_text(html), is_default=True, account_id=acc.id))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--firma", action="append", required=True, help="NIP firmy (mozna kilka razy)")
    ap.add_argument("--wzor", default="A", choices=["A", "B", "C"])
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    from .db import SessionLocal
    with SessionLocal() as db:
        for nip in a.firma:
            c = db.scalar(select(Company).where(Company.nip == nip.replace("-", "")))
            if c is None:
                print(f"Brak firmy {nip}", file=sys.stderr)
                return 1
            for line in seed(db, c, a.wzor, a.dry_run):
                print(f"{c.short_name or c.name}: {line}")
        if a.dry_run:
            db.rollback()
        else:
            db.commit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
