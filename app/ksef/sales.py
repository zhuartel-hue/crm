"""Faktury sprzedazy z KSeF do Sygnavo: przeniesienie danych z innego programu (Ustawienia -> Przeniesienie danych).

Pobiera faktury, ktore firma wystawila (Podmiot 1) w dowolnym programie, i zapisuje je jako wystawione faktury
archiwalne (source_ref "ksef:<numer KSeF>"). Faktury, ktore Sygnavo samo wyslalo do KSeF (ten sam numer KSeF), sa
pomijane. Nic nie jest wysylane do KSeF ani do kontrahentow; ponowne uruchomienie nie tworzy dubli.
"""
from __future__ import annotations
from .. import clock

import datetime as dt
import logging
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import address as addr
from ..models import Company, Invoice, InvoiceItem
from . import incoming, service

log = logging.getLogger("sygnavo.ksef.sales")
WINDOW_DAYS = 90
MAX_PAGES = 200
PAGE_SIZE = 100
ZERO = Decimal("0")
CENT = Decimal("0.01")
# KSeF RodzajFaktury -> rodzaj w Sygnavo
KINDS = {"VAT": "vat", "UPR": "vat", "ZAL": "advance", "ROZ": "final", "KOR": "correction",
         "KOR_ZAL": "correction", "KOR_ROZ": "correction"}
# KSeF P_12 -> stawka w Sygnavo
RATES = {"23": "23", "22": "23", "8": "8", "7": "8", "5": "5", "4": "5", "3": "5", "0 KR": "0", "0 WDT": "0",
         "0 EX": "0", "0": "0", "zw": "zw", "oo": "np", "np I": "np", "np II": "np", "np": "np"}


def _iso(d: dt.datetime) -> str:
    return d.astimezone(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _q(v) -> Decimal:
    return (v or ZERO).quantize(CENT, rounding=ROUND_HALF_UP)


def _items(xml_items: list[dict], rows_raw: list, prices_gross: bool) -> list[InvoiceItem]:
    out, before_pos, after_pos = [], 0, 0
    for it, raw in zip(xml_items, rows_raw):
        rate = RATES.get((it.get("rate") or "").strip(), "23")
        net, gross = it.get("net"), it.get("gross")
        pct = Decimal(rate) / 100 if rate.isdigit() else ZERO
        if net is None and gross is not None:
            net = _q(gross / (1 + pct))
        if gross is None and net is not None:
            gross = _q(net * (1 + pct))
        net, gross = _q(net), _q(gross)
        is_before = incoming._first(raw, "StanPrzed") == "1"
        if is_before:
            before_pos += 1
            pos = before_pos
        else:
            after_pos += 1
            pos = after_pos
        out.append(InvoiceItem(position=pos, name=(it.get("name") or "Pozycja")[:500],
                               quantity=it.get("quantity") if it.get("quantity") is not None else Decimal("1"),
                               unit=(it.get("unit") or "szt.")[:10], vat_rate=rate,
                               unit_price=_q(it.get("unit_price")), net=net, vat=gross - net, gross=gross,
                               is_before=is_before))
    return out


def store(db: Session, company: Company, ksef_number: str, xml: bytes, contractor_for) -> Invoice | None:
    """Zapisuje jedna fakture sprzedazy z XML. contractor_for(buyer: dict) -> Contractor | None.
    None, gdy faktura juz jest w Sygnavo (ten sam numer KSeF)."""
    have = db.scalar(select(Invoice.id).where(Invoice.company_id == company.id, Invoice.ksef_number == ksef_number))
    if have:
        return None
    data = incoming.parse(xml)
    root = incoming._root(xml)
    fa = (incoming._all(root, "Fa") or [None])[0]
    rows_raw = incoming._all(fa, "FaWiersz") if fa is not None else []
    kind = KINDS.get((data.get("kind") or "VAT").upper(), "vat")
    buyer = data.get("buyer") or {}
    contractor = contractor_for(buyer)
    prices_gross = any(incoming._first(r, "P_9B") and not incoming._first(r, "P_9A") for r in rows_raw)
    issue = data.get("issue_date") or clock.today_local()
    number = (data.get("number") or ksef_number)[:60]
    taken = db.scalar(select(Invoice.id).where(Invoice.company_id == company.id, Invoice.number == number))
    if taken:
        number = f"{number[:50]} (KSeF)"
    inv = Invoice(company_id=company.id, kind=kind, status="issued", number=number, seq=None,
                  issue_date=issue, sale_date=data.get("sale_date") or issue, due_date=data.get("due_date"),
                  issue_place=(data.get("place") or company.issue_place or "")[:100],
                  payment_method={"przelew": "transfer", "gotówka": "cash", "karta": "card"}.get(
                      (data.get("payment_form") or "").lower(), "transfer"),
                  prices_gross=prices_gross, contractor_id=contractor.id if contractor else None,
                  buyer_name=(buyer.get("name") or "")[:300], buyer_nip=(buyer.get("nip") or "")[:20],
                  buyer_address="\n".join(buyer.get("address") or []),
                  ksef_status="accepted", ksef_number=ksef_number[:40], ksef_env=company.ksef_env,
                  ksef_xml=xml.decode("utf-8", errors="replace"), source_ref=f"ksef:{ksef_number}"[:120],
                  bank_account=(data.get("bank_account") or "")[:40])
    inv.items.extend(_items(data.get("items") or [], rows_raw, prices_gross))
    after = [i for i in inv.items if not i.is_before]
    before = [i for i in inv.items if i.is_before]
    inv.total_net = sum((i.net for i in after), ZERO) - sum((i.net for i in before), ZERO)
    inv.total_vat = sum((i.vat for i in after), ZERO) - sum((i.vat for i in before), ZERO)
    gross = data.get("gross")
    inv.total_gross = _q(gross) if gross is not None else inv.total_net + inv.total_vat
    inv.paid = inv.total_gross if data.get("paid") else ZERO
    db.add(inv)
    return inv


def fetch_issued(db: Session, company: Company, since: dt.date, contractor_for, progress=lambda text: None,
                 now: dt.datetime | None = None) -> dict:
    """Pobiera z KSeF faktury wystawione przez firme od dnia since. Zwraca liczniki."""
    client = service._client(company)
    now = now or dt.datetime.now(dt.timezone.utc)
    start = dt.datetime.combine(since, dt.time(), ZoneInfo("Europe/Warsaw"))
    out = {"added": 0, "already": 0}
    while start < now:
        end = min(start + dt.timedelta(days=WINDOW_DAYS), now)
        date_from, offset = _iso(start), 0
        for _ in range(MAX_PAGES):
            data = client.query_issued(date_from, _iso(end), page_offset=offset, page_size=PAGE_SIZE)
            rows = data.get("invoices") or []
            for m in rows:
                num = m.get("ksefNumber")
                if not num:
                    continue
                if db.scalar(select(Invoice.id).where(Invoice.company_id == company.id, Invoice.ksef_number == num)):
                    out["already"] += 1
                    continue
                if store(db, company, num, client.download(num), contractor_for) is not None:
                    out["added"] += 1
            db.flush()
            progress(f"KSeF: {out['added']} faktur sprzedaży")
            if not data.get("hasMore"):
                break
            if data.get("isTruncated") and rows and rows[-1].get("permanentStorageDate"):
                date_from, offset = rows[-1]["permanentStorageDate"], 0
            else:
                offset += 1
        db.commit()
        start = end
    return out


def buyer_parts(buyer: dict) -> tuple[str, str, str]:
    """Adres nabywcy z XML (AdresL1/AdresL2) -> (ulica, kod, miasto)."""
    street, postal, city, _ = addr.split("\n".join(buyer.get("address") or []))
    return street, postal, city
