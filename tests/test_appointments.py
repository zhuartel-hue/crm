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
