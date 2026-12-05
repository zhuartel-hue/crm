"""Gorna czesc strony Start: liczba dnia z wykresem, krotki alert z akcja i kolejka "Czeka na Ciebie".

Tylko odczyt danych firmy (company_id). Akcje z kolejki (zatwierdz/odrzuc koszt, potwierdz zamowienie) ida
przez osobne, male endpointy w main.py. Nic tu nie wysyla maili ani faktur: "Przypomnij" otwiera tylko szkic
maila, ktory uzytkownik sam sprawdza i wysyla.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .calc import format_money
from .models import Invoice, Order, PurchaseInvoice

# okres w adresie (?okres=) -> (etykieta przelacznika, liczba dni na wykresie)
PERIODS = {"dzis": ("Dziś", 14), "7": ("7 dni", 14), "30": ("30 dni", 30)}
WEEKDAYS = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]
MONTHS_GEN = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia", "września",
              "października", "listopada", "grudnia"]
QUEUE_PER_KIND = 3
DOTS = 12  # najwyzsza kolumna wykresu w kropkach


def _issued(company_id: int):
    return [Invoice.company_id == company_id, Invoice.status == "issued", Invoice.kind != "proforma"]


def daily_sales(db: Session, company_id: int, start: dt.date, end: dt.date) -> dict[dt.date, tuple[Decimal, int]]:
    rows = db.execute(select(Invoice.issue_date, func.coalesce(func.sum(Invoice.total_gross), 0), func.count())
                      .where(*_issued(company_id), Invoice.issue_date >= start, Invoice.issue_date <= end)
                      .group_by(Invoice.issue_date)).all()
    return {d: (Decimal(s), n) for d, s, n in rows}


def _pct(now: Decimal, before: Decimal) -> int | None:
    if not before:
        return None
    return int(round((now - before) / before * 100))


def long_date(d: dt.date) -> str:
    return f"{WEEKDAYS[d.weekday()]}, {d.day} {MONTHS_GEN[d.month - 1]}"


def hero(db: Session, company_id: int, period: str, today: dt.date) -> dict:
    """Duza liczba, porownanie i kolumny wykresu dla wybranego okresu."""
    period = period if period in PERIODS else "dzis"
    days = PERIODS[period][1]
    if period == "dzis":
        cur_start = cur_end = today
        prev_start = prev_end = today - dt.timedelta(days=7)
        compare = f"vs {WEEKDAYS[today.weekday()]} tydzień temu"
        title = "Sprzedaż dziś"
    else:
        n = int(period)
        cur_start, cur_end = today - dt.timedelta(days=n - 1), today
        prev_start, prev_end = cur_start - dt.timedelta(days=n), cur_start - dt.timedelta(days=1)
        compare = f"vs poprzednie {n} dni"
        title = f"Sprzedaż {n} dni"
    chart_start = today - dt.timedelta(days=days - 1)
    data = daily_sales(db, company_id, min(chart_start - dt.timedelta(days=7), prev_start), today)

    def total(a: dt.date, b: dt.date) -> tuple[Decimal, int]:
        s, n = Decimal("0"), 0
        for d, (v, c) in data.items():
            if a <= d <= b:
                s, n = s + v, n + c
        return s, n

    cur, cur_n = total(cur_start, cur_end)
    prev, _ = total(prev_start, prev_end)
    cols = []
    for i in range(days):
        d = chart_start + dt.timedelta(days=i)
        v = data.get(d, (Decimal("0"), 0))[0]
        w = data.get(d - dt.timedelta(days=7), (Decimal("0"), 0))[0]  # ten sam dzien tydzien wczesniej
        cols.append({"d": d, "v": v, "w": w, "n": data.get(d, (0, 0))[1]})
    top = max([c["v"] for c in cols] + [c["w"] for c in cols] + [Decimal("1")])
    for c in cols:
        c["dots"] = int((c["v"] / top * DOTS).to_integral_value(rounding="ROUND_CEILING")) if c["v"] > 0 else 0
        c["ghost"] = int((c["w"] / top * DOTS).to_integral_value(rounding="ROUND_CEILING")) if c["w"] > 0 else 0
    best = max(cols, key=lambda c: c["v"])
    return {"period": period, "title": title, "value": cur, "count": cur_n, "prev": prev, "pct": _pct(cur, prev),
            "compare": compare, "avg": (cur / cur_n) if cur_n else Decimal("0"), "cols": cols,
            "best": best if best["v"] > 0 else None, "dots": DOTS, "today": today}


def queue(db: Session, company_id: int, today: dt.date, ksef_on: bool = False, employees: bool = False) -> dict:
    """Sprawy czekajace na decyzje: koszty do weryfikacji, nowe zamowienia, faktury po terminie
    oraz (modul Pracownicy) wnioski pracownikow i prosby o poprawke czasu pracy."""
    items: list[dict] = []
    staff_n = 0
    if employees:
        from . import pracownicy
        from .models import Absence, TimeCorrection

        staff_n = pracownicy.pending_count(db, company_id)
        for a in db.scalars(select(Absence).where(Absence.company_id == company_id, Absence.status == "pending")
                            .order_by(Absence.created_at, Absence.id).limit(QUEUE_PER_KIND)):
            items.append({"kind": "staff", "id": a.id, "tag": "Wniosek", "href": "/pracownicy/wnioski",
                          "title": a.employee.name, "cid": None, "amount": None, "currency": "PLN",
                          "sub": pracownicy.describe(a), "since": a.created_at.date() if a.created_at else None})
        for a in pracownicy.change_requests(db, company_id)[:QUEUE_PER_KIND]:
            items.append({"kind": "staff", "id": a.id, "tag": "Zmiana dat", "href": "/pracownicy/wnioski",
                          "title": a.employee.name, "cid": None, "amount": None, "currency": "PLN",
                          "sub": f"{pracownicy.describe(a)} → {pracownicy.span(a.change_from, a.change_to)}",
                          "since": None})
        for c in db.scalars(select(TimeCorrection).where(TimeCorrection.company_id == company_id,
                                                         TimeCorrection.status == "open")
                            .order_by(TimeCorrection.created_at, TimeCorrection.id).limit(QUEUE_PER_KIND)):
            items.append({"kind": "staff", "id": c.id, "tag": "Poprawka czasu",
                          "href": f"/pracownicy/{c.employee_id}/czas?m={c.day:%Y-%m}", "title": c.employee.name,
                          "cid": None, "amount": None, "currency": "PLN", "sub": f"{c.day:%d.%m}: {c.text[:120]}",
                          "since": c.created_at.date() if c.created_at else None})
        terms = pracownicy.expiring(db, company_id, today)  # badania, BHP, uprawnienia: po terminie albo do 30 dni
        staff_n += len(terms)
        for t in terms[:QUEUE_PER_KIND]:
            d = t["doc"]
            items.append({"kind": "staff", "id": d.id, "tag": "Dokument", "href": f"/pracownicy/{d.employee_id}#dokumenty",
                          "title": d.employee.name, "cid": None, "amount": None, "currency": "PLN",
                          "sub": f"{t['label']}: " + ("po terminie od " if t["state"] == "over" else "ważny do ")
                          + f"{d.valid_until:%d.%m.%Y}", "since": d.valid_until if t["state"] == "over" else None})
    costs_q = select(PurchaseInvoice).where(PurchaseInvoice.company_id == company_id, PurchaseInvoice.status == "new")
    costs_n = db.scalar(select(func.count()).select_from(costs_q.subquery())) or 0
    for p in db.scalars(costs_q.order_by(PurchaseInvoice.issue_date.asc(), PurchaseInvoice.id.asc())
                        .limit(QUEUE_PER_KIND)):
        items.append({"kind": "cost", "id": p.id, "tag": "Koszt", "href": f"/koszty/{p.id}",
                      "title": f"{p.seller_name or p.seller_nip or 'Dostawca'}", "cid": p.contractor_id,
                      "amount": p.gross, "currency": p.currency,
                      "sub": f"Faktura {p.invoice_number}" + (f" · termin {p.due_date:%d.%m}" if p.due_date else ""),
                      "since": p.issue_date})
    orders_q = select(Order).where(Order.company_id == company_id, Order.status == "new", Order.direction == "sale")
    orders_n = db.scalar(select(func.count()).select_from(orders_q.subquery())) or 0
    for o in db.scalars(orders_q.order_by(Order.issue_date.asc(), Order.id.asc()).limit(QUEUE_PER_KIND)):
        items.append({"kind": "order", "id": o.id, "tag": "Zamówienie", "href": f"/zamowienia/{o.id}",
                      "title": o.recipient_name or o.title or o.display_number, "amount": o.total_gross,
                      "cid": o.contractor_id if o.recipient_name else None,
                      "currency": "PLN",
                      "sub": " · ".join(x for x in (o.display_number, o.channel_label if o.channel else "",
                                                    f"termin {o.due_date:%d.%m}" if o.due_date else "") if x),
                      "since": o.issue_date})
    over_cond = [*_issued(company_id), Invoice.paid < Invoice.total_gross, Invoice.due_date < today]
    over_n, over_sum = db.execute(select(func.count(), func.coalesce(func.sum(Invoice.total_gross - Invoice.paid), 0))
                                  .where(*over_cond)).one()
    oldest = None
    for i in db.scalars(select(Invoice).where(*over_cond).order_by(Invoice.due_date.asc()).limit(QUEUE_PER_KIND)):
        oldest = oldest or i
        items.append({"kind": "overdue", "id": i.id, "tag": "Po terminie", "href": f"/faktury/{i.id}",
                      "title": i.buyer_name, "cid": i.contractor_id, "amount": i.to_pay, "currency": "PLN",
                      "sub": f"{i.display_number} · {i.days_overdue} dni po terminie", "since": i.due_date})
    for it in items:
        it["age"] = age(it["since"], today)
    waits = [(today - it["since"]).days for it in items if it["since"]]
    ksef_todo = 0
    if ksef_on:
        ksef_todo = db.scalar(select(func.count()).select_from(Invoice).where(
            *_issued(company_id), Invoice.ksef_status.in_(("", "rejected", "error")))) or 0
    return {"items": items, "total": costs_n + orders_n + over_n + staff_n, "costs": costs_n, "orders": orders_n,
            "staff": staff_n,
            "overdue": over_n, "overdue_sum": Decimal(over_sum), "oldest": oldest, "ksef_todo": ksef_todo,
            "avg_wait": round(sum(waits) / len(waits)) if waits else None}


def age(d: dt.date | None, today: dt.date) -> str:
    if not d:
        return ""
    n = (today - d).days
    if n <= 0:
        return "dziś"
    if n < 30:
        return f"{n} d"
    if n < 365:
        return f"{n // 30} mies."
    return f"{n // 365} l."


def alert(q: dict, bank_warnings: list[str]) -> dict | None:
    """Jeden najwazniejszy komunikat z przyciskiem akcji (pasek pod wykresem)."""
    if q["overdue"]:
        n = q["overdue"]
        word = "faktura" if n == 1 else ("faktury" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "faktur")
        old = q["oldest"]
        return {"level": "due", "text": f"{n} {word} po terminie",
                "more": f"na {format_money(q['overdue_sum'])} zł"
                        + (f". Najdłużej czeka {old.buyer_name}, {old.days_overdue} dni." if old else "."),
                "btn": "Przypomnij klientom", "href": "/naleznosci?filtr=po-terminie",
                "link": "Lista", "link_href": "/naleznosci?filtr=po-terminie"}
    if bank_warnings:
        return {"level": "warn", "text": "Bank", "more": bank_warnings[0], "btn": "Odnów zgodę",
                "href": "/bank/polaczenie", "link": "", "link_href": ""}
    if q["ksef_todo"]:
        return {"level": "warn", "text": f"{q['ksef_todo']} do wysłania do KSeF",
                "more": "Wystawione faktury czekają na zatwierdzenie w KSeF.", "btn": "Pokaż faktury",
                "href": "/faktury?ksef=do-wyslania", "link": "", "link_href": ""}
    if q["costs"]:
        return {"level": "m", "text": f"{q['costs']} kosztów do weryfikacji",
                "more": "Sprawdź je jeden po drugim.", "btn": "Weryfikuj po kolei",
                "href": "/koszty", "link": "", "link_href": ""}
    return None
