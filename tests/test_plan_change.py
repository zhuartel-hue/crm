"""Plan i platnosc: klient przechodzi na wyzszy plan, firma sprzedajaca wystawia fakture; kod QR do przelewu."""
import datetime as dt
import json
from decimal import Decimal

import pytest
import sqlalchemy as sa

from tests.test_signup import _new_org_id, _register, anon  # noqa: F401


@pytest.fixture()
def seller(monkeypatch):
    from app import config

    monkeypatch.setattr(config, "SYGNAVO_SELLER_NIP", "5552144076")


def _org(oid):
    from app.db import SessionLocal
    from app.models import Organisation

    with SessionLocal() as db:
        o = db.get(Organisation, oid)
        db.expunge(o)
        return o


def test_upgrade_issues_invoice_and_switches_plan(anon, client, seller, monkeypatch):  # noqa: F811
    from app.db import SessionLocal
    from app.models import Company, Invoice, Organisation, RecurringInvoice

    _register(anon, monkeypatch, plan="firma", okres="miesiac")
    oid = _new_org_id()
    page = anon.get("/ustawienia/plan").text
    assert "okres próbny do" in page and "Przejdź na Biznes" in page and "Przejdź na Firma" in page
    assert "Plan i płatność" in anon.get("/ustawienia").text
    r = anon.post("/ustawienia/plan", data={"plan": "handel"}, follow_redirects=True)
    assert "Gotowe: masz plan Handel" in r.text
    o = _org(oid)
    assert o.plan == "handel" and o.trial_ends_at is None and o.paid_until > dt.date.today()
    with SessionLocal() as db:
        ari = db.scalar(sa.select(Company).where(Company.nip == "5552144076"))
        inv = db.scalar(sa.select(Invoice).where(Invoice.source_ref == f"sygnavo-org:{oid}"))
        assert inv.company_id == ari.id and inv.status == "issued" and inv.number
        assert inv.total_net == Decimal("139.00") and inv.total_gross == Decimal("170.97")
        assert inv.ksef_status in ("", None)  # bez automatycznej wysylki do KSeF
        r = db.scalar(sa.select(RecurringInvoice).where(RecurringInvoice.source_ref == f"sygnavo-org:{oid}"))
        assert r.contract_status == "active" and not r.invoicing and not r.active
        assert "Handel" in json.loads(r.items_json)[0]["name"]
        iid = inv.id
    page = anon.get("/ustawienia/plan").text
    assert inv.number in page and "do zapłaty 170,97" in page.replace("\xa0", " ")
    pdf = anon.get(f"/ustawienia/plan/faktura/{iid}.pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    # Tylko wyzej: Firma juz niedostepna, Biznes jako doplata
    page = anon.get("/ustawienia/plan").text
    assert "Przejdź na Firma" not in page and "Dopłata za" in page
    # Margot (plan wewnetrzny) nie widzi cudzej faktury Sygnavo
    assert client.get(f"/ustawienia/plan/faktura/{iid}.pdf").status_code == 404
    assert "plan wewnętrzny" in client.get("/ustawienia/plan").text


def test_prorated_upgrade(anon, client, seller, monkeypatch):  # noqa: F811
    from app import plan_change
    from app.db import SessionLocal
    from app.models import Organisation

    _register(anon, monkeypatch, plan="firma", okres="miesiac")
    oid = _new_org_id()
    with SessionLocal() as db:
        o = db.get(Organisation, oid)
        o.plan, o.trial_ends_at, o.paid_until = "firma", None, dt.date.today() + dt.timedelta(days=14)
        db.commit()
        q = plan_change.quote(db, o, "handel")
        keys = [x["key"] for x in plan_change.options(db, o)]
    assert q["prorated"] and q["days"] == 15 and q["amount"] == Decimal("25.00")  # (139-89) * 15/30
    assert keys == ["handel", "biznes"]


def test_no_seller_configured(anon, client, monkeypatch):  # noqa: F811
    _register(anon, monkeypatch)
    assert "chwilowo niedostępna" in anon.get("/ustawienia/plan").text
    r = anon.post("/ustawienia/plan", data={"plan": "biznes"}, follow_redirects=True)
    assert "chwilowo niedostępna" in r.text or "nie można" in r.text


def test_zbp_qr_payload():
    from app import pay_qr

    p = pay_qr.payload("5552144076", "71 1020 1491 0000 4602 0132 1918", Decimal("170.97"),
                       "ARI ERDMANN WORLDS sp. z o.o.", "FV/12/11/2026")
    assert p == "5552144076|PL|71102014910000460201321918|017097|ARI ERDMANN WORLDS s|FV/12/11/2026|||"
    assert pay_qr.payload("", "123", Decimal("1"), "x", "y") == ""
    assert pay_qr.payload("", "71102014910000460201321918", Decimal("10000.00"), "x", "y") == ""
    assert pay_qr.svg(p).startswith("<svg")


def test_year_price_is_12_months_minus_10_percent():
    from app import features

    assert features.YEAR_DISCOUNT_PCT == 10
    assert [str(features.year_price(m)) for m in (0, 24, 89, 139, 199, 9)] == \
        ["0.00", "259.20", "961.20", "1501.20", "2149.20", "97.20"]


def test_yearly_upgrade_invoice_and_pack(anon, client, seller, monkeypatch):  # noqa: F811
    from app.db import SessionLocal
    from app.models import Invoice, RecurringInvoice

    _register(anon, monkeypatch, plan="firma", okres="rok")
    oid = _new_org_id()
    page = anon.get("/ustawienia/plan").text
    assert "rocznie (12 miesięcy −10%)" in page and "rocznie 1501,20 zł / os." in page
    anon.post("/ustawienia/plan", data={"plan": "handel"})
    with SessionLocal() as db:
        inv = db.scalar(sa.select(Invoice).where(Invoice.source_ref == f"sygnavo-org:{oid}"))
        assert inv.total_net == Decimal("1501.20")
        r = db.scalar(sa.select(RecurringInvoice).where(RecurringInvoice.source_ref == f"sygnavo-org:{oid}"))
        assert json.loads(r.items_json)[0]["unit_price"] == "1501.20" and r.interval_months == 12
    assert "rocznie 97,20 zł" in anon.get("/ustawienia/plan").text  # +10 GB: 9 zl / mies.


def test_second_firm_same_price_list(anon, client, seller, monkeypatch):  # noqa: F811
    """Wlasciciel 2026-12-04: kolejna firma ma ten sam cennik, osoba w dwoch firmach liczy sie dwa razy."""
    from app.db import SessionLocal
    from app.models import Company, Invoice

    _register(anon, monkeypatch, plan="firma", okres="miesiac")
    oid = _new_org_id()
    with SessionLocal() as db:
        db.add(Company(organisation_id=oid, short_name="Druga", name="DRUGA FIRMA SP. Z O.O.", nip="1132853869", street="ul. Inna 2",
                       postal_code="00-002", city="Warszawa"))
        db.commit()
    page = anon.get("/ustawienia/plan").text
    assert "1 osoba × 2 firmy = 2 konta" in page and "278,00 zł netto" in page and "każdej osoby w każdej firmie" in page
    anon.post("/ustawienia/plan", data={"plan": "handel"})
    with SessionLocal() as db:
        inv = db.scalar(sa.select(Invoice).where(Invoice.source_ref == f"sygnavo-org:{oid}"))
        assert inv.total_net == Decimal("278.00")  # 139 zl x 1 osoba x 2 firmy
        assert "1 osoba w 1 firmie" in inv.items[0].name


def test_reception_price_variant_b():
    """Wlasciciel 5.12.2026: Recepcja 49 zl za pierwszego specjaliste, 29 zl za kolejnych, max 299 zl za firme."""
    from app.appointments import reception_price
    assert [reception_price(n) for n in (0, 1, 2, 3, 9, 10, 30)] == [
        Decimal("0"), Decimal("49"), Decimal("78"), Decimal("107"), Decimal("281"), Decimal("299"), Decimal("299")]


def test_upgrade_bills_reception_per_specialist(anon, client, seller, monkeypatch):  # noqa: F811
    from app.db import SessionLocal
    from app.models import Company, Invoice, Organisation, RecurringInvoice, Resource

    _register(anon, monkeypatch, plan="firma", okres="miesiac")
    oid = _new_org_id()
    page = anon.get("/ustawienia/plan").text
    assert "Moduł Recepcja" not in page  # bez modulu nic nie doliczamy
    with SessionLocal() as db:
        db.get(Organisation, oid).features = "wizyty"
        cid = db.scalar(sa.select(Company.id).where(Company.organisation_id == oid))
        db.add_all([Resource(company_id=cid, kind="person", name=n) for n in ("Anna", "Ewa", "Ola")]
                   + [Resource(company_id=cid, kind="person", name="Była", active=False),
                      Resource(company_id=cid, kind="room", name="Gabinet 1")])
        db.commit()
    page = anon.get("/ustawienia/plan").text
    assert "Moduł Recepcja: 3 specjalistów w grafiku = 107,00 zł netto miesięcznie" in page
    assert "w tym moduł Recepcja: 107,00 zł" in page
    grafik = anon.get("/ustawienia/grafik").text
    assert "Teraz: 3 osoby = 107,00 zł" in grafik
    assert "Recepcja kosztuje" not in client.get("/ustawienia/grafik").text  # plan wewnetrzny (Margot) nie placi
    anon.post("/ustawienia/plan", data={"plan": "handel"}, follow_redirects=True)
    with SessionLocal() as db:
        inv = db.scalar(sa.select(Invoice).where(Invoice.source_ref == f"sygnavo-org:{oid}"))
        assert inv.total_net == Decimal("246.00")  # 139 zl plan + 49 + 29 + 29 Recepcja
        names = [i.name for i in inv.items]
        assert any("moduł Recepcja" in n and "3 specjalistów w grafiku" in n for n in names), names
        r = db.scalar(sa.select(RecurringInvoice).where(RecurringInvoice.source_ref == f"sygnavo-org:{oid}"))
        rec = json.loads(r.items_json)
        assert rec[-1]["unit_price"] == "107.00" and "Recepcja" in rec[-1]["name"]
