"""Podpisy osob ({podpis}): zakladanie, podpiecie do szablonu, wysylka faktury cyklicznej, nowa wiadomosc, izolacja."""
import datetime as dt

from test_mail import FakeSmtp, _account, fake_mail  # noqa: F401
from test_mail_order_templates import _foreign_company, _second


def _company():
    from app.db import SessionLocal
    from app.models import Company
    with SessionLocal() as db:
        return db.query(Company).order_by(Company.id).first().nip


def test_footer_cli_attach_and_recurring_send(client, fake_mail):  # noqa: F811
    _account(client)
    a2 = _second(email="info@decor.test", name="Decor Marka")
    client.get("/szablony")
    from app import mail_footers, mail_seed_templates
    from app.db import SessionLocal
    from app.models import Company, EmailTemplate, RecurringInvoice
    with SessionLocal() as db:
        c = db.query(Company).order_by(Company.id).first()
        mail_seed_templates.seed(db, c); db.commit()
        mail_seed_templates.merge(db, c); db.commit()
        base = db.query(EmailTemplate).filter_by(kind="recurring").one()
        # stan "na szybko": Monika wpisana recznie przed {stopka}
        base.body_html = base.body_html.replace("Pozdrawiam<br>", "Pozdrawiam<br>Monika Sadowska<br>", 1)
        db.commit(); tid = base.id
    nip = c_nip = _company()
    assert mail_footers.main(["--firma", nip, "--dodaj", "Arkadiusz Erdmann", "--dodaj", "Monika Sadowska",
                              "--szablon", str(tid), "--podpis", "Monika Sadowska", "--dry-run"]) == 0
    with SessionLocal() as db:
        assert db.query(EmailTemplate).filter_by(kind="podpis").count() == 0
    assert mail_footers.main(["--firma", c_nip, "--dodaj", "Arkadiusz Erdmann", "--szablon", str(tid),
                              "--podpis", "Monika Sadowska"]) == 0
    assert mail_footers.main(["--firma", c_nip, "--szablon", str(tid), "--podpis", "Monika Sadowska"]) == 0  # drugi raz: nic
    with SessionLocal() as db:
        t = db.get(EmailTemplate, tid)
        assert t.body_html.endswith("<br><br>{podpis}") and "Monika" not in t.body_html and "{stopka}" not in t.body_html
        assert t.footer.name == "Podpis – Monika Sadowska" and "{stopka}" in t.footer.body_html
        assert db.query(EmailTemplate).filter_by(kind="podpis").count() == 2
    from test_recurring import _form
    r = client.post("/umowy/nowa", data=_form(mode="send", email_to="klient@x.pl", mail_account_id=str(a2),
                                              template_id=str(tid), next_date=dt.date.today().isoformat(),
                                              day_of_month=str(min(dt.date.today().day, 28))), follow_redirects=False)
    rid = int(r.headers["location"].rsplit("/", 1)[1])
    assert client.post(f"/umowy/{rid}/teraz", follow_redirects=False).status_code == 303
    msg = FakeSmtp.sent[-1]
    h = msg.get_body(("html",)).get_content()
    p = msg.get_body(("plain",)).get_content()
    assert h.count("Monika Sadowska") == 1 and h.count("Decor Marka") >= 1 and h.index("Monika Sadowska") < h.index("border-left:3px")
    assert "Monika Sadowska" in p and "{podpis}" not in h + p and "{stopka}" not in h + p
    with SessionLocal() as db:
        assert db.get(RecurringInvoice, rid).template_id == tid


def test_footer_form_compose_and_isolation(client, fake_mail):  # noqa: F811
    _account(client)
    r = client.post("/szablony/nowy", data={"name": "Podpis – Ala", "kind": "podpis", "subject": "",
                                            "body": "Pozdrawiam<br>Ala Nowak<br>{stopka}", "body_fmt": "html"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    from app.db import SessionLocal
    from app.models import EmailTemplate
    with SessionLocal() as db:
        fid = db.query(EmailTemplate).filter_by(kind="podpis").one().id
    page = client.get("/szablony/nowy?rodzaj=general").text
    assert 'name="footer_id"' in page and "Podpis – Ala" in page
    r = client.post("/szablony/nowy", data={"name": "Z podpisem", "kind": "general", "subject": "T",
                                            "body": "Dzień dobry<br><br>Pozdrawiam<br>{stopka}", "body_fmt": "html",
                                            "footer_id": str(fid)}, follow_redirects=False)
    assert r.status_code == 303, r.text
    with SessionLocal() as db:
        t = db.query(EmailTemplate).filter_by(name="Z podpisem").one()
        assert t.footer_id == fid and t.body_html == "Dzień dobry<br><br>{podpis}"
        tid = t.id
    page = client.get(f"/poczta/nowa?szablon={tid}").text
    assert 'id="c-podpis"' in page and "Ala Nowak" in page
    body = page.split('id="c-body"')[1].split("</textarea>")[0]
    assert "data-podpis=" in body and "Ala Nowak" in body and "{podpis}" not in body
    assert ">Podpis – Ala</option>" in page.split('id="c-podpis"')[1].split("</select>")[0]
    assert "Podpis – Ala" not in page.split('id="tpl-pick"')[1].split("</select>")[0]  # podpis nie jest szablonem maila
    # obca firma: jej podpisu nie da sie podpiac
    other = _foreign_company()
    with SessionLocal() as db:
        f = EmailTemplate(company_id=other, kind="podpis", name="Obcy", subject="", body="x", body_html="x")
        db.add(f); db.commit(); foreign = f.id
    r = client.post(f"/szablony/{tid}", data={"name": "Z podpisem", "kind": "general", "subject": "T",
                                              "body": "Dzień dobry<br><br>{podpis}", "body_fmt": "html",
                                              "footer_id": str(foreign)}, follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        assert db.get(EmailTemplate, tid).footer_id is None
    assert "Obcy" not in client.get("/szablony?rodzaj=podpis").text


def test_footer_tail_with_editor_markup(client, fake_mail):  # noqa: F811
    """Tresc z edytora (bloki <div>, zamykajace tagi na koncu) tez daje sie przepiac na {podpis}."""
    _account(client)
    client.get("/szablony")
    from app import mail_footers
    from app.db import SessionLocal
    from app.models import Company, EmailTemplate
    with SessionLocal() as db:
        c = db.query(Company).order_by(Company.id).first()
        t = EmailTemplate(company_id=c.id, kind="recurring", name="Edytowany", subject="S",
                          body_html="<div>Dzień dobry,<br><br>faktura.<br><br>Pozdrawiam<br>Monika Sadowska<br>{stopka}</div>",
                          body="x")
        t2 = EmailTemplate(company_id=c.id, kind="recurring", name="Bloki", subject="S",
                           body_html="<div>Dzień dobry</div><div>Pozdrawiam</div><div>{stopka}</div>", body="x")
        db.add_all([t, t2]); db.commit(); tid, tid2 = t.id, t2.id
        nip = c.nip
    assert mail_footers.main(["--firma", nip, "--szablon", str(tid), "--podpis", "Monika Sadowska"]) == 0
    assert mail_footers.main(["--firma", nip, "--szablon", str(tid2), "--podpis", "Monika Sadowska"]) == 0
    with SessionLocal() as db:
        assert db.get(EmailTemplate, tid).body_html == "<div>Dzień dobry,<br><br>faktura.<br><br>{podpis}</div>"
        assert db.get(EmailTemplate, tid2).body_html == "<div>Dzień dobry</div><div><br><br>{podpis}</div>"
