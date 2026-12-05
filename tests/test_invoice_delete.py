"""Usuwanie wystawionej faktury (bez KSeF) i korekta do zera dla faktur z KSeF."""
import datetime as dt
from decimal import Decimal

from sqlalchemy import select

from test_app import _new_invoice


def _db():
    from app.db import SessionLocal
    return SessionLocal()


def _set(inv_id, **kw):
    from app.models import Invoice
    with _db() as db:
        inv = db.get(Invoice, inv_id)
        for k, v in kw.items():
            setattr(inv, k, v)
        db.commit()


def _exists(inv_id):
    from app.models import Invoice
    with _db() as db:
        return db.get(Invoice, inv_id) is not None


def test_delete_last_frees_number_and_logs(client):
    a = _new_invoice(client, "vat")
    b = _new_invoice(client, "vat", buyer_name="Test Usuwania", item_price=["1,00"])
    page = client.get("/faktury").text
    assert "del-ico" in page and f'action="/faktury/{b}/usun"' in page
    view = client.get(f"/faktury/{b}").text
    assert "Usunąć fakturę FV/2/01/2027" in view and "dziura" not in view

    r = client.post(f"/faktury/{b}/usun", data={"back": "/faktury?zaplata=nieoplacone"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/faktury?zaplata=nieoplacone"
    assert not _exists(b) and _exists(a)
    from app.models import AuditLog
    with _db() as db:
        log = db.scalars(select(AuditLog).where(AuditLog.action == "invoice.delete")).all()
    assert len(log) == 1 and "FV/2/01/2027" in log[0].summary and "Test Usuwania" in log[0].summary
    assert "wraca do puli" in log[0].summary and "Usługa" in log[0].summary
    # numer wraca do puli: nastepna faktura dostaje ten sam numer, bez dziury
    c = _new_invoice(client, "vat")
    from app.models import Invoice
    with _db() as db:
        assert db.get(Invoice, c).number == "FV/2/01/2027"


def test_delete_middle_warns_about_gap(client):
    a = _new_invoice(client, "vat")
    b = _new_invoice(client, "vat")
    view = client.get(f"/faktury/{a}").text
    assert "W numeracji zostanie dziura" in view and "później jest FV/2/01/2027" in view
    client.post(f"/faktury/{a}/usun")
    assert not _exists(a)
    from app.models import AuditLog, Invoice
    with _db() as db:
        assert "dziura" in db.scalars(select(AuditLog).where(AuditLog.action == "invoice.delete")).one().summary
    c = _new_invoice(client, "vat")
    with _db() as db:  # licznik nie cofa sie, gdy usunieto numer ze srodka
        assert db.get(Invoice, c).number == "FV/3/01/2027"
    assert _exists(b)


def test_ksef_invoice_cannot_be_deleted_zero_correction(client):
    today = dt.date.today().isoformat()
    a = _new_invoice(client, "vat", item_qty=["2"], issue_date=today, sale_date=today)
    _set(a, ksef_status="accepted", ksef_number="1234567890-20270105-ABC")
    view = client.get(f"/faktury/{a}").text
    assert f'action="/faktury/{a}/korekta-zero"' in view and "Faktura jest w KSeF" in view
    assert f'action="/faktury/{a}/usun"' not in view
    r = client.post(f"/faktury/{a}/usun", follow_redirects=False)
    assert r.status_code == 303 and _exists(a)

    r = client.post(f"/faktury/{a}/korekta-zero", follow_redirects=False)
    assert r.status_code == 303
    from app.models import Invoice
    with _db() as db:
        corr = db.scalars(select(Invoice).where(Invoice.kind == "correction")).one()
        assert corr.status == "draft" and corr.related_id == a
        assert "korekta do zera" in corr.correction_reason
        assert all(i.quantity == 0 for i in corr.after_items)
        assert [i.quantity for i in corr.items if i.is_before] == [Decimal("2")]
        assert corr.total_gross == Decimal("-246.00")
    # szkic korekty mozna wystawic
    client.post(f"/faktury/{corr.id}/wystaw")
    with _db() as db:
        assert db.get(Invoice, corr.id).status == "issued"


def test_blocked_states(client):
    a = _new_invoice(client, "vat")
    for status in ("sent", "error", "external"):
        _set(a, ksef_status=status)
        client.post(f"/faktury/{a}/usun")
        assert _exists(a), status
    _set(a, ksef_status="rejected")  # KSeF odrzucil = nie ma jej w KSeF
    # szkic korekty do faktury blokuje usuniecie (najpierw usun korekte)
    client.post(f"/faktury/{a}/korekta")
    client.post(f"/faktury/{a}/usun")
    assert _exists(a)
    from app.models import Invoice
    with _db() as db:
        corr = db.scalars(select(Invoice).where(Invoice.kind == "correction")).one().id
    client.post(f"/faktury/{corr}/usun")
    assert not _exists(corr)
    client.post(f"/faktury/{a}/usun")
    assert not _exists(a)


def test_paid_invoice_deleted_with_payments_and_car_restored(client):
    client.post("/auta/nowe", data={"make": "Ford", "model": "Focus", "vin": "WF0AXXGCDA1234567", "year": "2015",
                                    "mileage_km": "1", "registration": "", "purchase_price": "1000",
                                    "asking_price": "2000", "status": "available"})
    a = _new_invoice(client, "vat", car_id="1")
    client.post(f"/faktury/{a}/zaplacona")
    view = client.get(f"/faktury/{a}").text
    assert "Zapisane wpłaty (123,00 zł) zostaną usunięte" in view
    client.post(f"/faktury/{a}/usun")
    assert not _exists(a)
    from app.models import Car, InvoicePayment
    with _db() as db:
        assert db.scalars(select(InvoicePayment)).all() == []
        assert db.get(Car, 1).status == "available"


def test_draft_still_deletes(client):
    d = _new_invoice(client, "vat", action="draft")
    assert "Usuń szkic" in client.get(f"/faktury/{d}").text
    client.post(f"/faktury/{d}/usun")
    assert not _exists(d)
