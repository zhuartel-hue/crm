"""Faktura VAT marza (art. 119 i 120 ustawy o VAT): wyliczenia, numeracja FM, PDF, KSeF FA(3), formularz, konektor."""
from decimal import Decimal

import pytest
from sqlalchemy import select

from test_ksef import _xml, t, validate

BUYER = {"name": "Jan Kowalski", "address": "ul. Prosta 1\n00-001 Warszawa"}


@pytest.fixture()
def db(client):
    from app.db import SessionLocal

    with SessionLocal() as s:
        yield s


def _draft(db, **data):
    from app import services

    data.setdefault("company", "Margot")
    data.setdefault("buyer", BUYER)
    data.setdefault("margin_procedure", "3_1")
    return services.create_invoice_draft(db, "test", data)


def _issue(db, **data):
    from app import services

    return services.issue_invoice(db, "test", _draft(db, **data).id)


def test_margin_line():
    from app import calc

    line = calc.margin_line(Decimal("1"), Decimal("36150"), Decimal("30000"), "23")
    assert (line.gross, line.margin, line.vat, line.net) == (Decimal("36150.00"), Decimal("6150.00"),
                                                              Decimal("1150.00"), Decimal("5000.00"))
    # marza ujemna: bez VAT i bez podstawy
    line = calc.margin_line(Decimal("1"), Decimal("9000"), Decimal("10000"), "23")
    assert (line.margin, line.vat, line.net, line.gross) == (Decimal("-1000.00"), Decimal("0.00"), Decimal("0.00"),
                                                              Decimal("9000.00"))
    # stawka 8% od marzy
    line = calc.margin_line(Decimal("2"), Decimal("54"), Decimal("100"), "8")
    assert (line.margin, line.vat) == (Decimal("8.00"), Decimal("0.59"))
    assert calc.rate_label("m23") == "marża 23%" and calc.rate_label("23") == "23%" and calc.rate_label("zw") == "zw"


def test_margin_invoice_totals_numbering_and_label(db):
    inv = _issue(db, items=[{"name": "Ford Transit", "unit_price": "36150.00", "purchase_price": "30000.00"},
                            {"name": "Opony używane", "unit_price": "500", "purchase_price": "800"}])
    assert inv.kind == "vat" and inv.kind_label == "Faktura VAT marża"
    assert inv.number.startswith("FM/1/")
    assert inv.total_gross == Decimal("36650.00")
    assert inv.total_vat == Decimal("1150.00")  # marza ujemna na oponach nie zmniejsza VAT od auta
    assert inv.total_net == Decimal("5000.00")
    assert inv.margin_total == Decimal("5850.00")
    from app import calc
    assert calc.invoice_summary(inv) == [{"rate": "m23", "net": Decimal("5000.00"), "vat": Decimal("1150.00"),
                                          "gross": Decimal("36650.00")}]
    # zwykla faktura VAT ma swoja serie FV
    from app import services
    fv = services.issue_invoice(db, "test", services.create_invoice_draft(db, "test", {
        "company": "Margot", "buyer": BUYER, "items": [{"name": "Usługa", "unit_price": "123"}]}).id)
    assert fv.number.startswith("FV/1/") and fv.kind_label == "Faktura VAT"
    d = services.invoice_dict(inv)
    assert d["margin_procedure"] == "3_1" and d["margin_total"] == "5850.00" and d["vat_from_margin"] == "1150.00"
    assert d["items"][0]["purchase_price"] == "30000.00" and d["items"][0]["margin"] == "6150.00"


def test_margin_requires_purchase_price_and_rate(db):
    from app.services import ServiceError

    with pytest.raises(ServiceError, match="cen[yę] nabycia"):
        _draft(db, items=[{"name": "Auto", "unit_price": "1000"}])
    with pytest.raises(ServiceError, match="23, 8 albo 5"):
        _draft(db, items=[{"name": "Auto", "unit_price": "1000", "purchase_price": "500", "vat_rate": "zw"}])
    with pytest.raises(ServiceError, match="tylko faktura VAT"):
        _draft(db, kind="advance", advance_gross="100", items=[{"name": "A", "unit_price": "1000", "purchase_price": "1"}])
    with pytest.raises(ServiceError, match="margin_procedure"):
        _draft(db, margin_procedure="9", items=[{"name": "A", "unit_price": "1000", "purchase_price": "1"}])


def test_margin_ksef_xml(db):
    inv = _issue(db, items=[{"name": "Ford Transit 2019, VIN WF0XXXTTGXKA12345", "unit_price": "36150.00",
                             "purchase_price": "30000.00"}])
    doc = validate(_xml(inv))
    assert t(doc, ".//f:Fa/f:RodzajFaktury") == ["VAT"]
    assert t(doc, ".//f:Fa/f:P_13_11") == ["36150.00"] and t(doc, ".//f:Fa/f:P_15") == ["36150.00"]
    assert t(doc, ".//f:Fa/f:P_13_1") == [] and t(doc, ".//f:Fa/f:P_14_1") == []
    assert t(doc, ".//f:PMarzy/f:P_PMarzy") == ["1"] and t(doc, ".//f:PMarzy/f:P_PMarzy_3_1") == ["1"]
    assert t(doc, ".//f:PMarzy/f:P_PMarzyN") == []
    # wiersz bez stawki i bez kwot netto (art. 106e ust. 3)
    assert t(doc, ".//f:FaWiersz/f:P_12") == [] and t(doc, ".//f:FaWiersz/f:P_11") == []
    assert t(doc, ".//f:FaWiersz/f:P_9B") == ["36150"] and t(doc, ".//f:FaWiersz/f:P_11A") == ["36150.00"]
    # pozostale procedury
    for proc in ("2", "3_2", "3_3"):
        x = _issue(db, margin_procedure=proc, items=[{"name": "X", "unit_price": "100", "purchase_price": "50"}])
        assert t(validate(_xml(x)), f".//f:PMarzy/f:P_PMarzy_{proc}") == ["1"]
    # zwykla faktura dalej z P_PMarzyN
    from app import services
    fv = services.issue_invoice(db, "test", services.create_invoice_draft(db, "test", {
        "company": "Margot", "buyer": BUYER, "items": [{"name": "Usługa", "unit_price": "123"}]}).id)
    doc = validate(_xml(fv))
    assert t(doc, ".//f:PMarzy/f:P_PMarzyN") == ["1"] and t(doc, ".//f:Fa/f:P_13_11") == []


def test_margin_correction(db):
    from app import services

    inv = _issue(db, items=[{"name": "Ford Transit", "unit_price": "36150.00", "purchase_price": "30000.00"}])
    kor = services.start_correction(db, "test", inv.id, "Obniżka ceny")
    assert kor.margin_procedure == "3_1" and kor.after_items[0].purchase_price == Decimal("30000.00")
    kor.after_items[0].unit_price = Decimal("35000.00")
    from app import calc
    calc.recalculate(kor)
    db.commit()
    kor = services.issue_invoice(db, "test", kor.id)
    assert kor.number.startswith("FK/") and kor.total_gross == Decimal("-1150.00")
    assert kor.total_vat == Decimal("-215.04") and kor.margin_total == Decimal("-1150.00")
    doc = validate(_xml(kor))
    assert t(doc, ".//f:Fa/f:RodzajFaktury") == ["KOR"]
    assert t(doc, ".//f:Fa/f:P_13_11") == ["-1150.00"] and t(doc, ".//f:Fa/f:P_15") == ["-1150.00"]
    assert t(doc, ".//f:PMarzy/f:P_PMarzy_3_1") == ["1"] and t(doc, ".//f:FaWiersz/f:P_12") == []
    assert t(doc, ".//f:FaWiersz/f:StanPrzed") == ["1"]


def test_margin_pdf(db):
    from app import pdf

    inv = _issue(db, items=[{"name": "Ford Transit", "unit_price": "36150.00", "purchase_price": "30000.00"}])
    html = pdf.render_invoice_html(inv).replace("\u00a0", " ").replace("\u202f", " ")
    assert "Faktura VAT marża" in html and "procedura marży – towary używane" in html
    # bez kwoty VAT, stawki, ceny nabycia i marzy
    import re
    for amount in ("1 150,00", "30 000,00", "6 150,00", "5 000,00"):
        assert not re.search(r"(?<![\d ])" + amount, html), amount
    assert "Stawka" not in html and "VAT od" not in html
    assert "36 150,00" in html
    assert pdf.render_invoice(inv).startswith(b"%PDF")


def test_margin_web_form_car(client):
    from app.db import SessionLocal
    from app.models import Invoice

    r = client.post("/auta/nowe", data={
        "make": "Ford", "model": "Transit", "vin": "WF0XXXTTGXKA12345", "year": "2019", "mileage_km": "184000",
        "registration": "", "purchase_price": "30 000", "asking_price": "36 150", "status": "available",
    }, follow_redirects=False)
    assert r.status_code == 303
    page = client.get("/faktury/nowa?auto=1&marza=3_1").text.replace("\u00a0", " ").replace("\u202f", " ")
    assert 'class="is-margin"' in page
    assert 'name="item_purchase" class="di-purchase n" inputmode="decimal" aria-label="Cena nabycia (łącznie)" placeholder="nabycie" value="30 000,00"' in page
    data = {
        "kind": "vat", "margin_procedure": "3_1", "issue_date": "2027-01-05", "sale_date": "2027-01-05",
        "issue_place": "Chojnice", "payment_method": "transfer", "due_date": "2027-01-12", "paid": "",
        "buyer_name": "Jan Kowalski", "buyer_nip": "", "buyer_address": "ul. Prosta 1\n00-001 Warszawa",
        "contractor_id": "", "car_id": "1", "notes": "",
        "item_name": ["Samochód Ford Transit"], "item_qty": ["1"], "item_unit": ["szt."], "item_price": ["36 150,00"],
        "item_purchase": ["30 000,00"], "item_rate": ["23"], "action": "issue",
    }
    r = client.post("/faktury/nowa", data=data, follow_redirects=False)
    assert r.status_code == 303, r.text
    inv_id = int(r.headers["location"].rsplit("/", 1)[1])
    with SessionLocal() as db:
        inv = db.get(Invoice, inv_id)
        assert inv.margin_procedure == "3_1" and inv.number.startswith("FM/1/") and inv.prices_gross
        assert inv.total_vat == Decimal("1150.00") and inv.car.status == "sold"
    view = client.get(f"/faktury/{inv_id}").text.replace("\u00a0", " ").replace("\u202f", " ")
    assert "Faktura VAT marża" in view and "marża 23%" in view and "6 150,00" in view
    assert "/umowy/nowa?faktura=" not in view
    # brak ceny nabycia: blad formularza, nic nie zapisane
    bad = dict(data, item_purchase=[""])
    r = client.post("/faktury/nowa", data=bad, follow_redirects=False)
    assert r.status_code == 200 and "cenę nabycia" in r.text
    # raport sprzedazy pokazuje marze osobno
    rep = client.get("/raporty/sprzedaz?od=2027-01-01&do=2027-01-31").text
    assert "marża 23%" in rep and "VAT marża" in rep and "podstawa opodatkowania" in rep


def test_margin_mcp_car_draft(db):
    from app import services
    from app.models import Car, Company

    company = db.scalar(select(Company).where(Company.short_name == "Margot"))
    car = Car(company_id=company.id, make="Skoda", model="Octavia", vin="TMBTEST", purchase_price=Decimal("20000"),
              asking_price=Decimal("24600"), status="available")
    db.add(car)
    db.commit()
    inv = _draft(db, car_id=car.id)
    assert inv.after_items[0].purchase_price == Decimal("20000.00")
    assert inv.total_vat == Decimal("860.16") and inv.total_gross == Decimal("24600.00")
    summary = services.sales_summary(db, "Margot", inv.issue_date.strftime("%Y-%m"))
    assert summary["cars_sold"] == []  # szkic nie jest sprzedaza
    inv = services.issue_invoice(db, "test", inv.id)
    summary = services.sales_summary(db, "Margot", inv.issue_date.strftime("%Y-%m"))
    # zysk = marza minus VAT od marzy
    assert summary["cars_sold"][0]["profit"] == "3739.84"
