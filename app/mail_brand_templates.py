"""Osobny szablon "Ogólny" dla kazdej skrzynki, z ladnym zakonczeniem w jej marce (wlasciciel 3.12.2026: "szablony powinny
byc inne dla kazdego maila, poniewaz kazdy mail to inna marka").

Zakonczenie to zwykla tresc szablonu (bez osobnej stopki): "Pozdrawiam" i blok wzoru A (pionowa linia; nazwa nadawcy
albo marki skrzynki, firma, kontakt, adres i NIP). Logo tylko, gdy skrzynka ma marke z wlasnym logo albo nazwa nadawcy
skrzynki to nazwa firmy (wtedy logo firmy jest jej logo); inaczej wersja tekstowa, zeby logo jednej marki nie trafilo do
maili innej. Dane tylko z bazy, nic na sztywno.

Skrzynka, ktora ma juz wlasny szablon ogolny, zostaje bez zmian. Wspolny szablon ogolny zostaje (zapasowy), ale ze
zbednym tekstem "Wstaw A" (wpisanym recznie zamiast klikniecia przycisku) jest czyszczony.

    python -m app.mail_brand_templates --firma <NIP> [--dry-run] [--podglad <katalog>]
"""
from __future__ import annotations

import argparse
import os
import re
import sys

from sqlalchemy import select, update

from .models import Company, EmailTemplate, MailAccount

LOGO_CELL = '<td style="padding-right:14px;vertical-align:middle">{logo}</td>'
STRAY = re.compile(r"(?:<div>\s*)?Wstaw A(?:\s*</div>)?", re.I)


def has_own_logo(company: Company, acc: MailAccount) -> bool:
    if acc.brand is not None:
        return bool(acc.brand.logo)
    return bool(company.logo) and (acc.display_name or "").strip().lower() == (company.name or "").strip().lower()


def ending_html(company: Company, acc: MailAccount) -> str:
    from . import mail_templates as mt
    block = mt.footer_presets(company, acc)[0][1]
    if not has_own_logo(company, acc):
        block = block.replace(LOGO_CELL, "")
    return "<div>Pozdrawiam</div>" + block


def body_for(company: Company, acc: MailAccount) -> str:
    return "<div>Dzień dobry,</div><div><br></div><div><br></div><div><br></div>" + ending_html(company, acc)


def label(acc: MailAccount) -> str:
    return (acc.brand.name if acc.brand else "") or acc.display_name or acc.email


def run(db, company: Company) -> list[str]:
    from .mail.service import html_to_text
    out = []
    accounts = list(db.scalars(select(MailAccount).where(MailAccount.company_id == company.id, MailAccount.active)
                               .order_by(MailAccount.id)))
    for acc in accounts:
        own = db.scalar(select(EmailTemplate).where(EmailTemplate.company_id == company.id, EmailTemplate.kind == "general",
                                                    EmailTemplate.account_id == acc.id).limit(1))
        if own is not None:
            out.append(f"{acc.email}: ma już własny szablon ogólny „{own.name}”, bez zmian")
            continue
        html = body_for(company, acc)
        db.execute(update(EmailTemplate).where(EmailTemplate.company_id == company.id, EmailTemplate.kind == "general",
                                               EmailTemplate.account_id == acc.id).values(is_default=False))
        t = EmailTemplate(company_id=company.id, kind="general", name=f"Ogólny – {label(acc)}", subject="",
                          body_html=html, body=html_to_text(html), account_id=acc.id, is_default=True)
        db.add(t)
        db.flush()
        out.append(f"{acc.email}: nowy szablon #{t.id} „{t.name}”, domyślny"
                   + ("" if has_own_logo(company, acc) else " (bez logo: skrzynka nie ma własnego logo)"))
    for t in db.scalars(select(EmailTemplate).where(EmailTemplate.company_id == company.id, EmailTemplate.kind == "general",
                                                    EmailTemplate.account_id.is_(None))):
        src = t.body_html or ""
        if STRAY.search(src):
            t.body_html = STRAY.sub("", src)
            t.body = html_to_text(t.body_html)
            out.append(f"#{t.id} „{t.name}” (wspólny): usunięty wpisany ręcznie tekst „Wstaw A”")
    return out or ["firma nie ma aktywnych skrzynek"]


def previews(db, company: Company, folder: str) -> list[str]:
    """Pliki HTML z podgladem nowego maila z kazdej skrzynki (logo jako szary kwadrat, bo to podglad poza programem)."""
    from . import mail_templates as mt
    os.makedirs(folder, exist_ok=True)
    out = []
    for acc in db.scalars(select(MailAccount).where(MailAccount.company_id == company.id, MailAccount.active)):
        html = mt.render_html(body_for(company, acc), mt.context(company)).replace(
            "{logo}", '<div style="width:64px;height:64px;border-radius:6px;background:#e5e7eb;color:#6b7280;'
                      'font:11px Arial;display:flex;align-items:center;justify-content:center">logo</div>')
        html = html.replace(mt.LOGO_MARK, "")
        path = os.path.join(folder, f"{acc.email.replace('@', '_at_')}.html")
        with open(path, "w") as f:
            f.write('<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">'
                    '<body style="margin:0;background:#f3f4f6"><div style="max-width:720px;margin:0 auto;background:#fff;'
                    'padding:14px 18px;font:12px Arial;color:#6b7280;border-bottom:1px solid #e5e7eb">Od: '
                    f'{acc.display_name or ""} &lt;{acc.email}&gt;</div><div style="max-width:720px;margin:0 auto;'
                    'background:#fff;padding:18px;font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.5;'
                    f'color:#111827">{html}</div></body>')
        out.append(path)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--firma", required=True, help="NIP firmy")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--podglad", help="katalog na pliki HTML z podgladem (nic nie zapisuje w bazie)")
    a = ap.parse_args(argv)
    from .db import SessionLocal
    with SessionLocal() as db:
        c = db.scalar(select(Company).where(Company.nip == a.firma))
        if c is None:
            print(f"Brak firmy {a.firma}", file=sys.stderr)
            return 1
        if a.podglad:
            print("\n".join(previews(db, c, a.podglad)))
            return 0
        print("\n".join(run(db, c)))
        if a.dry_run:
            db.rollback()
            print("(dry-run: nic nie zapisano)")
        else:
            db.commit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
