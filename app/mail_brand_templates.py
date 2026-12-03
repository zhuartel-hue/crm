"""Osobny szablon "Ogólny" dla kazdej skrzynki, z ladnym zakonczeniem w jej marce (wlasciciel 3.12.2026: "szablony powinny
byc inne dla kazdego maila, poniewaz kazdy mail to inna marka").

Zakonczenie to zwykla tresc szablonu (bez osobnej stopki): "Pozdrawiam" i blok wzoru A (pionowa linia; nazwa nadawcy
albo marki skrzynki, firma, kontakt, adres i NIP). Logo tylko, gdy skrzynka ma marke z wlasnym logo albo nazwa nadawcy
skrzynki to nazwa firmy (wtedy logo firmy jest jej logo); inaczej wersja tekstowa, zeby logo jednej marki nie trafilo do
maili innej. Dane tylko z bazy, nic na sztywno.

Skrzynka, ktora ma juz wlasny szablon ogolny, zostaje bez zmian. Wspolny szablon ogolny zostaje (zapasowy), ale ze
zbednym tekstem "Wstaw A" (wpisanym recznie zamiast klikniecia przycisku) jest czyszczony.

    python -m app.mail_brand_templates --firma <NIP> [--dane marki.json] [--dry-run] [--podglad <katalog>]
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


def brand_block(company: Company, acc: MailAccount, d: dict) -> str:
    """Blok wzoru A z danymi marki skrzynki podanymi przy uruchomieniu (ze strony marki): nazwa, haslo, telefon,
    strona, kolor linii. Firma, adres i NIP z bazy. Logo ({logo}) tylko wlasne marki."""
    import html as _h
    e = lambda v: _h.escape(v or "", quote=True)  # noqa: E731
    color = d.get("kolor") or "#1e88e5"
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise SystemExit(f"{acc.email}: kolor musi mieć postać #RRGGBB")
    www = d.get("www") or (acc.email.split("@", 1)[1] if "@" in acc.email else "")
    phone = d.get("telefon") or ""
    dark, grey = "#111827", "#6b7280"
    contact = " · ".join(x for x in (
        f'<a href="tel:{e(phone.replace(" ", ""))}" style="color:{dark};text-decoration:none">{e(phone)}</a>' if phone else "",
        f'<a href="mailto:{e(acc.email)}" style="color:{dark};text-decoration:none">{e(acc.email)}</a>',
        f'<a href="https://{e(www)}" style="color:{color};text-decoration:none">{e(www)}</a>' if www else "") if x)
    addr = ", ".join(x for x in ((company.street or "").strip(), f"{company.postal_code or ''} {company.city or ''}".strip()) if x)
    place = " · ".join(e(x) for x in (company.name, addr, f"NIP {company.nip}" if company.nip else "") if x)
    font = "font-family:Arial,Helvetica,sans-serif;font-size:13px;line-height:1.5;color:" + dark
    logo = LOGO_CELL if has_own_logo(company, acc) else ""
    return (f'<table cellpadding="0" cellspacing="0" style="{font};margin-top:16px"><tr>{logo}'
            f'<td style="border-left:3px solid {color};padding-left:14px;vertical-align:middle">'
            f'<div style="font-size:15px;font-weight:bold">{e(d.get("nazwa") or label(acc))}</div>'
            + (f'<div style="color:{grey};font-size:12px">{e(d["haslo"])}</div>' if d.get("haslo") else "")
            + f'<div>{contact}</div><div style="color:{grey};font-size:12px">{place}</div></td></tr></table>')


def ending_html(company: Company, acc: MailAccount, d: dict | None = None) -> str:
    from . import mail_templates as mt
    if d:
        return "<div>Pozdrawiam</div>" + brand_block(company, acc, d)
    block = mt.footer_presets(company, acc)[0][1]
    if not has_own_logo(company, acc):
        block = block.replace(LOGO_CELL, "")
    return "<div>Pozdrawiam</div>" + block


def body_for(company: Company, acc: MailAccount, d: dict | None = None) -> str:
    return "<div>Dzień dobry,</div><div><br></div><div><br></div><div><br></div>" + ending_html(company, acc, d)


def label(acc: MailAccount) -> str:
    return (acc.brand.name if acc.brand else "") or acc.display_name or acc.email


def run(db, company: Company, data: dict | None = None) -> list[str]:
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
        html = body_for(company, acc, (data or {}).get(acc.email))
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


def previews(db, company: Company, folder: str, data: dict | None = None) -> list[str]:
    """Pliki HTML z podgladem nowego maila z kazdej skrzynki (logo jako szary kwadrat, bo to podglad poza programem)."""
    from . import mail_templates as mt
    os.makedirs(folder, exist_ok=True)
    out = []
    for acc in db.scalars(select(MailAccount).where(MailAccount.company_id == company.id, MailAccount.active)):
        html = mt.render_html(body_for(company, acc, (data or {}).get(acc.email)), mt.context(company)).replace(
            mt.LOGO_MARK, '<div style="width:64px;height:64px;border-radius:6px;background:#e5e7eb;color:#6b7280;'
                          'font:11px Arial;display:flex;align-items:center;justify-content:center;text-align:center">logo marki</div>')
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
    ap.add_argument("--dane", help="plik JSON: {adres skrzynki: {nazwa, haslo, telefon, www, kolor}} ze strony marki")
    ap.add_argument("--podglad", help="katalog na pliki HTML z podgladem (nic nie zapisuje w bazie)")
    a = ap.parse_args(argv)
    from .db import SessionLocal
    with SessionLocal() as db:
        c = db.scalar(select(Company).where(Company.nip == a.firma))
        if c is None:
            print(f"Brak firmy {a.firma}", file=sys.stderr)
            return 1
        data = None
        if a.dane:
            import json
            with open(a.dane) as f:
                data = {k.lower(): v for k, v in json.load(f).items()}
        if a.podglad:
            print("\n".join(previews(db, c, a.podglad, data)))
            return 0
        print("\n".join(run(db, c, data)))
        if a.dry_run:
            db.rollback()
            print("(dry-run: nic nie zapisano)")
        else:
            db.commit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
