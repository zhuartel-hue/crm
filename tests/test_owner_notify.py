"""Powiadomienia dla wlasciciela Sygnavo: nowa firma, zmiana planu, koniec okresu probnego; adresy i maile
testowe w Panelu Sygnavo; wzory maili; klient ich nie widzi."""
import datetime as dt

import sqlalchemy as sa

from tests.test_plan_change import seller  # noqa: F401
from tests.test_recovery import _FakeSMTP
from tests.test_signup import _new_org_id, _register, anon  # noqa: F401


def _run(monkeypatch):
    from app import owner_notify
    from app.db import SessionLocal
    from app.mail import service as mail

    _FakeSMTP.sent = []
    monkeypatch.setattr(mail, "smtp_factory", _FakeSMTP)
    monkeypatch.setattr(mail, "connect_imap", lambda acc: (_ for _ in ()).throw(mail.MailError("x")))
    with SessionLocal() as db:
        return owner_notify.send_pending(db)


def _body(msg):
    return msg.get_body(("plain",)).get_content()


def _now():
    return dt.datetime.now(dt.UTC).replace(tzinfo=None)


def test_signup_notifies_owner_once(anon, client, monkeypatch):  # noqa: F811
    _register(anon, monkeypatch)
    assert _run(monkeypatch) == 1
    msg = _FakeSMTP.sent[-1]
    assert msg["To"] == "info@sygnavo.com" and msg["Subject"].startswith("Sygnavo: nowa firma")
    body = _body(msg)
    assert "NOWA FIRMA" in body and "5260250274" in body and "jan@nowafirma.pl" in body and "Firma (rocznie)" in body
    assert f"/operator?org={_new_org_id()}" in body
    assert _run(monkeypatch) == 0  # raz


def test_plan_change_notifies_owner(anon, client, seller, monkeypatch):  # noqa: F811
    _register(anon, monkeypatch, plan="firma", okres="miesiac")
    _run(monkeypatch)
    anon.post("/ustawienia/plan", data={"plan": "handel"})
    assert _run(monkeypatch) == 1
    msg = _FakeSMTP.sent[-1]
    assert "przechodzi na plan Handel" in msg["Subject"]
    body = _body(msg)
    assert "Start → Handel" in body and "Faktura: FV/1/12/2026, 139,00 zł netto" in body


def test_trial_end_once_and_not_old(client, monkeypatch):
    from app import password as pw
    from tests.test_recovery import _system_mailbox
    from app.db import SessionLocal
    from app.models import Organisation, User

    _system_mailbox()
    with SessionLocal() as db:
        ended = Organisation(name="Skończona", plan="start", chosen_plan="handel",
                             trial_ends_at=_now() - dt.timedelta(hours=5))
        old = Organisation(name="Dawna", plan="start", chosen_plan="handel", trial_ends_at=_now() - dt.timedelta(days=40))
        running = Organisation(name="Trwa", plan="start", chosen_plan="handel", trial_ends_at=_now() + dt.timedelta(days=5))
        db.add_all([ended, old, running])
        db.flush()
        db.add(User(organisation_id=ended.id, login="w@skonczona.pl", email="w@skonczona.pl", role="wlasciciel",
                    password_hash=pw.hash_password("x" * 12)))
        db.commit()
    assert _run(monkeypatch) == 1
    msg = _FakeSMTP.sent[-1]
    assert msg["Subject"] == "Sygnavo: koniec okresu próbnego – Skończona"
    assert "w@skonczona.pl" in _body(msg) and "Handel" in _body(msg)
    assert _run(monkeypatch) == 0


def test_operator_addresses_and_test_mails(client, monkeypatch):
    from tests.test_recovery import _system_mailbox

    _system_mailbox()
    page = client.get("/operator/powiadomienia")
    assert page.status_code == 200 and 'value="info@sygnavo.com"' in page.text
    # wzory: 4 dla wlasciciela i 3 dla klienta (aktywacja, 3 dni, 1 dzien)
    assert "okres próbny kończy się za 3 dni" in page.text and "okres próbny kończy się jutro" in page.text
    assert "potwierdź rejestrację firmy" in page.text and "Ustawienia → Plan i płatność" in page.text
    r = client.post("/operator/powiadomienia/adresy", data={"emails": "zly-adres"}, follow_redirects=True)
    assert "Nic nie zmieniono" in r.text
    r = client.post("/operator/powiadomienia/adresy", data={"emails": "info@sygnavo.com; Szef@Example.com"},
                    follow_redirects=True)
    assert "info@sygnavo.com, szef@example.com" in r.text
    r = client.post("/operator/powiadomienia/test", follow_redirects=True)
    assert "Wysyłamy 4 powiadomienia testowe" in r.text
    assert _run(monkeypatch) == 4
    assert all(m["To"] == "info@sygnavo.com, szef@example.com" for m in _FakeSMTP.sent)
    assert all(m["Subject"].startswith("[TEST] Sygnavo:") for m in _FakeSMTP.sent)
    assert "wysłane" in client.get("/operator/powiadomienia").text
    # Puste = wylaczone: powiadomienie zostaje z bledem na liscie, nic nie wychodzi
    client.post("/operator/powiadomienia/adresy", data={"emails": ""})
    assert "Najpierw wpisz adres" in client.post("/operator/powiadomienia/test", follow_redirects=True).text


def test_client_cannot_see_or_change_notifications(anon, client, monkeypatch):  # noqa: F811
    _register(anon, monkeypatch)
    assert anon.get("/operator/powiadomienia").status_code == 404
    assert anon.post("/operator/powiadomienia/adresy", data={"emails": "zly@haker.pl"}).status_code == 404
    assert anon.post("/operator/powiadomienia/test").status_code == 404
    from app import owner_notify
    from app.db import SessionLocal

    with SessionLocal() as db:
        assert owner_notify.recipients(db) == ["info@sygnavo.com"]


def test_deleting_test_firm_removes_its_notices(anon, client, monkeypatch):  # noqa: F811
    from app.db import SessionLocal
    from app.models import Organisation, SygnavoNotice

    _register(anon, monkeypatch)
    oid = _new_org_id()
    with SessionLocal() as db:
        assert db.scalar(sa.select(sa.func.count()).where(SygnavoNotice.org_ref == oid)) == 1
        name = db.get(Organisation, oid).name
    assert "Usunięto" in client.post(f"/operator/{oid}/usun", data={"confirm": name}, follow_redirects=True).text
    with SessionLocal() as db:
        assert db.scalar(sa.select(sa.func.count()).where(SygnavoNotice.org_ref == oid)) == 0


def test_operator_user_table_scrolls_on_phone(client):
    # Tabela uzytkownikow w karcie firmy jest szersza niz telefon; karta ma overflow:hidden, wiec przewija sie owijka.
    page = client.get("/operator/klient/1").text
    assert ".op-sec .tbl-wrap{overflow-x:auto" in page and '<div class="tbl-wrap"><table class="op-users">' in page
