"""Dane firmy po NIP: GUS (REGON, SOAP) + biala lista VAT (MF), z podmienionym HTTP."""
import datetime as dt
from decimal import Decimal

import httpx
import pytest

SUBJECT = {"name": "ARI ERDMANN WORLDS SPÓŁKA Z OGRANICZONĄ ODPOWIEDZIALNOŚCIĄ", "nip": "5552144076",
           "statusVat": "Czynny", "regon": "123456785", "krs": "0001179031",
           "workingAddress": "UL. PROCHOWA 5, 89-600 CHOJNICE", "accountNumbers": ["12102011560000000000000001"]}


def _fake(status=200, payload=None, check=None):
    calls = []

    def get(url):
        calls.append(url)
        body = check if (check is not None and "/api/check/" in url) else payload
        return httpx.Response(status, json=body, request=httpx.Request("GET", url))
    get.calls = calls
    return get


def _soap(action, inner):
    import html
    return ('--uuid:1\r\nContent-Type: application/xop+xml;charset=utf-8;type="application/soap+xml"\r\n\r\n'
            '<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"><s:Body>'
            f'<{action}Response xmlns="http://CIS/BIR/PUBL/2014/07"><{action}Result>{html.escape(inner)}</{action}Result>'
            f'</{action}Response></s:Body></s:Envelope>\r\n--uuid:1--')


@pytest.fixture()
def gus_fake(monkeypatch):
    from app import gus
    gus._session.clear()
    monkeypatch.setenv("GUS_API_KEY", "klucz")
    calls = []

    def post(url, body, headers):
        action = body.split("/IUslugaBIRzewnPubl/")[1].split("<")[0]
        calls.append((action, headers.get("sid")))
        if action == "Zaloguj":
            inner = "sesja123"
        elif action == "DaneSzukajPodmioty":
            inner = ("<root><dane><Regon>123456785</Regon><Nip>5552144076</Nip><Nazwa>ARI ERDMANN WORLDS SP. Z O.O.</Nazwa>"
                     "<Miejscowosc>Chojnice</Miejscowosc><KodPocztowy>89-600</KodPocztowy><Ulica>ul. Prochowa</Ulica>"
                     "<NrNieruchomosci>5</NrNieruchomosci><NrLokalu>2</NrLokalu><Typ>P</Typ>"
                     "<DataZakonczeniaDzialalnosci/><MiejscowoscPoczty>Chojnice</MiejscowoscPoczty></dane></root>")
        else:
            inner = ("<root><dane><praw_nazwa>ARI ERDMANN WORLDS SPÓŁKA Z O.O.</praw_nazwa>"
                     "<praw_numerWRejestrzeEwidencji>1179031</praw_numerWRejestrzeEwidencji>"
                     "<praw_rodzajRejestruEwidencji_Nazwa>REJESTR PRZEDSIĘBIORCÓW</praw_rodzajRejestruEwidencji_Nazwa>"
                     "<praw_szczegolnaFormaPrawna_Nazwa>SPÓŁKI Z OGRANICZONĄ ODPOWIEDZIALNOŚCIĄ</praw_szczegolnaFormaPrawna_Nazwa>"
                     "</dane></root>")
        return httpx.Response(200, text=_soap(action, inner), request=httpx.Request("POST", url))
    monkeypatch.setattr(gus, "http_post", post)
    return calls


def test_lookup_mf_only(client, monkeypatch):
    from app import nip_lookup
    fake = _fake(payload={"result": {"subject": SUBJECT, "requestId": "abc-1"}})
    monkeypatch.setattr(nip_lookup, "http_get", fake)
    r = client.get("/nip/555-214-40-76")
    assert r.status_code == 200
    d = r.json()
    assert d["street"] == "UL. PROCHOWA 5" and d["postal_code"] == "89-600" and d["city"] == "CHOJNICE"
    assert d["status_vat"] == "Czynny" and d["accounts"] == ["12102011560000000000000001"]
    assert d["sources"] == ["MF"] and d["krs"] == "0001179031"
    assert "/api/search/nip/5552144076?date=" in fake.calls[0]
    client.get("/nip/5552144076")
    assert len(fake.calls) == 1  # z bazy (nip_registry)
    assert "Pobierz z GUS" in client.get("/kontrahenci/nowy").text
    assert "Pobierz po NIP" in client.get("/faktury/nowa").text
    assert "f_nip_info" in client.get("/ustawienia").text


def test_lookup_gus_and_mf(client, monkeypatch, gus_fake):
    from app import nip_lookup
    monkeypatch.setattr(nip_lookup, "http_get", _fake(payload={"result": {"subject": SUBJECT}}))
    d = client.get("/nip/5552144076").json()
    assert d["sources"] == ["GUS", "MF"]
    assert d["name"] == "ARI ERDMANN WORLDS SPÓŁKA Z O.O." and d["street"] == "ul. Prochowa 5/2" and d["city"] == "Chojnice"
    assert d["regon"] == "123456785" and d["krs"] == "0001179031" and d["status_vat"] == "Czynny"
    assert [a for a, _ in gus_fake] == ["Zaloguj", "DaneSzukajPodmioty", "DanePobierzPelnyRaport"]
    assert gus_fake[1][1] == "sesja123"


def test_lookup_gus_when_not_vat_payer(client, monkeypatch, gus_fake):
    from app import nip_lookup
    monkeypatch.setattr(nip_lookup, "http_get", _fake(payload={"result": {"subject": None}}))
    d = client.get("/nip/5552144076").json()
    assert d["sources"] == ["GUS", "MF"] and d["status_vat"] == "brak" and d["name"].startswith("ARI")


def test_lookup_errors(client, monkeypatch):
    from app import nip_lookup
    assert client.get("/nip/1234567890").status_code == 422  # zla suma kontrolna
    monkeypatch.setattr(nip_lookup, "http_get", _fake(payload={"result": {"subject": None}}))
    r = client.get("/nip/5551859956")
    assert r.status_code == 422 and "Nie ma tego NIP-u" in r.json()["error"]
    monkeypatch.setattr(nip_lookup, "http_get", _fake(400, {"code": "WL-113", "message": "Limit zapytań"}))
    assert "Limit zapytań" in client.get("/nip/5213017228").json()["error"]


def test_contractor_card_whitelist(client, monkeypatch):
    from app import nip_lookup
    from app.db import SessionLocal
    from app.models import Contractor
    monkeypatch.setenv("REJESTRY_WYLACZONE", "")
    monkeypatch.setattr(nip_lookup, "http_get", _fake(payload={"result": {"subject": SUBJECT}}))
    client.post("/kontrahenci/nowy", data={"name": "ARI", "nip": "5552144076", "is_company": "1",
                                           "bank_account": "PL 12 1020 1156 0000 0000 0000 0001"})
    with SessionLocal() as db:
        c = db.query(Contractor).filter_by(nip="5552144076").one()
        assert c.regon == "123456785" and c.krs == "0001179031"  # uzupelnione z rejestru
        cid = c.id
    html = client.get(f"/kontrahenci/{cid}").text
    assert "VAT: Czynny" in html and "konto na białej liście" in html and "12 1020 1156 0000" in html
    r = client.post(f"/kontrahenci/{cid}/biala-lista", follow_redirects=False)
    assert r.status_code == 303


def test_purchase_whitelist_warning(client, monkeypatch):
    from app import nip_lookup
    from app.db import SessionLocal
    from app.models import Company, PurchaseInvoice
    with SessionLocal() as db:
        co = db.query(Company).first()
        p = PurchaseInvoice(company_id=co.id, ksef_number="RECZNA-x", invoice_number="FV 1/2026", seller_nip="5552144076",
                            seller_name="ARI", gross=Decimal("20000"), net=Decimal("16260.16"), vat=Decimal("3739.84"),
                            bank_account="PL99102011560000000000000009", issue_date=dt.date.today())
        db.add(p)
        db.commit()
        pid = p.id
    html = client.get(f"/koszty/{pid}").text  # offline: bez automatycznego sprawdzenia
    assert "Sprawdź na białej liście" in html and "⚠" not in html
    fake = _fake(payload={"result": {"subject": SUBJECT}},
                 check={"result": {"accountAssigned": "NIE", "requestId": "req-77"}})
    monkeypatch.setattr(nip_lookup, "http_get", fake)
    client.post(f"/koszty/{pid}/biala-lista")
    with SessionLocal() as db:
        p = db.get(PurchaseInvoice, pid)
        assert p.wl_status == "brak" and p.wl_request_id == "req-77" and p.wl_checked_at
    assert "/api/check/nip/5552144076/bank-account/99102011560000000000000009" in fake.calls[0]
    html = client.get(f"/koszty/{pid}").text
    assert "Konta z faktury NIE MA na białej liście" in html and "ZAW-NR" in html and "req-77" in html
    assert "⚠" in client.get("/koszty?status=new").text
    monkeypatch.setattr(nip_lookup, "http_get", _fake(check={"result": {"accountAssigned": "TAK", "requestId": "req-78"}}))
    monkeypatch.setenv("REJESTRY_WYLACZONE", "")
    client.post(f"/koszty/{pid}", data={"action": "paid", "paid_at": dt.date.today().isoformat()})
    with SessionLocal() as db:
        assert db.get(PurchaseInvoice, pid).wl_status == "ok"


def test_registry_shared_not_tenant_data(client, monkeypatch):
    """nip_registry to publiczne dane rejestrow: bez danych klienta (nazwa kontrahenta z karty tam nie trafia)."""
    from app import nip_lookup
    from app.db import SessionLocal
    from app.models import NipRegistry
    monkeypatch.setattr(nip_lookup, "http_get", _fake(payload={"result": {"subject": SUBJECT}}))
    client.get("/nip/5552144076")
    with SessionLocal() as db:
        row = db.get(NipRegistry, "5552144076")
        assert set(c.name for c in NipRegistry.__table__.columns) == {
            "nip", "wl_json", "wl_status", "wl_request_id", "wl_checked_at", "gus_json", "gus_checked_at"}
        assert row.wl_status == "Czynny"


def test_gus_not_configured_on_prod(monkeypatch):
    from app import config, gus
    monkeypatch.delenv("GUS_API_KEY", raising=False)
    monkeypatch.delenv("GUS_ENV", raising=False)
    monkeypatch.setattr(config, "TEST_PANEL", False)
    assert gus.settings() is None and gus.lookup("5552144076") is None
    monkeypatch.setattr(config, "TEST_PANEL", True)
    assert gus.settings() == (gus.URLS["test"], gus.TEST_KEY)


def test_nip_requires_login():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as anon:
        assert anon.get("/nip/5551859956", follow_redirects=False).status_code == 303


def test_contractor_suggestions_by_nip(client):
    """Pole NIP podpowiada kontrahentow z bazy po cyfrach (myslniki ignorowane), tylko z biezacej firmy."""
    client.post("/kontrahenci/nowy", data={"name": "Auto Nip Sp. z o.o.", "nip": "555-185-99-56", "is_company": "1", "city": "Chojnice"})
    client.post("/kontrahenci/nowy", data={"name": "Inny Klient", "nip": "1234567890", "is_company": "1"})
    rows = client.get("/kontrahenci/po-nip", params={"nip": "5551859"}).json()
    assert [r["name"] for r in rows] == ["Auto Nip Sp. z o.o."]
    assert rows[0]["city"] == "Chojnice"
    assert client.get("/kontrahenci/po-nip", params={"nip": "PL 555-18"}).json()[0]["name"] == "Auto Nip Sp. z o.o."
    assert client.get("/kontrahenci/po-nip", params={"nip": "55"}).json() == []
    assert client.get("/kontrahenci/po-nip", params={"nip": "5551859956", "pomin": rows[0]["id"]}).json() == []
    # Formularze maja pola NIP z podpowiedziami.
    assert 'data-client-nip="contractor"' in client.get("/faktury/nowa").text
    assert "data-client-nip-remote" in client.get("/kontrahenci/nowy").text
    assert "data-client-nip-remote" in client.get("/koszty/nowa").text


def test_contractor_suggestions_by_nip_isolated(client):
    client.post("/kontrahenci/nowy", data={"name": "Tylko Margot", "nip": "5551859956", "is_company": "1"})
    client.post("/firma/2")
    assert client.get("/kontrahenci/po-nip", params={"nip": "5551859956"}).json() == []
