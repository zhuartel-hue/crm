"""Nowy szablon w przegladarce (3.12.2026, panel testowy): znacznik {logo} wstawiony przyciskiem od razu jako obrazek
logo w edytorze (wczesniej zwykly tekst), a zapisywana tresc ma dalej {logo}."""
import json
import os
import socket
import subprocess
import sys
import time

import pytest

from test_list_width import ROOT, _node_playwright

SEED = r'''
import io, sys
sys.path.insert(0, sys.argv[1])
from PIL import Image
from sqlalchemy import select
from app.db import SessionLocal
from app.models import Company
b = io.BytesIO(); Image.new("RGB", (300, 120), (30, 136, 229)).save(b, "PNG")
with SessionLocal() as db:
    co = db.scalar(select(Company).order_by(Company.id))
    co.logo, co.logo_type = b.getvalue(), "image/png"
    db.commit()
'''


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_logo_token_shows_as_image(tmp_path):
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
        res = subprocess.run(["node", str(ROOT / "tests" / "js" / "template_logo_token.js"), base, "test-haslo"],
                             cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=120)
        assert res.returncode == 0, res.stderr
        out = json.loads(res.stdout)
    finally:
        srv.terminate()
        srv.wait(10)
    assert not out["errors"], out["errors"]
    assert out["img"] and not out["raw"] and "{logo}" in out["field"], out
