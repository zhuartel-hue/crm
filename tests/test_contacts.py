"""Osoby kontaktowe: dodawanie przy kontrahencie, wyszukiwanie, poczta rozpoznaje firme po mailu osoby, import z Firmao."""
import json

from tests.test_list_width import live_app  # noqa: F401  (serwer dla testu w przegladarce)


def _contractor(client, name="Hurt Sp. z o.o.", nip="5260250995"):
    r = client.post("/kontrahenci/nowy", data={"name": name, "nip": nip, "is_company": "1", "street": "Długa 2",
                                              "postal_code": "00-002", "city": "Warszawa", "country": "PL",
                                              "website": "hurt.pl"}, follow_redirects=False)
    assert r.status_code == 303
    from app.db import SessionLocal
    from app.models import Contractor

    with SessionLocal() as db:
        return db.query(Contractor).filter_by(name=name).one().id


def test_contact_crud_and_contractor_card(client):
    from app.db import SessionLocal
    from app.models import Contact, Contractor

    cid = _contractor(client)
    assert "+ Osoba" in client.get(f"/kontrahenci/{cid}").text
    r = client.post("/kontakty/nowy", data={"first_name": "Anna", "last_name": "Nowak", "position": "Zakupy",
                                           "email": "anna@hurt.pl", "phone": "600100200", "contractor_id": str(cid),
                                           "back": "kontrahent"}, follow_redirects=False)
    assert r.headers["location"] == f"/kontrahenci/{cid}"
    card = client.get(f"/kontrahenci/{cid}").text
    assert "Anna Nowak" in card and "tel:600100200" in card
    with SessionLocal() as db:
        assert db.get(Contractor, cid).website == "hurt.pl"
        pid = db.query(Contact).one().id
    assert "Anna Nowak" in client.get("/kontakty?q=hurt").text
    assert "Hurt Sp. z o.o." in client.get("/kontrahenci?q=nowak").text
    assert "Hurt Sp. z o.o." in client.get(f"/faktury/nowa?kontrahent={cid}").text
    assert "Podaj imię" in client.post("/kontakty/nowy", data={"first_name": ""}).text
    client.post(f"/kontakty/{pid}/usun")
    with SessionLocal() as db:
        assert db.query(Contact).count() == 0 and db.get(Contractor, cid) is not None


def test_mail_matches_contractor_by_contact_email(client):
    from app.db import SessionLocal
    from app.mail.service import contractor_for
    from app.models import Contact

    cid = _contractor(client)
    with SessionLocal() as db:
        db.add(Contact(company_id=1, first_name="Jan", email="Jan@Hurt.pl", contractor_id=cid))
        db.commit()
        assert contractor_for(db, ["jan@hurt.pl"], 1).id == cid
        assert contractor_for(db, ["inny@x.pl"], 1) is None


def test_import_contacts_from_firmao(client):
    from app.db import SessionLocal
    from app.models import Contact

    customers = [{"id": 176, "name": "POLIPOL MEBLE", "nipNumber": "7811721460"}]
    contacts = [{"id": 285, "firstName": "Edyta", "lastName": "Owśnicka", "position": "Sekretarka",
                 "emails": ["sekretariat@polipol.pl"], "phones": ["+48 1", "+48 2"], "customer": {"id": 176}},
                {"id": 286, "firstName": "Adrian", "lastName": "Nowak", "email": "adrian@bank.pl"}]
    files = {"customers": ("c.json", json.dumps(customers).encode(), "application/json"),
             "contacts": ("p.json", json.dumps(contacts).encode(), "application/json")}
    r = client.post("/import/firmao", files=files)
    assert "Osoby kontaktowe:</b> 2 nowych" in r.text
    with SessionLocal() as db:
        e = db.query(Contact).filter_by(source_ref="firmao:285").one()
        assert e.contractor.name == "POLIPOL MEBLE" and e.phone == "+48 1" and e.phone2 == "+48 2"
        assert db.query(Contact).filter_by(source_ref="firmao:286").one().contractor_id is None
    r = client.post("/import/firmao", files={"contacts": ("p.json", json.dumps(contacts).encode(), "application/json")})
    assert "0 nowych, 2 zaktualizowanych" in r.text


def test_contractor_notes(client):
    from app.db import SessionLocal
    from app.models import Contractor, ContractorNote

    with SessionLocal() as db:
        c = Contractor(company_id=1, name="Klient Notatek")
        db.add(c)
        db.commit()
        cid = c.id
    r = client.post(f"/kontrahenci/{cid}/notatki", data={"text": "Dzwonił w sprawie alarmu"}, follow_redirects=False)
    assert r.status_code == 303
    page = client.get(f"/kontrahenci/{cid}").text
    assert "Dzwonił w sprawie alarmu" in page and "admin" in page
    with SessionLocal() as db:
        nid = db.query(ContractorNote).one().id
    # edycja w miejscu: formularz jest na karcie, zapis zmienia tresc
    assert f'action="/kontrahenci/{cid}/notatki/{nid}"' in page
    r = client.post(f"/kontrahenci/{cid}/notatki/{nid}", data={"text": "Dzwonił w sprawie alarmu, oddzwonić jutro"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith(f"#notatka-{nid}")
    with SessionLocal() as db:
        assert db.get(ContractorNote, nid).text == "Dzwonił w sprawie alarmu, oddzwonić jutro"
    client.post(f"/kontrahenci/{cid}/notatki/{nid}", data={"text": "  "})
    with SessionLocal() as db:
        assert db.get(ContractorNote, nid).text == "Dzwonił w sprawie alarmu, oddzwonić jutro"
    # stala notatka kontrahenta, wpisywana wprost na karcie
    client.post(f"/kontrahenci/{cid}/notatka-stala", data={"notes": "Płaci zawsze przelewem"})
    with SessionLocal() as db:
        assert db.get(Contractor, cid).notes == "Płaci zawsze przelewem"
    assert "Płaci zawsze przelewem" in client.get(f"/kontrahenci/{cid}").text
    client.post(f"/kontrahenci/{cid}/notatki/{nid}/usun")
    assert "Brak notatek." in client.get(f"/kontrahenci/{cid}").text


def test_contractor_mail_history_per_contact(client):
    import datetime as dt

    from app.db import SessionLocal
    from app.models import Contact, MailAccount, MailMessage

    cid = _contractor(client)
    with SessionLocal() as db:
        acc = MailAccount(company_id=1, email="biuro@margot.pl")
        db.add(acc)
        a = Contact(company_id=1, contractor_id=cid, first_name="Anna", email="anna@hurt.pl")
        b = Contact(company_id=1, contractor_id=cid, first_name="Bartek", email="bartek@hurt.pl")
        db.add_all([a, b])
        db.flush()
        now = dt.datetime(2026, 11, 20, 10, 0)
        db.add_all([
            MailMessage(account_id=acc.id, direction="in", subject="Zamówienie od Anny", from_addr="anna@hurt.pl", date=now),
            MailMessage(account_id=acc.id, direction="out", subject="Oferta dla Bartka", to_addrs="Bartek <bartek@hurt.pl>",
                        date=now),
            MailMessage(account_id=acc.id, direction="in", subject="Obcy mail", from_addr="ktos@inny.pl", date=now),
            MailMessage(account_id=acc.id, direction="in", subject="Od księgowej", from_addr="ksiegowa@hurt.pl", date=now),
            MailMessage(account_id=acc.id, direction="in", subject="Z gmaila", from_addr="ktos@gmail.com", date=now)])
        db.commit()
        aid = a.id
    page = client.get(f"/kontrahenci/{cid}/maile").text
    assert "Zamówienie od Anny" in page and "Oferta dla Bartka" in page and "Obcy mail" not in page
    assert "Od księgowej" in page and "Z gmaila" not in page  # cała domena firmy, bez darmowych poczt
    page = client.get(f"/kontrahenci/{cid}/maile?osoba={aid}").text
    assert "Zamówienie od Anny" in page and "Oferta dla Bartka" not in page
    card = client.get(f"/kontrahenci/{cid}").text
    assert "Cała historia" in card and "Oferta dla Bartka" in card
    person = client.get(f"/kontakty/{aid}").text
    assert "Maile z tą osobą (1)" in person and "Zamówienie od Anny" in person
    assert "Oferta dla Bartka" not in person and "Obcy mail" not in person and "Od księgowej" not in person
    assert f'href="/kontrahenci/{cid}"' in person  # firma jako link do karty
    assert "wroc=/kontakty/" in person


def test_contractor_links_and_full_card(client):
    from app.db import SessionLocal
    from app.models import Contractor, Invoice
    from test_app import _new_invoice
    inv_id = _new_invoice(client, "vat", buyer_name="Firma Linkowa", due_date="2020-01-01")
    with SessionLocal() as db:
        cid = db.get(Invoice, inv_id).contractor_id
        other = Contractor(company_id=2, name="Obca Firma", is_company=True, country="PL")
        db.add(other)
        db.commit()
        other_id = other.id
    link = f'class="klink" href="/kontrahenci/{cid}">Firma Linkowa</a>'
    assert link in client.get("/faktury").text
    assert link in client.get("/naleznosci").text
    assert link in client.get(f"/faktury/{inv_id}").text
    card = client.get(f"/kontrahenci/{cid}").text
    for part in ("Do zapłaty", "Po terminie", 'id="faktury"', 'id="wz"', 'id="koszty"', 'id="historia"',
                 'id="maile"', 'id="notatki"', "Dane kontrahenta (edycja)", "Faktury (1)"):
        assert part in card, part
    assert "123,00" in card  # zaleglosc
    # karta innej firmy niedostepna
    assert client.get(f"/kontrahenci/{other_id}").status_code == 404


def test_contractor_files(client):
    from app.db import SessionLocal
    from app.models import Contractor
    with SessionLocal() as db:
        c = Contractor(company_id=1, name="Plikowa", is_company=True, country="PL")
        db.add(c)
        db.commit()
        cid = c.id
    r = client.post(f"/kontrahenci/{cid}/pliki", data={"title": "Skan pisma"},
                    files={"files": ("pismo.pdf", b"%PDF-1.4 test", "application/octet-stream")})
    assert "Dodano plików: 1" in r.text and "Skan pisma" in r.text
    import re
    fid = int(re.search(rf"/kontrahenci/{cid}/pliki/(\d+)", r.text).group(1))
    got = client.get(f"/kontrahenci/{cid}/pliki/{fid}")
    assert got.status_code == 200 and got.content.startswith(b"%PDF") and got.headers["content-type"] == "application/pdf"
    client.post("/firma/2")
    assert client.get(f"/kontrahenci/{cid}/pliki/{fid}").status_code == 404
    client.post("/firma/1")
    assert "Plik usunięty" in client.post(f"/kontrahenci/{cid}/pliki/{fid}/usun").text


def test_contact_edit_form_shows_person(client):
    """Klik w osobę na liście otwiera jej dane, nie pusty formularz nowej osoby."""
    from app.db import SessionLocal
    from app.models import Contact

    cid = _contractor(client)
    client.post("/kontakty/nowy", data={"first_name": "Andrzej", "last_name": "Bruski", "position": "Prezes",
                                       "email": "andrzej@hurt.pl", "phone": "600300400", "contractor_id": str(cid)})
    with SessionLocal() as db:
        pid = db.query(Contact).one().id
    assert f'href="/kontakty/{pid}"' in client.get("/kontakty").text
    page = client.get(f"/kontakty/{pid}").text
    assert "Nowa osoba kontaktowa</h1>" not in page
    assert "<h1>Andrzej Bruski</h1>" in page
    assert 'value="Andrzej"' in page and 'value="Bruski"' in page and 'value="600300400"' in page
    assert f'action="/kontakty/{pid}"' in page and "Usuń osobę" in page
    r = client.post(f"/kontakty/{pid}", data={"first_name": "Andrzej", "last_name": "Bruski", "position": "Dyrektor",
                                            "contractor_id": str(cid)}, follow_redirects=False)
    assert r.status_code in (302, 303)
    with SessionLocal() as db:
        assert db.query(Contact).count() == 1 and db.get(Contact, pid).position == "Dyrektor"


def test_contractor_tabs_mails_after_notes(client):
    """Zakładka Maile stoi zaraz za Notatkami, przed Fakturami."""
    cid = _contractor(client)
    card = client.get(f"/kontrahenci/{cid}").text
    tabs = card[card.index('id="ktabs"'):]
    assert tabs.index('href="#notatki"') < tabs.index('href="#maile"') < tabs.index('href="#faktury"')


def test_klink_inside_row_link_is_span():
    from app.main import _klink
    s = str(_klink(7, "Hurt & Co", inner=True))
    assert s.startswith('<span class="klink"') and 'data-href="/kontrahenci/7"' in s and "Hurt &amp; Co" in s
    assert str(_klink(None, "X", inner=True)) == "X"


def test_contractor_mail_list_whole_row_opens_mail(client):
    """Wlasciciel 2.12.2026: na liscie maili kontrahenta otwieral sie mail tylko po kliknieciu w temat;
    caly wiersz ma prowadzic do maila, a podglad tresci bez gwiazdek z Firmao ("**Adres:**")."""
    import datetime as dt

    from app.db import SessionLocal
    from app.models import MailAccount, MailMessage

    cid = _contractor(client, name="Gmina Test", nip="5551908755")
    with SessionLocal() as db:
        acc = MailAccount(company_id=1, email="biuro2@margot.pl")
        db.add(acc)
        db.flush()
        m = MailMessage(account_id=acc.id, direction="in", subject="dane do faktury", from_addr="d@gminatest.pl",
                        body_text="**Nabywca:** Gmina **Adres:** ul. Prosta 1", date=dt.datetime(2026, 3, 26, 11, 59))
        db.add(m)
        from app.models import Contractor
        db.get(Contractor, cid).email = "urzad@gminatest.pl"
        db.commit()
        mid = m.id
    page = client.get(f"/kontrahenci/{cid}/maile").text
    assert f'data-href="/poczta/{mid}"' in page and "mrow-link" in page
    assert "Nabywca: Gmina Adres: ul. Prosta 1" in page and "**" not in page.split("dane do faktury", 1)[1][:400]
    assert client.get(f"/poczta/{mid}").status_code == 200


def test_contact_mail_list_in_columns(client):
    """Wlasciciel 2.12.2026: lista "Maile z ta osoba" ma miec rowne kolumny (Data, rodzaj, Od / do, Temat)
    jak "Cala historia"; wiersze nadal sie rozwijaja (podglad, Odpowiedz, Otworz)."""
    import datetime as dt

    from app.db import SessionLocal
    from app.models import Contact, MailAccount, MailMessage

    cid = _contractor(client, name="Polipol Test", nip="7811851577")
    with SessionLocal() as db:
        acc = MailAccount(company_id=1, email="biuro3@margot.pl")
        db.add(acc)
        p = Contact(company_id=1, contractor_id=cid, first_name="Honorata", email="h@polipoltest.pl")
        db.add(p)
        db.flush()
        db.add(MailMessage(account_id=acc.id, direction="in", subject="Wymiana kamer", from_addr="h@polipoltest.pl",
                           from_name="Karnecka, Honorata", date=dt.datetime(2026, 11, 3, 11, 51)))
        db.commit()
        pid = p.id
    page = client.get(f"/kontakty/{pid}").text
    head = page.split('class="ml-row ml-head"', 1)[1][:200]
    assert head.index("Data") < head.index("Od / do") < head.index("Temat")
    row = page.split('<summary class="ml-row"', 1)[1].split("</summary>", 1)[0]
    assert row.index("03.11.2026") < row.index("odebrany") < row.index("Karnecka") < row.index("Wymiana kamer")
    assert "Otwórz" in page and "Odpowiedz" in page


def test_contact_firm_field_next_to_last_name(live_app, tmp_path):
    """Wlasciciel 2.12.2026: pole Firma na karcie osoby w pierwszym wierszu obok nazwiska, bez osobnego wiersza
    i bez dwukrotnej nazwy. Prawdziwa przegladarka: uklad (komputer, 1000 px, telefon), zmiana firmy z podpowiedzi
    (fragment bez polskich znakow), zapis z firma i bez firmy, ekran po kazdym kliknieciu."""
    import json
    import subprocess
    from pathlib import Path

    import pytest

    from tests.test_list_width import _node_playwright

    if not _node_playwright():
        pytest.skip("brak node + playwright")
    base, c = live_app
    long = "POLIPOL MEBLE POLSKA SPÓŁKA Z OGRANICZONĄ ODPOWIEDZIALNOŚCIĄ SPÓŁKA KOMANDYTOWA"
    for name, nip in ((long, "5260250995"), ("Żółta Łódź Sp. z o.o.", "7740001454")):
        r = c.post("/kontrahenci/nowy", data={"name": name, "nip": nip, "is_company": "1", "street": "Długa 2",
                                             "postal_code": "00-002", "city": "Warszawa", "country": "PL"})
        assert r.status_code in (200, 303)
    page = c.get("/kontrahenci?q=polipol").text
    import re
    cid = int(re.findall(r'href="/kontrahenci/(\d+)"', page)[0])
    r = c.post("/kontakty/nowy", data={"first_name": "Honorata", "last_name": "Karnecka", "email": "h@polipol.pl",
                                     "contractor_id": str(cid)})
    assert r.status_code in (200, 303)
    pid = int(re.findall(r'href="/kontakty/(\d+)"', c.get("/kontakty").text)[0])
    root = Path(__file__).parent.parent
    res = subprocess.run(["node", str(root / "tests" / "js" / "contact_firm.js"), base, "test-haslo", str(pid),
                          "zolta lodz", str(tmp_path)], cwd=root / "tests" / "js", capture_output=True, text=True,
                         timeout=120)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    assert not out["errors"], out["errors"]
    d = out["desk"]
    assert d["firma"]["top"] == d["nazwisko"]["top"] == d["imie"]["top"], d          # jeden wiersz
    assert d["firma"]["left"] > d["nazwisko"]["right"], d                             # po prawej od nazwiska
    assert d["stanowisko"]["top"] > d["imie"]["top"] and d["telefon2"]["top"] == d["stanowisko"]["top"], d
    assert d["firma"]["w"] > 1.8 * d["nazwisko"]["w"], d                              # zajmuje wolne miejsce
    assert d["value"] == long and d["selectHidden"], d                                # wspolna wyszukiwarka
    assert d["label"] == "Firma · karta firmy" and d["link"].endswith(f"/kontrahenci/{cid}"), d  # nazwa tylko raz
    assert d["pageW"] <= d["viewW"], d
    assert out["sugg"] == ["Żółta Łódź Sp. z o.o."], out["sugg"]
    assert out["afterPick"]["value"] == "Żółta Łódź Sp. z o.o.", out["afterPick"]
    a = out["afterSave"]  # jak dotad: wraca na karte firmy osoby, teraz nowej, z komunikatem i osoba na liscie
    assert a["url"].startswith("/kontrahenci/") and a["url"] != f"/kontrahenci/{cid}", a["url"]
    assert "Zapisano: Honorata Karnecka." in a["text"] and "Żółta Łódź" in a["text"], a["text"][:300]
    assert out["reopened"]["value"] == "Żółta Łódź Sp. z o.o." and "karta firmy" in out["reopened"]["label"]
    assert out["afterClear"]["url"] == "/kontakty" and "Zapisano: Honorata Karnecka." in out["afterClear"]["text"]
    n = out["noFirm"]
    assert n["value"] == "" and n["label"] == "Firma" and n["firma"]["top"] == n["nazwisko"]["top"], n
    m = out["w1000"]  # dwie kolumny: Imie, Nazwisko / Firma na cala szerokosc
    assert m["imie"]["top"] == m["nazwisko"]["top"] < m["firma"]["top"] < m["stanowisko"]["top"], m
    t = out["w390"]  # telefon: jedna kolumna, bez przewijania w bok
    assert t["imie"]["top"] < t["nazwisko"]["top"] < t["firma"]["top"] < t["stanowisko"]["top"], t
    assert t["firma"]["w"] == t["nazwisko"]["w"] and t["pageW"] <= t["viewW"], t


def test_contractor_actions_under_tabs_on_left(client):
    """Wlasciciel 3.12.2026 ("trzeba przeniesc je"): +Faktura, +WZ, +Oferta, E-mail, SMS nie stoja w prawym
    gornym rogu przy nazwie, tylko w wierszu pod zakladkami, po lewej."""
    cid = _contractor(client)
    card = client.get(f"/kontrahenci/{cid}").text
    head = card[:card.index('id="ktabs"')]
    assert f'href="/faktury/nowa?kontrahent={cid}"' not in head and f'href="/wz/nowa?kontrahent={cid}"' not in head
    acts = card[card.index('id="kactions"'):]
    acts = acts[:acts.index("</div>")]
    order = [f'/faktury/nowa?kontrahent={cid}', f'/wz/nowa?kontrahent={cid}', f'/oferty/nowa?kontrahent={cid}', '>E-mail<', 'href="#sms"']
    pos = [acts.index(x) for x in order]
    assert pos == sorted(pos) and "spacer" not in acts
