"""Wlasciciel 3.12.2026 ("tez trzeba przeniesc na lewa strone", "Tak, wszedzie tak samo"): przycisk dodawania
na kazdej liscie stoi zaraz za tytulem, po lewej, a nie w prawym gornym rogu."""
import re

import pytest

PAGES = [("/faktury", "/faktury/nowa"), ("/koszty", "/koszty/nowa"), ("/oferty", "/oferty/nowa"),
         ("/zamowienia", "/zamowienia/nowe"), ("/umowy", "/umowy/nowa"), ("/kontrahenci", "/kontrahenci/nowy"),
         ("/kontakty", "/kontakty/nowy"), ("/produkty", "/produkty/nowy"), ("/wz", "/wz/nowa"),
         ("/szablony", "/szablony/nowy"), ("/sprzet", "/sprzet/nowy"), ("/zadania", "/zadania/nowe"),
         ("/kalendarz", "/zadania/nowe")]


@pytest.mark.parametrize("url,new", PAGES)
def test_new_button_right_after_title(client, url, new):
    r = client.get(url)
    assert r.status_code == 200, url
    page = r.text
    h1 = page.index("</h1>", page.index("<main") if "<main" in page else 0)
    after = page[h1:]
    m = re.search(r'<a class="btn[^"]*" href="%s[^"]*"' % re.escape(new), after)
    assert m, (url, after[:400])
    between = after[:m.start()]
    assert "spacer" not in between and "<input" not in between and "<select" not in between, (url, between)
