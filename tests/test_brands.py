"""Marki firmy: logo do wyboru na fakturze, ofercie, umowie cyklicznej i w mailach; izolacja firm."""
import io

from PIL import Image

from test_app import _new_invoice
from test_mail import FakeSmtp, _account, fake_mail  # noqa: F401  (fixture)


def _png(color):
    buf = io.BytesIO()
    Image.new("RGB", (120, 40), color).save(buf, "PNG")
    return buf.getvalue()


def _brand(client, name, color=(200, 20, 20)):
    r = client.post("/ustawienia/marki", data={"name": name}, files={"logo": ("l.png", _png(color), "image/png")},
                    follow_redirects=False)
    assert r.status_code == 303
    from app.db import SessionLocal
    from app.models import CompanyBrand
    with SessionLocal() as db:
        return db.query(CompanyBrand).filter_by(name=name).one().id


def test_brand_on_invoice_pdf_and_mail(client, fake_mail):
    from app import pdf
    from app.db import SessionLocal
    from app.models import CompanyBrand, Invoice
    bid = _brand(client, "Marka Kamery")
    page = client.get("/ustawienia").text
    assert "Marka Kamery" in page and f"/ustawienia/marki/{bid}/logo" in page
    assert client.get(f"/ustawienia/marki/{bid}/logo").status_code == 200
    inv_id = _new_invoice(client, "vat", buyer_name="Jan Kowalski")
    assert "Marka (logo" in client.get(f"/faktury/{inv_id}").text
    client.post(f"/faktury/{inv_id}/marka", data={"brand_id": str(bid)})
    with SessionLocal() as db:
        inv = db.get(Invoice, inv_id)
        assert inv.brand_id == bid
        b = db.get(CompanyBrand, bid)
        import base64
        assert base64.b64encode(b.logo).decode() in pdf.render_invoice_html(inv)
        brand_logo = b.logo
    acc_id = _account(client)
    client.post("/poczta/nowa", data={"account_id": str(acc_id), "to": "klient@test.pl", "cc": "", "subject": "FV",
                                      "body": "Dzień dobry\n\n[logo firmy]", "in_reply_to": "", "invoice_id": str(inv_id),
                                      "brand_id": str(bid)})
    msg = FakeSmtp.sent[-1]
    imgs = [p.get_content() for p in msg.walk() if p.get_content_type() == "image/png"]
    assert imgs == [brand_logo]
    assert 'alt="Marka Kamery"' in msg.get_body(("html",)).get_content()


def test_mailbox_default_brand_and_delete(client, fake_mail):
    from app.db import SessionLocal
    from app.models import MailAccount
    bid = _brand(client, "Sygnavo")
    acc_id = _account(client, brand_id=str(bid))
    with SessionLocal() as db:
        assert db.get(MailAccount, acc_id).brand_id == bid
    client.post("/poczta/nowa", data={"account_id": str(acc_id), "to": "k@test.pl", "cc": "", "subject": "x",
                                      "body": "a\n[logo firmy]", "in_reply_to": "", "invoice_id": ""})
    assert 'alt="Sygnavo"' in FakeSmtp.sent[-1].get_body(("html",)).get_content()
    client.post(f"/ustawienia/marki/{bid}/usun")
    with SessionLocal() as db:
        assert db.get(MailAccount, acc_id).brand_id is None


def test_brand_isolation(client):
    from app.db import SessionLocal
    from app.models import Invoice
    bid = _brand(client, "Tylko firma 1")
    client.post("/firma/2")
    assert "Tylko firma 1" not in client.get("/ustawienia").text
    assert client.get(f"/ustawienia/marki/{bid}/logo").status_code == 404
    assert client.post(f"/ustawienia/marki/{bid}/usun").status_code == 404
    inv_id = _new_invoice(client, "vat", buyer_name="Firma Dwa Klient")
    client.post(f"/faktury/{inv_id}/marka", data={"brand_id": str(bid)})
    with SessionLocal() as db:
        assert db.get(Invoice, inv_id).brand_id is None


def test_client_logo_in_menu_and_signature_logo(client, fake_mail):
    from app.db import SessionLocal
    from app.models import Company
    page = client.get("/").text
    assert "co-logo" not in page and "Sygnavo" in page
    assert page.index('href="/zamowienia"') < page.index('href="/poczta"') < page.index('href="/koszty"')
    with SessionLocal() as db:
        c = db.get(Company, 1)
        c.logo, c.logo_type = _png((1, 2, 3)), "image/png"
        db.commit()
    page = client.get("/").text
    assert "co-logo" in page and "Sygnavo" in page
    assert client.get("/firma/logo").status_code == 200
    acc_id = _account(client)
    # Logo w tresci (z szablonu), nie z podpisu skrzynki: tego juz nie ma (2.12.2026).
    client.post("/poczta/nowa", data={"account_id": str(acc_id), "to": "k@test.pl", "cc": "", "subject": "x",
                                      "body": "Treść\nPozdrawiam\n[logo firmy]", "in_reply_to": "", "invoice_id": ""})
    msg = FakeSmtp.sent[-1]
    assert "cid:" in msg.get_body(("html",)).get_content()
    assert "{logo}" not in msg.get_body(("plain",)).get_content()


def test_templates_under_mail_with_default_star_and_brand(client):
    from app.db import SessionLocal
    from app.models import EmailTemplate
    page = client.get("/szablony").text
    assert 'href="/poczta">Wiadomości' in page and "Faktura cykliczna" in page
    bid = _brand(client, "Marka Szablonu")
    r = client.post("/szablony/nowy", data={"name": "Cykliczna B", "kind": "recurring", "subject": "{numer}",
                                            "body": "Dzień dobry\n{logo}", "brand_id": str(bid)}, follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        t = db.query(EmailTemplate).filter_by(name="Cykliczna B").one()
        tid, assert_brand = t.id, t.brand_id
        assert assert_brand == bid and not t.is_default
    client.post(f"/szablony/{tid}/domyslny")
    with SessionLocal() as db:
        rows = db.query(EmailTemplate).filter_by(company_id=1, kind="recurring").all()
        assert [x.name for x in rows if x.is_default] == ["Cykliczna B"]


def test_brand_chosen_in_new_invoice_form(client):
    """Wlasciciel 5.12: marke wybiera sie juz przy tworzeniu faktury (pole w formularzu), a korekta ja dziedziczy."""
    from app.db import SessionLocal
    from app.models import Invoice
    bid = _brand(client, "Margot Decor")
    page = client.get("/faktury/nowa").text
    assert 'name="brand_id"' in page and "Marka (logo na fakturze i w mailu)" in page and "Margot Decor" in page
    inv_id = _new_invoice(client, "vat", brand_id=str(bid))
    with SessionLocal() as db:
        assert db.get(Invoice, inv_id).brand_id == bid
    r = client.post(f"/faktury/{inv_id}/korekta", follow_redirects=False)
    corr_id = int(r.headers["location"].split("/")[2])
    with SessionLocal() as db:
        assert db.get(Invoice, corr_id).brand_id == bid
    # pusta wartosc = logo firmy, jak dotad
    plain = _new_invoice(client, "vat", brand_id="")
    with SessionLocal() as db:
        assert db.get(Invoice, plain).brand_id is None


def test_brand_kept_when_editing_draft(client):
    from app.db import SessionLocal
    from app.models import Invoice
    bid = _brand(client, "IPKAM")
    inv_id = _new_invoice(client, "vat", action="draft", brand_id=str(bid))
    page = client.get(f"/faktury/{inv_id}/edytuj").text
    assert f'<option value="{bid}" selected>IPKAM</option>' in page
    with SessionLocal() as db:
        assert db.get(Invoice, inv_id).brand_id == bid


def test_brand_chosen_in_new_offer_form_and_carried_to_invoice(client):
    from test_offers import _offer

    from app.db import SessionLocal
    from app.models import Invoice, Offer
    bid = _brand(client, "Sygnavo")
    page = client.get("/oferty/nowa").text
    assert 'name="brand_id"' in page and "Marka (logo na ofercie i w mailu)" in page
    oid = _offer(client, brand_id=str(bid))
    with SessionLocal() as db:
        assert db.get(Offer, oid).brand_id == bid
    assert f'<option value="{bid}" selected>Sygnavo</option>' in client.get(f"/oferty/{oid}/edytuj").text
    copy = client.get(f"/oferty/nowa?kopia={oid}").text
    assert f'<option value="{bid}" selected>Sygnavo</option>' in copy
    r = client.post(f"/oferty/{oid}/faktura", follow_redirects=False)
    inv_id = int(r.headers["location"].split("/")[2])
    with SessionLocal() as db:
        assert db.get(Invoice, inv_id).brand_id == bid


def test_brand_from_other_firm_ignored_in_forms(client):
    from test_offers import _offer

    from app.db import SessionLocal
    from app.models import Invoice, Offer
    bid = _brand(client, "Tylko firma 1")
    client.post("/firma/2")
    assert "Tylko firma 1" not in client.get("/faktury/nowa").text
    inv_id = _new_invoice(client, "vat", buyer_name="Klient firmy 2", brand_id=str(bid))
    oid = _offer(client, brand_id=str(bid))
    with SessionLocal() as db:
        assert db.get(Invoice, inv_id).brand_id is None and db.get(Offer, oid).brand_id is None
