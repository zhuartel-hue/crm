"""Samodzielna rejestracja firmy: formularz, CAPTCHA, limity, link z e-maila, nowa pusta organizacja,
okres probny (pelna wersja) i przejscie na Start, przypomnienia, izolacja od Margot/ARI."""
import datetime as dt
import re

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from tests.test_recovery import _FakeSMTP, _system_mailbox

NIP = "5260250274"  # poprawna suma kontrolna, nie ma go w bazie testowej


@pytest.fixture()
def anon(client, monkeypatch):
    from app import config, signup

    monkeypatch.setattr(config, "SIGNUP_OPEN", True)
    monkeypatch.setattr(signup, "MIN_FILL_SECONDS", 0)
    from app.main import app

    with TestClient(app) as c:
        yield c


def _form(c, **over):
    page = c.get("/rejestracja").text
    a, b = map(int, re.search(r"Ile to (\d+) \+ (\d+)\?", page).groups())
    token = re.search(r'name="t" value="([^"]+)"', page).group(1)
    data = dict(t=token, wynik=str(a + b), strona="", nip=NIP, name="NOWA FIRMA SPÓŁKA Z OGRANICZONĄ ODPOWIEDZIALNOŚCIĄ",
                street="ul. Testowa 1", postal_code="00-001", city="Warszawa", person="Jan Nowak",
                email="jan@nowafirma.pl", password="bardzo-tajne-1", repeat="bardzo-tajne-1", plan="firma",
                okres="rok", zgoda="1", bank_account="")
    data.update(over)
    return data


def _send(monkeypatch):
    from app import signup
    from app.db import SessionLocal
    from app.mail import service as mail

    _FakeSMTP.sent = []
    monkeypatch.setattr(mail, "smtp_factory", _FakeSMTP)
    monkeypatch.setattr(mail, "connect_imap", lambda acc: (_ for _ in ()).throw(mail.MailError("x")))
    with SessionLocal() as db:
        return signup.send_pending(db)


def _link():
    body = _FakeSMTP.sent[-1].get_body(("plain",)).get_content()
    return re.search(r"(/rejestracja/potwierdz/\S+)", body).group(1)


def test_closed_by_default(client):
    r = client.get("/rejestracja")
    assert r.status_code == 503 and "ruszy już niedługo" in r.text
    assert "Zarejestruj firmę" not in client.get("/login").text


def test_full_signup_creates_empty_org(anon, client, monkeypatch):
    _system_mailbox()
    assert 'href="/rejestracja"' in anon.get("/login").text
    r = anon.post("/rejestracja", data=_form(anon))
    assert r.status_code == 200 and "Sprawdź skrzynkę" in r.text
    assert _send(monkeypatch) == 1
    msg = _FakeSMTP.sent[-1]
    assert msg["To"] == "jan@nowafirma.pl" and "potwierdź" in msg["Subject"]
    link = _link()
    # GET tylko pokazuje przycisk (skanery poczty nie aktywuja konta)
    page = anon.get(link)
    assert page.status_code == 200 and "Aktywuj konto" in page.text
    from app.db import SessionLocal
    from app.models import Organisation, User

    with SessionLocal() as db:
        assert db.scalar(sa.select(User).where(User.login == "jan@nowafirma.pl")) is None
    r = anon.post(link, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    start = anon.get("/")
    assert start.status_code == 200 and "Witaj w Sygnavo" in start.text
    # Widzi tylko swoja firme, zero danych Margot/ARI
    assert "NOWA FIRMA" in start.text and "Margot" not in start.text and "ARI ERDMANN" not in start.text
    assert "Margot" not in anon.get("/kontrahenci").text
    with SessionLocal() as db:
        u = db.scalar(sa.select(User).where(User.login == "jan@nowafirma.pl"))
        org = db.get(Organisation, u.organisation_id)
        assert u.role == "wlasciciel" and org.plan == "start" and org.chosen_plan == "firma"
        assert org.billing_period == "rok" and org.terms_version and org.terms_accepted_by == "jan@nowafirma.pl"
        assert (org.trial_ends_at - dt.datetime.now(dt.UTC).replace(tzinfo=None)).days in (29, 30)
        from app import features

        assert features.in_trial(org) and features.enabled(org, "api")  # pelna wersja w okresie probnym
        org.trial_ends_at = dt.datetime(2020, 1, 1)
        db.commit()
        assert not features.enabled(org, "oferty") and features.enabled(org, "koszty")  # potem Start
    # Link dziala raz
    assert "już aktywne" in anon.get(link).text
    # Ten sam NIP i e-mail drugi raz: odmowa (okres probny raz na NIP)
    with TestClient(anon.app) as c2:
        r = c2.post("/rejestracja", data=_form(c2, email="inny@nowafirma.pl"))
        assert r.status_code == 400 and "NIP" in r.text
        r = c2.post("/rejestracja", data=_form(c2, nip="1234563218"))
        assert r.status_code == 400 and "ma już konto" in r.text


def test_margot_nip_and_admin_login_blocked(anon):
    r = anon.post("/rejestracja", data=_form(anon, nip="5551859956"))
    assert r.status_code == 400 and "ma już konto" in r.text
    r = anon.post("/rejestracja", data=_form(anon, email="admin"))
    assert r.status_code == 400


def test_captcha_honeypot_and_validation(anon):
    assert anon.post("/rejestracja", data=_form(anon, wynik="999")).status_code == 400
    assert anon.post("/rejestracja", data=_form(anon, strona="spam.example")).status_code == 400
    r = anon.post("/rejestracja", data=_form(anon, repeat="inne-haslo-12"))
    assert r.status_code == 400 and "nie są takie same" in r.text
    r = anon.post("/rejestracja", data=_form(anon, zgoda=""))
    assert r.status_code == 400 and "Umowę powierzenia" in r.text
    r = anon.post("/rejestracja", data=_form(anon, nip="1234567890"))
    assert r.status_code == 400 and "NIP" in r.text


def test_rate_limit_per_ip(anon):
    codes = [anon.post("/rejestracja", data=_form(anon, email=f"x{i}@firma{i}.pl")).status_code for i in range(7)]
    assert codes[:5] == [200] * 5 and codes[5] == 429


def test_bad_and_expired_link(anon, monkeypatch):
    assert anon.get("/rejestracja/potwierdz/1.abc.def").status_code == 410
    _system_mailbox()
    anon.post("/rejestracja", data=_form(anon))
    _send(monkeypatch)
    link = _link()
    assert anon.get(link[:-2] + "xx").status_code == 410
    from app.db import SessionLocal
    from app.models import Signup

    with SessionLocal() as db:
        s = db.scalar(sa.select(Signup))
        s.expires_at = dt.datetime(2020, 1, 1)
        db.commit()
    assert "wygasł" in anon.get(link).text
    anon.post(link)
    with SessionLocal() as db:
        assert db.scalar(sa.select(Signup)).confirmed_at is None


def test_test_panel_shows_link_and_sends_nothing(client, monkeypatch):
    from app import config, signup

    monkeypatch.setattr(config, "TEST_PANEL", True)
    monkeypatch.setattr(signup, "MIN_FILL_SECONDS", 0)
    from app.main import app

    with TestClient(app) as c:
        r = c.post("/rejestracja", data=_form(c))
        assert "Panel testowy nie wysyła maili" in r.text
        link = re.search(r'href="[^"]*(/rejestracja/potwierdz/[^"]+)"', r.text).group(1)
        assert c.post(link, follow_redirects=False).status_code == 303
    _system_mailbox()
    assert _send(monkeypatch) == 0


def test_nip_lookup_endpoint_limited(anon, monkeypatch):
    from app import nip_lookup

    monkeypatch.setattr(nip_lookup, "company_data", lambda nip, db: {"nip": nip, "name": "X", "street": "",
                                                                     "postal_code": "", "city": "Y", "bank_account": ""})
    r = anon.get(f"/rejestracja/nip?nip={NIP}")
    assert r.status_code == 200 and r.json()["name"] == "X" and "taken" not in r.json()
    assert anon.get("/rejestracja/nip?nip=5551859956").json().get("taken") is True
    for _ in range(28):
        anon.get(f"/rejestracja/nip?nip={NIP}")
    assert anon.get(f"/rejestracja/nip?nip={NIP}").status_code == 429


def test_trial_reminders_once(client, monkeypatch):
    from app.db import SessionLocal
    from app.models import Organisation, User
    from app import password as pw

    _system_mailbox()
    with SessionLocal() as db:
        org = Organisation(name="Próbna", plan="start", chosen_plan="handel",
                           trial_ends_at=dt.datetime.now(dt.UTC).replace(tzinfo=None) + dt.timedelta(days=6, hours=3))
        db.add(org)
        db.flush()
        db.add(User(organisation_id=org.id, login="w@probna.pl", email="w@probna.pl", role="wlasciciel",
                    password_hash=pw.hash_password("x" * 12)))
        db.commit()
        oid = org.id
    assert _send(monkeypatch) == 1
    assert "za 7 dni" in _FakeSMTP.sent[-1]["Subject"] and _FakeSMTP.sent[-1]["To"] == "w@probna.pl"
    assert _send(monkeypatch) == 0
    with SessionLocal() as db:
        org = db.get(Organisation, oid)
        org.trial_ends_at = dt.datetime.now(dt.UTC).replace(tzinfo=None) + dt.timedelta(hours=20)
        db.commit()
    assert _send(monkeypatch) == 1 and "jutro" in _FakeSMTP.sent[-1]["Subject"]
    assert _send(monkeypatch) == 0
