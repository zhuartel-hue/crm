"""Usuwanie wystawionej faktury i korekta do zera.

Zasady (decyzja wlasciciela 30.11.2026: "musze miec mozliwosc usuniecia faktury po prostu"):
- fakture, ktora trafila do KSeF (albo mogla trafic: wysylka w trakcie, blad, wystawiona w Firmao), mozna
  tylko skorygowac, bo z KSeF nie da sie jej usunac; do tego jest korekta do zera jednym kliknieciem,
- kazda inna mozna usunac po jednym potwierdzeniu; potwierdzenie ostrzega o dziurze w numeracji, mailu do klienta,
  wplatach itd. Gdy to ostatni numer w serii, numer wraca do puli (nastepna faktura dostanie ten sam numer),
- blokuja tylko dokumenty zalezne: korekta do faktury i rozliczenie zaliczki w koncowej (najpierw usun je),
- kazde usuniecie trafia do dziennika zmian z pelnym opisem faktury (numer, nabywca, NIP, kwoty, pozycje).
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from . import calc, numbering
from .models import (
    NUMBER_SERIES,
    BankAllocation,
    BankTransaction,
    Delivery,
    Invoice,
    MailMessage,
    NumberSequence,
    Offer,
    Order,
    PayLink,
    ServiceEntry,
)
from .services import ServiceError, audit, get_invoice, start_correction

# Statusy KSeF, przy ktorych faktury na pewno nie ma w KSeF ("" = nie wysylano, "rejected" = KSeF odrzucil).
KSEF_FREE = ("", "rejected")
ZERO_REASON = "Faktura wystawiona omyłkowo – korekta do zera."


def _series_filter(series: str):
    """Warunek SQL: faktury tej samej serii numeracji co numbering.series()."""
    if series == "margin":
        return and_(Invoice.kind == "vat", Invoice.margin_procedure != "")
    kinds = [k for k, v in NUMBER_SERIES.items() if v == series]
    cond = Invoice.kind.in_(kinds)
    if series == "vat":
        cond = and_(cond, or_(Invoice.kind != "vat", Invoice.margin_procedure == ""))
    return cond


def _period_range(inv: Invoice) -> tuple[dt.date, dt.date]:
    d = inv.issue_date
    if inv.company.numbering_reset == "month":
        start = d.replace(day=1)
        end = (start + dt.timedelta(days=32)).replace(day=1)
    else:
        start, end = dt.date(d.year, 1, 1), dt.date(d.year + 1, 1, 1)
    return start, end


def _series_name(series: str) -> str:
    return {"vat": "faktur VAT", "margin": "faktur VAT marża", "proforma": "proform", "advance": "faktur zaliczkowych",
            "correction": "korekt"}.get(series, series)


def later_in_series(db: Session, inv: Invoice) -> Invoice | None:
    """Najblizsza faktura wystawiona po tej w tej samej serii i okresie (wyzszy numer albo pozniejsza data)."""
    series = NUMBER_SERIES.get(numbering.series(inv), numbering.series(inv))
    start, end = _period_range(inv)
    later = or_(Invoice.seq > (inv.seq or 0), Invoice.issue_date > inv.issue_date)
    return db.scalars(
        select(Invoice).where(Invoice.company_id == inv.company_id, Invoice.status == "issued", Invoice.id != inv.id,
                              _series_filter(series), Invoice.issue_date >= start, Invoice.issue_date < end, later)
        .order_by(Invoice.seq.asc().nullslast(), Invoice.issue_date.asc()).limit(1)
    ).first()


def block_reason(db: Session, inv: Invoice) -> str:
    """Dlaczego tej faktury nie mozna usunac ("" = mozna). Blokuje tylko KSeF i dokumenty zalezne."""
    if inv.status == "draft":
        return ""
    if inv.ksef_status == "external":
        return ("Faktura była wystawiona w Firmao i mogła zostać tam wysłana do KSeF. Faktury z KSeF nie da się "
                "usunąć, bo w KSeF zostanie na zawsze. Wystaw korektę do zera.")
    if inv.ksef_status not in KSEF_FREE or inv.ksef_number:
        if inv.ksef_status == "accepted" or inv.ksef_number:
            return (f"Faktura jest w KSeF (numer {inv.ksef_number}). Z KSeF nie da się jej usunąć, więc usunięcie "
                    "w Sygnavo rozjechałoby się z KSeF. Wystaw korektę do zera.")
        return ("Faktura była wysyłana do KSeF i nie wiadomo jeszcze, czy KSeF ją przyjął. "
                "Najpierw sprawdź status KSeF na fakturze; jeśli jest przyjęta, wystaw korektę do zera.")
    derived = db.scalars(select(Invoice).where(Invoice.related_id == inv.id).limit(1)).first()
    if derived is not None:
        return f"Do tej faktury jest {derived.kind_label.lower()} {derived.display_number}. Najpierw usuń ją."
    if inv.settled_by_id:
        return "Ta zaliczka jest rozliczona w fakturze końcowej. Najpierw usuń fakturę końcową."
    return ""


def warnings(db: Session, inv: Invoice) -> list[str]:
    """Ostrzezenia pokazywane w potwierdzeniu (nie blokuja usuniecia)."""
    out: list[str] = []
    if inv.status != "issued":
        return out
    later = later_in_series(db, inv)
    if not inv.seq or later is not None or not _is_last_seq(db, inv):
        out.append(f"W numeracji zostanie dziura: {inv.number} nie jest ostatnim numerem"
                   + (f" (później jest {later.number})." if later is not None else "."))
    if db.scalars(select(MailMessage.id).where(MailMessage.invoice_id == inv.id,
                                               MailMessage.direction.in_(("out", "sch"))).limit(1)).first():
        out.append("Faktura była wysłana klientowi mailem (zaplanowana wysyłka zostanie anulowana).")
    if inv.payments or (inv.paid or Decimal("0")) != 0:
        out.append(f"Zapisane wpłaty ({calc.format_money(inv.paid or 0)} zł) zostaną usunięte razem z fakturą.")
    if db.scalars(select(BankTransaction.id).where(BankTransaction.invoice_id == inv.id).limit(1)).first() \
            or db.scalars(select(BankAllocation.id).where(BankAllocation.invoice_id == inv.id).limit(1)).first():
        out.append("Przelew z banku zostanie odłączony od faktury.")
    if db.scalars(select(Delivery.id).where(Delivery.invoice_id == inv.id).limit(1)).first():
        out.append("WZ zostanie odłączony od faktury (sam WZ zostaje).")
    if inv.recurring_id:
        out.append("Faktura cykliczna nie wystawi jej ponownie: następny termin już się przesunął.")
    return out


def _seq_row(db: Session, inv: Invoice, lock: bool = False) -> NumberSequence | None:
    stmt = select(NumberSequence).where(
        NumberSequence.company_id == inv.company_id,
        NumberSequence.kind == NUMBER_SERIES.get(numbering.series(inv), numbering.series(inv)),
        NumberSequence.period == numbering.period_for(inv.company, inv.issue_date))
    return db.execute(stmt.with_for_update() if lock else stmt).scalar_one_or_none()


def _is_last_seq(db: Session, inv: Invoice) -> bool:
    row = _seq_row(db, inv)
    return row is None or row.last == inv.seq


def confirm_text(db: Session, inv: Invoice) -> str:
    """Tekst jednego potwierdzenia przed usunieciem."""
    if inv.status == "draft":
        return "Usunąć szkic?"
    lines = [f"Usunąć fakturę {inv.number} ({inv.buyer_name}, {calc.format_money(inv.total_gross)} zł)?",
             "Tego nie da się cofnąć. Usunięcie zostanie zapisane w dzienniku zmian."]
    warn = warnings(db, inv)
    if warn:
        lines += ["", *("• " + w for w in warn)]
    return "\n".join(lines)


def describe(inv: Invoice, frees_number: bool) -> str:
    """Pelny opis do dziennika: po usunieciu tylko tu zostaje slad faktury."""
    items = "; ".join(f"{i.name} {calc.format_money(i.quantity)} {i.unit} × {calc.format_money(i.unit_price)} "
                      f"VAT {i.vat_rate}" for i in inv.after_items)
    ksef = f", KSeF: {inv.ksef_status or 'nie wysłano'}"
    return (f"Usunięto {inv.kind_label} {inv.number} z {inv.issue_date:%d.%m.%Y} dla {inv.buyer_name}"
            f"{' (NIP ' + inv.buyer_nip + ')' if inv.buyer_nip else ''}: netto {calc.format_money(inv.total_net)}, "
            f"VAT {calc.format_money(inv.total_vat)}, brutto {calc.format_money(inv.total_gross)} zł{ksef}. "
            f"Pozycje: {items}. "
            + (f"Numer {inv.number} wraca do puli." if frees_number else "W numeracji zostaje dziura.")
            )[:4000]


def delete_issued(db: Session, actor: str, inv: Invoice) -> str:
    """Usuwa wystawiona fakture, ktora spelnia zasady; zwalnia jej numer. Zwraca usuniety numer."""
    if inv.status != "issued":
        raise ServiceError("To nie jest wystawiona faktura.")
    # Licznik numerow blokujemy, zeby nikt w tej chwili nie wystawil kolejnej faktury w tej serii.
    seq_row = _seq_row(db, inv, lock=True)
    reason = block_reason(db, inv)
    if reason:
        db.rollback()
        raise ServiceError(reason)
    number = inv.number
    frees = (seq_row is not None and inv.seq is not None and seq_row.last == inv.seq
             and later_in_series(db, inv) is None)
    audit(db, actor, "invoice.delete", describe(inv, frees), company_id=inv.company_id, entity="invoice",
          entity_id=inv.id)
    if frees:
        seq_row.last = inv.seq - 1
    # Powiazania: zamowienie i oferta wracaja do stanu "bez faktury", zaliczki rozliczone ta koncowa sie zwalniaja.
    for model in (Order, Offer, ServiceEntry):
        for row in db.scalars(select(model).where(model.invoice_id == inv.id)):
            row.invoice_id = None
    for m in db.scalars(select(MailMessage).where(MailMessage.invoice_id == inv.id)):
        if m.direction == "sch":
            m.direction = "drf"  # zaplanowany mail z ta faktura nie wyjdzie, zostaje jako roboczy
            m.send_at = None
            m.send_state = ""
        m.invoice_id = None
    for a in db.scalars(select(BankAllocation).where(BankAllocation.invoice_id == inv.id)):
        db.delete(a)
    for model in (BankTransaction, Delivery):
        for row in db.scalars(select(model).where(model.invoice_id == inv.id)):
            row.invoice_id = None
    for p in db.scalars(select(PayLink).where(PayLink.invoice_id == inv.id)):
        db.delete(p)
    for adv in list(inv.advances):
        adv.settled_by_id = None
    car = inv.car
    db.delete(inv)
    db.flush()
    if car is not None:
        _restore_car(db, car)
    db.commit()
    return number


def _restore_car(db: Session, car) -> None:
    """Auto wraca do stanu wynikajacego z pozostalych faktur."""
    kinds = set(db.scalars(select(Invoice.kind).where(Invoice.car_id == car.id, Invoice.status == "issued")))
    if kinds & {"vat", "final"}:
        return
    if car.status in ("sold", "reserved"):
        car.status = "reserved" if kinds & {"proforma", "advance"} else "available"


def zero_correction(db: Session, actor: str, invoice_id: int) -> Invoice:
    """Szkic korekty do zera: pozycje po korekcie z iloscia 0 i gotowa przyczyna. Wystawia uzytkownik."""
    src = get_invoice(db, invoice_id)
    inv = start_correction(db, actor, invoice_id, reason=ZERO_REASON)
    for it in inv.after_items:
        it.quantity = Decimal("0")
    inv.company = src.company
    calc.recalculate(inv)
    db.commit()
    return inv


def action(db: Session, inv: Invoice) -> dict:
    """Co robi przycisk Usun przy fakturze (lista i podglad).

    kind: "delete" (usun po potwierdzeniu), "zero" (nie mozna usunac, potwierdzenie proponuje korekte do zera),
    "info" (nie mozna usunac ani skorygowac tutaj, pokazujemy tylko powod)."""
    reason = block_reason(db, inv)
    if not reason:
        return {"kind": "delete", "text": confirm_text(db, inv)}
    in_ksef = inv.ksef_status not in KSEF_FREE or bool(inv.ksef_number)
    if in_ksef and inv.kind in ("vat", "final"):
        return {"kind": "zero", "text": f"Faktury {inv.number} nie można usunąć.\n{reason}\n\n"
                                        "Utworzyć teraz szkic korekty do zera? Sprawdzisz go i klikniesz Wystaw."}
    return {"kind": "info", "text": f"Faktury {inv.display_number} nie można usunąć.\n{reason}"}
