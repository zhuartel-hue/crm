"""Obrazek w tresci nowej wiadomosci w przegladarce (wlasciciel 3.12.2026): przycisk i wklejenie zrzutu wstawiaja
obrazek w miejscu kursora, obrazek miesci sie w polu na komputerze i telefonie 390 px."""

import json
import os
import socket
import subprocess
import sys
import time

import pytest

from test_list_width import ROOT, _node_playwright


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_inline_image_in_editor(tmp_path):
    import httpx
    from PIL import Image
    png = tmp_path / "zrzut.png"
    Image.new("RGB", (2400, 1200), (30, 136, 229)).save(png)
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
        seed = subprocess.run([sys.executable, "-c", (
            "import sys; sys.path.insert(0, sys.argv[1])\n"
            "from sqlalchemy import select\nfrom app.db import SessionLocal\nfrom app.models import Company, MailAccount\n"
            "with SessionLocal() as db:\n"
            "    co = db.scalar(select(Company).order_by(Company.id))\n"
            "    db.add(MailAccount(company_id=co.id, email='info@firma.test', display_name='Firma', imap_host='imap.test', smtp_host='smtp.test'))\n"
            "    db.commit()\n"), str(ROOT)], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
        assert seed.returncode == 0, seed.stderr
        res = subprocess.run(["node", str(ROOT / "tests" / "js" / "mail_inline_images.js"), base, "test-haslo", str(png)],
                             cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=180)
        assert res.returncode == 0, res.stderr
        out = json.loads(res.stdout)
    finally:
        srv.terminate()
        srv.wait(10)
    for name, r in out.items():
        assert not r["errors"], (name, r["errors"])
        assert r["n"] == 2 and r["fit"] and r["order"] and r["last"] and r["page"], (name, r)

