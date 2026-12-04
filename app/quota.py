"""Limity planow: miejsce na dane i liczba faktur w miesiacu (decyzje wlasciciela 30.11.2026).

Miejsce:
- Pula organizacji = suma GB jej aktywnych uzytkownikow wedlug planu (Start 1, Faktury 5, Firma 10, Handel 20,
  Biznes 50 GB na osobe; konto magazynowe 2 GB) + dokupione pakiety (+10 GB 9 zl, +100 GB 49 zl, +1 TB 299 zl
  miesiecznie). GB na osobe ustawia sie w Panelu Sygnavo -> Plany. Plan wewnetrzny: bez limitu.
- Do puli wliczaja sie tresci maili i wszystkie pliki (app/storage_usage.py).
- Przy 80% i 100% wlasciciel organizacji dostaje maila (raz na prog), a w programie widac pasek.
- Ponad limitem: nie mozna dodac nowego pliku; poczta dalej przychodzi (tresc zawsze), ale nowe zalaczniki
  zostaja na serwerze poczty i pobieraja sie po kliknieciu. Nic nie jest kasowane.

Faktury:
- Plan z limitem faktur (Start: 5 w miesiacu, z KSeF) po okresie probnym nie wystawi kolejnej faktury w tym
  miesiacu (proformy sie nie licza). Moduly spoza planu sa wtedy tylko do odczytu (app/features.py).
"""
from __future__ import annotations

import datetime as dt
import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import clock
from . import features, storage_usage
from .models import Company, Invoice, Organisation, User

log = logging.getLogger(__name__)

GB = 1024 ** 3
LIGHT_ROLES = ("magazyn",)
# Konto pracownika (modul Pracownicy, 9 zl za osobe) nie powieksza puli miejsca organizacji.
NO_GB_ROLES = ("pracownik",)
LIGHT_GB = 2
# Pakiety dodatkowego miejsca: klucz -> (GB, cena netto zl / mies.)
PACKS: dict[str, tuple[int, int]] = {"10": (10, 9), "100": (100, 49), "1000": (1000, 299)}
WARN_PCT = 80


def _today() -> dt.date:
    return clock.today_local()


def org_of_company(db: Session, company_id: int) -> Organisation | None:
    oid = db.scalar(select(Company.organisation_id).where(Company.id == company_id))
    return db.get(Organisation, oid) if oid else None


def unlimited(org: Organisation | None) -> bool:
    return org is None or org.plan == features.INTERNAL


def extra_gb(org: Organisation) -> int:
    if not org.storage_extra_gb:
        return 0
    if org.storage_extra_until is not None and org.storage_extra_until < _today():
        return 0
    return int(org.storage_extra_gb)


def limit_bytes(db: Session, org: Organisation) -> int | None:
    """Pula miejsca w bajtach; None = bez limitu (plan wewnetrzny albo plan z 0 GB na osobe)."""
    if unlimited(org):
        return None
    info = features.plan_info(db, features.effective_plan(org))
    per_user = int(info.get("gb", 0)) if info else 0
    if per_user <= 0:
        return None  # plan bez ustawionego limitu miejsca
    roles = [r for r in db.scalars(select(User.role).where(User.organisation_id == org.id, User.active.is_(True))).all()
             if r not in NO_GB_ROLES] or ["wlasciciel"]
    total_gb = sum(min(LIGHT_GB, per_user) if r in LIGHT_ROLES else per_user for r in roles)
    return (total_gb + extra_gb(org)) * GB


def measure(db: Session, org: Organisation) -> int:
    """Liczy zajetosc od nowa i zapisuje ja w organizacji."""
    used = storage_usage.for_organisation(db, org.id)["total"]
    org.storage_used = used
    org.storage_checked_at = dt.datetime.now(dt.UTC).replace(tzinfo=None)
    return used


def state(db: Session, org: Organisation | None, fresh: bool = False) -> dict:
    """{"used", "limit" (None = bez limitu), "pct", "over", "warn"} z ostatniego pomiaru (fresh=True liczy teraz)."""
    if org is None:
        return {"used": 0, "limit": None, "pct": 0, "over": False, "warn": False}
    used = measure(db, org) if fresh or org.storage_checked_at is None else int(org.storage_used or 0)
    limit = limit_bytes(db, org)
    pct = int(used * 100 / limit) if limit else 0
    return {"used": used, "limit": limit, "pct": pct, "over": bool(limit) and used >= limit,
            "warn": bool(limit) and pct >= WARN_PCT}


class QuotaError(Exception):
    pass


def check_upload(db: Session, company_id: int, add_bytes: int) -> None:
    """Rzuca QuotaError, gdy nowy plik nie miesci sie w puli organizacji."""
    org = org_of_company(db, company_id)
    if unlimited(org):
        return
    st = state(db, org, fresh=True)
    if st["limit"] is not None and st["used"] + add_bytes > st["limit"]:
        raise QuotaError(f"Brak miejsca na dane: zajęte {storage_usage.human(st['used'])} z "
                         f"{storage_usage.human(st['limit'])}. Dokup miejsce albo zmień plan w Ustawienia → "
                         "Plan i płatność, albo usuń niepotrzebne pliki.")


def room(db: Session, company_id: int) -> int | None:
    """Ile bajtow zostalo w puli organizacji tej firmy (liczone teraz); None = bez limitu."""
    org = org_of_company(db, company_id)
    if unlimited(org):
        return None
    st = state(db, org, fresh=True)
    return None if st["limit"] is None else max(0, st["limit"] - st["used"])


FULL_MSG = "Brak miejsca na dane, pominięte: {names}. Dokup miejsce w Ustawienia → Plan i płatność."


def note_added(db: Session, company_id: int, add_bytes: int) -> None:
    """Po dodaniu pliku: dopisuje rozmiar do ostatniego pomiaru (bez liczenia wszystkiego od nowa)."""
    org = org_of_company(db, company_id)
    if org is not None and org.storage_checked_at is not None:
        org.storage_used = int(org.storage_used or 0) + int(add_bytes)


def mail_keep_attachments(db: Session, company_id: int) -> bool:
    """Czy zapisywac nowe zalaczniki maili tej firmy (False, gdy organizacja jest ponad limitem).
    Wynik zapamietany na czas sesji bazy (jedna synchronizacja poczty)."""
    key = ("quota_mail_keep", company_id)
    if key not in db.info:
        org = org_of_company(db, company_id)
        db.info[key] = unlimited(org) or not state(db, org)["over"]
    return db.info[key]


# --- faktury -----------------------------------------------------------------------------------------

def invoice_limit(db: Session, org: Organisation | None) -> int:
    """Limit faktur w miesiacu dla organizacji; 0 = bez limitu (takze w okresie probnym i dla planu wewnetrznego)."""
    if unlimited(org) or features.in_trial(org):
        return 0
    info = features.plan_info(db, features.effective_plan(org))
    return int(info.get("invoices", 0)) if info else 0


def check_invoice(db: Session, invoice: Invoice) -> None:
    """Rzuca ValueError, gdy plan nie pozwala wystawic kolejnej faktury w miesiacu daty wystawienia."""
    if invoice.kind == "proforma":
        return
    org = org_of_company(db, invoice.company_id)
    limit = invoice_limit(db, org)
    if not limit:
        return
    day = invoice.issue_date or _today()
    start = day.replace(day=1)
    end = (start + dt.timedelta(days=32)).replace(day=1)
    ids = select(Company.id).where(Company.organisation_id == org.id)
    n = db.scalar(select(func.count(Invoice.id)).where(Invoice.company_id.in_(ids), Invoice.status == "issued",
                                                      Invoice.kind != "proforma", Invoice.issue_date >= start,
                                                      Invoice.issue_date < end)) or 0
    if n >= limit:
        name = (features.plan_info(db, features.effective_plan(org)) or {}).get("name", "")
        raise ValueError(f"Plan {name} pozwala wystawić {limit} faktur w miesiącu, ten limit jest już wykorzystany. "
                         "Zmień plan w Ustawienia → Plan i płatność, żeby wystawiać bez limitu.")


# --- zadanie w tle: pomiar i ostrzezenia -------------------------------------------------------------

def _owner_emails(db: Session, org: Organisation) -> list[str]:
    return [e for e in db.scalars(select(User.email).where(User.organisation_id == org.id, User.active.is_(True),
                                                          User.role == "wlasciciel")) if e]


def alert_mail(org: Organisation, st: dict) -> tuple[str, str]:
    used, limit = storage_usage.human(st["used"]), storage_usage.human(st["limit"])
    if st["over"]:
        subject = "Sygnavo: skończyło się miejsce na dane"
        lead = (f"Twoja firma zajmuje {used} z {limit} miejsca na dane. Nowe pliki nie zostaną dodane, a załączniki "
                "nowych maili zostaną na serwerze poczty (otworzysz je jednym kliknięciem). Nic nie zostało usunięte.")
    else:
        subject = f"Sygnavo: zajęte {st['pct']}% miejsca na dane"
        lead = f"Twoja firma zajmuje {used} z {limit} miejsca na dane ({st['pct']}%)."
    body = (f"Dzień dobry,\n\n{lead}\n\nMiejsce dokupisz w Sygnavo: Ustawienia → Plan i płatność "
            "(+10 GB za 9 zł, +100 GB za 49 zł, +1 TB za 299 zł miesięcznie netto) albo zmień plan na wyższy.\n\n"
            "Zespół Sygnavo\n")
    return subject, body


def run_job(db: Session) -> int:
    """Co godzine: przelicza zajetosc wszystkich organizacji i wysyla ostrzezenia 80% / 100% (raz na prog)."""
    from . import tenancy

    sent = 0
    with tenancy.scope(None):
        for org in db.scalars(select(Organisation).order_by(Organisation.id)).all():
            st = state(db, org, fresh=True)
            level = 100 if st["over"] else (WARN_PCT if st["warn"] else 0)
            if level > (org.storage_alert or 0):
                if _send_alert(db, org, st):
                    sent += 1
            org.storage_alert = level
            db.commit()
    return sent


def _send_alert(db: Session, org: Organisation, st: dict) -> bool:
    from . import config
    from .mail import service as mail
    from .recovery import system_mailbox

    to = _owner_emails(db, org)
    acc = system_mailbox(db)
    if not to or acc is None or config.TEST_PANEL:
        return False
    subject, body = alert_mail(org, st)
    try:
        mail.send(db, acc, ", ".join(to), subject, body)
        return True
    except mail.MailError as e:
        log.warning("Ostrzezenie o miejscu (organizacja %s) nie wyszlo: %s", org.id, e)
        return False
