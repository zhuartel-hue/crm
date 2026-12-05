"""Edycja innych wystawionych dokumentow (wlasciciel 2026-12-03 11:21: „inne dokumenty tez musza miec mozliwosc edycji”).

Proforma po wystawieniu: mozna zmienic (nie jest faktura VAT, nie idzie do KSeF), numer zostaje.
Faktura VAT po wystawieniu: dalej tylko korekta. Koszt dodany recznie: mozna poprawic dane; koszt z KSeF nie.
"""
from test_app import _new_invoice

PRO = {"kind": "proforma", "issue_date": "2027-01-05", "sale_date": "2027-01-05", "issue_place": "Warszawa",
       "payment_method": "transfer", "due_date": "2027-01-12", "paid": "", "buyer_name": "Jan Kowalski", "buyer_nip": "",
       "buyer_address": "ul. Prosta 1\n00-001 Warszawa", "contractor_id": "", "car_id": "", "notes": "",
       "item_name": ["Usługa"], "item_qty": ["2"], "item_unit": ["szt."], "item_price": ["100,00"],
       "item_rate": ["23"], "item_purchase": [""], "prices_gross": "1", "action": "save"}


def _inv(iid):
    from app.db import SessionLocal
    from app.models import Invoice
    with SessionLocal() as db:
        inv = db.get(Invoice, iid)
        return inv.number, inv.status, inv.total_gross, inv.buyer_name, inv.issue_date.isoformat()


def test_issued_proforma_editable_number_stays(client):
    pro = _new_invoice(client, "proforma", item_price=["123,00"])
    assert _inv(pro)[:2] == ("PRO/1/01/2027", "issued")
    view = client.get(f"/faktury/{pro}").text
    assert f'href="/faktury/{pro}/edytuj"' in view
    form = client.get(f"/faktury/{pro}/edytuj").text
    assert "Zapisz zmiany" in form and "Zmieniasz wystawioną proformę" in form and 'value="issue"' not in form
    r = client.post(f"/faktury/{pro}/edytuj", data=dict(PRO, buyer_name="Anna Nowak", issue_date="2027-01-20"),
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    page = client.get(r.headers["location"]).text
    assert "Zapisano zmiany w proformie PRO/1/01/2027" in page and "Anna Nowak" in page and "200,00" in page
    number, status, gross, buyer, date = _inv(pro)
    assert (number, status, str(gross), buyer, date) == ("PRO/1/01/2027", "issued", "200.00", "Anna Nowak", "2027-01-20")
    # data z innego miesiaca: odmowa, nic sie nie zmienia
    r = client.post(f"/faktury/{pro}/edytuj", data=dict(PRO, issue_date="2027-02-01"))
    assert "tylko w tym samym miesiącu" in r.text
    assert _inv(pro)[4] == "2027-01-20"
    # faktura VAT z proformy: ostrzezenie
    client.post(f"/faktury/{pro}/z-proformy")
    assert "Z tej proformy jest już faktura VAT" in client.get(f"/faktury/{pro}/edytuj").text


def test_issued_vat_invoice_still_locked(client):
    iid = _new_invoice(client, "vat")
    assert f'href="/faktury/{iid}/edytuj"' not in client.get(f"/faktury/{iid}").text
    r = client.get(f"/faktury/{iid}/edytuj")
    assert "fakturą korygującą" in r.text
    assert client.post(f"/faktury/{iid}/edytuj", data=dict(PRO, kind="vat")).status_code == 409
    assert _inv(iid)[3] == "Jan Kowalski"


def _cost(client, **kw):
    data = {"invoice_number": "FV 1/2027", "seller_name": "Hurtownia K", "seller_nip": "", "issue_date": "2027-01-05",
            "net": "100,00", "vat": "23,00", "gross": "", "currency": "PLN", "bank_account": "", "notes": ""}
    data.update(kw)
    r = client.post("/koszty/nowa", data=data, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].rsplit("/", 1)[1])


def test_manual_cost_editable(client):
    pid = _cost(client)
    assert f'href="/koszty/{pid}/edytuj"' in client.get(f"/koszty/{pid}").text
    form = client.get(f"/koszty/{pid}/edytuj").text
    assert "Edycja kosztu" in form and 'value="FV 1/2027"' in form and 'value="123,00"' in form
    r = client.post(f"/koszty/{pid}/edytuj", data={"invoice_number": "FV 1/2027/K", "seller_name": "Hurtownia K2",
                                                   "seller_nip": "", "issue_date": "2027-01-06", "due_date": "",
                                                   "net": "200,00", "vat": "46,00", "gross": "", "currency": "PLN",
                                                   "bank_account": "", "notes": "poprawione"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    page = client.get(r.headers["location"]).text
    assert "Zapisano zmiany w koszcie FV 1/2027/K" in page and "Hurtownia K2" in page and "246,00" in page
    r = client.post(f"/koszty/{pid}/edytuj", data={"invoice_number": "", "seller_name": "X", "issue_date": "2027-01-06"})
    assert "Podaj numer faktury" in r.text


def test_ksef_cost_not_editable(client):
    from app.db import SessionLocal
    from app.models import PurchaseInvoice
    pid = _cost(client)
    with SessionLocal() as db:
        p = db.get(PurchaseInvoice, pid)
        p.ksef_number, p.xml = "5555555555-20270105-ABC", "<Faktura/>"
        db.commit()
    assert f'href="/koszty/{pid}/edytuj"' not in client.get(f"/koszty/{pid}").text
    assert "dokument sprzedawcy" in client.get(f"/koszty/{pid}/edytuj").text
    assert client.post(f"/koszty/{pid}/edytuj", data={"invoice_number": "X", "seller_name": "Y",
                                                       "issue_date": "2027-01-06", "gross": "1"}).status_code == 409


def test_edit_other_company_404(client):
    pro = _new_invoice(client, "proforma")
    pid = _cost(client)
    client.post("/firma/2")
    assert client.get(f"/koszty/{pid}/edytuj").status_code == 404
    assert client.post(f"/koszty/{pid}/edytuj", data={"invoice_number": "X", "seller_name": "Y",
                                                       "issue_date": "2027-01-06", "gross": "1"}).status_code == 404
    client.post("/firma/1")
    assert _inv(pro)[3] == "Jan Kowalski"


def test_issue_message_names_document_kind(client):
    """Panel testowy 3.12.2026: po wystawieniu proformy bylo „Wystawiono fakturę PRO/…”."""
    r = client.post("/faktury/nowa", data=dict(PRO, action="issue"))
    assert "Wystawiono proformę PRO/1/01/2027." in r.text and "Wystawiono fakturę PRO" not in r.text
    d = client.post("/faktury/nowa", data=dict(PRO, kind="vat", action="draft"), follow_redirects=False)
    iid = int(d.headers["location"].rsplit("/", 1)[1])
    assert "Wystawiono fakturę FV/1/01/2027." in client.post(f"/faktury/{iid}/wystaw").text
    pd = client.post("/faktury/nowa", data=dict(PRO, action="draft"), follow_redirects=False)
    pid = int(pd.headers["location"].rsplit("/", 1)[1])
    assert "Wystawiono proformę PRO/2/01/2027." in client.post(f"/faktury/{pid}/wystaw").text


def test_manual_cost_edit_button_at_top(client):
    pid = _cost(client)
    page = client.get(f"/koszty/{pid}").text
    edit = page.index(f'href="/koszty/{pid}/edytuj"')
    assert edit < page.index("verify-bar") and edit < page.index("Zapisz uwagi")
