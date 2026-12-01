"""Konta bankowe firmy: kilka kont, jedno domyslne, wybor konta na dokumencie.

- Lista kont jest w Ustawieniach (sekcja „Konta bankowe”), osobno dla kazdej firmy.
- Konto domyslne jest kopiowane do companies.bank_account/bank_name, wiec wszystko, co dotad czytalo konto
  z firmy (rozpoznawanie firmy po wyciagu, maile, rejestracja), dziala bez zmian.
- Dokument (faktura, oferta) trzyma kopie numeru i nazwy banku (bank_account, bank_name). Pusta kopia = konto
  domyslne firmy. Przy wystawieniu faktury kopia jest uzupelniana (freeze), wiec zmiana konta domyslnego
  pozniej nie zmienia wystawionych faktur, PDF ani KSeF.
- Umowa cykliczna wskazuje konto (bank_account_id); brak = konto domyslne w dniu wystawienia.
"""
from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Company, CompanyBankAccount


def clean(account: str) -> str:
    """Numer do zapisu: polski NRB (26 cyfr, tez z PL) w grupach jak w Ustawieniach; inny (IBAN) bez zmian."""
    from .nip_lookup import fmt_account

    return fmt_account((account or "").strip())[:40]


def same(a: str, b: str) -> bool:
    na = re.sub(r"[\s-]", "", a or "").upper().removeprefix("PL")
    nb = re.sub(r"[\s-]", "", b or "").upper().removeprefix("PL")
    return bool(na) and na == nb


def for_company(db: Session, company_id: int) -> list[CompanyBankAccount]:
    return list(db.scalars(select(CompanyBankAccount).where(CompanyBankAccount.company_id == company_id)
                           .order_by(CompanyBankAccount.is_default.desc(), CompanyBankAccount.position,
                                     CompanyBankAccount.id)))


def own(db: Session, company_id: int, account_id) -> CompanyBankAccount | None:
    """Konto tej firmy albo None (cudze, puste albo zle id)."""
    try:
        aid = int(account_id or 0)
    except (TypeError, ValueError):
        return None
    a = db.get(CompanyBankAccount, aid) if aid else None
    return a if a is not None and a.company_id == company_id else None


def default(db: Session, company_id: int) -> CompanyBankAccount | None:
    rows = for_company(db, company_id)
    return rows[0] if rows else None


def sync_company(db: Session, company: Company) -> None:
    """Dokladnie jedno konto domyslne (gdy sa konta) i jego kopia w danych firmy."""
    db.flush()
    rows = for_company(db, company.id)
    defaults = [a for a in rows if a.is_default]
    main = defaults[0] if defaults else (rows[0] if rows else None)
    for a in rows:
        a.is_default = a is main
    company.bank_account = main.account if main else ""
    company.bank_name = main.bank_name if main else ""


def matching(db: Session, company_id: int, account: str) -> CompanyBankAccount | None:
    """Konto firmy o tym numerze (np. kopia na dokumencie) albo None."""
    for a in for_company(db, company_id):
        if same(a.account, account):
            return a
    return None


def choose(db: Session, doc, company_id: int, value) -> None:
    """Zapisuje na dokumencie wybor z formularza: id konta tej firmy; "keep" zostawia kopie; inne = bez zmian."""
    if value in (None, "", "keep"):
        return
    a = own(db, company_id, value)
    if a is not None:
        doc.bank_account, doc.bank_name = a.account, a.bank_name or ""


def freeze(doc) -> None:
    """Przy wystawieniu: pusta kopia dostaje konto domyslne firmy (z dnia wystawienia)."""
    if not (doc.bank_account or "") and doc.company is not None and doc.company.bank_account:
        doc.bank_account = doc.company.bank_account
        doc.bank_name = doc.company.bank_name or ""


def copy_if_current(db: Session, src, dst) -> None:
    """Kopia dokumentu: konto zrodla tylko, gdy firma wciaz ma takie konto (inaczej domyslne)."""
    if src.bank_account and matching(db, src.company_id, src.bank_account) is not None:
        dst.bank_account, dst.bank_name = src.bank_account, src.bank_name or ""


def selected_id(db: Session, doc, company_id: int):
    """Ktore konto zaznaczyc na liscie wyboru dokumentu: id, "keep" (konto spoza listy) albo id domyslnego."""
    if doc is not None and doc.bank_account:
        a = matching(db, company_id, doc.bank_account)
        return a.id if a is not None else "keep"
    d = default(db, company_id)
    return d.id if d is not None else ""


def ensure_rows(db: Session, company: Company) -> bool:
    """Firma z kontem w danych (np. z rejestracji, sprzed listy kont) dostaje je jako pierwsze konto domyslne."""
    if not (company.bank_account or "").strip() or for_company(db, company.id):
        return False
    db.add(CompanyBankAccount(company_id=company.id, label="", bank_name=company.bank_name or "",
                              account=company.bank_account.strip(), is_default=True, position=0))
    db.flush()
    return True
