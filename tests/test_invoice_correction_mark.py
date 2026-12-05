"""Znacznik "K" przy numerze faktury, do ktorej jest korekta (wlasciciel 3.12.2026): czerwony przy wystawionej
korekcie, obrys przy samym szkicu; podpowiedz z numerami korekt, klik do korekty. Ten sam komponent na liscie
faktur i w karcie kontrahenta. Numer faktury, PDF i KSeF bez zmian. Korekty innej firmy nie licza sie."""
import datetime as dt
import json
import os
import re
import shutil
import subprocess

import pytest
from sqlalchemy import select

from test_app import _new_invoice
from test_list_width import ROOT, _node_playwright, live_app  # noqa: F401


def _db():
    from app.db import SessionLocal
    return SessionLocal()


def _marks(html):
    """{numer faktury: (klasa znacznika, href, title)} z tabeli faktur."""
    out = {}
    for row in re.findall(r"<tr>\s*<td>(.*?)</td>", html, re.S):
        num = re.search(r'<a href="/faktury/\d+">([^<]+)</a>', row)
        k = re.search(r'<a class="(kor-k[^"]*)" href="([^"]+)" title="([^"]*)"', row)
        if num:
            out[num.group(1)] = (k.group(1), k.group(2), k.group(3)) if k else None
    return out


def test_k_mark_on_list_and_contractor_card(client):
    from app.models import Company, Invoice
    today = dt.date.today().isoformat()
    a = _new_invoice(client, "vat", buyer_name="Kaczor Test", issue_date=today, sale_date=today)
    with _db() as db:
        cid = db.get(Invoice, a).contractor_id
    b = _new_invoice(client, "vat", buyer_name="Kaczor Test", issue_date=today, sale_date=today,
                     contractor_id=str(cid), save_contractor="")
    with _db() as db:
        na, nb = db.get(Invoice, a).number, db.get(Invoice, b).number
        assert cid and db.get(Invoice, b).contractor_id == cid
    assert _marks(client.get("/faktury").text)[na] is None  # bez korekty: bez znacznika

    # szkic korekty: znacznik obrysowany, "niewystawiona"
    assert client.post(f"/faktury/{a}/korekta-zero", follow_redirects=False).status_code == 303
    with _db() as db:
        k1 = db.scalars(select(Invoice).where(Invoice.kind == "correction")).one().id
    m = _marks(client.get("/faktury").text)
    assert m[na][0] == "kor-k szkic" and m[na][1] == f"/faktury/{k1}" and "Szkic korekty (niewystawiona)" in m[na][2]
    assert m[nb] is None

    # wystawiona korekta: czerwony znacznik, numer korekty w podpowiedzi, klik prowadzi do korekty
    client.post(f"/faktury/{k1}/wystaw")
    with _db() as db:
        assert db.get(Invoice, k1).status == "issued"
    with _db() as db:
        n1 = db.get(Invoice, k1).number
    page = client.get("/faktury").text
    m = _marks(page)
    assert m[na] == ("kor-k", f"/faktury/{k1}", f"Korekta: {n1}. Kliknij, aby otworzyć.")
    assert m[n1] is None and m[nb] is None  # sama korekta i inne faktury bez znacznika
    assert f'<a href="/faktury/{a}">{na}</a>' in page  # numer faktury bez zmian
    assert client.get(m[na][1]).status_code == 200

    # druga korekta (szkic) do tej samej faktury: dalej czerwony, w podpowiedzi obie
    assert client.post(f"/faktury/{a}/korekta-zero", follow_redirects=False).status_code == 303
    m = _marks(client.get("/faktury").text)
    assert m[na][0] == "kor-k" and m[na][1] == f"/faktury/{k1}"
    assert n1 in m[na][2] and "Szkic korekty (niewystawiona)" in m[na][2]

    # karta kontrahenta: ta sama tabela, ten sam znacznik
    card = _marks(client.get(f"/kontrahenci/{cid}").text)
    assert card[na][0] == "kor-k" and card[na][1] == f"/faktury/{k1}" and card[nb] is None

    # izolacja firm: korekta innej firmy wskazujaca na fakture b nie daje znacznika
    with _db() as db:
        other = Company(short_name="ObcaK", name="OBCA K", nip="2222222222")
        db.add(other)
        db.flush()
        db.add(Invoice(company_id=other.id, kind="correction", status="issued", number="OBCA/KOR/1", related_id=b,
                       buyer_name="x", issue_date=dt.date.today(), sale_date=dt.date.today(),
                       due_date=dt.date.today()))
        db.commit()
    assert _marks(client.get("/faktury").text)[nb] is None


def test_k_mark_lookup_is_one_query_for_the_whole_list(client):
    """Znacznik dla calej listy jednym zapytaniem (lista ma do kilkuset wierszy)."""
    from sqlalchemy import event

    from app.db import engine
    from app.models import Invoice
    from app.services import corrections_by_invoice
    ids = [_new_invoice(client, "vat") for _ in range(3)]
    with _db() as db:
        invs = [db.get(Invoice, i) for i in ids]
        n = []
        listener = lambda *a, **k: n.append(1)  # noqa: E731
        event.listen(engine, "before_cursor_execute", listener)
        try:
            assert corrections_by_invoice(db, invs[0].company_id, invs) == {}
        finally:
            event.remove(engine, "before_cursor_execute", listener)
        assert len(n) == 1
        assert corrections_by_invoice(db, invs[0].company_id, []) == {}


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_k_mark_in_browser(live_app, tmp_path):
    """Prawdziwa przegladarka: jeden wiersz na fakture, czerwone K obok numeru (jasny, ciemny, iPhone), podpowiedz,
    klik otwiera korekte, sortowanie i uchwyty kolumn bez zmian, karta kontrahenta z tym samym znacznikiem."""
    base, c = live_app
    day = dt.date.today().isoformat()

    def new(buyer, cid=""):
        r = c.post("/faktury/nowa", data={
            "kind": "vat", "issue_date": day, "sale_date": day, "issue_place": "Chojnice", "payment_method": "transfer",
            "due_date": day, "paid": "", "buyer_name": buyer, "buyer_nip": "", "buyer_address": "ul. Długa 1",
            "save_contractor": "" if cid else "1", "contractor_id": str(cid), "car_id": "", "notes": "",
            "item_name": ["Abonament internet"], "item_qty": ["1"], "item_unit": ["szt."], "item_price": ["123,00"],
            "item_rate": ["23"], "item_purchase": [""], "prices_gross": "1", "action": "issue"})
        assert r.status_code == 303, r.text
        return int(r.headers["location"].rsplit("/", 1)[1])

    a = new("Internet Kowalski Jan")
    card = c.get(f"/faktury/{a}").text
    cid = int(re.search(r'href="/kontrahenci/(\d+)"', card).group(1))
    for _ in range(3):
        new("Internet Kowalski Jan", cid)
    new("Hurtownia Północ Sp. z o.o. – oddział Gdańsk, ul. Bardzo Długa Nazwa Ulicy 15")
    r = c.post(f"/faktury/{a}/korekta-zero", follow_redirects=False)
    corr = int(re.search(r"/faktury/(\d+)", r.headers["location"]).group(1))
    assert c.post(f"/faktury/{corr}/wystaw", follow_redirects=False).status_code == 303
    shots = tmp_path / "zrzuty"
    shots.mkdir()
    res = subprocess.run(["node", str(ROOT / "tests" / "js" / "correction_mark.js"), base, "test-haslo", str(a),
                          str(corr), str(cid), str(shots)], cwd=ROOT / "tests" / "js", capture_output=True, text=True,
                         timeout=180)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    assert not out["errors"], out["errors"]
    keep = os.environ.get("ZRZUTY_KOREKTA_K")  # do raportu dla wlasciciela
    if keep:
        for f in shots.iterdir():
            shutil.copy(f, keep)
    for view in ("desktop", "sorted", "dark", "phone", "card"):
        v = out[view]
        # jeden wiersz na fakture: wiersz z K tak wysoki jak inne (do 1 px: ostatni wiersz bez dolnej linii)
        k_h = [h for h, k, _ in v["heights"] if k]
        other = [h for h, k, n in v["heights"] if not k and n.startswith("FV/")]
        assert k_h and other and abs(k_h[0] - max(other)) <= 1 and max(other) - min(other) <= 1, (view, v["heights"])
        assert v["marks"] == 1 and v["k"] and v["k"]["text"] == "K" and v["k"]["visible"] and v["k"]["sameLine"], (view, v)
        assert v["k"]["href"] == f"/faktury/{corr}" and v["k"]["title"].startswith("Korekta: "), (view, v["k"])
        if view != "phone":  # komputer: tabela na szerokosc karty, K nie poszerza tabeli
            assert abs(v["width"] - v["widthNoK"]) <= 1 and not v["overflow"], (view, v["width"], v["widthNoK"])
        else:  # telefon: tabela przewija sie w poziomie jak dotad; K dokłada najwyzej swoja szerokosc
            assert v["width"] - v["widthNoK"] <= 20, (v["width"], v["widthNoK"])
    assert out["desktop"]["k"]["bg"] == "rgb(185, 28, 28)" and out["desktop"]["k"]["color"] == "rgb(255, 255, 255)"
    assert out["dark"]["k"]["bg"] == "rgb(248, 113, 113)" and out["dark"]["k"]["color"] == "rgb(18, 24, 38)"
    assert out["desktop"]["grips"] > 0 and out["sorted"]["grips"] == out["desktop"]["grips"]
    so = out["sorted"]["order"]  # po kliknieciu "Numer" lista ulozona wg numeru, K przy tej samej fakturze
    assert sorted(so) == sorted(out["desktop"]["order"]), so  # domyslna kolejnosc z jednego dnia jest juz wg numeru (kdh871), wiec moze byc taka sama
    assert out["afterClick"]["url"] == f"/faktury/{corr}" and "korygując" in out["afterClick"]["body"].lower()
