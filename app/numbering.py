"""Numeracja faktur: osobna dla kazdej firmy i serii (VAT, VAT marza, proforma, zaliczkowa, korekta), bez dziur."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import NUMBER_SERIES, Company, Invoice, NumberSequence


def period_for(company: Company, date: dt.date) -> str:
    return f"{date:%Y-%m}" if company.numbering_reset == "month" else f"{date:%Y}"


def format_number(pattern: str, seq: int, date: dt.date) -> str:
    return (
        pattern.replace("{nr}", str(seq))
        .replace("{NNN}", f"{seq:03d}")
        .replace("{MM}", f"{date:%m}")
        .replace("{RRRR}", f"{date:%Y}")
        .replace("{RR}", f"{date:%y}")
    )


PATTERNS = {"vat": "pattern_vat", "margin": "pattern_margin", "proforma": "pattern_proforma", "advance": "pattern_advance",
            "correction": "pattern_correction", "wz": "pattern_wz", "pz": "pattern_pz", "offer": "pattern_offer"}


EXTRA_PATTERNS = {"order": "{RRRR}/{MM}/{NNN}/Z/S"}  # jak w Firmao; wzor firmy w app_settings


def extra_pattern(db: Session, company: Company, kind: str) -> str:
    from .models import AppSetting
    row = db.get(AppSetting, f"pattern_{kind}:{company.id}")
    return (row.value if row is not None and row.value.strip() else EXTRA_PATTERNS[kind])


def set_extra_pattern(db: Session, company: Company, kind: str, value: str) -> None:
    from .models import AppSetting
    key = f"pattern_{kind}:{company.id}"
    row = db.get(AppSetting, key) or AppSetting(key=key)
    row.value = (value or "").strip()[:60] or EXTRA_PATTERNS[kind]
    db.add(row)


def _number_taken(db: Session, company: Company, kind: str, number: str) -> bool:
    """Czy numer jest juz zajety w tej firmie (np. przez dokument z importu z Firmao)."""
    from .models import Delivery, Offer, Order

    model = {"wz": Delivery, "pz": Delivery, "offer": Offer, "order": Order}.get(kind, Invoice)
    return db.scalar(select(model.id).where(model.company_id == company.id, model.number == number).limit(1)) is not None


def _sequence_row(db: Session, company: Company, kind: str, period: str) -> NumberSequence:
    """Licznik z blokada wiersza; pierwszy w okresie zakladany bezpiecznie, gdy dwie osoby wystawiaja naraz."""
    from sqlalchemy.exc import IntegrityError

    stmt = (select(NumberSequence)
            .where(NumberSequence.company_id == company.id, NumberSequence.kind == kind, NumberSequence.period == period)
            .with_for_update())
    row = db.execute(stmt).scalar_one_or_none()
    if row is not None:
        return row
    try:
        with db.begin_nested():
            db.add(NumberSequence(company_id=company.id, kind=kind, period=period, last=0))
    except IntegrityError:
        pass  # ktos zalozyl licznik w tej samej chwili: bierzemy jego wiersz
    return db.execute(stmt.execution_options(populate_existing=True)).scalar_one()


def next_number(db: Session, company: Company, kind: str, issue_date: dt.date) -> tuple[int, str]:
    """Kolejny numer w serii danego rodzaju (koncowa liczy sie razem z fakturami VAT).

    Numer juz zajety (np. wystawiony wczesniej w Firmao i zaimportowany) jest pomijany, zamiast konczyc
    wystawianie bledem bazy. Licznik jest zablokowany do konca transakcji, wiec dwie osoby nie dostana
    tego samego numeru.
    """
    kind = NUMBER_SERIES.get(kind, kind)
    period = period_for(company, issue_date)
    seq_row = _sequence_row(db, company, kind, period)
    pattern = getattr(company, PATTERNS[kind]) if kind in PATTERNS else extra_pattern(db, company, kind)
    for _ in range(10000):
        seq_row.last = (seq_row.last or 0) + 1
        number = format_number(pattern, seq_row.last, issue_date)
        if not _number_taken(db, company, kind, number):
            return seq_row.last, number
    raise ValueError("Nie udało się znaleźć wolnego numeru dokumentu. Sprawdź wzór numeracji w Ustawieniach.")


def issue(db: Session, invoice: Invoice) -> None:
    """Nadaje numer i zatwierdza fakture. Po wystawieniu faktury nie mozna juz edytowac."""
    if invoice.status == "issued":
        return
    if not invoice.items:
        raise ValueError("Faktura nie ma pozycji.")
    if not invoice.buyer_name.strip():
        raise ValueError("Brak nabywcy.")
    from . import recipient
    err = recipient.problem(invoice)  # np. odbiorca JST bez NIP: blad teraz, a nie dopiero przy wysylce do KSeF
    if err:
        raise ValueError(err)
    check(invoice)
    from . import quota
    quota.check_invoice(db, invoice)  # limit faktur w miesiacu w planie (Start: 5)
    seq, number = next_number(db, invoice.company, series(invoice), invoice.issue_date)
    invoice.seq = seq
    invoice.number = number
    invoice.status = "issued"
    from . import bank_accounts
    bank_accounts.freeze(invoice)  # konto na fakturze zostaje takie, jak w dniu wystawienia
    if invoice.car is not None:
        # Proforma i zaliczka rezerwuja auto, faktura VAT i koncowa je sprzedaja.
        if invoice.kind in ("vat", "final"):
            invoice.car.status = "sold"
        elif invoice.kind in ("proforma", "advance") and invoice.car.status == "available":
            invoice.car.status = "reserved"


def series(invoice: Invoice) -> str:
    """Seria numeracji faktury: faktura VAT marza ma wlasna (wzor FM), reszta wg rodzaju."""
    if invoice.kind == "vat" and getattr(invoice, "margin_procedure", ""):
        return "margin"
    return invoice.kind


def check(invoice: Invoice) -> None:
    """Warunki wystawienia zalezne od rodzaju faktury."""
    if invoice.kind == "correction":
        if invoice.related is None or invoice.related.status != "issued":
            raise ValueError("Korekta musi wskazywać wystawioną fakturę.")
        if not (invoice.correction_reason or "").strip():
            raise ValueError("Podaj przyczynę korekty.")
        if invoice.issue_date < invoice.related.issue_date:
            raise ValueError("Data korekty nie może być wcześniejsza niż data faktury korygowanej.")
    elif invoice.kind == "advance":
        adv = invoice.advance_gross or 0
        if adv <= 0:
            raise ValueError("Podaj kwotę otrzymanej zaliczki.")
        if adv > (invoice.order_total or 0):
            raise ValueError("Zaliczka nie może być większa niż wartość zamówienia.")
    elif invoice.kind == "final":
        if not invoice.advances:
            raise ValueError("Faktura końcowa musi rozliczać co najmniej jedną zaliczkę.")
        if any(a.status != "issued" for a in invoice.advances):
            raise ValueError("Rozliczane zaliczki muszą być wystawione.")
    check_margin(invoice)


def check_margin(invoice: Invoice) -> None:
    """Faktura w procedurze marzy: dozwolony rodzaj, cena nabycia i stawka przy kazdej pozycji."""
    from .models import MARGIN_KINDS, MARGIN_PROCEDURES, MARGIN_RATES

    proc = getattr(invoice, "margin_procedure", "") or ""
    if not proc:
        return
    if proc not in MARGIN_PROCEDURES:
        raise ValueError("Nieznana procedura marży.")
    if invoice.kind not in MARGIN_KINDS:
        raise ValueError(f"{invoice.kind_label} nie może być w procedurze marży.")
    for it in invoice.after_items:
        if it.purchase_price is None:
            raise ValueError(f"Pozycja „{it.name}”: podaj cenę nabycia (procedura marży).")
        if it.vat_rate not in MARGIN_RATES:
            raise ValueError(f"Pozycja „{it.name}”: w procedurze marży stawka VAT od marży to 23%, 8% albo 5%.")
