"""WZ "Wyslij mailem" w prawdziwej przegladarce (wlasciciel 5.12.2026: "tutaj nie ma opcji wyslij mailem"):
co widac na WZ (przyciski jak dotad + nowy), co widac zaraz po kliknieciu (nowa wiadomosc: Do = kontrahent,
klik w Do = jego osoby, PDF WZ z cenami albo bez, szablon "Wysylka WZ"), komputer, ciemny motyw i iPhone.
Nic nie jest wysylane: test tylko otwiera formularz."""
import json
import os
import socket
import subprocess
import sys
import time

import pytest

from test_list_width import ROOT, _node_playwright

SEED = r'''
import sys, datetime as dt
from decimal import Decimal
sys.path.insert(0, sys.argv[1])
from sqlalchemy import select
from app.db import SessionLocal
from app.models import Company, Contact, Contractor, Delivery, MailAccount
from app import wz
with SessionLocal() as db:
    co = db.scalar(select(Company).order_by(Company.id))
    db.add(MailAccount(company_id=co.id, email="info@ipkam.pl", display_name="ipkam.pl", imap_host="imap.test", smtp_host="smtp.test"))
    c = Contractor(company_id=co.id, name="Miejski Klub Sportowy Chojniczanka 1930", nip="5551000000", email="biuro@klub.test")
    db.add(c); db.flush()
    db.add_all([Contact(company_id=co.id, contractor_id=c.id, first_name="Anna", last_name="Kierownik", email="anna@klub.test"),
                Contact(company_id=co.id, contractor_id=c.id, first_name="Jan", last_name="Magazyn", email="jan@klub.test")])
    def doc(kind):
        d = Delivery(company_id=co.id, kind=kind, status="draft", issue_date=dt.date(2026, 10, 14), contractor_id=c.id,
                     recipient_name=c.name, recipient_address="ul. Sportowa 1\n89-600 Chojnice", signed_by="")
        db.add(d); db.flush()
        wz.set_items(db, d, ["Kamera IP 4MP", "Przewód UTP"], ["2", "50"], ["szt.", "m"], ["", ""], ["450,00", "2,10"], ["23", "23"])
        wz.recalculate(d); wz.issue(db, d); return d
    w, p = doc("wz"), doc("pz")
    db.commit()
    print(w.id, p.id, c.id, w.number)
'''


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_wz_send_mail_in_browser(tmp_path):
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
        wid, pid, cid, number = seed.stdout.split()
        res = subprocess.run(["node", str(ROOT / "tests" / "js" / "wz_mail.js"), base, "test-haslo", wid, pid,
                              os.environ.get("WZ_MAIL_SHOTS", "")],
                             cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=240)
        assert res.returncode == 0, res.stderr
        out = json.loads(res.stdout)
    finally:
        srv.terminate()
        srv.wait(10)
    for name, r in out.items():
        assert not r["errors"], (name, r["errors"])
        # WZ: dotychczasowe przyciski w tej samej kolejnosci, nowy po "Edytuj", wszystkie w jednym rozmiarze
        assert r["buttons"] == ["PDF", "PDF bez cen", "Edytuj", "Wyślij mailem", "Wystaw fakturę z WZ"], (name, r["buttons"])
        assert len(set(r["heights"])) == 1, (name, r["heights"])
        assert r["allVisible"], name
        assert r["pzButtons"] == ["PDF", "PDF bez cen", "Edytuj"], (name, r["pzButtons"])  # PZ bez wysylki
        # po kliknieciu: nowa wiadomosc, nic nie wyslane
        assert r["url"].endswith(f"/poczta/nowa?wz={wid}"), (name, r["url"])
        assert r["to"] == "biuro@klub.test", (name, r["to"])
        assert r["subject"].startswith(f"WZ {number}"), (name, r["subject"])
        assert "Wysyłka WZ" in r["tpl"], (name, r["tpl"])
        assert f"WZ {number}" in r["body"], (name, r["body"])
        assert r["attach"] == {"checked": True, "label": f"Załącz PDF: WZ {number}", "prices": "1",
                               "options": ["z cenami", "bez cen"]}, (name, r["attach"])
        assert r["people"][:2] == ["Anna Kierownik <anna@klub.test>", "Jan Magazyn <jan@klub.test>"], (name, r["people"])
        assert r["back"], name  # przycisk Wroc jest na formularzu
