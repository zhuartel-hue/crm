"""Poczta: zaplanowana wysylka ("Zaplanuj"): folder Zaplanowane, wysylka o czasie (czas polski) przez
zadanie w tle, zmiana terminu, anulowanie, "Wyslij teraz", bledy wysylki, izolacja firm."""
import datetime as dt

import pytest

from test_app import _new_invoice
from test_list_width import ROOT, _node_playwright, live_app  # noqa: F401
from test_mail import FakeSmtp, _account, fake_mail  # noqa: F401
from test_offers import _offer

NEXT_YEAR = dt.date.today().year + 1
WHEN = f"{NEXT_YEAR}-03-05"  # termin w przyszlosci


def _sch(db):
    from app.models import MailMessage
    return db.query(MailMessage).filter_by(direction="sch").all()


def _run_at(monkeypatch, when: dt.datetime) -> int:
    from app.db import SessionLocal
    from app.mail import schedule

    monkeypatch.setattr(schedule, "now", lambda: when)
    with SessionLocal() as db:
        return schedule.run_due(db)


def test_presets_and_parse():
    from app.mail import schedule

    thu = dt.datetime(2026, 12, 3, 22, 40)  # czwartek wieczor
    p = schedule.presets(thu)
    assert [x["name"] for x in p] == ["Jutro 8:00", "Jutro 13:00", "Pon. 8:00", "Za 1 godz."]
    assert (p[0]["date"], p[0]["time"]) == ("2026-12-04", "08:00") and p[2]["date"] == "2026-12-07"
    assert p[0]["label"] == "pt. 4 gru, 8:00" and p[3]["time"] == "23:40"
    night = schedule.presets(dt.datetime(2026, 12, 4, 0, 30))  # po polnocy: rano to juz dzis
    assert night[0]["name"] == "Dziś 8:00" and night[0]["date"] == "2026-12-04"
    sun = schedule.presets(dt.datetime(2026, 12, 6, 21, 0))  # niedziela: jutro 8:00 = poniedzialek, bez dubla
    assert [x["date"] + x["time"] for x in sun].count("2026-12-0708:00") == 1
    assert schedule.parse("04.12.2026", "8:05".zfill(5), thu) == dt.datetime(2026, 12, 4, 8, 5)
    for args, msg in ((("2026-12-03", "22:00"), "już minął"), (("", "08:00"), "Wpisz datę"),
                      (("2026-13-40", "08:00"), "Niepoprawna data"), (("2026-12-04", "8h"), "Niepoprawna godzina"),
                      (("2028-12-04", "08:00"), "najwyżej na rok")):
        try:
            schedule.parse(*args, thu)
            raise AssertionError(args)
        except ValueError as e:
            assert msg in str(e)
    assert schedule.label(dt.datetime(2026, 12, 4, 8, 0), True) == "pt. 4 gru 2026, 8:00"
    assert schedule.parse("4.12.2026", "8.30", thu) == dt.datetime(2026, 12, 4, 8, 30)


def test_schedule_invoice_mail_sends_on_time(client, fake_mail, monkeypatch):
    from app.db import SessionLocal
    from app.models import AuditLog, Invoice, MailMessage

    inv_id = _new_invoice(client, "vat")
    acc_id = _account(client)
    form = client.get(f"/poczta/nowa?faktura={inv_id}&przypomnienie=1").text
    assert "🕓 Zaplanuj" in form and 'name="send_date"' in form and 'name="send_time"' in form
    assert "Czas polski" in form and "Kiedy wysłać?" in form
    # wlasne pola Sygnavo (kalendarz i lista godzin), nie natywne pola przegladarki
    assert 'name="send_date" data-datepick' in form and 'name="send_time" data-timepick' in form
    assert 'type="date"' not in form.split('class="sched"')[1][:2000] and 'type="time"' not in form
    r = client.post("/poczta/nowa", data={
        "account_id": str(acc_id), "to": "klient@test.pl", "cc": "ksiegowa@test.pl", "subject": "Faktura FV/1/01/2027",
        "body": "W załączniku faktura.", "in_reply_to": "", "invoice_id": str(inv_id), "attach_invoice": "1",
        "reminder": "1", "action": "schedule", "send_date": WHEN, "send_time": "08:00"},
        files={"files": ("cennik.txt", b"lista cen", "text/plain")}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/faktury/{inv_id}"
    assert not FakeSmtp.sent  # nic nie wyszlo od razu
    with SessionLocal() as db:
        (m,) = _sch(db)
        assert m.send_at == dt.datetime(NEXT_YEAR, 3, 5, 8, 0) and m.account_id == acc_id
        assert sorted(a.filename for a in m.attachments) == ["FV-1-01-2027.pdf", "cennik.txt"]
        assert db.get(Invoice, inv_id).reminder_count in (0, None)
        mid = m.id
    page = client.get("/poczta?f=zaplanowane").text
    assert "Faktura FV/1/01/2027" in page and "🕓" in page and "Zaplanowane" in page
    assert "zaplanowany na" in client.get(f"/faktury/{inv_id}").text
    view = client.get(f"/poczta/{mid}").text
    assert "Wyślij teraz" in view and "Zmień termin" in view and "Edytuj" in view and "Anuluj wysyłkę" in view
    assert "Faktura FV/1/01/2027" not in client.get("/poczta?f=wyslane").text

    # Przed terminem nic nie wychodzi, po terminie wychodzi raz
    assert _run_at(monkeypatch, dt.datetime(NEXT_YEAR, 3, 5, 7, 59)) == 0 and not FakeSmtp.sent
    assert _run_at(monkeypatch, dt.datetime(NEXT_YEAR, 3, 5, 8, 0)) == 1
    assert _run_at(monkeypatch, dt.datetime(NEXT_YEAR, 3, 5, 8, 1)) == 0
    assert len(FakeSmtp.sent) == 1
    msg = FakeSmtp.sent[0]
    assert "biuro@margot.test" in msg["From"] and msg["To"] == "klient@test.pl" and msg["Cc"] == "ksiegowa@test.pl"
    names = sorted(a.get_filename() for a in msg.iter_attachments())
    assert names == ["FV-1-01-2027.pdf", "cennik.txt"]
    with SessionLocal() as db:
        assert not _sch(db)
        out = db.query(MailMessage).filter_by(direction="out").one()
        assert out.invoice_id == inv_id and out.subject == "Faktura FV/1/01/2027"
        assert db.get(Invoice, inv_id).reminder_count == 1
        assert db.query(AuditLog).filter(AuditLog.action == "mail.send",
                                         AuditLog.summary.like("%zaplanowany na%")).count() == 1
    assert "Faktura FV/1/01/2027" in client.get("/poczta?f=wyslane").text


def test_errors_keep_form_and_send_nothing(client, fake_mail):
    from app.db import SessionLocal

    acc_id = _account(client)
    base = {"account_id": str(acc_id), "to": "klient@test.pl", "cc": "", "subject": "Oferta", "body": "Treść",
            "in_reply_to": "", "invoice_id": "", "action": "schedule"}
    r = client.post("/poczta/nowa", data={**base, "send_date": "2020-01-01", "send_time": "08:00"})
    assert "już minął" in r.text and "Treść" in r.text and 'class="sched"' in r.text and "hidden>" not in r.text.split('class="sched"')[1][:80]
    r = client.post("/poczta/nowa", data={**base, "to": "zly-adres", "send_date": WHEN, "send_time": "08:00"})
    assert "Niepoprawny adres" in r.text
    r = client.post("/poczta/nowa", data={**base, "send_date": "", "send_time": ""})
    assert "Wpisz datę i godzinę" in r.text
    with SessionLocal() as db:
        assert not _sch(db)
    assert not FakeSmtp.sent


def test_reschedule_edit_cancel_and_send_now(client, fake_mail, monkeypatch):
    from app.db import SessionLocal
    from app.models import MailMessage

    acc_id = _account(client)
    client.post("/poczta/nowa", data={"account_id": str(acc_id), "to": "k@test.pl", "cc": "", "subject": "Wycena",
                                      "body": "v1", "in_reply_to": "", "invoice_id": "", "action": "schedule",
                                      "send_date": WHEN, "send_time": "09:30"},
                files={"files": ("plan.pdf", b"%PDF-1.4 plan", "application/pdf")})
    with SessionLocal() as db:
        (m,) = _sch(db)
        mid, att_id = m.id, m.attachments[0].id
    # zmiana terminu
    r = client.post(f"/poczta/{mid}/termin", data={"send_date": WHEN, "send_time": "13:15"}, follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        assert db.get(MailMessage, mid).send_at.time() == dt.time(13, 15)
    assert "już minął" in client.post(f"/poczta/{mid}/termin", data={"send_date": "2020-01-01", "send_time": "08:00"}).text
    # edycja: tresc, zalacznik zostaje (zaznaczony), nowy termin
    form = client.get(f"/poczta/nowa?robocza={mid}").text
    assert "Zaplanowana wiadomość" in form and f'name="keep_att" value="{att_id}"' in form and "13:15" in form
    client.post("/poczta/nowa", data={"account_id": str(acc_id), "to": "k@test.pl", "cc": "", "subject": "Wycena",
                                      "body": "v2", "in_reply_to": "", "invoice_id": "", "draft_id": str(mid),
                                      "keep_att": str(att_id), "action": "schedule", "send_date": WHEN,
                                      "send_time": "10:00"})
    with SessionLocal() as db:
        (m,) = _sch(db)
        assert m.id == mid and m.body_text == "v2" and m.send_at.time() == dt.time(10, 0)
        assert [a.filename for a in m.attachments] == ["plan.pdf"]
    # anulowanie -> Robocze (zalacznik zostaje), ponowne zaplanowanie z roboczej
    client.post(f"/poczta/{mid}/anuluj-wysylke")
    with SessionLocal() as db:
        m = db.get(MailMessage, mid)
        assert m.direction == "drf" and m.send_at is None and len(m.attachments) == 1
    assert "Wycena" in client.get("/poczta?f=robocze").text
    draft_form = client.get(f"/poczta/nowa?robocza={mid}").text
    assert "Usuń roboczą" in draft_form and f"/poczta/robocze/{mid}/usun" in draft_form
    assert "Usuń roboczą" not in form  # zaplanowany mail usuwa sie przez "Anuluj wysylke"
    assert "Wycena" not in client.get("/poczta?f=zaplanowane").text
    client.post("/poczta/nowa", data={"account_id": str(acc_id), "to": "k@test.pl", "cc": "", "subject": "Wycena",
                                      "body": "v2", "in_reply_to": "", "invoice_id": "", "draft_id": str(mid),
                                      "keep_att": str(att_id), "action": "schedule", "send_date": WHEN,
                                      "send_time": "11:00"})
    # wyslij teraz
    r = client.post(f"/poczta/{mid}/wyslij-teraz", follow_redirects=False)
    assert r.status_code == 303 and len(FakeSmtp.sent) == 1
    assert [a.get_filename() for a in FakeSmtp.sent[0].iter_attachments()] == ["plan.pdf"]
    with SessionLocal() as db:
        assert db.get(MailMessage, mid) is None
    # juz wyslany: kolejne akcje nic nie robia, a zadanie w tle niczego nie wysyla drugi raz
    client.post(f"/poczta/{mid}/wyslij-teraz")
    assert _run_at(monkeypatch, dt.datetime(NEXT_YEAR, 12, 31)) == 0 and len(FakeSmtp.sent) == 1
    # zapis edycji po tym, jak mail wyszedl: bez dubla
    r = client.post("/poczta/nowa", data={"account_id": str(acc_id), "to": "k@test.pl", "subject": "Wycena",
                                          "body": "v3", "draft_id": str(mid), "action": "send"}, follow_redirects=False)
    assert r.headers["location"] == "/poczta?f=wyslane" and len(FakeSmtp.sent) == 1


def test_failed_send_stays_with_error(client, fake_mail, monkeypatch):
    from app.db import SessionLocal
    from app.mail import service
    from app.models import MailMessage

    acc_id = _account(client)
    client.post("/poczta/nowa", data={"account_id": str(acc_id), "to": "k@test.pl", "cc": "", "subject": "Raport",
                                      "body": "x", "in_reply_to": "", "invoice_id": "", "action": "schedule",
                                      "send_date": WHEN, "send_time": "08:00"})

    def down(acc):
        raise service.MailError("SMTP smtp.test: serwer nie odpowiada")

    monkeypatch.setattr(service, "smtp_factory", down)
    assert _run_at(monkeypatch, dt.datetime(NEXT_YEAR, 3, 5, 8, 0)) == 0
    with SessionLocal() as db:
        (m,) = _sch(db)
        assert m.send_state == "error" and "nie odpowiada" in m.send_error
        mid = m.id
    assert "nie wysłano" in client.get("/poczta?f=zaplanowane").text
    assert "Nie wysłano" in client.get(f"/poczta/{mid}").text
    # nie ponawia sam (zeby nie dublowac); uzytkownik klika "Wyslij teraz" po naprawie
    monkeypatch.setattr(service, "smtp_factory", FakeSmtp)
    assert _run_at(monkeypatch, dt.datetime(NEXT_YEAR, 3, 5, 9, 0)) == 0 and not FakeSmtp.sent
    client.post(f"/poczta/{mid}/wyslij-teraz")
    assert len(FakeSmtp.sent) == 1
    with SessionLocal() as db:
        assert db.get(MailMessage, mid) is None


def test_offer_marked_sent_only_when_mail_goes(client, fake_mail, monkeypatch):
    from app.db import SessionLocal
    from app.models import Offer

    acc_id = _account(client)
    oid = _offer(client)
    r = client.post("/poczta/nowa", data={"account_id": str(acc_id), "to": "hurt@test.pl", "cc": "",
                                          "subject": "Oferta", "body": "Proszę", "in_reply_to": "", "invoice_id": "",
                                          "offer_id": str(oid), "attach_offer": "1", "action": "schedule",
                                          "send_date": WHEN, "send_time": "08:00"}, follow_redirects=False)
    assert r.headers["location"] == f"/oferty/{oid}"
    assert "zaplanowany na" in client.get(f"/oferty/{oid}").text
    with SessionLocal() as db:
        assert db.get(Offer, oid).sent_at is None
    assert _run_at(monkeypatch, dt.datetime(NEXT_YEAR, 3, 5, 8, 0)) == 1
    with SessionLocal() as db:
        o = db.get(Offer, oid)
        assert o.sent_at is not None and o.status == "sent"
    assert FakeSmtp.sent[0].get_payload()[1].get_filename().endswith(".pdf")


def test_each_mailbox_sends_from_itself_and_firms_are_isolated(client, fake_mail, monkeypatch):
    from app.db import SessionLocal
    from app.models import MailAccount, MailMessage

    acc1 = _account(client)
    client.post("/ustawienia/poczta", data={
        "email": "info@druga.test", "display_name": "Druga marka", "username": "", "password": "haslo-2-xyz",
        "imap_host": "imap.test", "imap_port": "993", "smtp_host": "smtp.test", "smtp_port": "465",
        "smtp_security": "ssl", "active": "1", "signature": ""})
    with SessionLocal() as db:
        acc2 = db.query(MailAccount).filter_by(email="info@druga.test").one().id
    for acc, subj in ((acc1, "Z pierwszej"), (acc2, "Z drugiej")):
        client.post("/poczta/nowa", data={"account_id": str(acc), "to": "k@test.pl", "cc": "", "subject": subj,
                                          "body": "x", "in_reply_to": "", "invoice_id": "", "action": "schedule",
                                          "send_date": WHEN, "send_time": "08:00"})
    assert _run_at(monkeypatch, dt.datetime(NEXT_YEAR, 3, 5, 8, 0)) == 2
    froms = {m["Subject"]: m["From"] for m in FakeSmtp.sent}
    assert "biuro@margot.test" in froms["Z pierwszej"] and "info@druga.test" not in froms["Z pierwszej"]
    assert "info@druga.test" in froms["Z drugiej"] and "biuro@margot.test" not in froms["Z drugiej"]

    # Druga firma nie widzi i nie moze ruszyc zaplanowanego maila pierwszej
    client.post("/poczta/nowa", data={"account_id": str(acc1), "to": "k@test.pl", "cc": "", "subject": "Tajne",
                                      "body": "x", "in_reply_to": "", "invoice_id": "", "action": "schedule",
                                      "send_date": WHEN, "send_time": "09:00"})
    with SessionLocal() as db:
        mid = db.query(MailMessage).filter_by(direction="sch").one().id
    client.post("/firma/2")
    assert "Tajne" not in client.get("/poczta?f=zaplanowane").text
    for url in (f"/poczta/{mid}/wyslij-teraz", f"/poczta/{mid}/anuluj-wysylke", f"/poczta/{mid}/termin"):
        assert client.post(url, data={"send_date": WHEN, "send_time": "10:00"}).status_code == 404
    assert client.get(f"/poczta/{mid}").status_code == 404
    assert client.get(f"/poczta/nowa?robocza={mid}").status_code == 404


def test_contractor_card_quick_mail_can_be_scheduled(client, fake_mail):
    from app.db import SessionLocal
    from app.models import Contractor

    acc_id = _account(client)
    with SessionLocal() as db:
        c = Contractor(company_id=1, name="Hurt Test", email="hurt@test.pl")
        db.add(c)
        db.commit()
        cid = c.id
    page = client.get(f"/kontrahenci/{cid}").text
    assert "🕓 Zaplanuj" in page and 'name="send_date"' in page
    r = client.post("/poczta/nowa", data={"account_id": str(acc_id), "to": "hurt@test.pl", "subject": "Pytanie",
                                          "body": "Dzień dobry", "back": f"/kontrahenci/{cid}#maile",
                                          "action": "schedule", "send_date": WHEN, "send_time": "08:00"},
                    follow_redirects=False)
    assert r.headers["location"] == f"/kontrahenci/{cid}#maile" and not FakeSmtp.sent
    with SessionLocal() as db:
        assert len(_sch(db)) == 1


def test_double_submit_schedules_once(client, fake_mail):
    """Drugi klik w "Zaplanuj" (albo ponowne wyslanie formularza) nie tworzy drugiej kopii maila."""
    from app.db import SessionLocal

    inv_id = _new_invoice(client, "vat")
    acc_id = _account(client)
    form = client.get(f"/poczta/nowa?faktura={inv_id}").text
    assert "data-once" in form
    data = {"account_id": str(acc_id), "to": "klient@test.pl", "cc": "", "subject": "Faktura FV/1/01/2027",
            "body": "W załączniku faktura.", "in_reply_to": "", "invoice_id": str(inv_id), "attach_invoice": "1",
            "action": "schedule", "send_date": WHEN, "send_time": "13:00"}
    for _ in range(5):
        r = client.post("/poczta/nowa", data=data, follow_redirects=False)
        assert r.status_code == 303
    with SessionLocal() as db:
        rows = _sch(db)
        assert len(rows) == 1
        mid = rows[0].id
    assert r.headers["location"] == f"/poczta/{mid}"
    assert "był już zaplanowany" in client.get(r.headers["location"]).text
    assert client.get(f"/faktury/{inv_id}").text.count("zaplanowany na") == 1
    # inny termin albo inna tresc to inny mail
    client.post("/poczta/nowa", data={**data, "send_time": "14:00"})
    client.post("/poczta/nowa", data={**data, "body": "Inna treść."})
    with SessionLocal() as db:
        assert len(_sch(db)) == 3
    assert not FakeSmtp.sent


def test_parse_time_typed_by_hand():
    from app.mail import schedule

    for raw, want in (("830", (8, 30)), ("0830", (8, 30)), ("8", (8, 0)), ("8.30", (8, 30)), ("8:30", (8, 30)),
                      ("8 30", (8, 30)), ("13:05", (13, 5)), ("1305", (13, 5))):
        assert schedule.parse_time(raw) == dt.time(*want), raw
    for raw in ("", "2400", "8:75", "abc", "8h"):
        try:
            schedule.parse_time(raw)
            raise AssertionError(raw)
        except ValueError:
            pass
    ref = dt.datetime(2026, 12, 3, 22, 40)
    assert schedule.parse("04.12.2026", "830", ref) == dt.datetime(2026, 12, 4, 8, 30)


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_schedule_in_real_browser(live_app, tmp_path):
    """Komputer i iPhone 390x844: przycisk nie jest pod dolnym paskiem, "830" + od razu Zaplanuj zapisuje 08:30,
    Enter w polu godziny planuje (a nie zapisuje roboczej), seria klikniec daje jeden mail."""
    import json
    import subprocess

    from sqlalchemy import create_engine, text

    base, c = live_app
    dburl = f"sqlite:///{tmp_path / 'w.db'}"
    eng = create_engine(dburl)
    with eng.begin() as conn:
        cid = conn.execute(text("SELECT id FROM companies ORDER BY id LIMIT 1")).scalar()
        conn.execute(text("INSERT INTO mail_accounts (company_id, email, display_name, imap_host, imap_port, smtp_host,"
                          " smtp_port, smtp_security, username, password_enc, signature, active, sync_state, last_error)"
                          " VALUES (:c, 'info@firma-testowa.pl', 'Firma', '', 993, '', 465, 'ssl', '', '', '', 1, '{}', '')"),
                     {"c": cid})
    inv = _new_invoice(c, "vat")
    res = subprocess.run(["node", str(ROOT / "tests" / "js" / "mail_schedule.js"), base, "test-haslo", str(inv)],
                         cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=240)
    assert res.returncode == 0, res.stderr
    out = {r["view"]: r for r in json.loads(res.stdout)}
    with eng.connect() as conn:
        rows = [tuple(r) for r in conn.execute(text(
            "SELECT subject, send_at, direction FROM mail_messages WHERE direction IN ('sch', 'drf') ORDER BY id"))]
    eng.dispose()
    sch = [(s, str(t)[:16]) for s, t, d in rows if d == "sch"]
    assert not [r for r in rows if r[2] == "drf"], rows  # Enter nie zapisal wersji roboczej
    for view, hh in (("komputer", "10"), ("iphone", "11")):
        r = out[view]
        assert not r["errors"], r
        assert r["coversGo"] is False, view
        assert r["typedUrl"].endswith(f"/faktury/{inv}"), r
        assert "/poczta" in r["enterUrl"] and "robocze" not in r["enterUrl"], r
        assert [x for x in sch if x[0] == f"Enter {view}"] == [(f"Enter {view}", f"2027-03-05 {hh}:15")]
        assert [x for x in sch if x[0] == f"Seria {view}"] == [(f"Seria {view}", f"2027-03-05 {hh}:45")]
    typed = sorted(t for s, t in sch if s.startswith("Faktura") or s.startswith("Przypom") or "FV/" in s)
    assert typed == ["2027-03-05 08:30", "2027-03-05 09:30"], sch
