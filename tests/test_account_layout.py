"""Konto: uklad strony (owner 5.12, "ustawienia trzeba troche ladniej ulozyc").

Pilnuje, zeby:
- w kazdej grupie (motyw, wielkosc liter) byl dokladnie jeden wybrany kafelek, a najechanie myszą na inny
  nie dawalo niebieskiej ramki (stary blad: wygladalo jak dwa wybrane naraz),
- kafelki staly w jednym rzedzie i mialy rowna wysokosc, karty tworzyly rowna siatke,
- zmiana ukladu nie zmienila dzialania: motyw, wielkosc liter, zapasowy e-mail i zmiana hasla dalej zapisuja,
- na iPhonie przy najwiekszych literach nic nie wychodzi poza ekran.
"""
import json
import subprocess
from pathlib import Path

import pytest

from test_font_size import _node_playwright
from test_list_width import live_app  # noqa: F401 (wspolny serwer testowy)

ROOT = Path(__file__).parent.parent


def test_account_cards_have_no_inline_widths(client):
    html = client.get("/konto").text
    assert html.count('class="theme-opt fs-opt') == 3 and html.count(" on\"") >= 2
    for card in ('id="motyw"', 'id="litery"', 'id="haslo"', 'id="2fa"', 'id="odzyskiwanie"'):
        assert card in html, card
    assert "max-width:640px" not in html and "max-width:420px" not in html


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_account_layout_in_browser(live_app):
    base, _ = live_app
    out = subprocess.run(["node", str(ROOT / "tests" / "js" / "account_layout.js"), base], cwd=ROOT / "tests" / "js",
                         capture_output=True, text=True, timeout=240)
    assert out.returncode == 0, out.stderr
    r = json.loads(out.stdout)
    assert r["on_theme"] == 1 and r["on_font"] == 1, r
    assert len(r["theme_tops"]) == 1 and len(r["theme_heights"]) == 1, r
    assert len(r["font_tops"]) == 1 and len(r["font_heights"]) == 1, r
    assert not r["hover_is_accent"] and not r["hover_has_check"] and r["on_has_check"], r
    assert all(r["desk"].values()), r["desk"]
    assert r["theme_after"] == ["ciemny", ["ciemny"]], r
    assert r["font_after"] == ["wieksza", ["wieksza"]], r
    assert r["recovery_after"] == "zapas@przyklad.pl", r
    assert r["pass_flash"] and r["new_pass_login"], r
    assert r["wyloguj"] == 1, r
    assert not r["phone_overflow"] and r["phone_theme_cols"] == 1, r


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_settings_layout_in_browser(live_app):
    """Ustawienia: Wyloguj w naglowku (raz), wzory faktury jako kafelki w jednym rzedzie, przyciski "Dodaj"
    w linii z polami; zapis wzoru, marki i konta dalej dziala; telefon bez przewijania w bok."""
    base, _ = live_app
    out = subprocess.run(["node", str(ROOT / "tests" / "js" / "settings_layout.js"), base], cwd=ROOT / "tests" / "js",
                         capture_output=True, text=True, timeout=240)
    assert out.returncode == 0, out.stderr
    r = json.loads(out.stdout)
    assert r["wyloguj_head"] == 1 and r["wyloguj_all"] == 1, r
    assert r["tpl_checked"] == 1 and r["tpl_one_row"] and r["tpl_check_moves"], r
    assert r["brand_btn_next"] and r["acc_btn_bottom"], r
    assert r["tpl_saved"] and r["flash_wyglad"] and r["brand_saved"] and r["acc_saved"], r
    assert not r["phone_overflow"], r
