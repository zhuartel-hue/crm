"""Stabilnosc: zdrowie programu z baza, czytelna strona bledu z kodem, zapis bledu w logu."""
import logging

from fastapi.testclient import TestClient


def test_health_checks_database(client, monkeypatch):
    assert client.get("/health").json()["ok"] is True
    from app import main

    class Broken:
        def __enter__(self):
            raise RuntimeError("baza lezy")

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(main, "SessionLocal", lambda: Broken())
    r = client.get("/health")
    assert r.status_code == 503 and r.json()["ok"] is False


def test_unexpected_error_page_has_code_and_is_logged(client, caplog):
    from app.main import app

    @app.get("/_test_blad")
    def boom():
        raise ValueError("celowy blad testu")

    try:
        c = TestClient(app, raise_server_exceptions=False)
        c.cookies = client.cookies
        logger = logging.getLogger("sygnavo")
        logger.addHandler(caplog.handler)
        try:
            r = c.get("/_test_blad")
        finally:
            logger.removeHandler(caplog.handler)
        assert r.status_code == 500
        assert "Coś poszło nie tak" in r.text and "kod" in r.text
        assert any("SYGNAVO-BLAD" in rec.getMessage() and "celowy blad testu" in rec.getMessage() for rec in caplog.records)
        assert "celowy blad testu" not in r.text  # szczegoly bledu nie trafiaja do przegladarki
        rj = c.get("/_test_blad", headers={"accept": "application/json"})
        assert rj.status_code == 500 and rj.json()["error"] == "internal_error"
    finally:
        app.router.routes = [rt for rt in app.router.routes if getattr(rt, "path", "") != "/_test_blad"]


def _draft(db, name="Klient"):
    from app import services

    return services.create_invoice_draft(db, "test", {"company": "Margot", "buyer": {"name": name},
                                                      "items": [{"name": "Rzecz", "quantity": 1, "unit_price": "100"}]})


def test_issue_skips_number_already_used_by_import(client):
    """Numer z Firmao juz w bazie (licznik nie zsynchronizowany): wystawienie bierze kolejny wolny, bez bledu."""
    import datetime as dt

    from app import numbering, services
    from app.db import SessionLocal
    from app.models import Company, Invoice

    with SessionLocal() as db:
        comp = db.query(Company).filter_by(short_name="Margot").one()
        today = dt.date.today()
        taken = numbering.format_number(comp.pattern_vat, 1, today)
        db.add(Invoice(company_id=comp.id, kind="vat", status="issued", number=taken, seq=1, issue_date=today,
                       sale_date=today, buyer_name="Z Firmao"))
        db.commit()
        inv = _draft(db)
        db.commit()
        issued = services.issue_invoice(db, "test", inv.id)
        db.commit()
        assert issued.number == numbering.format_number(comp.pattern_vat, 2, today)


def test_parallel_issuing_gives_unique_numbers(client):
    """Kilka osob wystawia naraz (PostgreSQL): kazda faktura dostaje inny numer, nikt nie dostaje bledu."""
    import threading

    import pytest

    from app import services
    from app.db import SessionLocal, engine

    if engine.dialect.name != "postgresql":
        pytest.skip("blokady wierszy sprawdzamy na PostgreSQL")
    with SessionLocal() as db:
        ids = [_draft(db, f"K{i}").id for i in range(8)]
        db.commit()
    errors, barrier = [], threading.Barrier(len(ids))

    def work(iid):
        with SessionLocal() as db:
            barrier.wait()
            try:
                services.issue_invoice(db, "test", iid)
                db.commit()
            except Exception as e:  # noqa: BLE001
                errors.append(repr(e))

    threads = [threading.Thread(target=work, args=(i,)) for i in ids]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors
    from app.models import Invoice

    with SessionLocal() as db:
        numbers = [db.get(Invoice, i).number for i in ids]
    assert len(set(numbers)) == len(ids) and all(numbers)


def test_contractor_name_cannot_break_out_of_script(client):
    """Nazwa kontrahenta z zewnatrz (sklep, import) z </script> nie wykonuje kodu w formularzu faktury."""
    evil = "Zly</script><script>alert(1)</script>"
    r = client.post("/kontrahenci/nowy", data={"name": evil, "is_company": "1"})
    assert r.status_code in (200, 303)
    page = client.get("/faktury/nowa").text
    assert "<script>alert(1)" not in page
