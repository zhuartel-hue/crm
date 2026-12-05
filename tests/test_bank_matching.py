"""Dopasowanie wplat z banku na przykladach z produkcji (audyt 30.11.2026): przelew na kilka faktur, skrocone numery,
numer faktury juz zaplaconej, wplata od innego klienta z ta sama kwota, przeliczenie starych propozycji."""
from decimal import Decimal

from sqlalchemy import select

from test_app import _new_invoice
from test_bank import _file, _op, _set_account


def test_title_refs_real_titles():
    from app.bank.service import invoice_key, title_refs

    assert title_refs("Faktura 2026/10/003,004 TRANSFER-IN") == {(2026, 10, 3), (2026, 10, 4)}
    assert title_refs("Faktura 2026/11/004,003") == {(2026, 11, 3), (2026, 11, 4)}
    assert title_refs("F.2026/09/057,2026/10/028PŁ.DZIEL.") == {(2026, 9, 57), (2026, 10, 28)}
    assert title_refs("FAKTURA 10,11/09/2026") == {(2026, 9, 10), (2026, 9, 11)}
    assert title_refs("F-a:2026/09/07") == {(2026, 9, 7)}
    assert title_refs("fakt.26/10/029 usluga sereisowa") == {(2026, 10, 29)}
    assert title_refs("PRZELEWFAKT NR2026./07/034") == {(2026, 7, 34)}
    assert (2026, 9, 39) in title_refs("/NIP/5551859956/TXT/2026/09/039")
    assert title_refs("2026/09/0082026/09/008 FZP /2026/10027") == {(2026, 9, 8)}
    # Daty z kropkami i numery KSeF to nie numery faktur
    assert title_refs("2026/08/042 Z DNIA 20.08.2026") == {(2026, 8, 42)}
    assert title_refs("fra 5551859956-20261101-315FAA00000C-C0") == set()
    # Numer KSeF sklejony z numerem faktury (Uniwersytet Lodzki, Powiat Chojnicki)
    assert title_refs("5551859956-20261101-315FAA000008-A62026/11/006 FZP /2026/13117") == {(2026, 11, 6)}
    assert title_refs("5551859956-20261006-911CC7800000-DA2026/10/032") == {(2026, 10, 32)}
    assert invoice_key("2026/09/032") == (2026, 9, 32)
    assert invoice_key("FV/4/01/2027") == (2027, 1, 4)
    assert invoice_key("PRO/2026/1") is None


def _import(client, ops):
    r = client.post("/bank/import", files=[("files", ("wyciag.txt", _file(ops), "text/plain"))],
                    follow_redirects=False)
    assert r.status_code == 303


def _state():
    from app.db import SessionLocal
    from app.models import BankTransaction, Invoice

    with SessionLocal() as db:
        txs = {t.bank_ref: (t.state, t.invoice_id, [(a.invoice_id, a.amount) for a in t.extra])
               for t in db.scalars(select(BankTransaction))}
        paid = {i.id: i.paid for i in db.scalars(select(Invoice))}
    return txs, paid


def test_one_transfer_for_two_invoices_and_undo(client):
    _set_account()
    a = _new_invoice(client, "vat", item_price=["246,00"], buyer_name="Gospodarstwo Rolne Andrzej Krefft")  # FV/1/01/2027
    b = _new_invoice(client, "vat", item_price=["467,40"], buyer_name="Gospodarstwo Rolne Andrzej Krefft")  # FV/2/01/2027
    _import(client, [_op("270115", "713,40", "C", "150", "Faktura 2,1/01/2027", "KREFFT ANDRZEJ I JOLANTA",
                         opno="0000000000000011")])
    txs, paid = _state()
    state, first, extra = txs["0000000000000011"]
    assert state == "auto" and paid[a] == Decimal("246.00") and paid[b] == Decimal("467.40")
    assert first == a and extra == [(b, Decimal("467.40"))]
    assert "Wpłaty z banku" in client.get(f"/faktury/{b}").text
    assert "FV/2/01/2027" in client.get("/bank?pokaz=wszystkie").text

    from app.db import SessionLocal
    from app.models import BankTransaction

    with SessionLocal() as db:
        tx_id = db.scalar(select(BankTransaction.id))
    client.post(f"/bank/{tx_id}/cofnij")
    txs, paid = _state()
    assert txs["0000000000000011"] == ("none", None, []) and paid[a] == 0 and paid[b] == 0


def test_transfer_for_two_invoices_one_already_paid(client):
    _set_account()
    a = _new_invoice(client, "vat", item_price=["246,00"], buyer_name="Gospodarstwo Rolne Andrzej Krefft", paid="246,00")
    b = _new_invoice(client, "vat", item_price=["467,40"], buyer_name="Gospodarstwo Rolne Andrzej Krefft")
    _import(client, [_op("270115", "713,40", "C", "150", "Faktura 1,2/01/2027", "KREFFT ANDRZEJ I JOLANTA",
                         opno="0000000000000012")])
    txs, paid = _state()
    assert txs["0000000000000012"][:2] == ("auto", b) and paid[b] == Decimal("467.40") and paid[a] == Decimal("246.00")


def test_title_with_paid_invoice_does_not_suggest_other_buyer(client):
    _set_account()
    paid_inv = _new_invoice(client, "vat", item_price=["369,00"], buyer_name="Adler Grzegorz", paid="369,00")
    temis = _new_invoice(client, "vat", item_price=["369,00"], buyer_name="TEMIS Sp. z o.o.")
    wodnik = _new_invoice(client, "vat", item_price=["123,00"], buyer_name="WODNIK Janusz Kuć", paid="123,00")
    _import(client, [
        # numer faktury juz zaplaconej (ADLER) i ta sama kwota co faktura TEMIS: bez propozycji
        _op("270115", "369,00", "C", "150", "FV/1/01/2027", "FIRMA HANDLOWO-USLUGOWA ADLER GRZEG", opno="0000000000000021"),
        # wplata od innego naszego klienta (Wodnik), bez numeru, kwota jak TEMIS: bez propozycji
        _op("270116", "369,00", "C", "150", "Zaplata za internet pazdziernik listopad grudzien", "WODNIK KUC JANUSZ",
            opno="0000000000000022"),
        # nieznany nadawca, ta sama kwota: zostaje propozycja
        _op("270116", "369,00", "C", "150", "przelew", "KTOS INNY", opno="0000000000000023"),
    ])
    txs, paid = _state()
    # numer faktury juz zaplaconej i ta sama kwota: przypieta informacyjnie, bez ksiegowania i poza lista
    assert txs["0000000000000021"][:2] == ("settled", paid_inv) and paid[paid_inv] == Decimal("369.00")
    assert txs["0000000000000022"][:2] == ("none", None)
    assert txs["0000000000000023"][:2] == ("suggested", temis)
    assert paid[temis] == 0 and wodnik and paid_inv


def test_short_number_needs_amount_or_buyer(client):
    _set_account()
    a = _new_invoice(client, "vat", item_price=["141,45"], buyer_name="AUTO-ROJAN S.C.")  # FV/1/01/2027
    c = _new_invoice(client, "vat", item_price=["890,91"], buyer_name="Jan Kowalski")  # FV/2/01/2027
    _import(client, [
        _op("270115", "141,45", "C", "150", "F-a:2027/01/1", "AUTO-ROJAN S.C. J.R.B.", opno="0000000000000031"),
        # obcy numer "KFV/0002/01/2027" z inna kwota i innym nadawca: nie ksiegujemy na FV/2/01/2027
        _op("270115", "500,00", "C", "150", "KFV/0002/01/2027", "OCHRONADOMU SP Z O.O.", opno="0000000000000032"),
    ])
    txs, paid = _state()
    assert txs["0000000000000031"][:2] == ("auto", a) and paid[a] == Decimal("141.45")
    assert txs["0000000000000032"][:2] == ("none", None) and paid[c] == 0


def test_rematch_clears_wrong_suggestion(client):
    _set_account()
    paid_inv = _new_invoice(client, "vat", item_price=["430,50"], buyer_name="RAFMAR2 Sp. z o.o.", paid="430,50")
    other = _new_invoice(client, "vat", item_price=["430,50"], buyer_name="Nck Grupa Sp. z o.o.")
    _import(client, [_op("270115", "430,50", "C", "150", "Faktura nr FV/1/01/2027", "RAFMAR2 SPOLKA Z OGRANICZONA",
                         opno="0000000000000041")])
    from app.bank import service
    from app.db import SessionLocal
    from app.models import BankTransaction, Company

    with SessionLocal() as db:  # stan jak na produkcji: stara, bledna propozycja
        tx = db.scalar(select(BankTransaction))
        tx.state, tx.invoice_id = "suggested", other
        db.commit()
        service.rematch(db, "test", db.get(Company, 1).id)
        db.commit()
    txs, paid = _state()
    assert txs["0000000000000041"][:2] == ("settled", paid_inv) and paid[paid_inv] == Decimal("430.50")
    assert paid[other] == 0


def test_subscription_without_number_goes_to_invoice_of_payment_month(client):
    """TARTAK: co miesiac 123 zl z tytulem "FAK VAT", kilka otwartych faktur tego nabywcy na te sama kwote.
    Wplaty jak z PSD2 (nazwa nadawcy ucieta do "PRZEDSIĘBIORSTWO PRODUKCYJNO")."""
    import datetime as dt

    from app.bank import service
    from app.db import SessionLocal
    from app.models import Company

    _set_account()
    name = 'PRZEDSIĘBIORSTWO PRODUKCYJNO HANDLOWE "TARTAK" TERESA NOWAK'
    jan, feb, mar = (_new_invoice(client, "vat", buyer_name=name, buyer_nip="8431203835", issue_date=d, sale_date=d)
                     for d in ("2027-01-01", "2027-02-01", "2027-03-01"))
    other = _new_invoice(client, "vat", buyer_name="Jan Kowalski", issue_date="2027-02-01", sale_date="2027-02-01")

    def row(ref, day, title):
        return {"fingerprint": ref, "bank_ref": ref, "booking_date": day, "amount": Decimal("123.00"),
                "title": title, "counterparty": "PRZEDSIĘBIORSTWO PRODUKCYJNO"}

    with SessionLocal() as db:
        service.store(db, "test", db.get(Company, 1), [
            row("tartak-02", dt.date(2027, 2, 3), "FAK VAT 01,2027"),
            # kwiecien: brak faktury z tego miesiaca, tylko propozycja najstarszej otwartej z ostatnich 90 dni
            row("tartak-04", dt.date(2027, 4, 5), "FAK VAT"),
            # rok pozniej: otwarte faktury sprzed ponad 90 dni, bez propozycji
            row("tartak-old", dt.date(2028, 4, 5), "FAK VAT"),
        ], "test")
        db.commit()
    txs, paid = _state()
    assert txs["tartak-02"][:2] == ("auto", feb) and paid[feb] == Decimal("123.00")
    assert txs["tartak-04"][:2] == ("suggested", mar) and paid[jan] == 0
    assert txs["tartak-old"][:2] == ("none", None)
    assert paid[mar] == 0 and paid[other] == 0


def test_own_transfers_and_platform_payouts_leave_review_list(client):
    """Przelew z wlasnego rachunku / od samej firmy i wyplaty z platform nie czekaja "do sprawdzenia"."""
    import datetime as dt

    from app.bank import service
    from app.db import SessionLocal
    from app.models import Company

    _set_account()
    paid_inv = _new_invoice(client, "vat", item_price=["339,48"], buyer_name="Muzeum Testowe", paid="339,48")
    with SessionLocal() as db:
        company = db.get(Company, 1)
        own_name, own_acc = company.name, company.bank_account
        number = db.get(__import__("app.models", fromlist=["Invoice"]).Invoice, paid_inv).number

    def row(ref, name, title, amount="100.00", acc=""):
        return {"fingerprint": ref, "bank_ref": ref, "booking_date": dt.date.today(), "amount": Decimal(amount),
                "title": title, "counterparty": name, "counterparty_account": acc}

    with SessionLocal() as db:
        service.store(db, "test", db.get(Company, 1), [
            row("own-acc", "KTOKOLWIEK", "przelew VAT", acc="PL" + own_acc.replace(" ", "")),
            row("own-name", own_name.upper(), "P 79101808293 26M10 VAT-70"),
            row("allegro", "ALLEGRO FINANCE SP. Z O.O.", "Wyplata Allegro Finance"),
            row("p24", "PAYPRO SPÓŁKA AKCYJNA UL. PASTEL", "Przelewy24 zwrot"),
            row("berlin", "BERLINER HANDEL SP Z O O", "przelew"),  # nie platforma ("erli" w srodku slowa)
            row("paid", "MUZEUM TESTOWE", f"{number} Z DNIA 20.11.2026", amount="339.48"),
        ], "test")
        db.commit()
    txs, paid = _state()
    assert txs["own-acc"][0] == "own" and txs["own-name"][0] == "own"
    assert txs["allegro"][0] == "payout" and txs["p24"][0] == "payout"
    assert txs["berlin"][0] == "none"
    assert txs["paid"][:2] == ("settled", paid_inv) and paid[paid_inv] == Decimal("339.48")
    page = client.get("/bank").text
    assert "BERLINER" in page and "ALLEGRO FINANCE" not in page and "Do sprawdzenia <span>(<span class=\"cnt\">1</span>)" in page
    assert "ALLEGRO FINANCE" in client.get("/bank?pokaz=inne").text
    assert "Wpłaty z banku" not in client.get(f"/faktury/{paid_inv}").text  # bez podwojnej wplaty na fakturze

    # "To wpłata klienta": wraca do sprawdzenia i program juz jej nie przestawia
    from app.models import BankTransaction

    with SessionLocal() as db:
        tx_id = db.scalar(select(BankTransaction.id).where(BankTransaction.bank_ref == "allegro"))
    client.post(f"/bank/{tx_id}/cofnij")
    with SessionLocal() as db:
        service.rematch(db, "test", 1)
        db.commit()
    txs, _ = _state()
    assert txs["allegro"][0] == "check"
    assert "Do sprawdzenia <span>(<span class=\"cnt\">2</span>)" in client.get("/bank").text


def test_to_client_click_keeps_row_with_undo_in_browser(tmp_path):
    """Wlasne i platformy → "To wpłata klienta": wiersz zostaje na ekranie z opisem i Cofnij, liczniki sie zmieniaja,
    Cofnij przywraca wyplate z platformy, a z "Do sprawdzenia" mozna oznaczyc wplate z powrotem."""
    import json
    import os
    import socket
    import subprocess
    import sys
    import time
    from pathlib import Path

    import httpx
    import pytest

    from tests.test_bank import _file, _op
    from tests.test_list_width import _node_playwright

    if not _node_playwright():
        pytest.skip("brak node + playwright")
    root = Path(__file__).parent.parent
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path / 'b.db'}", ADMIN_PASSWORD="test-haslo")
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
        ops = [_op("270115", "2517,51", "C", "150", "Wyplata Allegro Finance", "ALLEGRO FINANCE SP Z O O",
                   opno="0000000000000061"),
               _op("270116", "99,00", "C", "150", "przelew", "JAN NIEZNANY", opno="0000000000000062")]
        r = c.post("/bank/import", files=[("files", ("w.txt", _file(ops), "text/plain"))])
        assert r.status_code in (200, 303)
        shot = tmp_path / "po-kliknieciu.png"
        res = subprocess.run(["node", str(root / "tests" / "js" / "bank_to_client.js"), base, "test-haslo", "1280",
                              str(shot)], cwd=root / "tests" / "js", capture_output=True, text=True, timeout=120)
        assert res.returncode == 0, res.stderr
        out = json.loads(res.stdout)
    finally:
        srv.terminate()
        srv.wait(10)
    assert not out["errors"], out["errors"]
    st = out["start"]
    assert st["review"] == 1 and st["other"] == 1 and len(st["rows"]) == 1 and st["rows"][0]["toClient"], st
    a = out["afterClick"]  # wiersz zostaje, podswietlony, z opisem i Cofnij; liczniki 2 / 0; komunikat
    assert "pokaz=inne" in a["url"] and len(a["rows"]) == 1, a
    row = a["rows"][0]
    assert row["visible"] and row["hl"] and "Przeniesione do „Do sprawdzenia”" in row["text"] and row["undo"], row
    assert a["review"] == 2 and a["other"] == 0 and a["flash"], a
    u = out["afterUndo"]  # Cofnij: z powrotem wyplata z platformy
    assert u["review"] == 1 and u["other"] == 1 and u["rows"][0]["state"] == "payout", u
    assert u["rows"][0]["text"].count("wypłata z platformy") == 1, u  # stan pokazany raz, nie dwa razy
    rv = out["review"]  # w "Do sprawdzenia" sa przyciski oznaczenia
    assert rv["review"] == 2 and any(r["state"] == "check" and r["markOwn"] for r in rv["rows"]), rv
    m = out["afterMark"]  # oznaczenie z "Do sprawdzenia": wiersz zostaje z nowym stanem, licznik spada
    assert m["review"] == 1 and m["other"] == 1, m
    assert any(r["state"] == "payout" and r["hl"] and "Oznaczono: wypłata z platformy" in r["text"] for r in m["rows"]), m
    k = out["backSameTab"]  # klikniete w "Do sprawdzenia": ta sama zakladka, wynik przy wierszu z Cofnij
    assert "pokaz=do-sprawdzenia" in k["url"] and k["review"] == 2, k
    assert any(r["state"] == "check" and r["hl"] and "Przeniesione do" in r["text"] and r["undo"] for r in k["rows"]), k
    mob = out["mobile"]  # telefon: karta, nic poza ekranem
    assert mob["pageW"] <= mob["vw"] and mob["tblScroll"] <= mob["tblW"] + 1 and not mob["outside"] and mob["n"], mob
