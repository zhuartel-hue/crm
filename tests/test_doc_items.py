"""Pozycje prosto na podgladzie dokumentu (oferta, zamowienie, szkic WZ) i wybor kolumn pozycji."""
from test_offers import _offer
from test_orders import _order


def _items(names, qtys, prices, rates=None, units=None, products=None):
    n = len(names)
    return {"item_name": names, "item_qty": qtys, "item_price": prices, "item_rate": rates or ["23"] * n,
            "item_unit": units or ["szt."] * n, "item_product": products or [""] * n}


def test_offer_items_inline_add_edit_delete(client):
    from app.db import SessionLocal
    from app.models import Offer

    oid = _offer(client)
    page = client.get(f"/oferty/{oid}").text
    assert 'id="di-form"' in page and f'action="/oferty/{oid}/pozycje"' in page and "+ Dodaj pozycję" in page
    # zmiana nazwy i ilosci, usuniecie "Dojazd", dodanie nowej pozycji
    r = client.post(f"/oferty/{oid}/pozycje", data=_items(["Przegląd roczny", "Filtr"], ["2", "1"], ["500,00", "80"]))
    assert "Zapisano pozycje" in r.text
    with SessionLocal() as db:
        o = db.get(Offer, oid)
        assert [it.name for it in o.items] == ["Przegląd roczny", "Filtr"]
        assert str(o.total_net) == "1080.00" and str(o.total_gross) == "1328.40"
        assert o.recipient_name == "Hurt Sp. z o.o." and o.internal_notes == "Klient pyta o rabat."
    # oferta wymaga ceny; blad nie zmienia pozycji
    r = client.post(f"/oferty/{oid}/pozycje", data=_items(["Bez ceny"], ["1"], [""]))
    assert "Nie zapisano pozycji" in r.text and "podaj cenę" in r.text
    r = client.post(f"/oferty/{oid}/pozycje", data=_items([""], ["1"], [""]))
    assert "nie ma pozycji" in r.text
    with SessionLocal() as db:
        assert len(db.get(Offer, oid).items) == 2
    # inna firma nie zmieni oferty
    client.post("/firma/2")
    assert client.post(f"/oferty/{oid}/pozycje", data=_items(["X"], ["1"], ["1"]),
                       follow_redirects=False).status_code == 404
    client.post("/firma/1")


def test_order_items_inline(client):
    from app.db import SessionLocal
    from app.models import Order

    zid = _order(client)
    assert f'action="/zamowienia/{zid}/pozycje"' in client.get(f"/zamowienia/{zid}").text
    r = client.post(f"/zamowienia/{zid}/pozycje", data=_items(["Kabel", "Usługa bez ceny"], ["3", "1"], ["10", ""]))
    assert "Zapisano pozycje" in r.text
    with SessionLocal() as db:
        z = db.get(Order, zid)
        assert [it.name for it in z.items] == ["Kabel", "Usługa bez ceny"] and str(z.total_net) == "30.00"


def test_wz_items_inline_only_draft(client):
    data = {"issue_date": "2027-01-20", "recipient_name": "Firma X", "recipient_address": "", "contractor_id": "",
            "item_name": ["Towar"], "item_qty": ["1"], "item_unit": ["szt."], "item_product": [""], "notes": "",
            "action": "save"}
    wid = int(client.post("/wz/nowa", data=data, follow_redirects=False).headers["location"].rsplit("/", 1)[1])
    assert f'action="/wz/{wid}/pozycje"' in client.get(f"/wz/{wid}").text
    r = client.post(f"/wz/{wid}/pozycje", data=_items(["Towar", "Drugi"], ["2", "1"], ["", "5"]))
    assert "Zapisano pozycje" in r.text and "Drugi" in r.text
    client.post(f"/wz/{wid}/wystaw")
    page = client.get(f"/wz/{wid}").text
    assert 'id="di-form"' not in page and "Drugi" in page
    assert client.post(f"/wz/{wid}/pozycje", data=_items(["X"], ["1"], [""]),
                       follow_redirects=False).status_code == 409


def test_item_columns_per_user(client):
    oid = _offer(client)
    page = client.get(f"/oferty/{oid}").text
    assert "di-hide-net" in page and "di-hide-gross" not in page
    r = client.post("/ustawienia/kolumny-pozycji", json={"cols": ["net", "gross", "zle"]})
    assert r.json() == {"ok": True, "cols": ["net", "gross"]}
    page = client.get(f"/oferty/{oid}").text
    assert "di-hide-net" not in page and "di-hide-unit" in page and "di-hide-rate" in page
    # formularz Edytuj ma te same kolumny
    assert "di-hide-unit" in client.get(f"/oferty/{oid}/edytuj").text
