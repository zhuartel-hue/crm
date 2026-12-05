"""Wielkosc liter (Konto -> Wielkosc liter): ustawienie kazdego uzytkownika, domyslnie bez zmian.

Pilnuje, zeby:
- domyslnie strona wygladala dokladnie jak przed ta funkcja (brak atrybutu data-font, --fs = 1),
- kazdy rozmiar liter w app.css i w szablonach ekranow szedl przez var(--fs,1) (inaczej czesc tekstu nie rosnie),
- PDF-y i wydruki nie zalezaly od tego ustawienia,
- przy najwiekszych literach strony nie wychodzily poza ekran (komputer 1280 i iPhone), gdy jest playwright.
"""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from test_list_width import _invoice, live_app  # noqa: F401 (wspolny serwer testowy)

ROOT = Path(__file__).parent.parent
CSS = (ROOT / "app" / "static" / "app.css").read_text(encoding="utf-8")
# szablony, ktore ida do PDF / wydruku (WeasyPrint) albo sa poza programem: maja wlasne, stale rozmiary
NOT_SCALED = re.compile(r"_pdf|report_doc|purchase_preview|statement_too_big|_report_sales|_report_costs|"
                        r"_invoice_statement|login|signup|oauth_consent|base\.html")


def _head(html: str) -> str:
    return html.split("<head>")[0]


def test_default_is_standard(client):
    page = client.get("/").text
    assert "data-font=" not in _head(page)
    assert ":root{--fs:1}" in CSS


def test_pick_size_applies_everywhere(client):
    assert 'name="size" value="najwieksza"' in client.get("/konto").text
    r = client.post("/konto/litery", data={"size": "najwieksza"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/konto#litery"
    for url in ("/", "/faktury", "/oferty", "/kontrahenci", "/poczta", "/ustawienia", "/konto"):
        assert 'data-font="najwieksza"' in _head(client.get(url).text), url
    client.post("/konto/litery", data={"size": "zly"})  # nieznana wartosc: bez zmian
    assert 'data-font="najwieksza"' in _head(client.get("/").text)
    client.post("/konto/litery", data={"size": "standard"})
    assert "data-font=" not in _head(client.get("/").text)


def test_size_is_per_user_and_survives_login(client):
    from app import password as pw
    from app.db import SessionLocal
    from app.models import User

    client.post("/konto/litery", data={"size": "wieksza"})
    with SessionLocal() as db:
        owner = db.query(User).filter(User.login == "admin").one()
        db.add(User(organisation_id=owner.organisation_id, login="ania", role="handlowiec",
                    password_hash=pw.hash_password("haslo-ani-12345")))
        db.commit()
    from app.main import app

    other = TestClient(app)
    other.post("/login", data={"login": "ania", "password": "haslo-ani-12345"})
    assert "data-font=" not in _head(other.get("/konto").text)
    client.post("/logout")
    client.cookies.clear()
    client.post("/login", data={"login": "admin", "password": "test-haslo"})
    assert 'data-font="wieksza"' in _head(client.get("/").text)


def test_every_font_size_in_css_scales():
    css = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    raw = re.findall(r"font-size:\s*\d+(?:\.\d+)?px", css) + re.findall(r"font:\s*(?:\d{3}\s+)?\d+(?:\.\d+)?px", css)
    # jedyne wyjatki: litery osi wykresu na Start (SVG skaluje sie z szerokoscia, wieksze nachodzilyby na siebie)
    allowed = {"font:9px", "font-size:8.5px"}
    assert set(r.replace(" ", "") for r in raw) <= allowed, raw


def test_screen_templates_scale_and_pdf_templates_do_not():
    for p in sorted((ROOT / "app" / "templates").glob("*.html")):
        src = p.read_text(encoding="utf-8")
        if NOT_SCALED.search(p.name):
            if re.search(r"_pdf|report_doc|purchase_preview|_report_|_invoice_statement", p.name):
                assert "var(--fs" not in src, p.name
            continue
        lines = [ln for ln in src.splitlines() if "srcdoc" not in ln]  # podglad maila w ramce = tresc dla klienta
        raw = re.findall(r"font-size:\s*\d+(?:\.\d+)?px", "\n".join(lines))
        assert not raw, (p.name, raw[:3])


def _node_playwright() -> bool:
    import shutil
    import subprocess

    if not shutil.which("node"):
        return False
    return subprocess.run(["node", "-e", "require('playwright')"], cwd=ROOT / "tests" / "js",
                          capture_output=True).returncode == 0


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_largest_size_fits_screen(live_app):
    """Przy najwiekszych literach zadna glowna strona nie przewija sie w bok (komputer 1280 i iPhone)."""
    import json
    import subprocess

    base, c = live_app
    c.post("/kontrahenci/nowy", data={"name": "Przedsiębiorstwo Handlowo-Usługowe KOWALSKI i Wspólnicy Spółka Jawna",
                                      "is_company": "1", "country": "PL"})
    _invoice(c, "2026-11-03", "Przedsiębiorstwo Handlowo-Usługowe KOWALSKI i Wspólnicy Spółka Jawna")
    out = subprocess.run(["node", str(ROOT / "tests" / "js" / "font_size.js"), base], cwd=ROOT / "tests" / "js",
                         capture_output=True, text=True, timeout=240)
    assert out.returncode == 0, out.stderr
    res = json.loads(out.stdout)
    assert res["std"] == "15px" and res["big"] == "19.5px", res
    assert not res["overflow"], res["overflow"]
    # Ustawienia na iPhonie, Standardowa: pole NIP ma normalna szerokosc (wczesniej ok. 18 px)
    assert res["nip_iphone"] > 150, res
