"""Motywy kolorystyczne: wybor kazdego uzytkownika osobno, PDF bez motywu."""
from fastapi.testclient import TestClient


def test_default_theme_follows_system(client):
    page = client.get("/").text
    assert "data-theme=" not in page.split("<head>")[0]


def test_pick_theme_applies_everywhere(client):
    assert 'name="theme" value="granat"' in client.get("/konto").text
    r = client.post("/konto/motyw", data={"theme": "granat"}, follow_redirects=False)
    assert r.status_code in (302, 303)
    for url in ("/", "/faktury", "/kontrahenci", "/konto"):
        assert '<html lang="pl" data-theme="granat">' in client.get(url).text
    # nieznany motyw nie psuje ustawienia
    client.post("/konto/motyw", data={"theme": "zly"})
    assert 'data-theme="granat"' in client.get("/").text
    client.post("/konto/motyw", data={"theme": "auto"})
    assert "data-theme=" not in client.get("/").text.split("<head>")[0]


def test_theme_is_per_user_and_survives_login(client):
    from app import password as pw
    from app.db import SessionLocal
    from app.models import User

    client.post("/konto/motyw", data={"theme": "ciemny"})
    with SessionLocal() as db:
        owner = db.query(User).filter(User.login == "admin").one()
        db.add(User(organisation_id=owner.organisation_id, login="ania", role="handlowiec",
                    password_hash=pw.hash_password("haslo-ani-12345")))
        db.commit()
    from app.main import app

    other = TestClient(app)
    other.post("/login", data={"login": "ania", "password": "haslo-ani-12345"})
    assert "data-theme=" not in other.get("/konto").text.split("<head>")[0]
    # nowa sesja tego samego uzytkownika: motyw wczytany z bazy
    client.post("/logout")
    client.cookies.clear()
    client.post("/login", data={"login": "admin", "password": "test-haslo"})
    assert 'data-theme="ciemny"' in client.get("/").text


def test_invoice_pdf_html_has_no_theme(client):
    from app.main import templates

    src = templates.env.loader.get_source(templates.env, "invoice_pdf.html")[0]
    assert "data-theme" not in src and "app.css" not in src
