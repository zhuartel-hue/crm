"""Przeniesienie danych z innego programu (Ustawienia -> Przeniesienie danych).

Tylko w jedna strone: Sygnavo czyta dane starego programu, niczego w nim nie zmienia. Klient zleca
przeniesienie na stronie zrodla; zadanie w tle "data-migrations" (app/jobs.py) wykonuje je i pokazuje postep.
Ponowne przeniesienie nie tworzy dubli (source_ref i numer KSeF), wiec mozna je powtorzyc, by dobrac nowe dane.
"""
from __future__ import annotations
from . import clock

import datetime as dt
import json
import logging
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import address as addr
from . import firmao_api, firmao_archive, ifirma, secretbox
from .firmao_archive import sync_sequences
from .ksef import sales as ksef_sales
from .ksef import service as ksef_service
from .models import Company, Contractor, DataMigration
from .services import ServiceError, audit

log = logging.getLogger("sygnavo.migracje")
KSEF_START = dt.date(2026, 2, 1)  # KSeF 2.0: od tego dnia faktury sa w KSeF


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(tzinfo=None)


def latest(db: Session, company_id: int, source: str) -> DataMigration | None:
    return db.scalar(select(DataMigration).where(DataMigration.company_id == company_id,
                                                 DataMigration.source == source).order_by(DataMigration.id.desc()))


def _not_running(db: Session, company: Company, source: str, label: str) -> None:
    running = latest(db, company.id, source)
    if running is not None and (running.status == "queued" or (
            running.status == "running" and running.started_at and now() - running.started_at < dt.timedelta(hours=6))):
        raise ValueError(f"Przenoszenie z {label} już trwa. Poczekaj, aż się skończy.")


def start_ifirma(db: Session, company: Company, login: str, key: str, date_from: dt.date, actor: str,
                 check=True) -> DataMigration:
    """Sprawdza login i klucz jednym zapytaniem i zleca przeniesienie. ValueError z opisem dla klienta."""
    login = (login or "").strip()
    if not login:
        raise ValueError("Wpisz login, którym logujesz się do iFirma.")
    key = ifirma.check_key(key)
    if date_from > clock.today_local():
        raise ValueError("Data „Od dnia” nie może być z przyszłości.")
    _not_running(db, company, "ifirma", "iFirma")
    if check:
        try:
            day = clock.today_local()
            ifirma.Client(login, key, attempts=1).invoices(day, day, 1)
        except ifirma.IfirmaError as e:
            raise ValueError(str(e)) from None
        except Exception:  # noqa: BLE001
            raise ValueError("Nie udało się połączyć z iFirma. Spróbuj za chwilę.") from None
    m = DataMigration(company_id=company.id, source="ifirma", login=login[:200], secret=secretbox.seal(key),
                      date_from=date_from, status="queued", progress="Czeka na start…", created_by=actor[:100])
    db.add(m)
    audit(db, actor, "migration.start", f"Przeniesienie danych z iFirma od {date_from:%d.%m.%Y}",
          company_id=company.id, entity="migration")
    db.commit()
    return m


def start_firmao(db: Session, company: Company, org: str, login: str, password: str, actor: str,
                 check=True) -> DataMigration:
    """Sprawdza dostep do API Firmao jednym zapytaniem i zleca pelne przeniesienie."""
    org = firmao_api.org_id(org)
    client = firmao_api.Client(org, login or "", password or "")  # ValueError przy pustych polach
    _not_running(db, company, "firmao", "Firmao")
    if check:
        try:
            client.check()
        except firmao_api.FirmaoError as e:
            raise ValueError(str(e)) from None
        except Exception:  # noqa: BLE001
            raise ValueError("Nie udało się połączyć z Firmao. Spróbuj za chwilę.") from None
    m = DataMigration(company_id=company.id, source="firmao", login=f"{org}/{login.strip()}"[:200],
                      secret=secretbox.seal(json.dumps({"org": org, "login": login.strip(), "password": password})),
                      date_from=clock.today_local(), status="queued", progress="Czeka na start…", created_by=actor[:100])
    db.add(m)
    audit(db, actor, "migration.start", "Przeniesienie danych z Firmao", company_id=company.id, entity="migration")
    db.commit()
    return m


def _run_firmao(db: Session, company: Company, m: DataMigration, client, progress: Callable) -> dict:
    if client is None:
        cred = json.loads(secretbox.open_(m.secret))
        client = firmao_api.Client(cred["org"], cred["login"], cred["password"])
    data = {}
    for ep in firmao_api.OBJECTS:
        data[ep] = client.all(ep, lambda e, n: progress(f"Firmao: pobieram {NAMES.get(e, e)} ({n})"))
    progress("Firmao: zapisuję w Sygnavo…")
    summary = firmao_archive.import_all(db, data, company, log=lambda text: None)
    db.commit()
    return {"pobrane": {k: len(v) for k, v in data.items()}, "zapisane": summary}


NAMES = {"customers": "klientów", "contacts": "osoby kontaktowe", "products": "produkty", "transactions": "faktury",
         "transactionentries": "pozycje faktur", "storagedocs": "WZ i PZ", "offers": "oferty i zamówienia",
         "salesnotes": "notatki", "tasks": "zadania", "agreements": "umowy", "resources": "sprzęt"}


def _contractor_for(db: Session, company: Company):
    """Nabywca z XML KSeF -> kontrahent w Sygnavo (po NIP albo nowy)."""
    def find(buyer: dict) -> Contractor | None:
        nip = ifirma._nip(buyer.get("nip"))
        name = (buyer.get("name") or "").strip()
        if not nip and not name:
            return None
        c = None
        if nip:
            c = db.scalar(select(Contractor).where(Contractor.company_id == company.id, Contractor.nip == nip).limit(1))
        else:
            c = db.scalar(select(Contractor).where(Contractor.company_id == company.id, Contractor.nip == "",
                                                   Contractor.name == name[:300]).limit(1))
        if c is None:
            street, postal, city = ksef_sales.buyer_parts(buyer)
            c = Contractor(company_id=company.id, name=name[:300] or nip, nip=nip, street=street[:200],
                           postal_code=addr.norm_postal(postal)[:10], city=city[:100], is_company=bool(nip),
                           customer_type="CUSTOMER", source_ref=f"ksef-nabywca:{nip}"[:120] if nip else "")
            db.add(c)
            db.flush()
        return c
    return find


def run_one(db: Session, m: DataMigration, client: ifirma.Client | None = None) -> None:
    company = db.get(Company, m.company_id)
    m.status, m.started_at, m.error = "running", now(), ""
    db.commit()

    def progress(text: str) -> None:
        m.progress = text[:300]
        db.commit()

    result: dict = {}
    if m.source == "firmao":
        try:
            result = _run_firmao(db, company, m, client, progress)
            m.status, m.progress = "done", "Gotowe"
            audit(db, m.created_by or "system", "migration.done", "Przeniesiono dane z Firmao",
                  company_id=company.id, entity="migration")
        except (firmao_api.FirmaoError, ValueError) as e:
            db.rollback()
            m.status, m.error = "error", str(e)[:2000]
        except Exception as e:  # noqa: BLE001
            log.exception("Przeniesienie %s", m.id)
            db.rollback()
            m.status, m.error = "error", f"Nieoczekiwany błąd: {type(e).__name__}. Napisz do nas: info@sygnavo.com."
        _finish(db, m, result)
        return
    try:
        if ksef_service.enabled(company):
            progress("KSeF: pobieram faktury sprzedaży…")
            try:
                result["ksef"] = ksef_sales.fetch_issued(db, company, max(m.date_from, KSEF_START),
                                                         _contractor_for(db, company), progress)
            except ServiceError as e:
                result["ksef_error"] = str(e)[:500]
        else:
            result["ksef_error"] = "KSeF nie jest włączony w Ustawienia → KSeF (pozycje faktur z 2026 r. nie pobrane)."
        progress("iFirma: pobieram faktury i kontrahentów…")
        client = client or ifirma.Client(m.login, secretbox.open_(m.secret))
        result["ifirma"] = ifirma.run(db, company, client, m.date_from, progress)
        result["numeracja"] = sync_sequences(db, company)
        m.status, m.progress = "done", "Gotowe"
        added = result["ifirma"]["added"] + (result.get("ksef") or {}).get("added", 0)
        audit(db, m.created_by or "system", "migration.done", f"Przeniesiono z iFirma: {added} faktur, "
              f"{result['ifirma']['contractors']} kontrahentów", company_id=company.id, entity="migration")
    except (ifirma.IfirmaError, ServiceError, ValueError) as e:
        db.rollback()
        m.status, m.error = "error", str(e)[:2000]
    except Exception as e:  # noqa: BLE001
        log.exception("Przeniesienie %s", m.id)
        db.rollback()
        m.status, m.error = "error", f"Nieoczekiwany błąd: {type(e).__name__}. Napisz do nas: info@sygnavo.com."
    _finish(db, m, result)


def _finish(db: Session, m: DataMigration, result: dict) -> None:
    m.result = json.dumps(result, ensure_ascii=False, default=str)
    m.secret = ""  # dane dostepu do starego programu nie zostaja w Sygnavo po zakonczeniu
    m.finished_at = now()
    db.commit()


def run_pending(db: Session) -> None:
    for m in db.scalars(select(DataMigration).where(DataMigration.status == "queued").order_by(DataMigration.id)):
        run_one(db, m)
