"""Zaplanowana wysylka maili ("Zaplanuj"): mail czeka w folderze Zaplanowane i wychodzi o wskazanej
godzinie (czas polski) ze skrzynki wybranej w polu "Od". Wysylke wykonuje zadanie w tle "mail-scheduled"
(blokada w PostgreSQL: jeden proces naraz), a przed wyslaniem mail dostaje stan "sending" zapisany w bazie,
wiec ten sam mail nigdy nie wyjdzie dwa razy.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import MailAccount, MailMessage
from . import service as mail
from .service import MailError

LOCAL_TZ = ZoneInfo("Europe/Warsaw")
log = logging.getLogger("sygnavo.mail-scheduled")

DAYS = ["pon.", "wt.", "śr.", "czw.", "pt.", "sob.", "niedz."]
MONTHS = ["sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru"]
MAX_AHEAD = dt.timedelta(days=366)


def now() -> dt.datetime:
    """Teraz w Polsce, bez strefy (tak zapisujemy terminy wysylki)."""
    return dt.datetime.now(LOCAL_TZ).replace(tzinfo=None, second=0, microsecond=0)


def label(when: dt.datetime | None, year: bool = False) -> str:
    """Np. "pt. 4 gru, 8:00" (z rokiem: "pt. 4 gru 2026, 8:00")."""
    if when is None:
        return ""
    y = f" {when.year}" if year else ""
    return f"{DAYS[when.weekday()]} {when.day} {MONTHS[when.month - 1]}{y}, {when.hour}:{when.minute:02d}"


def presets(ref: dt.datetime | None = None) -> list[dict]:
    """Szybkie terminy: jutro 8:00, jutro 13:00, najblizszy poniedzialek 8:00, za 1 godzine.
    Po polnocy (przed 8:00) "jutro rano" to juz dzis rano."""
    ref = ref or now()
    morning = ref.date() if ref.hour < 7 else ref.date() + dt.timedelta(days=1)
    word = "Dziś" if morning == ref.date() else "Jutro"
    monday = ref.date() + dt.timedelta(days=(7 - ref.weekday()) % 7 or 7)
    hour = (ref + dt.timedelta(hours=1))
    hour = hour.replace(minute=(hour.minute // 5) * 5)
    out = [
        (f"{word} 8:00", dt.datetime.combine(morning, dt.time(8))),
        (f"{word} 13:00", dt.datetime.combine(morning, dt.time(13))),
        ("Pon. 8:00", dt.datetime.combine(monday, dt.time(8))),
        ("Za 1 godz.", hour),
    ]
    seen, res = set(), []
    for name, when in out:
        if when <= ref or when in seen:
            continue
        seen.add(when)
        res.append({"name": name, "date": when.strftime("%Y-%m-%d"), "time": when.strftime("%H:%M"),
                    "label": label(when)})
    return res


def default_when(ref: dt.datetime | None = None) -> dt.datetime:
    p = presets(ref)[0]
    return dt.datetime.strptime(f"{p['date']} {p['time']}", "%Y-%m-%d %H:%M")


def parse_time(value: str) -> dt.time:
    """Godzina wpisana recznie: 8, 08, 830, 0830, 8:30, 8.30, 8 30 -> 08:30. ValueError, gdy to nie godzina."""
    v = re.sub(r"[.,\-h ]", ":", (value or "").strip())
    m = re.fullmatch(r"(\d{1,2})(?::?(\d{2}))?", v) or re.fullmatch(r"(\d{1,2}):(\d{1,2})", v)
    if not m:
        raise ValueError(value)
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    if h > 23 or mi > 59:
        raise ValueError(value)
    return dt.time(h, mi)


def parse(date_s: str, time_s: str, ref: dt.datetime | None = None) -> dt.datetime:
    """Data (RRRR-MM-DD albo DD.MM.RRRR) i godzina (GG:MM) w czasie polskim. ValueError z opisem po polsku."""
    ref = ref or now()
    date_s, time_s = (date_s or "").strip(), (time_s or "").strip()
    if not date_s or not time_s:
        raise ValueError("Wpisz datę i godzinę wysyłki.")
    d = None
    for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            d = dt.datetime.strptime(date_s, fmt).date()
            break
        except ValueError:
            pass
    if d is None:
        raise ValueError("Niepoprawna data wysyłki.")
    try:
        t = parse_time(time_s)
    except ValueError:
        raise ValueError("Niepoprawna godzina wysyłki.") from None
    when = dt.datetime.combine(d, t)
    if when <= ref:
        raise ValueError(f"Termin {label(when, True)} już minął. Wybierz późniejszy albo kliknij „Wyślij”.")
    if when - ref > MAX_AHEAD:
        raise ValueError("Wysyłkę można zaplanować najwyżej na rok do przodu.")
    return when


def meta(m: MailMessage) -> dict:
    try:
        return json.loads(m.send_meta or "{}") or {}
    except ValueError:
        return {}


def find_twin(db: Session, account_id: int, to: str, subject: str, body: str, when: dt.datetime,
              invoice_id: int | None) -> MailMessage | None:
    """Ten sam mail juz czeka w Zaplanowanych (ta sama skrzynka, odbiorca, temat, tresc, termin, faktura)."""
    rows = db.scalars(select(MailMessage).where(
        MailMessage.direction == "sch", MailMessage.account_id == account_id, MailMessage.send_at == when,
        MailMessage.to_addrs == to, MailMessage.subject == subject)).all()
    return next((m for m in rows if (m.body_text or "") == (body or "") and m.invoice_id == invoice_id), None)


def deliver(db: Session, m: MailMessage, actor: str) -> MailMessage:
    """Wysyla zaplanowany mail teraz (zadanie w tle albo "Wyslij teraz"). Po wyslaniu kopia jest w Wyslanych,
    a zaplanowany wpis znika. Blad: MailError, wpis zostaje w Zaplanowanych ze stanem "error"."""
    from .. import brands, offers, orders, payments
    from ..models import Invoice, Offer, Order
    from ..services import audit

    acc: MailAccount = m.account
    info = meta(m)
    if acc is None or not acc.active:
        raise MailError("Skrzynka nadawcy jest wyłączona albo usunięta.")
    files = [(a.filename, a.content_type, a.data) for a in m.attachments if a.stored]
    inv = db.get(Invoice, m.invoice_id) if m.invoice_id else None
    if inv is not None and inv.company_id != acc.company_id:
        inv = None
    orig = db.get(MailMessage, int(info.get("reply_id") or 0)) if str(info.get("reply_id") or "").isdigit() else None
    if orig is not None and (orig.account is None or orig.account.company_id != acc.company_id or info.get("quote") == "0"):
        orig = None
    sent = mail.send(db, acc, m.to_addrs, m.subject, m.body_text, cc=m.cc_addrs, attachments=files,
                     in_reply_to=m.in_reply_to, invoice_id=inv.id if inv else None,
                     brand=brands.own(db, acc.company_id, info.get("brand_id")),
                     quote=(mail.forward_quote(orig) if info.get("fwd") == "1" else mail.reply_quote(orig)) if orig else None, body_html=m.body_html or "")
    if inv is not None and info.get("reminder") == "1":
        payments.record_reminder(inv)
    offer = db.get(Offer, int(info.get("offer_id") or 0)) if info.get("offer_id") else None
    if offer is not None and offer.company_id == acc.company_id:
        offers.mark_sent(offer)
    order = db.get(Order, int(info.get("order_id") or 0)) if info.get("order_id") else None
    if order is not None and order.company_id == acc.company_id:
        audit(db, actor, "order.mail", f"Zamówienie {order.display_number} wysłane do {m.to_addrs}",
              company_id=acc.company_id, entity="order", entity_id=order.id)
    planned = label(m.send_at, True)
    audit(db, actor, "mail.send", f"E-mail z {acc.email} do {m.to_addrs}: {m.subject[:120]}"
          + (f" (zaplanowany na {planned})" if planned else ""),
          company_id=acc.company_id, entity="invoice" if inv else "mail",
          entity_id=inv.id if inv else (sent.id if sent else None))
    db.delete(m)
    db.flush()
    return sent


def run_due(db: Session) -> int:
    """Wysyla zaplanowane maile, ktorych termin minal. Zwraca liczbe wyslanych."""
    due = db.scalars(select(MailMessage.id).where(
        MailMessage.direction == "sch", MailMessage.send_state == "", MailMessage.send_at <= now())
        .order_by(MailMessage.send_at, MailMessage.id).limit(50)).all()
    n = 0
    for mid in due:
        m = db.get(MailMessage, mid)
        if m is None or m.direction != "sch" or m.send_state != "":
            continue
        # Najpierw zapis "w trakcie": gdyby proces padl w polowie, mail nie wyjdzie drugi raz automatycznie.
        m.send_state, m.send_error = "sending", ""
        db.commit()
        try:
            deliver(db, m, "system (zaplanowana wysyłka)")
            db.commit()
            n += 1
        except MailError as e:
            db.rollback()
            m = db.get(MailMessage, mid)
            if m is not None:
                m.send_state, m.send_error = "error", str(e)[:500]
                db.commit()
            log.warning("Zaplanowany mail %s nie został wysłany: %s", mid, e)
        except Exception as e:  # noqa: BLE001
            db.rollback()
            m = db.get(MailMessage, mid)
            if m is not None:
                m.send_state, m.send_error = "error", f"Błąd programu: {e}"[:500]
                db.commit()
            log.exception("Zaplanowany mail %s: błąd", mid)
    return n


def for_document(db: Session, company_id: int, kind: str, doc_id: int) -> list[MailMessage]:
    """Zaplanowane maile tej firmy dotyczace faktury / oferty / zamowienia (do informacji na dokumencie)."""
    accs = select(MailAccount.id).where(MailAccount.company_id == company_id)
    rows = db.scalars(select(MailMessage).where(MailMessage.account_id.in_(accs), MailMessage.direction == "sch")
                      .order_by(MailMessage.send_at)).all()
    if kind == "invoice":
        return [m for m in rows if m.invoice_id == doc_id]
    key = {"offer": "offer_id", "order": "order_id"}[kind]
    return [m for m in rows if int(meta(m).get(key) or 0) == doc_id]
