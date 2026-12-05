"""Pole "Do" w "Napisz e-mail" na karcie kontrahenta (wlasciciel 4.12.2026 18:46: "dlaczego nie wyswietla sie lista
osob? powinna sie wyswietlac lista osob dostepnych u danego kontrahenta"). Wczesniej pole mialo natywna liste
przegladarki z samymi adresami: wpisanie "kwia" (fragment nazwiska) nie pokazywalo nic. Teraz wspolny komponent
podpowiedzi: po kliknieciu lista osob kontrahenta, wpisany fragment ja zaweza (bez wielkosci liter i polskich znakow),
wybor wpisuje adres. Sprawdzane w prawdziwej przegladarce (komputer, ciemny motyw, iPhone) + regresja w Poczcie."""
import json
import os
import socket
import subprocess
import sys
import time

import pytest

from test_list_width import ROOT, _node_playwright

SEED = r'''
import sys
sys.path.insert(0, sys.argv[1])
from sqlalchemy import select
from app.db import SessionLocal
from app.models import Company, Contact, Contractor, MailAccount
with SessionLocal() as db:
    co = db.scalar(select(Company).order_by(Company.id))
    db.add(MailAccount(company_id=co.id, email="info@ipkam.pl", display_name="ipkam.pl", imap_host="imap.test", smtp_host="smtp.test"))
    c = Contractor(company_id=co.id, name="ŻWIROWNIA TESTOWA SP. Z O.O.", nip="5552109252")
    other = Contractor(company_id=co.id, name="Kwiaciarnia Róża", email="biuro@kwiaty.test")
    empty = Contractor(company_id=co.id, name="Pusta Firma Bez Osob")
    db.add_all([c, other, empty]); db.flush()
    db.add_all([
        Contact(company_id=co.id, contractor_id=c.id, first_name="Anna", last_name="Kwiatkowska", position="Księgowa", email="anna@zwirownia.test"),
        Contact(company_id=co.id, contractor_id=c.id, first_name="Piotr", last_name="Żak", email="piotr@zwirownia.test"),
        Contact(company_id=co.id, contractor_id=c.id, first_name="Jan", last_name="Bezmaila", phone="600100200"),
        Contact(company_id=co.id, contractor_id=other.id, first_name="Ewa", last_name="Kwiatek", email="ewa@kwiaty.test"),
    ])
    db.commit()
    print(c.id, empty.id)
'''


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_contractor_mail_people_in_browser(tmp_path):
    import httpx
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path / 'w.db'}", ADMIN_PASSWORD="test-haslo")
    env.pop("TEST_PANEL", None)
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"],
                           cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                httpx.get(base + "/login", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.2)
        seed = subprocess.run([sys.executable, "-c", SEED, str(ROOT)], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
        assert seed.returncode == 0, seed.stderr
        cid, eid = seed.stdout.split()
        res = subprocess.run(["node", str(ROOT / "tests" / "js" / "contractor_mail_people.js"), base, "test-haslo", cid,
                              os.environ.get("PEOPLE_SHOTS", ""), eid],
                             cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=240)
        assert res.returncode == 0, res.stderr
        out = json.loads(res.stdout)
    finally:
        srv.terminate()
        srv.wait(10)
    anna = "Anna Kwiatkowska <anna@zwirownia.test> | Księgowa"
    piotr = "Piotr Żak <piotr@zwirownia.test> | Osoba kontrahenta"
    jan = "Jan Bezmaila | brak adresu e-mail – uzupełnij w karcie osoby"
    for name, r in out.items():
        assert not r["errors"], (name, r["errors"])
        assert r["start"] == "anna@zwirownia.test", (name, r["start"])  # jak dotad: pierwszy znany adres wpisany z gory
        ck = r["click"]
        assert ck["visible"] and ck["items"] == [anna, piotr, jan], (name, ck)  # wszystkie osoby od razu po kliknieciu
        assert ck["off"] == [False, False, True], (name, ck)                   # osoba bez adresu: na koncu, nie do wybrania
        assert ck["shown"] == 3 and ck["inputTop"] >= 50, (name, ck)          # cala lista na ekranie, pole tez (telefon)
        assert 0 <= ck["below"] <= 6 and ck["l"] >= 0 and ck["r"] <= ck["vw"] and ck["hit"], (name, ck)
        tp = r["typed"]
        assert tp["visible"] and tp["items"][0] == anna, (name, tp)            # "kwia" -> Kwiatkowska na gorze
        assert "Ewa Kwiatek <ewa@kwiaty.test> | Kwiaciarnia Róża" in tp["items"], (name, tp)  # nizej inne pasujace adresy
        assert piotr not in tp["items"] and tp["hit"], (name, tp)
        assert r["picked"] == "anna@zwirownia.test, ", (name, r["picked"])
        assert not r["afterPick"]["visible"], (name, r["afterPick"])
        assert r["again"]["visible"] and r["again"]["items"] == [anna, piotr, jan], (name, r["again"])
        assert r["afterOff"] == "anna@zwirownia.test, ", (name, r["afterOff"])  # klik w osobe bez e-maila nic nie psuje
        assert not r["esc"]["visible"], name
        assert r["fullEditor"]["visible"] and r["fullEditor"]["items"] == [anna, piotr, jan], (name, r["fullEditor"])
        # regresja: zwykla nowa wiadomosc bez kontrahenta dziala jak dotad (lista od 2 liter, bez listy po kliknieciu)
        assert not r["plainClick"]["visible"], (name, r["plainClick"])
        pt = r["plainTyped"]
        assert pt["visible"] and any("anna@zwirownia.test" in x for x in pt["items"]) and \
            any("ewa@kwiaty.test" in x for x in pt["items"]), (name, pt)
        assert not any(x.startswith("Jan Bezmaila") for x in pt["items"]), (name, pt)
        # kontrahent bez zadnej osoby i bez e-maila (jak ZWIROWNIA CHOJNICE na produkcji): lista mowi to wprost
        em = r["empty"]
        assert em["visible"] and em["items"] == [
            "+ Dodaj osobę z adresem e-mail | Ten kontrahent nie ma jeszcze osób z adresem e-mail (zakładka Osoby). "
            "Otworzy się w nowej karcie."], (name, em)
        assert r["emptyPopup"].endswith(f"/kontakty/nowy?kontrahent={eid}") and r["emptyValue"] == "", (name, r)
