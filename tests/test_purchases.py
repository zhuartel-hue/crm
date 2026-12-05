"""Faktury kosztowe pobierane z KSeF (klient KSeF podmieniony)."""
import datetime as dt

from test_app import _new_invoice


class FakeKsef:
    pages = []
    xmls = {}
    queries = []

    def __init__(self, env, nip, cred):
        self.nip = nip

    def query_received(self, date_from, date_to=None, page_offset=0, page_size=100):
        self.queries.append((date_from, date_to, page_offset))
        return self.pages.pop(0) if self.pages else {"hasMore": False, "isTruncated": False, "invoices": []}

    def download(self, num):
        return self.xmls[num]


def _meta(num, stored, gross="1230.00", nip="5551859956", name="Margot"):
    return {"ksefNumber": num, "invoiceNumber": f"FV/{num[-3:]}", "issueDate": "2026-11-20",
            "permanentStorageDate": stored, "seller": {"nip": nip, "name": name},
            "buyer": {"identifier": {"type": "Nip", "value": "5552144076"}},
            "netAmount": 1000.0, "vatAmount": 230.0, "grossAmount": float(gross), "currency": "PLN",
            "invoiceType": "Vat"}


def test_fetch_and_verify_purchase_invoices(client, monkeypatch):
    from app.db import SessionLocal
    from app.ksef import service
    from app.ksef import purchases
    from app.models import Company, Invoice, PurchaseInvoice

    # Prawdziwy XML FA(3) z faktury Margot, jako koszt dla firmy 2.
    inv_id = _new_invoice(client, "vat", due_date="2026-12-31", item_name=["Wtyk RJ45"], item_price=["1230,00"])
    with SessionLocal() as db:
        xml = service.preview_xml(db.get(Invoice, inv_id))
        c2 = db.get(Company, 2)
        c2.ksef_env, c2.ksef_auth = "test", "token"
        from app import secretbox
        c2.ksef_token_enc = secretbox.seal("tok")
        db.commit()
    FakeKsef.xmls = {"5551859956-20261120-AAA111-01": xml, "5551859956-20261121-BBB222-02": xml}
    FakeKsef.pages = [
        {"hasMore": True, "isTruncated": False, "invoices": [_meta("5551859956-20261120-AAA111-01", "2026-11-20T10:00:00Z")]},
        {"hasMore": False, "isTruncated": False, "invoices": [_meta("5551859956-20261121-BBB222-02", "2026-11-21T10:00:00Z")]},
    ]
    FakeKsef.queries = []
    monkeypatch.setattr(service, "client_factory", FakeKsef)
    client.post("/firma/2")
    page = client.get("/koszty").text
    assert "Pobierz z KSeF" in page and "Od dnia" in page
    r = client.post("/koszty/pobierz", data={"since": "2026-11-01"})
    assert "Pobrano z KSeF 2 nowych" in r.text
    assert [q[2] for q in FakeKsef.queries] == [0, 1]
    assert FakeKsef.queries[0][0].startswith("2026-10-31T23:00:00")  # polnoc w Warszawie
    with SessionLocal() as db:
        rows = db.query(PurchaseInvoice).order_by(PurchaseInvoice.id).all()
        assert len(rows) == 2 and rows[0].company_id == 2 and rows[0].status == "new"
        assert rows[0].seller_name == "Margot" and rows[0].due_date == dt.date(2026, 12, 31)
        assert rows[0].contractor_id is None or rows[0].contractor_id
        assert db.get(Company, 2).ksef_purchase_cursor == "2026-11-21T10:00:00Z"
        pid = rows[0].id
    page = client.get("/koszty").text
    assert "do weryfikacji" in page and "1\xa0230,00" in page
    view = client.get(f"/koszty/{pid}").text
    assert "31.12.2026" in view and f"/koszty/{pid}/podglad" in view and "Zweryfikuj" in view
    prev = client.get(f"/koszty/{pid}/podglad").text
    assert "Wtyk RJ45" in prev and "5551859956-20261120-AAA111-01" in prev and "Nabywca" in prev
    # weryfikacja i zaplata
    client.post(f"/koszty/{pid}", data={"action": "accepted"})
    r = client.post(f"/koszty/{pid}", data={"action": "paid", "paid_at": "2026-11-25"})
    assert "zweryfikowana" in r.text and "zapłacona 25.11.2026" in r.text
    assert client.get(f"/koszty/{pid}/xml").content.startswith(b"<?xml")
    assert "AAA111" not in client.get("/koszty?status=nieoplacone").text
    # reczne odhaczenie z listy (kolumny KSeF i Zapłacona)
    page = client.get("/koszty?status=all").text
    assert "W KSeF: 5551859956-20261120-AAA111-01" in page and "/zaplacona" in page
    r = client.post(f"/koszty/{pid}/zaplacona", data={"paid": "0", "back": "/koszty?status=nieoplacone"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/koszty?status=nieoplacone"
    with SessionLocal() as db:
        assert db.get(PurchaseInvoice, pid).paid_at is None
    client.post(f"/koszty/{pid}/zaplacona", data={"paid": "1", "back": "https://zly.example"})
    with SessionLocal() as db:
        assert db.get(PurchaseInvoice, pid).paid_at == dt.date.today()
    # ponowne pobranie: od kursora, bez dubli
    FakeKsef.pages = [{"hasMore": False, "isTruncated": False,
                       "invoices": [_meta("5551859956-20261121-BBB222-02", "2026-11-21T10:00:00Z")]}]
    FakeKsef.queries = []
    assert "Brak nowych" in client.post("/koszty/pobierz").text
    assert FakeKsef.queries[0][0] == "2026-11-21T10:00:00.000Z"
    # firma 1 nie widzi kosztow firmy 2
    client.post("/firma/1")
    assert client.get(f"/koszty/{pid}").status_code == 404
    assert "KSeF jest wyłączony" in client.get("/koszty").text
    # tlo: pobiera tylko dla firm z wlaczonym KSeF
    with SessionLocal() as db:
        purchases.fetch_all(db)


def test_fetch_keeps_progress_after_ksef_429(client, monkeypatch):
    """Blad z 2.12.2026 (Margot): KSeF odrzucil pobieranie limitem 8 zadan/s (HTTP 429), program cofal wszystko
    i nie zapisywal kursora, wiec kazda proba powtarzala to samo. Pobrane faktury maja zostac, kursor za nimi,
    a "Od dnia" przyjmuje date z kalendarza Sygnavo (dd.mm.rrrr)."""
    from app.db import SessionLocal
    from app.ksef import purchases, service
    from app.ksef.client import KsefError
    from app.models import Company, Invoice, PurchaseInvoice

    inv_id = _new_invoice(client, "vat", due_date="2026-12-31", item_name=["Kabel"], item_price=["123,00"])
    with SessionLocal() as db:
        xml = service.preview_xml(db.get(Invoice, inv_id))
        c2 = db.get(Company, 2)
        c2.ksef_env, c2.ksef_auth = "test", "token"
        from app import secretbox
        c2.ksef_token_enc = secretbox.seal("tok")
        c2.ksef_purchase_cursor = ""
        db.commit()

    class Limited(FakeKsef):
        def download(self, num):
            if num.endswith("-02"):
                raise KsefError("KSeF HTTP 429: Too Many Requests", 429)
            return xml

    Limited.pages = [{"hasMore": False, "isTruncated": False, "invoices": [
        _meta("5551859956-20261126-CCC111-01", "2026-11-26T10:00:00Z"),
        _meta("5551859956-20261127-DDD222-02", "2026-11-27T10:00:00Z")]}]
    Limited.queries = []
    monkeypatch.setattr(service, "client_factory", Limited)
    client.post("/firma/2")
    assert 'name="since" data-datepick' in client.get("/koszty").text   # kalendarz Sygnavo, nie systemowy
    r = client.post("/koszty/pobierz", data={"since": "25.11.2026"})
    assert "Zapisano 1 pobranych" in r.text
    assert Limited.queries[0][0].startswith("2026-11-24T23:00:00")  # 25.11 o polnocy w Warszawie
    with SessionLocal() as db:
        c2 = db.get(Company, 2)
        nums = set(db.scalars(PurchaseInvoice.__table__.select().with_only_columns(PurchaseInvoice.ksef_number)
                              .where(PurchaseInvoice.company_id == 2)))
        assert "5551859956-20261126-CCC111-01" in nums and "5551859956-20261127-DDD222-02" not in nums
        assert c2.ksef_purchase_cursor == "2026-11-26T10:00:00Z" and "429" in c2.ksef_purchase_error


def test_ksef_client_waits_and_retries_on_429():
    import httpx

    from app.ksef.client import KsefClient

    calls = []

    def handler(request):
        calls.append(request.url.path)
        if len(calls) < 3:
            return httpx.Response(429, headers={"Retry-After": "2"}, json={"status": {"code": 429}})
        return httpx.Response(200, json={"ok": True})

    kc = KsefClient("test", "5551859956", "tok", http=httpx.Client(base_url="https://x", transport=httpx.MockTransport(handler)))
    slept = []
    kc.sleep = slept.append
    assert kc._call("GET", "/a") == {"ok": True}
    assert len(calls) == 3 and slept.count(2.0) == 2       # dwa razy czekal tyle, ile kazal KSeF
    assert all(s <= 0.5 for s in slept if s != 2.0)        # odstep miedzy zadaniami najwyzej 0,5 s


def test_verify_from_list_preview(client):
    """Wlasciciel 2.12.2026: klik w "do weryfikacji" na liscie kosztow otwiera podglad calej faktury
    z przyciskiem Zweryfikuj; po weryfikacji zostajemy na liscie."""
    import datetime as dt
    from decimal import Decimal

    from app.db import SessionLocal
    from app.models import PurchaseInvoice

    with SessionLocal() as db:
        p = PurchaseInvoice(company_id=1, ksef_number="X-PV-1", invoice_number="A037110029/26", seller_name="JAS-FBG",
                            seller_nip="6330003565", gross=Decimal("319.80"), issue_date=dt.date(2026, 11, 19),
                            xml="<Faktura/>")
        db.add(p)
        db.commit()
        pid = p.id
    page = client.get("/koszty?status=new").text
    assert f'data-id="{pid}"' in page and "pv-open" in page and f'data-src="/koszty/{pid}/podglad"' in page
    assert 'id="pv"' in page and 'value="accepted"' in page
    r = client.post(f"/koszty/{pid}", data={"action": "accepted", "back": "/koszty?status=new"}, follow_redirects=False)
    assert r.status_code in (302, 303) and r.headers["location"] == "/koszty?status=new"
    with SessionLocal() as db:
        assert db.get(PurchaseInvoice, pid).status == "accepted"
    # obcy adres powrotu jest ignorowany
    r = client.post(f"/koszty/{pid}", data={"action": "rejected", "back": "https://zly.pl"}, follow_redirects=False)
    assert r.headers["location"] == f"/koszty/{pid}"


def test_cost_previews_can_be_framed_by_sygnavo(client):
    """Blad z 2.12.2026: podglad faktury kosztowej (karta i okno weryfikacji) byl pusty, bo wszystkie odpowiedzi
    mialy X-Frame-Options: DENY. Adresy pokazywane w ramce maja SAMEORIGIN; reszta stron zostaje DENY."""
    import datetime as dt
    from decimal import Decimal

    from app.db import SessionLocal
    from app.models import PurchaseInvoice

    with SessionLocal() as db:
        p = PurchaseInvoice(company_id=1, ksef_number="X-FR-1", invoice_number="FR/1", seller_name="Hurt",
                            gross=Decimal("10.00"), issue_date=dt.date(2026, 11, 19), xml="<Faktura/>")
        db.add(p)
        db.commit()
        pid = p.id
    r = client.get(f"/koszty/{pid}/podglad")
    assert r.status_code == 200 and r.headers["x-frame-options"] == "SAMEORIGIN"
    assert "frame-ancestors 'self'" in r.headers["content-security-policy"]
    r = client.post(f"/koszty/{pid}/pliki", files={"files": ("skan.png", b"\x89PNG\r\n\x1a\nxx", "image/png")})
    with SessionLocal() as db:
        fid = db.get(PurchaseInvoice, pid).files[0].id
    r = client.get(f"/koszty/{pid}/pliki/{fid}")
    assert r.headers["x-frame-options"] == "SAMEORIGIN" and "frame-ancestors 'self'" in r.headers["content-security-policy"]
    assert client.get("/koszty").headers["x-frame-options"] == "DENY"   # zwykle strony dalej nie do osadzenia


def test_verify_from_preview_shows_result_on_screen(tmp_path):
    """Wlasciciel 2.12.2026 11:27: "naciskam zweryfikuj ale nic sie nie zmienia". Zapis dzialal, ale wiersz znikal
    i na jego miejsce wskakiwala nastepna faktura. Prawdziwa przegladarka: po kliknieciu wiersz zostaje z zielonym
    "zweryfikowana", liczniki sie zmieniaja, jest komunikat z Cofnij, "Zweryfikuj i następna" otwiera kolejna."""
    import json
    import os
    import socket
    import subprocess
    import sys
    import time
    from pathlib import Path

    import httpx
    import pytest

    from tests.test_list_width import _node_playwright

    if not _node_playwright():
        pytest.skip("brak node + playwright")
    root = Path(__file__).parent.parent
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path / 'v.db'}", ADMIN_PASSWORD="test-haslo")
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)], cwd=root, env=env,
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
        for n in ("FV 1/2026", "FV 2/2026", "FV 3/2026"):
            r = c.post("/koszty/nowa", data={"invoice_number": n, "seller_name": "Dostawca", "issue_date": "2026-11-25",
                                             "gross": "123,00", "currency": "PLN"})
            assert r.status_code in (200, 303)
        shot = tmp_path / "po-kliknieciu.png"
        res = subprocess.run(["node", str(root / "tests" / "js" / "cost_verify.js"), base, "test-haslo", "1280", str(shot)],
                             cwd=root / "tests" / "js", capture_output=True, text=True, timeout=120)
        assert res.returncode == 0, res.stderr
        out = json.loads(res.stdout)
    finally:
        srv.terminate()
        srv.wait(10)
    assert not out["errors"], out["errors"]
    st = out["start"]
    assert st["n"] == 3 and st["acc"] == 0 and len(st["rows"]) == 3
    assert out["opened"]["dialog"]
    first = out["opened"]["title"]
    a = out["afterNext"]  # "Zweryfikuj i następna": wiersz zostaje, zielony, okno pokazuje kolejna fakture
    row = next(r for r in a["rows"] if r["num"] == first)
    assert row["ok"] and "zweryfikowana" in row["status"] and not row["btn"], a
    assert row["bg"] not in ("rgba(0, 0, 0, 0)", "transparent"), row  # wiersz podswietlony
    assert len(a["rows"]) == 3 and a["n"] == 2 and a["acc"] == 1, a
    assert a["dialog"] and a["title"] != first, a
    assert a["toastVisible"] and f"Faktura {first} zweryfikowana" in a["toast"] and "Cofnij" in a["toast"], a
    b = out["afterOk"]  # zwykle "Zweryfikuj": okno sie zamyka, liczniki 1 / 2
    assert not b["dialog"] and b["n"] == 1 and b["acc"] == 2 and b["toastVisible"], b
    assert b["url"].endswith("/koszty?status=new")  # bez przeladowania
    u = out["afterUndo"]  # Cofnij: faktura znow czeka
    assert u["n"] == 2 and u["acc"] == 1 and sum(r["btn"] for r in u["rows"]) == 2 and "Cofnięto" in u["toast"], u
    j = out["afterReject"]
    assert j["n"] == 1 and j["rej"] == 1 and any(r["status"] == "odrzucona" for r in j["rows"]), j
    r = out["reload"]  # zapisane w bazie: po odswiezeniu w "do weryfikacji" zostaje jedna
    assert r["n"] == 1 and r["acc"] == 1 and r["rej"] == 1 and len(r["rows"]) == 1, r


def test_cost_card_confirms_verification_and_uses_sygnavo_date_field(client):
    """Karta kosztu: po Zweryfikuj komunikat mowi, co sie stalo; data zaplaty w polu Sygnavo (dd.mm.rrrr), nie natywne."""
    import datetime as dt
    from decimal import Decimal

    from app.db import SessionLocal
    from app.models import PurchaseInvoice

    with SessionLocal() as db:
        p = PurchaseInvoice(company_id=1, ksef_number="X-CARD-1", invoice_number="FV 77/2026", seller_name="Karta",
                            gross=Decimal("10.00"), issue_date=dt.date(2026, 11, 25), xml="")
        db.add(p)
        db.commit()
        pid = p.id
    page = client.get(f"/koszty/{pid}").text
    assert 'type="date" name="paid_at"' not in page and 'name="paid_at" data-datepick' in page
    r = client.post(f"/koszty/{pid}", data={"action": "accepted"})
    assert "Faktura FV 77/2026 zweryfikowana." in r.text
    client.post(f"/koszty/{pid}", data={"action": "paid", "paid_at": "5.11.2026"})
    with SessionLocal() as db:
        assert db.get(PurchaseInvoice, pid).paid_at == dt.date(2026, 11, 5)


def test_cost_list_shows_more_and_one_row_per_invoice(client):
    """Wlasciciel 2.12.2026: lista kosztow pokazywala najwyzej 300 faktur bez informacji (Margot ma 360).
    Teraz "Pokazano X z Y" i "Pokaż kolejne"; kazda faktura w jednym wierszu (dlugie nazwy skrocone, pelne w dymku)."""
    import datetime as dt
    from decimal import Decimal

    from app.db import SessionLocal
    from app.models import PurchaseInvoice

    with SessionLocal() as db:
        for i in range(305):
            db.add(PurchaseInvoice(company_id=1, ksef_number=f"X-MANY-{i}", invoice_number=f"FM {i}/2026",
                                   seller_name="Bardzo długa nazwa sprzedawcy spółka z ograniczoną odpowiedzialnością",
                                   gross=Decimal("1.00"), issue_date=dt.date(2026, 1, 1) + dt.timedelta(days=i % 300),
                                   status="accepted"))
        db.commit()
    page = client.get("/koszty").text
    assert 'class="one-line koszty-rows"' in page and 'td class="cut' in page
    assert "Pokazano 300 z " in page and "ile=600" in page
    more = client.get("/koszty?ile=600").text
    assert "Pokazano" not in more and more.count('class="cut cut-title"') >= 305
