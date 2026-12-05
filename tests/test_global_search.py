"""Wyszukiwarka calego programu (gorny pasek): kontrahenci, osoby kontaktowe, maile; te same zasady co listy."""
import datetime as dt

from test_mail import _account, fake_mail  # noqa: F401


def _seed(client):
    client.post("/kontrahenci/nowy", data={"name": "Muzeum Historyczne", "nip": "555-173-95-48", "city": "Chojnice",
                                           "is_company": "1"})
    client.post("/kontrahenci/nowy", data={"name": "Janka Muzolf", "is_company": "1"})
    client.post("/kontrahenci/nowy", data={"name": "Ala Nowak", "is_company": "1"})
    from app.db import SessionLocal
    from app.models import Contractor

    with SessionLocal() as db:
        mid = db.query(Contractor).filter_by(name="Muzeum Historyczne").one().id
    client.post("/kontakty/nowy", data={"first_name": "Łukasz", "last_name": "Mużyk", "position": "Dyrektor",
                                        "email": "lm@muzeum.pl", "contractor_id": str(mid)})
    client.post("/kontakty/nowy", data={"first_name": "Ewa", "last_name": "Kowal"})
    return mid


def _mails(acc_id):
    from app.db import SessionLocal
    from app.models import MailMessage

    with SessionLocal() as db:
        for i, (subj, box, direction) in enumerate([("Oferta dla muzeum", "", "in"), ("Re: Muzeum faktura", "", "out"),
                                                    ("Muzeum archiwum", "archiwum", "in"), ("Muzeum spam", "spam", "in"),
                                                    ("Muzeum kosz", "kosz", "in"), ("Muzeum szkic", "", "drf"),
                                                    ("Inny temat", "", "in")]):
            db.add(MailMessage(account_id=acc_id, direction=direction, box=box, folder="INBOX", subject=subj,
                               from_addr="x@test.pl", from_name="Nadawca", to_addrs="biuro@margot.test",
                               date=dt.datetime(2026, 11, 1 + i, 10, 0)))
        db.commit()


def test_groups_in_order_and_same_rules_as_lists(client, fake_mail):  # noqa: F811
    mid = _seed(client)
    _mails(_account(client))
    r = client.get("/szukaj/wszystko", params={"q": "MUŻ"})
    assert r.headers["cache-control"] == "no-store"
    j = r.json()
    assert [g["key"] for g in j["groups"]] == ["kontrahenci", "kontakty", "maile", "faktury", "oferty", "produkty"]
    k, p, m = j["groups"][:3]
    # Kontrahenci: jak lista /kontrahenci (nazwa albo osoba kontaktowa); najpierw nazwa od poczatku.
    assert [i["label"] for i in k["items"]] == ["Muzeum Historyczne", "Janka Muzolf"] and k["total"] == 2
    assert k["items"][0]["url"] == f"/kontrahenci/{mid}" and "NIP 5551739548 · Chojnice" == k["items"][0]["sub"]
    assert k["all_url"] == "/kontrahenci?q=MU%C5%BB"
    # Osoby kontaktowe: z nazwa kontrahenta i linkiem do jego karty.
    assert [i["label"] for i in p["items"]] == ["Łukasz Mużyk"] and p["items"][0]["firm_url"] == f"/kontrahenci/{mid}"
    assert "Muzeum Historyczne" in p["items"][0]["sub"] and p["all_url"] == "/kontakty?q=MU%C5%BB"
    # Maile: odebrane, wyslane i archiwum; bez spamu, kosza i roboczych; najnowsze pierwsze.
    assert [i["label"] for i in m["items"]] == ["Muzeum archiwum", "Re: Muzeum faktura", "Oferta dla muzeum"]
    assert m["total"] == 3 and m["items"][1]["out"] and m["items"][1]["sub"].startswith("do: ")
    # "Pokaz wszystkie maile" otwiera Poczte z tymi samymi mailami.
    page = client.get(m["all_url"]).text
    for s in ("Muzeum archiwum", "Re: Muzeum faktura", "Oferta dla muzeum", "we wszystkich folderach"):
        assert s in page, s
    for s in ("Muzeum spam", "Muzeum kosz", "Muzeum szkic", "Inny temat"):
        assert s not in page, s
    # Liczby zgadzaja sie z listami.
    assert "Janka Muzolf" in client.get(k["all_url"]).text and "Ala Nowak" not in client.get(k["all_url"]).text
    assert "Ewa" not in client.get(p["all_url"]).text


def test_nip_digits_short_query_and_other_company(client):
    _seed(client)
    j = client.get("/szukaj/wszystko", params={"q": "555173"}).json()
    assert [i["label"] for i in j["groups"][0]["items"]] == ["Muzeum Historyczne"]
    assert client.get("/szukaj/wszystko", params={"q": "m"}).json()["groups"] == []  # od 2 znakow
    assert client.get("/szukaj/wszystko", params={"q": "100%"}).json()["groups"][0]["total"] == 0
    # Druga firma nic nie ma: wyszukiwarka mowi, w ktorej firmie sa trafienia.
    client.post("/firma/2")
    j = client.get("/szukaj/wszystko", params={"q": "muz"}).json()
    assert all(g["total"] == 0 for g in j["groups"]) and j["inne"][0]["id"] == 1 and j["inne"][0]["n"] >= 3


def test_more_than_limit_shows_total(client):
    for i in range(8):
        client.post("/kontrahenci/nowy", data={"name": f"Kamera Serwis {i}", "is_company": "1"})
    g = client.get("/szukaj/wszystko", params={"q": "kamera"}).json()["groups"][0]
    assert len(g["items"]) == 4 and g["total"] == 8


def test_groups_follow_role_and_plan():
    from app import global_search

    assert [g.key for g in global_search.allowed_groups(lambda p: p != "/poczta")] == [
        "kontrahenci", "kontakty", "faktury", "oferty", "produkty"]
    # Magazyn: tylko produkty (z jego stron).
    from app import users

    assert [g.key for g in global_search.allowed_groups(lambda p: users.can_open("magazyn", p))] == ["produkty"]
    assert global_search.allowed_groups(lambda p: False) == []


def test_search_box_in_top_bar_on_every_page(client):
    for path in ("/", "/faktury", "/kontrahenci", "/poczta", "/ustawienia"):
        page = client.get(path).text
        assert 'id="gs-q"' in page and "/static/globalsearch.js" in page and 'id="gs-open"' in page, path


def test_invoices_offers_products_groups(client):
    from test_app import _new_invoice
    from test_offers import _offer

    iid = _new_invoice(client, "vat", buyer_name="Muzeum Historyczne", buyer_nip="555-173-95-48")
    _new_invoice(client, "vat", buyer_name="Jan Kowalski")
    oid = _offer(client, recipient_name="MUŻYK Instalacje", title="Monitoring hali")
    _offer(client, recipient_name="Inna Firma", title="Serwis")
    client.post("/produkty/nowy", data={"code": "MUZ-1", "name": "Kamera muzealna 4K", "unit": "szt.", "vat_rate": "23",
                                        "price_net": "1000,00", "price_mode": "net", "active": "1", "ean": "5901234123457"})
    client.post("/produkty/nowy", data={"code": "OLD", "name": "Muzeum stara kamera", "unit": "szt.", "vat_rate": "23",
                                        "price_net": "1,00", "price_mode": "net"})  # nieaktywny: lista go nie pokazuje
    g = {x["key"]: x for x in client.get("/szukaj/wszystko", params={"q": "muz"}).json()["groups"]}
    f, o, p = g["faktury"], g["oferty"], g["produkty"]
    assert [i["url"] for i in f["items"]] == [f"/faktury/{iid}"] and f["total"] == 1
    assert "Muzeum Historyczne" in f["items"][0]["sub"] and f["items"][0]["meta"].endswith("zł")
    assert [i["url"] for i in o["items"]] == [f"/oferty/{oid}"] and "Monitoring hali" in o["items"][0]["label"]
    assert "MUŻYK Instalacje" in o["items"][0]["sub"]
    assert [i["label"] for i in p["items"]] == ["Kamera muzealna 4K"] and p["items"][0]["url"].startswith("/produkty/")
    assert "MUZ-1" in p["items"][0]["sub"] and p["items"][0]["meta"] == "1\u00a0000,00 zł netto"
    # NIP nabywcy znajduje fakture; numer faktury tez.
    g = {x["key"]: x for x in client.get("/szukaj/wszystko", params={"q": "5551739548"}).json()["groups"]}
    assert g["faktury"]["total"] == 1
    # "Pokaz wszystkie ..." prowadzi do listy z tymi samymi wynikami.
    page = client.get(f["all_url"]).text
    assert "Muzeum Historyczne" in page and "Jan Kowalski" not in page
    page = client.get(o["all_url"]).text
    assert "MUŻYK Instalacje" in page and "Inna Firma" not in page
    page = client.get(p["all_url"]).text
    assert "Kamera muzealna 4K" in page and "Muzeum stara kamera" not in page
