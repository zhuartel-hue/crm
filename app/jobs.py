"""Zadania w tle: poczta, faktury cykliczne, faktury kosztowe z KSeF, bank.

Domyslnie (BACKGROUND_JOBS=app) dzialaja jako watki w procesie aplikacji, jak dotad. Przed
uruchomieniem kilku procesow aplikacji ustawiamy BACKGROUND_JOBS=off w aplikacji i wlaczamy osobny
proces `python -m app.worker` (usluga "worker" w deploy/serwer/docker-compose.yml). Kazde uruchomienie
zadania bierze blokade w PostgreSQL (pg_try_advisory_lock), wiec nawet przy dwoch procesach to samo
zadanie nie wykona sie dwa razy naraz.
"""
from __future__ import annotations

import logging
import threading
import zlib
from dataclasses import dataclass
from typing import Callable

from sqlalchemy import text

from . import config
from .db import SessionLocal, engine


@dataclass(frozen=True)
class Job:
    name: str
    interval: float  # sekundy; <= 0 wylacza zadanie
    first_delay: float | None  # None = pierwszy raz po interval
    run: Callable


def _mail(db):
    from .mail import service as mail
    mail.sync_all(db)


def _mail_scheduled(db):
    from .mail import schedule
    schedule.run_due(db)


def _recurring(db):
    from . import recurring
    recurring.run_due(db)


def _purchases(db):
    from .ksef import purchases
    purchases.fetch_all(db)


def _bank(db):
    from .bank import connect as bank_connect
    bank_connect.sync_all(db)


def _integrations(db):
    from .integrations import service as integrations
    integrations.sync_all(db)


def _push(db):
    from . import notify
    notify.run_job(db)


def _account_mail(db):
    from . import recovery
    recovery.send_pending(db)
    from . import signup
    signup.send_pending(db)
    from . import owner_notify
    owner_notify.send_pending(db)


def _files_sweep(db):
    from . import storage
    storage.sweep_orphans(db)


def _quota(db):
    from . import quota
    quota.run_job(db)


def _sync_watch(db):
    from . import sync_watch
    sync_watch.scan(db)


def _sms_status(db):
    from . import sms
    sms.poll_statuses(db)


def _sms_reminders(db):
    from . import sms_reminders
    sms_reminders.run(db)


def _docs_trash(db):
    from . import dokumenty
    dokumenty.run_job(db)


def _prawo_watch(db):
    from . import prawo_watch
    prawo_watch.check(db)


def _appt_messages(db):
    from . import appt_messages
    appt_messages.run(db)


def _data_migrations(db):
    from . import migracje
    migracje.run_pending(db)


def all_jobs() -> list[Job]:
    return [
        Job("mail-sync", config.MAIL_SYNC_SECONDS, 20, _mail),
        Job("recurring", config.RECURRING_CHECK_MINUTES * 60, 0, _recurring),
        Job("ksef-purchases", config.KSEF_PURCHASE_SYNC_HOURS * 3600, None, _purchases),
        Job("bank-sync", config.BANK_SYNC_HOURS * 3600, 120, _bank),
        Job("integrations-sync", config.INTEGRATIONS_SYNC_MINUTES * 60, 180, _integrations),
        Job("account-mail", config.ACCOUNT_MAIL_SECONDS, 5, _account_mail),
        Job("push-send", config.PUSH_SEND_SECONDS, 30, _push),
        Job("mail-scheduled", config.MAIL_SCHEDULED_SECONDS, 15, _mail_scheduled),
        Job("files-sweep", config.FILES_SWEEP_HOURS * 3600, 3600, _files_sweep),
        Job("docs-trash", config.FILES_SWEEP_HOURS * 3600, 1800, _docs_trash),
        Job("storage-quota", config.QUOTA_CHECK_MINUTES * 60, 600, _quota),
        Job("sync-watch", config.SYNC_WATCH_MINUTES * 60, 900, _sync_watch),
        Job("sms-status", config.SMS_STATUS_MINUTES * 60, 240, _sms_status),
        Job("sms-reminders", config.SMS_STATUS_MINUTES * 60, 300, _sms_reminders),
        Job("appt-messages", config.SMS_STATUS_MINUTES * 60, 330, _appt_messages),
        Job("prawo-watch", config.PRAWO_WATCH_HOURS * 3600, 3600, _prawo_watch),
        Job("data-migrations", config.DATA_MIGRATION_SECONDS, 10, _data_migrations),
    ]


def run_once(job: Job) -> bool:
    """Jedno wykonanie zadania pod blokada. False = inny proces wlasnie je wykonuje."""
    log = logging.getLogger(f"sygnavo.{job.name}")
    if engine.dialect.name != "postgresql":
        with SessionLocal() as db:
            job.run(db)
        return True
    key = zlib.crc32(f"sygnavo-job:{job.name}".encode())
    with engine.connect() as conn:
        if not conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": key}).scalar():
            log.info("Zadanie %s działa już w innym procesie, pomijam", job.name)
            return False
        try:
            with SessionLocal() as db:
                job.run(db)
        finally:
            conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": key})
            conn.commit()
    return True


def _loop(job: Job, stop: threading.Event) -> None:
    log = logging.getLogger(f"sygnavo.{job.name}")
    delay = job.interval if job.first_delay is None else job.first_delay
    while not stop.wait(delay):
        try:
            run_once(job)
        except Exception:  # noqa: BLE001
            log.exception("Zadanie %s nie powiodło się", job.name)
        delay = job.interval


def start(jobs: list[Job] | None = None) -> threading.Event | None:
    """Uruchamia watki zadan. Zwraca zdarzenie do zatrzymania albo None, gdy nic nie wystartowalo."""
    stop = threading.Event()
    started = False
    for job in jobs if jobs is not None else all_jobs():
        if job.interval <= 0:
            continue
        threading.Thread(target=_loop, args=(job, stop), name=job.name, daemon=True).start()
        started = True
    return stop if started else None
