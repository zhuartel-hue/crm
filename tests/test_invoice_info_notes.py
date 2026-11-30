"""Dwa pola informacji na fakturze: widoczne na dokumencie (PDF, KSeF) i niewidoczne (tylko w programie)."""
import datetime as dt
import io

from pypdf import PdfReader

from test_app import _new_invoice
from test_ksef import NS, validate
from test_mail import FakeSmtp, _account, fake_mail  # noqa: F401
from test_recurring import _form

VISIBLE = "Oświadczam, że jestem czynnym podatnikiem VAT.\nAkceptujemy \"Mechanizm podzielnej płatności\""
HIDDEN = "TAJNE-wewnetrzne: klient płaci zawsze po terminie"


def _pdf_text(data: bytes) -> str:
    return " ".join(p.extract_text() for p in PdfReader(io.BytesIO(data)).pages)


def _flat(s: str) -> str:
    return " ".join(s.split())


def _stopka(xml: bytes) -> list[str]:
    return [e.text for e in validate(xml).iterfind(".//f:Stopka/f:Informacje/f:StopkaFaktury", NS)]


def test_form_saves_both_fields_and_view_shows_two_boxes(client):
    page = client.get("/faktury/nowa").text
    assert "Informacje (widoczne na dokumencie)" in page and "Informacje (niewidoczne na dokumencie)" in page
    inv_id = _new_invoice(client, "vat", action="draft", notes=VISIBLE, internal_notes=HIDDEN)
    from app.db import SessionLocal
    from app.models import Invoice
    with SessionLocal() as db:
        inv = db.get(Invoice, inv_id)
        assert inv.notes == VISIBLE and inv.internal_notes == HIDDEN
    page = client.get(f"/faktury/{inv_id}").text
    assert "Informacje (widoczne na dokumencie)" in page and "Informacje (niewidoczne na dokumencie)" in page
    assert HIDDEN in page and "Mechanizm podzielnej płatności" in page
    edit = client.get(f"/faktury/{inv_id}/edytuj").text
    assert HIDDEN in edit and "czynnym podatnikiem VAT" in edit


def test_pdf_and_ksef_show_visible_but_never_hidden(client):
    inv_id = _new_invoice(client, "vat", notes=VISIBLE, internal_notes=HIDDEN)   # wystawiona
    r = client.get(f"/faktury/{inv_id}/pdf")
    assert r.status_code == 200
    text = _flat(_pdf_text(r.content))
    assert "czynnym podatnikiem VAT" in text and "Mechanizm podzielnej płatności" in text
    assert "TAJNE" not in text and "po terminie" not in text
    from app.db import SessionLocal
    from app.ksef import service
    from app.models import Invoice
    with SessionLocal() as db:
        xml = service.preview_xml(db.get(Invoice, inv_id))
    assert _stopka(xml) == [_flat(VISIBLE)]   # KSeF: jedna linia (jak dotad)
    assert b"TAJNE" not in xml and "po terminie".encode() not in xml


def test_hidden_only_means_no_footer_in_ksef(client):
    inv_id = _new_invoice(client, "vat", notes="", internal_notes=HIDDEN)
    from app.db import SessionLocal
    from app.ksef import service
    from app.models import Invoice
    with SessionLocal() as db:
        xml = service.preview_xml(db.get(Invoice, inv_id))
    assert _stopka(xml) == [] and b"TAJNE" not in xml
    assert "TAJNE" not in _pdf_text(client.get(f"/faktury/{inv_id}/pdf").content)


def test_hidden_editable_on_issued_invoice_visible_not(client):
    inv_id = _new_invoice(client, "vat", notes=VISIBLE)
    r = client.post(f"/faktury/{inv_id}/informacje-wewnetrzne", data={"internal_notes": HIDDEN},
                    follow_redirects=False)
    assert r.status_code == 303
    from app.db import SessionLocal
    from app.models import AuditLog, Invoice
    with SessionLocal() as db:
        inv = db.get(Invoice, inv_id)
        assert inv.internal_notes == HIDDEN and inv.notes == VISIBLE
        assert db.query(AuditLog).filter_by(action="invoice.internal_notes", entity_id=inv_id).count() == 1
    assert "TAJNE" not in _pdf_text(client.get(f"/faktury/{inv_id}/pdf").content)
    assert client.get(f"/faktury/{inv_id}/edytuj", follow_redirects=False).status_code == 303  # widoczne: bez zmian


def test_hidden_not_editable_from_other_company(client):
    inv_id = _new_invoice(client, "vat")
    from app.db import SessionLocal
    from app.models import Company, Invoice
    with SessionLocal() as db:
        other = Company(name="Obca firma", short_name="Obca", nip="1234563218")
        db.add(other)
        db.flush()
        db.get(Invoice, inv_id).company_id = other.id
        db.commit()
    r = client.post(f"/faktury/{inv_id}/informacje-wewnetrzne", data={"internal_notes": "x"}, follow_redirects=False)
    assert r.status_code in (303, 403, 404)
    with SessionLocal() as db:
        assert db.get(Invoice, inv_id).internal_notes == ""


def test_copy_keeps_both_and_api_returns_both(client):
    inv_id = _new_invoice(client, "vat", notes=VISIBLE, internal_notes=HIDDEN)
    r = client.post(f"/faktury/{inv_id}/kopiuj", follow_redirects=False)
    new_id = int(r.headers["location"].split("/")[2])
    from app import services
    from app.db import SessionLocal
    from app.models import Invoice
    with SessionLocal() as db:
        d = services.invoice_dict(db.get(Invoice, new_id))
        assert d["notes"] == VISIBLE and d["internal_notes"] == HIDDEN
        draft = services.create_invoice_draft(db, "test", {
            "company": "Margot", "buyer": {"name": "Firma X", "address": "ul. A 1\n00-001 Warszawa"},
            "items": [{"name": "Usługa", "unit_price": "10.00"}], "notes": "widoczne", "internal_notes": "ukryte"})
        assert (draft.notes, draft.internal_notes) == ("widoczne", "ukryte")


def test_recurring_invoice_carries_visible_note_into_pdf_and_ksef(client, fake_mail):  # noqa: F811
    """Faktura z umowy: uwagi z umowy sa na PDF w mailu do klienta i w XML KSeF."""
    _account(client)
    today = dt.date.today()
    r = client.post("/umowy/nowa", data=_form(mode="send", email_to="klient@x.pl", next_date=today.isoformat(),
                                              day_of_month=str(min(today.day, 28)), number="7/2026",
                                              notes=VISIBLE), follow_redirects=False)
    rid = int(r.headers["location"].rsplit("/", 1)[1])
    r = client.post(f"/umowy/{rid}/teraz", follow_redirects=False)
    inv_id = int(r.headers["location"].rsplit("/", 1)[1])
    from app.db import SessionLocal
    from app.ksef import service
    from app.models import Invoice
    with SessionLocal() as db:
        inv = db.get(Invoice, inv_id)
        assert inv.notes.startswith("Na podstawie umowy nr 7/2026") and inv.notes.endswith(VISIBLE)
        assert inv.internal_notes == ""
        xml = service.preview_xml(inv)
    assert _stopka(xml) == [_flat(inv.notes)]
    pdf = [a for a in FakeSmtp.sent[-1].iter_attachments() if a.get_filename().endswith(".pdf")][0]
    text = _flat(_pdf_text(pdf.get_content()))
    assert "Na podstawie umowy nr 7/2026" in text and "Mechanizm podzielnej płatności" in text


def test_firmao_description_goes_to_hidden_and_old_import_is_repaired(client):
    from app import firmao_archive
    from app.db import SessionLocal
    from app.models import Company, Invoice
    t = {"id": 1748, "mode": "SALE", "type": "INVOICE", "transactionNumber": "2021/12/066",
         "invoiceDate": "2021-12-10", "transactionDate": "2021-12-10", "customerName": "GOK",
         "invoiceAnnotations": VISIBLE, "description": "Dotyczy Charzykowy",
         "transactionBruttoPrice": 123, "transactionNettoPrice": 100, "transactionVatPrice": 23}
    with SessionLocal() as db:
        company = db.query(Company).filter_by(short_name="Margot").one()
        firmao_archive.import_invoices(firmao_archive.Ctx(db, company), [t], {})
        db.commit()
        inv = db.query(Invoice).filter_by(source_ref="firmao:1748").one()
        assert (inv.notes, inv.internal_notes) == (VISIBLE, "Dotyczy Charzykowy")
        # stary import: opis doklejony do uwag drukowanych na fakturze
        inv.notes, inv.internal_notes = VISIBLE + "\nDotyczy Charzykowy", ""
        db.commit()
        res = firmao_archive.import_all(db, {"transactions": [t]}, company, log=lambda *_: None,
                                        only={"uwagi_faktur"})
        db.commit()
        assert res["uwagi_faktur"] == {"przeniesione": 1, "bez_zmian": 0}
        db.refresh(inv)
        assert (inv.notes, inv.internal_notes) == (VISIBLE, "Dotyczy Charzykowy")
        # uwagi zmienione juz w Sygnavo: nie ruszamy
        inv.notes = "zmienione recznie\nDotyczy Charzykowy"
        db.commit()
        res = firmao_archive.split_invoice_notes(db, company, [t])
        assert res == {"przeniesione": 0, "bez_zmian": 1} and inv.notes == "zmienione recznie\nDotyczy Charzykowy"


def test_both_fields_editable_on_issued_invoice_until_ksef(client):
    """Wlasciciel: na wystawionej fakturze klikam w oba pola i dopisuje; widoczne trafia na PDF i do KSeF."""
    inv_id = _new_invoice(client, "vat", notes=VISIBLE)
    page = client.get(f"/faktury/{inv_id}").text
    assert 'name="notes"' in page and 'name="internal_notes"' in page and "Zapisz informacje" in page
    extra = VISIBLE + "\nDotyczy zlecenia 12/2026"
    r = client.post(f"/faktury/{inv_id}/informacje", data={"notes": extra, "internal_notes": HIDDEN},
                    follow_redirects=False)
    assert r.status_code == 303
    from app.db import SessionLocal
    from app.ksef import service
    from app.models import AuditLog, Invoice
    with SessionLocal() as db:
        inv = db.get(Invoice, inv_id)
        assert (inv.notes, inv.internal_notes) == (extra, HIDDEN)
        assert db.query(AuditLog).filter_by(action="invoice.notes", entity_id=inv_id).count() == 1
        xml = service.preview_xml(inv)
    assert _stopka(xml) == [_flat(extra)] and b"TAJNE" not in xml
    text = _flat(_pdf_text(client.get(f"/faktury/{inv_id}/pdf").content))
    assert "Dotyczy zlecenia 12/2026" in text and "TAJNE" not in text


def test_visible_locked_after_ksef_hidden_still_editable(client):
    inv_id = _new_invoice(client, "vat", notes=VISIBLE)
    from app.db import SessionLocal
    from app.models import Invoice
    for status in ("sent", "accepted", "external"):
        with SessionLocal() as db:
            db.get(Invoice, inv_id).ksef_status = status
            db.commit()
        page = client.get(f"/faktury/{inv_id}").text
        assert 'name="notes"' not in page and "zmianę robi się korektą" in page and 'name="internal_notes"' in page
        r = client.post(f"/faktury/{inv_id}/informacje", data={"notes": "zmiana", "internal_notes": status},
                        follow_redirects=True)
        assert "nie można zmienić" in r.text
        with SessionLocal() as db:
            assert db.get(Invoice, inv_id).notes == VISIBLE
        client.post(f"/faktury/{inv_id}/informacje", data={"internal_notes": status})
        with SessionLocal() as db:
            assert db.get(Invoice, inv_id).internal_notes == status
    with SessionLocal() as db:                                  # odrzucona przez KSeF: znowu mozna poprawic
        db.get(Invoice, inv_id).ksef_status = "rejected"
        db.commit()
    client.post(f"/faktury/{inv_id}/informacje", data={"notes": "poprawione", "internal_notes": ""})
    with SessionLocal() as db:
        assert db.get(Invoice, inv_id).notes == "poprawione"


def test_draft_and_proforma_visible_editable_on_view(client):
    draft_id = _new_invoice(client, "vat", action="draft", notes="a")
    pro_id = _new_invoice(client, "proforma", notes="b")
    for iid in (draft_id, pro_id):
        assert 'name="notes"' in client.get(f"/faktury/{iid}").text
        client.post(f"/faktury/{iid}/informacje", data={"notes": "nowe", "internal_notes": "x"})
    from app.db import SessionLocal
    from app.models import Invoice
    with SessionLocal() as db:
        assert [db.get(Invoice, i).notes for i in (draft_id, pro_id)] == ["nowe", "nowe"]
