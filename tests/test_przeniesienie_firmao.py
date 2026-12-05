"""Przeniesienie danych z Firmao przez API (5.12.2026): tylko GET, wszystko w tle, haslo nie zostaje."""
import json

import httpx

from test_firmao_archive import bundle


def _transport(calls, data):
    def handler(request: httpx.Request):
        calls.append(request)
        ep = request.url.path.rsplit("/", 1)[1]
        if request.headers.get("authorization") != "Basic " + __import__("base64").b64encode(b"api1:tajne").decode():
            return httpx.Response(401)
        if "/moja-firma/" not in request.url.path:
            return httpx.Response(404)
        rows = data.get(ep, [])
        start, limit = int(request.url.params["start"]), int(request.url.params["limit"])
        page = rows[start:start + limit]
        return httpx.Response(200, json={"date": page, "totalSize": len(rows)})
    return httpx.MockTransport(handler)


def _client(calls, data, password="tajne", org="moja-firma"):
    from app import firmao_api
    return firmao_api.Client(org, "api1", password, http=httpx.Client(transport=_transport(calls, data)), pause=0)


def test_org_id_from_address():
    from app.firmao_api import org_id
    assert org_id("https://system.firmao.pl/moja-firma/crm/customers") == "moja-firma"
    assert org_id("system.firmao.pl/moja-firma") == "moja-firma"
    assert org_id(" moja-firma/ ") == "moja-firma"


def test_full_move_from_firmao_api(client):
    from app import migracje
    from app.db import SessionLocal
    from app.models import Company, Contractor, Invoice, Offer, RecurringInvoice

    calls = []
    with SessionLocal() as db:
        c2 = db.get(Company, 2)
        m = migracje.start_firmao(db, c2, "https://system.firmao.pl/moja-firma/", "api1", "tajne", "test", check=False)
        assert m.secret and "tajne" not in m.secret
        migracje.run_one(db, m, client=_client(calls, bundle()))
        assert m.status == "done", m.error
        assert m.secret == ""
        res = json.loads(m.result)
        assert res["pobrane"]["transactions"] == 4 and res["zapisane"]["faktury"]["added"] == 3
        assert db.query(Invoice).filter_by(company_id=2).count() == 3
        assert db.query(Offer).filter_by(company_id=2).count() == 1
        assert db.query(Contractor).filter_by(company_id=2, nip="8672239415").count() == 1
        assert db.query(Invoice).filter_by(company_id=1).count() == 0  # inna firma bez zmian
        assert {r.method for r in calls} == {"GET"}
        # powtorka bez dubli
        m2 = migracje.start_firmao(db, c2, "moja-firma", "api1", "tajne", "test", check=False)
        migracje.run_one(db, m2, client=_client([], bundle()))
        assert m2.status == "done" and db.query(Invoice).filter_by(company_id=2).count() == 3
        assert db.query(RecurringInvoice).filter(RecurringInvoice.mode != "draft").count() == 0


def test_firmao_page_start_and_errors(client, monkeypatch):
    from app import firmao_api, migracje
    from app.db import SessionLocal

    real_bad = _client([], {}, password="zle")
    real_ok = _client([], bundle())
    page = client.get("/ustawienia/import/firmao").text
    assert "Przenieś dane z Firmao" in page and "W Firmao nic się nie zmienia" in page
    assert 'action="/ustawienia/import/firmao/api"' in page and "info@sygnavo.com" in page
    assert 'action="/ustawienia/import/firmao"' in page  # dawny import z plikow zostaje

    r = client.post("/ustawienia/import/firmao/api", data={"org": "", "login": "api1", "password": "x"})
    assert "Wpisz identyfikator firmy" in r.text
    monkeypatch.setattr(firmao_api, "Client", lambda org, login, password: real_bad)
    r = client.post("/ustawienia/import/firmao/api", data={"org": "moja-firma", "login": "api1", "password": "zle"})
    assert "nie przyjęło loginu albo hasła" in r.text and 'value="moja-firma"' in r.text
    monkeypatch.setattr(firmao_api, "Client", lambda org, login, password: real_ok)
    r = client.post("/ustawienia/import/firmao/api", data={"org": "moja-firma", "login": "api1", "password": "tajne"})
    assert "Przenoszę dane" in r.text
    with SessionLocal() as db:
        migracje.run_pending(db)
    page = client.get("/ustawienia/import/firmao").text
    assert "Gotowe" in page and "faktury <b>4</b>" in page
