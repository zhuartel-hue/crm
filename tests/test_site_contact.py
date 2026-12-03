"""Formularz kontaktowy na sygnavo.com: ochrona przed botami, limity, mail do wlasciciela z Reply-To nadawcy,
kontrahent z notatka w firmie sprzedajacej Sygnavo, CORS tylko dla strony, bez cookies."""
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from tests.test_owner_notify import _body, _run
from tests.test_plan_change import seller  # noqa: F401
from tests.test_recovery import _system_mailbox

ORIGIN = "https://sygnavo.com"


@pytest.fixture()
def anon(client, monkeypatch):
    from app import site_contact

    monkeypatch.setattr(site_contact, "MIN_FILL_SECONDS", 0)
    from app.main import app

    with TestClient(app) as c:
        yield c


def _data(c, **over):
    t = c.get("/strona/kontakt/token", headers={"Origin": ORIGIN}).json()["t"]
    d = dict(t=t, strona="", imie="Jan Nowak", firma="Nowa Firma sp. z o.o.", email="Jan@NowaFirma.pl",
             telefon="600 100 200", temat="wdrozenie", wiadomosc="Chcemy przenieść dane z Firmao. Jak to wygląda?")
    d.update(over)
    return d


def _post(c, data, js=True):
    return c.post("/strona/kontakt", data={**data, "js": "1" if js else ""}, headers={"Origin": ORIGIN})


def test_token_cors_and_no_cookies(anon):
    r = anon.get("/strona/kontakt/token", headers={"Origin": ORIGIN})
    assert r.status_code == 200 and r.json()["t"] and r.json()["turnstile"] == ""
    assert r.headers["access-control-allow-origin"] == ORIGIN
    assert "set-cookie" not in r.headers
    other = anon.get("/strona/kontakt/token", headers={"Origin": "https://zla-strona.pl"})
    assert "access-control-allow-origin" not in other.headers


def test_submit_mails_owner_with_reply_to_and_creates_lead(anon, client, seller, monkeypatch):  # noqa: F811
    from app.db import SessionLocal
    from app.models import Company, Contractor, ContractorNote

    _system_mailbox()
    r = _post(anon, _data(anon))
    assert r.status_code == 200 and r.json()["ok"] is True, r.text
    assert r.headers["access-control-allow-origin"] == ORIGIN and "set-cookie" not in r.headers
    assert _run(monkeypatch) == 1
    from tests.test_recovery import _FakeSMTP

    msg = _FakeSMTP.sent[-1]
    assert msg["To"] == "info@sygnavo.com" and msg["Reply-To"] == "jan@nowafirma.pl"
    assert msg["Subject"] == "Sygnavo: wiadomość ze strony – Wdrożenie i przeniesienie danych – Nowa Firma sp. z o.o."
    body = _body(msg)
    assert "Chcemy przenieść dane z Firmao" in body and "Telefon: 600 100 200" in body and "/kontrahenci/" in body
    with SessionLocal() as db:
        seller_id = db.scalar(sa.select(Company.id).where(Company.nip == "5552144076"))
        c = db.scalar(sa.select(Contractor).where(Contractor.source_ref == "strona-kontakt"))
        assert c.company_id == seller_id and c.name == "Nowa Firma sp. z o.o." and c.email == "jan@nowafirma.pl"
        assert c.next_contact is not None
        note = db.scalar(sa.select(ContractorNote).where(ContractorNote.contractor_id == c.id))
        assert "Wdrożenie i przeniesienie danych" in note.text and note.author == "sygnavo.com"
    # Druga wiadomosc od tej samej osoby: ten sam kontrahent, nowa notatka.
    assert _post(anon, _data(anon, wiadomosc="I jeszcze jedno pytanie o cennik.")).json()["ok"]
    with SessionLocal() as db:
        assert db.scalar(sa.select(sa.func.count(Contractor.id)).where(Contractor.source_ref == "strona-kontakt")) == 1
        assert db.scalar(sa.select(sa.func.count(ContractorNote.id)).where(ContractorNote.source_ref == "strona-kontakt")) == 2


def test_without_seller_only_mail(anon, client, monkeypatch):
    from app.db import SessionLocal
    from app.models import Contractor

    _system_mailbox()
    assert _post(anon, _data(anon)).json()["ok"]
    assert _run(monkeypatch) == 1
    with SessionLocal() as db:
        assert db.scalar(sa.select(Contractor.id).where(Contractor.source_ref == "strona-kontakt")) is None


@pytest.mark.parametrize("over", [{"strona": "http://spam"}, {"t": "123.abc"}, {"t": ""}])
def test_bots_rejected(anon, client, over):
    from app.db import SessionLocal
    from app.models import SygnavoNotice

    r = _post(anon, _data(anon, **over))
    assert r.status_code == 400 and r.json()["ok"] is False
    with SessionLocal() as db:
        assert db.scalar(sa.select(SygnavoNotice.id).where(SygnavoNotice.kind == "kontakt")) is None


def test_too_fast_rejected(client):
    from app.main import app

    with TestClient(app) as c:
        assert _post(c, _data(c)).status_code == 400  # MIN_FILL_SECONDS = 3


@pytest.mark.parametrize("over,field", [({"imie": "J"}, "imie"), ({"email": "jan@"}, "email"),
                                         ({"telefon": "123"}, "telefon"), ({"wiadomosc": "hej"}, "wiadomosc"),
                                         ({"wiadomosc": "http://a http://b http://c http://d tanio"}, "wiadomosc")])
def test_validation(anon, client, over, field):
    r = _post(anon, _data(anon, **over))
    assert r.status_code == 400 and r.json()["field"] == field


def test_rate_limit(anon, client):
    for i in range(5):
        assert _post(anon, _data(anon, email=f"osoba{i}@firma.pl")).status_code == 200
    r = _post(anon, _data(anon, email="szosta@firma.pl"))
    assert r.status_code == 429


def test_without_js_plain_page(anon, client):
    r = _post(anon, _data(anon), js=False)
    assert r.status_code == 200 and "Dziękujemy" in r.text and "sygnavo.com/kontakt" in r.text
