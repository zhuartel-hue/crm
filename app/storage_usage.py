"""Licznik zajetosci miejsca: ile miejsca zajmuja pliki i poczta kazdej firmy (organizacji).

Liczymy z rozmiarow zapisanych w bazie, bez pobierania plikow z magazynu, wiec dziala tak samo dla plikow
w bazie i w Object Storage. Limity w planach (ile GB w ktorym planie) czekaja na decyzje wlasciciela;
na razie pokazujemy tylko zajetosc.
"""
from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .models import (AbsenceFile, CleaningPhoto, Company, ContractFile, ContractorFile, Document, EmployeeDocument, MailAccount, MailAttachment, MailMessage, Product,
                     ProductPhoto, PurchaseFile)

CATEGORIES = {
    "mail_text": "Treść maili",
    "mail_files": "Załączniki maili",
    "contract_files": "Pliki umów",
    "contractor_files": "Pliki kontrahentów",
    "purchase_files": "Skany kosztów",
    "photos": "Zdjęcia produktów",
    "employee_files": "Pliki pracowników",
    "documents": "Dokumenty",
    "cleaning_photos": "Zdjęcia ze sprzątania",
}


def _bytes(db: Session, col):
    """Dlugosc tekstu/danych w bajtach (PostgreSQL: octet_length; SQLite w testach: length)."""
    return func.octet_length(col) if db.get_bind().dialect.name == "postgresql" else func.length(col)


def _stored(model):
    return or_(model.storage_key != "", model.blob.is_not(None))


def by_company(db: Session, company_ids: list[int]) -> dict[int, dict[str, int]]:
    """{company_id: {kategoria: bajty}} dla podanych firm (zero, gdy nic nie ma)."""
    out = {cid: dict.fromkeys(CATEGORIES, 0) for cid in company_ids}
    if not company_ids:
        return out

    def add(cat, rows):
        for cid, n in rows:
            if cid in out:
                out[cid][cat] += int(n or 0)

    text_len = func.coalesce(_bytes(db, MailMessage.body_text), 0) + func.coalesce(_bytes(db, MailMessage.body_html), 0)
    add("mail_text", db.execute(
        select(MailAccount.company_id, func.sum(text_len)).join(MailMessage, MailMessage.account_id == MailAccount.id)
        .where(MailAccount.company_id.in_(company_ids)).group_by(MailAccount.company_id)).all())
    add("mail_files", db.execute(
        select(MailAccount.company_id, func.sum(MailAttachment.size))
        .join(MailMessage, MailMessage.account_id == MailAccount.id)
        .join(MailAttachment, MailAttachment.message_id == MailMessage.id)
        .where(MailAccount.company_id.in_(company_ids), _stored(MailAttachment))
        .group_by(MailAccount.company_id)).all())
    for cat, model in (("contract_files", ContractFile), ("contractor_files", ContractorFile),
                       ("purchase_files", PurchaseFile), ("employee_files", AbsenceFile),
                       ("documents", Document), ("cleaning_photos", CleaningPhoto), ("employee_files", EmployeeDocument)):
        add(cat, db.execute(select(model.company_id, func.sum(model.size))
                            .where(model.company_id.in_(company_ids), _stored(model))
                            .group_by(model.company_id)).all())
    photo_len = ProductPhoto.size + func.coalesce(_bytes(db, ProductPhoto.thumb), 0)
    add("photos", db.execute(select(Product.company_id, func.sum(photo_len))
                             .join(ProductPhoto, ProductPhoto.product_id == Product.id)
                             .where(Product.company_id.in_(company_ids), _stored(ProductPhoto))
                             .group_by(Product.company_id)).all())
    return out


def for_organisation(db: Session, organisation_id: int) -> dict:
    """Zajetosc organizacji: suma, podzial na kategorie i na firmy."""
    firms = db.execute(select(Company.id, Company.short_name, Company.name)
                       .where(Company.organisation_id == organisation_id).order_by(Company.id)).all()
    per = by_company(db, [f.id for f in firms])
    cats = dict.fromkeys(CATEGORIES, 0)
    rows = []
    for f in firms:
        u = per[f.id]
        for k, v in u.items():
            cats[k] += v
        rows.append({"name": f.short_name or f.name, "total": sum(u.values()), "parts": u})
    return {"total": sum(cats.values()), "categories": [(CATEGORIES[k], v) for k, v in cats.items()], "firms": rows}


def human(n: int) -> str:
    """1536 -> "1,5 kB", 3 * 1024**3 -> "3,0 GB"."""
    n = int(n or 0)
    for unit, size in (("GB", 1024 ** 3), ("MB", 1024 ** 2), ("kB", 1024)):
        if n >= size:
            return f"{n / size:.1f} {unit}".replace(".", ",")
    return f"{n} B"
