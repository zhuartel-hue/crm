"""Faktury cykliczne: harmonogram, tworzenie szkicu / wystawienie / wysylka mailem."""
import datetime as dt

from test_app import _new_invoice
from test_mail import FakeSmtp, _account, fake_mail  # noqa: F401


def test_schedule_math():
    from app import recurring
    assert recurring.add_months(dt.date(2027, 1, 31), 1, 0) == dt.date(2027, 2, 28)
    assert recurring.add_months(dt.date(2027, 11, 15), 3, 15) == dt.date(2028, 2, 15)
    assert recurring.first_date(dt.date(2027, 3, 20), 10) == dt.date(2027, 4, 10)
    assert recurring.first_date(dt.date(2027, 3, 5), 10) == dt.date(2027, 3, 10)
    assert recurring.fill("Abonament za {miesiac} ({okres})", dt.date(2027, 3, 1)) == "Abonament za marzec 2027 (03/2027)"


def _form(**kw):
    data = {"name": "Serwis X", "contractor_id": "", "buyer_nip": "", "recipient_name": "Firma X",
            "recipient_address": "ul. Krótka 1\n89-600 Chojnice", "interval_months": "1", "day_of_month": "10",
            "next_date": "2026-10-10", "end_date": "", "due_days": "14", "payment_method": "transfer", "mode": "draft",
            "email_to": "", "template_id": "", "active": "1", "invoicing": "1", "prices_gross": "",
            "item_name": ["Abonament za {miesiac}"], "item_qty": ["1"], "item_unit": ["mc"], "item_price": ["100,00"],
            "item_rate": ["23"], "item_product": [""], "notes": "Okres {okres}"}
    data.update(kw)
    return data


def test_recurring_draft_and_catch_up(client):
    r = client.post("/umowy/nowa", data=_form(), follow_redirects=False)
    assert r.status_code == 303, r.text
    rid = int(r.headers["location"].rsplit("/", 1)[1])
    page = client.get(f"/umowy/{rid}").text
    assert "Podgląd faktury" in page and "2026-10-10" in page and "Najbliższe terminy" not in page
    assert "Serwis X" in client.get("/umowy").text
    from app import recurring
    from app.db import SessionLocal
    from app.models import Invoice, RecurringInvoice
    with SessionLocal() as db:
        made = recurring.run_due(db, today=dt.date(2026, 11, 25))
        assert made == 2  # pazdziernik i listopad
        invs = db.query(Invoice).filter_by(recurring_id=rid).order_by(Invoice.sale_date).all()
        assert [i.status for i in invs] == ["draft", "draft"]
        assert invs[0].items[0].name == "Abonament za październik 2026" and invs[0].notes == "Okres 10/2026"
        assert str(invs[1].total_gross) == "123.00" and invs[1].buyer_name == "Firma X"
        assert db.get(RecurringInvoice, rid).next_date == dt.date(2026, 12, 10)
        assert recurring.run_due(db, today=dt.date(2026, 11, 25)) == 0
    assert "Wystawione z tej umowy" in client.get(f"/umowy/{rid}").text
    # walidacja
    assert "podaj cenę" in client.post("/umowy/nowa", data=_form(item_price=[""])).text
    assert "adres e-mail" in client.post("/umowy/nowa", data=_form(mode="send")).text


def test_recurring_issue_and_send(client, fake_mail):  # noqa: F811
    _account(client)
    r = client.post("/umowy/nowa", data=_form(mode="send", email_to="klient@x.pl",
                                                  next_date=dt.date.today().isoformat(),
                                                  day_of_month=str(min(dt.date.today().day, 28))),
                    follow_redirects=False)
    rid = int(r.headers["location"].rsplit("/", 1)[1])
    r = client.post(f"/umowy/{rid}/teraz", follow_redirects=False)
    assert r.status_code == 303 and "/faktury/" in r.headers["location"]
    page = client.get(r.headers["location"]).text
    assert "FV/1/" in page
    msg = FakeSmtp.sent[-1]
    assert msg["To"] == "klient@x.pl" and "FV/1/" in msg["Subject"]
    assert [a.get_filename() for a in msg.iter_attachments()][0].startswith("FV-1-")


def test_recurring_from_invoice(client):
    inv = _new_invoice(client, "vat")
    assert "Powtarzaj cyklicznie" in client.get(f"/faktury/{inv}").text
    form = client.get(f"/umowy/nowa?faktura={inv}").text
    assert "Jan Kowalski – co miesiąc" in form and "Usługa" in form and "2027-02-05" in form


def test_contract_number_end_and_template(client):
    from app import recurring
    from app.db import SessionLocal
    from app.models import EmailTemplate, Invoice, RecurringInvoice
    r = client.post("/umowy/nowa", data=_form(number="7/2026", name="", signed_date="2026-09-01",
                                              start_date="2026-10-01", mail_subject="Rozliczenie {numer}",
                                              mail_body="Dzień dobry, w załączniku dokument rozliczeniowy za {miesiac}.",
                                              tpl_save="new", tpl_name="Klienci prywatni"), follow_redirects=False)
    assert r.status_code == 303, r.text
    rid = int(r.headers["location"].rsplit("/", 1)[1])
    with SessionLocal() as db:
        c = db.get(RecurringInvoice, rid)
        assert c.name == "Umowa 7/2026" and c.invoicing and c.active
        t = db.get(EmailTemplate, c.template_id)
        assert t.name == "Klienci prywatni" and "rozliczeniowy" in t.body and t.kind == "recurring"
        recurring.run_due(db, today=dt.date(2026, 10, 12))
        inv = db.query(Invoice).filter_by(recurring_id=rid).one()
        assert inv.notes.startswith("Na podstawie umowy nr 7/2026 z dnia 01.09.2026.")
    page = client.get("/umowy").text
    assert "7/2026" in page and "bezterminowo" in page
    # zakonczenie umowy: brak kolejnych faktur, znika z aktywnych
    client.post(f"/umowy/{rid}/zakoncz")
    with SessionLocal() as db:
        c = db.get(RecurringInvoice, rid)
        assert not c.active and c.end_date == dt.date.today()
        assert recurring.run_due(db, today=dt.date(2027, 5, 1)) == 0
    assert "7/2026" not in client.get("/umowy").text and "7/2026" in client.get("/umowy?status=zakonczone").text
    with SessionLocal() as db:
        assert db.get(RecurringInvoice, rid).contract_status == "expired"
    assert "7/2026" in client.get("/umowy?status=s:expired").text
    client.post(f"/umowy/{rid}/wznow")
    with SessionLocal() as db:
        c = db.get(RecurringInvoice, rid)
        assert c.active and c.end_date is None and c.next_date >= dt.date.today() and c.contract_status == "active"
    # status z listy i wlasny status w ustawieniach
    client.post(f"/umowy/{rid}/status", data={"status": "accepted", "back": "/umowy"})
    with SessionLocal() as db:
        assert db.get(RecurringInvoice, rid).contract_status == "accepted"
    assert client.post(f"/umowy/{rid}/status", data={"status": "nieznany"}).status_code == 400
    page = client.get("/ustawienia/statusy-umow").text
    assert "zaakceptowana" in page and "wygasła" in page
    page = client.get("/umowy").text
    assert "szukaj statusu" in page and "zaakceptowana" in page
    # umowa bez faktur cyklicznych: bez pozycji, nic nie tworzy
    r = client.post("/umowy/nowa", data=_form(number="8/2026", invoicing="", item_name=[""], item_price=[""]),
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    rid2 = int(r.headers["location"].rsplit("/", 1)[1])
    with SessionLocal() as db:
        recurring.run_due(db, today=dt.date(2027, 5, 1))
        assert db.query(Invoice).filter_by(recurring_id=rid2).count() == 0
    # stary adres przekierowuje
    assert client.get("/cykliczne", follow_redirects=False).headers["location"] == "/umowy"


def test_contract_files(client):
    from app.db import SessionLocal
    from app.models import ContractFile
    r = client.post("/umowy/nowa", data=_form(number="9/2026"), follow_redirects=False)
    rid = int(r.headers["location"].rsplit("/", 1)[1])
    pdf = b"%PDF-1.4 skan umowy"
    r = client.post(f"/umowy/{rid}/pliki", data={"kind": "annex", "title": "Aneks nr 1", "doc_date": "2026-10-05"},
                    files=[("files", ("aneks łódź.pdf", pdf, "application/octet-stream")),
                           ("files", ("strona2.jpg", b"\xff\xd8\xffjpeg", "image/jpeg"))], follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        fs = db.query(ContractFile).filter_by(recurring_id=rid).order_by(ContractFile.id).all()
        assert [f.content_type for f in fs] == ["application/pdf", "image/jpeg"] and fs[0].kind_label == "aneks"
        fid = fs[0].id
    page = client.get(f"/umowy/{rid}").text
    assert "Dokumenty umowy" in page and "Aneks nr 1" in page and "05.10.2026" in page
    got = client.get(f"/umowy/{rid}/pliki/{fid}")
    assert got.content == pdf and got.headers["content-disposition"].startswith("inline")
    assert client.get(f"/umowy/{rid}/pliki/{fid}?pobierz=1").headers["content-disposition"].startswith("attachment")
    # cudza firma nie widzi pliku
    client.post("/firma/2")
    assert client.get(f"/umowy/{rid}/pliki/{fid}").status_code == 404
    client.post("/firma/1")
    client.post(f"/umowy/{rid}/pliki/{fid}/usun")
    with SessionLocal() as db:
        assert db.query(ContractFile).filter_by(recurring_id=rid).count() == 1


def test_first_invoice_not_before_start(client):
    """Pierwsza faktura nie wypada przed 'Obowiazuje od'; formularz pokazuje podglad faktury zamiast listy dat."""
    form = client.get("/umowy/nowa").text
    assert "Podgląd faktury" in form and "Najbliższe terminy" not in form
    r = client.post("/umowy/nowa", data=_form(number="10/2026", start_date="2026-12-02", next_date="2026-12-01",
                                              day_of_month="1"), follow_redirects=False)
    assert r.status_code == 303, r.text
    rid = int(r.headers["location"].rsplit("/", 1)[1])
    from app.db import SessionLocal
    from app.models import RecurringInvoice
    with SessionLocal() as db:
        assert db.get(RecurringInvoice, rid).next_date == dt.date(2027, 1, 1)


def test_list_filter_paused(client):
    """Umowa trwajaca z wstrzymanymi fakturami jest w domyslnym widoku i w filtrze 'faktury wstrzymane'."""
    r = client.post("/umowy/nowa", data=_form(number="11/2026", name="Wstrzymana Y", invoicing=""), follow_redirects=False)
    assert r.status_code == 303, r.text
    assert "Wstrzymana Y" in client.get("/umowy").text
    assert "Wstrzymana Y" in client.get("/umowy?status=wstrzymane").text
    assert "Wstrzymana Y" not in client.get("/umowy?status=wystawiaja").text


def test_recurring_send_goes_to_ksef_before_mail_and_never_twice(client, fake_mail, monkeypatch):  # noqa: F811
    """Tryb "wystaw i wyślij": faktura idzie do KSeF, potem mail. Blad KSeF: bez maila, bez drugiej faktury."""
    from app import recurring
    from app.db import SessionLocal
    from app.ksef import service as ksef
    from app.models import Invoice, RecurringInvoice

    _account(client)
    today = dt.date.today()
    r = client.post("/umowy/nowa", data=_form(mode="send", email_to="klient@x.pl", next_date=today.isoformat(),
                                              day_of_month=str(min(today.day, 28))), follow_redirects=False)
    rid = int(r.headers["location"].rsplit("/", 1)[1])
    calls = []

    def fake_send(db, actor, invoice_id):
        calls.append(invoice_id)
        if len(calls) == 1:
            raise ksef.ServiceError("KSeF nie odpowiada")
        inv = db.get(Invoice, invoice_id)
        inv.ksef_status, inv.ksef_number = "accepted", "KSEF-1"
        db.commit()
        return inv

    monkeypatch.setattr(ksef, "enabled", lambda company: True)
    monkeypatch.setattr(ksef, "send", fake_send)
    from app.models import Contractor
    with SessionLocal() as db:                                  # kontrahent z ptaszkiem "do KSeF automatycznie"
        c = db.get(RecurringInvoice, rid)
        k = Contractor(company_id=c.company_id, name="Firma X", ksef_auto=True)
        db.add(k)
        db.flush()
        c.contractor_id = k.id
        db.commit()
    with SessionLocal() as db:
        assert recurring.run_due(db, today=today) == 1
        assert recurring.run_due(db, today=today) == 0          # blad KSeF nie tworzy drugiej faktury
        c = db.get(RecurringInvoice, rid)
        assert c.next_date > today and "KSeF nie odpowiada" in c.last_error and "mail" in c.last_error
        assert db.query(Invoice).filter_by(recurring_id=rid).count() == 1
    assert FakeSmtp.sent == []                                  # bez KSeF nie wysylamy klientowi
    with SessionLocal() as db:                                  # nastepny termin: KSeF OK, potem mail
        c = db.get(RecurringInvoice, rid)
        c.next_date = today
        db.commit()
        assert recurring.run_due(db, today=today) == 1
        assert db.get(RecurringInvoice, rid).last_error == ""
    assert len(calls) == 2 and FakeSmtp.sent[-1]["To"] == "klient@x.pl"


def test_recurring_send_without_ksef_tick_only_mails(client, fake_mail, monkeypatch):  # noqa: F811
    """Kontrahent bez ptaszka "do KSeF automatycznie": faktura idzie mailem, do KSeF wlasciciel wysyla recznie."""
    from app import recurring
    from app.db import SessionLocal
    from app.ksef import service as ksef

    _account(client)
    today = dt.date.today()
    client.post("/umowy/nowa", data=_form(mode="send", email_to="klient@x.pl", next_date=today.isoformat(),
                                          day_of_month=str(min(today.day, 28))), follow_redirects=False)
    monkeypatch.setattr(ksef, "enabled", lambda company: True)
    monkeypatch.setattr(ksef, "send", lambda *a: (_ for _ in ()).throw(AssertionError("bez ptaszka nie wysylamy")))
    with SessionLocal() as db:
        assert recurring.run_due(db, today=today) == 1
    assert FakeSmtp.sent[-1]["To"] == "klient@x.pl"


def test_status_expires_after_end_date(client):
    """Wlasciciel 2.12.2026: po dacie konca umowa sama dostaje status "wygasla", raz, bez ruszania faktur."""
    from app import notify, recurring
    from app.db import SessionLocal
    from app.models import AuditLog, RecurringInvoice
    r = client.post("/umowy/nowa", data=_form(name="Umowa konczaca sie", end_date="2026-12-31"),
                    follow_redirects=False)
    rid = int(r.headers["location"].rsplit("/", 1)[1])
    with SessionLocal() as db:
        u = db.get(RecurringInvoice, rid)
        assert u.contract_status == "active" and u.invoicing
        before = (u.active, u.invoicing, u.next_date, u.end_date)
        assert recurring.expire_ended(db, today=dt.date(2026, 12, 31)) == 0  # ostatni dzien umowy: jeszcze trwa
        assert recurring.expire_ended(db, today=dt.date(2027, 1, 1)) >= 1
        db.refresh(u)
        assert u.contract_status == "expired"
        assert (u.active, u.invoicing, u.next_date, u.end_date) == before  # fakturowanie bez zmian
        assert db.query(AuditLog).filter_by(action="recurring.auto_expire", entity_id=rid).count() == 1
    # ktos recznie przywraca "aktywna": program tego nie nadpisuje
    client.post(f"/umowy/{rid}/status", data={"status": "active"})
    with SessionLocal() as db:
        assert recurring.expire_ended(db, today=dt.date(2027, 1, 5)) == 0
        assert db.get(RecurringInvoice, rid).contract_status == "active"
    # przedluzenie umowy i ponowny koniec: znowu "wygasla"
    with SessionLocal() as db:
        u = db.get(RecurringInvoice, rid)
        u.end_date = dt.date(2027, 6, 30)
        db.commit()
        assert recurring.expire_ended(db, today=dt.date(2027, 7, 1)) >= 1
        assert db.get(RecurringInvoice, rid).contract_status == "expired"
    # bez daty konca nic sie nie dzieje; zadanie w tle wywoluje sprawdzenie
    r = client.post("/umowy/nowa", data=_form(name="Bez konca"), follow_redirects=False)
    rid2 = int(r.headers["location"].rsplit("/", 1)[1])
    with SessionLocal() as db:
        notify.run_job(db)
        assert db.get(RecurringInvoice, rid2).contract_status == "active"
    import inspect
    assert "expire_ended" in inspect.getsource(notify.run_job)


def _expired_contract_setup(db_url):
    """Umowa jak z importu: aktywna, fakturuje, data konca minela, kolejny termin po dacie konca."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app import recurring
    from app.models import RecurringInvoice
    eng = create_engine(db_url)
    with sessionmaker(bind=eng)() as db:
        u = db.query(RecurringInvoice).one()
        u.end_date, u.next_date, u.active, u.invoicing = dt.date(2026, 12, 1), dt.date(2027, 1, 1), True, True
        db.commit()
        assert recurring.expire_ended(db, today=dt.date(2026, 12, 2)) == 1  # jedna umowa: koniec faktur + status
        from app.models import AuditLog
        assert db.query(AuditLog).filter_by(action="recurring.auto_end", entity_id=u.id).count() == 1
        db.refresh(u)
        assert (u.active, u.contract_status, u.next_date) == (False, "expired", dt.date(2027, 1, 1))
        return u.id
    eng.dispose()


def test_run_due_never_invoices_after_end_date(client):
    from app import recurring
    from app.db import SessionLocal
    from app.models import Invoice, RecurringInvoice
    r = client.post("/umowy/nowa", data=_form(name="Po koncu"), follow_redirects=False)
    rid = int(r.headers["location"].rsplit("/", 1)[1])
    with SessionLocal() as db:
        u = db.get(RecurringInvoice, rid)
        u.end_date, u.next_date = dt.date(2026, 12, 10), dt.date(2027, 1, 1)  # termin po dacie konca
        db.commit()
        assert recurring.run_due(db, today=dt.date(2027, 1, 2)) == 0
        assert db.query(Invoice).filter_by(recurring_id=rid).count() == 0
        assert db.get(RecurringInvoice, rid).active is False
        from app.models import AuditLog
        assert db.query(AuditLog).filter_by(action="recurring.auto_end", entity_id=rid).count() == 1


def test_expired_contract_list_card_and_save_in_browser(tmp_path):
    """Ekran po kliknieciu: lista i karta zgodne ("—" zamiast nastepnej faktury), Zapisz na karcie dziala."""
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
    db_url = f"sqlite:///{tmp_path / 'u.db'}"
    env = dict(os.environ, DATABASE_URL=db_url, ADMIN_PASSWORD="test-haslo")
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
        r = c.post("/umowy/nowa", data=_form(name="Umowa LTE", mode="draft", next_date="2026-11-10",
                                              end_date="2026-12-31"))
        assert r.status_code in (200, 303)
        rid = _expired_contract_setup(db_url)
        shot = tmp_path / "karta-po-zapisie.png"
        res = subprocess.run(["node", str(root / "tests" / "js" / "contract_expired.js"), base, "test-haslo", str(rid),
                              str(shot)], cwd=root / "tests" / "js", capture_output=True, text=True, timeout=120)
        assert res.returncode == 0, res.stderr
        out = json.loads(res.stdout)
    finally:
        srv.terminate()
        srv.wait(10)
    assert not out["errors"], out["errors"]
    li = out["list"]
    assert li["status"] == "wygasła" and li["next"] == "—" and "umowa zakończona" in li["text"], li
    assert out["card"]["status"] == "wygasła" and out["card"]["ended"] and not out["card"]["make"], out["card"]
    a = out["afterSave"]  # zapis dziala, bez bledu daty konca, ekran pokazuje nowy status
    assert not a["error"] and "/umowy/" in a["url"] and a["status"] == "aktywna", a
    la = out["listAfter"]
    assert la["status"] == "aktywna" and la["next"] == "—", la
