"""Nazwa produktu z bazy prowadzi do karty produktu (jak nazwa kontrahenta do karty kontrahenta).

Podglad faktury, wystawiona WZ: nazwa jest linkiem (klasa klink). Pozycje do edycji (oferta, zamowienie,
szkic WZ, formularze): przy nazwie maly link do karty w nowej karcie przegladarki, zeby nie stracic zmian.
Pozycja wpisana recznie (bez produktu z bazy) zostaje zwyklym tekstem. Na PDF nic sie nie zmienia."""
import re

from test_offers import _offer
from test_orders import _order
from test_products import _new


def _pid(client, **data):
    r = _new(client, **data)
    assert r.status_code == 303, r.text
    return int(re.search(r"/produkty/(\d+)", r.headers["location"]).group(1))


def test_offer_and_order_items_link_product_card(client):
    pid = _pid(client)
    oid = _offer(client, item_product=[str(pid), ""], item_name=["Wtyk RJ45 kat. 6", "Dojazd"])
    page = client.get(f"/oferty/{oid}").text
    links = re.findall(r'<a class="plink" href="/produkty/(\d+)" target="_blank"', page)
    assert links == [str(pid)]  # tylko pozycja z bazy; "Dojazd" wpisany recznie bez linku
    assert "itemrows.js?v=2" in page
    form = client.get(f"/oferty/{oid}/edytuj").text
    assert f'class="plink" href="/produkty/{pid}"' in form
    # PDF oferty bez linkow
    pdf = client.get(f"/oferty/{oid}/pdf")
    assert pdf.status_code == 200 and b"/produkty/" not in pdf.content
    zid = _order(client, item_product=["", str(pid)])
    assert re.findall(r'<a class="plink" href="/produkty/(\d+)"', client.get(f"/zamowienia/{zid}").text) == [str(pid)]


def test_invoice_view_and_form_link_product_card(client):
    pid = _pid(client, code="LNK-1", name="Produkt z linkiem")
    r = client.post("/faktury/nowa", data={
        "kind": "vat", "issue_date": "2026-11-25", "sale_date": "2026-11-25", "payment_method": "transfer",
        "buyer_name": "Firma X", "item_name": ["Produkt z linkiem", "Usługa ręczna"], "item_qty": ["1", "1"],
        "item_unit": ["szt.", "szt."], "item_price": ["10", "5"], "item_rate": ["23", "23"],
        "item_product": [str(pid), ""], "action": "draft"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    inv_id = int(r.headers["location"].split("/")[2])
    view = client.get(f"/faktury/{inv_id}").text
    assert f'<a class="klink" href="/produkty/{pid}" title="Karta produktu">Produkt z linkiem</a>' in view
    assert "<td>Usługa ręczna</td>" in view
    form = client.get(f"/faktury/{inv_id}/edytuj").text
    assert f'class="plink" href="/produkty/{pid}"' in form
    # karta produktu otwiera sie; inna firma nie widzi produktu
    assert client.get(f"/produkty/{pid}").status_code == 200
    client.post("/firma/2")
    assert client.get(f"/produkty/{pid}").status_code == 404
    client.post("/firma/1")


def test_issued_wz_links_product_card(client):
    pid = _pid(client, code="LNK-2", name="Towar z bazy")
    data = {"issue_date": "2027-01-20", "recipient_name": "Firma X", "recipient_address": "", "contractor_id": "",
            "item_name": ["Towar z bazy", "Towar ręczny"], "item_qty": ["1", "1"], "item_unit": ["szt.", "szt."],
            "item_product": [str(pid), ""], "notes": "", "action": "issue"}
    r = client.post("/wz/nowa", data=data, follow_redirects=False)
    assert r.status_code == 303, r.text
    wid = int(r.headers["location"].rsplit("/", 1)[1])
    page = client.get(f"/wz/{wid}").text
    assert f'<a class="klink" href="/produkty/{pid}" title="Karta produktu">Towar z bazy</a>' in page
    assert "<td>Towar ręczny</td>" in page


def test_plink_helper_escapes_and_plain_text():
    from app.main import _plink
    assert str(_plink(None, "<b>x</b>")) == "&lt;b&gt;x&lt;/b&gt;"
    assert str(_plink(7, "A&B")) == '<a class="klink" href="/produkty/7" title="Karta produktu">A&amp;B</a>'
    assert 'target="_blank"' in str(_plink(7, "A", new_tab=True))
