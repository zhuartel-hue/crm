"""Odpowiedz jak w Gmailu: piszesz na gorze, cytat zwiniety; w wyslanym mailu HTML z blockquote, tekst z "> "."""
import datetime as dt

from test_mail import FakeSmtp, _account, fake_mail  # noqa: F401


def _orig():
    from app.db import SessionLocal
    from app.models import MailAccount, MailMessage
    with SessionLocal() as db:
        acc = db.query(MailAccount).first()
        m = MailMessage(account_id=acc.id, direction="in", folder="INBOX", box="", uid=None, message_id="<o1@x.test>",
                        from_name="Jan Kowalski", from_addr="jan@x.test", to_addrs=acc.email, subject="Zapytanie",
                        date=dt.datetime(2026, 11, 30, 10, 5), seen=True,
                        body_text="Dzień dobry,\nproszę o ofertę <https://x.test/a>.\n\nJan",
                        body_html='<html><head><style>p{color:red}</style><script>alert(1)</script></head>'
                                  '<body><p onclick="x()"><b>Dzień dobry</b>, proszę o ofertę.</p>'
                                  '<img src="cid:logo1"><a href="javascript:evil()">x</a></body></html>')
        db.add(m)
        db.commit()
        return m.id


def test_reply_quote_collapsed_and_html(client, fake_mail):  # noqa: F811
    acc_id = _account(client)
    oid = _orig()
    form = client.get(f"/poczta/nowa?odpowiedz={oid}").text
    body = form.split('id="c-body"', 1)[1].split(">", 1)[1].split("</textarea>", 1)[0]
    assert body.strip() == ""  # piszesz od gory, bez cytatu w polu
    assert "… pokaż cytowaną wiadomość" in form and f'name="reply_id" value="{oid}"' in form
    assert "W dniu 30.11.2026 10:05 Jan Kowalski &lt;jan@x.test&gt; napisał(a):" in form
    r = client.post("/poczta/nowa", data={"account_id": str(acc_id), "to": "jan@x.test", "cc": "", "subject": "Re: Zapytanie",
                                          "body": "Oferta w załączniku.", "in_reply_to": "<o1@x.test>", "invoice_id": "",
                                          "reply_id": str(oid), "quote_on": "1"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    msg = FakeSmtp.sent[-1]
    plain = msg.get_body(("plain",)).get_content()
    assert plain.startswith("Oferta w załączniku.") and "> Dzień dobry," in plain and "napisał(a):" in plain
    # Podpis skrzynki nie jest juz doklejany (2.12.2026); tresc odpowiedzi nad cytatem.
    assert "Arkadiusz Erdmann" not in plain and plain.index("Oferta w załączniku.") < plain.index("napisał(a):")
    h = msg.get_body(("html",)).get_content()
    assert "<blockquote" in h and "border-left:1px solid #ccc" in h and "<b>Dzień dobry</b>" in h
    for bad in ("<script", "onclick", "javascript:", "cid:logo1", "<style", "color:red"):
        assert bad not in h, bad


def test_reply_quote_off_and_scheduled(client, fake_mail):  # noqa: F811
    acc_id = _account(client)
    oid = _orig()
    base = {"account_id": str(acc_id), "to": "jan@x.test", "cc": "", "subject": "Re: Zapytanie", "body": "Bez cytatu.",
            "in_reply_to": "<o1@x.test>", "invoice_id": "", "reply_id": str(oid)}
    client.post("/poczta/nowa", data=base, follow_redirects=False)  # odznaczony "Dolacz cytat"
    msg = FakeSmtp.sent[-1]
    assert "napisał(a)" not in msg.get_body(("plain",)).get_content() and msg.get_body(("html",)) is None
    # zaplanowany: cytat zapamietany i doklejony przy wysylce
    r = client.post("/poczta/nowa", data=dict(base, body="Później.", quote_on="1", action="schedule",
                                              send_date=(dt.date.today() + dt.timedelta(days=30)).isoformat(), send_time="08:00"), follow_redirects=False)
    assert r.status_code == 303, r.text
    from app.db import SessionLocal
    from app.mail import schedule
    from app.models import MailMessage
    with SessionLocal() as db:
        m = db.query(MailMessage).filter_by(direction="sch").one()
        assert schedule.meta(m)["reply_id"] == oid
        page = client.get(f"/poczta/nowa?robocza={m.id}").text
        assert "… pokaż cytowaną wiadomość" in page
        schedule.deliver(db, m, "test")
        db.commit()
    msg = FakeSmtp.sent[-1]
    assert msg.get_body(("plain",)).get_content().startswith("Później.") and "<blockquote" in msg.get_body(("html",)).get_content()


def test_reply_quote_foreign_message_ignored(client, fake_mail):  # noqa: F811
    acc_id = _account(client)
    from app.db import SessionLocal
    from app.models import Company, MailAccount, MailMessage
    with SessionLocal() as db:
        c = Company(name="Obca", short_name="Obca", nip="1111111111")
        db.add(c)
        db.flush()
        a = MailAccount(company_id=c.id, email="x@obca.test", display_name="", username="", password_enc="",
                        imap_host="i", imap_port=993, smtp_host="s", smtp_port=465, smtp_security="ssl", active=True)
        db.add(a)
        db.flush()
        m = MailMessage(account_id=a.id, direction="in", folder="INBOX", box="", message_id="<f@x>", from_addr="tajny@obca.test",
                        subject="Tajne", body_text="TAJNA TRESC", seen=True)
        db.add(m)
        db.commit()
        fid = m.id
    client.post("/poczta/nowa", data={"account_id": str(acc_id), "to": "jan@x.test", "cc": "", "subject": "x", "body": "y",
                                      "in_reply_to": "", "invoice_id": "", "reply_id": str(fid), "quote_on": "1"})
    assert "TAJNA" not in FakeSmtp.sent[-1].as_string()
