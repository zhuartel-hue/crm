"""Kolumna "Zaplacone" na listach WZ (wlasciciel 2026-12-03): ptaszek na koncu wiersza na liscie Magazyn i w zakladce
WZ/PZ karty kontrahenta. Zaznacza sie sam, gdy faktura do WZ jest wystawiona (szkic nie), i mozna go zaznaczyc
albo odznaczyc recznie. Reczny ptaszek to tylko informacja: nie tworzy faktur ani wplat, nie zmienia magazynu,
statusu zaplaty faktury ani mozliwosci "Faktura z zaznaczonych WZ"."""
from sqlalchemy import func, select

from app.models import AuditLog, Contractor, Delivery, Invoice, InvoicePayment, StockMovement


def _wz(client, contractor_id="", name="Firma Ptaszek"):
    data = {"issue_date": "2027-01-20", "recipient_name": name, "recipient_address": "", "contractor_id": contractor_id,
            "item_name": ["Usługa montażu"], "item_qty": ["1"], "item_unit": ["szt."], "item_product": [""],
            "item_price": ["100,00"], "item_rate": ["23"], "notes": "", "action": "issue"}
    r = client.post("/wz/nowa", data=data, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].rsplit("/", 1)[1])


def _box(html, wid):
    """Stan ptaszka w wierszu WZ: True / False / None (brak pola)."""
    i = html.find(f'action="/wz/{wid}/zaplacone"')
    if i < 0:
        return None
    tag = html[html.find('<input type="checkbox" class="wz-paid"', i):]
    return " checked " in tag[:tag.find(">") + 1]


def _counts(db):
    return (db.scalar(select(func.count()).select_from(Invoice)), db.scalar(select(func.count()).select_from(InvoicePayment)),
            db.scalar(select(func.count()).select_from(StockMovement)))


def test_column_at_end_auto_after_issued_invoice(client):
    from app.db import SessionLocal
    wid = _wz(client)
    lst = client.get("/wz").text
    assert ">Zapłacone</th></tr>" in lst  # ostatnia kolumna
    assert _box(lst, wid) is False
    r = client.post("/wz/faktura", data={"ids": [str(wid)]}, follow_redirects=False)
    assert r.status_code == 303
    assert _box(client.get("/wz").text, wid) is False  # szkic faktury nie zaznacza
    with SessionLocal() as db:
        inv = db.get(Invoice, db.get(Delivery, wid).invoice_id)
        inv.status, inv.number = "issued", "FV/PTASZEK/1"
        db.commit()
    lst = client.get("/wz").text
    assert _box(lst, wid) is True and "Automatycznie: wystawiono fakturę FV/PTASZEK/1" in lst
    assert "nie zapłacono" in lst  # kolumna Zapłata (stan faktury) bez zmian


def test_manual_tick_only_information_and_undo(client):
    from app.db import SessionLocal
    wid = _wz(client)
    with SessionLocal() as db:
        before = _counts(db)
    r = client.post(f"/wz/{wid}/zaplacone", data={"set": "tak"}, headers={"Accept": "application/json"})
    assert r.status_code == 200 and r.json()["checked"] is True and r.json()["mark"] == "tak"
    lst = client.get("/wz").text
    assert _box(lst, wid) is True and "Zaznaczone ręcznie" in lst
    # dalej mozna wystawic z niej fakture; nic innego sie nie zmienilo
    assert f'name="ids" value="{wid}"' in lst and "bez faktury" in lst
    with SessionLocal() as db:
        assert _counts(db) == before
        d = db.get(Delivery, wid)
        assert d.invoice_id is None and d.status == "issued"
        assert db.scalar(select(AuditLog).where(AuditLog.action == "wz.paid_mark", AuditLog.entity_id == wid))
    # podwojne klikniecie z tym samym stanem nic nie przelacza
    assert client.post(f"/wz/{wid}/zaplacone", data={"set": "tak"}, headers={"Accept": "application/json"}).json()["checked"]
    # Cofnij = powrot do "automatycznie"
    r = client.post(f"/wz/{wid}/zaplacone", data={"set": "auto"}, headers={"Accept": "application/json"})
    assert r.json() == {"checked": False, "mark": "auto", "hint": "Kliknij, aby zaznaczyć jako zapłacone",
                        "number": r.json()["number"]}
    # bez JS: zwykly POST wraca na te sama strone
    r = client.post(f"/wz/{wid}/zaplacone", data={"set": "tak", "back": "/wz?rodzaj=wz"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/wz?rodzaj=wz"
    r = client.post(f"/wz/{wid}/zaplacone", data={"set": "tak", "back": "//zly.pl"}, follow_redirects=False)
    assert r.headers["location"] == "/wz"


def test_manual_untick_after_invoice_does_not_touch_invoice(client):
    from app.db import SessionLocal
    wid = _wz(client)
    client.post("/wz/faktura", data={"ids": [str(wid)]})
    with SessionLocal() as db:
        inv = db.get(Invoice, db.get(Delivery, wid).invoice_id)
        inv.status, inv.number = "issued", "FV/PTASZEK/2"
        db.commit()
        inv_id, paid = inv.id, inv.paid
    assert client.post(f"/wz/{wid}/zaplacone", data={"set": "nie"}, headers={"Accept": "application/json"}).json()["checked"] is False
    lst = client.get("/wz").text
    assert _box(lst, wid) is False and "Odznaczone ręcznie" in lst
    with SessionLocal() as db:
        inv = db.get(Invoice, inv_id)
        assert inv.status == "issued" and inv.paid == paid and db.get(Delivery, wid).invoice_id == inv_id


def test_contractor_card_same_column_and_back(client):
    from app.db import SessionLocal
    with SessionLocal() as db:
        c = Contractor(company_id=1, name="Karta Ptaszek Sp. z o.o.", notes="")
        db.add(c)
        db.commit()
        cid = c.id
    wid = _wz(client, contractor_id=str(cid), name="Karta Ptaszek Sp. z o.o.")
    page = client.get(f"/kontrahenci/{cid}").text
    assert ">Zapłacone</th></tr>" in page and _box(page, wid) is False and "/static/wzpaid.js" in page
    r = client.post(f"/wz/{wid}/zaplacone", data={"set": "tak", "back": f"/kontrahenci/{cid}#wz"}, follow_redirects=False)
    assert r.headers["location"] == f"/kontrahenci/{cid}#wz"
    assert _box(client.get(f"/kontrahenci/{cid}").text, wid) is True


def test_draft_has_no_box_and_company_scope(client):
    from app.db import SessionLocal
    wid = _wz(client)
    with SessionLocal() as db:
        d = Delivery(company_id=1, kind="wz", status="draft", issue_date=__import__("datetime").date(2027, 1, 2),
                     recipient_name="Szkic")
        db.add(d)
        db.commit()
        draft_id = d.id
    assert _box(client.get("/wz").text, draft_id) is None
    assert client.post(f"/wz/{draft_id}/zaplacone", data={"set": "tak"}).status_code == 409
    client.post("/firma/2")
    assert client.post(f"/wz/{wid}/zaplacone", data={"set": "tak"}).status_code == 404
    client.post("/firma/1")
    with SessionLocal() as db:
        assert db.get(Delivery, wid).paid_mark is None


def test_font_sizes_scaled():
    from pathlib import Path
    css = (Path(__file__).parents[1] / "app/static/app.css").read_text()
    block = css[css.index("/* Kolumna \"Zaplacone\""):]
    assert "calc(17px*var(--fs,1))" in block


def test_same_day_order_follows_number_on_list_and_card(client):
    """Wlasciciel 2026-12-03 11:46: WZ wystawiane po kolei staly na karcie kontrahenta jako 003, 005, 004.
    Teraz w tym samym dniu kolejnosc wg numeru (najnowszy na gorze), tak samo na liscie Magazyn i na karcie,
    nawet gdy szkic WZ zalozono wczesniej, a wystawiono pozniej."""
    from app.db import SessionLocal
    with SessionLocal() as db:
        c = Contractor(company_id=1, name="Kolejność Sp. z o.o.", notes="")
        db.add(c)
        db.commit()
        cid = c.id
    base = {"issue_date": "2027-03-03", "recipient_name": "Kolejność Sp. z o.o.", "recipient_address": "",
            "contractor_id": str(cid), "item_name": ["Usługa"], "item_qty": ["1"], "item_unit": ["szt."],
            "item_product": [""], "item_price": ["10,00"], "item_rate": ["23"], "notes": ""}
    late_draft = int(client.post("/wz/nowa", data={**base, "action": "draft"}, follow_redirects=False)
                     .headers["location"].rsplit("/", 1)[1])
    ids = [int(client.post("/wz/nowa", data={**base, "action": "issue"}, follow_redirects=False)
               .headers["location"].rsplit("/", 1)[1]) for _ in range(2)]
    r = client.post(f"/wz/{late_draft}/wystaw", follow_redirects=False)  # szkic z poczatku dnia wystawiony na koncu
    assert r.status_code == 303, r.text
    with SessionLocal() as db:
        nums = {x.id: x.seq for x in db.scalars(select(Delivery).where(Delivery.contractor_id == cid))}
    expected = sorted(nums, key=lambda i: -nums[i])
    assert expected[0] == late_draft

    def order(html):
        pos = {i: html.find(f'href="/wz/{i}"') for i in nums}
        assert all(v >= 0 for v in pos.values())
        return sorted(nums, key=lambda i: pos[i])

    assert order(client.get(f"/kontrahenci/{cid}").text) == expected
    assert order(client.get("/wz?sort=-data").text) == expected
    assert order(client.get("/wz?sort=data").text) == expected[::-1]
    assert order(client.get("/wz?sort=-numer").text) == expected
