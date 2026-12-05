"""Stopka i podpis tylko w tresci szablonu (wlasciciel 2.12.2026): narzedzie wpisuje stare {stopka}/{podpis} do szablonow
(mail dla klienta bez zmian), nic nie jest doklejane przy wysylce, w programie nie ma osobnych podpisow, izolacja firm."""
import datetime as dt
import re

from test_mail import FakeSmtp, _account, fake_mail  # noqa: F401
from test_mail_order_templates import _foreign_company, _second


def _plain(msg) -> str:
    return re.sub(r"\s+", " ", msg.get_body(("plain",)).get_content())


def _legacy(db, company_id, name="Cykliczna", kind="recurring", account_id=None):
    """Stan sprzed zmiany: podpis osoby (z {stopka}) i szablon konczacy sie na {podpis}."""
    from app.models import EmailTemplate
    f = EmailTemplate(company_id=company_id, kind="podpis", name="Podpis – Monika Sadowska", subject="",
                      body_html="Pozdrawiam<br>Monika Sadowska<br>{stopka}", body="x")
    db.add(f); db.flush()
    t = EmailTemplate(company_id=company_id, kind=kind, name=name, subject="{rodzaj} {numer}", account_id=account_id,
                      body_html="<div>Dzień dobry,<br><br>w załączniku {rodzaj_b} {numer}.<br><br>"
                                "W razie pytań pozostaję do dyspozycji<br><br></div>{podpis}", body="", footer_id=f.id)
    from app.mail.service import html_to_text
    t.body = html_to_text(t.body_html)  # jak przy zapisie z edytora
    db.add(t); db.commit()
    return t.id, f.id


def test_inline_footer_keeps_recurring_mail_the_same(client, fake_mail):  # noqa: F811
    _account(client)
    a2 = _second(email="info@decor.test", name="Decor Marka")
    from app import mail_footers
    from app.db import SessionLocal
    from app.models import Company, EmailTemplate, RecurringInvoice
    with SessionLocal() as db:
        c = db.query(Company).order_by(Company.id).first()
        nip, cid = c.nip, c.id
        tid, fid = _legacy(db, cid)
    from test_recurring import _form
    r = client.post("/umowy/nowa", data=_form(mode="send", email_to="klient@x.pl", mail_account_id=str(a2),
                                              template_id=str(tid), next_date=dt.date.today().isoformat(),
                                              day_of_month=str(min(dt.date.today().day, 28))), follow_redirects=False)
    rid = int(r.headers["location"].rsplit("/", 1)[1])
    r = client.post(f"/umowy/{rid}/teraz", follow_redirects=True)
    assert FakeSmtp.sent, " ".join(re.sub(r"<[^>]+>", " ", r.text).split())[:2500]
    before = FakeSmtp.sent[-1]

    assert mail_footers.main(["--firma", nip, "--dry-run"]) == 0
    with SessionLocal() as db:
        assert "{podpis}" in db.get(EmailTemplate, tid).body_html and db.get(EmailTemplate, fid) is not None
    assert mail_footers.main(["--firma", nip]) == 0
    with SessionLocal() as db:
        t = db.get(EmailTemplate, tid)
        assert "{podpis}" not in t.body_html and "{stopka}" not in t.body_html and t.footer_id is None
        assert "Monika Sadowska" in t.body_html and "Decor Marka" in t.body_html and "{logo}" in t.body_html
        assert t.account_id == a2  # wspolny szablon dostal dane skrzynki umow i jest jej szablonem
        assert db.get(EmailTemplate, fid) is None and db.get(RecurringInvoice, rid).template_id == tid
    assert mail_footers.main(["--firma", nip]) == 0  # drugi raz: nic do zmiany

    # Ta sama umowa jeszcze raz: klient dostaje taki sam mail (poza numerem nowej faktury).
    with SessionLocal() as db:
        db.get(RecurringInvoice, rid).next_date = dt.date.today()
        db.commit()
    assert client.post(f"/umowy/{rid}/teraz", follow_redirects=False).status_code == 303
    after = FakeSmtp.sent[-1]
    num = lambda s: re.sub(r"\d+/\d+/\d+|zaplac/\S+", "N", s)  # noqa: E731
    assert num(_plain(after)) == num(_plain(before))
    ha, hb = after.get_body(("html",)).get_content(), before.get_body(("html",)).get_content()
    assert ha.count("Monika Sadowska") == 1 and "Decor Marka" in ha and "border-left:3px" in ha
    # Przycisk "Zaplac online" (gdy firma ma platnosci) dalej przed "Pozdrawiam, Monika Sadowska".
    from app import mail_templates as mt
    from app.online_pay import service as online_pay
    with SessionLocal() as db:
        t, c = db.get(EmailTemplate, tid), db.get(Company, cid)
        h = online_pay.insert_into_html(mt.render_html(t.body_html, mt.context(c)), "https://x.test/zaplac/1")
    assert h.index("Zapłać online") < h.index("Pozdrawiam") < h.index("Monika Sadowska")


def test_inline_shared_template_needs_mailbox_and_isolation(client, fake_mail):  # noqa: F811
    _account(client)
    a2 = _second(email="info@decor.test", name="Decor Marka")
    other = _foreign_company()
    from app import mail_footers
    from app.db import SessionLocal
    from app.models import Company, EmailTemplate
    with SessionLocal() as db:
        c = db.query(Company).order_by(Company.id).first()
        nip = c.nip
        tid, fid = _legacy(db, c.id, name="Ogólny z podpisem", kind="general")
        otid, ofid = _legacy(db, other, name="Obcy")
    assert mail_footers.main(["--firma", nip]) == 2  # dwie skrzynki, brak umow: nie zgaduje
    with SessionLocal() as db:
        assert "{podpis}" in db.get(EmailTemplate, tid).body_html and db.get(EmailTemplate, fid) is not None
    assert mail_footers.main(["--firma", nip, "--skrzynka", str(a2)]) == 0
    with SessionLocal() as db:
        t = db.get(EmailTemplate, tid)
        assert "{podpis}" not in t.body_html and "Decor Marka" in t.body_html and t.account_id == a2
        # obca firma bez zmian
        assert "{podpis}" in db.get(EmailTemplate, otid).body_html and db.get(EmailTemplate, ofid) is not None


def test_no_separate_footer_in_app(client, fake_mail):  # noqa: F811
    acc = _account(client)
    from app.db import SessionLocal
    from app.models import Company, EmailTemplate, MailAccount
    # Pole podpisu skrzynki zniknelo, a stary podpis w bazie nie jest doklejany przy wysylce.
    assert 'name="signature"' not in client.get(f"/ustawienia/poczta?edytuj={acc}").text
    with SessionLocal() as db:
        db.get(MailAccount, acc).signature = "Stary podpis skrzynki"
        cid = db.get(MailAccount, acc).company_id
        tid, fid = _legacy(db, cid, name="Stary", kind="general")
        db.commit()
    client.post("/poczta/nowa", data={"account_id": str(acc), "to": "k@test.pl", "cc": "", "subject": "x",
                                      "body": "Treść", "in_reply_to": "", "invoice_id": ""})
    assert "Stary podpis" not in FakeSmtp.sent[-1].get_content()
    # Nowa wiadomosc: bez pola Podpis; szablon: bez wyboru podpisu i bez znacznikow {stopka}/{podpis}.
    page = client.get("/poczta/nowa").text
    assert 'id="c-podpis"' not in page
    form = client.get("/szablony/nowy").text
    assert 'name="footer_id"' not in form and 'data-tag="{stopka}"' not in form and 'data-tag="{podpis}"' not in form
    assert '<option value="podpis"' not in form
    lst = client.get("/szablony").text
    assert "Podpis – Monika Sadowska" not in lst and '<option value="podpis"' not in lst
    # Stary szablon z {podpis} dalej dziala do czasu przepisania (nowa wiadomosc z niego ma podpis).
    page = client.get(f"/poczta/nowa?szablon={tid}").text
    body = page.split('id="c-body"')[1].split("</textarea>")[0]
    assert "Monika Sadowska" in body and "{podpis}" not in body
    # Zapis szablonu bez {podpis} zdejmuje stary podpis osoby.
    r = client.post(f"/szablony/{tid}", data={"name": "Stary", "kind": "general", "subject": "T",
                                              "body": "Dzień dobry<br><br>Pozdrawiam<br>Ala", "body_fmt": "html"},
                    follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        assert db.get(EmailTemplate, tid).footer_id is None
        assert db.query(Company).count() >= 1
