"""Edycja wystawionej WZ/PZ (wlasciciel 2026-12-03 11:20: „nie mam mozliwosci edycji WZ”).

Numer zostaje, stan magazynu dostaje tylko roznice, data tylko w tym samym okresie numeracji,
podpis odbiorcy zostaje, faktura do WZ nie zmienia sie sama, firmy osobno.
"""
from decimal import Decimal

from test_wz import _doc, _new_product, _signature


def _form(d, **over):
    data = {"issue_date": d.issue_date.isoformat(), "contractor_id": str(d.contractor_id or ""),
            "recipient_name": d.recipient_name, "recipient_address": d.recipient_address, "title": d.title or "",
            "item_name": [it.name for it in d.items], "item_qty": [str(it.quantity) for it in d.items],
            "item_unit": [it.unit for it in d.items], "item_product": [str(it.product_id or "") for it in d.items],
            "item_price": [str(it.unit_price) if it.unit_price is not None else "" for it in d.items],
            "item_rate": [it.vat_rate for it in d.items], "notes": d.notes, "action": "save"}
    data.update(over)
    return data


def _load(wid):
    from app.db import SessionLocal
    from app.models import Delivery
    db = SessionLocal()
    d = db.get(Delivery, wid)
    _ = list(d.items)
    return db, d


def _stock(pid):
    from app.db import SessionLocal
    from app.models import Product
    with SessionLocal() as db:
        return db.get(Product, pid).stock


def test_issued_wz_edit_button_form_and_save(client):
    pid = _new_product(client, stock="50")
    wid = _doc(client, "wz", pid, "10")
    view = client.get(f"/wz/{wid}").text
    assert f'href="/wz/{wid}/edytuj"' in view
    form = client.get(f"/wz/{wid}/edytuj").text
    assert "Zapisz zmiany" in form and "Numer WZ/1/02/2027 zostaje" in form
    assert 'value="issue"' not in form  # bez „Wystaw” na wystawionej
    assert _stock(pid) == Decimal("40")
    db, d = _load(wid)
    data = _form(d, recipient_name="Hurtownia Z", notes="Brama od tyłu", issue_date="2027-02-10",
                 item_qty=["12"], item_price=["3,00"])
    db.close()
    r = client.post(f"/wz/{wid}/edytuj", data=data, follow_redirects=False)
    assert r.status_code == 303, r.text
    page = client.get(r.headers["location"]).text
    assert "Zapisano zmiany w WZ/1/02/2027" in page and "Stan magazynu poprawiony o różnicę" in page
    assert "Hurtownia Z" in page and "Brama od tyłu" in page and "10.02.2027" in page and "44,28" in page
    db, d = _load(wid)
    assert d.number == "WZ/1/02/2027" and d.status == "issued" and d.items[0].quantity == 12
    db.close()
    assert _stock(pid) == Decimal("38")  # 50 - 12, nie 50 - 10 - 12
    # druga zmiana z powrotem: stan wraca
    db, d = _load(wid)
    data = _form(d, item_qty=["10"])
    db.close()
    client.post(f"/wz/{wid}/edytuj", data=data)
    assert _stock(pid) == Decimal("40")
    # produkt pokazuje ruch „Zmiana WZ/1/02/2027”
    assert "zmiana dokumentu" in client.get(f"/produkty/{pid}").text
    # dziennik zmian
    from app.db import SessionLocal
    from app.models import AuditLog
    with SessionLocal() as s:
        assert s.query(AuditLog).filter(AuditLog.action == "wz.edit").count() == 2


def test_pz_edit_adds_difference_and_removed_line_returns_stock(client):
    pid = _new_product(client, stock="0")
    pz = _doc(client, "pz", pid, "100")
    assert _stock(pid) == Decimal("100")
    db, d = _load(pz)
    data = _form(d, item_name=["Kabel C6"], item_qty=["80"])
    db.close()
    client.post(f"/wz/{pz}/edytuj", data=data)
    assert _stock(pid) == Decimal("80")
    # zamiana produktu na pozycje bez produktu: caly wplyw PZ znika
    db, d = _load(pz)
    data = _form(d, item_name=["Coś innego"], item_product=[""])
    db.close()
    client.post(f"/wz/{pz}/edytuj", data=data)
    assert _stock(pid) == Decimal("0")


def test_issued_wz_date_only_in_same_month_and_validation(client):
    pid = _new_product(client, stock="5")
    wid = _doc(client, "wz", pid, "1")
    db, d = _load(wid)
    data = _form(d, issue_date="2027-03-01")
    data2 = _form(d, recipient_name="")
    data3 = _form(d, item_name=[""])
    db.close()
    r = client.post(f"/wz/{wid}/edytuj", data=data)
    assert "Datę można zmienić tylko w tym samym miesiącu" in r.text
    assert "Podaj odbiorcę" in client.post(f"/wz/{wid}/edytuj", data=data2).text
    assert "nie ma pozycji" in client.post(f"/wz/{wid}/edytuj", data=data3).text
    db, d = _load(wid)
    assert d.issue_date.isoformat() == "2027-02-03" and d.recipient_name == "Hurtownia Y" and len(d.items) == 1
    db.close()
    assert _stock(pid) == Decimal("4")


def test_signed_wz_signature_stays_after_any_change(client):
    """Wlasciciel 2026-12-03 11:27: podpis zostaje takze po zmianie towaru lub ilosci."""
    pid = _new_product(client, stock="20")
    wid = _doc(client, "wz", pid, "2")
    client.post(f"/wz/{wid}/podpis", data={"signature": _signature(), "signed_by": "Jan Odbiorca"})
    form = client.get(f"/wz/{wid}/edytuj").text
    assert "WZ jest podpisana przez Jan Odbiorca. Podpis zostaje" in form
    db, d = _load(wid)
    data = _form(d, item_qty=["3"], item_price=["9,99"], notes="nowa uwaga")
    db.close()
    page = client.post(f"/wz/{wid}/edytuj", data=data).text
    assert "podpisana" in page and "Jan Odbiorca" in page and "nowa uwaga" in page
    db, d = _load(wid)
    assert d.signature_png and d.signed_by == "Jan Odbiorca" and d.items[0].quantity == 3
    db.close()
    assert _stock(pid) == Decimal("17")


def test_invoiced_wz_edit_warns_invoice_unchanged(client):
    pid = _new_product(client, stock="20")
    wid = _doc(client, "wz", pid, "2")
    r = client.post(f"/wz/{wid}/faktura", follow_redirects=False)
    inv_url = r.headers["location"].replace("/edytuj", "")
    form = client.get(f"/wz/{wid}/edytuj").text
    assert "Do tej WZ jest już faktura" in form and "Faktura nie zmieni się sama" in form
    db, d = _load(wid)
    data = _form(d, item_qty=["5"])
    db.close()
    page = client.post(f"/wz/{wid}/edytuj", data=data).text
    assert "Faktura do tej WZ nie zmieniła się sama" in page
    db, d = _load(wid)
    assert d.invoice_id and d.items[0].quantity == 5  # powiazanie z faktura zostaje
    db.close()
    assert client.get(inv_url).status_code == 200


def test_issued_wz_edit_other_company_404(client):
    pid = _new_product(client, stock="20")
    wid = _doc(client, "wz", pid, "2")
    db, d = _load(wid)
    data = _form(d, item_qty=["7"])
    db.close()
    client.post("/firma/2")
    assert client.get(f"/wz/{wid}/edytuj").status_code == 404
    assert client.post(f"/wz/{wid}/edytuj", data=data).status_code == 404
    client.post("/firma/1")
    assert _stock(pid) == Decimal("18")
