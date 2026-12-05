"""Domyslna skrzynka w przegladarce (wlasciciel 3.12.2026: "wchodze w kontrahenta tworze mail a domyslny jest
info@margotsystem.com"): ustawiona w Poczta -> Ustawienia, karta kontrahenta "E-mail" startuje z niej, pola pokazuja caly
adres z ★ na komputerze i telefonie 390 px, lista wyboru nie zamyka sie przy przewijaniu (klawiatura na telefonie)."""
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
    for e in ("info@margotsystem.test", "info@ipkam.test"):  # pierwsza w kolejnosci NIE jest domyslna
        db.add(MailAccount(company_id=co.id, email=e, display_name=e, imap_host="imap.test", smtp_host="smtp.test"))
    c = Contractor(company_id=co.id, name="Klub Sportowy Test", email="biuro@klub.test")
    db.add(c); db.commit()
    print(c.id)
'''


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_default_mailbox_in_browser(tmp_path):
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
        res = subprocess.run(["node", str(ROOT / "tests" / "js" / "mail_default.js"), base, "test-haslo", cid, "info@ipkam.test"],
                             cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=180)
        assert res.returncode == 0, res.stderr
        out = json.loads(res.stdout)
    finally:
        srv.terminate()
        srv.wait(10)
    for name, r in out.items():
        assert not r["errors"], (name, r["errors"])
        s, c = r["settings"], r["card"]
        assert s["url"].endswith("/ustawienia/poczta") and s["flash"], (name, s)
        assert s["pick"]["value"].startswith("info@ipkam.test") and "★ domyślna" in s["pick"]["value"] and s["pick"]["fits"], (name, s)
        assert c["pick"]["value"] == "info@ipkam.test ★" and c["pick"]["fits"], (name, c)
        assert c["focus"] == "subject" and c["page"], (name, c)
        assert c["openAfterScroll"] and not c["openAfterOutside"] and c["after"] == "info@ipkam.test ★", (name, c)
