"""Kilka kont bankowych firmy: jedno domyslne, wybor konta na dokumencie, kopia konta na wystawionej fakturze."""
import datetime as dt

import sqlalchemy as sa

from test_app import _new_invoice
from test_recurring import _form as _recurring_form

MARGOT = "89 1020 1491 0000 4802 0132 0720"  # z seed.py (konto firmy 1)
EUR = "PL61109010140000071219812874"
EUR_FMT = "61 1090 1014 0000 0712 1981 2874"


def _accounts(company_id=1):
    from app import bank_accounts
    from app.db import SessionLocal
    with SessionLocal() as db:
        return [(a.id, a.account, a.bank_name, a.label, a.is_default)
                for a in bank_accounts.for_company(db, company_id)]


def _add(client, account=EUR, **kw):
    data = {"label": "EUR", "bank_name": "Santander", "account": account, **kw}
    r = client.post("/ustawienia/konta", data=data, follow_redirects=False)
    assert r.status_code == 303
    from app.bank_accounts import same
    return [a for a in _accounts() if same(a[1], account)][0][0]


def _company(cid=1):
    from app.db import SessionLocal
    from app.models import Company
    with SessionLocal() as db:
        c = db.get(Company, cid)
        return c.bank_account, c.bank_name


def test_existing_account_becomes_first_default_and_settings_show_list(client):
    rows = _accounts()
    assert [(r[1], r[2], r[4]) for r in rows] == [(MARGOT, "PKO BP", True)]
    page = client.get("/ustawienia").text
    assert 'id="konta"' in page and MARGOT in page and "Dodaj konto" in page
    # na fakturze z jednym kontem nie ma wyboru (bez zmian wobec tego, co bylo)
    assert 'name="bank_account_id"' not in client.get("/faktury/nowa").text


def test_add_second_account_and_change_default(client):
    aid = _add(client)
    rows = _accounts()
    assert len(rows) == 2 and rows[0][1] == MARGOT and rows[0][4] and not rows[1][4]
    assert rows[1][1] == EUR_FMT  # numer zapisany w grupach, bez PL
    assert _company() == (MARGOT, "PKO BP")
    # duplikat (inny zapis tego samego numeru) odrzucony
    client.post("/ustawienia/konta", data={"account": EUR_FMT.replace(" ", ""), "label": "x", "bank_name": ""})
    assert len(_accounts()) == 2
    client.post(f"/ustawienia/konta/{aid}/domyslne")
    assert _company() == (EUR_FMT, "Santander")
    assert [r[4] for r in _accounts() if r[0] == aid] == [True]
    assert sum(r[4] for r in _accounts()) == 1
    # usuniecie domyslnego: domyslne zostaje pierwsze z pozostalych
    client.post(f"/ustawienia/konta/{aid}/usun")
    assert _company() == (MARGOT, "PKO BP") and len(_accounts()) == 1


def test_old_settings_form_fields_do_not_touch_account(client):
    page = client.get("/ustawienia").text
    assert 'name="bank_account"' not in page
    client.post("/ustawienia", data={"short_name": "Margot", "name": "ARKADIUSZ ERDMANN", "bank_account": "1",
                                     "bank_name": "X", "default_payment_days": "7", "pattern_vat": "FV/{nr}/{MM}/{RRRR}",
                                     "pattern_margin": "FM/{nr}", "pattern_correction": "FK/{nr}",
                                     "pattern_advance": "FZ/{nr}", "pattern_proforma": "PRO/{nr}", "pattern_wz": "WZ/{nr}",
                                     "pattern_pz": "PZ/{nr}", "pattern_offer": "OF/{nr}"})
    assert _company() == (MARGOT, "PKO BP")


def test_chosen_account_goes_to_pdf_qr_ksef_and_stays_after_default_change(client):
    from app import pdf, payment_qr, payments
    from app.db import SessionLocal
    from app.ksef import fa3
    from app.models import Invoice

    aid = _add(client)
    form = client.get("/faktury/nowa").text
    assert 'name="bank_account_id"' in form and "EUR · Santander: " + EUR_FMT in form
    default_id = [r[0] for r in _accounts() if r[4]][0]
    assert f'<option value="{default_id}" selected' in form  # domyslne podpowiedziane
    chosen = _new_invoice(client, "vat", bank_account_id=str(aid))
    plain = _new_invoice(client, "vat")  # bez wyboru: konto domyslne z dnia wystawienia
    with SessionLocal() as db:
        inv = db.get(Invoice, chosen)
        assert (inv.bank_account, inv.bank_name) == (EUR_FMT, "Santander")
        assert db.get(Invoice, plain).bank_account == MARGOT
    # zmiana konta domyslnego nie zmienia wystawionych faktur
    client.post(f"/ustawienia/konta/{aid}/domyslne")
    with SessionLocal() as db:
        inv, other = db.get(Invoice, chosen), db.get(Invoice, plain)
        html = pdf.render_invoice_html(other)
        assert MARGOT in html and EUR_FMT not in html
        html = pdf.render_invoice_html(inv)
        assert EUR_FMT in html and "Santander" in html
        assert "61109010140000071219812874" in payment_qr.transfer_string(inv)
        assert "89102014910000480201320720" in payment_qr.transfer_string(other)
        xml = fa3.build(other).decode()
        assert "<NrRB>89102014910000480201320720</NrRB>" in xml and "<NazwaBanku>PKO BP</NazwaBanku>" in xml
        xml = fa3.build(inv).decode()
        assert "<NrRB>61109010140000071219812874</NrRB>" in xml and "<NazwaBanku>Santander</NazwaBanku>" in xml
        assert EUR_FMT in payments.reminder_draft(inv)[1]
    assert f"Konto:</span> {EUR_FMT}" in client.get(f"/faktury/{chosen}").text


def test_draft_follows_choice_and_derived_documents_keep_account(client):
    from app import services
    from app.db import SessionLocal
    from app.models import Invoice

    aid = _add(client)
    draft = _new_invoice(client, "proforma", bank_account_id=str(aid), action="draft")
    edit = client.get(f"/faktury/{draft}/edytuj").text
    assert f'<option value="{aid}" selected' in edit
    with SessionLocal() as db:
        services.issue_invoice(db, "test", draft, auto_ksef=False)
        assert db.get(Invoice, draft).bank_account == EUR_FMT
        vat_id = services.start_from_proforma(db, "test", draft).id
        assert db.get(Invoice, vat_id).bank_account == EUR_FMT
    # kopia faktury z kontem, ktorego firma juz nie ma: konto domyslne
    issued = _new_invoice(client, "vat", bank_account_id=str(aid))
    client.post(f"/ustawienia/konta/{aid}/usun")
    r = client.post(f"/faktury/{issued}/kopiuj", follow_redirects=False)
    copy_id = int(r.headers["location"].split("/")[2])
    with SessionLocal() as db:
        assert db.get(Invoice, copy_id).bank_account == ""
        assert db.get(Invoice, issued).bank_account == EUR_FMT  # wystawiona zostaje bez zmian
    # szkic z kontem spoza listy: na edycji zostaje jako "z dokumentu"
    with SessionLocal() as db:
        d = db.get(Invoice, copy_id)
        d.bank_account, d.bank_name = "00 1111 2222 3333 4444 5555 6666", ""
        db.commit()
    _add(client, account="PL27114020040000300201355387")
    edit = client.get(f"/faktury/{copy_id}/edytuj").text
    assert '<option value="keep" selected>00 1111 2222 3333 4444 5555 6666' in edit


def test_api_draft_with_account_and_company_list(client):
    from app import services
    from app.db import SessionLocal

    aid = _add(client)
    with SessionLocal() as db:
        comps = services.list_companies(db)
        assert [a["account"] for a in comps[0]["bank_accounts"]] == [MARGOT, EUR_FMT]
        inv = services.create_invoice_draft(db, "test", dict(
            company=1, buyer={"name": "Klient"}, items=[dict(name="x", quantity=1, unit_price="10", vat_rate="23")],
            bank_account_id=aid))
        assert services.invoice_dict(inv)["bank_account"] == EUR_FMT
        other = [a["id"] for a in comps[1]["bank_accounts"]][0]
        try:
            services.create_invoice_draft(db, "test", dict(
                company=1, buyer={"name": "Klient"}, items=[dict(name="x", quantity=1, unit_price="10", vat_rate="23")],
                bank_account_id=other))
            raise AssertionError("konto drugiej firmy nie moze trafic na fakture")
        except services.ServiceError:
            db.rollback()


def test_isolation_between_firms(client):
    from app.db import SessionLocal
    from app.models import Invoice

    aid = _add(client)
    client.post("/firma/2")
    page = client.get("/ustawienia").text
    assert EUR_FMT not in page and "71 1020 1491 0000 4602 0132 1918" in page
    assert client.post(f"/ustawienia/konta/{aid}/domyslne").status_code == 404
    assert client.post(f"/ustawienia/konta/{aid}/usun").status_code == 404
    assert client.post("/ustawienia/konta", data={"id": str(aid), "account": "PL27114020040000300201355387"}).status_code == 404
    inv = _new_invoice(client, "vat", buyer_name="Klient Spółki", bank_account_id=str(aid))
    with SessionLocal() as db:
        assert db.get(Invoice, inv).bank_account == "71 1020 1491 0000 4602 0132 1918"
    assert len(_accounts(1)) == 2


def test_recurring_uses_chosen_account_and_default_after_delete(client):
    from app import recurring
    from app.db import SessionLocal
    from app.models import Invoice, RecurringInvoice

    aid = _add(client)
    assert 'name="bank_account_id"' in client.get("/umowy/nowa").text
    r = client.post("/umowy/nowa", data=_recurring_form(bank_account_id=str(aid), mode="issue"), follow_redirects=False)
    rid = int(r.headers["location"].rsplit("/", 1)[1])
    with SessionLocal() as db:
        assert db.get(RecurringInvoice, rid).bank_account_id == aid
        recurring.run_due(db, today=dt.date(2026, 10, 15))
        inv = db.scalars(sa.select(Invoice).where(Invoice.recurring_id == rid)).one()
        assert inv.status == "issued" and inv.bank_account == EUR_FMT
    client.post(f"/ustawienia/konta/{aid}/usun")
    with SessionLocal() as db:
        assert db.get(RecurringInvoice, rid).bank_account_id is None
        recurring.run_due(db, today=dt.date(2026, 11, 15))
        invs = db.scalars(sa.select(Invoice).where(Invoice.recurring_id == rid).order_by(Invoice.id)).all()
        assert [i.bank_account for i in invs] == [EUR_FMT, MARGOT]


def test_recurring_without_choice_unchanged(client):
    from app import recurring
    from app.db import SessionLocal
    from app.models import Invoice

    r = client.post("/umowy/nowa", data=_recurring_form(mode="issue"), follow_redirects=False)
    rid = int(r.headers["location"].rsplit("/", 1)[1])
    with SessionLocal() as db:
        recurring.run_due(db, today=dt.date(2026, 10, 15))
        inv = db.scalars(sa.select(Invoice).where(Invoice.recurring_id == rid)).one()
        assert (inv.bank_account, inv.bank_name) == (MARGOT, "PKO BP")


def test_offer_account_on_pdf_and_invoice_from_offer(client):
    from test_offers import _offer

    from app import offers
    from app.db import SessionLocal
    from app.models import Invoice, Offer

    plain = _offer(client)  # bez wyboru (jedno konto): jak dotad, konto domyslne
    with SessionLocal() as db:
        assert MARGOT in offers.render_html(db.get(Offer, plain))
    aid = _add(client)
    assert 'name="bank_account_id"' in client.get("/oferty/nowa").text
    oid = _offer(client, bank_account_id=str(aid))
    with SessionLocal() as db:
        o = db.get(Offer, oid)
        html = offers.render_html(o)
        assert EUR_FMT in html and "Santander" in html and MARGOT not in html
        assert offers.duplicate(o).bank_account == EUR_FMT
        inv = offers.to_invoice(db, "test", o)
        assert db.get(Invoice, inv.id).bank_account == EUR_FMT
    assert f'<option value="{aid}" selected' in client.get(f"/oferty/{oid}/edytuj").text


def test_bank_matcher_knows_every_account(client):
    from app.bank import service
    from app.db import SessionLocal

    _add(client)
    with SessionLocal() as db:
        assert service.company_for_account(db, "PL" + EUR_FMT.replace(" ", "")).id == 1
        assert service.company_for_account(db, MARGOT).id == 1
        assert service.company_for_account(db, "PL27114020040000300201355387") is None


def test_migration_0128_backfills_issued_documents(client):
    from alembic import command
    from alembic.config import Config

    from app import migrate
    from app.db import engine

    issued = _new_invoice(client, "vat")
    draft = _new_invoice(client, "vat", action="draft")
    cfg = Config(str(migrate.ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(migrate.ROOT / "migrations"))
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "0127")
        command.upgrade(cfg, "head")
    with engine.connect() as conn:
        rows = dict(conn.execute(sa.text("SELECT id, bank_account FROM invoices")).fetchall())
        accs = conn.execute(sa.text("SELECT company_id, account, bank_name, is_default FROM company_bank_accounts "
                                    "ORDER BY company_id")).fetchall()
    assert rows[issued] == MARGOT and rows[draft] == ""
    assert [(a[0], a[1], a[2], bool(a[3])) for a in accs] == [
        (1, MARGOT, "PKO BP", True), (2, "71 1020 1491 0000 4602 0132 1918", "PKO BP", True)]
