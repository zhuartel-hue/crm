"""Lista faktur (i kazda inna) zawsze na szerokosc okna, takze gdy uzytkownik zapisal wlasne szerokosci kolumn.

Historia: zapisane szerokosci kolumn (tables.js) dwa razy zamienialy tabele w stala liczbe pikseli. Oferty, gdzie nikt
nie ruszal kolumn, wygladaly dobrze, a Faktury (z zapisanymi szerokosciami) nie dopasowywaly sie do okna.
Ten test pilnuje, zeby to nie wrocilo: kontrola kodu zawsze, pomiar w przegladarce gdy jest node + playwright.
"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
JS = (ROOT / "app" / "static" / "tables.js").read_text(encoding="utf-8")


def test_tables_js_never_fixes_table_width_in_px():
    # tabela zawsze 100% okna; suma pikseli moze byc tylko minimalna szerokoscia (min-width)
    assert "table.style.width = '100%'" in JS
    assert not re.search(r"table\.style\.width\s*=\s*[^;]*['\"]px['\"]", JS), "tables.js ustawia tabeli stala szerokosc w px"
    # kolumna z nazwa (td.cut) nie dostaje stalej szerokosci, bierze reszte miejsca
    assert "td.cut" in JS


def _node_playwright() -> bool:
    if not shutil.which("node"):
        return False
    return subprocess.run(["node", "-e", "require('playwright')"], cwd=ROOT / "tests" / "js",
                          capture_output=True).returncode == 0


@pytest.fixture()
def live_app(tmp_path):
    """Prawdziwy serwer (uvicorn) na wolnym porcie z osobna baza, zalogowany klient httpx."""
    import httpx

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path / 'w.db'}", ADMIN_PASSWORD="test-haslo")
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
        c = httpx.Client(base_url=base)
        c.post("/login", data={"login": "admin", "password": "test-haslo"})
        yield base, c
    finally:
        srv.terminate()
        srv.wait(10)


def _invoice(c, day: str, buyer: str):
    r = c.post("/faktury/nowa", data={
        "kind": "vat", "issue_date": day, "sale_date": day, "issue_place": "X", "payment_method": "transfer",
        "due_date": "2026-11-20", "paid": "", "buyer_name": buyer, "buyer_nip": "", "buyer_address": "ul. Prosta 1",
        "save_contractor": "", "contractor_id": "", "car_id": "", "notes": "", "item_name": ["Usługa"], "item_qty": ["1"],
        "item_unit": ["szt."], "item_price": ["123,00"], "item_rate": ["23"], "item_purchase": [""], "prices_gross": "1",
        "action": "issue"})
    assert r.status_code in (200, 303)


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_invoice_date_filter_calendar_and_typing(live_app):
    """Pola od/do: klik otwiera kalendarz, wybor dnia i wpisanie reka (kropki, przecinki, Enter) filtruja liste."""
    base, c = live_app
    for day, buyer in (("2026-11-01", "Pierwszy listopada"), ("2026-11-03", "Trzeci listopada"),
                       ("2026-11-06", "Szosty listopada")):
        _invoice(c, day, buyer)
    res = subprocess.run(["node", str(ROOT / "tests" / "js" / "date_filter.js"), base, "test-haslo"],
                         cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    assert out["calendar"], out
    assert not out["errors"], out
    picked = out["picked"]  # od = 02.11.2026 z kalendarza
    assert picked["od"] == "02.11.2026" and "Trzeci" in picked["rows"] and "Szosty" in picked["rows"]
    assert "Pierwszy" not in picked["rows"], picked
    typed = out["typed"]  # do = 4,11,2026 wpisane reka
    assert typed["od"] == "02.11.2026" and typed["do"] == "04.11.2026", typed
    assert "Trzeci" in typed["rows"] and "Szosty" not in typed["rows"] and "Pierwszy" not in typed["rows"], typed
    cleared = out["cleared"]  # Wyczysc w polu od
    assert cleared["od"] == "" and "Pierwszy" in cleared["rows"] and "Szosty" not in cleared["rows"], cleared


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_invoice_list_fills_window_with_saved_column_widths(tmp_path):
    import httpx

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path / 'w.db'}", ADMIN_PASSWORD="test-haslo")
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
        c = httpx.Client(base_url=base)
        c.post("/login", data={"login": "admin", "password": "test-haslo"})
        for n, buyer in enumerate(["PRZEDSIĘBIORSTWO HANDLOWO-USŁUGOWE \"HYDRAULIK\" KAZIMIERZ KONAT, RENATA KONAT SPÓŁKA"
                                   " JAWNA GRUPA SBS", "Robert Rutkowski", "JAS-FBG SPÓŁKA AKCYJNA"]):
            r = c.post("/faktury/nowa", data={
                "kind": "vat", "issue_date": "2026-11-0%d" % (n + 1), "sale_date": "2026-11-01", "issue_place": "X",
                "payment_method": "transfer", "due_date": "2026-11-20", "paid": "", "buyer_name": buyer, "buyer_nip": "",
                "buyer_address": "ul. Prosta 1", "save_contractor": "", "contractor_id": "", "car_id": "", "notes": "",
                "item_name": ["Usługa"], "item_qty": ["1"], "item_unit": ["szt."], "item_price": ["12345,00"],
                "item_rate": ["23"], "item_purchase": [""], "prices_gross": "1", "action": "issue"})
            assert r.status_code in (200, 303)
        # zapis jak u wlasciciela: szerokosci WSZYSTKICH kolumn w px (stary zapis), takze kolumny Nabywca
        # dwa zapisy jak u wlasciciela: waskie kolumny ze starego zamrozenia oraz szerokie (suma > okno przy 1280 px,
        # tak bylo na panelu testowym z kopia produkcji: tabela 1006 px w karcie 992 px)
        for widths in ([113, 94, 486, 94, 82, 82, 82, 90, 73, 35], [130, 100, 400, 100, 110, 100, 110, 110, 60, 35]):
            c.post("/ustawienia/kolumny", json={"t": "/faktury#0", "order": list(range(10)),
                                                "widths": {str(i): w for i, w in enumerate(widths)}})
            res = subprocess.run(["node", str(ROOT / "tests" / "js" / "list_width.js"), base, "test-haslo", "/faktury",
                                  "1100,1280,1440,1920,2560"], cwd=ROOT / "tests" / "js", capture_output=True, text=True,
                                 timeout=120)
            assert res.returncode == 0, res.stderr
            for m in json.loads(res.stdout):
                assert abs(m["table"] - m["card"]) <= 16, (widths, m)   # wypelnia karte (szerokosc okna)
                assert m["overflow"] <= 0, (widths, m)                   # ostatnia kolumna nie wystaje poza ekran
                assert not m["truncated"], (widths, m)                   # kwoty i daty nie sa uciete („1 000,…”)
    finally:
        srv.terminate()
        srv.wait(10)


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_column_resize_persists_and_name_column_can_be_widened(live_app):
    """Przeciagniecie krawedzi naglowka zmienia szerokosc (takze kolumny Nabywca) i zostaje po odswiezeniu."""
    base, c = live_app
    for day, buyer in (("2026-11-01", "Firma Pierwsza Sp. z o.o."), ("2026-11-03", "Jan Kowalski")):
        _invoice(c, day, buyer)
    res = subprocess.run(["node", str(ROOT / "tests" / "js" / "col_resize.js"), base, "test-haslo", "1600"],
                         cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    assert not out["errors"], out
    start, nab, dat, rel = out["start"], out["nabywcaDrag"], out["dataDrag"], out["reload"]
    assert abs(nab["w"] - (start["nabywca"]["w"] + 100)) <= 6, out      # Nabywca +100 px w trakcie
    assert abs(dat["w"] - (start["data"]["w"] + 60)) <= 6, out          # Data +60 px
    assert abs(rel["nabywca"]["w"] - nab["w"]) <= 6, out                # po odswiezeniu zostaje
    assert abs(rel["data"]["w"] - dat["w"]) <= 6, out
    assert rel["nabywca"]["table"] >= rel["nabywca"]["card"] - 16, out  # tabela dalej co najmniej na cala karte
    saved = c.get("/ustawienia/kolumny", params={"t": "/faktury#0"}).json()
    assert saved["flex"]["ci"] == 2 and abs(saved["flex"]["w"] - nab["w"]) <= 6, saved


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_phone_all_payment_tabs_visible(live_app):
    base, c = live_app
    res = subprocess.run(["node", str(ROOT / "tests" / "js" / "phone_tabs.js"), base, "test-haslo"],
                         cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    assert out["page"] <= out["vw"], out
    assert [t["t"].split()[0] for t in out["tabs"]] == ["Wszystkie", "Niezapłacone", "Po", "Zapłacone"], out
    for t in out["tabs"]:
        assert 0 <= t["left"] and t["right"] <= out["vw"], out   # zadna zakladka poza ekranem


# Kazda lista z tables.js (kolumny do przeciagania). Nowa lista = dopisz ja tutaj.
LISTY = ["/faktury", "/umowy", "/oferty", "/zamowienia", "/wz", "/kontrahenci", "/koszty", "/produkty", "/naleznosci",
         "/zadania", "/kontakty", "/sprzet", "/polaczenia", "/bank"]


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_legacy_column_widths_never_push_any_list_past_its_card(live_app, tmp_path):
    """Stary zapis szerokosci (bez "v": 2, sprzed tables.js v7) to tylko wskazowka: na zadnej liscie tabela nie moze
    wyjsc poza karte. Szerokosci jak u wlasciciela na /umowy (340/166/521/... px, suma duzo szersza niz okno)."""
    base, c = live_app
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path / 'w.db'}", DANE_SKALA="0.01")
    seed = subprocess.run([sys.executable, str(ROOT / "tools" / "dane_wydajnosc.py")], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=120)
    assert seed.returncode == 0, seed.stderr
    res = subprocess.run(["node", str(ROOT / "tests" / "js" / "list_width.js"), base, "test-haslo", ",".join(LISTY),
                          "1280,1440", "[340, 166, 521, 209, 264, 94, 67]"], cwd=ROOT / "tests" / "js",
                         capture_output=True, text=True, timeout=300)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    assert len(out) == 2 * len(LISTY)
    for m in out:
        assert not m.get("missing"), ("lista bez tabeli, brak danych testowych", m)
        assert m["table"] <= m["card"], m          # tabela miesci sie w karcie
        assert m["overflow"] <= 0, m               # ostatnia kolumna nie wystaje
        assert not m["truncated"], m               # kwoty, daty, statusy nie sa uciete
    # zapis po przeciagnieciu (v2) dalej wygrywa: stary zapis nie zmienia sie sam na v2
    st = c.get("/ustawienia/kolumny", params={"t": "/umowy#0"}).json()
    assert "v" not in st and st["widths"]["2"] == 521


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_orders_fit_1280_without_saved_widths(live_app, tmp_path):
    """Zamowienia z Allegro (numer + plakietki kanalu i platnosci) bez zapisanych szerokosci przy 1280 px: karta sie
    nie przewija, a Tytul i Klient nie sa sciesnione do minimum (dawniej Numer 224 px, Tytul i Klient po 72 px)."""
    base, _ = live_app
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path / 'w.db'}", DANE_SKALA="0.02")
    seed = subprocess.run([sys.executable, str(ROOT / "tools" / "dane_wydajnosc.py")], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=120)
    assert seed.returncode == 0, seed.stderr
    res = subprocess.run(["node", str(ROOT / "tests" / "js" / "list_width.js"), base, "test-haslo", "/zamowienia",
                          "1280,1440"], cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stderr
    for m in json.loads(res.stdout):
        assert m["scroll"] <= 0 and m["overflow"] <= 0, m
        assert m["cut"] >= 120, m
        assert not m["truncated"], m


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_double_click_reset_does_not_freeze_columns(live_app, tmp_path):
    """Blad z 1.12.2026 (Sprzet, panel testowy): po poszerzeniu dwoch kolumn i dwukliku na ich krawedziach zapis
    dostawal zmierzone szerokosci WSZYSTKICH kolumn, a tabela bez kolumny z nazwa wychodzila 3 px za karte.
    Dwuklik ma usuwac szerokosc z zapisu, a tabela ma sie miescic w karcie przy 1280 i 1440 px."""
    base, c = live_app
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path / 'w.db'}", DANE_SKALA="0.01")
    seed = subprocess.run([sys.executable, str(ROOT / "tools" / "dane_wydajnosc.py")], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=120)
    assert seed.returncode == 0, seed.stderr
    for vw in ("1280", "1440"):
        res = subprocess.run(["node", str(ROOT / "tests" / "js" / "col_reset.js"), base, "test-haslo", vw, "/sprzet"],
                             cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=120)
        assert res.returncode == 0, res.stderr
        out = json.loads(res.stdout)
        assert not out["errors"], out
        assert out["dragged"]["table"] > out["start"]["table"], out        # poszerzenie zadzialalo
        for k in ("reset", "reload"):
            assert out[k]["table"] <= out[k]["card"] and out[k]["scroll"] <= out[k]["card"], (vw, k, out)
        # zapis po przeciagnieciu: tylko ruszone kolumny (Klient=1, Lokalizacja=3), bez zamrozonych pozostalych
        assert set(out["savedDragged"].get("widths", {})) == {"1", "3"}, out
        # po dwukliku na obu nic nie zostaje (pozostale kolumny nie maja zmierzonych szerokosci w zapisie)
        saved = c.get("/ustawienia/kolumny", params={"t": "/sprzet#0"}).json()
        assert not saved.get("widths"), saved
        c.post("/ustawienia/kolumny", json={"t": "/sprzet#0", "reset": True})


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_double_click_on_flex_column_restores_default(live_app, tmp_path):
    """Blad z 2.12.2026 (/wz, panel testowy): przeciagniecie kolumny rozciaganej (Opis) zapisuje szerokosci
    pozostalych kolumn, a dwuklik na Opisie usuwal tylko rozciaganie, wiec uklad nie wracal do domyslnego
    (Opis 221 zamiast 230 px). Dwuklik na kolumnie rozciaganej ma przywracac uklad domyslny w calosci."""
    base, c = live_app
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path / 'w.db'}", DANE_SKALA="0.01")
    seed = subprocess.run([sys.executable, str(ROOT / "tools" / "dane_wydajnosc.py")], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=120)
    assert seed.returncode == 0, seed.stderr
    c.post("/ustawienia/kolumny", json={"t": "/wz#0", "reset": True})
    res = subprocess.run(["node", str(ROOT / "tests" / "js" / "col_reset.js"), base, "test-haslo", "1280", "/wz",
                          "Opis:80", "/wz#0"], cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    assert not out["errors"], out
    assert out["savedDragged"].get("widths") or out["savedDragged"].get("flex"), out   # przeciagniecie zapisane
    saved = c.get("/ustawienia/kolumny", params={"t": "/wz#0"}).json()
    assert not (saved or {}).get("widths") and not (saved or {}).get("flex"), saved
    assert out["reload"]["table"] == out["start"]["table"], out


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_operator_panel_tables_fit_window(live_app, tmp_path):
    """Panel Sygnavo (wlasciciel 5.12.2026: tabele zawsze na szerokosc okna, wszedzie): lista klientow, rejestracje,
    Twoje firmy i strona klienta przy 1024/1280/1920 px i na telefonie, ze zwykla i najwieksza wielkoscia liter:
    strona nie przewija sie w bok, tabela nie wychodzi poza karte, kwoty i statusy nie sa uciete."""
    import datetime as dt

    import sqlalchemy as sa

    base, c = live_app
    from sqlalchemy.orm import Session

    from app.models import Company, Organisation, Signup

    eng = sa.create_engine(f"sqlite:///{tmp_path / 'w.db'}")
    now = dt.datetime.now(dt.UTC).replace(tzinfo=None)
    with Session(eng) as db:
        for o in db.scalars(sa.select(Organisation)):
            o.plan = "wewnetrzny"
        for i, (name, plan, extra) in enumerate([
                ("Bardzo Długa Nazwa Firmy Handlowo-Usługowej Spółka z ograniczoną odpowiedzialnością Sp.k.", "handel", "paid"),
                ("Kwiaciarnia Żaneta", "start", "trial"), ("Auto Komis Nowak", "firma", ""), ("Biuro Łucja", "firma", "free")]):
            o = Organisation(name=name, plan=plan, status="active", features={"paid": "auta,api,bank", "free": "bez_oplat"}.get(extra, ""),
                             trial_ends_at=now + dt.timedelta(days=9) if extra == "trial" else None,
                             chosen_plan="biznes" if extra == "trial" else "", billing_period="miesiac",
                             paid_until=dt.date.today() + dt.timedelta(days=20) if extra == "paid" else None)
            db.add(o)
            db.flush()
            db.add(Company(organisation_id=o.id, short_name=name[:20], name=name.upper(), nip=f"52523440{70 + i}"))
            if extra == "paid":
                big = o.id
        db.add(Signup(email="bardzo.dlugi.adres.email.kontaktowy@przyklad-firmy-handlowej.pl", nonce="z" * 32,
                      password_hash="x", mail_pending=False, expires_at=now + dt.timedelta(days=7),
                      data_json='{"name": "Piekarnia Złoty Kłos i Wspólnicy Spółka Jawna z Gdańska", "nip": "5260250995", '
                                '"person": "Anna Maria Kowalska-Wiśniewska", "plan": "firma"}'))
        db.commit()
    res = subprocess.run(["node", str(ROOT / "tests" / "js" / "operator_width.js"), base,
                          f"/operator,/operator/klient/{big},/operator/klient/1"],
                         cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=300)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    assert len(out) == 4 * 2 * 3
    bad = []
    for m in out:
        if m["page"] > 0 or not m["tables"]:           # strona nie przewija sie w bok
            bad.append((m["path"], m["size"], m["fs"], "strona", m["page"]))
        for t in m["tables"]:
            # tabela miesci sie w karcie, karta sie nie przewija, kwoty/daty/statusy nie sa uciete
            if t["table"] > t["card"] + 1 or t["scroll"] > 0 or t["truncated"]:
                bad.append((m["path"], m["size"], m["fs"], t))
    assert not bad, json.dumps(bad, ensure_ascii=False)
