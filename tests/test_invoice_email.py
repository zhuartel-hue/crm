"""Kontrahent: osobny e-mail do faktur. Faktury (zwykle, przypomnienia, cykliczne) ida na niego."""
from test_address import _invoice
from test_mail import _account


def _contractor(**kw):
    from app.db import SessionLocal
    from app.models import Company, Contractor
    from sqlalchemy import select
    with SessionLocal() as db:
        co = db.scalars(select(Company).order_by(Company.id)).first()
        c = Contractor(company_id=co.id, name="Klient Faktury", street="Prosta 1", postal_code="00-001", city="Warszawa",
                       **kw)
        db.add(c)
        db.commit()
        return c.id


def test_invoice_to_prefers_invoice_email():
    from app.models import Contractor
    assert Contractor(email="a@x.pl, b@x.pl", invoice_email="").invoice_to == "a@x.pl"
    assert Contractor(email="a@x.pl", invoice_email="faktury@x.pl").invoice_to == "faktury@x.pl"
    assert Contractor(email="", invoice_email="").invoice_to == ""


def test_contractor_form_saves_invoice_email(client):
    cid = _contractor(email="kontakt@x.pl")
    form = client.get(f"/kontrahenci/{cid}/edytuj")
    if form.status_code != 200:
        form = client.get(f"/kontrahenci/{cid}")
    assert 'name="invoice_email"' in form.text and "E-mail do faktur" in form.text
    r = client.post(f"/kontrahenci/{cid}", data={"name": "Klient Faktury", "email": "kontakt@x.pl",
                                                 "invoice_email": "faktury@x.pl", "street": "Prosta 1",
                                                 "postal_code": "00-001", "city": "Warszawa", "country": "PL"},
                    follow_redirects=False)
    assert r.status_code in (200, 303), r.text
    from app.db import SessionLocal
    from app.models import Contractor
    with SessionLocal() as db:
        c = db.get(Contractor, cid)
        assert (c.email, c.invoice_email) == ("kontakt@x.pl", "faktury@x.pl")


def test_invoice_mail_and_recurring_default_to_invoice_email(client):
    _account(client)
    cid = _contractor(email="kontakt@x.pl", invoice_email="faktury@x.pl")
    iid = _invoice(client, contractor_id=str(cid), save_contractor="", buyer_email="kontakt@x.pl",
                   buyer_invoice_email="faktury@x.pl")
    page = client.get(f"/poczta/nowa?faktura={iid}").text
    assert 'value="faktury@x.pl"' in page
    page = client.get(f"/umowy/nowa?kontrahent={cid}").text
    assert 'value="faktury@x.pl"' in page and 'data-email="faktury@x.pl"' in page


def test_new_contractor_from_invoice_gets_invoice_email(client):
    iid = _invoice(client, buyer_invoice_email="ksiegowosc@example.com")
    from app.db import SessionLocal
    from app.models import Contractor, Invoice
    with SessionLocal() as db:
        c = db.get(Contractor, db.get(Invoice, iid).contractor_id)
        assert c.invoice_email == "ksiegowosc@example.com" and c.email == "maria@example.com"
