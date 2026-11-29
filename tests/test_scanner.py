"""Modul czytnika kodow kreskowych: EAN na produktach, wyszukiwanie po kodzie, skrypt na formularzach."""
import sqlalchemy as sa

from tests.test_products import _new


def _enable(on=True):
    from app import features
    from app.db import SessionLocal
    from app.models import Organisation

    with SessionLocal() as db:
        for org in db.scalars(sa.select(Organisation)).all():
            features.set_enabled(db, org, "czytnik_kodow", on)
        db.commit()


def _pid(r):
    return int(r.headers["location"].rsplit("/", 1)[1])


def test_scanner_script_only_when_module_on(client):
    for path in ("/faktury/nowa", "/wz/nowa"):
        assert "scanner.js" not in client.get(path).text
    _enable()
    for path in ("/faktury/nowa", "/wz/nowa", "/produkty/nowy"):
        assert "scanner.js" in client.get(path).text
    assert client.get("/static/scanner.js").status_code == 200


def test_ean_in_picker_and_unique_per_company(client):
    pid = _pid(_new(client, ean="5901234123457"))
    form = client.get("/faktury/nowa").text
    assert '"ean": "5901234123457"' in form and '"code": "C17-6000"' in form
    # ten sam EAN drugi raz w tej samej firmie: blad
    r = _new(client, code="X-2", name="Inny", ean="5901234123457")
    assert "ma już produkt" in r.text
    # inna firma moze miec ten sam kod (osobne katalogi)
    client.post("/firma/2")
    assert _new(client, code="X-2", name="Inny", ean="5901234123457").status_code == 303
    client.post("/firma/1")
    # zapis tego samego produktu z jego EAN dalej dziala
    r = client.post(f"/produkty/{pid}", data={"code": "C17-6000", "name": "Wtyk", "vat_rate": "23", "price_net": "1",
                                              "price_mode": "net", "ean": "5901234123457", "active": "1"},
                    follow_redirects=False)
    assert r.status_code == 303


def test_search_by_scanned_ean_opens_product_and_assign_flow(client):
    pid = _pid(_new(client, ean="5901234123457"))
    other = _pid(_new(client, code="C6-2", name="Kabel", ean=""))
    r = client.get("/produkty?q=5901234123457", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/produkty/{pid}"
    # nieznany kod: lista z przyciskiem Przypisz kod przy produktach bez EAN
    page = client.get("/produkty?przypisz=4006381333931").text
    assert "4006381333931" in page and f"/produkty/{other}?ean=4006381333931" in page
    assert f"/produkty/{pid}?ean=" not in page
    edit = client.get(f"/produkty/{other}?ean=4006381333931").text
    assert 'value="4006381333931"' in edit and "Kliknij Zapisz" in edit
    assert 'value="4006381333931"' in client.get("/produkty/nowy?ean=4006381333931").text


def test_api_product_by_code_scoped_to_company(client):
    from app.models import Product  # noqa: F401
    from app import products as prod
    from app.db import SessionLocal

    _new(client, ean="5901234123457")
    with SessionLocal() as db:
        assert prod.find_by_code(db, 1, " 5901234123457 ").name == "Wtyk RJ45 kat. 6"
        assert prod.find_by_code(db, 1, "c17-6000").ean == "5901234123457"
        assert prod.find_by_code(db, 2, "5901234123457") is None
        assert prod.find_by_code(db, 1, "") is None

    r = client.post("/dostep/klucz", data={"name": "skaner", "scope": ["read"]}, follow_redirects=False)
    assert r.status_code == 303
    key = client.get("/dostep").text.split("<code style=\"word-break:break-all\">")[1].split("</code>")[0]
    h = {"Authorization": f"Bearer {key}"}
    j = client.get("/api/v1/products/by-code/5901234123457?company=Margot", headers=h).json()
    assert j["product"]["code"] == "C17-6000"
    assert client.get("/api/v1/products/by-code/000?company=Margot", headers=h).status_code == 404
    assert client.get("/api/v1/products/by-code/5901234123457?company=ARI", headers=h).status_code == 404


def test_features_cli(client, capsys):
    from app import features

    assert features._cli(["wlacz", "czytnik_kodow", "wszystkie"]) == 0
    assert "włączony" in capsys.readouterr().out
    assert "scanner.js" in client.get("/wz/nowa").text
    assert features._cli(["wlacz", "nie_ma", "wszystkie"]) == 2


def test_product_suggestions_script_on_item_forms(client):
    for path in ("/faktury/nowa", "/wz/nowa", "/zamowienia/nowe", "/oferty/nowa", "/umowy/nowa"):
        assert "productpicker.js" in client.get(path).text
    assert client.get("/static/productpicker.js").status_code == 200
