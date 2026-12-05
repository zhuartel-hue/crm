"""Pozycje dokumentu na telefonie (390 px, dotyk), panel testowy 3.12.2026:
1) dlugi kod produktu zwezal pole nazwy prawie do zera (WZ 2026/12/002: HIKVISION..., „MARGOT MA-:”),
2) podpowiedz „Brak takiego produktu” zaslaniala cene i brutto, a tapniecie w cene trafialo w podpowiedz
   i wpisany tekst ceny dopisywal sie do nazwy. Lista ma sie zamykac przy przejsciu do innego pola.
Prawdziwa przegladarka: co widac i gdzie jest kursor zaraz po tapnieciu."""
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest


def test_phone_items_long_code_and_product_hint_do_not_block_fields(tmp_path):
    import httpx

    from tests.test_list_width import _node_playwright

    if not _node_playwright():
        pytest.skip("brak node + playwright")
    root = Path(__file__).parent.parent
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path / 'p.db'}", ADMIN_PASSWORD="test-haslo")
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)], cwd=root, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                httpx.get(base + "/login", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.2)
        c = httpx.Client(base_url=base)
        c.post("/login", data={"login": "admin", "password": "test-haslo"})
        pids = []
        for code, name in [("HIKVISION DS-2CD2143G2-IUF-2.8MM-AcuSense-ColorVu", "Kamera IP 4MP"),
                           ("MARGOT MA-:", "Antena Margot 4420 2,4Mhz 5Mhz"), ("KAB-1", "Kabel UTP")]:
            r = c.post("/produkty/nowy", data={"code": code, "name": name, "unit": "szt.", "vat_rate": "23",
                                               "price_net": "100,00", "price_gross": "", "price_mode": "net", "ean": "",
                                               "description": "", "active": "1", "stock": "10"})
            assert r.status_code == 303, r.text
            pids.append(r.headers["location"].rsplit("/", 1)[1])
        r = c.post("/wz/nowa", data={"kind": "wz", "issue_date": "2026-12-03", "contractor_id": "", "recipient_name": "Odbiorca",
                                     "recipient_address": "ul. A 1\n89-600 Chojnice",
                                     "item_name": ["Kamera IP 4MP", "Antena Margot 4420 2,4Mhz 5Mhz"], "item_qty": ["1", "2"],
                                     "item_unit": ["szt.", "szt."], "item_product": pids[:2], "item_price": ["100", "50"],
                                     "item_rate": ["23", "23"], "notes": "", "action": "issue"})
        assert r.status_code in (200, 303)
        r = c.post("/wz/1/faktura")
        assert r.status_code in (200, 303)
        res = subprocess.run(["node", str(root / "tests" / "js" / "doc_items_phone.js"), base, "test-haslo",
                              "/wz/1/edytuj,/faktury/1/edytuj,/wz/nowa", str(tmp_path)],
                             cwd=root / "tests" / "js", capture_output=True, text=True, timeout=180)
        assert res.returncode == 0, res.stderr
        out = json.loads(res.stdout)
    finally:
        srv.terminate()
        srv.wait(10)
    assert not out["errors"], out["errors"]
    for pg in out["pages"]:
        assert pg["scrollW"] <= 390, pg
        for row in pg["rows"]:
            assert row["nameW"] >= 110, (pg["path"], row)  # nazwa zawsze czytelna, kod skraca sie z „…”
            assert row["codeW"] <= row["rowW"] * 0.4, (pg["path"], row)
        assert not pg["listAfterUnknown"], pg  # nieznany produkt: nic nie zaslania ceny
        assert not pg.get("priceTapBlocked"), pg  # tapniecie trafia w pole ceny
        a = pg["afterPriceTap"]
        assert a["focus"] == "net" and a["price"] == "50" and a["name"] == "Xqz nieznany towar", pg
        assert pg["listKnown"] and not pg["listAfterTapOutside"], pg  # lista zamyka sie po tapnieciu obok
    wz = out["pages"][0]["rows"]
    assert wz[0]["code"].startswith("HIKVISION") and wz[1]["code"] == "MARGOT MA-:"
