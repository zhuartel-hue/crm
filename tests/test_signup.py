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
        assert (org.trial_ends_at - dt.datetime.now(dt.UTC).replace(tzinfo=None)).days in (13, 14)
        from app import features

        assert features.in_trial(org) and features.enabled(org, "oferty")  # wybrany plan Firma w okresie probnym
        assert not features.enabled(org, "api")  # API jest dopiero w Biznes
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
                           trial_ends_at=dt.datetime.now(dt.UTC).replace(tzinfo=None) + dt.timedelta(days=2, hours=3))
        db.add(org)
        db.flush()
        db.add(User(organisation_id=org.id, login="w@probna.pl", email="w@probna.pl", role="wlasciciel",
                    password_hash=pw.hash_password("x" * 12)))
        db.commit()
        oid = org.id
    # Domyslnie (decyzja wlasciciela 2026-12-01) przypomnienia czekaja na zatwierdzenie; tu tryb automatyczny,
    # w ktorym wychodza same (zatwierdzanie: tests/test_sygnavo_mails.py).
    client.post("/operator/maile/wzor/przyp3", data={"subject": "Sygnavo: okres próbny kończy się {kiedy}",
                                                     "body": "Okres próbny {firma} kończy się {kiedy}."})
    client.post("/operator/maile/wzor/przyp1", data={"subject": "Sygnavo: okres próbny kończy się {kiedy}",
                                                     "body": "Okres próbny {firma} kończy się {kiedy}."})
    assert _send(monkeypatch) == 1
    assert "za 3 dni" in _FakeSMTP.sent[-1]["Subject"] and _FakeSMTP.sent[-1]["To"] == "w@probna.pl"
    assert _send(monkeypatch) == 0
    with SessionLocal() as db:
        org = db.get(Organisation, oid)
        org.trial_ends_at = dt.datetime.now(dt.UTC).replace(tzinfo=None) + dt.timedelta(hours=20)
        db.commit()
    assert _send(monkeypatch) == 1 and "jutro" in _FakeSMTP.sent[-1]["Subject"]
    assert _send(monkeypatch) == 0


def _register(c, monkeypatch, **over):
    _system_mailbox()
    assert c.post("/rejestracja", data=_form(c, **over)).status_code == 200
    _send(monkeypatch)
    assert c.post(_link(), follow_redirects=False).status_code == 303


def _new_org_id(email="jan@nowafirma.pl"):
    from app.db import SessionLocal
    from app.models import User

    with SessionLocal() as db:
        return db.scalar(sa.select(User.organisation_id).where(User.login == email))


def test_new_firm_cannot_open_other_firms_data(anon, client, monkeypatch):
    from app.db import SessionLocal
    from app.models import Company, Contractor, Invoice

    with SessionLocal() as db:
        margot = db.scalar(sa.select(Company).order_by(Company.id))
        k = Contractor(company_id=margot.id, name="KLIENT MARGOT")
        db.add(k)
        db.flush()
        inv = Invoice(company_id=margot.id, kind="vat", issue_date=dt.date.today(), sale_date=dt.date.today(),
                      contractor_id=k.id, buyer_name="KLIENT MARGOT")
        db.add(inv)
        db.commit()
        kid, iid, mid = k.id, inv.id, margot.id
    _register(anon, monkeypatch)
    assert anon.get(f"/kontrahenci/{kid}").status_code == 404
    assert anon.get(f"/faktury/{iid}").status_code == 404
    assert anon.get(f"/faktury/{iid}/pdf").status_code == 404
    assert "KLIENT MARGOT" not in anon.get("/kontrahenci").text + anon.get("/faktury").text
    assert anon.post(f"/firma/{mid}").status_code == 404
    assert anon.get("/operator").status_code == 404


def test_operator_deletes_signup_org_completely(anon, client, monkeypatch):
    from app import org_delete
    from app.db import SessionLocal
    from app.models import AuditLog, Company, Contractor, Invoice, InvoiceItem, Organisation, Signup, User

    _register(anon, monkeypatch)
    oid = _new_org_id()
    # Dane nowej firmy, w tym korekta wskazujaca na fakture (klucz obcy w tej samej tabeli)
    with SessionLocal() as db:
        comp = db.scalar(sa.select(Company).where(Company.organisation_id == oid))
        k = Contractor(company_id=comp.id, name="Klient testowy")
        db.add(k)
        db.flush()
        inv = Invoice(company_id=comp.id, kind="vat", issue_date=dt.date.today(), sale_date=dt.date.today(),
                      contractor_id=k.id)
        db.add(inv)
        db.flush()
        db.add(InvoiceItem(invoice_id=inv.id, name="Usługa", unit_price=100))
        db.add(Invoice(company_id=comp.id, kind="correction", issue_date=dt.date.today(),
                       sale_date=dt.date.today(), related_id=inv.id))
        db.commit()
        before = {t: db.scalar(sa.select(sa.func.count()).select_from(t)) for t in (Company, Organisation)}
    # Margot (organizacja operatora) i nieznana prosba: odmowa
    assert f'action="/operator/{oid}/usun"' in client.get(f"/operator/klient/{oid}").text
    assert 'action="/operator/1/usun"' not in client.get("/operator/klient/1").text
    r = client.post("/operator/1/usun", data={"confirm": "Margot"}, follow_redirects=True)
    assert "nie można usunąć" in r.text.lower() or "Usunąć można tylko" in r.text
    r = client.post(f"/operator/{oid}/usun", data={"confirm": "zła nazwa"}, follow_redirects=True)
    assert "Nazwa się nie zgadza" in r.text
    with SessionLocal() as db:
        name = db.get(Organisation, oid).name
    r = client.post(f"/operator/{oid}/usun", data={"confirm": name}, follow_redirects=True)
    assert "Usunięto" in r.text
    with SessionLocal() as db:
        assert db.get(Organisation, oid) is None
        assert db.scalar(sa.select(sa.func.count()).select_from(Company)) == before[Company] - 1
        assert db.scalar(sa.select(User).where(User.organisation_id == oid)) is None
        assert db.scalar(sa.select(Signup).where(Signup.organisation_id == oid)) is None
        assert db.scalar(sa.select(Contractor).where(Contractor.name == "Klient testowy")) is None
        assert db.scalar(sa.select(sa.func.count()).select_from(InvoiceItem)) == 0
        assert db.scalar(sa.select(AuditLog).where(AuditLog.action == "operator.delete_org")) is not None
        assert db.scalar(sa.select(Company).where(Company.nip == "5551859956")) is not None  # Margot zostaje
        counts, conflict = org_delete.plan(db, 1)
        assert conflict is None
    # Usunieta firma moze sie zarejestrowac ponownie
    with TestClient(anon.app) as c2:
        _register(c2, monkeypatch)


def test_contract_in_seller_company(anon, client, monkeypatch):
    import json

    from app import config
    from app.db import SessionLocal
    from app.models import Company, CompanyBrand, Contractor, RecurringInvoice

    monkeypatch.setattr(config, "SYGNAVO_SELLER_NIP", "5552144076")
    with SessionLocal() as db:
        ari = db.scalar(sa.select(Company).where(Company.nip == "5552144076"))
        db.add(CompanyBrand(company_id=ari.id, name="Sygnavo"))
        db.commit()
        ari_id = ari.id
    _register(anon, monkeypatch)
    oid = _new_org_id()
    with SessionLocal() as db:
        r = db.scalar(sa.select(RecurringInvoice).where(RecurringInvoice.source_ref == f"sygnavo-org:{oid}"))
        assert r.company_id == ari_id and not r.active and not r.invoicing and r.mode == "draft"
        assert r.interval_months == 12 and r.brand.name == "Sygnavo" and r.contract_status == "new"
        item = json.loads(r.items_json)[0]
        assert "Firma" in item["name"] and item["unit_price"] == "961.20"
        k = db.get(Contractor, r.contractor_id)
        assert k.company_id == ari_id and k.nip == NIP
    # Usuniecie firmy testowej sprzata tez umowe i kontrahenta w ARI
    with SessionLocal() as db:
        from app.models import Organisation

        name = db.get(Organisation, oid).name
    assert "Usunięto" in client.post(f"/operator/{oid}/usun", data={"confirm": name}, follow_redirects=True).text
    with SessionLocal() as db:
        assert db.scalar(sa.select(RecurringInvoice).where(RecurringInvoice.source_ref == f"sygnavo-org:{oid}")) is None
        assert db.scalar(sa.select(Contractor).where(Contractor.nip == NIP)) is None
