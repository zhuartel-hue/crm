"""Panel Sygnavo (/operator): plany i moduly per organizacja, widoczne tylko dla wlasciciela Sygnavo."""
import sqlalchemy as sa
from fastapi.testclient import TestClient

from tests.test_users import _login, _second_org


def _orgs(db):
    from app.models import Organisation

    return db.query(Organisation).order_by(Organisation.id).all()


def test_plan_modules():
    from app import features
    from app.models import Organisation

    start, firma, handel, wew = (Organisation(name=p, plan=p, features="") for p in ("start", "firma", "handel", "wewnetrzny"))
    assert not features.enabled(start, "oferty") and not features.enabled(start, "naleznosci")
    assert features.enabled(firma, "oferty") and features.enabled(firma, "naleznosci")
    assert not features.enabled(firma, "integracje") and features.enabled(handel, "integracje")
    faktury = Organisation(name="f", plan="faktury", features="")
    assert not features.enabled(faktury, "umowy") and features.enabled(firma, "umowy")  # cykliczne od Firmy
    assert all(features.enabled(wew, k) for k in features.MODULES)
    assert not features.enabled(handel, "auta")  # dodatek: tylko recznie
    assert "/oferty" in features.blocked_paths(start) and features.blocked_paths(wew) == ()


def test_manual_switch_and_reset():
    from app import features
    from app.models import Organisation

    org = Organisation(name="x", plan="firma", features="czytnik_kodow")
    features.set_enabled(None, org, "auta", True)
    features.set_enabled(None, org, "oferty", False)
    assert features.enabled(org, "auta") and not features.enabled(org, "oferty")
    assert features.enabled(org, "czytnik_kodow")  # funkcje probne zostaja
    assert features.source(org, "oferty") == "recznie"
    features.set_enabled(None, org, "oferty", None)
    assert features.enabled(org, "oferty") and features.source(org, "oferty") == "plan"


def test_operator_panel_lists_all_orgs_and_switches(client):
    from app.db import SessionLocal

    with SessionLocal() as db:
        _second_org(db)
        ours, other = _orgs(db)
        oid = other.id
    page = client.get("/operator")
    assert page.status_code == 200 and "Obca Sp. z o.o." in page.text and "Panel Sygnavo" in page.text
    assert client.post(f"/operator/{oid}/plan", data={"plan": "start", "status": "active"}).status_code == 200
    assert client.post(f"/operator/{oid}/modul", data={"key": "oferty", "state": "on"}).status_code == 200
    with SessionLocal() as db:
        other = _orgs(db)[1]
        assert other.plan == "start" and "oferty" in other.features
    assert client.post(f"/operator/{oid}/plan", data={"plan": "zly", "status": "active"}).status_code == 400

    # klient na planie Start: oferty (wlaczone recznie) dzialaja, zamowienia nie i nie ma ich w menu
    c2 = TestClient(client.app)
    assert _login(c2, "obcy", "obce-haslo-123").status_code == 303
    assert c2.get("/oferty").status_code == 200
    assert c2.get("/zamowienia").status_code == 403
    menu = c2.get("/").text
    assert 'href="/zamowienia"' not in menu and 'href="/oferty"' in menu
    # wlasciciel organizacji klienta nie widzi Panelu Sygnavo
    assert "Panel Sygnavo" not in menu
    assert c2.get("/operator").status_code == 404
    assert c2.post(f"/operator/{oid}/modul", data={"key": "zamowienia", "state": "on"}).status_code == 404
    # wpis w dzienniku: u operatora, nie u klienta
    assert "operator (" not in c2.get("/dziennik").text
    assert "operator (" in client.get("/dziennik").text


def test_operator_cannot_block_own_org(client):
    from app.db import SessionLocal

    with SessionLocal() as db:
        oid = _orgs(db)[0].id
    assert client.post(f"/operator/{oid}/plan", data={"plan": "wewnetrzny", "status": "blocked"}).status_code == 400


def test_start_hides_widgets_of_disabled_modules(client):
    from app import features
    from app.db import SessionLocal

    with SessionLocal() as db:
        org = _orgs(db)[0]
        features.set_enabled(db, org, "oferty", False)
        db.commit()
    page = client.get("/").text
    assert "Oferty do przypomnienia" not in page
    assert client.get("/oferty").status_code == 403


def test_plan_editor_changes_plan_contents(client):
    from app import features
    from app.db import SessionLocal

    with SessionLocal() as db:
        _second_org(db)
        oid = _orgs(db)[1].id
    client.post(f"/operator/{oid}/plan", data={"plan": "start", "status": "active"})
    assert "Zapisz plany" in client.get("/operator/plany").text
    # dodaj Oferty do planu Start i zmien cene
    form = {f"name_{p['key']}": p["name"] for p in features.default_plans()}
    form.update({f"price_{p['key']}": p["price"] for p in features.default_plans()})
    form["price_start"] = "5 zł"
    data = dict(form, mod_start=["oferty"], **{f"mod_{p['key']}": p["modules"] for p in features.default_plans()
                                               if p["key"] != "start"})
    assert client.post("/operator/plany", data=data).status_code == 200
    with SessionLocal() as db:
        other = _orgs(db)[1]
        assert features.enabled(other, "oferty") and not features.enabled(other, "zamowienia")
        assert features.plan_names(db)["start"] == ("Start", "5 zł")
    # nowy plan z modulami jak Firma, potem przypisanie i usuwanie
    client.post("/operator/plany/nowy", data={"name": "Komis", "price": "99 zł", "kopiuj": "firma"})
    client.post(f"/operator/{oid}/plan", data={"plan": "komis", "status": "active"})
    with SessionLocal() as db:
        other = _orgs(db)[1]
        assert other.plan == "komis" and features.enabled(other, "magazyn") and not features.enabled(other, "bank")
    assert "używa 1 firm" in client.post("/operator/plany/komis/usun").text
    client.post(f"/operator/{oid}/plan", data={"plan": "start", "status": "active"})
    client.post("/operator/plany/komis/usun")
    with SessionLocal() as db:
        assert "komis" not in features.plan_names(db)
    # klient nie ma dostepu do edytora
    c2 = TestClient(client.app)
    _login(c2, "obcy", "obce-haslo-123")
    assert c2.get("/operator/plany").status_code == 404
    assert c2.post("/operator/plany/nowy", data={"name": "X"}).status_code == 404
