"""Limity planow: miejsce na dane, dokupione pakiety, 5 faktur w Start, moduly tylko do odczytu (app/quota.py)."""
import datetime as dt
from decimal import Decimal

import pytest
import sqlalchemy as sa

from tests.test_plan_change import seller  # noqa: F401
from tests.test_signup import _new_org_id, _register, anon  # noqa: F401


def _start_after_trial(oid):
    from app.db import SessionLocal
    from app.models import Organisation

    with SessionLocal() as db:
        o = db.get(Organisation, oid)
        o.plan, o.trial_ends_at = "start", dt.datetime.now() - dt.timedelta(days=1)
        db.commit()


def _company(oid):
    from app.db import SessionLocal
    from app.models import Company

    with SessionLocal() as db:
        return db.scalar(sa.select(Company.id).where(Company.organisation_id == oid))


def _contractor(company_id):
    from app.db import SessionLocal
    from app.models import Contractor

    with SessionLocal() as db:
        c = Contractor(company_id=company_id, name="Klient", is_company=True, country="PL")
        db.add(c)
        db.commit()
        return c.id


@pytest.fixture()
def small_gb(monkeypatch):
    """1 GB = 1000 bajtow, zeby latwo przekroczyc pule."""
    from app import quota
    monkeypatch.setattr(quota, "GB", 1000)


def test_limit_is_sum_of_users_and_packs(anon, client, monkeypatch):  # noqa: F811
    from app import quota
    from app.db import SessionLocal
    from app.models import Organisation, User

    _register(anon, monkeypatch, plan="firma", okres="miesiac")
    oid = _new_org_id()
    with SessionLocal() as db:
        o = db.get(Organisation, oid)
        assert quota.limit_bytes(db, o) == 10 * quota.GB  # w okresie probnym plan wybrany (Firma 10 GB)
        db.add(User(organisation_id=oid, login="mag", name="Magazyn", email="", role="magazyn", active=True,
                    password_hash="x"))
        db.add(User(organisation_id=oid, login="biuro", name="Biuro", email="", role="handlowiec", active=True,
                    password_hash="x"))
        # Konto z modulu Pracownicy (rola "pracownik", 9 zl za osobe) nie powieksza puli miejsca.
        db.add(User(organisation_id=oid, login="prac", name="Pracownik", email="", role="pracownik", active=True,
                    password_hash="x"))
        db.flush()
        assert quota.limit_bytes(db, o) == (10 + 2 + 10) * quota.GB
        o.storage_extra_gb, o.storage_extra_until = 100, dt.date.today()
        assert quota.limit_bytes(db, o) == 122 * quota.GB
        o.storage_extra_until = dt.date.today() - dt.timedelta(days=1)  # pakiet wygasl
        assert quota.limit_bytes(db, o) == 22 * quota.GB
        o.trial_ends_at = None
        o.plan = "start"
        assert quota.limit_bytes(db, o) == (1 + 1 + 1) * quota.GB  # konto magazynowe: min(2, 1 GB planu)
        o.plan = "wewnetrzny"
        assert quota.limit_bytes(db, o) is None
        db.rollback()


def test_upload_blocked_over_limit(anon, client, monkeypatch, small_gb):  # noqa: F811
    from app.db import SessionLocal
    from app.models import ContractorFile

    _register(anon, monkeypatch, plan="firma", okres="miesiac")
    oid = _new_org_id()
    _start_after_trial(oid)
    cid = _contractor(_company(oid))
    r = anon.post(f"/kontrahenci/{cid}/pliki", data={"title": "A"},
                  files={"files": ("a.pdf", b"%PDF-1.4 " + b"x" * 700, "application/octet-stream")},
                  follow_redirects=True)
    assert "Dodano plików: 1" in r.text
    r = anon.post(f"/kontrahenci/{cid}/pliki", data={"title": "B"},
                  files={"files": ("b.pdf", b"%PDF-1.4 " + b"y" * 700, "application/octet-stream")},
                  follow_redirects=True)
    assert "Brak miejsca na dane, pominięte: b.pdf" in r.text
    with SessionLocal() as db:
        assert db.query(ContractorFile).count() == 1
    # Margot (plan wewnetrzny) bez limitu
    mid = _contractor(1)
    r = client.post(f"/kontrahenci/{mid}/pliki", data={"title": "C"},
                    files={"files": ("c.pdf", b"%PDF-1.4 " + b"z" * 5000, "application/octet-stream")},
                    follow_redirects=True)
    assert "Dodano plików: 1" in r.text


def test_mail_keeps_arriving_without_attachments_over_limit(anon, client, monkeypatch, small_gb):  # noqa: F811
    from email.message import EmailMessage

    from app import quota
    from app.db import SessionLocal
    from app.mail import service as mail
    from app.models import MailAccount, MailAttachment, Organisation

    _register(anon, monkeypatch, plan="firma", okres="miesiac")
    oid = _new_org_id()
    _start_after_trial(oid)
    company_id = _company(oid)
    with SessionLocal() as db:
        o = db.get(Organisation, oid)
        o.storage_used, o.storage_checked_at = 5000, dt.datetime.now()
        acc = MailAccount(company_id=company_id, email="biuro@nowafirma.pl")
        db.add(acc)
        db.commit()
        assert quota.state(db, o)["over"]
        assert mail.quota_keep(db, acc) is False
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"], msg["Message-ID"] = "a@b.pl", acc.email, "Skan", "<q1@b.pl>"
        msg.set_content("Tresc zostaje.")
        msg.add_attachment(b"%PDF-1.4 zal", maintype="application", subtype="pdf", filename="skan.pdf")
        m = mail.store(db, acc, msg.as_bytes(), "INBOX", 7, "in", keep_data=mail.quota_keep(db, acc))
        db.commit()
        assert "Tresc zostaje" in m.body_text
        a = db.query(MailAttachment).one()
        assert not a.stored and a.size > 0
    with SessionLocal() as db:
        assert quota.mail_keep_attachments(db, 1) is True  # Margot: wewnetrzny


def test_start_invoice_limit(anon, client, monkeypatch):  # noqa: F811
    from app import quota
    from app.db import SessionLocal
    from app.models import Invoice, Organisation

    _register(anon, monkeypatch, plan="firma", okres="miesiac")
    oid = _new_org_id()
    company_id = _company(oid)
    today = dt.date.today()
    with SessionLocal() as db:
        for i in range(5):
            db.add(Invoice(company_id=company_id, kind="vat", status="issued", number=f"F/{i}", issue_date=today,
                           sale_date=today, buyer_name="K"))
        db.add(Invoice(company_id=company_id, kind="proforma", status="issued", number="PF/1", issue_date=today,
                       sale_date=today, buyer_name="K"))
        draft = Invoice(company_id=company_id, kind="vat", status="draft", issue_date=today, sale_date=today,
                        buyer_name="K")
        db.add(draft)
        db.commit()
        quota.check_invoice(db, draft)  # okres probny: bez limitu
        o = db.get(Organisation, oid)
        o.plan, o.trial_ends_at = "start", dt.datetime.now() - dt.timedelta(days=1)
        db.commit()
        assert quota.invoice_limit(db, o) == 5
        with pytest.raises(ValueError, match="5 faktur w miesiącu"):
            quota.check_invoice(db, draft)
        draft.kind = "proforma"
        quota.check_invoice(db, draft)  # proformy sie nie licza
        draft.kind = "vat"
        draft.issue_date = (today.replace(day=1) + dt.timedelta(days=40))  # nastepny miesiac
        quota.check_invoice(db, draft)
        o.plan = "faktury"
        draft.issue_date = today
        quota.check_invoice(db, draft)  # plan platny bez limitu


def test_modules_outside_plan_are_read_only_after_trial(anon, client, monkeypatch):  # noqa: F811
    from app import features
    from app.db import SessionLocal
    from app.models import Organisation

    _register(anon, monkeypatch, plan="firma", okres="miesiac")
    oid = _new_org_id()
    assert anon.post("/oferty/wzory/999/usun").status_code != 403  # okres probny: Firma ma oferty
    _start_after_trial(oid)
    page = anon.get("/oferty")
    assert page.status_code == 200 and "tylko do odczytu" in page.text
    r = anon.post("/oferty/wzory/999/usun")
    assert r.status_code == 403 and "tylko do odczytu" in r.text
    with SessionLocal() as db:
        o = db.get(Organisation, oid)
        assert "oferty" in features.readonly_keys(o) and "/oferty" not in features.blocked_paths(o)
        features.set_enabled(db, o, "oferty", False)  # wylaczone recznie w Panelu Sygnavo: zamkniete
        db.commit()
    assert anon.get("/oferty").status_code == 403


def test_buy_storage_pack(anon, client, seller, monkeypatch):  # noqa: F811
    from app import quota
    from app.db import SessionLocal
    from app.models import Invoice, Organisation

    _register(anon, monkeypatch, plan="firma", okres="miesiac")
    oid = _new_org_id()
    page = anon.get("/ustawienia/plan").text
    assert "Dokup miejsce" in page and "+100 GB" in page and "+1 TB" in page and "z 10,0 GB" in page
    r = anon.post("/ustawienia/plan/miejsce", data={"pakiet": "10"}, follow_redirects=True)
    assert "dodatkowe miejsce działa od razu" in r.text
    with SessionLocal() as db:
        o = db.get(Organisation, oid)
        assert o.storage_extra_gb == 10 and o.storage_extra_until > dt.date.today()
        assert quota.limit_bytes(db, o) == 20 * quota.GB
        inv = db.scalar(sa.select(Invoice).where(Invoice.source_ref == f"sygnavo-org:{oid}"))
        assert inv.status == "issued" and inv.total_net == Decimal("9.00") and "+10 GB" in inv.items[0].name
    # drugi pakiet: doplata do konca tego samego okresu
    r = anon.post("/ustawienia/plan/miejsce", data={"pakiet": "100"}, follow_redirects=True)
    with SessionLocal() as db:
        o = db.get(Organisation, oid)
        assert o.storage_extra_gb == 110
    assert anon.post("/ustawienia/plan/miejsce", data={"pakiet": "7"}, follow_redirects=True).status_code == 200
    with SessionLocal() as db:
        assert db.get(Organisation, oid).storage_extra_gb == 110


def test_alerts_once_per_threshold(anon, client, monkeypatch, small_gb):  # noqa: F811
    from app import quota
    from app.db import SessionLocal
    from app.models import ContractorFile, Organisation

    _register(anon, monkeypatch, plan="firma", okres="miesiac")
    oid = _new_org_id()
    _start_after_trial(oid)
    company_id = _company(oid)
    cid = _contractor(company_id)
    sent = []
    monkeypatch.setattr(quota, "_send_alert", lambda db, org, st: sent.append((org.id, st["over"])) or True)

    def add(n):
        with SessionLocal() as db:
            db.add(ContractorFile(company_id=company_id, contractor_id=cid, title="x", filename="x.pdf",
                                  content_type="application/pdf", size=n, data=b"x" * n))
            db.commit()

    add(850)
    with SessionLocal() as db:
        quota.run_job(db)
        quota.run_job(db)
    assert sent == [(oid, False)]
    add(300)
    with SessionLocal() as db:
        quota.run_job(db)
        assert db.get(Organisation, oid).storage_alert == 100
    assert sent == [(oid, False), (oid, True)]
    page = anon.get("/").text
    assert "Skończyło się miejsce na dane" in page
    subject, body = quota.alert_mail(None, {"used": 1150, "limit": 1000, "pct": 115, "over": True})
    assert "skończyło się miejsce" in subject and "Nic nie zostało usunięte" in body
