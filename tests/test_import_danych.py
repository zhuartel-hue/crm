"""Import danych w Ustawieniach (5.12.2026): jedno miejsce na importy z innych programow, dawne adresy przekierowuja."""


def test_import_home_lists_firmao_with_back_button(client):
    r = client.get("/ustawienia/import")
    assert r.status_code == 200
    assert 'href="/ustawienia/import/firmao"' in r.text
    assert "dn-back" in r.text and 'href="/ustawienia"' in r.text  # standardowe "← Wróć" do Ustawień


def test_firmao_page_has_back_to_import_and_new_form_address(client):
    r = client.get("/ustawienia/import/firmao")
    assert r.status_code == 200
    assert "dn-back" in r.text and 'href="/ustawienia/import"' in r.text
    assert 'action="/ustawienia/import/firmao"' in r.text


def test_old_addresses_redirect(client):
    r = client.get("/import/firmao", follow_redirects=False)
    assert r.status_code in (301, 302, 303, 307) and r.headers["location"] == "/ustawienia/import/firmao"
    r = client.get("/import", follow_redirects=False)
    assert r.headers["location"] == "/ustawienia/import"


def test_old_form_address_still_imports(client):
    import json
    data = {"date": [{"id": 9901, "name": "Stary Formularz Sp. z o.o."}], "totalSize": 1}
    r = client.post("/import/firmao", files={"customers": ("c.json", json.dumps(data).encode(), "application/json")})
    assert r.status_code == 200 and "Klienci:</b> 1 nowych" in r.text


def test_menu_no_longer_has_firmao_entry_and_settings_links_import(client):
    side = client.get("/ustawienia").text
    assert "Import z Firmao" not in side
    assert 'href="/ustawienia/import"' in side


def test_roles_without_settings_cannot_open_import():
    from app.users import can_open
    for role in ("ksiegowosc", "handlowiec"):
        assert not can_open(role, "/ustawienia/import")
        assert not can_open(role, "/ustawienia/import/firmao")
        assert not can_open(role, "/import/firmao")
    assert can_open("wlasciciel", "/ustawienia/import/firmao")
