"""Operacje wspolne dla API i serwera MCP (Claude). Kazda zmiana trafia do dziennika."""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import clock
from . import address, calc, countries, numbering, recipient, search
from .models import (
    CAR_STATUSES,
    INVOICE_KINDS,
    MARGIN_KINDS,
    MARGIN_PROCEDURES,
    MARGIN_RATES,
    NEW_KINDS,
    PAYMENT_METHODS,
    VAT_RATES,
    AuditLog,
    Car,
    Company,
    Contractor,
    Invoice,
    InvoiceItem,
    Product,
)


class ServiceError(ValueError):
    """Blad, ktory pokazujemy uzytkownikowi (po polsku)."""


def audit(db: Session, actor: str, action: str, summary: str, *, company_id=None, entity="", entity_id=None) -> None:
    if company_id is None:
        # Wpis bez firmy z zapytania zalogowanej osoby trafia do jej organizacji (pierwsza firma z zakresu),
        # zeby byl widoczny tylko u niej.
        from .tenancy import current_scope
        ids = current_scope()
        if ids:
            company_id = ids[0]
    db.add(AuditLog(actor=actor, action=action, summary=summary, company_id=company_id, entity=entity, entity_id=entity_id))


def _money(v) -> str:
    return f"{calc.money(v):.2f}" if v is not None else None


def _dec(value, field: str, default=None) -> Decimal | None:
    if value is None or value == "":
        return default
    try:
        return calc.parse_decimal(str(value), default)
    except ValueError:
        raise ServiceError(f"Pole {field}: niepoprawna liczba {value!r}.")


def _date(value, field: str, default=None) -> dt.date | None:
    if not value:
        return default
    try:
        return dt.date.fromisoformat(str(value))
    except ValueError:
        raise ServiceError(f"Pole {field}: data w formacie RRRR-MM-DD, otrzymano {value!r}.")


# --- firmy ----------------------------------------------------------------


def company_dict(c: Company) -> dict:
    return dict(id=c.id, short_name=c.short_name, name=c.name, nip=c.nip, city=c.city)


def list_companies(db: Session) -> list[dict]:
    from . import bank_accounts

    out = []
    for c in db.scalars(select(Company).order_by(Company.id)):
        d = company_dict(c)
        d["bank_accounts"] = [dict(id=a.id, label=a.label, bank_name=a.bank_name, account=a.account,
                                   is_default=a.is_default) for a in bank_accounts.for_company(db, c.id)]
        out.append(d)
    return out


def resolve_company(db: Session, ref) -> Company:
    """Firma po id albo nazwie (wystarczy fragment: "margot", "ari")."""
    companies = db.scalars(select(Company).order_by(Company.id)).all()
    if ref is None or ref == "":
        raise ServiceError("Podaj firmę: " + ", ".join(c.short_name for c in companies) + ".")
    if isinstance(ref, int) or str(ref).isdigit():
        for c in companies:
            if c.id == int(ref):
                return c
    # NIP firmy (z kreskami, spacjami albo z przedrostkiem PL)
    digits = re.sub(r"\D", "", str(ref))
    if len(digits) == 10:
        hits = [c for c in companies if re.sub(r"\D", "", c.nip or "") == digits]
        if len(hits) == 1:
            return hits[0]
    text = str(ref).strip().lower()
    hits = [c for c in companies if text in c.short_name.lower() or text in c.name.lower()]
    if len(hits) == 1:
        return hits[0]
    raise ServiceError(f"Nie rozpoznaję firmy {ref!r}. Dostępne: " + ", ".join(c.short_name for c in companies) + ".")


# --- kontrahenci ------------------------------------------------------------


def contractor_dict(c: Contractor) -> dict:
    return dict(id=c.id, name=c.name, short_name=c.short_name or "", nip=c.nip, is_company=c.is_company, street=c.street,
                postal_code=c.postal_code, city=c.city, email=c.email, invoice_email=c.invoice_email, phone=c.phone)


def search_contractors(db: Session, company, query: str = "", limit: int = 20) -> list[dict]:
    stmt = select(Contractor).where(Contractor.company_id == resolve_company(db, company).id)
    if query:
        stmt = stmt.where(search.match(query, Contractor.name, Contractor.short_name, Contractor.city, Contractor.phone, Contractor.email,
                                       Contractor.phone2, nip_cols=(Contractor.nip, Contractor.phone, Contractor.phone2)))
    return [contractor_dict(c) for c in db.scalars(stmt.order_by(Contractor.name).limit(min(limit, 100)))]


def _ksef_default(company) -> bool:
    """Nowy kontrahent dostaje "KSeF automatycznie", gdy firma ma wlaczony KSeF."""
    from .ksef import service as ksef
    return bool(company) and ksef.enabled(company)


def create_contractor(db: Session, actor: str, data: dict) -> dict:
    name = (data.get("name") or "").strip()
    if not name:
        raise ServiceError("Podaj nazwę albo imię i nazwisko kontrahenta.")
    nip = (data.get("nip") or "").replace("-", "").replace(" ", "")
    company = resolve_company(db, data.get("company"))
    c = Contractor(
        company_id=company.id, name=name, nip=nip, is_company=bool(data.get("is_company", bool(nip))),
        street=(data.get("street") or "").strip(), postal_code=(data.get("postal_code") or "").strip(),
        city=(data.get("city") or "").strip(), email=(data.get("email") or "").strip(),
        invoice_email=(data.get("invoice_email") or "").strip()[:300],
        phone=(data.get("phone") or "").strip(), notes=(data.get("notes") or "").strip(),
        ksef_auto=_ksef_default(company),
    )
    db.add(c)
    db.flush()
    audit(db, actor, "contractor.create", f"Nowy kontrahent {c.name}", company_id=company.id,
          entity="contractor", entity_id=c.id)
    db.commit()
    return contractor_dict(c)


# --- auta -----------------------------------------------------------------


def car_dict(c: Car) -> dict:
    return dict(
        id=c.id, company=c.company.short_name, label=c.label, make=c.make, model=c.model, vin=c.vin, year=c.year,
        mileage_km=c.mileage_km, registration=c.registration, purchase_price=_money(c.purchase_price),
        asking_price=_money(c.asking_price), status=c.status, status_label=c.status_label,
        purchase_date=c.purchase_date.isoformat() if c.purchase_date else None,
    )


def search_cars(db: Session, company=None, query: str = "", status: str = "", limit: int = 20) -> list[dict]:
    stmt = select(Car)
    if company not in (None, ""):
        stmt = stmt.where(Car.company_id == resolve_company(db, company).id)
    if status:
        if status not in CAR_STATUSES:
            raise ServiceError("Status auta: " + ", ".join(CAR_STATUSES) + ".")
        stmt = stmt.where(Car.status == status)
    if query:
        for word in query.split():
            like = f"%{word}%"
            stmt = stmt.where(or_(Car.make.ilike(like), Car.model.ilike(like), Car.vin.ilike(like),
                                  Car.registration.ilike(like)))
    return [car_dict(c) for c in db.scalars(stmt.order_by(Car.id.desc()).limit(min(limit, 100)))]


def create_car(db: Session, actor: str, data: dict) -> dict:
    company = resolve_company(db, data.get("company"))
    make = (data.get("make") or "").strip()
    if not make:
        raise ServiceError("Podaj markę auta.")
    vin = (data.get("vin") or "").strip().upper()
    if vin and len(vin) != 17:
        raise ServiceError("VIN powinien mieć 17 znaków.")
    car = Car(
        company_id=company.id, make=make, model=(data.get("model") or "").strip(), vin=vin,
        year=int(data["year"]) if data.get("year") else None,
        mileage_km=int(data["mileage_km"]) if data.get("mileage_km") not in (None, "") else None,
        registration=(data.get("registration") or "").strip().upper(),
        purchase_date=_date(data.get("purchase_date"), "purchase_date"),
        purchase_price=_dec(data.get("purchase_price"), "purchase_price", Decimal("0")),
        purchase_document=(data.get("purchase_document") or "").strip(),
        asking_price=_dec(data.get("asking_price"), "asking_price"),
        status="available", notes=(data.get("notes") or "").strip(),
    )
    db.add(car)
    db.flush()
    car.company = company
    audit(db, actor, "car.create", f"Nowe auto {car.label} {car.vin}", company_id=company.id, entity="car", entity_id=car.id)
    db.commit()
    return car_dict(car)


# --- faktury --------------------------------------------------------------


def car_item_name(car: Car) -> str:
    parts = [f"Samochód {car.label}".strip()]
    if car.vin:
        parts.append(f"VIN: {car.vin}")
    if car.year:
        parts.append(f"rok produkcji: {car.year}")
    if car.mileage_km is not None:
        parts.append(f"przebieg: {car.mileage_km:,} km".replace(",", " "))
    if car.registration:
        parts.append(f"nr rej.: {car.registration}")
    return ", ".join(parts)


def invoice_dict(inv: Invoice, base_url: str = "", with_items: bool = True) -> dict:
    d = dict(
        id=inv.id, company=inv.company.short_name, kind=inv.kind, kind_label=inv.kind_label, status=inv.status,
        number=inv.number, issue_date=inv.issue_date.isoformat(), sale_date=inv.sale_date.isoformat(),
        due_date=inv.due_date.isoformat() if inv.due_date else None, payment_method=inv.payment_method,
        buyer=dict(contractor_id=inv.contractor_id, name=inv.buyer_name, nip=inv.buyer_nip, address=inv.buyer_address,
                   country=inv.buyer_country),
        car_id=inv.car_id, total_net=_money(inv.total_net), total_vat=_money(inv.total_vat),
        total_gross=_money(inv.total_gross), paid=_money(inv.paid), to_pay=_money(inv.to_pay), notes=inv.notes,
        internal_notes=inv.internal_notes or "", bank_account=inv.pay_account, bank_name=inv.pay_bank_name,
    )
    if inv.related is not None:
        d["related"] = dict(id=inv.related.id, number=inv.related.display_number, kind=inv.related.kind)
    if inv.status == "issued" and inv.kind != "proforma":
        d["ksef"] = dict(status=inv.ksef_status or "not_sent", number=inv.ksef_number or None,
                         environment=inv.ksef_env or None, message=inv.ksef_message or None)
    if inv.margin_procedure:
        # Marza i VAT od marzy tylko do ewidencji sprzedawcy; na fakturze dla nabywcy jest sama kwota brutto.
        d["margin_procedure"] = inv.margin_procedure
        d["margin_note"] = inv.margin_note
        d["margin_total"] = _money(inv.margin_total)
        d["vat_from_margin"] = _money(inv.total_vat)
    if inv.kind == "correction":
        d["correction_reason"] = inv.correction_reason
    if inv.kind in ("advance", "final"):
        d["order_total"] = _money(inv.order_total)
    if inv.kind == "advance":
        d["advance_gross"] = _money(inv.advance_gross)
        d["settled_by"] = inv.settled_by.display_number if inv.settled_by else None
    if inv.kind == "final":
        d["advances"] = [dict(id=a.id, number=a.display_number, gross=_money(a.total_gross)) for a in inv.advances]
    if base_url:
        d["url"] = f"{base_url}/faktury/{inv.id}"
        d["pdf_url"] = f"{base_url}/faktury/{inv.id}/pdf"
    if with_items:
        row = lambda i: dict(name=i.name, quantity=str(i.quantity.normalize()), unit=i.unit,  # noqa: E731
                             unit_price=_money(i.unit_price), vat_rate=i.vat_rate, net=_money(i.net),
                             vat=_money(i.vat), gross=_money(i.gross),
                             **({"purchase_price": _money(i.purchase_price), "margin": _money(i.margin)}
                                if inv.margin_procedure else {}))
        d["items"] = [row(i) for i in inv.after_items]
        if inv.kind == "correction":
            d["items_before_correction"] = [row(i) for i in inv.before_items]
        d["vat_summary"] = [{k: (_money(v) if k != "rate" else v) for k, v in r.items()}
                            for r in calc.invoice_summary(inv)]
    return d


def get_invoice(db: Session, invoice_id: int) -> Invoice:
    inv = db.get(Invoice, int(invoice_id))
    if inv is None:
        raise ServiceError(f"Nie ma faktury o id {invoice_id}.")
    return inv


def list_invoices(db: Session, company=None, kind: str = "", month: str = "", status: str = "",
                  unpaid_only: bool = False, query: str = "", limit: int = 30) -> list[Invoice]:
    stmt = select(Invoice)
    if company not in (None, ""):
        stmt = stmt.where(Invoice.company_id == resolve_company(db, company).id)
    if kind:
        if kind not in INVOICE_KINDS:
            raise ServiceError("Rodzaj faktury: " + ", ".join(INVOICE_KINDS) + ".")
        stmt = stmt.where(Invoice.kind == kind)
    if month:
        try:
            y, m = (int(x) for x in month.split("-"))
            start = dt.date(y, m, 1)
        except ValueError:
            raise ServiceError("Miesiąc w formacie RRRR-MM.")
        end = dt.date(y + (m == 12), m % 12 + 1, 1)
        stmt = stmt.where(Invoice.issue_date >= start, Invoice.issue_date < end)
    if status:
        stmt = stmt.where(Invoice.status == status)
    if unpaid_only:
        stmt = stmt.where(Invoice.status == "issued", Invoice.paid < Invoice.total_gross)
    if query:
        stmt = stmt.where(search.match(query, Invoice.number, Invoice.buyer_name, nip_cols=(Invoice.buyer_nip,)))
    return db.scalars(stmt.order_by(Invoice.issue_date.desc(), Invoice.id.desc()).limit(min(limit, 200))).all()


def _parse_items(items: list, is_before: bool = False, db: Session | None = None, prices_gross: bool = True,
                 company_id: int | None = None, margin: bool = False) -> list[InvoiceItem]:
    """Pozycje z JSON. product_id bierze z katalogu nazwe, jednostke, cene (brutto/netto) i VAT, chyba ze podano."""
    out = []
    for n, it in enumerate(items, start=1):
        product = None
        if it.get("product_id") not in (None, ""):
            product = db.get(Product, int(it["product_id"])) if db is not None else None
            if product is not None and company_id is not None and product.company_id != company_id:
                product = None
            if product is None:
                raise ServiceError(f"Pozycja {n}: nie ma produktu o id {it['product_id']}.")
        name = (it.get("name") or (product.name if product else "")).strip()
        if not name:
            raise ServiceError(f"Pozycja {n}: brak nazwy.")
        rate = str(it.get("vat_rate") or (product.vat_rate if product else "23"))
        if rate not in VAT_RATES:
            raise ServiceError(f"Pozycja {n}: stawka VAT jedna z {', '.join(VAT_RATES)}.")
        default_price = None
        if product is not None:
            default_price = product.price_gross if prices_gross else product.price_net
        price = _dec(it.get("unit_price"), f"items[{n}].unit_price", default_price)
        if price is None:
            raise ServiceError(f"Pozycja {n}: brak ceny.")
        purchase = _dec(it.get("purchase_price"), f"items[{n}].purchase_price")
        if margin:
            if purchase is None:
                raise ServiceError(f"Pozycja {n}: faktura VAT marża wymaga ceny nabycia (purchase_price, łącznie).")
            if rate not in MARGIN_RATES:
                raise ServiceError(f"Pozycja {n}: w procedurze marży stawka VAT od marży to 23, 8 albo 5.")
        out.append(InvoiceItem(
            name=name, quantity=_dec(it.get("quantity"), "quantity", Decimal("1")),
            unit=it.get("unit") or (product.unit if product else "szt."),
            unit_price=price, vat_rate=rate, is_before=is_before, product_id=product.id if product else None,
            purchase_price=purchase if margin else None,
        ))
    return out


def create_invoice_draft(db: Session, actor: str, data: dict) -> Invoice:
    """Szkic faktury. Numer nadaje dopiero issue_invoice."""
    company = resolve_company(db, data.get("company"))
    kind = data.get("kind") or "vat"
    if kind not in NEW_KINDS:
        raise ServiceError("Rodzaj: vat, proforma albo advance (zaliczkowa). Korekta: create_correction_draft.")
    today = clock.today_local()
    issue_date = _date(data.get("issue_date"), "issue_date", today)
    payment = data.get("payment_method") or "transfer"
    if payment not in PAYMENT_METHODS:
        raise ServiceError("Płatność: " + ", ".join(PAYMENT_METHODS) + ".")
    due_days = data.get("due_days")
    due_days = company.default_payment_days if due_days in (None, "") else int(due_days)
    margin = (data.get("margin_procedure") or "").strip()
    if margin:
        if margin not in MARGIN_PROCEDURES:
            raise ServiceError("margin_procedure: " + ", ".join(f"{k} ({v})" for k, v in MARGIN_PROCEDURES.items()) + ".")
        if kind not in MARGIN_KINDS:
            raise ServiceError("Procedura marży: tylko faktura VAT (kind=vat) albo proforma.")

    inv = Invoice(
        company_id=company.id, kind=kind, status="draft", issue_date=issue_date,
        sale_date=_date(data.get("sale_date"), "sale_date", issue_date),
        issue_place=company.issue_place or company.city, payment_method=payment,
        due_date=issue_date + dt.timedelta(days=due_days),
        prices_gross=bool(data.get("prices_gross", True)),
        paid=Decimal("0"), notes=(data.get("notes") or "").strip(),
        internal_notes=(data.get("internal_notes") or "").strip(),
        buyer_name="", buyer_nip="", buyer_address="", correction_reason="",
        exemption_basis=(data.get("exemption_basis") or "").strip()[:256], split_payment=bool(data.get("split_payment")),
        margin_procedure=margin,
    )
    if margin:
        inv.prices_gross = True
    inv.company = company
    if data.get("bank_account_id") not in (None, ""):
        from . import bank_accounts
        acc = bank_accounts.own(db, company.id, data.get("bank_account_id"))
        if acc is None:
            raise ServiceError(f"Firma {company.short_name} nie ma konta bankowego o id {data.get('bank_account_id')}.")
        inv.bank_account, inv.bank_name = acc.account, acc.bank_name or ""
    if kind == "advance":
        inv.advance_gross = _dec(data.get("advance_gross"), "advance_gross")
        if inv.advance_gross is None or inv.advance_gross <= 0:
            raise ServiceError("Faktura zaliczkowa: podaj advance_gross (otrzymana zaliczka brutto), "
                               "a w items całe zamówienie.")

    # Nabywca: istniejacy kontrahent albo dane wpisane.
    buyer = data.get("buyer") or {}
    if buyer.get("contractor_id"):
        c = db.get(Contractor, int(buyer["contractor_id"]))
        if c is not None and c.company_id != company.id:
            c = None
        if c is None:
            raise ServiceError(f"Nie ma kontrahenta o id {buyer['contractor_id']}.")
        inv.contractor_id = c.id
        inv.buyer_name, inv.buyer_nip, inv.buyer_address = c.name, c.nip, "\n".join(c.address_lines)
        inv.buyer_country = countries.norm(c.country)
    else:
        inv.buyer_name = (buyer.get("name") or "").strip()
        inv.buyer_nip = (buyer.get("nip") or "").replace("-", "").replace(" ", "")
        if any(buyer.get(k) for k in ("street", "postal_code", "city")):
            inv.buyer_address = address.join(buyer.get("street") or "", buyer.get("postal_code") or "",
                                             buyer.get("city") or "")
        else:
            inv.buyer_address = (buyer.get("address") or "").strip()
        inv.buyer_country = countries.norm(buyer.get("country"))
        if not inv.buyer_name:
            raise ServiceError("Podaj nabywcę: contractor_id albo name (i ewentualnie nip, address).")
        if buyer.get("save_as_contractor"):
            street, postal, city, _ = address.split(inv.buyer_address)
            c = Contractor(company_id=company.id, name=inv.buyer_name, nip=inv.buyer_nip, is_company=bool(inv.buyer_nip),
                           street=street[:200], postal_code=postal[:10], city=city[:100], country=inv.buyer_country,
                           ksef_auto=_ksef_default(company))
            db.add(c)
            db.flush()
            inv.contractor_id = c.id

    # Auto: pozycja z danymi auta, cena brutto z karty auta albo z price.
    car = None
    if data.get("car_id"):
        car = db.get(Car, int(data["car_id"]))
        if car is None or car.company_id != company.id:
            raise ServiceError(f"Auto {data['car_id']} nie należy do firmy {company.short_name}.")
        if car.status == "sold":
            raise ServiceError(f"{car.label} ({car.vin}) jest już sprzedane.")
        inv.car_id = car.id
        inv.car = car

    items = data.get("items") or []
    if not items and car is not None:
        price = _dec(data.get("price"), "price", car.asking_price)
        if price is None:
            raise ServiceError("Auto nie ma ceny sprzedaży: podaj price (brutto).")
        items = [dict(name=car_item_name(car), quantity=1, unit="szt.", unit_price=price, vat_rate="23")]
        if margin:
            if car.purchase_price is None:
                raise ServiceError("Auto nie ma ceny zakupu: uzupełnij kartę auta albo podaj items z purchase_price.")
            items[0]["purchase_price"] = car.purchase_price
        inv.prices_gross = True
    if not items:
        raise ServiceError("Podaj pozycje (items) albo car_id.")
    inv.items = _parse_items(items, db=db, prices_gross=inv.prices_gross, company_id=company.id, margin=bool(margin))
    calc.recalculate(inv)
    db.add(inv)
    db.flush()
    audit(db, actor, "invoice.draft", f"Szkic {inv.kind_label} dla {inv.buyer_name} na {calc.format_money(inv.total_gross)} zł",
          company_id=company.id, entity="invoice", entity_id=inv.id)
    db.commit()
    return inv


def _copy_item(i: InvoiceItem, is_before: bool = False) -> InvoiceItem:
    return InvoiceItem(name=i.name, quantity=i.quantity, unit=i.unit, unit_price=i.unit_price, vat_rate=i.vat_rate,
                       is_before=is_before, product_id=i.product_id, purchase_price=i.purchase_price)


def _derived_draft(src: Invoice, kind: str) -> Invoice:
    today = clock.today_local()
    inv = Invoice(
        company_id=src.company_id, kind=kind, status="draft", issue_date=today, sale_date=src.sale_date,
        issue_place=src.issue_place, payment_method=src.payment_method,
        due_date=today + dt.timedelta(days=src.company.default_payment_days), prices_gross=src.prices_gross,
        contractor_id=src.contractor_id, buyer_name=src.buyer_name, buyer_nip=src.buyer_nip,
        buyer_address=src.buyer_address, buyer_country=src.buyer_country, car_id=src.car_id, notes="", paid=Decimal("0"), correction_reason="",
        exemption_basis=src.exemption_basis or "", split_payment=bool(src.split_payment),
        # Korekta i faktura z proformy zostaja w procedurze marzy zrodla (koncowa z zaliczkowej: marza nie dotyczy).
        margin_procedure=(src.margin_procedure or "") if kind in MARGIN_KINDS else "",
    )
    # Korekta, faktura z proformy i koncowa: to samo konto do przelewu co dokument zrodlowy.
    inv.bank_account, inv.bank_name = src.bank_account or "", src.bank_name or ""
    inv.brand_id = src.brand_id  # ta sama marka (logo) co dokument zrodlowy: marki sie nie mieszaja
    recipient.copy(src, inv)  # ten sam odbiorca (KSeF Podmiot3) co w dokumencie zrodlowym
    inv.company = src.company
    inv.car = src.car
    return inv


def corrections_by_invoice(db: Session, company_id: int, invoices) -> dict[int, list[Invoice]]:
    """Korekty do faktur z listy (znacznik "K" przy numerze): {id faktury: [korekty]}, wystawione przed szkicami,
    w kazdej grupie od najnowszej. Tylko korekty tej samej firmy (izolacja firm)."""
    ids = [i.id for i in invoices if i.kind != "correction"]
    if not ids:
        return {}
    rows = db.scalars(select(Invoice).where(Invoice.company_id == company_id, Invoice.kind == "correction",
                                            Invoice.related_id.in_(ids))
                      .order_by(Invoice.issue_date.desc(), Invoice.id.desc())).all()
    out: dict[int, list[Invoice]] = {}
    for r in sorted(rows, key=lambda r: r.status != "issued"):  # sorted() jest stabilne: kolejnosc dat zostaje
        out.setdefault(r.related_id, []).append(r)
    return out


def current_items(db: Session, inv: Invoice) -> list[InvoiceItem]:
    """Aktualny stan pozycji faktury: po ostatniej wystawionej korekcie albo z samej faktury."""
    last = db.scalars(
        select(Invoice).where(Invoice.related_id == inv.id, Invoice.kind == "correction", Invoice.status == "issued")
        .order_by(Invoice.issue_date.desc(), Invoice.id.desc()).limit(1)
    ).first()
    return (last or inv).after_items


def start_correction(db: Session, actor: str, invoice_id: int, reason: str = "", items: list | None = None) -> Invoice:
    """Szkic faktury korygujacej: pozycje przed korekta = obecny stan, po korekcie = kopia do zmiany."""
    src = get_invoice(db, invoice_id)
    if src.status != "issued" or src.kind not in ("vat", "final"):
        raise ServiceError("Korektę wystawia się do wystawionej faktury VAT albo końcowej.")
    inv = _derived_draft(src, "correction")
    inv.related_id = src.id
    inv.related = src
    inv.sale_date = src.sale_date
    inv.correction_reason = (reason or "").strip()
    state = current_items(db, src)
    after = (_parse_items(items, db=db, prices_gross=src.prices_gross, company_id=src.company_id, margin=src.is_margin)
             if items else [_copy_item(i) for i in state])
    inv.items = [_copy_item(i, is_before=True) for i in state] + after
    calc.recalculate(inv)
    db.add(inv)
    db.flush()
    audit(db, actor, "invoice.draft", f"Szkic korekty do {src.number}", company_id=src.company_id,
          entity="invoice", entity_id=inv.id)
    db.commit()
    return inv


def start_from_proforma(db: Session, actor: str, proforma_id: int) -> Invoice:
    src = get_invoice(db, proforma_id)
    if src.kind != "proforma" or src.status != "issued":
        raise ServiceError("Fakturę VAT z proformy robi się z wystawionej proformy.")
    inv = _derived_draft(src, "vat")
    inv.related_id = src.id
    inv.related = src
    inv.sale_date = clock.today_local()
    inv.items = [_copy_item(i) for i in src.items]
    calc.recalculate(inv)
    db.add(inv)
    db.flush()
    audit(db, actor, "invoice.draft", f"Szkic faktury VAT z proformy {src.number}", company_id=src.company_id,
          entity="invoice", entity_id=inv.id)
    db.commit()
    return inv


def open_advances(db: Session, src: Invoice) -> list[Invoice]:
    """Wystawione, nierozliczone zaliczki tego samego nabywcy w tej samej firmie."""
    stmt = select(Invoice).where(
        Invoice.company_id == src.company_id, Invoice.kind == "advance", Invoice.status == "issued",
        Invoice.settled_by_id.is_(None),
    )
    if src.contractor_id:
        stmt = stmt.where(Invoice.contractor_id == src.contractor_id)
    else:
        stmt = stmt.where(Invoice.buyer_name == src.buyer_name)
    return db.scalars(stmt.order_by(Invoice.issue_date, Invoice.id)).all()


def start_final(db: Session, actor: str, advance_id: int) -> Invoice:
    """Szkic faktury koncowej: cale zamowienie z zaliczkowej minus wszystkie nierozliczone zaliczki nabywcy."""
    src = get_invoice(db, advance_id)
    if src.kind != "advance" or src.status != "issued":
        raise ServiceError("Fakturę końcową robi się z wystawionej faktury zaliczkowej.")
    if src.settled_by_id:
        raise ServiceError(f"Ta zaliczka jest już rozliczona ({src.settled_by.display_number}).")
    inv = _derived_draft(src, "final")
    inv.sale_date = clock.today_local()
    inv.items = [_copy_item(i) for i in src.items]
    db.add(inv)
    db.flush()
    for adv in open_advances(db, src):
        adv.settled_by_id = inv.id
    db.flush()
    db.refresh(inv, ["advances"])
    calc.recalculate(inv)
    audit(db, actor, "invoice.draft", f"Szkic faktury końcowej do {src.number}", company_id=src.company_id,
          entity="invoice", entity_id=inv.id)
    db.commit()
    return inv


def delete_draft(db: Session, actor: str, inv: Invoice) -> None:
    if inv.status != "draft":
        raise ServiceError("Wystawionej faktury nie można usunąć.")
    for adv in list(inv.advances):
        adv.settled_by_id = None
    audit(db, actor, "invoice.delete", f"Usunięto szkic dla {inv.buyer_name}", company_id=inv.company_id,
          entity="invoice")
    db.delete(inv)
    db.commit()


def issue_invoice(db: Session, actor: str, invoice_id: int, auto_ksef: bool = True) -> Invoice:
    inv = get_invoice(db, invoice_id)
    if inv.status == "issued":
        raise ServiceError(f"Faktura {inv.number} jest już wystawiona.")
    try:
        numbering.issue(db, inv)
    except ValueError as e:
        db.rollback()
        raise ServiceError(str(e))
    audit(db, actor, "invoice.issue", f"Wystawiono {inv.number} dla {inv.buyer_name} na {calc.format_money(inv.total_gross)} zł",
          company_id=inv.company_id, entity="invoice", entity_id=inv.id)
    db.commit()
    if auto_ksef:
        from .ksef import service as ksef_service
        ksef_service.auto_send(db, actor, inv)
    return inv


def mark_paid(db: Session, actor: str, invoice_id: int, amount=None) -> Invoice:
    inv = get_invoice(db, invoice_id)
    if inv.status != "issued":
        raise ServiceError("Płatność można zapisać tylko na wystawionej fakturze.")
    paid = inv.total_gross if amount in (None, "") else _dec(amount, "amount")
    if paid < 0:
        raise ServiceError("Kwota nie może być ujemna.")
    diff = paid - (inv.paid or Decimal("0"))
    if diff != 0:
        from .models import InvoicePayment
        inv.payments.append(InvoicePayment(date=clock.today_local(), amount=diff, method=inv.payment_method,
                                           note=f"Zapisane przez {actor}"[:200]))
    inv.paid = paid
    audit(db, actor, "invoice.paid", f"{inv.number}: zapłacono {calc.format_money(paid)} zł",
          company_id=inv.company_id, entity="invoice", entity_id=inv.id)
    db.commit()
    return inv


def sales_summary(db: Session, company, month: str) -> dict:
    c = resolve_company(db, company)
    # Proformy nie sa sprzedaza; koncowa jest juz pomniejszona o zaliczki, wiec sumy sie nie dubluja.
    invoices = [i for i in list_invoices(db, company=c.id, month=month, status="issued", limit=1000) if i.is_accounting]
    total = lambda attr: _money(sum((getattr(i, attr) for i in invoices), Decimal("0")))  # noqa: E731
    # Zysk na sprzedanych autach: cena netto z faktury minus cena zakupu auta.
    cars = []
    for i in invoices:
        if i.car is not None and i.kind in ("vat", "final"):
            if i.margin_procedure:
                # Marza: sprzedaz bez VAT = brutto minus VAT od marzy; zysk = marza minus VAT od marzy.
                net = sum((it.gross - it.vat for it in i.after_items), Decimal("0"))
            else:
                net = sum((it.net for it in i.after_items), Decimal("0"))  # koncowa: cale zamowienie
            cars.append(dict(car=i.car.label, vin=i.car.vin, invoice=i.number, net=_money(net),
                             purchase_price=_money(i.car.purchase_price),
                             profit=_money(net - (i.car.purchase_price or Decimal("0")))))
    unpaid = db.scalar(
        select(func.count()).select_from(Invoice).where(
            Invoice.company_id == c.id, Invoice.status == "issued", Invoice.paid < Invoice.total_gross)
    )
    return dict(company=c.short_name, month=month, invoices=len(invoices), net=total("total_net"),
                vat=total("total_vat"), gross=total("total_gross"), cars_sold=cars,
                unpaid_invoices_all_time=unpaid)
