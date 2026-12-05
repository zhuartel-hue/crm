"""Czas warszawski w calym programie (blad 4.12.2026: Start pokazywal "DZIS 13:14" o 14:14).

Serwer dziala w UTC. Program ma liczyc "teraz" i "dzis" po warszawsku (z czasem letnim i zimowym),
a godziny zapisane w bazie w UTC pokazywac po warszawsku. Te testy pilnuja, zeby blad nie wrocil.
"""
import datetime as dt
import re
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent / "app"


@pytest.fixture()
def freeze(monkeypatch):
    """freeze(rok, mies, dzien, godz, min): ustawia zegar programu na podany czas UTC."""
    from app import clock

    def _set(*utc):
        monkeypatch.setattr(clock, "_utc_now", lambda: dt.datetime(*utc, tzinfo=dt.UTC))
    return _set


def test_no_naive_server_time_in_app():
    """Nowy kod nie moze pytac o czas serwera (UTC) bez strefy: tylko app/clock.py."""
    bad = re.compile(r"\b(datetime|date)\.(now|today)\(\s*\)|\butcnow\(|\bdatetime\.today\(")
    found = []
    for f in APP.rglob("*.py"):
        if f.name == "clock.py":
            continue
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if bad.search(line):
                found.append(f"{f.relative_to(APP.parent)}:{n}: {line.strip()}")
    assert not found, "Uzyj app.clock.now_local()/today_local()/now_utc():\n" + "\n".join(found)


def test_midnight_and_new_year(freeze):
    from app import clock
    freeze(2026, 12, 31, 23, 30)  # w Warszawie juz 1.01.2027, 00:30
    assert clock.today_local() == dt.date(2027, 1, 1)
    assert clock.now_local() == dt.datetime(2027, 1, 1, 0, 30)
    assert clock.now_utc() == dt.datetime(2026, 12, 31, 23, 30)
    freeze(2026, 12, 31, 22, 59)
    assert clock.today_local() == dt.date(2026, 12, 31)


@pytest.mark.parametrize("utc, local", [
    # zmiana na czas letni 29.03.2026 (02:00 -> 03:00)
    (dt.datetime(2026, 3, 29, 0, 30), dt.datetime(2026, 3, 29, 1, 30)),
    (dt.datetime(2026, 3, 29, 1, 30), dt.datetime(2026, 3, 29, 3, 30)),
    (dt.datetime(2026, 7, 1, 21, 30), dt.datetime(2026, 7, 1, 23, 30)),
    (dt.datetime(2026, 7, 1, 22, 30), dt.datetime(2026, 7, 2, 0, 30)),  # latem polnoc o 22:00 UTC
    # zmiana na czas zimowy 25.10.2026 (03:00 -> 02:00)
    (dt.datetime(2026, 10, 25, 0, 30), dt.datetime(2026, 10, 25, 2, 30)),
    (dt.datetime(2026, 10, 25, 1, 30), dt.datetime(2026, 10, 25, 2, 30)),
    (dt.datetime(2026, 12, 4, 13, 14), dt.datetime(2026, 12, 4, 14, 14)),
])
def test_summer_and_winter_time(freeze, utc, local):
    from app import clock
    freeze(*utc.timetuple()[:5])
    assert clock.now_local() == local and clock.today_local() == local.date()
    assert clock.to_local(utc) == local
    assert clock.to_local(None) is None


def test_local_midnight_to_utc():
    from app import clock
    assert clock.local_to_utc(dt.datetime(2026, 12, 5)) == dt.datetime(2026, 12, 4, 23)
    assert clock.local_to_utc(dt.datetime(2026, 7, 2)) == dt.datetime(2026, 7, 1, 22)


def test_start_page_shows_warsaw_time(client, freeze):
    """Zgloszenie wlasciciela 4.12.2026 14:14: Start pokazywal 13:14."""
    freeze(2026, 12, 4, 13, 14)
    page = client.get("/").text
    assert "piątek, 4 grudnia · 14:14" in page
    assert "13:14" not in page
    freeze(2026, 12, 31, 23, 30)  # 00:30 w Nowy Rok
    page = client.get("/").text
    assert "piątek, 1 stycznia · 00:30" in page


def test_new_invoice_after_midnight_gets_warsaw_date(client, freeze):
    """Faktura wystawiona 1.01 o 00:30 nie moze dostac daty i numeru z grudnia."""
    from app.db import SessionLocal
    from app.models import Invoice
    from app.services import create_invoice_draft
    freeze(2026, 12, 31, 23, 30)
    with SessionLocal() as db:
        inv = create_invoice_draft(db, "test", {"company": 1, "kind": "vat", "buyer": {"name": "Jan Kowalski"},
                                                "items": [{"name": "Usługa", "quantity": "1", "unit_price": "100.00",
                                                           "vat_rate": "23"}]})
        inv = db.get(Invoice, inv.id)
        assert inv.issue_date == dt.date(2027, 1, 1)


def test_recurring_runs_once_on_warsaw_new_year(client, freeze):
    """Faktura cykliczna na 1.01: powstaje raz, z data warszawska; kolejne przebiegi nic nie dublują."""
    from app import recurring
    from app.db import SessionLocal
    from app.models import Invoice
    from test_recurring import _form
    r = client.post("/umowy/nowa", data=_form(next_date="2027-01-01", day_of_month="1"), follow_redirects=False)
    rid = int(r.headers["location"].rsplit("/", 1)[1])
    with SessionLocal() as db:
        freeze(2026, 12, 31, 22, 30)  # w Warszawie 31.12, 23:30: jeszcze nie
        assert recurring.run_due(db) == 0
        freeze(2026, 12, 31, 23, 30)  # w Warszawie 1.01, 00:30
        assert recurring.run_due(db) == 1
        assert recurring.run_due(db) == 0
        freeze(2027, 1, 1, 0, 30)  # w UTC tez juz 1.01 (dawny moment wystawienia): bez drugiej faktury
        assert recurring.run_due(db) == 0
        invs = db.query(Invoice).filter_by(recurring_id=rid).all()
        assert len(invs) == 1 and invs[0].issue_date == dt.date(2027, 1, 1) and invs[0].sale_date == dt.date(2027, 1, 1)


def test_task_overdue_by_warsaw_clock(client, freeze):
    from app.models import Task
    t = Task(title="Telefon", status="todo", due_at=dt.datetime(2026, 12, 4, 14, 0))
    freeze(2026, 12, 4, 12, 30)  # 13:30 w Warszawie
    assert not t.overdue()
    freeze(2026, 12, 4, 13, 30)  # 14:30 w Warszawie (w UTC dopiero 13:30)
    assert t.overdue()


def test_utc_saved_times_shown_in_warsaw(client):
    """Godziny zapisane w UTC (dziennik zmian, created_at) pokazujemy po warszawsku."""
    from app.db import SessionLocal
    from app.models import AuditLog
    with SessionLocal() as db:
        db.add(AuditLog(actor="test", action="x.test", summary="Wpis o 13:14 UTC", company_id=1, at=dt.datetime(2026, 12, 4, 13, 14)))
        db.add(AuditLog(actor="test", action="x.test", summary="Wpis latem", company_id=1, at=dt.datetime(2026, 7, 1, 22, 30)))
        db.commit()
    page = client.get("/dziennik").text
    assert "04.12.2026 14:14" in page and "04.12.2026 13:14" not in page
    assert "02.07.2026 00:30" in page
    assert "(czas polski)" in page
