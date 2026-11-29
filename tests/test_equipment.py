"""Sprzet i serwis: urzadzenie u klienta, gwarancja, przeglady, historia serwisu."""
import datetime as dt
from decimal import Decimal


def _contractor(client):
    from app.db import SessionLocal
    from app.models import Contractor
    with SessionLocal() as db:
        c = Contractor(company_id=1, name="Hotel Pod Lipą", nip="5551112233", city="Chojnice", street="ul. Lipowa 1",
                       postal_code="89-600")
        db.add(c)
        db.commit()
        return c.id


def test_equipment_flow(client):
    cid = _contractor(client)
    assert "Hotel Pod Lipą" in client.get(f"/sprzet/nowy?kontrahent={cid}").text
    soon = (dt.date.today() + dt.timedelta(days=10)).isoformat()
    r = client.post("/sprzet/nowy", data={"name": "Rejestrator NVR 16", "category": "rejestrator", "serial_no": "SN-778",
                                          "inventory_no": "INW/1", "barcode": "590123", "contractor_id": str(cid),
                                          "location": "recepcja", "warranty_until": soon, "warranty_remind_days": "30",
                                          "service_interval_months": "12", "install_date": "2026-01-15", "price": "1 200,50"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    eid = int(r.headers["location"].rsplit("/", 1)[1])
    page = client.get(f"/sprzet/{eid}").text
    assert "SN-778" in page and "gwarancja do" in page
    from app.db import SessionLocal
    from app.models import Equipment
    with SessionLocal() as db:
        e = db.get(Equipment, eid)
        assert e.next_service == dt.date(2027, 1, 15) and str(e.price) == "1200.50"
    # wyszukiwanie po numerze seryjnym, kodzie i kliencie; widok gwarancji
    for q in ("SN-778", "590123", "Lipą"):
        assert "Rejestrator NVR 16" in client.get(f"/sprzet?q={q}").text
    assert "Rejestrator NVR 16" in client.get("/sprzet?widok=gwarancje").text
    assert "Rejestrator NVR 16" in client.get(f"/kontrahenci/{cid}").text
    # przeglad przesuwa termin
    client.post(f"/sprzet/{eid}/serwis", data={"date": "2026-11-20", "kind": "przeglad", "description": "Czyszczenie, test dysków"})
    with SessionLocal() as db:
        e = db.get(Equipment, eid)
        assert e.next_service == dt.date(2027, 11, 20) and e.services[0].description == "Czyszczenie, test dysków"
        sid = e.services[0].id
    assert "Czyszczenie, test dysków" in client.get(f"/sprzet/{eid}").text
    client.post(f"/sprzet/{eid}/serwis/{sid}/usun")
    # wycofanie
    client.post(f"/sprzet/{eid}", data={"name": "Rejestrator NVR 16", "active": ["1", "0"], "contractor_id": str(cid)})
    assert "Rejestrator NVR 16" not in client.get("/sprzet").text
    assert "Rejestrator NVR 16" in client.get("/sprzet?widok=wycofane").text
    assert "Podaj nazwę" in client.post("/sprzet/nowy", data={"name": ""}).text
    client.post(f"/sprzet/{eid}/usun")
    with SessionLocal() as db:
        assert db.get(Equipment, eid) is None


def test_equipment_purchase_value(client):
    """Wartosc zakupu: netto albo brutto ze stawka VAT, suma na liscie i eksport CSV z filtrami."""
    from app.db import SessionLocal
    from app.models import Equipment
    cid = _contractor(client)

    def add(**data):
        r = client.post("/sprzet/nowy", data=data, follow_redirects=False)
        assert r.status_code == 303, r.text
        return int(r.headers["location"].rsplit("/", 1)[1])

    a = add(name="Kamera A", contractor_id=str(cid), price="1\xa0000,00", vat_rate="23", purchase_date="2026-03-01")
    b = add(name="Kamera B", price_gross="108,00", vat_rate="8", price_from="gross", purchase_date="2026-06-01")
    c = add(name="Kamera C", price="100", price_gross="999", vat_rate="zw")  # netto wpisane ostatnio: brutto = netto
    d = add(name="Kamera D")
    with SessionLocal() as db:
        ea, eb, ec, ed = (db.get(Equipment, i) for i in (a, b, c, d))
        assert (str(ea.price), str(ea.price_gross), ea.vat_rate) == ("1000.00", "1230.00", "23")
        assert (str(eb.price), str(eb.price_gross)) == ("100.00", "108.00")
        assert (str(ec.price), str(ec.price_gross)) == ("100.00", "100.00")
        assert ed.price is None and ed.price_gross is None and ed.value_gross is None
        # sprzet z Firmao: tylko cena netto, brutto liczone ze stawki
        ed.price = Decimal("50.00")
        db.commit()
        assert str(db.get(Equipment, d).value_gross) == "61.50"
    page = client.get("/sprzet").text
    assert "4 szt." in page and "1\xa0250,00" in page and "1\xa0499,50" in page
    assert "1\xa0230,00" in client.get(f"/sprzet/{a}").text
    # filtry: klient, data zakupu
    assert "1\xa0000,00" in client.get(f"/sprzet?kontrahent={cid}").text and "Kamera B" not in client.get(f"/sprzet?kontrahent={cid}").text
    page = client.get("/sprzet?od=2026-05-01&do=2026-12-31").text
    assert "Kamera B" in page and "Kamera A" not in page and "1 szt." in page
    csv = client.get("/sprzet/csv?od=2026-01-01").content.decode("utf-8-sig")
    assert csv.splitlines()[0].startswith("Urządzenie;") and "Kamera A" in csv and "1230,00" in csv
    assert "Kamera C" not in csv  # bez daty zakupu
    assert "Sprawdź" in client.post("/sprzet/nowy", data={"name": "X", "price": "abc"}).text
    assert "Sprawdź" in client.post("/sprzet/nowy", data={"name": "X", "price": "-5"}).text
