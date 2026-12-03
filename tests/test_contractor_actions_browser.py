"""Karta kontrahenta w przegladarce (wlasciciel 3.12.2026): +Faktura/+WZ/+Oferta/E-mail/SMS pod zakladkami po lewej,
a "E-mail" zaraz po kliknieciu otwiera zakladke Maile z rozwinietym formularzem na ekranie (wczesniej nic sie nie dzialo)."""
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
from app.models import Company, Contractor, MailAccount
with SessionLocal() as db:
    co = db.scalar(select(Company).order_by(Company.id))
    db.add(MailAccount(company_id=co.id, email="info@firma.test", display_name="Firma", imap_host="imap.test", smtp_host="smtp.test"))
    c = Contractor(company_id=co.id, name="Hinz Handel Test", email="biuro@hinz.test")
    db.add(c); db.commit()
    print(c.id)
'''


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_contractor_actions_email_opens_form_in_browser(tmp_path):
    import httpx
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path / 'k.db'}", ADMIN_PASSWORD="test-haslo")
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
        seed = subprocess.run([sys.executable, "-c", SEED, str(ROOT)], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
        assert seed.returncode == 0, seed.stderr
        cid = seed.stdout.split()[-1]
        res = subprocess.run(["node", str(ROOT / "tests" / "js" / "contractor_actions.js"), base, "test-haslo", cid],
                             cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=180)
        assert res.returncode == 0, res.stderr
        out = json.loads(res.stdout)
    finally:
        srv.terminate()
        srv.wait(10)
    for name, r in out.items():
        assert not r["errors"], (name, r["errors"])
        lay = r["layout"]
        assert not lay["headHasNew"] and lay["actsTop"] >= lay["tabsBottom"] and abs(lay["actsLeft"] - lay["tabsLeft"]) <= 2, (name, lay)
        assert lay["page"] <= lay["vw"], (name, lay)
        m = r["mail"]
        assert m["sameUrl"] and m["open"] and m["visible"] and m["inView"] and m["tab"] == "#maile", (name, m)
        assert r["sms"]["tab"] == "#sms" and r["sms"]["visible"], (name, r["sms"])
        assert r["deep"]["open"] and r["deep"]["visible"], (name, r["deep"])
