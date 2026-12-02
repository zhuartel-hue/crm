"""Odbiorca na fakturze, gdy jest inny niz nabywca (wlasciciel 2026-12-02, jak w Firmao).

Najczestszy przypadek: nabywca to gmina albo powiat (NIP JST, centralizacja VAT), a odbiorca to jego jednostka,
np. szkola, MOPS, osrodek. W KSeF (FA(3)) taki odbiorca idzie w Podmiot3 z rola, a u nabywcy znacznik JST albo GV.

Zrodlo: MF, „Broszura informacyjna dotyczaca struktury logicznej FA(3)”, lipiec 2025, s. 17-18 i 27-28
(https://ksef.podatki.gov.pl/media/kmriagdg/broszura-informacyjna-dotyczaca-struktury-logicznej-fa-3.pdf):
- JST „1” – faktura dotyczy jednostki podrzednej JST; wtedy „nalezy wypelnic sekcje Podmiot3”, z NIP jednostki
  i rola „8” – JST – odbiorca. GV „1” – czlonek grupy VAT, Podmiot3 z rola „10” – Czlonek GV – odbiorca.
- Rola „2” – Odbiorca: jednostki wewnetrzne, oddzialy wyodrebnione w ramach nabywcy.
Te same pola maja faktura (Invoice) i faktura cykliczna (RecurringInvoice).
"""
from __future__ import annotations

import re

from . import address as addr
from . import countries

ROLES = {
    "8": "JST – odbiorca (jednostka gminy, powiatu, województwa)",
    "10": "Członek grupy VAT – odbiorca",
    "2": "Odbiorca (oddział lub jednostka wewnętrzna nabywcy)",
}
# Krotkie nazwy do PDF i podgladu.
ROLE_SHORT = {"8": "jednostka samorządu (JST)", "10": "członek grupy VAT", "2": "oddział nabywcy"}
DEFAULT_ROLE = "8"
FIELDS = ("recipient_contractor_id", "recipient_name", "recipient_nip", "recipient_address", "recipient_country",
          "recipient_role")


def has(doc) -> bool:
    return bool((getattr(doc, "recipient_name", "") or "").strip())


def clear(doc) -> None:
    doc.recipient_contractor_id = None
    doc.recipient_name = doc.recipient_nip = doc.recipient_address = doc.recipient_role = ""
    doc.recipient_country = "PL"


def copy(src, dst) -> None:
    """Odbiorca z jednego dokumentu na drugi (korekta, koncowa, kopia, faktura z cyklicznej)."""
    for f in FIELDS:
        setattr(dst, f, getattr(src, f, None) if f == "recipient_contractor_id" else (getattr(src, f, "") or
                                                                                      ("PL" if f == "recipient_country" else "")))


def from_contractor(doc, c, role: str | None = None) -> None:
    doc.recipient_contractor_id = c.id
    doc.recipient_name = c.name
    doc.recipient_nip = c.nip or ""
    doc.recipient_address = "\n".join(c.address_lines)
    doc.recipient_country = countries.norm(c.country)
    doc.recipient_role = role if role in ROLES else (c.invoice_role if c.invoice_role in ROLES else DEFAULT_ROLE)


def apply_form(db, doc, form, company_id: int) -> None:
    """Pola sekcji „Odbiorca” w formularzu (prefiks odb_, bo formularz umowy uzywa recipient_* dla nabywcy).
    Bez sekcji w formularzu nic nie zmieniamy; bez ptaszka odb_on odbiorca jest usuwany."""
    from .models import Contractor

    if "odb_on" not in form and "odb_name" not in form:
        return
    if form.get("odb_on") != "1" or not (form.get("odb_name") or "").strip():
        clear(doc)
        return
    cid = str(form.get("odb_contractor_id") or "")
    own = db.get(Contractor, int(cid)) if cid.isdigit() else None
    doc.recipient_contractor_id = own.id if own is not None and own.company_id == company_id else None
    doc.recipient_name = form.get("odb_name", "").strip()[:300]
    doc.recipient_nip = re.sub(r"[\s-]", "", form.get("odb_nip") or "")[:20]
    doc.recipient_address = addr.from_form(form, "odb_address")
    doc.recipient_country = countries.norm(form.get("odb_country") or "PL")
    role = form.get("odb_role") or DEFAULT_ROLE
    doc.recipient_role = role if role in ROLES else DEFAULT_ROLE


def problem(doc) -> str:
    """Blad, przez ktory faktura z odbiorca nie przejdzie do KSeF ("" = w porzadku)."""
    if not has(doc):
        return ""
    if doc.recipient_role not in ROLES:
        return "Odbiorca: wybierz rolę odbiorcy."
    if doc.recipient_role in ("8", "10") and not re.fullmatch(r"\d{10}", doc.recipient_nip or ""):
        return (f"Odbiorca „{doc.recipient_name}”: jednostka samorządu i członek grupy VAT muszą mieć NIP "
                "(10 cyfr), inaczej nie dostaną faktury w KSeF.")
    return ""
