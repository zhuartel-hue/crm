"""Domyslna skrzynka (wlasciciel 3.12.2026: "gdzie konto email domyslne nalezy ustawic"): wybor w Poczta -> Ustawienia,
znak "★ domyślna" w polu Od, karta kontrahenta "Napisz e-mail" startuje z domyslnej skrzynki."""
import re

from test_contacts import _contractor
from test_mail import _account, fake_mail  # noqa: F401
from test_mail_order_templates import _second


def _selected(html: str, name: str = "account_id") -> str:
    sel = html.split(f'name="{name}"', 1)[1].split("</select>", 1)[0]
    m = re.search(r'<option value="(\d+)" selected>([^<]*)', sel)
    return m.group(1) + "|" + m.group(2) if m else ""


def test_default_mailbox_settings_compose_and_contractor_card(client, fake_mail):  # noqa: F811
    a1 = _account(client)
    a2 = _second(email="info@ipkam.test", name="IPKAM")
    cid = _contractor(client)
    # Bez wyboru: pierwsza skrzynka; ustawienia pokazuja ja jako domyslna.
    page = client.get("/ustawienia/poczta").text
    assert "Domyślna skrzynka" in page and _selected(page, "konto").startswith(f"{a1}|")
    # Wybor w ustawieniach wraca do ustawien i zapamietuje skrzynke.
    r = client.post("/poczta/skrzynki/domyslna", data={"konto": str(a2), "wroc": "/ustawienia/poczta"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/ustawienia/poczta"
    page = client.get("/ustawienia/poczta").text
    assert _selected(page, "konto") == f"{a2}|info@ipkam.test  ★ domyślna"
    assert page.count("★ domyślna") == 2  # w polu wyboru i znaczek w tabeli przy info@ipkam.test
    # Nowa wiadomosc: Od = domyslna, oznaczona gwiazdka.
    sel = _selected(client.get("/poczta/nowa").text)
    assert sel.startswith(f"{a2}|") and sel.endswith("★ domyślna")
    # Karta kontrahenta, "Napisz e-mail": Od = domyslna.
    assert _selected(client.get(f"/kontrahenci/{cid}").text) == f"{a2}|info@ipkam.test ★"
    # Zmiana z powrotem.
    client.post("/poczta/skrzynki/domyslna", data={"konto": str(a1), "wroc": "/ustawienia/poczta"})
    assert _selected(client.get(f"/kontrahenci/{cid}").text).startswith(f"{a1}|")
    # Obcy adres powrotu jest ignorowany.
    r = client.post("/poczta/skrzynki/domyslna", data={"konto": str(a1), "wroc": "//zly.test"}, follow_redirects=False)
    assert r.headers["location"] == "/poczta"
