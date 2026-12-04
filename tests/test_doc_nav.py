"""Pasek nawigacji na ekranach dokumentow (wlasciciel 3.12.2026: „ciężej się poruszać bez przycisków”, wybral wariant 2).

Na podgladzie, nowym dokumencie i edycji (faktury, WZ/PZ, oferty, zamowienia, umowy, koszty): niebieski „← Wróć”,
sciezka, akcje kontrahenta i zakladki jego karty. Bez kontrahenta: „← Wróć do listy”. Nowa wiadomosc i nowy kontrahent:
sam „← Wróć”. Kontrahent innej firmy nigdy w pasku. Formularze maja znacznik niezapisanych zmian i bezpieczny „Zapisz”.
"""
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from test_list_width import ROOT, _node_playwright

TPL = Path(__file__).parent.parent / "app" / "templates"


def _contractor(client, name="Zremb Test", nip="5550001122"):
    r = client.post("/kontrahenci/nowy", data={"name": name, "short_name": "Zremb", "nip": nip, "is_company": "1"},
                    follow_redirects=False)
    assert r.status_code == 303
    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models import Contractor
    with SessionLocal() as db:
        return db.scalar(select(Contractor.id).where(Contractor.name == name))


def _nav(html):
    m = re.search(r'<nav class="docnav[^"]*" id="docnav".*?</nav>', html, re.S)
    assert m, "brak paska nawigacji"
    return m.group(0)


def _wz(client, cid):
    r = client.post("/wz/nowa", data={"kind": "wz", "issue_date": "2027-02-03", "contractor_id": str(cid or ""),
                                      "recipient_name": "Zremb Test", "recipient_address": "ul. Długa 2\n89-600 Chojnice",
                                      "item_name": ["Kabel"], "item_qty": ["2"], "item_unit": ["m"], "item_product": [""],
                                      "item_price": [""], "item_rate": ["23"], "notes": "", "action": "issue"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].rsplit("/", 1)[1])


def test_card_tabs_and_bar_tabs_are_the_same():
    card = (TPL / "contractor_form.html").read_text(encoding="utf-8")
    nav = (TPL / "_doc_nav.html").read_text(encoding="utf-8")
    card_tabs = re.findall(r"\('(\w+)', '([^']+)', [^)]*\)", card.split('id="ktabs"')[1].split("</div>")[0])
    nav_tabs = re.findall(r"\('(\w+)', '([^']+)'\)", nav.split("DOC_NAV_TABS = ")[1].split("%}")[0])
    assert card_tabs and nav_tabs[:-1] == card_tabs and nav_tabs[-1] == ("dane", "Dane")


def test_bar_on_every_document_screen_with_contractor(client):
    cid = _contractor(client)
    wid = _wz(client, cid)
    for url, here, tab in [(f"/wz/{wid}", "WZ/1/02/2027", "WZ/PZ"), (f"/wz/{wid}/edytuj", "Edycja WZ/1/02/2027", "WZ/PZ"),
                           (f"/wz/nowa?kontrahent={cid}", "Nowa WZ", "WZ/PZ"),
                           (f"/faktury/nowa?kontrahent={cid}", "nowa", "Faktury"),
                           (f"/oferty/nowa?kontrahent={cid}", "Nowa oferta", "Oferty"),
                           (f"/zamowienia/nowe?kontrahent={cid}", "Nowe zamówienie", "Zamówienia"),
                           (f"/umowy/nowa?kontrahent={cid}", "Nowa umowa", "Umowy")]:
        page = client.get(url)
        assert page.status_code == 200, url
        nav = _nav(page.text)
        assert 'class="docnav has-c"' in nav, url
        assert f'href="/kontrahenci/{cid}#' in nav and "← Wróć" in nav and here in nav, url
        assert re.search(r'class="btn small on" href="/kontrahenci/%d#\w+">%s<' % (cid, tab), nav), url
        for act in ("+ Faktura", "+ WZ", "+ Oferta", "E-mail", "SMS"):
            assert act in nav, (url, act)
        assert nav.count('class="btn small dn-back"') == 1


def test_bar_without_contractor_is_back_to_list(client):
    for url, lst in [("/wz/nowa", "/wz"), ("/faktury/nowa", "/faktury"), ("/oferty/nowa", "/oferty"),
                     ("/zamowienia/nowe", "/zamowienia"), ("/umowy/nowa", "/umowy"), ("/koszty/nowa", "/koszty")]:
        nav = _nav(client.get(url).text)
        assert "has-c" not in nav and f'href="{lst}"' in nav and "← Wróć do listy" in nav, url
        assert "dn-tabs" not in nav and "+ Faktura" not in nav, url


def test_other_company_contractor_never_in_bar(client):
    cid = _contractor(client, "Tajny Klient Margot", nip="")
    wid = _wz(client, cid)
    client.post("/firma/2")
    page = client.get(f"/wz/nowa?kontrahent={cid}").text
    assert "Tajny Klient" not in _nav(page) and "has-c" not in _nav(page)
    assert wid


def test_cost_bar_finds_contractor_by_nip(client):
    cid = _contractor(client)
    from app.db import SessionLocal
    from app.models import Company, PurchaseInvoice
    from sqlalchemy import select
    with SessionLocal() as db:
        co = db.scalar(select(Company).order_by(Company.id))
        p = PurchaseInvoice(company_id=co.id, ksef_number="RECZNA-1", invoice_number="FK/7/2027", seller_nip="5550001122",
                            seller_name="Zremb Test", status="new")
        db.add(p)
        db.commit()
        pid = p.id
    page = client.get(f"/koszty/{pid}")
    assert page.status_code == 200, page.text
    nav = _nav(page.text)
    assert f'href="/kontrahenci/{cid}#koszty"' in nav and "FK/7/2027" in nav
    assert "← Do weryfikacji" not in page.text  # stary przycisk zastapiony paskiem


def test_mail_compose_and_new_contractor_have_back(client):
    nav = _nav(client.get("/poczta/nowa").text)
    assert 'href="/poczta"' in nav and "← Wróć" in nav and "Nowa wiadomość" in nav
    nav = _nav(client.get("/kontrahenci/nowy").text)
    assert 'href="/kontrahenci"' in nav and "Nowy kontrahent" in nav


def test_forms_mark_safe_save_button_never_issue_or_send():
    for name in ("wz_form", "invoice_form", "offer_form", "order_form", "recurring_form", "purchase_form", "mail_compose",
                 "contractor_form"):
        s = (TPL / f"{name}.html").read_text(encoding="utf-8")
        assert "data-dn-form" in s, name
        for btn in re.findall(r"<button[^>]*data-dn-save[^>]*>", s):
            assert 'value="issue"' not in btn and 'value="send"' not in btn, (name, btn)


def test_docnav_js_loaded_everywhere_and_css_sizes():
    base = (TPL / "base.html").read_text(encoding="utf-8")
    assert "/static/docnav.js" in base
    css = (ROOT / "app" / "static" / "app.css").read_text(encoding="utf-8")
    block = css[css.index("/* Pasek nawigacji dokumentu"):]
    assert not re.search(r"font-size:\d", block)  # tylko calc(Npx*var(--fs,1))


SEED = r'''
import sys
sys.path.insert(0, sys.argv[1])
from sqlalchemy import select
from app.db import SessionLocal
from app.models import Company, Contractor
with SessionLocal() as db:
    co = db.scalar(select(Company).order_by(Company.id))
    o = Contractor(company_id=co.id, name='Hinz Handel Test', short_name='Hinz', nip='')
    c = Contractor(company_id=co.id, name='Zakład Zremb Test S.A.', short_name='Zremb Test', nip='5550001122')
    db.add(o); db.add(c); db.commit()
    print(o.id, c.id)
'''


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_doc_nav_in_browser(tmp_path):
    import httpx
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path / 'n.db'}", ADMIN_PASSWORD="test-haslo")
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)], cwd=ROOT, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                httpx.get(base + "/login", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.2)
        seed = subprocess.run([sys.executable, "-c", SEED, str(ROOT)], cwd=ROOT, env=env, capture_output=True, text=True,
                              timeout=120)
        assert seed.returncode == 0, seed.stderr
        other, cid = seed.stdout.split()[-2:]
        with httpx.Client(base_url=base) as c:
            c.post("/login", data={"login": "admin", "password": "test-haslo"})
            r = c.post("/wz/nowa", data={"kind": "wz", "issue_date": "2027-02-03", "contractor_id": cid,
                                         "recipient_name": "Zakład Zremb Test S.A.", "recipient_address": "Przemysłowa 15\n89-600 Chojnice",
                                         "title": "Start", "item_name": ["Kabel"], "item_qty": ["2"], "item_unit": ["m"],
                                         "item_product": [""], "item_price": [""], "item_rate": ["23"], "notes": "", "action": "issue"})
            assert r.status_code == 303, r.text
            wid = r.headers["location"].rsplit("/", 1)[1]
        res = subprocess.run(["node", str(ROOT / "tests" / "js" / "doc_nav.js"), base, "test-haslo", cid, wid, other],
                             cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=300)
        assert res.returncode == 0, res.stderr
        out = json.loads(res.stdout)
    finally:
        srv.terminate()
        srv.wait(10)
    for name, r in out.items():
        assert not r["errors"], (name, r["errors"])
        assert r["direct"] == f"/kontrahenci/{cid}#wz", (name, r["direct"])
        bar = r["bar"]
        assert bar["on"] == "WZ/PZ" and len(bar["tabs"]) == 17 and bar["acts"] == ["+ Faktura", "+ WZ", "+ Oferta", "E-mail", "SMS"], name
        assert bar["tabsOneRow"] and bar["barAboveH1"] and bar["page"] <= bar["vw"], (name, bar)
        # „← Wróć” (wlasciciel 4.12.2026: „nie wyglada calkiem dobrze”): lekki niebieski, nie pelny jak „+ Faktura”,
        # standardowa wysokosc, odstep od nazwy kontrahenta i w jednej osi ze sciezka.
        bk = bar["back"]
        assert bk["bg"] == bk["weakBg"] and bk["fg"] == bk["accent"] and bk["bg"] != bk["fullBg"], (name, bk)
        assert bk["h"] == (32 if name == "iphone" else 30) and bk["gap"] >= 10 and bk["midDiff"] <= 1, (name, bk)
        assert r["fromCard"] == f"/kontrahenci/{cid}#wz" and r["afterBack"]["url"] == f"/kontrahenci/{cid}#wz", (name, r)
        assert r["afterBack"]["on"].startswith("WZ/PZ"), name
        assert r["fromList"] == "/wz?q=Zremb", (name, r["fromList"])
        assert r["fromOtherCard"] == f"/kontrahenci/{cid}#wz", (name, r["fromOtherCard"])  # nie karta innego kontrahenta
        assert r["fromOtherCardNoCtr"] == f"/kontrahenci/{other}", (name, r["fromOtherCardNoCtr"])  # dokument bez kontrahenta: skad przyszedl
        assert r["tabClick"] == {"url": f"/kontrahenci/{cid}#faktury", "on": "Faktury"}, (name, r["tabClick"])
        assert r["cleanLeave"] == f"/kontrahenci/{cid}", name
        assert r["dlg"]["open"] and r["dlg"]["buttons"] == ["Zapisz zmiany i wyjdź", "Wyjdź bez zapisu", "Zostań"], (name, r["dlg"])
        assert r["stay"]["url"].endswith("/edytuj") and r["stay"]["val"] == "Zmiana bez zapisu" and not r["stay"]["open"], name
        assert r["leave"] == f"/kontrahenci/{cid}#notatki" and not r["leaveSaved"], (name, r["leave"])
        assert r["saveLeave"]["url"] == f"/kontrahenci/{cid}#wz" and r["saved"], (name, r["saveLeave"])
        assert r["mail"]["href"] == "/poczta" and r["mail"]["txt"] == "← Wróć", (name, r["mail"])
        if name == "iphone":
            assert r["sticky"] < 0  # na telefonie pasek przewija sie z trescia
        else:
            assert r["sticky"] == 0  # na komputerze zostaje u gory
