"""Opis WZ/PZ (wlasciciel 2026-12-02): kolumna "Opis" na liscie Magazyn i w zakladce WZ/PZ karty kontrahenta,
edycja z listy jak tytul oferty (takze po wystawieniu), pole w formularzu, wyszukiwanie, bez zmian na PDF.
Uzupelnienie opisow dokumentow z Firmao w migracji 0130 (pierwsza linia uwag = nazwa WZ z Firmao)."""
import importlib.util
from pathlib import Path

from app.models import Contractor


def _wz(client, **extra):
    data = {"issue_date": "2027-01-20", "recipient_name": "Firma Opis", "recipient_address": "", "contractor_id": "",
            "item_name": ["Towar"], "item_qty": ["1"], "item_unit": ["szt."], "item_product": [""], "notes": "Uwaga na PDF",
            "action": "issue"}
    data.update(extra)
    r = client.post("/wz/nowa", data=data, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].rsplit("/", 1)[1])


def test_form_saves_title_list_column_and_search(client):
    form = client.get("/wz/nowa").text
    assert 'name="title" value=""' in form and ">None<" not in form and 'value="None"' not in form
    wid = _wz(client, title="2027.01.20 Szafy RACK")
    lst = client.get("/wz").text
    assert ">Opis<" in lst and 'value="2027.01.20 Szafy RACK"' in lst
    assert "2027.01.20 Szafy RACK" in client.get(f"/wz/{wid}").text
    # wyszukiwarka listy szuka tez w opisie (fragment, bez polskich znakow i wielkosci liter)
    assert f'href="/wz/{wid}"' in client.get("/wz?q=szafy rack").text
    assert f'href="/wz/{wid}"' not in client.get("/wz?q=nieistniejacy-opis-xyz").text
    # PDF WZ bez zmian: opis jest tylko dla nas
    assert "title" not in (Path(__file__).parents[1] / "app/templates/wz_pdf.html").read_text()


def test_edit_title_from_list_after_issue_and_company_scope(client):
    wid = _wz(client)
    r = client.post(f"/wz/{wid}/opis", data={"title": "  Kamery hala  ", "back": "/wz"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/wz"
    assert 'value="Kamery hala"' in client.get("/wz").text
    # obcy adres powrotu odrzucony
    r = client.post(f"/wz/{wid}/opis", data={"title": "Kamery hala", "back": "//zly.pl"}, follow_redirects=False)
    assert r.headers["location"] == "/wz"
    # inna firma nie widzi i nie zmienia
    client.post("/firma/2")
    assert client.post(f"/wz/{wid}/opis", data={"title": "X"}).status_code == 404
    client.post("/firma/1")
    assert 'value="Kamery hala"' in client.get("/wz").text


def test_contractor_card_tab_shows_title(client):
    from app.db import SessionLocal
    with SessionLocal() as db:
        c = Contractor(company_id=1, name="Karta Opis Sp. z o.o.", notes="")
        db.add(c)
        db.commit()
        cid = c.id
    wid = _wz(client, contractor_id=str(cid), recipient_name="Karta Opis Sp. z o.o.", title="Montaż bramy")
    page = client.get(f"/kontrahenci/{cid}").text
    assert 'value="Montaż bramy"' in page and f'action="/wz/{wid}/opis"' in page
    r = client.post(f"/wz/{wid}/opis", data={"title": "Montaż bramy 2", "back": f"/kontrahenci/{cid}#wz"},
                    follow_redirects=False)
    assert r.headers["location"] == f"/kontrahenci/{cid}#wz"


def test_migration_first_line():
    path = Path(__file__).parents[1] / "migrations/versions/0130_opis_wz.py"
    spec = importlib.util.spec_from_file_location("m0130", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.first_line("2026.10.26 Szafy RACK") == "2026.10.26 Szafy RACK"
    assert m.first_line("\n  Nazwa  \nopis dalej") == "Nazwa"
    assert m.first_line("") == "" and m.first_line(None) == ""
    assert len(m.first_line("x" * 500)) == 300
