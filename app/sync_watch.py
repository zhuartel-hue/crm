"""Straznik pobierania danych z serwisow zewnetrznych (KSeF, bank, poczta, sklepy).

Wlasciciel, 2.12.2026: pobieranie kosztow z KSeF dla Margot stalo 6 dni i nikt tego nie zauwazyl. Ten modul co
godzine sprawdza kazde zrodlo kazdej firmy. Gdy zrodlo nie dziala dluzej niz jego prog (blad albo brak udanego
pobrania), firma dostaje powiadomienie w programie (dzwonek, telefon), a wlasciciel Sygnavo mail.
Jedno powiadomienie na zrodlo na dobe. Czas pierwszego bledu trzymamy w app_settings (nie w pamieci procesu).
"""
from __future__ import annotations

import datetime as dt
import json
import logging
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import AppSetting, BankConnection, Company, Integration, MailAccount

log = logging.getLogger(__name__)

SETTING = "straz_pobierania"
# po jakim czasie bez udanego pobrania zglaszamy (zrodla pobieraja co kilka minut do kilku godzin)
LIMITS = {"ksef": dt.timedelta(hours=24), "bank": dt.timedelta(hours=24), "poczta": dt.timedelta(hours=2),
          "sklep": dt.timedelta(hours=6)}
LABELS = {"ksef": "Pobieranie kosztów z KSeF", "bank": "Pobieranie wyciągów z banku", "poczta": "Odbieranie poczty",
          "sklep": "Pobieranie zamówień"}
PATHS = {"ksef": "/koszty", "bank": "/bank", "poczta": "/ustawienia/poczta", "sklep": "/ustawienia/integracje"}


@dataclass
class Problem:
    key: str           # np. "ksef:1", "bank:7"
    source: str        # ksef | bank | poczta | sklep
    company_id: int
    name: str          # co nie dziala, np. "info@ipkam.pl"
    error: str
    since: dt.datetime  # od kiedy nie dziala (UTC, bez strefy)


def _utc() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(tzinfo=None)


def _failing(now: dt.datetime, last_ok: dt.datetime | None, error: str, limit: dt.timedelta,
             local_times: bool = False) -> bool:
    """Zrodlo nie dziala, gdy ma blad albo od ostatniego udanego pobrania minelo wiecej niz prog."""
    if error:
        return True
    if last_ok is None:
        return False  # jeszcze nigdy nie pobieralo (np. dopiero podlaczone): bez alarmu
    if local_times:  # czas zapisany w Warszawie
        from zoneinfo import ZoneInfo
        last_ok = last_ok.replace(tzinfo=ZoneInfo("Europe/Warsaw")).astimezone(dt.UTC).replace(tzinfo=None)
    return now - last_ok > limit


def current(db: Session, now: dt.datetime | None = None) -> list[tuple[str, str, int, str, str]]:
    """Zrodla, ktore teraz nie dzialaja: (klucz, zrodlo, firma, nazwa, blad)."""
    from .ksef import service as ksef_service

    now = now or _utc()
    out = []
    for c in db.scalars(select(Company).order_by(Company.id)):
        if ksef_service.enabled(c) and _failing(now, c.ksef_purchase_synced_at, c.ksef_purchase_error or "",
                                                LIMITS["ksef"], local_times=True):
            out.append((f"ksef:{c.id}", "ksef", c.id, "KSeF", c.ksef_purchase_error
                        or "Brak udanego pobrania od " + (c.ksef_purchase_synced_at or now).strftime("%d.%m %H:%M")))
    for b in db.scalars(select(BankConnection).where(BankConnection.state.in_(("active", "expired", "error")))):
        err = b.last_error or ("Zgoda w banku wygasła. Odnów połączenie." if b.state == "expired" else "")
        if _failing(now, b.last_sync, err, LIMITS["bank"]):
            out.append((f"bank:{b.id}", "bank", b.company_id, b.aspsp_name or "bank", err or "Brak udanego pobrania"))
    for a in db.scalars(select(MailAccount).where(MailAccount.active.is_(True), MailAccount.imap_host != "")):
        if a.last_error:
            out.append((f"poczta:{a.id}", "poczta", a.company_id, a.email, a.last_error))
    for i in db.scalars(select(Integration).where(Integration.state.in_(("active", "error")))):
        if i.last_error or i.state == "error":
            out.append((f"sklep:{i.id}", "sklep", i.company_id, getattr(i, "name", "") or i.kind,
                        i.last_error or "Błąd połączenia"))
    return out


def _load(db: Session) -> dict:
    row = db.get(AppSetting, SETTING)
    try:
        return json.loads(row.value) if row and row.value else {}
    except ValueError:
        return {}


def _save(db: Session, data: dict) -> None:
    row = db.get(AppSetting, SETTING)
    if row is None:
        row = AppSetting(key=SETTING, value="")
        db.add(row)
    row.value = json.dumps(data, ensure_ascii=False)


def scan(db: Session, now: dt.datetime | None = None) -> list[Problem]:
    """Sprawdza zrodla, zapamietuje poczatek awarii i zglasza te, ktore nie dzialaja dluzej niz prog."""
    from . import notify, owner_notify

    now = now or _utc()
    state = _load(db)
    seen: dict[str, str] = {}
    problems: list[Problem] = []
    for key, source, company_id, name, error in current(db, now):
        since = dt.datetime.fromisoformat(state.get(key) or now.isoformat())
        seen[key] = since.isoformat()
        # poczta: blad przy pojedynczej probie bywa chwilowy, zglaszamy dopiero gdy trwa dluzej niz prog;
        # pozostale zrodla maja w progu juz czas od ostatniego udanego pobrania
        if source == "poczta" and now - since < LIMITS["poczta"]:
            continue
        problems.append(Problem(key, source, company_id, name, error, since))
    _save(db, seen)  # zrodla, ktore znow dzialaja, znikaja ze stanu
    day = now.date().isoformat()
    for p in problems:
        company = db.get(Company, p.company_id)
        short = company.short_name if company else str(p.company_id)
        notify.emit(db, p.company_id, "blad_pobierania", f"{short}: {LABELS[p.source].lower()} nie działa",
                    f"{p.name}: {p.error}"[:500], PATHS[p.source], dedupe_key=f"blad_pobierania:{p.key}:{day}")
    if problems and not _owner_sent_today(db, day):
        lines = [f"- {(db.get(Company, p.company_id) or Company(short_name='?')).short_name} · {LABELS[p.source]} "
                 f"({p.name}) nie działa od {p.since:%d.%m.%Y %H:%M} UTC: {p.error[:300]}" for p in problems]
        owner_notify.queue(db, "awaria", f"Sygnavo: {len(problems)} {'źródło' if len(problems) == 1 else 'źródła'} "
                           f"pobierania nie działa ({day})", "\n".join(lines))
    db.commit()
    return problems


def _owner_sent_today(db: Session, day: str) -> bool:
    from .models import SygnavoNotice

    return bool(db.scalar(select(SygnavoNotice.id).where(SygnavoNotice.kind == "awaria",
                                                         SygnavoNotice.subject.like(f"%({day})"))))


def for_company(db: Session, company_id: int, now: dt.datetime | None = None) -> list[tuple[str, str]]:
    """Komunikaty na Start dla firmy: (tekst, adres). Bez zapisu; bank pokazuje juz Start osobno."""
    now = now or _utc()
    state = _load(db)
    out = []
    for key, source, cid, name, error in current(db, now):
        if cid != company_id or source == "bank":
            continue
        since = dt.datetime.fromisoformat(state[key]) if key in state else now
        if source == "poczta" and now - since < LIMITS["poczta"]:
            continue
        out.append((f"{LABELS[source]} nie działa ({name}): {error[:200]}", PATHS[source]))
    return out
