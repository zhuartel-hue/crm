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
    assert "Kopiuj link do płatności" not in view and "Otwórz stronę płatności" not in view
    r = client.post("/ustawienia/platnosci", data={"action": "demo"})
    assert "trybie testowym" in r.text and "działa" in r.text
    assert payu.calls[0][1].startswith("https://secure.snd.payu.com")
    view = client.get(f"/faktury/{inv}").text
    assert "Kopiuj link do płatności (test)" in view and "Otwórz stronę płatności" not in view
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
    view = client.get(f"/faktury/{inv}").text  # oplacona: bez linku, wplata w ramce Wplaty
    assert "Kopiuj link do płatności" not in view and "PayU" in view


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


def test_link_in_invoice_email_and_order(client, payu, fake_mail, monkeypatch):  # noqa: F811
    from app import config
    inv = _new_invoice(client, "vat")
    _account(client)
    form = client.get(f"/poczta/nowa?faktura={inv}").text
    assert "/zaplac/" not in form  # bez wlaczonych platnosci nie ma linku
    client.post("/ustawienia/platnosci", data={"action": "demo"})
    # tryb testowy na produkcji: link testowy nie idzie do klientow
    assert "/zaplac/" not in client.get(f"/poczta/nowa?faktura={inv}").text
    monkeypatch.setattr(config, "TEST_PANEL", True)
    form = client.get(f"/poczta/nowa?faktura={inv}").text
    assert "Zapłać online" in form and "/zaplac/" in form and "#16a34a" in form  # przycisk w tresci maila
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
    assert "Kopiuj link do płatności" not in client.get(f"/faktury/{inv}").text
    assert "Ostatnie płatności" not in client.get("/ustawienia/platnosci").text


def test_signature_algorithms():
    from app.online_pay import payu as mod
    body = b'{"a":1}'
    sig = hashlib.sha256(body + b"k").hexdigest()
    assert mod.signature_ok(body, f"signature={sig};algorithm=SHA-256", "k")
    assert not mod.signature_ok(body, f"signature={sig};algorithm=SHA-256", "")
    assert not mod.signature_ok(body, "algorithm=MD5", "k")


def test_transfer_qr_string_zbp():
    from types import SimpleNamespace
    from decimal import Decimal
    from app import payment_qr
    c = SimpleNamespace(bank_account="PL 89 1020 1491 0000 4802 0132 0720", nip="555-185-99-56", short_name="Margot",
                        name="Margot Arkadiusz Erdmann")
    inv = SimpleNamespace(company=c, kind="vat", payment_method="transfer", to_pay=Decimal("12.00"),
                          display_number="FV/1/11/2026")
    assert payment_qr.transfer_string(inv) == "5551859956|PL|89102014910000480201320720|001200|Margot|FV/1/11/2026|||"
    inv.to_pay = Decimal("12345.67")  # ponad 6 cyfr: rekomendacja pozwala, kosztem Rezerwy 3
    assert "|1234567|" in payment_qr.transfer_string(inv)
    inv.payment_method = "cash"
    assert payment_qr.transfer_string(inv) == ""
    assert payment_qr.svg("x|PL").startswith("<svg")


def test_recurring_mail_and_pdf_have_pay_link(client, payu, fake_mail, monkeypatch):  # noqa: F811
    import datetime as dt
    from app import config, pdf
    from test_recurring import _form
    monkeypatch.setattr(config, "PUBLIC_URL", "https://app.example.pl")
    _account(client)
    client.post("/ustawienia/platnosci", data={"mode": "prod", "pos_id": "1", "md5": "m", "client_id": "1",
                                               "client_secret": "dobry"})
    r = client.post("/umowy/nowa", data=_form(mode="send", email_to="klient@x.pl", next_date=dt.date.today().isoformat(),
                                              day_of_month=str(min(dt.date.today().day, 28))), follow_redirects=False)
    rid = int(r.headers["location"].rsplit("/", 1)[1])
    r = client.post(f"/umowy/{rid}/teraz", follow_redirects=False)
    inv_id = int(r.headers["location"].rsplit("/", 1)[1])
    msg = FakeSmtp.sent[-1]
    body = msg.get_body(("plain",)).get_content()
    assert "Możesz zapłacić od razu online (BLIK, szybki przelew, karta): https://app.example.pl/zaplac/" in body
    from app.db import SessionLocal
    from app.models import Invoice
    mail_html = msg.get_body(("html",)).get_content()
    assert ">Zapłać online</a>" in mail_html and 'href="https://app.example.pl/zaplac/' in mail_html
    with SessionLocal() as db:
        html = pdf.render_invoice_html(db.get(Invoice, inv_id))
        data = pdf.render_invoice(db.get(Invoice, inv_id))
    assert "Zapłać online" in html and "https://app.example.pl/zaplac/" in html
    # PDF: przycisk, kod QR i adres sa klikalne (adnotacje /Link z /URI do strony platnosci)
    import io
    from pypdf import PdfReader
    uris = [a.get_object().get("/A", {}).get("/URI") for page in PdfReader(io.BytesIO(data)).pages
            for a in (page.get("/Annots") or [])]
    pay = [u for u in uris if u and u.startswith("https://app.example.pl/zaplac/")]
    assert len(pay) >= 3 and len(set(pay)) == 1


def test_nightly_recurring_html_template_has_pay_link(client, payu, fake_mail, monkeypatch):  # noqa: F811
    """Nocny przebieg (run_due, jak zadanie w tle) z szablonem HTML: faktura wystawiona, PDF, link PayU w HTML."""
    import datetime as dt
    from app import config, recurring
    from app.db import SessionLocal
    from app.models import EmailTemplate, Invoice, RecurringInvoice
    from test_recurring import _form
    monkeypatch.setattr(config, "PUBLIC_URL", "https://app.example.pl")
    _account(client)
    client.post("/ustawienia/platnosci", data={"mode": "prod", "pos_id": "1", "md5": "m", "client_id": "1",
                                               "client_secret": "dobry"})
    today = dt.date.today()
    r = client.post("/umowy/nowa", data=_form(mode="send", email_to="klient@x.pl", next_date=today.isoformat(),
                                              day_of_month=str(min(today.day, 28))), follow_redirects=False)
    rid = int(r.headers["location"].rsplit("/", 1)[1])
    with SessionLocal() as db:
        rec = db.get(RecurringInvoice, rid)
        tpl = EmailTemplate(company_id=rec.company_id, kind="recurring", name="HTML", subject="Faktura {numer}",
                            body="", body_html="<p>Dzień dobry, w załączniku faktura {numer}.</p>")
        db.add(tpl)
        db.flush()
        rec.template_id = tpl.id
        db.commit()
        made = recurring.run_due(db, today=today)
        assert made == 1
        rec = db.get(RecurringInvoice, rid)
        assert rec.next_date > today and rec.last_error == ""
        inv = db.scalars(__import__("sqlalchemy").select(Invoice).where(Invoice.recurring_id == rid)).one()
        assert inv.status == "issued" and inv.number
    msg = FakeSmtp.sent[-1]
    assert msg["To"] == "klient@x.pl"
    html = msg.get_body(("html",)).get_content()
    assert "https://app.example.pl/zaplac/" in html and inv.number in html
    assert ">Zapłać online</a>" in html
    assert [a.get_filename() for a in msg.iter_attachments()][-1].endswith(".pdf")
    with SessionLocal() as db:  # drugi przebieg tego samego dnia nic nie dubluje
        assert recurring.run_due(db, today=today) == 0


def test_qr_svg_scales_to_box():
    """Kod QR w PDF ma viewBox bez stalego rozmiaru, wiec CSS (24-30 mm) go skaluje, a nie przycina."""
    from app import pay_qr, payment_qr
    from app.ksef import qr
    long_url = "https://app.sygnavo.com/zaplac/" + "x" * 24
    for s in (payment_qr.url_svg(long_url), payment_qr.svg("1|PL|2"), pay_qr.svg("1|PL|2"), qr.svg(long_url)):
        head = s[:120]
        assert "viewBox" in head and "width=" not in head


def _pdf_pay_uris(data: bytes) -> list[str]:
    import io
    from pypdf import PdfReader
    return [u for page in PdfReader(io.BytesIO(data)).pages for a in (page.get("/Annots") or [])
            if (u := a.get_object().get("/A", {}).get("/URI")) and "/zaplac/" in u]


def test_pdf_has_pay_button_without_mail(client, payu, monkeypatch):
    """PDF pobrany lub wydrukowany z faktury, ktorej nikt nie wyslal mailem, tez ma klikalny przycisk."""
    from app import config
    monkeypatch.setattr(config, "PUBLIC_URL", "https://app.example.pl")
    inv = _new_invoice(client, "vat")
    client.post("/ustawienia/platnosci", data={"action": "demo"})
    assert _pdf_pay_uris(client.get(f"/faktury/{inv}/pdf").content) == []  # test PayU na produkcji: bez linku
    client.post("/ustawienia/platnosci", data={"mode": "prod", "pos_id": "1", "md5": "m", "client_id": "1",
                                               "client_secret": "dobry"})
    first = _pdf_pay_uris(client.get(f"/faktury/{inv}/pdf").content)
    assert first and first[0].startswith("https://app.example.pl/zaplac/")
    again = _pdf_pay_uris(client.get(f"/faktury/{inv}/pdf?pobierz=1").content)
    assert set(again) == set(first)  # ten sam link przy kazdym pobraniu
    token = first[0].rsplit("/", 1)[1]
    with TestClient(client.app) as anon:
        assert "123,00" in anon.get(f"/zaplac/{token}").text
