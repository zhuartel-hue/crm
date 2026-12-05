"""Kazda lista rozwijana w programie to wspolne pole wyboru z wyszukiwaniem (static/picker.js).

Zasada wlasciciela (powtarzana wiele razy): kazde pole wyboru dziala jak pole produktu: wpisujesz fragment, od razu
widzisz podpowiedzi, bez znaczenia wielkosc liter i polskie znaki. picker.js zamienia automatycznie kazdy <select>
na stronie (zostaje ukryty select, ktory dalej wysyla formularz). Zwykla lista moglaby wiec wrocic tylko gdy:
- select ma multiple / size / data-native (picker je pomija),
- strona nie laduje base.html (a z nim picker.js),
- select powstaje w przegladarce po zaladowaniu strony (skopiowany wiersz) bez ponownego wywolania pickera.
Testy ponizej pilnuja wszystkich trzech dróg, a test w przegladarce przechodzi po stronach programu i sprawdza, ze nie
ma na nich ani jednej zwyklej listy. 4.12.2026: zgloszenie, ze "logo firmy" i "Forma" w Wplatach na widoku faktury
sa zwyklymi listami, okazalo sie mylace: w kodzie strony widac ukryty <select>, ale na ekranie jest juz pole
z wyszukiwaniem. Test w przegladarce sprawdza teraz dokladnie te dwa pola (wpisywanie, wybor, zapis).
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

TEMPLATES = ROOT / "app" / "templates"
STATIC = ROOT / "app" / "static"
# Swiadome wyjatki (plik: powod). Kazdy nowy wymaga zgody wlasciciela.
ALLOWED_NATIVE: dict[str, str] = {}


def _templates():
    return {p.name: p.read_text(encoding="utf-8") for p in TEMPLATES.glob("*.html")}


def test_no_select_escapes_the_picker():
    """Zaden select nie ma multiple / size / data-native, bo picker.js takich nie zamienia."""
    bad = []
    files = list(TEMPLATES.glob("*.html")) + list(STATIC.glob("*.js")) + list((ROOT / "app").rglob("*.py"))
    for p in files:
        if p.name == "picker.js" or p.name in ALLOWED_NATIVE:
            continue
        for tag in re.findall(r"<select\b[^>]*>", p.read_text(encoding="utf-8")):
            if re.search(r"\b(multiple|size\s*=|data-native)\b", tag):
                bad.append(f"{p.relative_to(ROOT)}: {tag[:120]}")
    assert not bad, "Zwykla lista rozwijana (picker jej nie zamieni):\n" + "\n".join(bad)


def test_every_page_with_select_loads_the_picker():
    """Szablon z <select> dziedziczy base.html (laduje picker.js) albo jest dolaczany (include/import) tylko do takich."""
    tpl = _templates()
    assert re.search(r'<script src="/static/picker\.js\?v=\d+"></script>', tpl["base.html"])

    def with_base(name, seen=()):
        text = tpl[name]
        if name == "base.html" or re.search(r"{%\s*extends\s+[\"']base\.html[\"']", text):
            return True
        parents = [n for n, t in tpl.items() if n not in seen and re.search(r"{%\s*(include|from|import)\s+[\"']" + re.escape(name), t)]
        return bool(parents) and all(with_base(n, seen + (name,)) for n in parents)

    bad = [n for n, t in tpl.items() if "<select" in t and n not in ALLOWED_NATIVE and not with_base(n)]
    assert not bad, "Strona z lista rozwijana bez picker.js: " + ", ".join(sorted(bad))


def test_cloned_rows_rebuild_the_picker():
    """Wiersz kopiowany w przegladarce (cloneNode) niesie martwa kopie pola: plik musi wywolac picker ponownie."""
    bad = []
    files = [p for p in list(STATIC.glob("*.js")) + list(TEMPLATES.glob("*.html")) if p.name != "picker.js"]
    for p in files:
        text = p.read_text(encoding="utf-8")
        if ("cloneNode(" in text or re.search(r"createElement\(\s*['\"]select", text)) and "sygnavoPicker" not in text:
            # tylko pliki, ktorych kopiowane wiersze moga zawierac liste
            if p.suffix == ".html" and "<select" not in text:
                continue
            if p.suffix == ".js" and not re.search(r"(?<![A-Za-z])select", text, re.I):  # querySelector to nie lista
                continue
            bad.append(str(p.relative_to(ROOT)))
    assert not bad, "Kopiowanie wierszy bez ponownego wlaczenia pola wyboru: " + ", ".join(bad)


SEED = r'''
import sys
sys.path.insert(0, sys.argv[1])
from sqlalchemy import select
from app import features as F
from app.db import SessionLocal
from app.models import Company, CompanyBrand, Organisation
with SessionLocal() as db:
    org = db.scalar(select(Organisation).order_by(Organisation.id))
    org.plan = "wewnetrzny"
    org.features = ",".join(sorted(set(F.FEATURES) | set(F.MODULES)))
    co = db.scalar(select(Company).order_by(Company.id))
    db.add(CompanyBrand(company_id=co.id, name="Marka Żółta"))
    db.add(CompanyBrand(company_id=co.id, name="Druga marka"))
    db.commit()
'''


def _get_paths():
    from app.main import app

    def walk(rs):
        for r in rs:
            if type(r).__name__ == "_IncludedRouter":
                yield from walk(r.original_router.routes)
            elif "GET" in (getattr(r, "methods", None) or ()):
                yield r.path
    skip = re.compile(r"\{|^/api|well-known|oauth|^/mcp|sw\.js|health|logo|obraz|po-nip|podpowiedzi|nieprzeczytane|"
                      r"powrot|wszystko|stan\.json|token|csv|openapi|^/rejestracja/nip")
    return sorted(p for p in set(walk(app.routes)) if not skip.search(p))


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_no_plain_select_on_any_page_and_invoice_fields_work(tmp_path):
    import httpx
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path / 's.db'}", ADMIN_PASSWORD="test-haslo")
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
        seed = subprocess.run([sys.executable, "-c", SEED, str(ROOT)], cwd=ROOT, env=env, capture_output=True,
                              text=True, timeout=120)
        assert seed.returncode == 0, seed.stderr
        c = httpx.Client(base_url=base)
        c.post("/login", data={"login": "admin", "password": "test-haslo"})
        day = "2026-12-04"
        r = c.post("/faktury/nowa", data={
            "kind": "vat", "issue_date": day, "sale_date": day, "issue_place": "X", "payment_method": "transfer",
            "due_date": "2026-12-18", "paid": "", "buyer_name": "Żółw Test", "buyer_nip": "", "buyer_address": "ul. Prosta 1",
            "save_contractor": "1", "contractor_id": "", "car_id": "", "notes": "", "item_name": ["Usługa"],
            "item_qty": ["1"], "item_unit": ["szt."], "item_price": ["123,00"], "item_rate": ["23"], "item_purchase": [""],
            "prices_gross": "1", "action": "issue"})
        assert r.status_code == 303, r.status_code
        iid = int(r.headers["location"].rsplit("/", 1)[1])
        res = subprocess.run(["node", str(ROOT / "tests" / "js" / "select_picker.js"), base, "test-haslo", str(iid),
                              *_get_paths()], cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=600)
        assert res.returncode == 0, res.stderr
        out = json.loads(res.stdout)
        inv = c.get(f"/faktury/{iid}").text
    finally:
        srv.terminate()
        srv.wait(10)
    assert out["visited"] > 100, out["visited"]
    assert not out["bad"], "Zwykle listy rozwijane: " + json.dumps(out["bad"], ensure_ascii=False)
    assert not out["errors"], out["errors"]
    inv_out = out["invoice"]
    # logo firmy: pole z wyszukiwaniem, "zolt" (bez polskich znakow, male litery) znajduje "Marka Żółta", wybor zapisuje
    assert inv_out["logo"]["isPicker"] and not inv_out["logo"]["selectVisible"], inv_out
    assert inv_out["logo"]["found"] == ["Marka Żółta"], inv_out
    assert inv_out["logo"]["after"] == "Marka Żółta", inv_out
    # Forma: domyslnie forma z faktury (Przelew), "GOTOW" znajduje Gotówka, zapis wplaty z ta forma
    assert inv_out["forma"]["isPicker"] and not inv_out["forma"]["selectVisible"], inv_out
    assert inv_out["forma"]["default"] == "Przelew", inv_out
    assert inv_out["forma"]["found"] == ["Gotówka"], inv_out
    assert inv_out["forma"]["value"] == "cash", inv_out
    assert "Gotówka" in inv and "10,00 zł" in inv
