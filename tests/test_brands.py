"""Marki firmy: logo do wyboru na fakturze, ofercie, umowie cyklicznej i w mailach; izolacja firm."""
import io

from PIL import Image

from test_app import _new_invoice
from test_mail import FakeSmtp, _account, fake_mail  # noqa: F401  (fixture)


def _png(color):
    buf = io.BytesIO()
    Image.new("RGB", (120, 40), color).save(buf, "PNG")
    return buf.getvalue()


def _sel(bid, name, page):
    """Marka zaznaczona w wyborze marki (opcja ma tez miniature logo w data-thumb)."""
    import re
    return re.search(rf'<option value="{bid}" data-thumb="[^"]*" selected>{re.escape(name)}</option>', page) is not None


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
    assert 'name="brand_id"' in page and '<label for="brand_id" class="brand-pick-label"><span>Marka</span>' in page and "Margot Decor" in page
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
    assert _sel(bid, "IPKAM", page)
    with SessionLocal() as db:
        assert db.get(Invoice, inv_id).brand_id == bid


def test_brand_chosen_in_new_offer_form_and_carried_to_invoice(client):
    from test_offers import _offer

    from app.db import SessionLocal
    from app.models import Invoice, Offer
    bid = _brand(client, "Sygnavo")
    page = client.get("/oferty/nowa").text
    assert 'name="brand_id"' in page and '<label for="brand_id" class="brand-pick-label"><span>Marka</span>' in page
    oid = _offer(client, brand_id=str(bid))
    with SessionLocal() as db:
        assert db.get(Offer, oid).brand_id == bid
    assert _sel(bid, "Sygnavo", client.get(f"/oferty/{oid}/edytuj").text)
    copy = client.get(f"/oferty/nowa?kopia={oid}").text
    assert _sel(bid, "Sygnavo", copy)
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


def _wz(client, **extra):
    data = {"issue_date": "2027-01-20", "contractor_id": "", "recipient_name": "Jan Kowalski",
            "recipient_address": "ul. Prosta 1\n00-001 Warszawa", "item_name": ["Wtyk RJ45"], "item_qty": ["2"],
            "item_unit": ["szt."], "item_product": [""], "item_price": ["10,00"], "item_rate": ["23"], "notes": "",
            "action": "issue"}
    data.update(extra)
    r = client.post("/wz/nowa", data=data, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].rsplit("/", 1)[1])


def test_brand_on_wz_form_view_and_pdf(client):
    """Wlasciciel 5.12: na WZ tez wybor marki; logo marki na PDF WZ. Bez marki WZ jak dotad bez logo."""
    import base64

    from app import wz
    from app.db import SessionLocal
    from app.models import CompanyBrand, Delivery
    bid = _brand(client, "Margot Decor")
    page = client.get("/wz/nowa").text
    assert 'name="brand_id"' in page and '<label for="brand_id" class="brand-pick-label"><span>Marka</span>' in page and ">bez logo<" in page
    assert 'name="brand_id"' not in client.get("/wz/nowa?rodzaj=pz").text  # PZ to przyjecie od dostawcy
    wid = _wz(client, brand_id=str(bid))
    plain = _wz(client)
    with SessionLocal() as db:
        d = db.get(Delivery, wid)
        assert d.brand_id == bid
        logo = base64.b64encode(db.get(CompanyBrand, bid).logo).decode()
        assert logo in wz.render_html(d)
        assert "<img class=\"logo\"" not in wz.render_html(db.get(Delivery, plain))
    assert _sel(bid, "Margot Decor", client.get(f"/wz/{wid}").text)
    assert _sel(bid, "Margot Decor", client.get(f"/wz/{wid}/edytuj").text)
    client.post(f"/wz/{plain}/marka", data={"brand_id": str(bid)})
    with SessionLocal() as db:
        assert db.get(Delivery, plain).brand_id == bid
        assert wz.render_pdf(db.get(Delivery, plain))[:4] == b"%PDF"
    client.post(f"/ustawienia/marki/{bid}/usun")
    with SessionLocal() as db:
        assert db.get(Delivery, wid).brand_id is None


def test_wz_brand_inherited_from_invoice_offer_and_to_invoice(client):
    from test_offers import _offer

    from app.db import SessionLocal
    from app.models import Delivery, Invoice
    bid = _brand(client, "Sygnavo")
    inv_id = _new_invoice(client, "vat", brand_id=str(bid))
    assert _sel(bid, "Sygnavo", client.get(f"/wz/nowa?faktura={inv_id}").text)
    oid = _offer(client, brand_id=str(bid))
    r = client.post(f"/oferty/{oid}/wz", follow_redirects=False)
    owz = int(r.headers["location"].split("/")[2])
    with SessionLocal() as db:
        assert db.get(Delivery, owz).brand_id == bid
    # faktura z WZ: wspolna marka przechodzi, rozne marki = logo firmy
    w1, w2 = _wz(client, brand_id=str(bid)), _wz(client, brand_id=str(bid))
    r = client.post("/wz/faktura", data={"ids": [str(w1), str(w2)]}, follow_redirects=False)
    same = int(r.headers["location"].split("/")[2])
    w3, w4 = _wz(client, brand_id=str(bid)), _wz(client)
    r = client.post("/wz/faktura", data={"ids": [str(w3), str(w4)]}, follow_redirects=False)
    mixed = int(r.headers["location"].split("/")[2])
    with SessionLocal() as db:
        assert db.get(Invoice, same).brand_id == bid
        assert db.get(Invoice, mixed).brand_id is None


def test_wz_brand_isolation(client):
    from app.db import SessionLocal
    from app.models import Delivery
    bid = _brand(client, "Tylko firma 1")
    client.post("/firma/2")
    assert "Tylko firma 1" not in client.get("/wz/nowa").text
    wid = _wz(client, brand_id=str(bid))
    client.post(f"/wz/{wid}/marka", data={"brand_id": str(bid)})
    with SessionLocal() as db:
        assert db.get(Delivery, wid).brand_id is None


def test_brand_on_order_form_view_pdf_and_derived(client):
    """5.12: marka tez w zamowieniach; bez marki logo firmy jak dotad. Faktura, WZ i kopia biora marke zamowienia."""
    import base64

    from test_offers import _offer
    from test_orders import _order

    from app import orders
    from app.db import SessionLocal
    from app.models import CompanyBrand, Delivery, Invoice, Order
    bid = _brand(client, "Margot Decor")
    page = client.get("/zamowienia/nowe").text
    assert 'name="brand_id"' in page and '<label for="brand_id" class="brand-pick-label"><span>Marka</span>' in page
    zid = _order(client, brand_id=str(bid))
    plain = _order(client)
    with SessionLocal() as db:
        z = db.get(Order, zid)
        assert z.brand_id == bid and db.get(Order, plain).brand_id is None
        logo = base64.b64encode(db.get(CompanyBrand, bid).logo).decode()
        assert logo in orders.render_html(z)
        assert logo not in orders.render_html(db.get(Order, plain))
    assert _sel(bid, "Margot Decor", client.get(f"/zamowienia/{zid}").text)
    assert _sel(bid, "Margot Decor", client.get(f"/zamowienia/{zid}/edytuj").text)
    assert _sel(bid, "Margot Decor", client.get(f"/zamowienia/nowe?kopia={zid}").text)
    assert client.get(f"/zamowienia/{zid}/pdf").status_code == 200
    _account(client)
    mail = client.get(f"/poczta/nowa?zamowienie={zid}").text  # mail z zamowienia: logo marki zamowienia
    assert f'<option value="{bid}" selected>Margot Decor</option>' in mail
    client.post(f"/zamowienia/{plain}/marka", data={"brand_id": str(bid)})
    client.post(f"/zamowienia/{zid}/faktura")
    client.post(f"/zamowienia/{zid}/wz")
    oid = _offer(client, brand_id=str(bid))
    assert _sel(bid, "Margot Decor", client.get(f"/zamowienia/nowe?oferta={oid}").text)
    with SessionLocal() as db:
        z = db.get(Order, zid)
        assert db.get(Order, plain).brand_id == bid
        assert db.get(Invoice, z.invoice_id).brand_id == bid
        assert db.get(Delivery, z.delivery_id).brand_id == bid
    client.post(f"/ustawienia/marki/{bid}/usun")
    with SessionLocal() as db:
        assert db.get(Order, zid).brand_id is None


def test_order_brand_isolation(client):
    from test_orders import _order

    from app.db import SessionLocal
    from app.models import Order
    bid = _brand(client, "Tylko firma 1")
    client.post("/firma/2")
    assert "Tylko firma 1" not in client.get("/zamowienia/nowe").text
    zid = _order(client, brand_id=str(bid))
    client.post(f"/zamowienia/{zid}/marka", data={"brand_id": str(bid)})
    with SessionLocal() as db:
        assert db.get(Order, zid).brand_id is None


def test_default_brand_visible_before_print(client):
    """Wlasciciel 5.12 12:11: oferta pokazywala "logo firmy", a PDF drukowal IPKAM (logo firmy = logo marki IPKAM).
    Wybor marki ma od razu pokazywac to, co pojdzie na PDF: nazwe marki przy "logo firmy" i miniature logo."""
    from test_offers import _offer

    from app.db import SessionLocal
    from app.models import Company
    ipkam = _brand(client, "IPKAM", color=(10, 120, 10))
    _brand(client, "Margot Decor")
    oid = _offer(client)
    page = client.get(f"/oferty/{oid}").text
    assert '<option value="" data-thumb="">logo firmy</option>' in page  # firma bez logo: nic sie nie drukuje
    from app.models import CompanyBrand
    with SessionLocal() as db:
        b = db.get(CompanyBrand, ipkam)
        c = db.get(Company, b.company_id)
        c.logo, c.logo_type = b.logo, b.logo_type
        db.commit()
    for url in (f"/oferty/{oid}", "/oferty/nowa", "/faktury/nowa", "/zamowienia/nowe"):
        page = client.get(url).text
        assert "logo firmy (IPKAM)</option>" in page, url
        assert 'class="brand-thumb" src="/logo/c' in page, url  # miniatura logo, ktore pojdzie na PDF
    wz_page = client.get("/wz/nowa").text
    assert '<option value="" data-thumb="">bez logo</option>' in wz_page  # WZ bez marki: bez logo, jak dotad
