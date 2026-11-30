"""--scal (zalecane): JEDEN wspolny szablon "Faktura cykliczna" ze znacznikiem {stopka} (stopka skrzynki, z ktorej
wysylamy: kazda marka swoja). Szablony "Faktura cykliczna – <skrzynka>" sa usuwane, umowy wskazujace na nie
dostaja wspolny. Jednorazowo, bez wysylki, mozna powtarzac:

    python -m app.mail_seed_templates --scal --firma 5551859956 --firma 5552144076 [--dry-run]

Bez --scal (stary tryb): szablon "Faktura cykliczna" dla kazdej aktywnej skrzynki firmy: tresc domyslnego szablonu faktury cyklicznej
i stopka wzoru A (dane firmy i skrzynki, logo marki). Oznaczony jako domyslny w tej skrzynce. Jednorazowo, bez wysylki.

    python -m app.mail_seed_templates --firma 5551859956 --firma 5552144076 [--wzor A] [--dry-run]

Powtorne uruchomienie niczego nie dubluje (szablon o tej nazwie w skrzynce zostaje bez zmian).
"""
from __future__ import annotations

import argparse
import re
import sys

from sqlalchemy import func, select, update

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


def merge(db, company: Company, dry_run: bool = False) -> list[str]:
    """Jeden szablon faktury cyklicznej z {stopka} zamiast osobnych szablonow per skrzynka."""
    from .mail.service import html_to_text
    from .models import RecurringInvoice
    mail_templates.ensure_defaults(db, company)
    rows = mail_templates.for_kind(db, company, "recurring")
    base = next((t for t in rows if t.account_id is None and t.is_default), None) or \
        next((t for t in rows if t.account_id is None), None)
    out = []
    if base is None:
        return [f"brak wspólnego szablonu faktury cyklicznej (nic nie zmieniam)"]
    if "{stopka}" not in (base.body_html or base.body or ""):
        html = re.sub(r"(<br>)?\{firma\}\s*$", "", mail_templates.body_html(base).rstrip()) + "<br>{stopka}"
        out.append(f"„{base.name}”: dopisuję {{stopka}} na końcu treści")
        if not dry_run:
            base.body_html, base.body = html, html_to_text(html)
    if not base.is_default:
        out.append(f"„{base.name}”: ustawiam jako domyślny")
        if not dry_run:
            db.execute(update(EmailTemplate).where(EmailTemplate.company_id == company.id, EmailTemplate.kind == "recurring",
                                                   EmailTemplate.account_id.is_(None)).values(is_default=False))
            base.is_default = True
    extra = [t for t in rows if t.account_id is not None and t.name.startswith("Faktura cykliczna – ")]
    for t in extra:
        n = db.scalar(select(func.count()).select_from(RecurringInvoice).where(RecurringInvoice.template_id == t.id))
        out.append(f"usuwam „{t.name}” ({t.account.email if t.account else '-'}); umów przepiętych na wspólny: {n}")
        if not dry_run:
            db.execute(update(RecurringInvoice).where(RecurringInvoice.template_id == t.id).values(template_id=base.id))
            db.delete(t)
    if not out:
        out.append("już jeden szablon z {stopka}, nic do zmiany")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--firma", action="append", required=True, help="NIP firmy (mozna kilka razy)")
    ap.add_argument("--wzor", default="A", choices=["A", "B", "C"])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--scal", action="store_true", help="jeden wspolny szablon z {stopka} zamiast szablonow per skrzynka")
    a = ap.parse_args(argv)
    from .db import SessionLocal
    with SessionLocal() as db:
        for nip in a.firma:
            c = db.scalar(select(Company).where(Company.nip == nip.replace("-", "")))
            if c is None:
                print(f"Brak firmy {nip}", file=sys.stderr)
                return 1
            for line in (merge(db, c, a.dry_run) if a.scal else seed(db, c, a.wzor, a.dry_run)):
                print(f"{c.short_name or c.name}: {line}")
        if a.dry_run:
            db.rollback()
        else:
            db.commit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
