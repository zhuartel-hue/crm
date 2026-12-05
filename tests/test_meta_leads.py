"""Formularze z reklam Facebooka/Instagrama -> kontrahent z notatka (zapytania HTTP podmienione)."""
from tests.test_integrations import FakeHttp, _new  # noqa: F401
import pytest


@pytest.fixture()
def fake(monkeypatch):
    from app.integrations import http
    f = FakeHttp()
    monkeypatch.setattr(http, "request", f)
    return f


LEAD_NEW = {"id": "L1", "created_time": "2026-11-28T10:00:00+0000", "platform": "ig",
            "campaign_name": "Start zima", "ad_name": "Wideo KSeF",
            "field_data": [{"name": "full_name", "values": ["Anna Kowalska"]},
                           {"name": "company_name", "values": ["Kowalska Design"]},
                           {"name": "email", "values": ["anna@kowalska.test"]},
                           {"name": "phone_number", "values": ["+48 600 700 800"]},
                           {"name": "ile_faktur_miesiecznie", "values": ["50-100"]}]}
LEAD_OLD = {"id": "L2", "created_time": "2026-11-28T11:00:00+0000", "platform": "fb",
            "field_data": [{"name": "full_name", "values": ["Jan Stary"]},
                           {"name": "phone_number", "values": ["600-100-200"]}]}


def test_meta_leads_to_contractor(client, fake):
    from app.db import SessionLocal
    from app.models import Contractor, ContractorNote, Integration, Notification

    with SessionLocal() as db:
        db.add(Contractor(company_id=1, name="Jan Stary Auto", phone="600 100 200"))
        db.commit()
    seen = {}

    def graph(m, u, kw):
        assert kw["params"]["access_token"] == "EAAtoken-123456"
        if u.endswith("/123456789012"):
            return {"name": "Sygnavo", "id": "123456789012"}
        if u.endswith("/leadgen_forms"):
            return {"data": [{"id": "F1", "name": "Darmowy plan", "status": "ACTIVE"}]}
        if u.endswith("/F1/leads"):
            seen["filter"] = kw["params"]["filtering"]
            return {"data": [LEAD_NEW, LEAD_OLD]}
        raise AssertionError(u)
    fake.on("graph.facebook.com", graph)
    iid = _new(client, "meta_leads")
    assert "Jak zdobyć token" in client.get(f"/ustawienia/integracje/{iid}").text
    client.post(f"/ustawienia/integracje/{iid}/klucze",
                data={"page_id": "https://www.facebook.com/profile.php?id=123456789012", "page_token": "EAAtoken-123456"})
    with SessionLocal() as db:
        integ = db.get(Integration, iid)
        assert integ.state == "active" and integ.name == "Sygnavo" and integ.settings["page_id"] == "123456789012"
        assert "EAAtoken" not in integ.secret
    client.post(f"/ustawienia/integracje/{iid}/pobierz")
    client.post(f"/ustawienia/integracje/{iid}/pobierz")  # bez dubli
    assert "time_created" in seen["filter"]
    with SessionLocal() as db:
        anna = db.query(Contractor).filter_by(company_id=1, email="anna@kowalska.test").one()
        assert anna.name == "Kowalska Design" and anna.is_company and anna.next_contact is not None
        note = db.query(ContractorNote).filter_by(contractor_id=anna.id).one()
        assert "Instagrama" in note.text and "Darmowy plan" in note.text and "Osoba: Anna Kowalska" in note.text
        assert "Kampania: Start zima" in note.text and "50-100" in note.text
        jan = db.query(Contractor).filter_by(company_id=1, name="Jan Stary Auto").one()  # dopasowany po telefonie
        assert db.query(ContractorNote).filter_by(contractor_id=jan.id).count() == 1
        assert db.query(Contractor).filter_by(company_id=1, name="Jan Stary").count() == 0
        assert db.query(Notification).filter_by(company_id=1, event="lead").count() == 1
        aid = anna.id
    assert "zgłoszeń: 2" in client.get(f"/ustawienia/integracje/{iid}").text
    assert "Wideo KSeF" in client.get(f"/kontrahenci/{aid}").text
    # inna firma nie widzi integracji ani leadow
    client.post("/firma/2")
    assert client.get(f"/ustawienia/integracje/{iid}").status_code == 404
    assert client.get(f"/kontrahenci/{aid}").status_code == 404
    client.post("/firma/1")


def test_meta_leads_bad_token(client, fake):
    fake.on("graph.facebook.com", lambda m, u, kw: (400, {"error": {"code": 190, "message": "Invalid OAuth"}}))
    iid = _new(client, "meta_leads")
    r = client.post(f"/ustawienia/integracje/{iid}/klucze", data={"page_id": "123456789012", "page_token": "zly"},
                    follow_redirects=True)
    assert "token wygasł" in r.text
