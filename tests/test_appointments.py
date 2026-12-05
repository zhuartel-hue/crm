"""Modul Wizyty i grafik: wlaczanie modulu, grafik, wizyty, kolizje, faktura z wizyty, izolacja firm."""
import datetime as dt
from decimal import Decimal

import pytest


def _enable(on=True):
    from app.db import SessionLocal
    from app.models import Organisation
    with SessionLocal() as db:
        for o in db.query(Organisation).all():
            o.features = "wizyty" if on else ""
        db.commit()


def _setup(client):
    """Salon: dwie osoby (pn-pt 9-17), gabinet, usluga 60 min za 300 zl brutto, klientka."""
    from app.db import SessionLocal
    from app.models import Contractor, Product, Resource
    _enable()
    r = client.post("/ustawienia/grafik", data={
        "person_id": ["", ""][:1], "person_name": ["Anna Kosmetolog"], "person_color": ["#2563eb"],
        **{f"person_h_new0_{d}": ("9:00-17:00" if d < 5 else "") for d in range(7)},
        "room_id": [""], "room_name": ["Gabinet 1"], "room_color": [""]}, follow_redirects=False)
    assert r.status_code == 303, r.text
    client.post("/ustawienia/grafik", data={
        "person_id": [str(_res("Anna Kosmetolog")), ""], "person_name": ["Anna Kosmetolog", "Ewa Lekarz"],
        "person_color": ["#2563eb", "#db2777"], "person_active": [str(_res("Anna Kosmetolog"))],
        **{f"person_h_{_res('Anna Kosmetolog')}_{d}": ("9:00-17:00" if d < 5 else "") for d in range(7)},
        **{f"person_h_new1_{d}": ("10:00-18:00" if d < 5 else "") for d in range(7)},
        "room_id": [str(_res("Gabinet 1"))], "room_name": ["Gabinet 1"], "room_color": [""],
        "room_active": [str(_res("Gabinet 1"))]})
    with SessionLocal() as db:
        p = Product(company_id=1, name="Mezoterapia igłowa", unit="usł.", price_net=Decimal("243.90"), vat_rate="23",
                    is_service=True, duration_minutes=60)
        c = Contractor(company_id=1, name="Joanna Nowak", is_company=False, phone="600100200", city="Chojnice")
        db.add_all([p, c])
        db.commit()
        return p.id, c.id


def _res(name):
    from app.db import SessionLocal
    from app.models import Resource
    with SessionLocal() as db:
        return db.query(Resource).filter_by(name=name).one().id


def _monday():
    d = dt.date.today() + dt.timedelta(days=7)
    return d - dt.timedelta(days=d.weekday())


def _visit(client, pid, cid, day, time, staff, room="", extra=None):
    data = {"contractor_id": str(cid), "day": day.isoformat(), "time": time, "staff_id": str(staff),
            "room_id": str(room), "status": "planned", "item_product": [str(pid)], "item_name": [""],
            "item_price": [""], "item_minutes": [""], "item_qty": ["1"], "notes": "", **(extra or {})}
    return client.post("/wizyty/nowa", data=data, follow_redirects=False)


def test_module_off_for_internal_plan(client):
    """Margot i ARI (plan wewnetrzny) nie dostaja modulu sami: menu bez Wizyt, strony zablokowane."""
    page = client.get("/").text
    assert 'href="/wizyty"' not in page
    assert client.get("/wizyty").status_code in (403, 404)
    assert client.get("/ustawienia/grafik").status_code in (403, 404)
    from app import features
    assert features.plan_has("wewnetrzny", "wizyty") is False
    assert features.plan_has("wewnetrzny", "magazyn") is True  # reszta modulow bez zmian
    _enable()
    assert 'href="/wizyty"' in client.get("/").text
    assert client.get("/wizyty").status_code == 200


def test_schedule_and_visit_flow(client):
    pid, cid = _setup(client)
    anna, ewa, room = _res("Anna Kosmetolog"), _res("Ewa Lekarz"), _res("Gabinet 1")
    page = client.get("/ustawienia/grafik").text
    assert "Anna Kosmetolog" in page and "Ewa Lekarz" in page and "Gabinet 1" in page and "10:00-18:00" in page
    mon = _monday()
    r = _visit(client, pid, cid, mon, "10:00", anna, room)
    assert r.status_code == 303, r.text
    from app.db import SessionLocal
    from app.models import Appointment
    with SessionLocal() as db:
        a = db.query(Appointment).one()
        assert a.end_at - a.start_at == dt.timedelta(minutes=60)  # czas z uslugi
        assert a.items[0].price_gross == Decimal("300.00") and a.items[0].name == "Mezoterapia igłowa"
        aid = a.id
    day = client.get(f"/wizyty?dzien={mon.isoformat()}").text
    assert "Joanna Nowak" in day and "Anna Kosmetolog" in day and "Ewa Lekarz" in day and "10:00" in day
    assert "300,00" in day or "300.00" in day
    # kolizja: ta sama osoba nakladajaco
    r = _visit(client, pid, cid, mon, "10:30", anna)
    assert r.status_code == 200 and "Termin zajęty" in r.text and "Anna Kosmetolog" in r.text
    # kolizja: ten sam gabinet u innej osoby
    r = _visit(client, pid, cid, mon, "10:15", ewa, room)
    assert r.status_code == 200 and "Termin zajęty" in r.text
    # inna osoba bez gabinetu: wolno; zaraz po koncu wizyty Anny tez wolno
    assert _visit(client, pid, cid, mon, "10:15", ewa).status_code == 303
    assert _visit(client, pid, cid, mon, "11:00", anna, room).status_code == 303
    with SessionLocal() as db:
        assert db.query(Appointment).count() == 3
    # edycja istniejacej wizyty na zajety termin: komunikat, wpisana godzina zostaje w formularzu, baza bez zmian
    with SessionLocal() as db:
        later = db.query(Appointment).filter(Appointment.start_at == dt.datetime.combine(mon, dt.time(11))).one()
        lid = later.id
    r = client.post(f"/wizyty/{lid}", data={"contractor_id": str(cid), "day": mon.isoformat(), "time": "10:20",
                                            "staff_id": str(anna), "room_id": str(room), "status": "planned",
                                            "item_product": [str(pid)], "item_name": [""], "item_price": ["250"],
                                            "item_minutes": [""], "item_qty": ["1"], "notes": "zmiana"})
    assert r.status_code == 200 and "Termin zajęty" in r.text and 'value="10:20"' in r.text and "250,00" in r.text
    with SessionLocal() as db:
        x = db.get(Appointment, lid)
        assert x.start_at.time() == dt.time(11) and x.notes == "" and x.items[0].price_gross == Decimal("300.00")
    # odwolana nie blokuje terminu
    client.post(f"/wizyty/{aid}/status", data={"status": "cancelled"})
    assert _visit(client, pid, cid, mon, "10:00", anna, room, {"duration": "30"}).status_code == 303
    # przywrocenie odwolanej, gdy termin juz zajety: blokada z komunikatem
    r = client.post(f"/wizyty/{aid}/status", data={"status": "planned"}, follow_redirects=True)
    assert "Termin zajęty" in r.text
    with SessionLocal() as db:
        assert db.get(Appointment, aid).status == "cancelled"
    # poza godzinami pracy: zapis z ostrzezeniem (bez blokady)
    r = _visit(client, pid, cid, mon + dt.timedelta(days=5), "12:00", anna)  # sobota
    assert r.status_code == 303
    assert "nie pracuje" in client.get(r.headers["location"]).text
    # karta klientki pokazuje wizyty
    card = client.get(f"/kontrahenci/{cid}").text
    assert 'id="wizyty"' in card and "Mezoterapia igłowa" in card


def test_invoice_from_visit(client):
    pid, cid = _setup(client)
    anna = _res("Anna Kosmetolog")
    mon = _monday()
    r = _visit(client, pid, cid, mon, "09:00", anna, extra={
        "item_product": [str(pid), ""], "item_name": ["", "Krem SPF 50"], "item_price": ["", "89,90"],
        "item_minutes": ["", ""], "item_qty": ["1", "2"]})
    assert r.status_code == 303, r.text
    from app.db import SessionLocal
    from app.models import Appointment, Invoice
    with SessionLocal() as db:
        aid = db.query(Appointment).one().id
    r = client.post(f"/wizyty/{aid}/faktura", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("/edytuj"), r.text
    with SessionLocal() as db:
        a = db.get(Appointment, aid)
        inv = db.get(Invoice, a.invoice_id)
        assert inv.status == "draft" and inv.contractor_id == cid and inv.payment_method == "card"
        assert inv.sale_date == mon and inv.prices_gross
        assert [(i.name, i.quantity, i.unit_price) for i in inv.items] == [
            ("Mezoterapia igłowa", Decimal("1"), Decimal("300.00")), ("Krem SPF 50", Decimal("2"), Decimal("89.90"))]
        assert inv.total_gross == Decimal("479.80")
        assert a.status == "done"
        iid = inv.id
    # druga proba nie tworzy drugiej faktury
    r = client.post(f"/wizyty/{aid}/faktura", follow_redirects=False)
    assert r.headers["location"] == f"/faktury/{iid}"
    with SessionLocal() as db:
        assert db.query(Invoice).count() == 1
    # pasek nawigacji faktury ma te same zakladki co karta klienta, z Wizytami tylko przy wlaczonym module
    nav = client.get(f"/faktury/{iid}").text.split('id="docnav"')[1].split("</nav>")[0]
    assert f'/kontrahenci/{cid}#wizyty"' in nav
    _enable(False)
    nav = client.get(f"/faktury/{iid}").text.split('id="docnav"')[1].split("</nav>")[0]
    assert "#wizyty" not in nav and f'/kontrahenci/{cid}#zadania"' in nav


def test_validation_messages(client):
    pid, cid = _setup(client)
    anna = _res("Anna Kosmetolog")
    r = client.post("/wizyty/nowa", data={"day": "", "time": "", "contractor_id": str(cid)})
    assert r.status_code == 200 and "Podaj dzień i godzinę" in r.text
    r = client.post("/wizyty/nowa", data={"day": _monday().isoformat(), "time": "10:00"})
    assert "Wybierz klienta albo usługę" in r.text
    r = client.post("/ustawienia/grafik", data={"person_id": [str(anna)], "person_name": ["Anna Kosmetolog"],
                                                "person_color": ["#2563eb"], "person_active": [str(anna)],
                                                f"person_h_{anna}_0": "17:00-9:00"})
    assert "Koniec pracy musi być po początku" in r.text
    # faktura bez klienta: komunikat, nic nie powstaje
    r = _visit(client, pid, "", _monday(), "12:00", anna)
    assert r.status_code == 303
    from app.db import SessionLocal
    from app.models import Appointment, Invoice
    with SessionLocal() as db:
        aid = db.query(Appointment).one().id
    r = client.post(f"/wizyty/{aid}/faktura", follow_redirects=True)
    assert "Wybierz klienta wizyty" in r.text
    with SessionLocal() as db:
        assert db.query(Invoice).count() == 0


def test_other_company_isolation(client):
    """Wizyta, osoba i gabinet innej firmy: niewidoczne, nie do zmiany, nie do uzycia w swojej wizycie."""
    pid, cid = _setup(client)
    from app.db import SessionLocal
    from app.models import Appointment, Company, Organisation, Resource
    with SessionLocal() as db:
        org = Organisation(name="Obca", plan="wewnetrzny", status="active", features="wizyty")
        db.add(org)
        db.flush()
        co = Company(name="Obcy Salon", short_name="Obcy", nip="1111111111", organisation_id=org.id)
        db.add(co)
        db.flush()
        r = Resource(company_id=co.id, kind="person", name="TAJNA Osoba", color="#000000", hours="")
        db.add(r)
        db.flush()
        start = dt.datetime.combine(_monday(), dt.time(10))
        a = Appointment(company_id=co.id, staff_id=r.id, start_at=start, end_at=start + dt.timedelta(hours=1),
                        status="planned", notes="TAJNE", created_by="x")
        db.add(a)
        db.commit()
        rid, aid = r.id, a.id
    assert client.get(f"/wizyty/{aid}").status_code == 404
    assert client.post(f"/wizyty/{aid}/status", data={"status": "cancelled"}).status_code == 404
    assert client.post(f"/wizyty/{aid}/usun").status_code == 404
    assert client.post(f"/wizyty/{aid}/faktura").status_code == 404
    assert "TAJN" not in client.get(f"/wizyty?dzien={_monday().isoformat()}").text
    assert "TAJN" not in client.get("/ustawienia/grafik").text
    # obca osoba podana w formularzu jest pomijana
    r = _visit(client, pid, cid, _monday(), "10:00", rid)
    assert r.status_code == 303
    with SessionLocal() as db:
        mine = db.query(Appointment).filter(Appointment.company_id == 1).one()
        assert mine.staff_id is None
        theirs = db.get(Appointment, aid)
        assert theirs.status == "planned" and theirs.notes == "TAJNE"


# ---------------------------------------------------------------- poprawki wlasciciela 4.12.2026

def test_week_view_and_switch(client):
    """Widok tygodnia: dni w kolumnach, wizyty roznych osob w tym samym czasie obok siebie, filtr osoby."""
    pid, cid = _setup(client)
    anna, ewa = _res("Anna Kosmetolog"), _res("Ewa Lekarz")
    mon = _monday()
    assert _visit(client, pid, cid, mon, "10:00", anna).status_code == 303
    assert _visit(client, pid, cid, mon, "10:00", ewa).status_code == 303
    assert _visit(client, pid, cid, mon + dt.timedelta(days=2), "12:00", anna).status_code == 303
    page = client.get(f"/wizyty/tydzien?dzien={(mon + dt.timedelta(days=3)).isoformat()}").text
    assert f"Tydzień {mon:%d.%m}" in page and page.count('class="appt-box') == 3
    assert "left:calc(0.0% + 2px);width:calc(50.0% - 4px)" in page and "left:calc(50.0% + 2px)" in page
    assert f'href="/wizyty?dzien={mon.isoformat()}"' in page  # naglowek dnia otwiera dzien
    only = client.get(f"/wizyty/tydzien?dzien={mon.isoformat()}&osoba={ewa}").text
    assert only.count('class="appt-box') == 1 and f"&amp;osoba={ewa}" in only
    # przelacznik Dzien / Tydzien i Wolne terminy w widoku dnia (widok dnia bez zmian poza paskiem)
    day = client.get(f"/wizyty?dzien={mon.isoformat()}").text
    assert 'href="/wizyty/tydzien?dzien=' in day and 'href="/wizyty/wolne"' in day
    assert day.count('class="appt-box') == 2


def test_free_slots(client):
    """Wolne terminy: tylko w godzinach pracy, bez kolizji z wizytami osoby i gabinetu, godzina tuz po wizycie."""
    pid, cid = _setup(client)
    from app import appointments as appt
    from app.db import SessionLocal
    from app.models import Resource
    anna, ewa, room = _res("Anna Kosmetolog"), _res("Ewa Lekarz"), _res("Gabinet 1")
    mon = _monday()
    assert _visit(client, pid, cid, mon, "10:00", anna).status_code == 303  # 10:00-11:00
    assert _visit(client, pid, cid, mon, "13:15", ewa, room).status_code == 303  # gabinet zajety 13:15-14:15
    early = dt.datetime.combine(mon, dt.time(0))
    with SessionLocal() as db:
        a = db.get(Resource, anna)
        days = appt.free_slots(db, 1, [a], None, 60, mon, days=1, now=early)
        t = [x.strftime("%H:%M") for x in days[0]["rows"][0]["times"]]
        assert t[0] == "09:00" and "09:30" not in t and "10:00" not in t and "10:30" not in t
        assert "11:00" in t and t[-1] == "16:00" and "16:30" not in t
        with_room = appt.free_slots(db, 1, [a], db.get(Resource, room), 60, mon, days=1, now=early)
        tr = [x.strftime("%H:%M") for x in with_room[0]["rows"][0]["times"]]
        assert "12:30" not in tr and "13:00" not in tr and "14:00" not in tr and "14:15" in tr and "12:00" in tr
        sat = appt.free_slots(db, 1, [a], None, 60, mon + dt.timedelta(days=5), days=1, now=early)
        assert sat[0]["rows"] == []  # sobota wolna wg grafiku
        late = appt.free_slots(db, 1, [a], None, 60, mon, days=1, now=dt.datetime.combine(mon, dt.time(15, 10)))
        assert [x.strftime("%H:%M") for x in late[0]["rows"][0]["times"]] == ["15:30", "16:00"]
    page = client.get(f"/wizyty/wolne?od={mon.isoformat()}&osoba={anna}&usluga={pid}&gabinet={room}").text
    assert "Wizyta 60 min" in page and 'id="docnav"' in page
    link = f"/wizyty/nowa?dzien={mon.isoformat()}&godz=11:00&osoba={anna}&amp;gabinet={room}&amp;usluga={pid}"
    assert link in page
    assert f"osoba={anna}&amp;gabinet={room}&amp;usluga={pid}&amp;od=" in page  # nastepne 7 dni z tymi samymi filtrami
    # klikniecie godziny: formularz z osoba, gabinetem, usluga, cena i czasem
    form = client.get(link.replace("&amp;", "&")).text
    assert f'value="{room}" selected' in form and f'value="{anna}" selected' in form
    assert f'value="{pid}" data-price="300,00" data-min="60" data-search="" selected' in form
    assert 'value="300,00"' in form and 'placeholder="60"' in form


def test_client_panel_counts_and_note(client):
    """Przy klientce: odbyte, odwolane, nieobecnosci; notatka zapisuje sie na karcie klientki."""
    pid, cid = _setup(client)
    from app.db import SessionLocal
    from app.models import Appointment, ContractorNote
    anna = _res("Anna Kosmetolog")
    mon = _monday()
    for i, st in enumerate(["done", "done", "cancelled", "no_show", "planned"]):
        r = _visit(client, pid, cid, mon + dt.timedelta(days=i % 5), f"{9 + i}:00", anna, extra={"status": st})
        assert r.status_code == 303
    panel = client.get(f"/wizyty/klient/{cid}").text
    assert "<b>2</b> odbyte" in panel and "<b>1</b> odwołane" in panel and "<b>1</b> nieobecność" in panel
    assert "<b>1</b> zaplanowane" in panel and "600100200" in panel
    form = client.get(f"/wizyty/nowa?kontrahent={cid}").text
    assert "<b>2</b> odbyte" in form and 'id="appt-addnote"' in form
    with SessionLocal() as db:
        aid = db.query(Appointment).filter_by(status="planned").one().id
    # w istniejacej wizycie ona sama sie nie liczy
    assert "zaplanowane" not in client.get(f"/wizyty/{aid}").text.split('id="appt-client-panel"')[1].split("appt-addnote")[0]
    r = client.post(f"/wizyty/klient/{cid}/notatka", data={"text": "Często odwołuje, potwierdzać dzień wcześniej"},
                    headers={"X-Appt-Panel": "1"})
    assert r.status_code == 200 and "Często odwołuje" in r.text and 'id="appt-client-panel"' in r.text
    with SessionLocal() as db:
        assert db.query(ContractorNote).filter_by(contractor_id=cid).one().text.startswith("Często")
    assert "Często odwołuje" in client.get(f"/kontrahenci/{cid}").text  # na karcie, zakladka Notatki
    # bez JavaScriptu: powrot do wizyty
    r = client.post(f"/wizyty/klient/{cid}/notatka?pomin={aid}", data={"text": "druga"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/wizyty/{aid}"


def test_client_panel_other_company(client):
    _setup(client)
    from app.db import SessionLocal
    from app.models import Company, Contractor, ContractorNote, Organisation
    with SessionLocal() as db:
        org = Organisation(name="Obca2", plan="wewnetrzny", status="active", features="wizyty")
        db.add(org)
        db.flush()
        co = Company(name="Obcy Salon 2", short_name="Obcy2", nip="2222222222", organisation_id=org.id)
        db.add(co)
        db.flush()
        c = Contractor(company_id=co.id, name="TAJNA Klientka", is_company=False, phone="777")
        db.add(c)
        db.commit()
        oid = c.id
    assert client.get(f"/wizyty/klient/{oid}").status_code == 404
    assert client.post(f"/wizyty/klient/{oid}/notatka", data={"text": "x"}).status_code == 404
    with SessionLocal() as db:
        assert db.query(ContractorNote).filter_by(contractor_id=oid).count() == 0


def test_second_phone_and_search(client):
    """Drugi telefon na karcie; wyszukiwanie klientki po obu numerach (tez ze spacjami)."""
    pid, cid = _setup(client)
    from app.db import SessionLocal
    from app.models import Contractor
    r = client.post(f"/kontrahenci/{cid}/pole", data={"pole": "phone", "phone": "600100200", "phone2": "+48 512 345 678"},
                    follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        c = db.get(Contractor, cid)
        assert (c.phone, c.phone2) == ("600100200", "+48 512 345 678")
    card = client.get(f"/kontrahenci/{cid}").text
    assert 'href="tel:+48 512 345 678"' in card and 'name="phone2"' in card
    # lista kontrahentow i wyszukiwarka globalna: po drugim numerze, bez spacji
    assert "Joanna Nowak" in client.get("/kontrahenci?q=512345678").text
    from app import services
    with SessionLocal() as db:
        assert [x["name"] for x in services.search_contractors(db, 1, "512 345")] == ["Joanna Nowak"]
    # pole Klient w wizycie: oba numery w podpowiedziach, bez „—”
    form = client.get("/wizyty/nowa").text
    assert 'data-search=" Chojnice 600100200 +48 512 345 678"' in form
    assert '<option value=""></option>' in form.split('id="appt-client"')[1][:300]
    # zapis pelnego formularza bez pola phone2 (np. stary formularz) nie kasuje drugiego numeru
    client.post(f"/kontrahenci/{cid}/pole", data={"pole": "email", "email": "j@example.com"})
    with SessionLocal() as db:
        assert db.get(Contractor, cid).phone2 == "+48 512 345 678"


def test_back_button_on_visit_screens(client):
    """„← Wróć” (wspolny pasek) na kazdym ekranie modulu, ktory nie jest lista."""
    pid, cid = _setup(client)
    assert _visit(client, pid, cid, _monday(), "10:00", _res("Anna Kosmetolog")).status_code == 303
    from app.db import SessionLocal
    from app.models import Appointment
    with SessionLocal() as db:
        aid = db.query(Appointment).one().id
    for url in ("/wizyty/nowa", f"/wizyty/{aid}", "/ustawienia/grafik", "/wizyty/wolne"):
        page = client.get(url).text
        assert 'id="docnav"' in page and "← Wróć" in page, url
    assert "data-dn-form" in client.get("/wizyty/nowa").text and "data-dn-form" in client.get("/ustawienia/grafik").text


def test_empty_filters_do_not_break(client):
    """Formularz GET z pustym wyborem („Każda osoba”, „Dowolny”) dawal blad 422 (znalezione w przegladarce 4.12)."""
    pid, cid = _setup(client)
    for url in (f"/wizyty/wolne?osoba=&gabinet=&usluga={pid}&czas=&od=", "/wizyty/wolne?osoba=&gabinet=&usluga=&czas=x",
                "/wizyty/tydzien?dzien=&osoba=", "/wizyty/nowa?dzien=&godz=&osoba=&kontrahent=&gabinet=&usluga="):
        assert client.get(url).status_code == 200, url


def test_free_slots_use_polish_time(client):
    """Blad z 4.12.2026: serwer w UTC, Wolne terminy proponowaly godziny, ktore w Polsce juz minely."""
    from zoneinfo import ZoneInfo
    from app import appointments as appt
    from app.db import SessionLocal
    from app.models import Resource
    pl = dt.datetime.now(ZoneInfo("Europe/Warsaw")).replace(tzinfo=None)
    assert abs((appt.now_local() - pl).total_seconds()) < 5 and appt.today_local() == pl.date()
    _enable()
    with SessionLocal() as db:
        r = Resource(company_id=1, kind="person", name="Całodobowa", color="#000000",
                     hours='{"0":"00:00-23:55","1":"00:00-23:55","2":"00:00-23:55","3":"00:00-23:55",'
                           '"4":"00:00-23:55","5":"00:00-23:55","6":"00:00-23:55"}')
        db.add(r)
        db.commit()
        days = appt.free_slots(db, 1, [r], None, 5, appt.today_local(), days=1)
        times = days[0]["rows"][0]["times"] if days[0]["rows"] else []
        now = appt.now_local()
        assert all(dt.datetime.combine(days[0]["day"], t) >= now - dt.timedelta(minutes=1) for t in times)
    assert f"dzien={appt.today_local().isoformat()}" in client.get("/wizyty/wolne").text or not times


def test_note_author_shown_without_prefix(client):
    pid, cid = _setup(client)
    r = client.post(f"/wizyty/klient/{cid}/notatka", data={"text": "Uwaga"}, headers={"X-Appt-Panel": "1"})
    assert "· admin</span>" in r.text and "www (" not in r.text.split('class="appt-notes"')[1].split("</div>")[0]


# ---------------------------------------------------------------- poprawki wlasciciela 5.12.2026 (Recepcja)

def _visit_id(day, time):
    from app.db import SessionLocal
    from app.models import Appointment
    with SessionLocal() as db:
        start = dt.datetime.combine(day, dt.time.fromisoformat(time))
        return db.query(Appointment).filter_by(company_id=1, start_at=start).one().id


def test_menu_and_titles_say_recepcja(client):
    _setup(client)
    page = client.get("/").text
    assert '<span>Recepcja</span>' in page and '<span>Wizyty</span>' not in page
    assert "<title>Recepcja" in client.get("/wizyty").text
    assert "<title>Recepcja – tydzień" in client.get("/wizyty/tydzien").text


def test_client_list_shows_persons_first_firms_on_demand(client):
    """Wlasciciel 5.12: do gabinetu przychodza osoby; firmy tylko po zaznaczeniu „pokaż też firmy”."""
    pid, cid = _setup(client)
    from app.db import SessionLocal
    from app.models import Contractor
    with SessionLocal() as db:
        f = Contractor(company_id=1, name="Pralnia Firma Sp. z o.o.", is_company=True, nip="5555555555")
        # Panel testowy 5.12: klientka dodana w Kontrahentach bez odznaczenia „firma” (bez NIP) to nadal osoba
        db.add_all([f, Contractor(company_id=1, name="Klientka Testowa", is_company=True, nip="")])
        db.commit()
        fid = f.id
    page = client.get("/wizyty/nowa").text
    sel = page.split('id="appt-client"')[1].split("</select>")[0]
    assert "Joanna Nowak" in sel and "Klientka Testowa" in sel and "Pralnia Firma" not in sel
    tpl = page.split('id="appt-firms"')[1].split("</template>")[0]
    assert "Pralnia Firma" in tpl and "Klientka Testowa" not in tpl and "pokaż też firmy" in page and "data-rank" in page
    # wizyta zapisana z firma nadal pokazuje te firme jako wybrana
    r = _visit(client, pid, fid, _monday(), "11:00", _res("Anna Kosmetolog"))
    assert r.status_code == 303
    page = client.get(f"/wizyty/{_visit_id(_monday(), '11:00')}").text
    sel = page.split('id="appt-client"')[1].split("</select>")[0]
    assert "Pralnia Firma" in sel and "selected" in sel


def test_quick_add_client_and_duplicate_phone(client):
    _setup(client)
    r = client.post("/wizyty/klient-nowy", data={"name": "  Maria   Wiśniewska ", "phone": "501 200 300"})
    d = r.json()
    assert r.status_code == 200 and d["name"] == "Maria Wiśniewska" and d["existing"] is False
    from app.db import SessionLocal
    from app.models import Contractor
    with SessionLocal() as db:
        c = db.get(Contractor, d["id"])
        assert c.company_id == 1 and c.is_company is False and c.phone == "501 200 300"
    # ten sam numer z +48: zwraca istniejaca osobe, bez duplikatu
    d2 = client.post("/wizyty/klient-nowy", data={"name": "Inna", "phone": "+48501200300"}).json()
    assert d2["id"] == d["id"] and d2["existing"] is True
    assert client.post("/wizyty/klient-nowy", data={"name": "", "phone": ""}).status_code == 400
    assert client.post("/wizyty/klient-nowy", data={"name": "X", "phone": "12"}).status_code == 400
    with SessionLocal() as db:
        assert db.query(Contractor).filter_by(name="Inna").count() == 0


def test_quick_add_does_not_match_other_company_phone(client):
    """Telefon osoby z innej firmy nie zwraca jej danych (izolacja)."""
    _setup(client)
    from app.db import SessionLocal
    from app.models import Company, Contractor, Organisation
    with SessionLocal() as db:
        org = Organisation(name="Obca2", plan="wewnetrzny", status="active", features="wizyty")
        db.add(org)
        db.flush()
        co = Company(name="Obcy2", short_name="Obcy2", nip="2222222222", organisation_id=org.id)
        db.add(co)
        db.flush()
        db.add(Contractor(company_id=co.id, name="TAJNA Klientka", is_company=False, phone="777888999"))
        db.commit()
    d = client.post("/wizyty/klient-nowy", data={"name": "Moja Klientka", "phone": "777 888 999"}).json()
    assert d["name"] == "Moja Klientka" and d["existing"] is False


def test_move_visit_time_person_collision_and_undo(client):
    pid, cid = _setup(client)
    anna, ewa = _res("Anna Kosmetolog"), _res("Ewa Lekarz")
    mon = _monday()
    _visit(client, pid, cid, mon, "10:00", anna)
    _visit(client, pid, cid, mon, "13:00", ewa)
    aid = _visit_id(mon, "10:00")
    page = client.get(f"/wizyty?dzien={mon.isoformat()}").text
    assert f'data-move="{aid}"' in page and "apptmove.js" in page and f'data-staff="{ewa}"' in page
    # do Ewy na 12:30: zderzenie z jej wizyta 13:00-14:00
    r = client.post(f"/wizyty/{aid}/przesun", data={"day": mon.isoformat(), "time": "12:30", "staff": str(ewa)})
    assert r.status_code == 409 and "Termin zajęty" in r.json()["error"]
    from app.db import SessionLocal
    from app.models import Appointment
    with SessionLocal() as db:
        a = db.get(Appointment, aid)
        assert a.staff_id == anna and a.start_at.hour == 10  # nic sie nie zmienilo
    # do Ewy na 11:15: OK, czas trwania zostaje
    d = client.post(f"/wizyty/{aid}/przesun", data={"day": mon.isoformat(), "time": "11:15", "staff": str(ewa)}).json()
    assert d["ok"] and "Ewa Lekarz" in d["message"] and d["undo"] == {"day": mon.isoformat(), "time": "10:00",
                                                                        "staff": str(anna)}
    with SessionLocal() as db:
        a = db.get(Appointment, aid)
        assert a.staff_id == ewa and a.start_at == dt.datetime.combine(mon, dt.time(11, 15))
        assert a.end_at - a.start_at == dt.timedelta(minutes=60)
    # tydzien: inny dzien, osoba bez zmian (brak pola staff)
    d = client.post(f"/wizyty/{aid}/przesun", data={"day": (mon + dt.timedelta(days=1)).isoformat(),
                                                    "time": "09:00"}).json()
    assert d["ok"]
    with SessionLocal() as db:
        assert db.get(Appointment, aid).staff_id == ewa
    # Cofnij = poprzednie wartosci
    client.post(f"/wizyty/{aid}/przesun", data=d["undo"])
    client.post(f"/wizyty/{aid}/przesun", data={"day": mon.isoformat(), "time": "10:00", "staff": str(anna)})
    with SessionLocal() as db:
        a = db.get(Appointment, aid)
        assert a.staff_id == anna and a.start_at == dt.datetime.combine(mon, dt.time(10))
    # poza godzinami: zapis z ostrzezeniem
    d = client.post(f"/wizyty/{aid}/przesun", data={"day": mon.isoformat(), "time": "07:00", "staff": str(anna)}).json()
    assert d["ok"] and "poza godziny" in d["warn"]
    # bledne dane i odbyta wizyta
    assert client.post(f"/wizyty/{aid}/przesun", data={"day": "x", "time": "10:00"}).status_code == 400
    client.post(f"/wizyty/{aid}/status", data={"status": "done"})
    assert client.post(f"/wizyty/{aid}/przesun", data={"day": mon.isoformat(), "time": "10:00"}).status_code == 409
    assert f'data-move="{aid}"' not in client.get(f"/wizyty?dzien={mon.isoformat()}").text


def test_move_other_company_visit_404(client):
    _setup(client)
    from app.db import SessionLocal
    from app.models import Appointment, Company, Organisation
    with SessionLocal() as db:
        org = Organisation(name="Obca3", plan="wewnetrzny", status="active", features="wizyty")
        db.add(org)
        db.flush()
        co = Company(name="Obcy3", short_name="Obcy3", nip="3333333333", organisation_id=org.id)
        db.add(co)
        db.flush()
        start = dt.datetime.combine(_monday(), dt.time(10))
        a = Appointment(company_id=co.id, start_at=start, end_at=start + dt.timedelta(hours=1), status="planned",
                        notes="", created_by="x")
        db.add(a)
        db.commit()
        aid = a.id
    r = client.post(f"/wizyty/{aid}/przesun", data={"day": _monday().isoformat(), "time": "12:00"})
    assert r.status_code == 404
    with SessionLocal() as db:
        assert db.get(Appointment, aid).start_at.hour == 10


def test_breaks_in_schedule(client):
    """Przerwa w grafiku: 9:00-13:00, 14:00-17:00. Widoczna w kalendarzu, nie ma jej w wolnych terminach."""
    pid, cid = _setup(client)
    anna = _res("Anna Kosmetolog")
    data = {"person_id": [str(anna)], "person_name": ["Anna Kosmetolog"], "person_color": ["#2563eb"],
            "person_active": [str(anna)], "room_id": [str(_res("Gabinet 1"))], "room_name": ["Gabinet 1"],
            "room_color": [""], "room_active": [str(_res("Gabinet 1"))],
            **{f"person_h_{anna}_{d}": ("9:00-13:00, 14:00-17:00" if d < 5 else "") for d in range(7)}}
    assert client.post("/ustawienia/grafik", data=data, follow_redirects=False).status_code == 303
    assert "9:00-13:00, 14:00-17:00" in client.get("/ustawienia/grafik").text
    mon = _monday()
    page = client.get(f"/wizyty?dzien={mon.isoformat()}").text
    assert "przerwa 13:00–14:00" in page and 'class="appt-band"' in page
    from app import appointments as appt
    from app.db import SessionLocal
    from app.models import Resource
    with SessionLocal() as db:
        free = appt.free_slots(db, 1, [db.get(Resource, anna)], None, 60, mon, days=1,
                               now=dt.datetime.combine(mon, dt.time(0)))
        times = [t.strftime("%H:%M") for t in free[0]["rows"][0]["times"]]
    assert "12:00" in times and "12:30" not in times and "13:00" not in times and "14:00" in times
    # wizyta w przerwie: zapis z ostrzezeniem
    _visit(client, pid, cid, mon, "13:00", anna)
    assert "w przerwie" in client.get(f"/wizyty/{_visit_id(mon, '13:00')}").text
    # nachodzace zakresy: blad
    data[f"person_h_{anna}_0"] = "9:00-13:00, 12:00-17:00"
    assert "nachodzą" in client.post("/ustawienia/grafik", data=data).text


def test_absence_hides_person_and_warns(client):
    pid, cid = _setup(client)
    anna = _res("Anna Kosmetolog")
    mon = _monday()
    _visit(client, pid, cid, mon + dt.timedelta(days=1), "10:00", anna)
    r = client.post("/ustawienia/grafik/urlop", data={"resource_id": str(anna), "date_from": mon.isoformat(),
                                                       "date_to": (mon + dt.timedelta(days=2)).isoformat(),
                                                       "kind": "urlop", "note": "morze"})
    page = r.text  # po zapisie wracamy do Grafiku z komunikatem
    assert "Urlopy i nieobecności" in page and "morze" in page and "w tym czasie ma 1 wizytę" in page
    day = client.get(f"/wizyty?dzien={mon.isoformat()}").text
    assert "urlop do" in day
    assert "Anna Kosmetolog: urlop" in client.get(f"/wizyty/tydzien?dzien={mon.isoformat()}").text
    from app import appointments as appt
    from app.db import SessionLocal
    from app.models import Resource, ResourceAbsence
    with SessionLocal() as db:
        free = appt.free_slots(db, 1, [db.get(Resource, anna)], None, 30, mon, days=4,
                               now=dt.datetime.combine(mon, dt.time(0)))
        assert [len(d["rows"]) for d in free] == [0, 0, 0, 1]
        xid = db.query(ResourceAbsence).one().id
    assert "ma wtedy urlop" in client.get(f"/wizyty/{_visit_id(mon + dt.timedelta(days=1), '10:00')}").text
    # bledy formularza
    assert "Koniec nie może" in client.post("/ustawienia/grafik/urlop", data={
        "resource_id": str(anna), "date_from": mon.isoformat(), "date_to": (mon - dt.timedelta(days=1)).isoformat()}).text
    assert "Wybierz osobę" in client.post("/ustawienia/grafik/urlop", data={"resource_id": "", "date_from": mon.isoformat()}).text
    assert "Usunięto urlop" in client.post(f"/ustawienia/grafik/urlop/{xid}/usun").text
    with SessionLocal() as db:
        assert db.query(ResourceAbsence).count() == 0


def test_absence_other_company_isolation(client):
    _setup(client)
    from app.db import SessionLocal
    from app.models import Company, Organisation, Resource, ResourceAbsence
    with SessionLocal() as db:
        org = Organisation(name="Obca4", plan="wewnetrzny", status="active", features="wizyty")
        db.add(org)
        db.flush()
        co = Company(name="Obcy4", short_name="Obcy4", nip="4444444444", organisation_id=org.id)
        db.add(co)
        db.flush()
        r = Resource(company_id=co.id, kind="person", name="TAJNA Osoba", color="#000000", hours="")
        db.add(r)
        db.flush()
        x = ResourceAbsence(company_id=co.id, resource_id=r.id, date_from=_monday(), date_to=_monday(), kind="urlop",
                            note="TAJNE")
        db.add(x)
        db.commit()
        rid, xid = r.id, x.id
    assert "TAJN" not in client.get("/ustawienia/grafik").text
    assert client.post(f"/ustawienia/grafik/urlop/{xid}/usun").status_code == 404
    assert "Wybierz osobę" in client.post("/ustawienia/grafik/urlop", data={
        "resource_id": str(rid), "date_from": _monday().isoformat()}).text
    with SessionLocal() as db:
        assert db.query(ResourceAbsence).count() == 1


def test_reception_role_sees_only_reception(client):
    """Wlasciciel 5.12: konto Recepcja widzi tylko modul Recepcja; admin wszystko."""
    pid, cid = _setup(client)
    import sqlalchemy as sa
    from app import password as pw
    from app.db import SessionLocal
    from app.models import Organisation, User
    page = client.get("/ustawienia/uzytkownicy").text
    assert ">Recepcja</option>" in page
    r = client.post("/ustawienia/uzytkownicy", data={"email": "recepcja@salon.pl", "name": "Recepcja",
                                                     "role": "recepcja", "password": "haslo-recepcji-1"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    with SessionLocal() as db:
        u = db.scalar(sa.select(User).where(User.login == "recepcja@salon.pl"))
        u.must_change_password = False
        db.commit()
    _visit(client, pid, cid, _monday(), "10:00", _res("Anna Kosmetolog"))
    aid = _visit_id(_monday(), "10:00")
    client.get("/logout")
    client.post("/login", data={"login": "recepcja@salon.pl", "password": "haslo-recepcji-1"})
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/wizyty"
    page = client.get("/wizyty").text
    assert 'href="/faktury"' not in page and 'href="/kontrahenci"' not in page and 'href="/bank"' not in page
    for path in ("/faktury", "/kontrahenci", "/bank", "/ustawienia", "/koszty", "/produkty"):
        assert client.get(path).status_code == 403, path
    assert client.get("/wizyty/tydzien").status_code == 200
    assert client.get("/wizyty/wolne").status_code == 200
    assert client.get("/ustawienia/grafik").status_code == 200
    form = client.get(f"/wizyty/{aid}").text
    assert "Wystaw fakturę" not in form
    r = client.post(f"/wizyty/{aid}/faktura", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/wizyty/{aid}"
    assert client.post(f"/wizyty/{aid}/przesun", data={"day": _monday().isoformat(), "time": "11:00"}).json()["ok"]
    assert client.post("/wizyty/klient-nowy", data={"name": "Nowa Osoba", "phone": "600700800"}).status_code == 200
    # bez modulu rola nie jest do wyboru
    client.get("/logout")
    client.post("/login", data={"login": "admin", "password": "demo-haslo"})


def test_reception_role_hidden_without_module(client):
    _enable(False)
    page = client.get("/ustawienia/uzytkownicy").text
    assert ">Recepcja</option>" not in page
    r = client.post("/ustawienia/uzytkownicy", data={"email": "r@salon.pl", "name": "R", "role": "recepcja",
                                                     "password": "haslo-recepcji-1"})
    assert "Wybierz rolę" in r.text
