"""Kolumna "Zaplacone" w prawdziwej przegladarce (lista Magazyn, karta kontrahenta, ciemny motyw, iPhone): ekran zaraz
po kliknieciu ptaszka (wiersz zostaje na miejscu, pasek z Cofnij), Cofnij, stan po odswiezeniu, ptaszek automatyczny
przy WZ z wystawiona faktura; regresja: Opis z listy i zaznaczanie WZ do faktury."""
import json
import os
import re
import subprocess

import pytest

from test_list_width import ROOT, _node_playwright, live_app  # noqa: F401


def _wz(c, cid, name):
    r = c.post("/wz/nowa", data={"issue_date": "2026-12-03", "recipient_name": name, "recipient_address": "",
                                 "contractor_id": str(cid), "item_name": ["Montaż"], "item_qty": ["1"], "item_unit": ["szt."],
                                 "item_product": [""], "item_price": ["100,00"], "item_rate": ["23"], "notes": "",
                                 "title": "Alarm", "action": "issue"})
    assert r.status_code == 303, r.text
    return int(r.headers["location"].rsplit("/", 1)[1])


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_paid_tick_in_browser(live_app):  # noqa: F811
    base, c = live_app
    r = c.post("/kontrahenci/nowy", data={"name": "Ochrona Obiektów Sp. z o.o.", "is_company": "1"})
    assert r.status_code == 303
    cid = int(re.search(r'href="/kontrahenci/(\d+)"[^>]*>Ochrona Obiekt', c.get("/kontrahenci").text).group(1))
    w_inv = _wz(c, cid, "Ochrona Obiektów Sp. z o.o.")
    w_free = _wz(c, cid, "Ochrona Obiektów Sp. z o.o.")
    r = c.post("/wz/faktura", data={"ids": [str(w_inv)]})
    inv = int(r.headers["location"].split("/")[2])
    assert c.post(f"/faktury/{inv}/wystaw").status_code in (200, 303)
    shots = os.environ.get("WZP_SHOTS", "")
    res = subprocess.run(["node", str(ROOT / "tests" / "js" / "wz_paid.js"), base, "test-haslo", str(cid), str(w_free),
                          str(w_inv), shots], cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=240)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    for name, r in out.items():
        assert not r["errors"], (name, r["errors"])
        bf, af, un, rl = r["before"], r["after"], r["undo"], r["reload"]
        assert bf["head"][-1] == "Zapłacone" and bf["lastCell"] and bf["visible"] and bf["hit"], (name, bf)
        assert bf["page"] <= bf["vw"], (name, bf)                     # bez przewijania w bok
        assert r["inv"]["checked"] is True and "Automatycznie" in r["inv"]["title"], (name, r["inv"])
        assert bf["checked"] is False
        # zaraz po kliknieciu: ptaszek jest, wiersz na tym samym miejscu, pasek z numerem i Cofnij, bez przeladowania
        assert af["checked"] is True and af["rowIndex"] == bf["rowIndex"] and af["top"] == bf["top"], (name, bf, af)
        assert af["toast"] and "zaznaczono „Zapłacone”" in af["toast"] and af["toast"].endswith("Cofnij"), (name, af)
        assert af["title"] == "Zaznaczone ręcznie", (name, af)
        assert un["checked"] is False and un["toast"] is None and un["rowIndex"] == bf["rowIndex"], (name, un)
        assert rl["checked"] is True, (name, rl)                         # zapisane w bazie
    k = out["komputer"]
    assert k["opis"] == "Opis po zmianie" and k["invBox"], k
