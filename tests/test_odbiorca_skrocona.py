"""Przycisk KSeF na karcie kontrahenta, nazwa skrocona kontrahenta i odbiorca na fakturze (wlasciciel 2026-12-02).

Odbiorca: broszura MF FA(3), lipiec 2025, s. 17-18 i 27-28: JST=1 -> Podmiot3 rola 8, GV=1 -> rola 10, rola 2 = oddzial.
"""
import datetime as dt
import json

from sqlalchemy import select

from test_app import _new_invoice
from test_contacts import _contractor
from test_ksef import NS, t, validate


def _db():
    from app.db import SessionLocal

    return SessionLocal()


def _get(model, oid):
    with _db() as db:
        o = db.get(model, oid)
        db.expunge(o)
        return o


def _unit(client, name="Szkoła Podstawowa nr 1", nip="5552009898"):
    r = client.post("/kontrahenci/nowy", data={"name": name, "nip": nip, "is_company": "1", "street": "Szkolna 3",
                                              "postal_code": "89-600", "city": "Chojnice", "country": "PL"},
                    follow_redirects=False)
    assert r.status_code == 303
    from app.models import Contractor

    with _db() as db:
        return db.scalars(select(Contractor).where(Contractor.name == name)).one().id


# ---------- przycisk KSeF ----------

def test_ksef_button_sets_explicit_state_and_answers_json(client):
    from app.models import Contractor

    cid = _contractor(client)
    start = _get(Contractor, cid).ksef_auto
    card = client.get(f"/kontrahenci/{cid}").text
    assert 'class="ksef-tg' in card and "ksefbtn.js" in card
    # jawny stan: dwa razy "1" nie przelacza tam i z powrotem
    for _ in range(2):
        r = client.post(f"/kontrahenci/{cid}/ksef-auto", data={"set": "1"}, headers={"accept": "application/json"})
        assert r.status_code == 200 and r.json() == {"ksef_auto": True}
    assert _get(Contractor, cid).ksef_auto is True
    r = client.post(f"/kontrahenci/{cid}/ksef-auto", data={"set": "0"}, headers={"accept": "application/json"})
    assert r.json() == {"ksef_auto": False} and _get(Contractor, cid).ksef_auto is False
    # stary sposob (formularz bez "set") dalej przelacza i wraca na karte
    r = client.post(f"/kontrahenci/{cid}/ksef-auto", follow_redirects=False)
    assert r.status_code == 303 and _get(Contractor, cid).ksef_auto is True
    assert start in (True, False)


def test_ksef_button_foreign_contractor_404(client):
    from app.models import Company, Contractor

    with _db() as db:
        other = Company(name="Obca", short_name="Obca", nip="1234563218")
        db.add(other)
        db.flush()
        c = Contractor(company_id=other.id, name="Cudzy", nip="")
        db.add(c)
        db.commit()
        cid = c.id
    r = client.post(f"/kontrahenci/{cid}/ksef-auto", data={"set": "1"}, headers={"accept": "application/json"})
    assert r.status_code in (303, 403, 404)
    assert _get(Contractor, cid).ksef_auto in (False, None)


# ---------- nazwa skrocona ----------

def test_short_name_on_card_list_and_search(client):
    from app.models import Contractor

    cid = _contractor(client, name="PRZEDSIĘBIORSTWO HANDLOWE GRYF SPÓŁKA Z O.O.", nip="5260250995")
    r = client.post(f"/kontrahenci/{cid}/pole", data={"pole": "short_name", "short_name": " Gryf Ochrona "},
                    follow_redirects=False)
    assert r.status_code == 303
    c = _get(Contractor, cid)
    assert c.short_name == "Gryf Ochrona" and c.name.startswith("PRZEDSIĘBIORSTWO")  # pelna nazwa bez zmian
    card = client.get(f"/kontrahenci/{cid}").text
    assert "Gryf Ochrona" in card and "PRZEDSIĘBIORSTWO HANDLOWE GRYF" in card
    lst = client.get("/kontrahenci").text
    assert "Gryf Ochrona" in lst
    # wyszukiwarka listy i podpowiedzi: po nazwie skroconej, bez polskich znakow i wielkosci liter
    assert "Gryf Ochrona" in client.get("/kontrahenci", params={"q": "gryf ochr"}).text
    sugg = client.get("/szukaj/podpowiedzi", params={"q": "ochrona"})
    assert sugg.status_code == 200 and "Gryf Ochrona" in sugg.text
    g = client.get("/szukaj/wszystko", params={"q": "OCHRONA"})
    assert g.status_code == 200 and "Gryf Ochrona" in g.text


def test_short_name_not_on_invoice_or_ksef(client):
    """Na fakturze, PDF i w KSeF zawsze pelna nazwa nabywcy."""
    from app.models import Contractor

    cid = _contractor(client, name="Pełna Nazwa Sp. z o.o.", nip="5260250995")
    client.post(f"/kontrahenci/{cid}/pole", data={"pole": "short_name", "short_name": "Krótka"})
    c = _get(Contractor, cid)
    iid = _new_invoice(client, "vat", contractor_id=str(cid), buyer_name=c.name, buyer_nip=c.nip, save_contractor="")
    from app.ksef import service
    from app.models import Invoice

    with _db() as db:
        inv = db.get(Invoice, iid)
        assert inv.buyer_name == "Pełna Nazwa Sp. z o.o."
        doc = validate(service.preview_xml(inv))
    assert t(doc, ".//f:Podmiot2/f:DaneIdentyfikacyjne/f:Nazwa") == ["Pełna Nazwa Sp. z o.o."]


def test_short_name_in_service_search(client):
    from app import services
    from app.models import Company

    cid = _contractor(client, name="Zakład Gospodarki Mieszkaniowej", nip="5260250995")
    client.post(f"/kontrahenci/{cid}/pole", data={"pole": "short_name", "short_name": "ZGM Chojnice"})
    with _db() as db:
        company = db.scalars(select(Company)).first()
        found = services.search_contractors(db, company.id, "zgm")
    names = json.dumps(found, default=str, ensure_ascii=False)
    assert "Zakład Gospodarki Mieszkaniowej" in names and "ZGM Chojnice" in names


# ---------- odbiorca ----------

def _with_recipient(client, role="8", nip="5552009898", unit=None, **extra):
    data = {"odb_on": "1", "odb_contractor_id": str(unit or ""), "odb_name": "Szkoła Podstawowa nr 1",
            "odb_nip": nip, "odb_address__street": "Szkolna 3", "odb_address__postal": "89-600",
            "odb_address__city": "Chojnice", "odb_country": "PL", "odb_role": role}
    data.update(extra)
    return _new_invoice(client, "vat", buyer_name="POWIAT CHOJNICKI", buyer_nip="5551896650",
                        buyer_address="ul. 31 Stycznia 56\n89-600 Chojnice", **data)


def test_invoice_form_saves_recipient_and_ksef_jst(client):
    from app.ksef import service
    from app.models import Invoice

    unit = _unit(client)
    iid = _with_recipient(client, unit=unit)
    inv = _get(Invoice, iid)
    assert (inv.recipient_name, inv.recipient_nip, inv.recipient_role, inv.recipient_contractor_id) == \
        ("Szkoła Podstawowa nr 1", "5552009898", "8", unit)
    assert inv.recipient_address.splitlines()[0] == "Szkolna 3"
    with _db() as db:
        doc = validate(service.preview_xml(db.get(Invoice, iid)))
    assert t(doc, ".//f:Podmiot2/f:JST") == ["1"] and t(doc, ".//f:Podmiot2/f:GV") == ["2"]
    assert t(doc, ".//f:Podmiot3/f:DaneIdentyfikacyjne/f:NIP") == ["5552009898"]
    assert t(doc, ".//f:Podmiot3/f:DaneIdentyfikacyjne/f:Nazwa") == ["Szkoła Podstawowa nr 1"]
    assert t(doc, ".//f:Podmiot3/f:Rola") == ["8"]
    assert t(doc, ".//f:Podmiot3/f:Adres/f:KodKraju") == ["PL"]
    # widok i PDF pokazuja odbiorce
    view = client.get(f"/faktury/{iid}").text
    assert "Odbiorca" in view and "Szkoła Podstawowa nr 1" in view
    from app import pdf
    with _db() as db:
        inv = db.get(Invoice, iid)
        html = pdf.render_invoice_html(inv)
        from app.models import INVOICE_TEMPLATES
        others = [pdf.render_invoice_html(inv, tpl) for tpl in INVOICE_TEMPLATES]
    assert "Odbiorca" in html and "Szkoła Podstawowa nr 1" in html and "5552009898" in html
    assert all("Szkoła Podstawowa nr 1" in h for h in others)


def test_ksef_roles_gv_and_branch(client):
    from app.ksef import service
    from app.models import Invoice

    gv = _with_recipient(client, role="10")
    branch = _with_recipient(client, role="2", nip="", odb_name="Oddział Gdańsk")
    with _db() as db:
        d1 = validate(service.preview_xml(db.get(Invoice, gv)))
        d2 = validate(service.preview_xml(db.get(Invoice, branch)))
    assert t(d1, ".//f:Podmiot2/f:JST") == ["2"] and t(d1, ".//f:Podmiot2/f:GV") == ["1"]
    assert t(d1, ".//f:Podmiot3/f:Rola") == ["10"]
    assert t(d2, ".//f:Podmiot2/f:JST") == ["2"] and t(d2, ".//f:Podmiot2/f:GV") == ["2"]
    assert t(d2, ".//f:Podmiot3/f:DaneIdentyfikacyjne/f:BrakID") == ["1"]
    assert t(d2, ".//f:Podmiot3/f:Rola") == ["2"]


def test_no_recipient_xml_unchanged(client):
    from app.ksef import service
    from app.models import Invoice

    iid = _new_invoice(client, "vat")
    with _db() as db:
        doc = validate(service.preview_xml(db.get(Invoice, iid)))
    assert doc.find(".//f:Podmiot3", NS) is None
    assert t(doc, ".//f:Podmiot2/f:JST") == ["2"] and t(doc, ".//f:Podmiot2/f:GV") == ["2"]


def test_jst_recipient_without_nip_blocked():
    from types import SimpleNamespace

    import pytest

    from app import recipient
    from app.ksef.fa3 import Fa3Error, _podmiot3
    from lxml import etree

    doc = SimpleNamespace(recipient_name="Szkoła", recipient_nip="", recipient_role="8", recipient_address="",
                          recipient_country="PL")
    assert "NIP" in recipient.problem(doc)
    with pytest.raises(Fa3Error):
        _podmiot3(etree.Element("x"), doc, "8")
    doc.recipient_role = "2"
    assert recipient.problem(doc) == ""


def test_unticked_recipient_is_cleared(client):
    from app.models import Invoice

    iid = _with_recipient(client, action="draft") if False else _with_recipient(client)
    inv = _get(Invoice, iid)
    assert inv.recipient_name
    # formularz bez sekcji odbiorcy (np. stary klient) niczego nie rusza
    from app import recipient

    class Doc:
        pass
    d = Doc()
    recipient.clear(d)
    recipient.copy(inv, d)
    assert d.recipient_name == inv.recipient_name and d.recipient_contractor_id == inv.recipient_contractor_id
    recipient.apply_form(None, d, {}, inv.company_id)
    assert d.recipient_name == inv.recipient_name
    recipient.apply_form(None, d, {"odb_name": "x"}, inv.company_id)  # sekcja jest, ptaszek odznaczony
    assert d.recipient_name == "" and d.recipient_contractor_id is None and d.recipient_country == "PL"


def test_recipient_copied_to_correction_copy_and_recurring(client):
    from app import recurring, services
    from app.models import Invoice

    unit = _unit(client)
    iid = _with_recipient(client, unit=unit)
    with _db() as db:
        kor = services.start_correction(db, "test", iid, "Rabat")
        assert (kor.recipient_name, kor.recipient_role, kor.recipient_contractor_id) == \
            ("Szkoła Podstawowa nr 1", "8", unit)
        r = recurring.from_invoice(db.get(Invoice, iid))
        assert r.recipient_name == "Szkoła Podstawowa nr 1" and r.recipient_role == "8"
    r = client.post(f"/faktury/{iid}/kopiuj", follow_redirects=False)
    assert r.status_code == 303
    with _db() as db:
        copy = db.scalars(select(Invoice).where(Invoice.status == "draft", Invoice.kind == "vat")
                          .order_by(Invoice.id.desc())).first()
        assert copy.recipient_name == "Szkoła Podstawowa nr 1" and copy.recipient_nip == "5552009898"


def test_recurring_form_saves_recipient_and_generates(client):
    from app import recurring
    from app.models import Invoice, RecurringInvoice
    from test_recurring import _form

    data = _form(odb_on="1", odb_name="MOPS Chojnice", odb_nip="5551873531", odb_address__street="Plac 7",
                 odb_address__postal="89-600", odb_address__city="Chojnice", odb_country="PL", odb_role="8")
    r = client.post("/umowy/nowa", data=data, follow_redirects=False)
    assert r.status_code == 303, r.text
    with _db() as db:
        rec = db.scalars(select(RecurringInvoice)).one()
        assert rec.recipient_name == "MOPS Chojnice" and rec.recipient_role == "8"
        assert rec.buyer_name == "Firma X"  # nabywca umowy dalej w starych polach
        inv = recurring.generate(db, "test", rec)
        inv = db.get(Invoice, inv.id)
        assert inv.recipient_name == "MOPS Chojnice" and inv.recipient_nip == "5551873531"


def test_contractor_default_buyer_prefills_new_invoice(client):
    from app.models import Contractor

    payer = _contractor(client, name="POWIAT CHOJNICKI", nip="5551896650")
    unit = _unit(client)
    r = client.post(f"/kontrahenci/{unit}/pole", data={"pole": "invoice_buyer", "invoice_buyer_id": str(payer),
                                                         "invoice_role": "8"}, follow_redirects=False)
    assert r.status_code == 303
    c = _get(Contractor, unit)
    assert c.invoice_buyer_id == payer and c.invoice_role == "8"
    assert "Na fakturach nabywca" in client.get(f"/kontrahenci/{unit}").text
    page = client.get("/faktury/nowa", params={"kontrahent": unit}).text
    # nabywca = powiat, odbiorca = szkola
    assert 'value="POWIAT CHOJNICKI"' in page
    assert 'value="Szkoła Podstawowa nr 1"' in page
    # zwykly kontrahent bez nabywcy na karcie: bez zmian
    other = _contractor(client, name="Hurt B", nip="")
    page = client.get("/faktury/nowa", params={"kontrahent": other}).text
    assert 'value="Hurt B"' in page and 'name="odb_on" value="1" checked' not in page


def test_contractor_buyer_must_be_other_own_contractor(client):
    from app.models import Company, Contractor

    unit = _unit(client)
    client.post(f"/kontrahenci/{unit}/pole", data={"pole": "invoice_buyer", "invoice_buyer_id": str(unit),
                                                     "invoice_role": "8"})
    assert _get(Contractor, unit).invoice_buyer_id is None
    with _db() as db:
        other = Company(name="Obca", short_name="Obca", nip="1234563218")
        db.add(other)
        db.flush()
        foreign = Contractor(company_id=other.id, name="Cudzy powiat", nip="")
        db.add(foreign)
        db.commit()
        fid = foreign.id
    client.post(f"/kontrahenci/{unit}/pole", data={"pole": "invoice_buyer", "invoice_buyer_id": str(fid),
                                                     "invoice_role": "8"})
    assert _get(Contractor, unit).invoice_buyer_id is None
    # cudzy kontrahent nie moze byc odbiorca na fakturze
    iid = _with_recipient(client, unit=fid)
    from app.models import Invoice
    assert _get(Invoice, iid).recipient_contractor_id is None


# ---------- uzupelnienie z Firmao ----------

def test_firmao_uzupelnij(client):
    from app import firmao_uzupelnij
    from app.models import Company, Contractor, Invoice

    with _db() as db:
        company = db.scalars(select(Company)).first()
        powiat = Contractor(company_id=company.id, name="POWIAT CHOJNICKI", nip="5551896650", source_ref="firmao:1")
        szkola = Contractor(company_id=company.id, name="SZKOŁA PODSTAWOWA NR 1 W CHOJNICACH", nip="5552009898",
                            source_ref="firmao:2")
        reczny = Contractor(company_id=company.id, name="Gryf Sp. z o.o.", short_name="Moja nazwa",
                            source_ref="firmao:3")
        db.add_all([powiat, szkola, reczny])
        db.flush()
        inv = Invoice(company_id=company.id, kind="vat", number="FV/9/2026", contractor_id=powiat.id,
                      buyer_name="POWIAT CHOJNICKI", buyer_nip="5551896650", buyer_address="", source_ref="firmao:500",
                      notes="", correction_reason="", payment_method="transfer",
                      issue_date=dt.date(2026, 3, 9), sale_date=dt.date(2026, 3, 9),
                      due_date=dt.date(2026, 3, 23), issue_place="Chojnice")
        db.add(inv)
        db.commit()
        ids = powiat.id, szkola.id, reczny.id, inv.id
    data = {"customers": [{"id": 2, "name": "SZKOŁA PODSTAWOWA NR 1 W CHOJNICACH", "label": "SP1 Chojnice"},
                          {"id": 3, "name": "Gryf Sp. z o.o.", "label": "Gryf Agencja"},
                          {"id": 1, "name": "POWIAT CHOJNICKI", "label": "POWIAT CHOJNICKI"}],
            "transactions": [{"id": 500, "mode": "SALE", "customer": {"id": 1}, "customerName": "POWIAT CHOJNICKI",
                              "recipient": {"id": 2}, "recipientName": "SZKOŁA PODSTAWOWA NR 1 W CHOJNICACH",
                              "recipientNipNumber": "555-200-98-98",
                              "recipientAddress": {"street": "Szkolna 3", "postCode": "89-600", "city": "Chojnice",
                                                   "country": "Polska"}},
                             {"id": 501, "mode": "SALE", "customer": {"id": 1}, "recipient": {"id": 1},
                              "recipientName": "POWIAT CHOJNICKI"},
                             {"id": 999, "mode": "SALE", "customer": {"id": 1}, "recipient": {"id": 2},
                              "recipientName": "SZKOŁA"}]}
    merged = firmao_uzupelnij.merge([{"customers": data["customers"]}, {"transactions": data["transactions"]}])
    with _db() as db:
        company = db.scalars(select(Company)).first()
        out = firmao_uzupelnij.run(db, company, merged)
        db.commit()
    assert out["skrocone"] == 1 and out["pominiete_reczne"] == 1
    assert out["odbiorcy"] == 1 and out["odbiorcy_bez_faktury_w_sygnavo"] == 1 and out["nabywca_na_karcie"] == 1
    powiat_id, szkola_id, reczny_id, inv_id = ids
    assert _get(Contractor, szkola_id).short_name == "SP1 Chojnice"
    assert _get(Contractor, reczny_id).short_name == "Moja nazwa"  # reczna nazwa zostaje
    assert _get(Contractor, powiat_id).short_name == ""
    inv = _get(Invoice, inv_id)
    assert (inv.recipient_name, inv.recipient_nip, inv.recipient_role, inv.recipient_contractor_id) == \
        ("SZKOŁA PODSTAWOWA NR 1 W CHOJNICACH", "5552009898", "8", szkola_id)
    assert inv.recipient_address == "Szkolna 3\n89-600 Chojnice" and inv.recipient_country == "PL"
    s = _get(Contractor, szkola_id)
    assert s.invoice_buyer_id == powiat_id and s.invoice_role == "8"
    # drugi raz niczego nie dubluje ani nie zmienia
    with _db() as db:
        out2 = firmao_uzupelnij.run(db, db.scalars(select(Company)).first(), merged)
        db.commit()
    assert out2["skrocone"] == 0 and out2["odbiorcy"] == 0 and out2["nabywca_na_karcie"] == 0


def _firmao_invoice(db, company, buyer, ref, number):
    from app.models import Invoice

    inv = Invoice(company_id=company.id, kind="vat", number=number, contractor_id=buyer.id, buyer_name=buyer.name,
                  buyer_nip=buyer.nip, buyer_address="", source_ref=ref, notes="", correction_reason="",
                  payment_method="transfer", issue_date=dt.date(2026, 10, 1), sale_date=dt.date(2026, 10, 1),
                  due_date=dt.date(2026, 10, 15), issue_place="Chojnice")
    db.add(inv)
    return inv


def test_firmao_uzupelnij_fills_missing_recipient_nip_and_skips_truncated_labels(client):
    """Panel testowy 2.12.2026: 17 odbiorcow JST bez NIP (ta sama szkola miala NIP na innej fakturze) i etykiety
    Firmao bedace ucietym poczatkiem pelnej nazwy."""
    from app import firmao_uzupelnij
    from app.models import Company, Contractor, Invoice

    with _db() as db:
        company = db.scalars(select(Company)).first()
        powiat = Contractor(company_id=company.id, name="POWIAT CHOJNICKI", nip="5551896650", source_ref="firmao:1")
        alkon = Contractor(company_id=company.id, name="AJA-ALKON SPÓŁKA Z OGRANICZONĄ ODPOWIEDZIALNOŚCIĄ",
                           short_name="AJA-ALKON  SPÓŁKA", source_ref="firmao:779")
        db.add_all([powiat, alkon])
        db.flush()
        a = _firmao_invoice(db, company, powiat, "firmao:600", "2026/10/032")  # odbiorca bez NIP
        b = _firmao_invoice(db, company, powiat, "firmao:601", "2026/09/010")  # ta sama szkola z NIP
        c = _firmao_invoice(db, company, powiat, "firmao:602", "2026/08/001")  # szkola, ktorej NIP nigdzie nie ma
        db.commit()
        ids = a.id, b.id, c.id, alkon.id
    school = "Medyczna Szkoła Policealna im. ks. Jana Kaczkowskiego w Chojnicach"
    data = {"customers": [{"id": 779, "name": "AJA-ALKON SPÓŁKA Z OGRANICZONĄ ODPOWIEDZIALNOŚCIĄ",
                           "label": "AJA-ALKON  SPÓŁKA"},
                          {"id": 1, "name": "POWIAT CHOJNICKI", "label": "POWIAT CHOJNICKI"}],
            "transactions": [
                {"id": 600, "mode": "SALE", "customer": {"id": 1}, "customerName": "POWIAT CHOJNICKI",
                 "recipientName": school.upper().replace(" W ", "  W ")},
                {"id": 601, "mode": "SALE", "customer": {"id": 1}, "customerName": "POWIAT CHOJNICKI",
                 "recipientName": school, "recipientNipNumber": "555-212-60-03"},
                {"id": 602, "mode": "SALE", "customer": {"id": 1}, "customerName": "POWIAT CHOJNICKI",
                 "recipientName": "ZSP w Nowym Kinczu"}]}
    with _db() as db:
        out = firmao_uzupelnij.run(db, db.scalars(select(Company)).first(), data)
        db.commit()
    a_id, b_id, c_id, alkon_id = ids
    assert _get(Invoice, a_id).recipient_nip == "5552126003" and _get(Invoice, b_id).recipient_nip == "5552126003"
    assert out["nip_odbiorcy_uzupelniony"] == 1
    assert out["bez_nip"] == ["2026/08/001: ZSP w Nowym Kinczu"]  # nie zgadujemy, pokazujemy do recznego uzupelnienia
    assert _get(Contractor, alkon_id).short_name == ""  # ucieta nazwa z wczesniejszego uruchomienia usunieta
    assert out["skrocone_uciete_usuniete"] == 1 and out["skrocone"] == 0
    # odbiorca wpisany wczesniej bez NIP (pierwsza wersja narzedzia) dostaje NIP przy ponownym uruchomieniu
    with _db() as db:
        inv = db.get(Invoice, c_id)
        db.add(Contractor(company_id=inv.company_id, name="ZSP w Nowym Kinczu", nip="5551234563"))
        db.commit()
    with _db() as db:
        out2 = firmao_uzupelnij.run(db, db.scalars(select(Company)).first(), data)
        db.commit()
    assert _get(Invoice, c_id).recipient_nip == "5551234563" and out2["bez_nip"] == []
    assert out2["odbiorcy"] == 0


def test_nip_book_does_not_guess_on_conflict(client):
    from app import firmao_uzupelnij
    from app.models import Company

    data = {"transactions": [{"id": 1, "recipientName": "Szkoła X", "recipientNipNumber": "5552126003"},
                             {"id": 2, "recipientName": "SZKOŁA  X", "recipientNipNumber": "5551234563"},
                             {"id": 3, "recipientName": "Szkoła X", "recipientNipNumber": "5552126003"}]}
    with _db() as db:
        book, conflicts = firmao_uzupelnij._nip_book(db, db.scalars(select(Company)).first(), data)
    k = firmao_uzupelnij._key("Szkoła X")
    assert k not in book  # 2:1 to tez konflikt: nie glosujemy
    assert conflicts[k] == {"5551234563": 1, "5552126003": 2}


def test_firmao_uzupelnij_tie_is_reported_and_rerun_changes_nothing(client):
    """Panel testowy 2.12.2026: remis 2:2 NIP-ow tej samej szkoly. Pierwsze uruchomienie wpisalo NIP z faktury do bazy,
    drugie liczylo go jako kolejne zrodlo (3:2) i uzupelnialo NIP-y. Teraz: konflikt do decyzji, drugie uruchomienie = zero."""
    from app import firmao_uzupelnij
    from app.models import Company, Contractor, Invoice

    with _db() as db:
        company = db.scalars(select(Company)).first()
        powiat = Contractor(company_id=company.id, name="POWIAT CHOJNICKI", nip="5551896650", source_ref="firmao:1")
        db.add(powiat)
        db.flush()
        for n in range(700, 705):
            _firmao_invoice(db, company, powiat, f"firmao:{n}", f"2026/01/{n}")
        db.commit()
    school = "Medyczna Szkoła Policealna im. ks. Jana Kaczkowskiego w Chojnicach"
    tx = lambda i, name, nip="": {"id": i, "mode": "SALE", "customer": {"id": 1}, "customerName": "POWIAT CHOJNICKI",  # noqa: E731
                                  "recipientName": name, "recipientNipNumber": nip}
    data = {"customers": [{"id": 1, "name": "POWIAT CHOJNICKI", "label": "POWIAT CHOJNICKI"}],
            "transactions": [tx(700, school.replace("im. ks.", "Im. Ks."), "5552126003"), tx(701, school, "5552126003"),
                             tx(702, school, "5552000259"), tx(703, school, "555-20-00-259"), tx(704, school)]}
    outs = []
    for _ in range(3):
        with _db() as db:
            outs.append(firmao_uzupelnij.run(db, db.scalars(select(Company)).first(), data))
            db.commit()
    first, second, third = outs
    assert first["odbiorcy"] == 5 and first["nip_odbiorcy_uzupelniony"] == 0
    assert first["konflikt_nip"] == [f"{school}: 5552000259 (2 dok.), 5552126003 (2 dok.)"]
    assert first["bez_nip"] == [f"2026/01/704: {school}"]
    for o in (second, third):
        assert o["odbiorcy"] == o["nip_odbiorcy_uzupelniony"] == o["skrocone"] == o["nabywca_na_karcie"] == 0
        assert o["konflikt_nip"] == first["konflikt_nip"] and o["bez_nip"] == first["bez_nip"]
    with _db() as db:
        nips = {i.source_ref: i.recipient_nip for i in db.scalars(select(Invoice))}
    assert nips["firmao:704"] == ""  # nic nie wybrano przez glosowanie
    # decyzja wlasciciela (--nip "nazwa=NIP") rozstrzyga konflikt i uzupelnia brakujace NIP-y tej jednostki
    with _db() as db:
        out = firmao_uzupelnij.run(db, db.scalars(select(Company)).first(), data, {school: "555-212-60-03"})
        db.commit()
    assert out["konflikt_nip"] == [] and out["bez_nip"] == [] and out["nip_odbiorcy_uzupelniony"] == 1
    with _db() as db:
        nips = {i.source_ref: i.recipient_nip for i in db.scalars(select(Invoice))}
    assert nips["firmao:704"] == "5552126003" and nips["firmao:702"] == "5552000259"  # NIP-y z faktur bez zmian


def test_firmao_import_skips_truncated_label(client):
    from app import firmao_import
    from app.models import Company, Contractor

    rows = [{"id": 779, "name": "AJA-ALKON SPÓŁKA Z OGRANICZONĄ ODPOWIEDZIALNOŚCIĄ", "label": "AJA-ALKON  SPÓŁKA",
             "nipNumber": "5260250995"},
            {"id": 780, "name": "AGENCJA OCHRONY GRYF SP. Z O.O.", "label": "Gryf Agencja Ochrony"}]
    with _db() as db:
        firmao_import.import_customers(db, rows, db.scalars(select(Company)).first().id)
        db.commit()
        got = {c.source_ref: c.short_name for c in db.scalars(select(Contractor))}
    assert got["firmao:779"] == "" and got["firmao:780"] == "Gryf Agencja Ochrony"


def test_issue_blocked_when_jst_recipient_has_no_nip(client):
    """Faktura z odbiorca JST bez NIP nie moze sie wystawic (inaczej wywrocilaby sie dopiero przy wysylce do KSeF,
    takze w trybie automatycznym i w umowach cyklicznych). Szkic zapisuje sie normalnie."""
    from app.models import Invoice

    data = {"kind": "vat", "issue_date": "2027-01-05", "sale_date": "2027-01-05", "issue_place": "Chojnice",
            "payment_method": "transfer", "due_date": "2027-01-12", "paid": "", "buyer_name": "POWIAT CHOJNICKI",
            "buyer_nip": "5551896650", "buyer_address": "ul. 31 Stycznia 56\n89-600 Chojnice", "contractor_id": "",
            "car_id": "", "notes": "", "item_name": ["Usługa"], "item_qty": ["1"], "item_unit": ["szt."],
            "item_price": ["123,00"], "item_rate": ["23"], "item_purchase": [""], "prices_gross": "1",
            "odb_on": "1", "odb_name": "ZSP w Nowym Kinczu", "odb_nip": "", "odb_role": "8", "odb_country": "PL",
            "action": "issue"}
    r = client.post("/faktury/nowa", data=data, follow_redirects=False)
    assert r.status_code == 200 and "muszą mieć NIP" in r.text
    with _db() as db:
        assert db.scalars(select(Invoice).where(Invoice.status == "issued")).first() is None
    r = client.post("/faktury/nowa", data=dict(data, action="draft"), follow_redirects=False)
    assert r.status_code == 303
    iid = int(r.headers["location"].rsplit("/", 1)[1])
    r = client.post(f"/faktury/{iid}/wystaw", follow_redirects=True)
    assert "muszą mieć NIP" in r.text and _get(Invoice, iid).status == "draft"
    from app import services
    import pytest
    with _db() as db, pytest.raises(services.ServiceError):
        services.issue_invoice(db, "test", iid)
    # rola "Odbiorca" (oddzial) moze byc bez NIP
    r = client.post("/faktury/nowa", data=dict(data, odb_role="2"), follow_redirects=False)
    assert r.status_code == 303


def test_recurring_with_jst_recipient_without_nip_not_saved(client):
    from app.models import RecurringInvoice
    from test_recurring import _form

    r = client.post("/umowy/nowa", data=_form(odb_on="1", odb_name="GOPS", odb_nip="", odb_role="8"))
    assert r.status_code == 200 and "muszą mieć NIP" in r.text
    with _db() as db:
        assert db.scalars(select(RecurringInvoice)).first() is None


def test_ksef_xml_of_invoice_sent_by_other_program_is_labelled(client):
    from app.models import Invoice

    iid = _new_invoice(client, "vat")
    assert "nie wysłany z Sygnavo" not in client.get(f"/faktury/{iid}").text
    with _db() as db:
        inv = db.get(Invoice, iid)
        inv.ksef_status, inv.ksef_number, inv.ksef_xml = "accepted", "5551859956-20261001-0100001AF629-AF", ""
        db.commit()
    assert "XML (podgląd, nie wysłany z Sygnavo)" in client.get(f"/faktury/{iid}").text
    r = client.get(f"/faktury/{iid}/ksef/xml")
    assert r.status_code == 200 and "PODGLĄD, nie wysłany z Sygnavo" in r.text
    assert r.text.startswith("<?xml")
    validate(r.content)  # komentarz nie psuje pliku


# ---------- wyglad ----------

def test_new_css_uses_font_scale():
    import re
    from pathlib import Path

    css = (Path(__file__).parent.parent / "app" / "static" / "app.css").read_text(encoding="utf-8")
    for sel in (".ksef-tg", ".ksef-toast", ".odb", ".doc-recipient", ".kf-help"):
        for block in re.findall(re.escape(sel) + r"[^{]*\{([^}]*)\}", css):
            for size in re.findall(r"font-size:\s*([^;]+)", block):
                assert "var(--fs" in size, (sel, size)
