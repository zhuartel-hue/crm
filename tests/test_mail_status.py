"""Status wyslanych maili (wlasciciel 2026-12-02): doreczony / odrzucony / opozniony ze zwrotow od serwerow
i "klient otworzyl strone platnosci" bez pikseli sledzacych."""
import datetime as dt
import email.utils
from email.message import EmailMessage

import pytest
from fastapi.testclient import TestClient

from test_app import _new_invoice
from test_mail import FakeImap, FakeSmtp, _account, fake_mail  # noqa: F401

HUMAN_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
            "Version/18.0 Mobile/15E148 Safari/604.1")


def _gmail_dsn(orig_msgid, rcpt="zly.adres@example.com", status="5.1.1", action="failed", subject="Faktura FV/1"):
    """Zwrot w formacie RFC 3464, jak z Gmaila (mailer-daemon@googlemail.com)."""
    kind = "Failure" if action == "failed" else "Delay"
    return f"""From: Mail Delivery Subsystem <mailer-daemon@googlemail.com>
To: biuro@margot.test
Subject: Delivery Status Notification ({kind})
Date: Wed, 02 Dec 2026 12:00:00 +0100
Message-ID: <dsn1@mx.google.com>
MIME-Version: 1.0
Content-Type: multipart/report; boundary="b1"; report-type=delivery-status

--b1
Content-Type: text/plain; charset="UTF-8"

** Nie znaleziono adresu **

Wiadomosc nie zostala dostarczona do {rcpt}.

--b1
Content-Type: message/delivery-status

Reporting-MTA: dns; googlemail.com
Arrival-Date: Wed, 02 Dec 2026 03:00:00 -0800

Final-Recipient: rfc822; {rcpt}
Action: {action}
Status: {status}
Remote-MTA: dns; mx.example.com
Diagnostic-Code: smtp; 550-{status} The email account that you tried to reach does
 not exist.

--b1
Content-Type: message/rfc822

From: biuro@margot.test
To: {rcpt}
Subject: {subject}
Message-ID: {orig_msgid}
Content-Type: text/plain

tresc

--b1--
""".replace("\n", "\r\n").encode()


def _exim_bounce(orig_msgid, rcpt="alicjaa89@op.pl"):
    """Zwrot z serwera seohost (Exim): sam tekst z naglowkami oryginalu (jak mail 35947 w skrzynce ipkam)."""
    m = EmailMessage()
    m["From"] = "Mail Delivery System <Mailer-Daemon@h63.seohost.pl>"
    m["To"] = "biuro@margot.test"
    m["Subject"] = "Mail delivery failed: returning message to sender"
    m["Date"] = email.utils.formatdate(localtime=True)
    m["Message-ID"] = "<E1exim@h63.seohost.pl>"
    m["X-Failed-Recipients"] = rcpt
    m.set_content(
        "This message was created automatically by mail delivery software.\n\nA message that you sent could not be "
        "delivered to one or more of its\nrecipients. This is a permanent error. The following address(es) failed:\n\n"
        f"  {rcpt}\n    host mx.poczta.onet.pl [213.180.147.146]\n    SMTP error from remote mail server after "
        f"RCPT TO:<{rcpt}>:\n    550 5.1.1 <{rcpt}>: Recipient address rejected:\n    User unknown\n"
        "Return-path: <biuro@margot.test>\nReceived: from x by h63.seohost.pl\nDate: Wed, 02 Dec 2026 11:59:00 +0100\n"
        f"From: biuro@margot.test\nTo: {rcpt}\nMessage-ID: {orig_msgid}\nSubject: info 2\n")
    return m.as_bytes()


def _postfix_full_mailbox():
    m = EmailMessage()
    m["From"] = "MAILER-DAEMON@server475942.nazwa.pl (Mail Delivery System)"
    m["To"] = "biuro@margot.test"
    m["Subject"] = "Undelivered Mail Returned to Sender"
    m["Date"] = email.utils.formatdate(localtime=True)
    m.set_content("I'm sorry to have to inform you that your message could not\nbe delivered to one or more recipients.\n\n"
                  "<kasia@sklep.example>: host mx.sklep.example said: 552 5.2.2 Mailbox full\n")
    return m.as_bytes()


def test_parse_gmail_dsn():
    from app.mail import dsn
    info = dsn.parse(_gmail_dsn("<abc@margot.test>"))
    assert info["msgid"] == "<abc@margot.test>" and info["state"] == "bounced"
    assert info["recipients"][0]["addr"] == "zly.adres@example.com" and info["recipients"][0]["status"] == "5.1.1"
    assert dsn.reason(info["recipients"][0]) == "nie ma takiego adresu"


def test_parse_exim_and_postfix_and_delay():
    from app.mail import dsn
    info = dsn.parse(_exim_bounce("<318741370.1@ipkam.pl>"))
    assert info["msgid"] == "<318741370.1@ipkam.pl>" and info["recipients"][0]["addr"] == "alicjaa89@op.pl"
    assert dsn.reason(info["recipients"][0]) == "nie ma takiego adresu"
    info = dsn.parse(_postfix_full_mailbox())
    assert info["state"] == "bounced" and info["recipients"][0]["addr"] == "kasia@sklep.example"
    assert dsn.reason(info["recipients"][0]) == "skrzynka odbiorcy jest pełna"
    info = dsn.parse(_gmail_dsn("<d@margot.test>", status="4.4.1", action="delayed"))
    assert info["state"] == "delayed"


def test_normal_mail_is_not_bounce():
    from app.mail import dsn
    from test_mail import _raw
    assert dsn.parse(_raw(1, "jan@example.com", "biuro@margot.test", "Delivery status pytanie", "Czesc")) is None
    # zwykly mail od czlowieka z "undelivered" w temacie to nie zwrot
    assert dsn.parse(_raw(2, "jan@example.com", "biuro@margot.test", "Undelivered Mail Returned to Sender", "x")) is None


def _send(to="zly.adres@example.com", subject="Oferta"):
    from app.db import SessionLocal
    from app.mail import service
    from app.models import MailAccount
    with SessionLocal() as db:
        acc = db.query(MailAccount).one()
        m = service.send(db, acc, to, subject, "Dzien dobry")
        db.commit()
        return m.id, m.message_id


def _receive(raw, uid=1):
    from app.db import SessionLocal
    from app.mail import service
    from app.models import MailAccount
    with SessionLocal() as db:
        acc = db.query(MailAccount).one()
        m = service.store(db, acc, raw, "INBOX", uid, "in")
        db.commit()
        return m.id


def test_bounce_marks_sent_mail_rejected_in_lists_and_view(client, fake_mail):
    from app.db import SessionLocal
    from app.models import MailMessage
    _account(client)
    mid, msgid = _send()
    page = client.get("/poczta?f=wyslane").text
    assert "Wysłany" in page and "Odrzucony" not in page      # swiezy mail: czekamy na serwer odbiorcy
    bid = _receive(_gmail_dsn(msgid))
    with SessionLocal() as db:
        m = db.get(MailMessage, mid)
        assert m.dsn_state == "bounced" and m.dsn_mail_id == bid
        assert "nie ma takiego adresu" in m.dsn_reason and "zly.adres@example.com" in m.dsn_reason
        assert db.get(MailMessage, bid).dsn_for_id == mid
    page = client.get("/poczta?f=wyslane").text
    assert 'class="mst bounced"' in page and "Odrzucony" in page
    view = client.get(f"/poczta/{mid}").text
    assert "Powód: nie ma takiego adresu" in view and f"/poczta/{bid}" in view
    # zwrot pokazuje, ktorego maila dotyczy
    assert f'/poczta/{mid}"' in client.get(f"/poczta/{bid}").text
    # odebrane maile nie maja statusu
    assert 'class="mst' not in client.get("/poczta?f=odebrane").text.split("mlist")[-1].split("</a>")[0]


def test_bounce_without_message_id_matches_by_address(client, fake_mail):
    from app.db import SessionLocal
    from app.models import MailMessage
    _account(client)
    other, _ = _send("ktos@example.com", "Inny")
    mid, _ = _send("kasia@sklep.example", "Przypomnienie")
    _receive(_postfix_full_mailbox())
    with SessionLocal() as db:
        assert db.get(MailMessage, mid).dsn_state == "bounced"
        assert db.get(MailMessage, other).dsn_state == ""


def test_delivered_after_30_minutes_without_bounce(client, fake_mail):
    from app.db import SessionLocal
    from app.mail import dsn
    from app.models import MailMessage
    _account(client)
    mid, _ = _send("ok@example.com")
    with SessionLocal() as db:
        m = db.get(MailMessage, mid)
        assert dsn.status(m, m.date + dt.timedelta(minutes=5))["key"] == "sent"
        assert dsn.status(m, m.date + dt.timedelta(minutes=31))["key"] == "delivered"
        # pozny zwrot wygrywa; pozniejsze "opoznienie" nie cofa odrzucenia
        dsn.apply(m, {"state": "bounced", "recipients": [{"addr": "ok@example.com", "status": "5.2.2", "diag": ""}]}, None)
        dsn.apply(m, {"state": "delayed", "recipients": []}, None)
        assert dsn.status(m, m.date + dt.timedelta(days=2))["key"] == "bounced"
        assert m.dsn_reason.startswith("skrzynka odbiorcy jest pełna")


def test_old_mails_have_no_status(client, fake_mail):
    """Maile sprzed funkcji (historia z serwera, Firmao) nie dostaja statusu, bo nie wiemy, czy byl zwrot."""
    from app.db import SessionLocal
    from app.mail import service
    from app.models import MailAccount, MailMessage
    from test_mail import _raw
    _account(client)
    with SessionLocal() as db:
        acc = db.query(MailAccount).one()
        m = service.store(db, acc, _raw(5, "biuro@margot.test", "jan@example.com", "Stary", "x").replace(b"18 Jan 2027", b"18 Jan 2025"), "INBOX.Sent", 5, "out")
        db.commit()
        assert not db.get(MailMessage, m.id).dsn_track
    assert 'class="mst' not in client.get("/poczta?f=wyslane").text


def test_smtp_refused_recipient_is_rejected(client, fake_mail, monkeypatch):
    from app.db import SessionLocal
    from app.models import MailMessage
    _account(client)
    monkeypatch.setattr(FakeSmtp, "send_message", lambda self, msg: {"zly@example.com": (550, b"5.1.1 User unknown")})
    mid, _ = _send("dobry@example.com, zly@example.com")
    with SessionLocal() as db:
        m = db.get(MailMessage, mid)
        assert m.dsn_state == "bounced" and "zly@example.com" in m.dsn_reason and "1 z 2" in m.dsn_reason


def test_rescan_links_stored_bounce(client, fake_mail):
    """Zwrot zapisany wczesniej bez polaczenia (np. przed wdrozeniem) laczy sie przy nastepnym pobraniu poczty."""
    from app.db import SessionLocal
    from app.mail import dsn, service
    from app.models import MailAccount, MailMessage
    _account(client)
    mid, msgid = _send("alicjaa89@op.pl")
    with SessionLocal() as db:
        acc = db.query(MailAccount).one()
        b = MailMessage(account_id=acc.id, direction="in", subject="Mail delivery failed: returning message to sender",
                        from_addr="mailer-daemon@h63.seohost.pl", to_addrs="biuro@margot.test",
                        date=dsn.now_local(), body_text=_exim_bounce(msgid).decode().split("\n\n", 1)[1])
        db.add(b)
        db.commit()
        assert dsn.rescan(db, acc) == 1
        db.commit()
        assert db.get(MailMessage, mid).dsn_state == "bounced"
        assert service is not None


def _pay_setup(client, payu):
    from app.db import SessionLocal
    from app.models import PayLink
    inv = _new_invoice(client, "vat")
    client.post("/ustawienia/platnosci", data={"action": "demo"})
    from app.mail import service
    from app.models import Invoice, MailAccount
    with SessionLocal() as db:
        from app.online_pay import service as pay
        link = pay.ensure_link(db, invoice=db.get(Invoice, inv))
        acc = db.query(MailAccount).one()
        m = service.send(db, acc, "jan@example.com", "Faktura", "Zaplac: /zaplac/x", invoice_id=inv)
        m.date = m.date - dt.timedelta(minutes=2)
        db.commit()
        return inv, link.token, m.id


@pytest.fixture()
def payu(monkeypatch):
    from test_online_pay import FakePayU
    from app.online_pay import payu as mod
    f = FakePayU()
    monkeypatch.setattr(mod, "request", f)
    mod._tokens.clear()
    return f


@pytest.fixture()
def test_panel(monkeypatch):
    from app import config
    monkeypatch.setattr(config, "TEST_PANEL", True)


def test_pay_page_visit_shows_opened_on_mail(client, fake_mail, payu):
    from app.db import SessionLocal
    from app.models import PayLinkVisit
    _account(client)
    inv, token, mid = _pay_setup(client, payu)
    with TestClient(client.app) as anon:
        page = anon.get(f"/zaplac/{token}", headers={"user-agent": HUMAN_UA}).text
        assert f"'/w'" in page or "/w'" in page                     # strona wysyla sygnal dopiero od czlowieka
        # samo pobranie strony (skaner linkow) niczego nie zapisuje
        with SessionLocal() as db:
            assert db.query(PayLinkVisit).count() == 0
        # roboty i skanery po User-Agent: pominiete
        for ua in ("Mozilla/5.0 (compatible; Barracuda Sentinel)", "python-requests/2.31", "",
                   "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 HeadlessChrome/120.0 Safari/537.36",
                   "Mozilla/5.0 (Windows NT 10.0) Microsoft Office/16.0"):
            assert anon.post(f"/zaplac/{token}/w", headers={"user-agent": ua}).status_code == 204
        with SessionLocal() as db:
            assert db.query(PayLinkVisit).count() == 0
        assert anon.post(f"/zaplac/{token}/w", headers={"user-agent": HUMAN_UA}).status_code == 204
        anon.post(f"/zaplac/{token}/w", headers={"user-agent": HUMAN_UA})   # powtorka w ciagu 10 min: jeden wpis
    with SessionLocal() as db:
        v = db.query(PayLinkVisit).one()
        assert v.device == "telefon"
    page = client.get("/poczta?f=wyslane").text
    assert 'class="mst opened"' in page and "Otwarto" in page
    assert "Otwarto" in client.get(f"/poczta/{mid}").text


def test_owner_opening_link_is_not_counted(client, fake_mail, payu):
    from app.db import SessionLocal
    from app.models import PayLinkVisit
    _account(client)
    inv, token, mid = _pay_setup(client, payu)
    # zalogowany wlasciciel sprawdza link ze swojej przegladarki
    assert client.post(f"/zaplac/{token}/w", headers={"user-agent": HUMAN_UA}).status_code == 204
    with SessionLocal() as db:
        assert db.query(PayLinkVisit).count() == 0
    assert "Otwarto" not in client.get("/poczta?f=wyslane").text


def test_unknown_token_404(client):
    with TestClient(client.app) as anon:
        assert anon.post("/zaplac/nie-ma/w", headers={"user-agent": HUMAN_UA}).status_code == 404


def test_migration_0132_tracks_mails_since_cutover(client, fake_mail):
    import sqlalchemy as sa
    from alembic import command
    from alembic.config import Config

    from app import migrate
    from app.db import SessionLocal, engine
    from app.models import MailAccount, MailMessage
    _account(client)
    with SessionLocal() as db:
        acc = db.query(MailAccount).one()
        for subj, day, folder in (("nowy", dt.datetime(2026, 12, 1, 8, 0), ""), ("stary", dt.datetime(2026, 11, 30, 23, 0), ""),
                                  ("firmao", dt.datetime(2026, 12, 1, 9, 0), "firmao")):
            db.add(MailMessage(account_id=acc.id, direction="out", subject=subj, date=day, folder=folder))
        db.add(MailMessage(account_id=acc.id, direction="in", subject="odebrany", date=dt.datetime(2026, 12, 2)))
        db.commit()
    cfg = Config(str(migrate.ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(migrate.ROOT / "migrations"))
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "0131")
        command.upgrade(cfg, "head")
    with engine.connect() as conn:
        rows = dict(conn.execute(sa.text("SELECT subject, dsn_track FROM mail_messages")).fetchall())
    assert bool(rows["nowy"]) and not rows["stary"] and not rows["firmao"] and not rows["odebrany"]
