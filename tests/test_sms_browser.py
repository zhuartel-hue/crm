"""INTEGRACJA SMS w przegladarce (4.12.2026): System -> SMS, zapis, przypomnienia o wizytach, test SMS
i SMS z karty kontrahenta; co widac zaraz po kliknieciu (komputer, ciemny, iPhone). Panel testowy: nic nie wychodzi."""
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
from app.models import Company, Contractor, Organisation
with SessionLocal() as db:
    co = db.scalar(select(Company).order_by(Company.id))
    for o in db.query(Organisation).all():
        o.features = "wizyty"
    c = Contractor(company_id=co.id, name="Joanna Nowak (test)", is_company=False, phone="600 100 200")
    db.add(c); db.commit()
    print(c.id)
'''


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_sms_settings_and_card_in_browser(tmp_path):
    import httpx
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path / 's.db'}", ADMIN_PASSWORD="test-haslo", TRYB_TESTOWY="1")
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
        res = subprocess.run(["node", str(ROOT / "tests" / "js" / "sms_settings.js"), base, "test-haslo", cid],
                             cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=240)
        assert res.returncode == 0, res.stderr
        out = json.loads(res.stdout)
    finally:
        srv.terminate()
        srv.wait(10)
    for name, r in out.items():
        assert not r["errors"], (name, r["errors"])
        st = r["settings"]
        assert r["menu"], name
        assert st["back"] and st["remind"] and st["draftTest"] == (name != "komputer") and st["wide"] and st["modeRadios"] == 2, (name, st)
        assert st["h1"] == "SMS · Konto SMS Sygnavo", (name, st)
        assert "SMS-y wychodzą z konta Sygnavo" in r["afterSave"]["flash"] and r["afterSave"]["sender"] == "SalonDemo"
        assert r["afterSave"]["remindOn"], name
        assert "naprawdę nie wyszedł" in r["afterTest"]["flash"] and r["afterTest"]["testInView"], (name, r["afterTest"])
        assert any("Test SMS z Sygnavo (SalonDemo)" in row and "wysłany (test)" in row for row in r["afterTest"]["rows"])
        c = r["card"]
        assert "naprawdę nie wyszedł" in c["flash"] and c["hash"] == "#sms" and c["smsVisible"] and not c["hint"], (name, c)
        assert "zapraszamy na wizytę" in c["lastRow"] and "wysłany (test)" in c["lastRow"], (name, c)
        # wlasne konto u dostawcy (5.12): po kliknieciu widac tylko pole wybranego dostawcy, klucz nie wraca do strony
        assert r["ownHiddenAtStart"], name
        oc = r["ownAfterClick"]
        assert oc["own"] and oc["keys"] == ["smsapi"] and oc["tokenVisible"] and oc["wide"], (name, oc)
        sv = r["ownSaved"]
        assert "Konto SMSAPI odpowiada" in sv["flash"] and sv["own"] and sv["provider"] == "smsapi", (name, sv)
        assert sv["masked"] and not sv["leaked"] and sv["h1"] == "SMS · Własne konto SMSAPI", (name, sv)
        assert r["backHidden"] and not r["backSaved"]["own"], (name, r["backSaved"])
        assert "SMS-y wychodzą z konta Sygnavo" in r["backSaved"]["flash"], (name, r["backSaved"])
