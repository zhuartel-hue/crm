"""Odzyskiwanie dostepu: link "Nie pamietam hasla", kody zapasowe 2FA, zapasowy e-mail, komenda awaryjna."""
import datetime as dt
import re

import sqlalchemy as sa
from fastapi.testclient import TestClient


def _user(login="kasia@firma.pl", password="haslo-kasi-123", role="handlowiec", recovery_email=""):
    from app import password as pw
    from app.db import SessionLocal
    from app.models import Organisation, User

    with SessionLocal() as db:
        org = db.scalar(sa.select(Organisation).order_by(Organisation.id))
        u = User(organisation_id=org.id, login=login, email=login, role=role, recovery_email=recovery_email,
                 password_hash=pw.hash_password(password))
        db.add(u)
        db.commit()
        return u.id


def _system_mailbox():
    from app.db import SessionLocal
    from app.models import Company, MailAccount

    with SessionLocal() as db:
        comp = db.scalar(sa.select(Company).order_by(Company.id))
        db.add(MailAccount(company_id=comp.id, email="info@sygnavo.com", username="info@x.pl", imap_host="imap.x",
                           smtp_host="smtp.x", password_enc=""))
        db.commit()


class _FakeSMTP:
    sent = []

    def __init__(self, acc):
        pass

    def send_message(self, msg):
        _FakeSMTP.sent.append(msg)

    def quit(self):
        pass


def _send_jobs(monkeypatch):
    from app import recovery
    from app.db import SessionLocal
    from app.mail import service as mail

    _FakeSMTP.sent = []
    monkeypatch.setattr(mail, "smtp_factory", _FakeSMTP)
    monkeypatch.setattr(mail, "connect_imap", lambda acc: (_ for _ in ()).throw(mail.MailError("x")))
    with SessionLocal() as db:
        return recovery.send_pending(db)


def _codes(page):
    pre = page.split("<pre", 1)[1].split("</pre>", 1)[0]
    return re.findall(r"\b[a-z2-9]{5}-[a-z2-9]{5}\b", pre)


def _app_client():
    from app.main import app
    return TestClient(app)


def test_login_page_has_forgot_link(client):
    c = _app_client()
    assert "/login/haslo" in c.get("/login").text
    assert c.get("/login/haslo").status_code == 200


def test_reset_flow_for_any_user(client, monkeypatch):
    uid = _user(recovery_email="zapas@poczta.pl")
    _system_mailbox()
    c = _app_client()
    # ta sama odpowiedz dla istniejacego i nieistniejacego konta
    a = c.post("/login/haslo", data={"login": "nikt@nigdzie.pl"}).text
    b = c.post("/login/haslo", data={"login": "KASIA@firma.pl"}).text
    assert a == b and "Jeśli to konto istnieje" in b
    assert _send_jobs(monkeypatch) == 1
    msg = _FakeSMTP.sent[0]
    assert "kasia@firma.pl" in msg["To"] and "zapas@poczta.pl" in msg["To"]
    token = re.search(r"/login/haslo/(\S+)", msg.get_content()).group(1)
    # krotkie haslo odrzucone, poprawne zapisane
    assert c.post(f"/login/haslo/{token}", data={"new": "krotkie", "repeat": "krotkie"}).status_code == 400
    r = c.post(f"/login/haslo/{token}", data={"new": "nowe-haslo-kasi", "repeat": "nowe-haslo-kasi"},
               follow_redirects=False)
    assert r.status_code == 303 and "Hasło zmienione" in c.get("/login").text
    # link jednorazowy
    assert c.get(f"/login/haslo/{token}").status_code == 410
    c2 = _app_client()
    assert c2.post("/login", data={"login": "kasia@firma.pl", "password": "nowe-haslo-kasi"},
                   follow_redirects=False).headers["location"] == "/"
    assert c2.post("/login", data={"login": "kasia@firma.pl", "password": "haslo-kasi-123"}).status_code == 401
    from app.db import SessionLocal
    from app.models import User
    with SessionLocal() as db:
        assert db.get(User, uid).reset_nonce == ""


def test_reset_link_expires_and_forged_token_rejected(client):
    from app import recovery
    from app.db import SessionLocal
    from app.models import User

    uid = _user(login="ola@firma.pl")
    with SessionLocal() as db:
        recovery.request_reset(db, "ola@firma.pl")
        u = db.get(User, uid)
        token = recovery.make_token(u)
        assert recovery.user_for_token(db, token) is not None
        assert recovery.user_for_token(db, token[:-1] + ("0" if token[-1] != "0" else "1")) is None
        assert recovery.user_for_token(db, f"{uid}.{u.reset_nonce}.") is None
        u.reset_expires = recovery.now() - dt.timedelta(seconds=1)
        db.commit()
        assert recovery.user_for_token(db, token) is None


def test_reset_without_system_mailbox_sends_nothing(client, monkeypatch):
    _user(login="ela@firma.pl")
    c = _app_client()
    c.post("/login/haslo", data={"login": "ela@firma.pl"})
    assert _send_jobs(monkeypatch) == 0 and _FakeSMTP.sent == []


def test_reset_cooldown(client, monkeypatch):
    _user(login="ula@firma.pl")
    _system_mailbox()
    c = _app_client()
    c.post("/login/haslo", data={"login": "ula@firma.pl"})
    c.post("/login/haslo", data={"login": "ula@firma.pl"})
    assert _send_jobs(monkeypatch) == 1


def test_backup_codes_login_once_and_keep_2fa(client):
    from app import totp

    _user(login="jan@firma.pl", password="haslo-jana-123")
    c = _app_client()
    c.post("/login", data={"login": "jan@firma.pl", "password": "haslo-jana-123"})
    c.post("/konto/2fa/start")
    secret = c.get("/konto").text.split("<code>")[1].split("</code>")[0]
    page = c.post("/konto/2fa/wlacz", data={"code": totp.now_code(secret)}).text
    codes = _codes(page)
    assert len(set(codes)) == 10
    again = c.get("/konto").text
    assert "Pobierz kody" not in again and codes[0] not in again and "zostało 10 z 10" in again  # tylko raz

    def login_with(code):
        c3 = _app_client()
        assert c3.post("/login", data={"login": "jan@firma.pl", "password": "haslo-jana-123"},
                       follow_redirects=False).headers["location"] == "/login/kod"
        return c3, c3.post("/login/kod", data={"code": code}, follow_redirects=False)

    c3, r = login_with(codes[0].upper().replace("-", " "))
    assert r.status_code == 303 and r.headers["location"] == "/konto#2fa"
    assert "zostało 9 z 10" in c3.get("/konto").text
    _, r = login_with(codes[0])
    assert r.status_code == 401  # zuzyty
    _, r = login_with("abcde-fghjk")
    assert r.status_code == 401
    # nowe kody: stare przestaja dzialac
    page = c.post("/konto/2fa/kody", data={"code": totp.now_code(secret)}).text
    fresh = _codes(page)
    assert len(set(fresh)) == 10
    _, r = login_with(codes[1])
    assert r.status_code == 401
    _, r = login_with(fresh[0])
    assert r.status_code == 303


def test_recovery_email_on_account(client):
    from app.db import SessionLocal
    from app.models import User

    assert client.post("/konto/email-zapasowy", data={"email": "zle"}).status_code == 200
    client.post("/konto/email-zapasowy", data={"email": "Szef.Prywatny@Gmail.com"})
    with SessionLocal() as db:
        assert db.scalar(sa.select(User.recovery_email).where(User.login == "admin")) == "szef.prywatny@gmail.com"
    assert "szef.prywatny@gmail.com" in client.get("/konto").text


def test_emergency_command(client, capsys):
    from app import konto_awaryjne
    from app import password as pw
    from app.db import SessionLocal
    from app.models import User

    uid = _user(login="szef@firma.pl", role="wlasciciel")
    with SessionLocal() as db:
        u = db.get(User, uid)
        u.totp_secret_enc, u.recovery_codes, u.failed_logins = "x", '["y"]', 3
        u.locked_until = dt.datetime(2100, 1, 1)
        db.commit()
    assert konto_awaryjne.main(["lista"]) == 0
    out = capsys.readouterr().out
    assert "szef@firma.pl" in out and "2FA: tak" in out
    assert konto_awaryjne.main(["haslo", "szef@firma.pl"]) == 0
    new = re.search(r"Nowe hasło: (\S+)", capsys.readouterr().out).group(1)
    assert konto_awaryjne.main(["wylacz-2fa", "SZEF@firma.pl"]) == 0
    with SessionLocal() as db:
        u = db.get(User, uid)
        assert pw._verify_hash(new, u.password_hash) and u.must_change_password
        assert u.totp_secret_enc == "" and u.recovery_codes == "" and u.locked_until is None
    assert konto_awaryjne.main(["haslo", "nikt@nigdzie.pl"]) == 1


def test_firm_owner_sends_link_and_user_gets_notice(client):
    from app.db import SessionLocal
    from app.models import User

    uid = _user(login="piotr@firma.pl")
    client.post(f"/ustawienia/uzytkownicy/{uid}/link")
    client.post(f"/ustawienia/uzytkownicy/{uid}/haslo", data={"password": "tymczasowe-123"})
    with SessionLocal() as db:
        u = db.get(User, uid)
        assert u.reset_mail_pending and "Nadano nowe hasło" in u.account_notice
