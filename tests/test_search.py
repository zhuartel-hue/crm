"""Wspolne wyszukiwanie: bez wielkosci liter i polskich znakow, fragment nazwy, cyfry NIP; podpowiedzi pod wyszukiwarkami."""
from test_app import _new_invoice


def test_fold():
    from app import search

    assert search.fold("MUŻYK Łódź Zażółć") == "muzyk lodz zazolc"
    assert search.words("  Jan   KOWALSKI ") == ["jan", "kowalski"]


def test_invoice_list_ignores_case_and_polish_letters(client):
    _new_invoice(client, "vat", buyer_name="MUŻYK Spółka", buyer_nip="555-173-95-48")
    _new_invoice(client, "vat", buyer_name="Muzeum w Łodzi")
    _new_invoice(client, "vat", buyer_name="Jan Kowalski")
    page = client.get("/faktury", params={"q": "muz"}).text
    assert "MUŻYK Spółka" in page and "Muzeum w Łodzi" in page and "Jan Kowalski" not in page
    page = client.get("/faktury", params={"q": "mużyk"}).text
    assert "MUŻYK Spółka" in page and "Muzeum" not in page
    page = client.get("/faktury", params={"q": "lodzi muzeum"}).text  # kazde slowo, dowolna kolejnosc
    assert "Muzeum w Łodzi" in page and "MUŻYK" not in page
    page = client.get("/faktury", params={"q": "5551739548"}).text  # NIP bez myslnikow
    assert "MUŻYK Spółka" in page and "Muzeum" not in page
    page = client.get("/faktury", params={"q": "173-95"}).text
    assert "MUŻYK Spółka" in page
    page = client.get("/faktury", params={"q": "100%"}).text  # znak % nie jest wieloznacznikiem
    assert "MUŻYK" not in page and "Kowalski" not in page


def test_contractor_suggestions_and_other_company_hint(client):
    client.post("/kontrahenci/nowy", data={"name": "Muzeum Historyczne", "nip": "5551739548", "city": "Chojnice",
                                           "is_company": "1", "email": "muzeum@example.com"})
    client.post("/kontrahenci/nowy", data={"name": "Janka Muzolf", "is_company": "1"})
    client.post("/kontrahenci/nowy", data={"name": "Ala Nowak", "is_company": "1"})
    r = client.get("/szukaj/podpowiedzi", params={"q": "MUŻ"}).json()
    names = [i["label"] for i in r["items"]]
    assert names == ["Muzeum Historyczne", "Janka Muzolf"]  # najpierw trafienia od poczatku nazwy
    assert r["items"][0]["nip"] == "5551739548" and r["items"][0]["url"].startswith("/kontrahenci/")
    assert client.get("/szukaj/podpowiedzi", params={"q": "m"}).json()["items"] == []  # od 2 znakow
    assert [i["label"] for i in client.get("/szukaj/podpowiedzi", params={"q": "555173"}).json()["items"]] == [
        "Muzeum Historyczne"]
    # Druga firma: nic nie ma, ale podpowiedz mowi, gdzie sa trafienia.
    client.post("/firma/2")
    r = client.get("/szukaj/podpowiedzi", params={"q": "muz"}).json()
    assert r["items"] == [] and len(r["inne"]) == 1 and r["inne"][0]["id"] == 1 and r["inne"][0]["n"] == 2
    # Pole "Do" w poczcie: tylko kontrahenci z e-mailem, z biezacej firmy.
    client.post("/firma/1")
    r = client.get("/szukaj/podpowiedzi", params={"q": "muz", "typ": "email"}).json()
    assert [i["email"] for i in r["items"]] == ["muzeum@example.com"]


def test_product_suggestions(client):
    client.post("/produkty/nowy", data={"code": "ŻAR-1", "name": "Żarówka LED", "unit": "szt.", "vat_rate": "23",
                                        "price_net": "1,00", "price_mode": "net", "active": "1"})
    r = client.get("/szukaj/podpowiedzi", params={"q": "zaro", "typ": "produkt"}).json()
    assert [i["label"] for i in r["items"]] == ["Żarówka LED"]
    assert "Żarówka LED" in client.get("/produkty", params={"q": "zarowka"}).text


def test_search_boxes_have_suggestions(client):
    for path in ("/faktury", "/kontrahenci", "/oferty", "/zamowienia", "/wz", "/koszty", "/naleznosci", "/umowy",
                 "/polaczenia", "/zadania", "/kontakty", "/sprzet", "/produkty"):
        page = client.get(path).text
        assert 'name="q" data-suggest=' in page, path


def test_regex_prefilter_never_changes_result(client):
    """Filtr wstepny (wyrazenie regularne) tylko przyspiesza: wynik zawsze taki jak sam translate()+lower()."""
    import random

    from sqlalchemy import func, select

    from app import search
    from app.db import SessionLocal
    from app.models import Contractor

    names = ["MUŻYK Spółka", "Łódź Żółć", "ząb ĄĘ", "100% [test] a.b", "Kowalski (PPUH)", "Ölmühle Ärger", "ŠKODA č",
             "zzz", "a_b", "x\\y", "Ñandú", "Zażółć gęślą jaźń"]
    with SessionLocal() as db:
        for n in names:
            db.add(Contractor(company_id=1, name=n))
        db.commit()
        rnd = random.Random(5)
        queries = ["muz", "LODZ", "zol", "%", "[t", "a.b", "a_b", "x\\y", "(ppuh)", "olm", "skoda", "nan", "gesla jazn",
                   "ząb", "Ę", "zz"] + ["".join(rnd.choice("azłóćę.%_") for _ in range(2)) for _ in range(40)]
        for q in queries:
            got = set(db.scalars(select(Contractor.name).where(search.match(q, Contractor.name))))
            exact = {n for n in names if all(w in search.fold(n) for w in search.words(q))}
            assert got == exact, q
            assert db.scalar(select(func.count()).where(search.match(q, Contractor.name))) == len(exact)


def test_email_suggestions_people_of_contractor(client):
    """Pole "Do" przy kontrahencie (wlasciciel 4.12.2026): wszystkie jego osoby bez wpisywania, zawezane fragmentem
    (bez polskich znakow), osoba bez e-maila na koncu i nie do wybrania; obcy kontrahent (inna firma) nic nie zwraca."""
    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models import Contact, Contractor

    client.post("/kontrahenci/nowy", data={"name": "Żwirownia Chojnice", "is_company": "1"})
    client.post("/kontrahenci/nowy", data={"name": "Kwiaciarnia", "is_company": "1", "email": "biuro@kwiaty.test"})
    with SessionLocal() as db:
        c = db.scalar(select(Contractor).where(Contractor.name == "Żwirownia Chojnice"))
        db.add_all([Contact(company_id=c.company_id, contractor_id=c.id, first_name="Anna", last_name="Kwiatkowska",
                            email="anna@zw.test"),
                    Contact(company_id=c.company_id, contractor_id=c.id, first_name="Jan", last_name="Bez", email=""),
                    Contact(company_id=c.company_id, contractor_id=c.id, first_name="Łukasz", last_name="Żak",
                            email="lz@zw.test; biuro@zw.test")])
        db.commit()
        cid = c.id
    get = lambda q: client.get("/szukaj/podpowiedzi", params={"q": q, "typ": "email", "kontrahent": cid}).json()["items"]
    assert [(i["email"], bool(i.get("disabled"))) for i in get("")] == [
        ("anna@zw.test", False), ("lz@zw.test", False), ("biuro@zw.test", False), ("", True)]
    assert [i["email"] for i in get("lukasz")] == ["lz@zw.test", "biuro@zw.test"]        # bez polskich znakow
    assert [i["email"] for i in get("KWIA")] == ["anna@zw.test", "biuro@kwiaty.test"]   # najpierw osoby kontrahenta
    assert [(i["label"], i["email"]) for i in get("j")] == [("Jan Bez", "")]            # 1 litera: tylko jego osoby
    # bez kontrahenta jak dotad: od 2 liter, bez osob bez e-maila
    assert client.get("/szukaj/podpowiedzi", params={"q": "", "typ": "email"}).json()["items"] == []
    # kontrahent bez osob i bez adresu: jedna pozycja "Dodaj osobe" (zamiast pustki, ktora wygladala jak blad)
    with SessionLocal() as db:
        kw = db.scalar(select(Contractor).where(Contractor.name == "Kwiaciarnia"))
        kw.email = ""
        db.commit()
        kid = kw.id
    r = client.get("/szukaj/podpowiedzi", params={"q": "", "typ": "email", "kontrahent": kid}).json()["items"]
    assert [(i["label"], i["go"]) for i in r] == [("+ Dodaj osobę z adresem e-mail", f"/kontakty/nowy?kontrahent={kid}")]
    assert not any(i.get("add") for i in get(""))   # kontrahent z adresami: bez tej pozycji
    client.post("/firma/2")
    assert get("") == []   # kontrahent innej firmy: nic
