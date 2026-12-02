"""Stopka i podpis tylko w tresci szablonu (wlasciciel 2.12.2026: "wole aby stopki nie bylo w mailach... wszystko mozna
zrobic w szablonie samym").

Dla szablonow ze starymi znacznikami {stopka} (stopka skrzynki) i {podpis} (podpis osoby) wpisuje ich tresc do szablonu
jako zwykly tekst: logo zostaje znacznikiem {logo}, reszta (Pozdrawiam, osoba, nazwa, adres, kontakt) widac i mozna
poprawic w edytorze. Klient dostaje ten sam mail co przed zmiana: narzedzie porownuje wyglad przed i po i przy roznicy
nic nie zmienia. Potem usuwa podpisy osob (szablony rodzaju "podpis"), do ktorych nic juz nie prowadzi.

Szablon wspolny ("wszystkie skrzynki") dostaje dane jednej skrzynki: tej, z ktorej wysylaja go umowy cykliczne, jedynej
skrzynki firmy albo podanej w --skrzynka; od teraz jest przypisany do tej skrzynki (inne skrzynki = inne marki).

    python -m app.mail_footers --firma <NIP> [--skrzynka <id>] [--dry-run]
"""
from __future__ import annotations

import argparse
import re
import sys

from sqlalchemy import func, select, update

from .models import Company, EmailTemplate, MailAccount, RecurringInvoice

OLD = ("{stopka}", "{podpis}")


def _has_old(t: EmailTemplate) -> bool:
    return any(m in (t.body_html or "") or m in (t.body or "") for m in OLD)


def _account_for(db, t: EmailTemplate, accounts: list[MailAccount], skrzynka: int | None):
    if t.account_id:
        return next((a for a in accounts if a.id == t.account_id), None), "skrzynka szablonu"
    used = {r.mail_account_id for r in db.scalars(select(RecurringInvoice).where(
        RecurringInvoice.template_id == t.id, RecurringInvoice.company_id == t.company_id, RecurringInvoice.active))}
    if used:
        # Umowa bez skrzynki wysyla z pierwszej aktywnej skrzynki firmy (recurring._send).
        first_active = next((a.id for a in accounts if a.active), None)
        ids = {u or first_active for u in used}
        if len(ids) == 1:
            return next((a for a in accounts if a.id in ids), None), "skrzynka umów cyklicznych"
        return None, "umowy wysyłają ten szablon z kilku skrzynek"
    if len(accounts) == 1:
        return accounts[0], "jedyna skrzynka firmy"
    if skrzynka:
        return next((a for a in accounts if a.id == skrzynka), None), "--skrzynka"
    return None, "szablon wspólny, firma ma kilka skrzynek: podaj --skrzynka"


def _view(company, t_html: str, t_text: str, footer, acc) -> str:
    """Tekst maila, jaki dostaje klient (przykladowe dane, przycisk Zaplac), do porownania przed i po."""
    from . import mail_templates as mt
    from .mail.service import html_to_text
    from .online_pay import service as online_pay
    ctx = mt.context(company)
    mt.with_account(ctx, company, acc)
    mt.with_footer(ctx, footer)
    url = "https://example.test/zaplac/x"
    if t_html:
        out = html_to_text(online_pay.insert_into_html(mt.render_html(t_html, ctx), url))
    else:
        out = mt.render(t_text, ctx)
    return re.sub(r"\s+", " ", out.replace(mt.LOGO_MARK, "[logo]")).strip()


def inline(db, company: Company, skrzynka: int | None = None) -> tuple[list[str], bool]:
    """Wpisuje tresc {stopka}/{podpis} do szablonow firmy. Zwraca (opis, czy wszystko przepisane)."""
    from . import mail_templates as mt
    from .mail.service import clean_html, html_to_text
    out, ok = [], True
    # Wszystkie skrzynki firmy (takze nieaktywne, np. na panelu testowym): to jednorazowe przepisanie tresci.
    accounts = list(db.scalars(select(MailAccount).where(MailAccount.company_id == company.id).order_by(MailAccount.id)))
    rows = list(db.scalars(select(EmailTemplate).where(EmailTemplate.company_id == company.id, EmailTemplate.kind != "podpis")
                           .order_by(EmailTemplate.id)))
    for t in rows:
        if not _has_old(t):
            continue
        acc, why = _account_for(db, t, accounts, skrzynka)
        if acc is None:
            out.append(f"#{t.id} „{t.name}”: POMIJAM ({why})")
            ok = False
            continue
        footer = t.footer if t.footer is not None and t.footer.kind == "podpis" and t.footer.company_id == company.id else None
        stopka_html = mt.footer_presets(company, acc)[0][1]  # {logo} zostaje znacznikiem: logo marki skrzynki przy wysylce
        podpis_html = mt.body_html(footer).replace("{stopka}", stopka_html) if footer is not None else ""
        before = _view(company, t.body_html, t.body, footer, acc)
        if t.body_html:
            new_html = clean_html(t.body_html.replace("{podpis}", podpis_html).replace("{stopka}", stopka_html))
            new_text = html_to_text(new_html)
        else:
            stopka_txt = html_to_text(stopka_html)
            podpis_txt = html_to_text(podpis_html) if footer is not None else ""
            new_html, new_text = "", t.body.replace("{podpis}", podpis_txt).replace("{stopka}", stopka_txt)
        after = _view(company, new_html, new_text, None, acc)
        if before != after:
            out.append(f"#{t.id} „{t.name}”: POMIJAM, mail wyglądałby inaczej:\n  przed: {before[-300:]}\n  po:    {after[-300:]}")
            ok = False
            continue
        t.body_html, t.body, t.footer_id = new_html, new_text, None
        note = ""
        if t.account_id is None and len(accounts) > 1:
            t.account_id = acc.id
            same = (EmailTemplate.company_id == company.id, EmailTemplate.kind == t.kind, EmailTemplate.account_id == acc.id,
                    EmailTemplate.id != t.id, EmailTemplate.is_default)
            if t.is_default and db.scalar(select(func.count()).select_from(EmailTemplate).where(*same)):
                t.is_default = False
                note = "; skrzynka ma już swój domyślny, ten nie jest domyślny"
            note = f"; przypisany do skrzynki {acc.email}" + note
        out.append(f"#{t.id} „{t.name}”: wpisane ({why}: {acc.email}){note}")
    db.flush()
    for f in db.scalars(select(EmailTemplate).where(EmailTemplate.company_id == company.id, EmailTemplate.kind == "podpis")):
        if db.scalar(select(func.count()).select_from(EmailTemplate).where(EmailTemplate.footer_id == f.id)):
            out.append(f"#{f.id} „{f.name}”: zostaje, używa go jeszcze szablon")
            ok = False
            continue
        db.execute(update(RecurringInvoice).where(RecurringInvoice.template_id == f.id).values(template_id=None))
        db.delete(f)
        out.append(f"#{f.id} „{f.name}”: usunięty (treść jest już w szablonach)")
    for a in db.scalars(select(MailAccount).where(MailAccount.company_id == company.id)):
        if (a.signature or "").strip():
            out.append(f"skrzynka {a.email}: ma stary podpis skrzynki, NIE jest już doklejany; wpisz go do jej szablonów:\n"
                       f"  {a.signature.strip()[:300]}")
            ok = False
    if not out:
        out.append("nic do zmiany: żaden szablon nie ma {stopka} ani {podpis}")
    return out, ok


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--firma", required=True, help="NIP firmy")
    ap.add_argument("--skrzynka", type=int, help="id skrzynki dla szablonów wspólnych, gdy firma ma kilka skrzynek")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    from .db import SessionLocal
    with SessionLocal() as db:
        c = db.scalar(select(Company).where(Company.nip == a.firma))
        if c is None:
            print(f"Brak firmy {a.firma}", file=sys.stderr)
            return 1
        lines, ok = inline(db, c, a.skrzynka)
        print("\n".join(lines))
        if a.dry_run:
            db.rollback()
            print("(dry-run: nic nie zapisano)")
        else:
            db.commit()
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
