"""Nowa gora strony Start: liczba dnia z wykresem, alert i kolejka "Czeka na Ciebie"."""
import datetime as dt
from decimal import Decimal

from test_app import _new_invoice


def _page(client, url="/"):
    return client.get(url).text.replace("\xa0", " ").replace("\u202f", " ")


def _seed(company_id=1):
    from app.db import SessionLocal
    from app.models import Order, PurchaseInvoice

    with SessionLocal() as db:
        p = PurchaseInvoice(company_id=company_id, ksef_number="X-1", invoice_number="FK/1/2026", seller_name="Hurtownia Kabli",
                            seller_nip="1234563218", gross=Decimal("246.00"), issue_date=dt.date.today() - dt.timedelta(days=2))
        o = Order(company_id=company_id, issue_date=dt.date.today(), recipient_name="Sklep Pod Lipą",
                  total_gross=Decimal("500.00"))
        db.add_all([p, o])
        db.commit()
        return p.id, o.id


def test_start_hero_queue_and_actions(client):
    today = dt.date.today()
    _new_invoice(client, "vat", issue_date=today.isoformat(), sale_date=today.isoformat(),
                 due_date=(today - dt.timedelta(days=1)).isoformat(), item_price=["1230,00"])
    pid, oid = _seed()
    page = _page(client)
    assert "Sprzedaż dziś" in page and "1 230,00" in page
    assert "Czeka na Ciebie" in page and '<span class="st-count">3</span>' in page
    assert "Hurtownia Kabli" in page and "Sklep Pod Lipą" in page and "Jan Kowalski" in page
    assert "1 faktura po terminie" in page and "Przypomnij klientom" in page
    assert "przypomnienie=1" in page  # przypomnienie otwiera tylko szkic maila
    assert "DZIŚ" in page and 'data-k="invoices"' in page  # wykres + dotychczasowe kafelki zostaja
    for okres in ("7", "30", "zle"):
        assert client.get("/", params={"okres": okres}).status_code == 200
    assert "Sprzedaż 30 dni" in _page(client, "/?okres=30")

    r = client.post(f"/start/koszt/{pid}", data={"action": "accepted"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    r = client.post(f"/start/zamowienie/{oid}", follow_redirects=False)
    assert r.status_code == 303
    from app.db import SessionLocal
    from app.models import Order, PurchaseInvoice
    with SessionLocal() as db:
        p, o = db.get(PurchaseInvoice, pid), db.get(Order, oid)
        assert p.status == "accepted" and p.verified_at is not None and o.status == "confirmed"
    page = _page(client)
    assert "Hurtownia Kabli" not in page and '<span class="st-count">1</span>' in page
    assert client.post(f"/start/koszt/{pid}", data={"action": "cokolwiek"}).status_code == 400


def test_start_reject_cost_and_isolation(client):
    pid, _ = _seed(company_id=2)
    assert "Hurtownia Kabli" not in _page(client)  # firma 1 nie widzi kosztow firmy 2
    assert client.post(f"/start/koszt/{pid}", data={"action": "rejected"}).status_code == 404
    client.post("/firma/2")
    page = _page(client)
    assert "Hurtownia Kabli" in page and "Wszystko w porządku" not in page
    client.post(f"/start/koszt/{pid}", data={"action": "rejected"})
    from app.db import SessionLocal
    from app.models import PurchaseInvoice
    with SessionLocal() as db:
        assert db.get(PurchaseInvoice, pid).status == "rejected"
    page = _page(client)
    assert "Hurtownia Kabli" not in page and "Sklep Pod Lipą" in page  # zostalo tylko zamowienie


def test_empty_start(client):
    page = _page(client)
    assert "Nic nie czeka" in page and "Wszystko w porządku" in page and "0,00" in page


def test_new_sections_are_tiles_you_can_hide(client):
    import json

    from app import dashboard as dash
    from app.db import SessionLocal
    from app.models import AppSetting

    grid = lambda: _page(client).split('id="dash-hidden"')[0]  # noqa: E731
    assert 'data-k="sales_day"' in grid() and 'data-k="waiting"' in grid()
    # schowane w "Dostosuj" zostaja schowane
    client.post("/start/uklad", json={"items": [{"k": "tasks", "w": 2, "h": 3}]})
    page = _page(client)
    assert 'data-k="sales_day"' not in page.split('id="dash-hidden"')[0]
    assert '<option value="sales_day">Sprzedaż dnia z wykresem</option>' in page
    # uklad zapisany przed nowym Startem (zwykla lista) dostaje nowe kafelki na gorze
    with SessionLocal() as db:
        row = db.get(AppSetting, dash._key(1, "admin"))
        row.value = json.dumps([{"k": "tasks", "w": 2, "h": 3}])
        db.commit()
    g = grid()
    assert g.index('data-k="sales_day"') < g.index('data-k="waiting"') < g.index('data-k="tasks"')
