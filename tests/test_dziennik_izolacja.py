"""Dziennik zmian: klient widzi tylko wpisy swoich firm (blad z 5.12.2026: nowa firma widziala cudzy dziennik).

Wpisy bez firmy (company_id NULL: operator, stare wpisy) nie naleza do zadnej organizacji i nie moga byc
widoczne dla klienta. Nowe wpisy z zapytania zalogowanej osoby dostaja firme z jej organizacji.
"""
from __future__ import annotations


def test_audit_rows_without_company_are_invisible_to_clients(client):
    from app.db import SessionLocal
    from app.models import AuditLog

    with SessionLocal() as db:
        db.add(AuditLog(actor="www (obcy)", action="x", summary="BEZFIRMY-TAJNE wpis bez firmy", company_id=None))
        db.add(AuditLog(actor="www (obcy)", action="x", summary="OBCA-TAJNE wpis obcej firmy", company_id=987654))
        db.commit()
    html = client.get("/dziennik").text
    assert "Dziennik zmian" in html
    assert "BEZFIRMY-TAJNE" not in html
    assert "OBCA-TAJNE" not in html


def test_audit_written_in_request_gets_company_of_the_organisation(client):
    from app import tenancy
    from app.db import SessionLocal
    from app.models import AuditLog
    from app.services import audit

    with SessionLocal() as db, tenancy.scope((1,)):
        audit(db, "www (test)", "account.password", "PRZYPISANY-WPIS")
        db.commit()
    with SessionLocal() as db:
        row = db.query(AuditLog).filter(AuditLog.summary == "PRZYPISANY-WPIS").one()
        assert row.company_id == 1


def test_operator_audit_without_scope_stays_without_company(client):
    from app.db import SessionLocal
    from app.models import AuditLog
    from app.services import audit

    with SessionLocal() as db:
        audit(db, "Panel Sygnavo", "operator.x", "OPERATOR-WPIS")
        db.commit()
        assert db.query(AuditLog).filter(AuditLog.summary == "OPERATOR-WPIS").one().company_id is None
