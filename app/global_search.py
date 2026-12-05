"""Wyszukiwarka calego programu (pole w gornym pasku, static/globalsearch.js).

Jedna fraza, wyniki w grupach w stalej kolejnosci: kontrahenci, osoby kontaktowe, maile, faktury, oferty, produkty.
Kazda grupa ma kilka
pierwszych trafien i liczbe wszystkich; "Pokaz wszystkich" prowadzi do pelnej listy przefiltrowanej ta sama
fraza. Warunki dopasowania sa TE SAME co na listach (app/search.py i funkcje *_cond ponizej, uzywane tez przez
/kontrahenci, /kontakty, /poczta, /faktury, /oferty i /produkty), wiec liczba w wyszukiwarce zgadza sie z liczba na liscie.

Zakres: tylko biezaca firma (jak wszystkie listy). Grupa jest pokazywana tylko, gdy rola i plan pozwalaja otworzyc
dana liste. Nowa grupa = nowa funkcja w GROUPS (i ikona w static/globalsearch.js).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable
from urllib.parse import urlencode

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import calc, search
from .models import Contact, Contractor, Invoice, MailAccount, MailMessage, Offer, Product

MIN_LEN = 2
# Ile maili liczymy najwyzej (wiecej = "1000+"): liczenie 18 tys. maili przy kazdej literze nic nie daje.
COUNT_CAP = 1000
# Maile widoczne w wyszukiwaniu: odebrane, wyslane i archiwum (bez roboczych, zaplanowanych, spamu i kosza).
MAIL_FOLDER = "szukaj"


def contractor_cond(q: str):
    """Warunek listy /kontrahenci: nazwa, miasto, e-mail, telefon, NIP albo osoba kontaktowa kontrahenta."""
    return or_(
        search.match(q, Contractor.name, Contractor.short_name, Contractor.city, Contractor.email, Contractor.phone,
                     Contractor.phone2, nip_cols=(Contractor.nip, Contractor.phone, Contractor.phone2)),
        Contractor.id.in_(select(Contact.contractor_id).where(search.match(
            q, Contact.last_name, Contact.first_name, Contact.email, Contact.phone))))


def contact_cond(q: str):
    """Warunek listy /kontakty (zapytanie musi miec outerjoin z Contractor)."""
    return search.match(q, Contact.first_name, Contact.last_name, Contact.email, Contact.phone,
                        Contact.position, Contractor.name, Contractor.short_name)


def mail_cond(q: str):
    """Warunek wyszukiwarki w /poczta: temat, nadawca (adres i nazwa), adresaci."""
    return search.match(q, MailMessage.subject, MailMessage.from_addr, MailMessage.from_name, MailMessage.to_addrs)


def invoice_cond(q: str):
    """Warunek wyszukiwarki w /faktury: numer, nabywca, NIP nabywcy albo nazwa skrocona kontrahenta z karty."""
    return or_(search.match(q, Invoice.number, Invoice.buyer_name, nip_cols=(Invoice.buyer_nip,)),
               Invoice.contractor_id.in_(select(Contractor.id).where(Contractor.short_name != "",
                                                                     search.match(q, Contractor.short_name))))


def offer_cond(q: str):
    """Warunek wyszukiwarki w /oferty: numer, odbiorca, tytul."""
    return search.match(q, Offer.number, Offer.recipient_name, Offer.title)


def product_cond(q: str):
    """Warunek wyszukiwarki w /produkty (app/products.search): kod, nazwa, EAN; lista domyslnie bez nieaktywnych."""
    return (search.match(q, Product.code, Product.name, Product.ean), Product.active.is_(True))


def mail_search_folder():
    from sqlalchemy import and_

    return and_(MailMessage.direction.in_(("in", "out")), MailMessage.box.notin_(("spam", "kosz")))


def _rank(key: str, name: str) -> tuple:
    f = search.fold(name)
    return (not f.startswith(key), not any(w.startswith(key) for w in f.split()), f)


def _count(db: Session, stmt, cap: int | None = None) -> int:
    if cap:
        stmt = stmt.limit(cap + 1)
    return db.scalar(select(func.count()).select_from(stmt.subquery())) or 0


@dataclass
class Group:
    key: str
    title: str
    all_label: str
    path: str  # lista, ktora musi byc dostepna dla roli i planu
    run: Callable


def _contractors(db: Session, company_id: int, q: str, limit: int) -> dict:
    key = search.fold(q).strip()
    base = select(Contractor).where(Contractor.company_id == company_id, contractor_cond(q))
    rows = db.scalars(base.order_by(Contractor.name).limit(80)).all()
    rows = sorted(rows, key=lambda c: min(_rank(key, c.name), _rank(key, c.short_name or c.name)))[:limit]
    total = len(rows) if len(rows) < limit else _count(db, select(Contractor.id).where(
        Contractor.company_id == company_id, contractor_cond(q)))
    # Nazwa skrocona (gdy jest) na gorze, pelna w podpisie.
    items = [{"id": c.id, "label": c.short_name or c.name, "url": f"/kontrahenci/{c.id}",
              "sub": " · ".join(x for x in (c.name if c.short_name else "", f"NIP {c.nip}" if c.nip else "",
                                           c.city or "") if x),
              "meta": "prywatny" if not c.is_company else ""} for c in rows]
    return {"items": items, "total": total, "all_url": "/kontrahenci?" + urlencode({"q": q})}


def _contacts(db: Session, company_id: int, q: str, limit: int) -> dict:
    key = search.fold(q).strip()
    base = (select(Contact, Contractor.name).outerjoin(Contractor, Contact.contractor_id == Contractor.id)
            .where(Contact.company_id == company_id, contact_cond(q)))
    rows = db.execute(base.order_by(Contact.last_name, Contact.first_name).limit(80)).all()
    rows = sorted(rows, key=lambda r: min(_rank(key, r[0].name), _rank(key, r[0].last_name or r[0].name)))[:limit]
    total = len(rows) if len(rows) < limit else _count(db, select(Contact.id).outerjoin(
        Contractor, Contact.contractor_id == Contractor.id).where(Contact.company_id == company_id, contact_cond(q)))
    items = []
    for p, firm in rows:
        items.append({"id": p.id, "label": p.name, "url": f"/kontakty/{p.id}",
                      "sub": " · ".join(x for x in (p.position or "", firm or "") if x),
                      "meta": p.email or p.phone or "", "firm_url": f"/kontrahenci/{p.contractor_id}"
                      if p.contractor_id else ""})
    return {"items": items, "total": total, "all_url": "/kontakty?" + urlencode({"q": q})}


def _mails(db: Session, company_id: int, q: str, limit: int) -> dict:
    accounts = {a.id: a for a in db.scalars(select(MailAccount).where(MailAccount.company_id == company_id))}
    if not accounts:
        return {"items": [], "total": 0, "all_url": ""}
    cond = (MailMessage.account_id.in_(list(accounts)), mail_search_folder(), mail_cond(q))
    rows = db.execute(select(MailMessage.id, MailMessage.account_id, MailMessage.direction, MailMessage.subject,
                             MailMessage.from_addr, MailMessage.from_name, MailMessage.to_addrs, MailMessage.date,
                             MailMessage.seen)
                      .where(*cond).order_by(MailMessage.date.desc().nulls_last(), MailMessage.id.desc())
                      .limit(limit)).all()
    total = len(rows) if len(rows) < limit else _count(db, select(MailMessage.id).where(*cond), COUNT_CAP)
    multi = len(accounts) > 1
    items = []
    for m in rows:
        if m.direction == "out":
            to = (m.to_addrs or "").split(",")[0].strip()
            who = "do: " + (to or "?")
        else:
            who = m.from_name or m.from_addr or ""
        acc = accounts.get(m.account_id)
        box = ((acc.brand.name if acc.brand else "") or acc.display_name or acc.email) if (acc and multi) else ""
        items.append({"id": m.id, "label": m.subject or "(bez tematu)", "url": f"/poczta/{m.id}",
                      "sub": " · ".join(x for x in (who, box) if x), "out": m.direction == "out",
                      "unread": m.direction == "in" and not m.seen,
                      "meta": m.date.strftime("%d.%m.%Y") if m.date else ""})
    return {"items": items, "total": total, "capped": total > COUNT_CAP,
            "all_url": "/poczta?" + urlencode({"f": MAIL_FOLDER, "konto": 0, "q": q})}


def _money(v) -> str:
    return calc.format_money(v) + " zł" if v is not None else ""


def _invoices(db: Session, company_id: int, q: str, limit: int) -> dict:
    cond = (Invoice.company_id == company_id, invoice_cond(q))
    rows = db.scalars(select(Invoice).where(*cond).order_by(Invoice.issue_date.desc(), Invoice.id.desc())
                      .limit(limit)).all()
    total = len(rows) if len(rows) < limit else _count(db, select(Invoice.id).where(*cond))
    items = []
    for i in rows:
        state = "szkic" if i.status == "draft" else ""
        items.append({"id": i.id, "label": i.display_number, "url": f"/faktury/{i.id}",
                      "sub": " · ".join(x for x in (i.buyer_name, i.issue_date.strftime("%d.%m.%Y") if i.issue_date
                                                    else "", i.kind_label, state) if x),
                      "meta": _money(i.total_gross)})
    return {"items": items, "total": total, "all_url": "/faktury?" + urlencode({"q": q})}


def _offers(db: Session, company_id: int, q: str, limit: int) -> dict:
    cond = (Offer.company_id == company_id, offer_cond(q))
    rows = db.scalars(select(Offer).where(*cond).order_by(Offer.issue_date.desc(), Offer.id.desc()).limit(limit)).all()
    total = len(rows) if len(rows) < limit else _count(db, select(Offer.id).where(*cond))
    items = [{"id": o.id, "label": " · ".join(x for x in (o.display_number, o.title) if x), "url": f"/oferty/{o.id}",
              "sub": " · ".join(x for x in (o.recipient_name, o.issue_date.strftime("%d.%m.%Y") if o.issue_date else "",
                                            o.status_label) if x),
              "meta": _money(o.total_gross)} for o in rows]
    return {"items": items, "total": total, "all_url": "/oferty?" + urlencode({"q": q})}


def _products(db: Session, company_id: int, q: str, limit: int) -> dict:
    key = search.fold(q).strip()
    cond = (Product.company_id == company_id, *product_cond(q))
    rows = db.scalars(select(Product).where(*cond).order_by(Product.name).limit(80)).all()
    rows = sorted(rows, key=lambda p: _rank(key, p.name))[:limit]
    total = len(rows) if len(rows) < limit else _count(db, select(Product.id).where(*cond))
    items = [{"id": p.id, "label": p.name, "url": f"/produkty/{p.id}",
              "sub": " · ".join(x for x in (p.code, f"EAN {p.ean}" if p.ean else "", "usługa" if p.is_service else "")
                                if x),
              "meta": (_money(p.price_net) + " netto") if p.price_net is not None else ""} for p in rows]
    return {"items": items, "total": total, "all_url": "/produkty?" + urlencode({"q": q})}


GROUPS = (
    Group("kontrahenci", "Kontrahenci", "Pokaż wszystkich kontrahentów", "/kontrahenci", _contractors),
    Group("kontakty", "Osoby kontaktowe", "Pokaż wszystkie osoby kontaktowe", "/kontakty", _contacts),
    Group("maile", "Maile", "Pokaż wszystkie maile", "/poczta", _mails),
    Group("faktury", "Faktury", "Pokaż wszystkie faktury", "/faktury", _invoices),
    Group("oferty", "Oferty", "Pokaż wszystkie oferty", "/oferty", _offers),
    Group("produkty", "Produkty", "Pokaż wszystkie produkty", "/produkty", _products),
)
# Ile pierwszych trafien w grupie (reszta pod "Pokaz wszystkie ...").
LIMITS = {"kontrahenci": 4, "kontakty": 3, "maile": 4, "faktury": 3, "oferty": 3, "produkty": 3}


def allowed_groups(can_open: Callable[[str], bool]) -> list[Group]:
    return [g for g in GROUPS if can_open(g.path)]


def run(db: Session, company_id: int, q: str, can_open: Callable[[str], bool]) -> list[dict]:
    """Wyniki dla jednej firmy: lista grup (tylko te, ktore rola i plan pozwalaja otworzyc)."""
    out = []
    if len(search.fold(q).strip()) < MIN_LEN:
        return out
    for g in allowed_groups(can_open):
        res = g.run(db, company_id, q, LIMITS[g.key])
        out.append({"key": g.key, "title": g.title, "all_label": g.all_label, **res})
    return out


def count_only(db: Session, company_id: int, q: str, can_open: Callable[[str], bool]) -> int:
    """Czy w tej firmie cos jest (do podpowiedzi "pasujace sa w innej firmie")."""
    n = 0
    for g in allowed_groups(can_open):
        if g.key == "kontrahenci":
            n += _count(db, select(Contractor.id).where(Contractor.company_id == company_id, contractor_cond(q)), 100)
        elif g.key == "kontakty":
            n += _count(db, select(Contact.id).outerjoin(Contractor, Contact.contractor_id == Contractor.id)
                        .where(Contact.company_id == company_id, contact_cond(q)), 100)
        elif g.key == "maile":
            acc = select(MailAccount.id).where(MailAccount.company_id == company_id)
            n += _count(db, select(MailMessage.id).where(MailMessage.account_id.in_(acc), mail_search_folder(),
                                                         mail_cond(q)), 100)
        elif g.key == "faktury":
            n += _count(db, select(Invoice.id).where(Invoice.company_id == company_id, invoice_cond(q)), 100)
        elif g.key == "oferty":
            n += _count(db, select(Offer.id).where(Offer.company_id == company_id, offer_cond(q)), 100)
        elif g.key == "produkty":
            n += _count(db, select(Product.id).where(Product.company_id == company_id, *product_cond(q)), 100)
    return n
