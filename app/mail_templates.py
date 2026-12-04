"""Szablony maili: domyslne tresci, znaczniki i wypelnianie danymi faktury / WZ."""
from __future__ import annotations

import datetime as dt
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import clock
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
           "link_platnosci": "", "logo": LOGO_MARK, "stopka": "", "podpis": ""}
    if inv is not None:
        ctx.update(nabywca=inv.buyer_name, numer=inv.display_number, rodzaj=_nominative(inv.kind_label),
                   data_wystawienia=f"{inv.issue_date:%d.%m.%Y}", kwota=calc.format_money(inv.total_gross),
                   do_zaplaty=calc.format_money(max(inv.to_pay, 0)),
                   termin=f"{inv.due_date:%d.%m.%Y}" if inv.due_date else "",
                   dni_po_terminie=str(inv.days_overdue), konto=inv.pay_account or "")
    if delivery is not None:
        ctx.update(nabywca=delivery.recipient_name, numer=delivery.display_number, rodzaj=delivery.kind_short,
                   data_wystawienia=f"{delivery.issue_date:%d.%m.%Y}", kwota=calc.format_money(delivery.total_gross))
    if offer is not None:
        ctx.update(nabywca=offer.recipient_name, numer=offer.display_number, rodzaj="oferta",
                   data_wystawienia=f"{offer.issue_date:%d.%m.%Y}", kwota=calc.format_money(offer.total_gross),
                   termin=f"{offer.valid_until:%d.%m.%Y}" if offer.valid_until else "",
                   konto=offer.pay_account or "")
    if order is not None:
        ctx.update(nabywca=order.recipient_name, numer=order.display_number, rodzaj="zamówienie",
                   data_wystawienia=f"{order.issue_date:%d.%m.%Y}", kwota=calc.format_money(order.total_gross),
                   termin=f"{order.due_date:%d.%m.%Y}" if order.due_date else "")
    ctx["rodzaj_b"] = accusative(ctx["rodzaj"])
    return ctx


def sample_context(company: Company) -> dict:
    today = clock.today_local()
    return {"firma": company.name, "konto": company.bank_account or "00 0000 0000 0000 0000 0000 0000",
            "nabywca": "Przykładowy Klient Sp. z o.o.", "numer": f"FV/7/{today:%m/%Y}", "rodzaj": "faktura VAT",
            "rodzaj_b": "fakturę VAT",
            "data_wystawienia": f"{today - dt.timedelta(days=21):%d.%m.%Y}", "kwota": "1 230,00",
            "do_zaplaty": "1 230,00", "termin": f"{today - dt.timedelta(days=7):%d.%m.%Y}", "dni_po_terminie": "7",
            "link_platnosci": "https://app.sygnavo.com/zaplac/przyklad",
            "stopka": footer_presets(company)[0][1]}


def render(text: str, ctx: dict) -> str:
    """Podmienia tylko znane znaczniki; reszta tekstu (takze inne nawiasy) zostaje bez zmian."""
    text = text or ""
    for old, new in _OLD_PHRASES:
        text = text.replace(old, new)
    return _TAG.sub(lambda m: str(ctx[m.group(1)]) if m.group(1) in ctx else m.group(0), text)


def render_html(text: str, ctx: dict) -> str:
    """Jak render, ale dla tresci HTML: wartosci znacznikow sa escapowane (np. "&" w nazwie firmy)."""
    import html as _h
    text = text or ""
    for old, new in _OLD_PHRASES:
        text = text.replace(old, new)
    def sub(m):
        k = m.group(1)
        if k == "stopka" and "_stopka_html" in ctx:
            return ctx["_stopka_html"]  # gotowy HTML stopki skrzynki (dane z bazy, juz escapowane)
        if k == "podpis" and "_podpis_html" in ctx:
            return ctx["_podpis_html"]  # podpis osoby, juz wypelniony (with_footer)
        return _h.escape(str(ctx[k]), quote=False) if k in ctx else m.group(0)
    return _TAG.sub(sub, text)


def with_account(ctx: dict, company: Company, acc) -> dict:
    """Znacznik {stopka}: stopka (wzor A) skrzynki, z ktorej wysylamy. Jeden szablon dla wszystkich skrzynek,
    a kazda marka dostaje swoje dane: nazwa, adres, e-mail, strona i logo marki skrzynki."""
    html = footer_presets(company, acc)[0][1].replace("{logo}", LOGO_MARK)
    from .mail.service import html_to_text
    ctx["_stopka_html"] = html
    ctx["stopka"] = html_to_text(html.replace(LOGO_MARK, ""))
    return ctx


def with_footer(ctx: dict, footer) -> dict:
    """Znacznik {podpis}: podpis osoby (szablon rodzaju "podpis") wypelniony tymi samymi danymi, z {stopka} skrzynki.
    Wywolac po with_account, zeby {stopka} w podpisie miala dane skrzynki, z ktorej wysylamy."""
    if footer is None or footer.kind != "podpis":
        return ctx
    from .mail.service import html_to_text
    inner = {k: v for k, v in ctx.items() if k not in ("podpis", "_podpis_html")}
    html = render_html(body_html(footer), inner)
    ctx["_podpis_html"] = f'<div data-podpis="{footer.id}">{html}</div>'  # znacznik: w nowej wiadomosci podpis mozna podmienic
    ctx["podpis"] = html_to_text(html.replace(LOGO_MARK, ""))
    return ctx


def footers_for_compose(db: Session, company: Company, accounts) -> tuple[list, dict]:
    """Podpisy osob firmy i ich HTML dla kazdej skrzynki (z jej stopka): do pola Podpis w nowej wiadomosci."""
    rows = list(db.scalars(select(EmailTemplate).where(EmailTemplate.company_id == company.id, EmailTemplate.kind == "podpis")
                           .order_by(EmailTemplate.name)))
    out = {}
    for f in rows:
        out[str(f.id)] = {str(a.id): with_footer(with_account(context(company), company, a), f)["_podpis_html"]
                          for a in accounts}
    return rows, out


def text_to_html(text: str) -> str:
    """Tekst (stary szablon, wersja robocza) do edytora z grafika: akapity i nowe linie zostaja."""
    import html as _h
    return _h.escape(text or "", quote=False).replace("\r\n", "\n").replace("\n", "<br>")


def body_html(t) -> str:
    """Tresc szablonu do edytora: HTML, a dla starego szablonu tekstowego jego tekst zamieniony na HTML."""
    return t.body_html or text_to_html(t.body)


def render_subject(text: str, ctx: dict) -> str:
    """Temat maila zaczyna sie wielka litera ("Faktura VAT 1/2026 – Firma"), nawet gdy zaczyna sie od {rodzaj}."""
    out = render(text, ctx)
    return out[:1].upper() + out[1:]


# Stare znaczniki osobnej stopki i podpisu osoby: nie ma ich juz na liscie (wlasciciel 2.12.2026: wszystko w tresci
# szablonu), ale stare szablony dzialaja, dopoki app.mail_footers nie wpisze ich tresci do szablonu.
LEGACY_TAGS = ("stopka", "podpis")


def unknown_tags(text: str) -> list[str]:
    return sorted({t for t in _TAG.findall(text or "") if t not in PLACEHOLDERS and t not in LEGACY_TAGS})


def footer_presets(company: Company, acc=None) -> list[tuple[str, str]]:
    """Gotowe wzory stopki (A, B, C) do wstawienia w szablonie: dane firmy i skrzynki, logo w miejscu {logo}.
    Tylko dane z bazy (firma, skrzynka, marka), nic na sztywno; tabelki i style w atrybutach (dzialaja w Gmailu/Outlooku)."""
    import html as _h
    e = lambda v: _h.escape(v or "", quote=True)  # noqa: E731
    mail = (acc.email if acc is not None else "") or company.email or ""
    www = mail.split("@", 1)[1] if "@" in mail else ""
    title = ((acc.brand.name if acc is not None and acc.brand else "") or (acc.display_name if acc is not None else "")
             or company.name)
    addr = ", ".join(x for x in ((company.street or "").strip(), f"{company.postal_code or ''} {company.city or ''}".strip()) if x)
    nip = f"NIP {company.nip}" if company.nip else ""
    phone = company.phone or ""
    blue, dark, grey = "#1e88e5", "#111827", "#6b7280"
    contact = " · ".join(x for x in (
        f'<a href="tel:{e(phone.replace(" ", ""))}" style="color:{dark};text-decoration:none">{e(phone)}</a>' if phone else "",
        f'<a href="mailto:{e(mail)}" style="color:{dark};text-decoration:none">{e(mail)}</a>' if mail else "",
        f'<a href="https://{e(www)}" style="color:{blue};text-decoration:none">{e(www)}</a>' if www else "") if x)
    place = " · ".join(x for x in (e(addr), e(nip)) if x)
    font = "font-family:Arial,Helvetica,sans-serif;font-size:13px;line-height:1.5;color:" + dark
    a = (f'<table cellpadding="0" cellspacing="0" style="{font};margin-top:16px"><tr>'
         '<td style="padding-right:14px;vertical-align:middle">{logo}</td>'
         f'<td style="border-left:3px solid {blue};padding-left:14px;vertical-align:middle">'
         f'<div style="font-size:15px;font-weight:bold">{e(title)}</div>'
         f'<div style="color:{grey};font-size:12px;letter-spacing:1px;text-transform:uppercase">{e(company.name)}</div>'
         f'<div>{contact}</div><div style="color:{grey};font-size:12px">{place}</div></td></tr></table>')
    b = (f'<table cellpadding="0" cellspacing="0" width="580" style="{font};margin-top:16px;border-top:4px solid {blue}">'
         f'<tr><td style="padding-top:10px"><div style="font-size:15px;font-weight:bold">{e(title)}</div>'
         f'<div style="color:{grey};font-size:12px">{e(company.name)}</div></td>'
         '<td align="right" style="padding-top:10px">{logo}</td></tr>'
         f'<tr><td colspan="2" style="border-top:1px solid #e5e7eb;padding-top:6px;margin-top:6px">{contact}</td></tr>'
         f'<tr><td colspan="2" style="color:{grey};font-size:11px">{place}</td></tr></table>')
    c = (f'<table cellpadding="0" cellspacing="0" width="620" style="{font};margin-top:16px;border:1px solid #e5e7eb;'
         'border-radius:8px;border-collapse:separate;overflow:hidden">'
         '<tr><td style="padding:14px;vertical-align:middle;width:1%">{logo}</td>'
         f'<td style="padding:14px 14px 14px 0;vertical-align:middle"><div style="font-size:15px;font-weight:bold">{e(title)}</div>'
         f'<div style="color:{grey};font-size:12px">{e(company.name)}</div>'
         + (f'<div>📞 {e(phone)}</div>' if phone else "") + (f'<div>✉️ {e(mail)}</div>' if mail else "")
         + (f'<div>🌐 <a href="https://{e(www)}" style="color:{blue};text-decoration:none">{e(www)}</a></div>' if www else "")
         + (f'<div>📍 {e(addr)}</div>' if addr else "")
         + f'</td></tr><tr><td colspan="2" style="background:{blue};color:#fff;font-size:12px;padding:8px 14px">'
         f'{e(nip) or e(company.name)}</td></tr></table>')
    return [("A: logo i pionowa linia", a), ("B: pasek u góry, logo z prawej", b), ("C: karta z niebieską stopką", c)]
