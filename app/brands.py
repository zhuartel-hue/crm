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


MAIL_LOGO_WIDTH = 600


def mail_logo(data: bytes | None, ctype: str) -> tuple[bytes | None, str]:
    """Logo do maila i podgladu: szersze niz 600 px zmniejszone (w mailu wyswietla sie najwyzej 220 x 56 px, 600 px
    wystarcza na ekrany Retina). Oryginal w bazie zostaje, np. dla PDF faktury. SVG i GIF bez zmian."""
    if not data or ctype not in ("image/png", "image/jpeg", "image/webp"):
        return data, ctype
    try:
        import io

        from PIL import Image
        im = Image.open(io.BytesIO(data))
        if im.width <= MAIL_LOGO_WIDTH:
            return data, ctype
        im = im.resize((MAIL_LOGO_WIDTH, max(1, round(im.height * MAIL_LOGO_WIDTH / im.width))), Image.LANCZOS)
        out = io.BytesIO()
        if ctype == "image/jpeg":
            im.convert("RGB").save(out, "JPEG", quality=90)
        else:
            im.save(out, "PNG", optimize=True)
            ctype = "image/png"
        return out.getvalue(), ctype
    except Exception:  # noqa: BLE001  (uszkodzony plik: wysylamy jak jest)
        return data, ctype


def logo_token(kind: str, oid: int) -> str:
    """Adres logo do podgladu w edytorze (ramka podgladu nie ma ciasteczek): podpisany, nie da sie zgadnac."""
    import hashlib
    import hmac

    from .config import SECRET_KEY
    sig = hmac.new(SECRET_KEY.encode(), f"logo:{kind}{int(oid)}".encode(), hashlib.sha256).hexdigest()[:20]
    return f"{kind}{int(oid)}-{sig}"


def thumb_url(kind: str, obj) -> str:
    """Male logo obok wyboru marki (to samo, co pojdzie na PDF). SVG jako data: URI (w <img> bez skryptow),
    reszta przez podpisany adres /logo/ (zmniejszony)."""
    if obj is None or not obj.logo:
        return ""
    if (obj.logo_type or "").startswith("image/svg"):
        import base64
        return f"data:image/svg+xml;base64,{base64.b64encode(obj.logo).decode()}"
    return f"/logo/{logo_token(kind, obj.id)}?v={len(obj.logo)}"


def picker_info(db: Session, company: Company) -> dict:
    """Dane do wyboru marki na dokumentach: lista marek, miniatury i nazwa marki, ktorej logo jest logiem firmy
    (np. firma ma w Ustawieniach to samo logo co marka IPKAM: pusty wybor drukuje IPKAM, wiec tak go nazywamy)."""
    bl = for_company(db, company.id)
    same = next((b.name for b in bl if b.logo and company.logo and b.logo == company.logo), "")
    return {"brands": bl, "company_thumb": thumb_url("c", company), "company_as": same,
            "thumbs": {b.id: thumb_url("b", b) or "" for b in bl}}


def alt(company: Company | None, brand: CompanyBrand | None) -> str:
    return (brand.name if brand is not None else "") or (company.name if company is not None else "")
