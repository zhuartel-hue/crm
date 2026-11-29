"""Adres w trzech polach (ulica, kod, miasto) na fakturze i dokumentach; e-mail i telefon nabywcy."""
from sqlalchemy import select

from app import address


def test_split_and_join():
    assert address.split("Prochowa 5\n89-600 CHOJNICE") == ("Prochowa 5", "89-600", "CHOJNICE", True)
    assert address.split("ul. Długa 1, 00-001 Warszawa") == ("ul. Długa 1", "00-001", "Warszawa", True)
    assert address.split("Prochowa 5\n89 600 Chojnice")[:3] == ("Prochowa 5", "89-600", "Chojnice")
    assert address.split("Hauptstr. 3\n10115 Berlin")[:3] == ("Hauptstr. 3", "10115", "Berlin")
    assert address.split("") == ("", "", "", True)
    assert address.split("Kartuska 459b/5\n80.298 Gdańsk") == ("Kartuska 459b/5", "80-298", "Gdańsk", True)
    assert address.split("Bytowska\n89--600 Chojnice")[:3] == ("Bytowska", "89-600", "Chojnice")
    assert address.split("Charzykowy") == ("", "", "Charzykowy", False)
    # Bez kodu nie zgadujemy po cichu: wynik oznaczony do sprawdzenia.
    assert address.split("Długa 1\nWarszawa") == ("Długa 1", "", "Warszawa", False)
    assert address.join("Prochowa 5", "89 600", "Chojnice") == "Prochowa 5\n89-600 Chojnice"
    assert address.join("", "", "Chojnice") == "Chojnice"
    assert address.join("", "", "") == ""


def test_from_form_prefers_three_fields():
    assert address.from_form({"a__street": "Prosta 1", "a__postal": "00-001", "a__city": "Warszawa", "a": "x"}, "a") \
        == "Prosta 1\n00-001 Warszawa"
    assert address.from_form({"a": " stary\ntekst "}, "a") == "stary\ntekst"


def _invoice(client, **extra):
    data = {
        "kind": "vat", "issue_date": "2027-01-05", "sale_date": "2027-01-05", "issue_place": "Chojnice",
        "payment_method": "transfer", "due_date": "2027-01-12", "paid": "", "buyer_name": "Maria Test", "buyer_nip": "",
        "buyer_address__street": "Prochowa 5", "buyer_address__postal": "89-600", "buyer_address__city": "Chojnice",
        "buyer_email": "maria@example.com", "buyer_phone": "+48 600 100 200",
        "save_contractor": "1", "contractor_id": "", "car_id": "", "notes": "",
        "item_name": ["Usługa"], "item_qty": ["1"], "item_unit": ["szt."], "item_price": ["123,00"],
        "item_rate": ["23"], "item_purchase": [""], "prices_gross": "1", "action": "draft",
    }
    data.update(extra)
    r = client.post("/faktury/nowa", data=data, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].rsplit("/", 1)[1])


def test_invoice_three_fields_new_contractor_gets_email_phone(client):
    form = client.get("/faktury/nowa").text
    assert 'name="buyer_address__street"' in form and 'name="buyer_address__postal"' in form
    assert 'name="buyer_address__city"' in form and 'name="buyer_phone"' in form and 'name="buyer_email"' in form
    assert 'name="buyer_address"' not in form
    iid = _invoice(client)
    from app.db import SessionLocal
    from app.models import Contractor, Invoice
    with SessionLocal() as db:
        inv = db.get(Invoice, iid)
        assert inv.buyer_address == "Prochowa 5\n89-600 Chojnice"
        c = db.get(Contractor, inv.contractor_id)
        assert (c.street, c.postal_code, c.city) == ("Prochowa 5", "89-600", "Chojnice")
        assert (c.email, c.phone) == ("maria@example.com", "+48 600 100 200")
        cid = c.id
    # Edycja: pola rozdzielone, e-mail i telefon z karty; zmiana telefonu poprawia kartę.
    page = client.get(f"/faktury/{iid}/edytuj").text
    assert 'value="Prochowa 5"' in page and 'value="89-600"' in page and 'value="+48 600 100 200"' in page
    _invoice(client, contractor_id=str(cid), save_contractor="", buyer_phone="500 500 500")
    with SessionLocal() as db:
        c = db.get(Contractor, cid)
        assert c.phone == "500 500 500" and c.email == "maria@example.com"
        assert len(db.scalars(select(Contractor).where(Contractor.name == "Maria Test")).all()) == 1


def test_old_single_line_address_shown_split_with_warning(client):
    from app.db import SessionLocal
    from app.models import Invoice
    iid = _invoice(client, save_contractor="")
    with SessionLocal() as db:
        db.get(Invoice, iid).buyer_address = "Długa 1\nWarszawa"
        db.commit()
    page = client.get(f"/faktury/{iid}/edytuj").text
    assert 'value="Długa 1"' in page and 'value="Warszawa"' in page and "Sprawdź adres" in page


def test_wz_three_fields(client):
    form = client.get("/wz/nowa").text
    assert 'name="recipient_address__street"' in form
    data = {"issue_date": "2027-01-20", "contractor_id": "", "recipient_name": "Jan",
            "recipient_address__street": "Prosta 1", "recipient_address__postal": "00 001",
            "recipient_address__city": "Warszawa", "item_name": ["Kabel"], "item_qty": ["1"], "item_unit": ["m"],
            "item_product": [""], "notes": "", "action": "draft"}
    r = client.post("/wz/nowa", data=data, follow_redirects=False)
    assert r.status_code == 303, r.text
    from app.db import SessionLocal
    from app.models import Delivery
    with SessionLocal() as db:
        d = db.get(Delivery, int(r.headers["location"].rsplit("/", 1)[1]))
        assert d.recipient_address == "Prosta 1\n00-001 Warszawa"


def test_offer_order_recurring_forms_have_three_fields(client):
    for url in ("/oferty/nowa", "/zamowienia/nowe", "/umowy/nowa"):
        r = client.get(url)
        assert r.status_code == 200 and 'name="recipient_address__city"' in r.text, url


def test_address_report_lists_unsplittable(client, capsys):
    from app import address_report
    from app.db import SessionLocal
    from app.models import Invoice
    iid = _invoice(client, save_contractor="")
    _invoice(client, save_contractor="")
    with SessionLocal() as db:
        db.get(Invoice, iid).buyer_address = "Długa 1\nWarszawa"
        db.commit()
    address_report.main()
    out = capsys.readouterr().out
    assert "Długa 1 | Warszawa" in out and "RAZEM: 2 adresow, do sprawdzenia 1" in out


def test_country_field_on_invoice_and_contractor(client):
    form = client.get("/faktury/nowa").text
    assert 'name="buyer_country"' in form and '<option value="PL" selected>Polska</option>' in form
    iid = _invoice(client, buyer_country="de")
    from app.db import SessionLocal
    from app.models import Contractor, Invoice
    with SessionLocal() as db:
        inv = db.get(Invoice, iid)
        assert inv.buyer_country == "DE" and db.get(Contractor, inv.contractor_id).country == "DE"
    page = client.get(f"/faktury/{iid}").text
    assert "Niemcy" in page
    assert client.get(f"/faktury/{iid}/pdf").status_code == 200
    for url in ("/wz/nowa", "/oferty/nowa", "/zamowienia/nowe", "/umowy/nowa"):
        assert 'name="recipient_country"' in client.get(url).text, url
