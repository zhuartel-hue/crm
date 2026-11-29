"""Platnosci online PayU: tryb testowy, link w mailu i na fakturze, strona klienta, powiadomienie, zapis wplaty."""
import hashlib
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from test_app import _new_invoice
from test_mail import FakeSmtp, _account, fake_mail  # noqa: F401
from test_orders import _order


class FakePayU:
    def __init__(self):
        self.calls = []
        self.status = "COMPLETED"

    def __call__(self, method, url, **kw):
        self.calls.append((method, url, kw))
        req = httpx.Request(method, url)
        if url.endswith("/oauth/authorize"):
            if kw["data"]["client_secret"] == "zly":
                return httpx.Response(401, json={"error": "invalid_client"}, request=req)
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 43199}, request=req)
        if url.endswith("/api/v2_1/orders") and method == "POST":
            body = kw["json"]
            self.last = body
            return httpx.Response(302, json={"status": {"statusCode": "SUCCESS"}, "orderId": "PAYU1",
                                             "extOrderId": body["extOrderId"],
                                             "redirectUri": "https://merch-prod.snd.payu.com/pay/?orderId=PAYU1"},
                                  request=req)
        if "/api/v2_1/orders/" in url:
            return httpx.Response(200, json={"orders": [{"orderId": "PAYU1", "extOrderId": self.last["extOrderId"],
                                                         "status": self.status}]}, request=req)
        raise AssertionError(url)


@pytest.fixture()
def payu(monkeypatch):
    from app.online_pay import payu as mod
    f = FakePayU()
    monkeypatch.setattr(mod, "request", f)
    mod._tokens.clear()
    return f


@pytest.fixture()
def test_panel(monkeypatch):
    from app import config
    monkeypatch.setattr(config, "TEST_PANEL", True)


def _token(client, path):
    page = client.get(path).text
    i = page.index("/zaplac/")
    return page[i + len("/zaplac/"):].split('"')[0]


def test_demo_payment_records_invoice_payment(client, payu, test_panel):
    inv = _new_invoice(client, "vat")
    view = client.get(f"/faktury/{inv}").text
    assert "Włącz płatności online" in view
    r = client.post("/ustawienia/platnosci", data={"action": "demo"})
    assert "trybie testowym" in r.text and "działa" in r.text
    assert payu.calls[0][1].startswith("https://secure.snd.payu.com")
    token = _token(client, f"/faktury/{inv}")
    # strona klienta jest publiczna
    with TestClient(client.app) as anon:
        page = anon.get(f"/zaplac/{token}").text
        assert "Zapłać BLIKIEM" in page and "123,00" in page and "Tryb testowy" in page
        r = anon.post(f"/zaplac/{token}", data={"method": "blik"}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("https://merch-prod.snd.payu.com")
        body = payu.last
        assert body["totalAmount"] == "12300" and body["payMethods"]["payMethod"]["value"] == "blik"
        assert body["merchantPosId"] == "300746"
        ext = body["extOrderId"]
        # zly podpis = odrzucone
        n = json.dumps({"order": {"orderId": "PAYU1", "extOrderId": ext, "status": "COMPLETED"}}).encode()
        assert anon.post(f"/zaplac/powiadomienie/{ext}", content=n,
                         headers={"OpenPayu-Signature": "sender=checkout;signature=abc;algorithm=MD5"}).status_code == 400
        sig = hashlib.md5(n + b"b6ca15b0d1020e8094d9b5f8d163db54").hexdigest()
        r = anon.post(f"/zaplac/powiadomienie/{ext}", content=n,
                      headers={"OpenPayu-Signature": f"sender=checkout;signature={sig};algorithm=MD5;content=DOCUMENT"})
        assert r.status_code == 200
        # powtorzone powiadomienie nie dubluje wplaty
        anon.post(f"/zaplac/powiadomienie/{ext}", content=n,
                  headers={"OpenPayu-Signature": f"sender=checkout;signature={sig};algorithm=MD5"})
        assert "opłacony" in anon.get(f"/zaplac/{token}").text
    from app.db import SessionLocal
    from app.models import Invoice
    with SessionLocal() as db:
        i = db.get(Invoice, inv)
        assert i.to_pay == 0 and len(i.payments) == 1 and i.payments[0].method == "online"
    assert "Płatność online" in client.get(f"/faktury/{inv}").text


def test_sandbox_on_prod_does_not_mark_paid_and_return_page(client, payu):
    inv = _new_invoice(client, "vat")
    client.post("/ustawienia/platnosci", data={"action": "demo"})
    token = _token(client, f"/faktury/{inv}")
    r = client.post(f"/zaplac/{token}", data={"method": ""}, follow_redirects=False)
    assert "payMethods" not in payu.last
    ext = payu.last["extOrderId"]
    page = client.get(f"/zaplac/{token}/powrot?p={ext}").text  # klient wraca, dopytujemy PayU
    assert "płatność testowa" in page
    from app.db import SessionLocal
    from app.models import Invoice, OnlinePayment
    with SessionLocal() as db:
        assert db.get(Invoice, inv).to_pay > 0
        assert db.query(OnlinePayment).one().state == "paid"


def test_link_in_invoice_email_and_order(client, payu, fake_mail):  # noqa: F811
    inv = _new_invoice(client, "vat")
    _account(client)
    form = client.get(f"/poczta/nowa?faktura={inv}").text
    assert "/zaplac/" not in form  # bez wlaczonych platnosci nie ma linku
    client.post("/ustawienia/platnosci", data={"action": "demo"})
    form = client.get(f"/poczta/nowa?faktura={inv}").text
    assert "Możesz zapłacić od razu online (BLIK, szybki przelew, karta): http" in form
    zid = _order(client)
    token = _token(client, f"/zamowienia/{zid}")
    assert "Zamówienie" in client.get(f"/zaplac/{token}").text


def test_own_keys_validation_and_off(client, payu):
    r = client.post("/ustawienia/platnosci", data={"mode": "sandbox", "pos_id": "1"})
    assert "Wpisz wszystkie 4 dane" in r.text
    r = client.post("/ustawienia/platnosci", data={"mode": "sandbox", "pos_id": "1", "md5": "m", "client_id": "1",
                                                    "client_secret": "zly"})
    assert "nie przyjął kluczy" in r.text
    r = client.post("/ustawienia/platnosci", data={"mode": "prod", "pos_id": "1", "md5": "m", "client_id": "1",
                                                    "client_secret": "dobry"})
    assert "Klienci mogą płacić online" in r.text
    assert payu.calls[-1][1].startswith("https://secure.payu.com")
    from app.db import SessionLocal
    from app.models import Integration
    with SessionLocal() as db:
        integ = db.query(Integration).filter_by(kind="payu").one()
        assert "dobry" not in integ.secret and "dobry" not in integ.settings_json  # sekret zaszyfrowany
    inv = _new_invoice(client, "vat")
    token = _token(client, f"/faktury/{inv}")
    client.post("/ustawienia/platnosci", data={"action": "off"})
    assert "niedostępna" in client.get(f"/zaplac/{token}").text
    assert "Zapłać BLIKIEM" not in client.get(f"/zaplac/{token}").text
    # platnosci nie pokazuja sie na liscie integracji
    assert "PayU" not in client.get("/ustawienia/integracje").text


def test_unknown_token_and_isolation(client, payu):
    assert client.get("/zaplac/nieistnieje").status_code == 404
    client.post("/ustawienia/platnosci", data={"action": "demo"})
    client.post("/firma/2")  # druga firma nie ma wlaczonych platnosci
    inv = _new_invoice(client, "vat")
    assert "Włącz płatności online" in client.get(f"/faktury/{inv}").text
    assert "Ostatnie płatności" not in client.get("/ustawienia/platnosci").text


def test_signature_algorithms():
    from app.online_pay import payu as mod
    body = b'{"a":1}'
    sig = hashlib.sha256(body + b"k").hexdigest()
    assert mod.signature_ok(body, f"signature={sig};algorithm=SHA-256", "k")
    assert not mod.signature_ok(body, f"signature={sig};algorithm=SHA-256", "")
    assert not mod.signature_ok(body, "algorithm=MD5", "k")
