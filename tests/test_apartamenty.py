"""Modul Apartamenty (wlasciciel 5.12.2026: wynajem krotkoterminowy apartamentow, sprzatanie, rezerwacje).
Etap 1: apartamenty, ceny i sezony, rezerwacje z kolizjami, kalendarz z przesuwaniem, faktura i zaliczka.
Etap 2: sprzatanie po kazdym wyjezdzie, rola Sprzatanie (tylko swoje sprzatania), lista kontrolna, zgloszenia.
Cena: 99 zl pierwszy apartament + 39 zl kolejny; konto osoby sprzatajacej bez oplaty."""
import datetime as dt
from decimal import Decimal

from fastapi.testclient import TestClient

PASS = "haslo-sprzatania-1"
D = dt.date


def _enable(on=True):
    from app.db import SessionLocal
    from app.models import Organisation
    with SessionLocal() as db:
        for o in db.query(Organisation).all():
            o.features = "apartamenty" if on else ""
        db.commit()


def _apt(client, name="Apartament Morski", **extra):
    data = {"name": name, "address": "ul. Plażowa 1, Sopot", "max_guests": "4", "included_guests": "2",
            "base_price": "300", "weekend_price": "400", "cleaning_fee": "100", "extra_guest_fee": "50",
            "checkin_time": "15:00", "checkout_time": "11:00", "vat_rate": "8", "cwton": "CWTON/1",
            "checklist": "Pościel\nŁazienka\nKuchnia", "color": "#2563eb", **extra}
    r = client.post("/apartamenty/nowy", data=data, follow_redirects=False)
    assert r.status_code == 303, r.text
    from app.db import SessionLocal
    from app.models import Apartment
    with SessionLocal() as db:
        return db.query(Apartment).filter_by(name=name).one().id


def _guest(client, name="Anna Gość", phone="600100200"):
    r = client.post("/apartamenty/gosc-nowy", data={"name": name, "phone": phone})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _res(client, aid, d1, d2, expect_ok=True, **extra):
    data = {"apartment_id": str(aid), "date_from": d1.isoformat(), "date_to": d2.isoformat(), "guests": "2",
            "status": "confirmed", "source": "telefon", **extra}
    r = client.post("/apartamenty/rezerwacje/nowa", data=data, follow_redirects=False)
    if expect_ok:
        assert r.status_code == 303, r.text
        from app.db import SessionLocal
        from app.models import Reservation
        with SessionLocal() as db:
            return db.query(Reservation).order_by(Reservation.id.desc()).first().id
    return r


def _cleaner(client, login="sprzataczka@example.com"):
    r = client.post("/ustawienia/uzytkownicy", data={"email": login, "name": "Basia", "role": "sprzatanie",
                                                     "password": PASS}, follow_redirects=False)
    assert r.status_code in (200, 303), r.text
    from app.db import SessionLocal
    from app.models import User
    with SessionLocal() as db:
        u = db.query(User).filter_by(login=login).one()
        u.must_change_password = False
        db.commit()
        uid = u.id
    from app.main import app
    c = TestClient(app)
    c.post("/login", data={"login": login, "password": PASS})
    return uid, c


def _get(model, oid):
    from app.db import SessionLocal
    with SessionLocal() as db:
        return db.get(model, oid)


# ------------------------------------------------------------------ dostep i modul

def test_module_off_by_default_then_owner_sees_all_screens(client):
    assert client.get("/apartamenty", follow_redirects=False).status_code == 403
    assert 'href="/apartamenty"' not in client.get("/").text
    _enable()
    assert 'href="/apartamenty"' in client.get("/").text
    aid = _apt(client)
    for url in ("/apartamenty", "/apartamenty?dni=31", "/apartamenty/lista", "/apartamenty/nowy", "/apartamenty/ceny",
                "/apartamenty/rezerwacje", "/apartamenty/rezerwacje/nowa", "/apartamenty/sprzatanie",
                "/apartamenty/sprzatanie/zestawienie", f"/apartamenty/lista/{aid}"):
        r = client.get(url)
        assert r.status_code == 200, url
    # kazdy nowy ekran ma standardowy przycisk Wroc
    for url in (f"/apartamenty/lista/{aid}", "/apartamenty/rezerwacje/nowa", "/apartamenty/sprzatanie/zestawienie"):
        assert "← Wróć" in client.get(url).text or "Wróć" in client.get(url).text, url


def test_quote_base_weekend_extra_guests_discount_cleaning_and_seasons(client):
    _enable()
    aid = _apt(client, long_stay_nights="7", long_stay_pct="10", local_fee="2.5")
    from app import apartamenty as A
    from app.db import SessionLocal
    from app.models import Apartment
    with SessionLocal() as db:
        a = db.get(Apartment, aid)
        # czw 10.12 -> nd 13.12: czw 300, pt 400, sb 400
        q = A.quote(db, a, D(2026, 12, 10), D(2026, 12, 13), 3)
        assert q["nights"] == 3
        assert q["total"] == Decimal("300") + 800 + 150 + 100  # noce + 1 os. dodatkowa x 3 noce + sprzatanie
        assert q["local_fee"] == Decimal("22.50")
        assert not q["warnings"]
        # 7 nocy: rabat 10% od noclegow (bez sprzatania)
        q7 = A.quote(db, a, D(2026, 12, 7), D(2026, 12, 14), 2)
        nights = 5 * 300 + 2 * 400
        assert q7["total"] == (Decimal(nights) * Decimal("0.9")).quantize(Decimal("0.01")) + 100
        assert A.quote(db, a, D(2026, 12, 7), D(2026, 12, 8), 9)["warnings"]  # za duzo osob
    # sezon dla wszystkich i wlasny sezon apartamentu (wlasny wygrywa)
    client.post("/apartamenty/ceny", data={"name": "Sylwester", "date_from": "2026-12-30", "date_to": "2027-01-01",
                                           "price": "900", "min_nights": "3"})
    client.post("/apartamenty/ceny", data={"name": "Sylwester Morski", "date_from": "2026-12-31",
                                           "date_to": "2026-12-31", "price": "1200", "apartment_id": str(aid)})
    with SessionLocal() as db:
        a = db.get(Apartment, aid)
        q = A.quote(db, a, D(2026, 12, 30), D(2027, 1, 1), 2)
        assert q["total"] == Decimal("900") + 1200 + 100
        assert any("Minimalny pobyt" in w for w in q["warnings"])
    j = client.get("/apartamenty/wycena", params={"apartament": aid, "od": "2026-12-10", "do": "2026-12-11",
                                                  "osoby": "2"}).json()
    assert j["ok"] and j["total"] == "400.00" and j["nights"] == 1


def test_reservation_collision_blocks_and_back_to_back_is_ok(client):
    _enable()
    aid = _apt(client)
    gid = _guest(client)
    _res(client, aid, D(2026, 12, 10), D(2026, 12, 13), contractor_id=str(gid))
    r = _res(client, aid, D(2026, 12, 12), D(2026, 12, 14), expect_ok=False)
    assert r.status_code == 200 and "Termin zajęty" in r.text
    _res(client, aid, D(2026, 12, 13), D(2026, 12, 15))  # wyjazd i przyjazd tego samego dnia: wolno
    _res(client, aid, D(2026, 12, 8), D(2026, 12, 10))
    # odwolana rezerwacja zwalnia termin
    from app.db import SessionLocal
    from app.models import Reservation
    with SessionLocal() as db:
        first = db.query(Reservation).order_by(Reservation.id).first().id
    client.post(f"/apartamenty/rezerwacje/{first}/status", data={"status": "cancelled"})
    _res(client, aid, D(2026, 12, 11), D(2026, 12, 12))
    # cena z cennika, gdy nie wpisano recznie
    assert _get(Reservation, first).price_total == Decimal("300") + 400 + 400 + 100


def test_move_by_drag_checks_collision_and_undo(client):
    _enable()
    a1, a2 = _apt(client), _apt(client, name="Apartament Leśny")
    rid = _res(client, a1, D(2026, 12, 10), D(2026, 12, 12))
    _res(client, a2, D(2026, 12, 20), D(2026, 12, 22))
    from app.models import CleaningTask, Reservation
    j = client.post(f"/apartamenty/rezerwacje/{rid}/przesun", data={"day": "2026-12-15", "apartment": str(a2)}).json()
    assert j["ok"] and j["undo"] == {"day": "2026-12-10", "apartment": str(a1)}
    r = _get(Reservation, rid)
    assert (r.apartment_id, r.date_from, r.date_to) == (a2, D(2026, 12, 15), D(2026, 12, 17))
    from app.db import SessionLocal
    with SessionLocal() as db:
        t = db.query(CleaningTask).filter_by(reservation_id=rid).one()
        assert (t.apartment_id, t.day) == (a2, D(2026, 12, 17))  # sprzatanie poszlo za rezerwacja
    bad = client.post(f"/apartamenty/rezerwacje/{rid}/przesun", data={"day": "2026-12-19", "apartment": str(a2)})
    assert bad.status_code == 409 and "Termin zajęty" in bad.json()["error"]
    assert client.post(f"/apartamenty/rezerwacje/{rid}/przesun", data=j["undo"]).json()["ok"]
    assert _get(Reservation, rid).date_from == D(2026, 12, 10)


def test_calendar_shows_bar_in_right_columns(client):
    _enable()
    aid = _apt(client)
    gid = _guest(client, name="Zofia Kalendarzowa")
    _res(client, aid, D(2026, 12, 10), D(2026, 12, 12), contractor_id=str(gid))
    html = client.get("/apartamenty", params={"od": "2026-12-09", "dni": "14"}).text
    # 10.12 to drugi dzien widoku (s=1): od 3+2*1=5 do 3+2*3=9 (polowa dnia przyjazdu do polowy dnia wyjazdu)
    assert "grid-column:5 / 9" in html and "Zofia Kalendarzowa" in html
    assert 'data-move="' in html and "/static/aptmove.js" in html


# ------------------------------------------------------------------ sprzatanie

def test_cleaning_task_lifecycle_follows_reservation(client):
    _enable()
    aid = _apt(client)
    rid = _res(client, aid, D(2026, 12, 10), D(2026, 12, 12))
    from app.db import SessionLocal
    from app.models import CleaningTask
    with SessionLocal() as db:
        t = db.query(CleaningTask).filter_by(reservation_id=rid).one()
        assert t.day == D(2026, 12, 12) and t.status == "todo"
    client.post(f"/apartamenty/rezerwacje/{rid}", data={"apartment_id": str(aid), "date_from": "2026-12-10",
                                                        "date_to": "2026-12-14", "guests": "2", "status": "confirmed",
                                                        "source": "telefon"})
    with SessionLocal() as db:
        assert db.query(CleaningTask).filter_by(reservation_id=rid).one().day == D(2026, 12, 14)
    client.post(f"/apartamenty/rezerwacje/{rid}/status", data={"status": "cancelled"})
    with SessionLocal() as db:
        assert db.query(CleaningTask).filter_by(reservation_id=rid).first() is None
    client.post(f"/apartamenty/rezerwacje/{rid}/status", data={"status": "confirmed"})
    with SessionLocal() as db:
        assert db.query(CleaningTask).filter_by(reservation_id=rid).one().day == D(2026, 12, 14)


def test_cleaner_sees_only_own_tasks_and_cannot_mark_checked(client):
    _enable()
    uid, cl = _cleaner(client)
    _, other = _cleaner(client, login="druga@example.com")
    a1 = _apt(client, cleaner_user_id=str(uid))
    a2 = _apt(client, name="Apartament Leśny")
    today = dt.date.today()
    r1 = _res(client, a1, today - dt.timedelta(days=2), today)
    r2 = _res(client, a2, today - dt.timedelta(days=2), today)
    from app.db import SessionLocal
    from app.models import CleaningTask
    with SessionLocal() as db:
        t1 = db.query(CleaningTask).filter_by(reservation_id=r1).one().id
        t2 = db.query(CleaningTask).filter_by(reservation_id=r2).one().id
    # menu i ekran startowy osoby sprzatajacej
    home = cl.get("/", follow_redirects=False)
    assert home.status_code in (302, 303, 307) and home.headers["location"].endswith("/sprzatanie")
    page = cl.get("/sprzatanie").text
    assert "Apartament Morski" in page and "Apartament Leśny" in page  # Lesny nieprzydzielony: mozna wziac
    for url in ("/apartamenty", "/apartamenty/rezerwacje", "/faktury", "/kontrahenci", f"/apartamenty/sprzatanie/{t1}"):
        assert cl.get(url, follow_redirects=False).status_code in (302, 303, 403), url
    assert "300" not in cl.get(f"/sprzatanie/{t1}").text.split("<main")[-1]  # zadnych cen
    # druga osoba nie widzi cudzego sprzatania
    assert other.get(f"/sprzatanie/{t1}").status_code == 404
    # lista kontrolna zapisuje sie od razu i zaczyna sprzatanie
    j = cl.post(f"/sprzatanie/{t1}/lista", data={"item": ["Pościel", "Kuchnia", "nie ma takiego"]},
                headers={"x-apt-inline": "1"}).json()
    assert j["done"] == 2 and j["all"] == 3 and j["status"] == "in_progress"
    cl.post(f"/sprzatanie/{t1}/status", data={"status": "done"})
    assert _get(CleaningTask, t1).status == "done"
    assert cl.post(f"/sprzatanie/{t1}/status", data={"status": "checked"}).status_code == 403
    client.post(f"/sprzatanie/{t1}/status", data={"status": "checked"})
    assert _get(CleaningTask, t1).status == "checked"
    # wziecie nieprzydzielonego
    cl.post(f"/sprzatanie/{t2}/biore")
    assert _get(CleaningTask, t2).assignee_user_id == uid
    assert other.get(f"/sprzatanie/{t2}").status_code == 404


def test_problem_report_with_photo_counts_in_storage(client):
    _enable()
    uid, cl = _cleaner(client)
    aid = _apt(client, cleaner_user_id=str(uid))
    today = dt.date.today()
    rid = _res(client, aid, today - dt.timedelta(days=1), today)
    from app.db import SessionLocal
    from app.models import CleaningPhoto, CleaningTask
    with SessionLocal() as db:
        tid = db.query(CleaningTask).filter_by(reservation_id=rid).one().id
    png = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
           b"\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")
    r = cl.post(f"/sprzatanie/{tid}/problem", data={"problem": "Pęknięty kubek"},
                files={"photos": ("kubek.png", png, "image/png")}, follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        p = db.query(CleaningPhoto).one()
        assert db.get(CleaningTask, tid).problem == "Pęknięty kubek"
    assert cl.get(f"/sprzatanie/zdjecie/{p.id}").status_code == 200
    assert "Pęknięty kubek" in client.get("/apartamenty/sprzatanie").text
    from app import storage_usage
    assert "cleaning_photos" in storage_usage.CATEGORIES


# ------------------------------------------------------------------ faktury

def test_invoice_and_proforma_drafts_from_reservation(client):
    _enable()
    aid = _apt(client)
    rid = _res(client, aid, D(2026, 12, 10), D(2026, 12, 12))
    r = client.post(f"/apartamenty/rezerwacje/{rid}/faktura", follow_redirects=False)
    assert r.headers["location"] == f"/apartamenty/rezerwacje/{rid}"  # bez goscia nie ma nabywcy
    gid = _guest(client)
    client.post(f"/apartamenty/rezerwacje/{rid}", data={"apartment_id": str(aid), "date_from": "2026-12-10",
                                                        "date_to": "2026-12-12", "guests": "2", "status": "confirmed",
                                                        "source": "telefon", "contractor_id": str(gid),
                                                        "deposit": "200"})
    from app.models import Invoice, Reservation
    p = client.post(f"/apartamenty/rezerwacje/{rid}/zaliczka", follow_redirects=False)
    assert p.status_code == 303 and p.headers["location"].endswith("/edytuj")
    res = _get(Reservation, rid)
    pro = _get(Invoice, res.proforma_id)
    assert pro.kind == "proforma" and pro.contractor_id == gid
    v = client.post(f"/apartamenty/rezerwacje/{rid}/faktura", follow_redirects=False)
    assert v.status_code == 303
    inv = _get(Invoice, _get(Reservation, rid).invoice_id)
    from app.db import SessionLocal
    with SessionLocal() as db:
        inv = db.get(Invoice, inv.id)
        names = [i.name for i in inv.items]
        assert any("Usługa noclegowa" in n or "Nocleg" in n for n in names), names
        assert any("Sprzątanie" in n for n in names)
        assert sum(i.gross for i in inv.items) == Decimal("300") + 400 + 100
    # z faktura rezerwacji nie da sie przeciagnac
    assert client.post(f"/apartamenty/rezerwacje/{rid}/przesun", data={"day": "2026-12-20"}).status_code == 409


# ------------------------------------------------------------------ rozliczenie, role, wyszukiwarka

def test_billing_99_plus_39_and_cleaner_account_free(client):
    from app import plan_change
    from app.db import SessionLocal
    from app.models import Organisation
    _enable()
    _cleaner(client)
    _apt(client)
    _apt(client, name="B")
    _apt(client, name="C")
    with SessionLocal() as db:
        org = db.query(Organisation).first()
        assert plan_change.people_count(db, org) == 1
        assert plan_change.apartments_count(db, org) == 3
        a = plan_change._apartments(db, org, False, False)
        assert a["apt_amount"] == Decimal("99") + 2 * 39
        assert plan_change._apartments(db, org, False, True)["apt_amount"] == 0
        items = plan_change._apartment_items(a, "grudzień 2026")
        assert [i["quantity"] for i in items] == ["1", "2"]
        org.features = ""
        db.flush()
        assert plan_change.apartments_count(db, org) == 0
        db.rollback()


def test_cleaner_role_only_offered_with_module(client):
    page = client.get("/ustawienia/uzytkownicy").text
    assert 'value="sprzatanie"' not in page
    _enable()
    assert 'value="sprzatanie"' in client.get("/ustawienia/uzytkownicy").text


def test_reception_role_can_use_apartments_without_invoices(client):
    _enable()
    aid = _apt(client)
    client.post("/ustawienia/uzytkownicy", data={"email": "rec@example.com", "name": "Recepcja", "role": "recepcja",
                                                 "password": PASS})
    from app.db import SessionLocal
    from app.main import app
    from app.models import User
    with SessionLocal() as db:
        u = db.query(User).filter_by(login="rec@example.com").one()
        u.must_change_password = False
        db.commit()
    rc = TestClient(app)
    rc.post("/login", data={"login": "rec@example.com", "password": PASS})
    assert rc.get("/apartamenty").status_code == 200
    assert rc.get("/apartamenty/sprzatanie").status_code == 200
    rid = _res(rc, aid, D(2026, 12, 10), D(2026, 12, 12))
    page = rc.get(f"/apartamenty/rezerwacje/{rid}").text
    assert "/faktura" not in page
    assert rc.get("/faktury", follow_redirects=False).status_code in (302, 303, 403)
    for url in ("/apartamenty/ceny", "/apartamenty/lista", "/apartamenty/nowy", f"/apartamenty/lista/{aid}"):
        assert rc.get(url, follow_redirects=False).status_code in (302, 303, 403), url
    assert f"/apartamenty/lista/{aid}" not in rc.get("/apartamenty").text


def test_search_suggestions_and_live_filter_for_reservations(client):
    _enable()
    aid = _apt(client)
    gid = _guest(client, name="Łukasz Żółw", phone="501 222 333")
    _res(client, aid, D(2026, 12, 10), D(2026, 12, 12), contractor_id=str(gid))
    j = client.get("/szukaj/podpowiedzi", params={"q": "zolw", "typ": "rezerwacja"}).json()
    assert j["items"] and "Łukasz Żółw" in j["items"][0]["label"]
    j = client.get("/szukaj/podpowiedzi", params={"q": "222333", "typ": "rezerwacja"}).json()
    assert j["items"]
    page = client.get("/apartamenty/rezerwacje").text
    assert 'data-suggest="rezerwacja"' in page
    assert "Żółw" in client.get("/apartamenty/rezerwacje", params={"q": "lukasz"}).text
    assert "Żółw" not in client.get("/apartamenty/rezerwacje", params={"q": "kowalski"}).text


def test_guest_quick_add_reuses_same_phone(client):
    _enable()
    a = client.post("/apartamenty/gosc-nowy", data={"name": "Ewa", "phone": "+48 600 100 200"}).json()
    b = client.post("/apartamenty/gosc-nowy", data={"name": "Ewa N", "phone": "600100200"}).json()
    assert a["id"] == b["id"] and b["existing"]


def test_other_company_cannot_open_reservation(client):
    """Izolacja: rezerwacja innej firmy zwraca 404 (sprawdza tez test_isolation_all_routes)."""
    _enable()
    aid = _apt(client)
    rid = _res(client, aid, D(2026, 12, 10), D(2026, 12, 12))
    from app.db import SessionLocal
    from app.models import Company, Reservation
    with SessionLocal() as db:
        other = Company(name="Obca", short_name="Obca", nip="1111111111", organisation_id=None)
        db.add(other)
        db.flush()
        db.get(Reservation, rid).company_id = other.id
        db.commit()
    assert client.get(f"/apartamenty/rezerwacje/{rid}").status_code == 404


def test_plan_quote_adds_apartments_next_to_reception(client):
    """Po scaleniu z cena Recepcji: wycena planu sumuje plan, Recepcje i Apartamenty, a strona planu sie otwiera."""
    from app import plan_change
    from app.db import SessionLocal
    from app.models import Organisation
    _enable()
    _apt(client)
    _apt(client, name="B")
    with SessionLocal() as db:
        org = db.query(Organisation).first()
        org.features = "apartamenty,wizyty"
        org.plan, org.billing_period, org.paid_until = "start", "miesiac", None
        db.commit()
    with SessionLocal() as db:
        org = db.query(Organisation).first()
        q = plan_change.quote(db, org, "firma")
        assert q["apt_amount"] == Decimal("138") and "rec_amount" in q
        assert q["amount"] == q["unit"] * q["users"] + q["emp_amount"] + q["rec_amount"] + q["apt_amount"]
    page = client.get("/ustawienia/plan").text
    assert "Moduł Apartamenty: 2" in page
