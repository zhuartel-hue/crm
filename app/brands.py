"""Marki firmy: kilka nazw handlowych z wlasnym logo w jednej firmie.

Dokument (faktura, oferta, umowa cykliczna) i skrzynka pocztowa moga miec wybrana marke (brand_id).
Brak marki albo marka bez logo = logo firmy z Ustawien, jak dotad.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Company, CompanyBrand


def for_company(db: Session, company_id: int) -> list[CompanyBrand]:
    return list(db.scalars(select(CompanyBrand).where(CompanyBrand.company_id == company_id)
                           .order_by(CompanyBrand.name)))


def own(db: Session, company_id: int, brand_id) -> CompanyBrand | None:
    """Marka tej firmy albo None (cudza albo pusta wartosc)."""
    try:
        bid = int(brand_id or 0)
    except (TypeError, ValueError):
        return None
    b = db.get(CompanyBrand, bid) if bid else None
    return b if b is not None and b.company_id == company_id else None


def logo(company: Company | None, brand: CompanyBrand | None) -> tuple[bytes | None, str]:
    if brand is not None and brand.logo:
        return brand.logo, brand.logo_type or "image/png"
    if company is not None and company.logo:
        return company.logo, company.logo_type or "image/png"
    return None, ""


def alt(company: Company | None, brand: CompanyBrand | None) -> str:
    return (brand.name if brand is not None else "") or (company.name if company is not None else "")
