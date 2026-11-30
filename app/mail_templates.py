"""Szablony maili: domyslne tresci, znaczniki i wypelnianie danymi faktury / WZ."""
from __future__ import annotations

import datetime as dt
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import calc
from .models import Company, Delivery, EmailTemplate, Invoice, Offer, Order

PLACEHOLDERS = {
    "firma": "nazwa Twojej firmy",
    "konto": "numer konta firmy",
    "nabywca": "nazwa klienta",
    "numer": "numer dokumentu",
    "rodzaj": "rodzaj dokumentu (np. faktura VAT)",
    "rodzaj_b": "rodzaj dokumentu w bierniku, do zdań „przesyłam …” (np. fakturę VAT)",
    "data_wystawienia": "data wystawienia",
    "kwota": "kwota brutto",
    "do_zaplaty": "pozostało do zapłaty",
    "termin": "termin płatności (w ofercie: ważna do)",
    "dni_po_terminie": "ile dni po terminie",
    "okres": "okres faktury cyklicznej, np. 11/2026",
    "miesiac": "miesiąc faktury cyklicznej, np. listopad 2026",
    "link_platnosci": "link do zapłaty online (BLIK, przelew, karta); gdy go nie wpiszesz, dopiszemy go sam",
    "logo": "logo firmy (obrazek w tym miejscu maila, np. w stopce)",
}

# Znacznik logo w tresci maila; przy wysylce zamieniany na obrazek (mail/service.py), w wersji tekstowej usuwany.
LOGO_MARK = "[logo firmy]"

DEFAULTS = [
    ("invoice", "Wysyłka faktury", "{rodzaj} {numer} – {firma}",
     "Dzień dobry,\n\nw załączniku przesyłam {rodzaj_b} {numer} na kwotę {kwota} zł brutto.\n"
     "Termin płatności: {termin}, konto: {konto}.\n\nPozdrawiam\n{firma}"),
    ("reminder", "Przypomnienie o płatności", "Przypomnienie o płatności: {rodzaj} {numer} – {firma}",
     "Dzień dobry,\n\nuprzejmie przypominamy o płatności za {rodzaj_b} {numer} z dnia {data_wystawienia}.\n"
     "Pozostało do zapłaty: {do_zaplaty} zł. Termin płatności minął {termin} ({dni_po_terminie} dni temu).\n"
     "Numer konta: {konto}. W tytule przelewu prosimy wpisać numer faktury: {numer}.\n\n"
     "Jeśli płatność została już wysłana, prosimy potraktować tę wiadomość jako nieaktualną.\n\nPozdrawiam\n{firma}"),
    ("wz", "Wysyłka WZ", "{rodzaj} {numer} – {firma}",
     "Dzień dobry,\n\nw załączniku przesyłam dokument {rodzaj} {numer} z dnia {data_wystawienia}.\n\nPozdrawiam\n{firma}"),
    ("offer", "Wysyłka oferty", "Oferta {numer} – {firma}",
     "Dzień dobry,\n\nw załączniku przesyłam ofertę {numer} na kwotę {kwota} zł brutto.\n"
     "Oferta jest ważna do {termin}. Chętnie odpowiem na pytania.\n\nPozdrawiam\n{firma}"),
    ("order", "Zamówienie do dostawcy", "Zamówienie {numer} – {firma}",
     "Dzień dobry,\n\nw załączniku przesyłam zamówienie {numer}.\nProszę o potwierdzenie przyjęcia zamówienia "
     "i terminu realizacji.\n\nPozdrawiam\n{firma}"),
    ("recurring", "Faktura cykliczna", "{rodzaj} {numer} – {firma}",
     "Dzień dobry,\n\nw załączniku przesyłam {rodzaj_b} {numer} za bieżący okres na kwotę {kwota} zł brutto.\n"
     "Termin płatności: {termin}, konto: {konto}.\n\nPozdrawiam\n{firma}"),
    # Zwykly mail (bez dokumentu): podpis i nazwa marki ida ze stopki skrzynki.
    ("general", "Ogólny mail", "", "Dzień dobry,\n\n\n\nPozdrawiam"),
]

_TAG = re.compile(r"\{([a-z_]+)\}")

# Stare domyslne zdania z {rodzaj} w mianowniku ("przesylam faktura VAT"); render poprawia je tez w szablonach
# zapisanych w bazie, zanim firma sama je zmieni.
_OLD_PHRASES = (("przesyłam {rodzaj} {numer}", "przesyłam {rodzaj_b} {numer}"),
                ("płatności za {rodzaj} {numer}", "płatności za {rodzaj_b} {numer}"))

# Biernik ("przesylam ...") dla nazw rodzajow dokumentow.
_ACCUSATIVE = (("faktura", "fakturę"), ("zaliczkowa", "zaliczkową"), ("końcowa", "końcową"),
               ("korygująca", "korygującą"), ("oferta", "ofertę"))


def _nominative(label: str) -> str:
    """'Faktura VAT' -> 'faktura VAT' (mala tylko pierwsza litera, skroty jak VAT i WZ zostaja)."""
    return label[:1].lower() + label[1:] if label and not label[:2].isupper() else (label or "")


def accusative(label: str) -> str:
    words = _nominative(label).split(" ")
    out = []
    for w in words:
        out.append(next((b for a, b in _ACCUSATIVE if w == a), w))
    return " ".join(out)


def ensure_defaults(db: Session, company: Company) -> None:
    """Przy pierwszym uzyciu zaklada firmie domyslne szablony (mozna je potem zmieniac)."""
    have = set(db.scalars(select(EmailTemplate.kind).where(EmailTemplate.company_id == company.id)))
    added = False
    for kind, name, subject, body in DEFAULTS:
        if kind not in have:
            db.add(EmailTemplate(company_id=company.id, kind=kind, name=name, subject=subject, body=body, is_default=True))
            added = True
    if added:
        db.flush()


def for_kind(db: Session, company: Company, kind: str) -> list[EmailTemplate]:
    ensure_defaults(db, company)
    return list(db.scalars(select(EmailTemplate).where(EmailTemplate.company_id == company.id, EmailTemplate.kind == kind)
                           .order_by(EmailTemplate.is_default.desc(), EmailTemplate.name)))


def default_for(db: Session, company: Company, kind: str, account_id: int | None = None) -> EmailTemplate | None:
    """Domyslny szablon rodzaju; gdy podana skrzynka, najpierw szablony przypisane do niej, potem wspolne."""
    rows = for_kind(db, company, kind)
    if account_id:
        own = [t for t in rows if t.account_id == account_id]
        if own:
            return own[0]
    rows = [t for t in rows if t.account_id is None] or ([] if account_id else rows)
    return rows[0] if rows else None


def context(company: Company, inv: Invoice | None = None, delivery: Delivery | None = None,
            offer: Offer | None = None, order: Order | None = None) -> dict:
    ctx = {"firma": company.name, "konto": company.bank_account or "", "nabywca": "", "numer": "", "rodzaj": "",
           "data_wystawienia": "", "kwota": "", "do_zaplaty": "", "termin": "", "dni_po_terminie": "0",
           "link_platnosci": "", "logo": LOGO_MARK}
    if inv is not None:
        ctx.update(nabywca=inv.buyer_name, numer=inv.display_number, rodzaj=_nominative(inv.kind_label),
                   data_wystawienia=f"{inv.issue_date:%d.%m.%Y}", kwota=calc.format_money(inv.total_gross),
                   do_zaplaty=calc.format_money(max(inv.to_pay, 0)),
                   termin=f"{inv.due_date:%d.%m.%Y}" if inv.due_date else "",
                   dni_po_terminie=str(inv.days_overdue))
    if delivery is not None:
        ctx.update(nabywca=delivery.recipient_name, numer=delivery.display_number, rodzaj=delivery.kind_short,
                   data_wystawienia=f"{delivery.issue_date:%d.%m.%Y}", kwota=calc.format_money(delivery.total_gross))
    if offer is not None:
        ctx.update(nabywca=offer.recipient_name, numer=offer.display_number, rodzaj="oferta",
                   data_wystawienia=f"{offer.issue_date:%d.%m.%Y}", kwota=calc.format_money(offer.total_gross),
                   termin=f"{offer.valid_until:%d.%m.%Y}" if offer.valid_until else "")
    if order is not None:
        ctx.update(nabywca=order.recipient_name, numer=order.display_number, rodzaj="zamówienie",
                   data_wystawienia=f"{order.issue_date:%d.%m.%Y}", kwota=calc.format_money(order.total_gross),
                   termin=f"{order.due_date:%d.%m.%Y}" if order.due_date else "")
    ctx["rodzaj_b"] = accusative(ctx["rodzaj"])
    return ctx


def sample_context(company: Company) -> dict:
    today = dt.date.today()
    return {"firma": company.name, "konto": company.bank_account or "00 0000 0000 0000 0000 0000 0000",
            "nabywca": "Przykładowy Klient Sp. z o.o.", "numer": f"FV/7/{today:%m/%Y}", "rodzaj": "faktura VAT",
            "rodzaj_b": "fakturę VAT",
            "data_wystawienia": f"{today - dt.timedelta(days=21):%d.%m.%Y}", "kwota": "1 230,00",
            "do_zaplaty": "1 230,00", "termin": f"{today - dt.timedelta(days=7):%d.%m.%Y}", "dni_po_terminie": "7",
            "link_platnosci": "https://app.sygnavo.com/zaplac/przyklad"}


def render(text: str, ctx: dict) -> str:
    """Podmienia tylko znane znaczniki; reszta tekstu (takze inne nawiasy) zostaje bez zmian."""
    text = text or ""
    for old, new in _OLD_PHRASES:
        text = text.replace(old, new)
    return _TAG.sub(lambda m: str(ctx[m.group(1)]) if m.group(1) in ctx else m.group(0), text)


def render_subject(text: str, ctx: dict) -> str:
    """Temat maila zaczyna sie wielka litera ("Faktura VAT 1/2026 – Firma"), nawet gdy zaczyna sie od {rodzaj}."""
    out = render(text, ctx)
    return out[:1].upper() + out[1:]


def unknown_tags(text: str) -> list[str]:
    return sorted({t for t in _TAG.findall(text or "") if t not in PLACEHOLDERS})
