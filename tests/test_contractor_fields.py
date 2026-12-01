"""Edycja pol wprost w naglowku karty kontrahenta (telefon, e-mail, adres, NIP...): zmienia tylko to jedno pole."""
from tests.test_contacts import _contractor


def _get(cid):
    from app.db import SessionLocal
    from app.models import Contractor

    with SessionLocal() as db:
        c = db.get(Contractor, cid)
        db.expunge(c)
        return c


def test_card_shows_edit_buttons_and_keeps_links(client):
    cid = _contractor(client)
    client.post(f"/kontrahenci/{cid}/pole", data={"pole": "phone", "phone": "523981080"})
    card = client.get(f"/kontrahenci/{cid}").text
    assert 'href="tel:523981080"' in card  # klikniecie numeru nadal dzwoni
    for key in ("name", "nip", "adres", "phone", "website"):
        assert f'class="kf-ed" data-kf="{key}"' in card
        assert f'class="card kf-form" data-kf="{key}"' in card
    # puste pola mozna uzupelnic z "+ dodaj"
    assert 'class="kf-ed kf-chip" data-kf="email"' in card
    assert 'class="kf-ed kf-chip" data-kf="phone"' not in card
    # stary formularz "Dane kontrahenta (edycja)" zostaje
    assert "Dane kontrahenta (edycja)" in card


def test_single_field_changes_only_that_field(client):
    cid = _contractor(client)
    before = _get(cid)
    r = client.post(f"/kontrahenci/{cid}/pole", data={"pole": "email", "email": " biuro@hurt.pl "},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/kontrahenci/{cid}"
    c = _get(cid)
    assert c.email == "biuro@hurt.pl"
    # reszta bez zmian (formularz pola nie wysyla innych pol, wiec nie moga sie wyczyscic)
    for f in ("name", "nip", "street", "postal_code", "city", "country", "website", "phone", "is_company",
              "ksef_auto", "customer_type", "notes", "regon", "krs"):
        assert getattr(c, f) == getattr(before, f), f
    assert "e-mail: (puste) → biuro@hurt.pl" in client.get(f"/kontrahenci/{cid}").text  # Historia


def test_address_nip_type_and_date(client):
    cid = _contractor(client)
    client.post(f"/kontrahenci/{cid}/pole", data={"pole": "adres", "street": "Nieżychowice 95",
                                                 "postal_code": "89-620", "city": "Chojnice", "country": "de"})
    c = _get(cid)
    assert (c.street, c.postal_code, c.city, c.country) == ("Nieżychowice 95", "89-620", "Chojnice", "DE")
    client.post(f"/kontrahenci/{cid}/pole", data={"pole": "nip", "nip": "555-103-36 47"})
    assert _get(cid).nip == "5551033647"
    client.post(f"/kontrahenci/{cid}/pole", data={"pole": "customer_type", "customer_type": "nie-ma-takiego"})
    assert _get(cid).customer_type == ""
    client.post(f"/kontrahenci/{cid}/pole", data={"pole": "customer_type", "customer_type": "CUSTOMER"})
    assert _get(cid).customer_type == "CUSTOMER"
    assert "typ: (puste) → Klient" in client.get(f"/kontrahenci/{cid}").text
    client.post(f"/kontrahenci/{cid}/pole", data={"pole": "next_contact", "next_contact": "2026-12-15"})
    assert str(_get(cid).next_contact) == "2026-12-15"
    client.post(f"/kontrahenci/{cid}/pole", data={"pole": "next_contact", "next_contact": ""})
    assert _get(cid).next_contact is None


def test_empty_name_rejected_and_unknown_field(client):
    cid = _contractor(client)
    client.post(f"/kontrahenci/{cid}/pole", data={"pole": "name", "name": "  "})
    assert _get(cid).name == "Hurt Sp. z o.o."
    assert client.post(f"/kontrahenci/{cid}/pole", data={"pole": "company_id", "company_id": "2"}).status_code == 400
    assert client.post("/kontrahenci/999999/pole", data={"pole": "phone", "phone": "1"}).status_code == 404


def test_full_form_still_saves_everything(client):
    cid = _contractor(client)
    client.post(f"/kontrahenci/{cid}", data={"name": "Hurt 2", "nip": "526-025-09-95", "country": "pl",
                                            "is_company": "1", "ksef_auto": "1", "phone": "600"})
    c = _get(cid)
    assert (c.name, c.nip, c.country, c.ksef_auto, c.phone, c.website) == ("Hurt 2", "5260250995", "PL", True, "600", "")
