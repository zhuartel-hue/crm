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
    assert 'id="di-form"' in page and f'action="/oferty/{oid}/pozycje"' in page and "data-quick=\"Dojazd\"" in page and "docitems.js" in page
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


def test_item_forms_load_row_scripts(client):
    """Regresja 2026-11-30: formularze Nowa/Edytuj (oferta, zamowienie, WZ) mialy pozycje z _doc_items.html, ale nie
    ladowaly docitems.js, wiec "+ Dodaj pozycje", "+ Dojazd (km)" i "+ Roboczogodziny" nic nie robily.
    Kazdy formularz z pozycjami laduje itemrows.js (pusty wiersz na nastepna pozycje) i swoj skrypt pozycji."""
    oid = _offer(client)
    di_pages = ["/oferty/nowa", f"/oferty/{oid}/edytuj", "/zamowienia/nowe", "/wz/nowa", f"/oferty/{oid}"]
    for url in di_pages:
        page = client.get(url).text
        assert 'class="di' in page, url
        assert "/static/docitems.js" in page and "/static/itemrows.js" in page, url
        assert 'id="add"' not in page, url  # zamiast przycisku zawsze pusty wiersz
    for url, script in (("/faktury/nowa", "/static/invoice.js"), ("/umowy/nowa", "/static/wz.js")):
        page = client.get(url).text
        assert script in page and "/static/itemrows.js" in page and 'id="add"' not in page, url


def test_trailing_blank_row_is_ignored(client):
    """Pusty wiersz na koncu (ilosc 1, jedn. szt., bez nazwy i ceny) nie zapisuje sie i nie blokuje zapisu oferty."""
    from app.db import SessionLocal
    from app.models import Offer

    oid = _offer(client, item_name=["Przegląd", "Dojazd", ""], item_qty=["1", "40", "1"], item_unit=["szt.", "km", "szt."],
                 item_price=["500,00", "2,00", ""], item_rate=["23", "23", "23"], item_product=["", "", ""])
    with SessionLocal() as db:
        assert [it.name for it in db.get(Offer, oid).items] == ["Przegląd", "Dojazd"]
    r = client.post(f"/oferty/{oid}/pozycje", data=_items(["Przegląd", ""], ["2", "1"], ["500,00", ""]))
    assert "Zapisano pozycje" in r.text
    with SessionLocal() as db:
        assert [it.name for it in db.get(Offer, oid).items] == ["Przegląd"]


def test_document_lists_one_line(client):
    """Listy dokumentow: jeden dokument = jeden wiersz, dluga nazwa kontrahenta skrocona z pelna nazwa w dymku."""
    name = "ŻWIROWNIA CHOJNICE SPÓŁKA Z OGRANICZONĄ ODPOWIEDZIALNOŚCIĄ"
    _offer(client, recipient_name=name)
    page = client.get("/oferty").text
    assert '<table class="one-line">' in page and f'<td class="cut" title="{name}">' in page
    for url in ("/zamowienia", "/wz", "/faktury", "/umowy"):
        assert '<table class="one-line' in client.get(url).text, url  # /wz: "one-line wz-rows"


def test_recurring_history_is_table(client):
    """Umowa cykliczna: 'Wystawione z tej umowy' jako tabelka z kolumnami (numer, data, brutto, zaplata, KSeF)."""
    from test_recurring import _form

    from app import services
    from app.db import SessionLocal
    from app.models import Invoice

    r = client.post("/umowy/nowa", data=_form(), follow_redirects=False)
    rid = int(r.headers["location"].rsplit("/", 1)[1])
    with SessionLocal() as db:
        inv = services.create_invoice_draft(db, "t", {"company": "Margot", "buyer": {"name": "Firma X"},
                                                      "items": [{"name": "A", "quantity": 1, "unit_price": "100"}]})
        db.get(Invoice, inv.id).recurring_id = rid
        db.get(Invoice, inv.id).ksef_status = "external"
        db.commit()
    page = client.get(f"/umowy/{rid}").text
    assert 'title="Wystawiona poza Sygnavo (Firmao)">–</span>' in page
    assert '<table class="mini fit"><tr><th>Numer</th><th>Data</th><th class="n">Brutto zł</th><th>Zapłata</th>' in page
    assert ">wystawiona poza Sygnavo</span>" not in page  # dlugi napis KSeF nie rozpycha waskiej kolumny
    assert '<span class="badge warn">szkic</span>' in page


def test_contractor_card_offer_and_order_tables(client):
    """Karta kontrahenta: oferty i zamowienia to te same wiersze co listy glowne (tytul, zmiana statusu),
    wygasla oferta bez napisu 'minela' (kolor daty)."""
    import datetime as dt

    from app.db import SessionLocal
    from app.models import Contractor

    with SessionLocal() as db:
        k = Contractor(company_id=1, name="Hurt Sp. z o.o.")
        db.add(k)
        db.commit()
        kid = k.id
    old = (dt.date.today() - dt.timedelta(days=20)).isoformat()
    oid = _offer(client, contractor_id=str(kid), title="Kamery hala B", issue_date=old, valid_until=old)
    page = client.get(f"/kontrahenci/{kid}").text
    assert 'value="Kamery hala B"' in page and f'action="/oferty/{oid}/status"' in page
    assert f'name="back" value="/kontrahenci/{kid}#oferty"' in page
    assert 'class="date-late" title="Ważność oferty minęła"' in page and ">minęła<" not in page
    assert ">minęła<" not in client.get("/oferty").text
    r = client.post(f"/oferty/{oid}/status", data={"status": "accepted", "back": f"/kontrahenci/{kid}#oferty"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/kontrahenci/{kid}#oferty"
