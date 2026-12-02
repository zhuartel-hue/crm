"""Wyslij zalaczniki: nowa wiadomosc z samymi plikami maila (bez tresci i cytatu), z jego skrzynki; izolacja firm."""
import datetime as dt

from test_mail import FakeSmtp, _account, fake_mail  # noqa: F401
from test_mail_order_templates import _foreign_company, _second


def _mail_with_files(acc_id, to="info@decor.test"):
    from app.db import SessionLocal
    from app.models import MailAttachment, MailMessage
    with SessionLocal() as db:
        m = MailMessage(account_id=acc_id, direction="in", folder="INBOX", subject="Rachunek od dostawcy",
                        from_addr="tajny@dostawca.test", from_name="Tajny Dostawca", to_addrs=to,
                        date=dt.datetime(2026, 12, 1, 10, 0), body_text="Poufna treść oryginału.")
        m.attachments.append(MailAttachment(filename="rachunek Konkolewski.pdf", content_type="application/pdf",
                                            size=4, data=b"%PDF"))
        m.attachments.append(MailAttachment(filename="zdjecie.jpg", content_type="image/jpeg", size=3, data=b"JPG"))
        db.add(m)
        db.commit()
        return m.id, [a.id for a in m.attachments]


def test_send_only_attachments(client, fake_mail):  # noqa: F811
    _account(client)
    a2 = _second(email="info@decor.test", name="Decor")
    mid, (pdf, jpg) = _mail_with_files(a2)
    view = client.get(f"/poczta/{mid}").text
    assert "Wyślij załączniki do" in view and f'data-att value="{pdf}"' in view
    page = client.get(f"/poczta/nowa?zalaczniki={pdf},{jpg}").text
    assert f'name="fwd_att" value="{pdf}"' in page and f'name="fwd_att" value="{jpg}"' in page
    assert "Poufna treść" not in page and "Tajny Dostawca" not in page
    assert 'value="rachunek Konkolewski, zdjecie"' in page  # temat z nazw plikow
    import re
    assert re.search(rf'<option value="{a2}"[^>]*selected', page)  # skrzynka, na ktora przyszedl oryginal
    from app.db import SessionLocal
    from app.models import Company, Contractor, MailMessage
    with SessionLocal() as db:
        c = Contractor(company_id=db.query(Company).order_by(Company.id).first().id, name="Klient X", email="klient@x.test")
        db.add(c); db.commit(); cid = c.id
    r = client.post("/poczta/nowa", data={"account_id": str(a2), "to": "klient@x.test", "subject": "Rachunek",
                                          "body": "W załączniku.", "fwd_att": [str(pdf)]}, follow_redirects=False)
    assert r.status_code == 303, r.text
    msg = FakeSmtp.sent[-1]
    names = [p.get_filename() for p in msg.iter_attachments()]
    assert names == ["rachunek Konkolewski.pdf"]
    raw = msg.as_string()
    assert "Poufna" not in raw and "tajny@dostawca.test" not in raw and "In-Reply-To" not in raw
    assert "info@decor.test" in msg["From"]
    with SessionLocal() as db:  # wyslany mail w historii kontrahenta
        assert db.query(MailMessage).filter_by(direction="out", contractor_id=cid).count() == 1


def test_send_attachments_draft_schedule_and_isolation(client, fake_mail):  # noqa: F811
    acc = _account(client)
    mid, (pdf, jpg) = _mail_with_files(acc, to="biuro@margot.test")
    from app.db import SessionLocal
    from app.models import MailAttachment, MailMessage
    r = client.post("/poczta/nowa", data={"account_id": str(acc), "to": "k@x.test", "subject": "Plik",
                                          "body": "", "fwd_att": [str(jpg)], "action": "draft"}, follow_redirects=False)
    assert r.status_code == 303
    when = (dt.date.today() + dt.timedelta(days=2)).isoformat()
    r = client.post("/poczta/nowa", data={"account_id": str(acc), "to": "k2@x.test", "subject": "Plik2", "body": "x",
                                          "fwd_att": [str(pdf)], "action": "schedule", "send_date": when,
                                          "send_time": "09:00"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    with SessionLocal() as db:
        d = db.query(MailMessage).filter_by(direction="drf").one()
        s = db.query(MailMessage).filter_by(direction="sch").one()
        assert [a.filename for a in d.attachments] == ["zdjecie.jpg"]
        assert [a.filename for a in s.attachments] == ["rachunek Konkolewski.pdf"]
        assert db.query(MailAttachment).filter_by(message_id=mid).count() == 2  # oryginal nietkniety
    # obca firma: jej zalacznika nie da sie dolaczyc
    other = _foreign_company()
    from app.models import MailAccount
    with SessionLocal() as db:
        fa = MailAccount(company_id=other, email="x@obca.test", username="x", password_enc="", imap_host="i", smtp_host="s")
        db.add(fa); db.commit()
        om = MailMessage(account_id=fa.id, direction="in", folder="INBOX", subject="Obcy", from_addr="a@b.test",
                         to_addrs="x@obca.test", date=dt.datetime(2026, 12, 1), body_text="")
        om.attachments.append(MailAttachment(filename="obcy.pdf", content_type="application/pdf", size=4, data=b"%PDF"))
        db.add(om); db.commit()
        foreign = om.attachments[0].id
    assert "obcy.pdf" not in client.get(f"/poczta/nowa?zalaczniki={foreign}").text
    n = len(FakeSmtp.sent)
    client.post("/poczta/nowa", data={"account_id": str(acc), "to": "k@x.test", "subject": "S", "body": "b",
                                      "fwd_att": [str(foreign)]}, follow_redirects=False)
    assert len(FakeSmtp.sent) == n + 1 and not list(FakeSmtp.sent[-1].iter_attachments())
