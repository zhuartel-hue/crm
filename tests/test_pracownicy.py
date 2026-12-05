"""Modul Pracownicy (wlasciciel 2026-12-04): swieta i norma, urlopy, wnioski, czas pracy (pracownik nie zmienia
wpisow), poprawki z historia, zamkniecie miesiaca, rola Pracownik, izolacja firm i cena 9 zl za pracownika."""
import datetime as dt
from decimal import Decimal

from fastapi.testclient import TestClient

PASS = "haslo-pracownika-1"


def _enable(on=True):
    from app.db import SessionLocal
    from app.models import Organisation
    with SessionLocal() as db:
        for o in db.query(Organisation).all():
            o.features = "pracownicy" if on else ""
        db.commit()


def _new(client, **extra):
    data = {"first_name": "Jan", "last_name": "Kowalski", "position": "Monter", "email": "jan@example.com",
            "contract_kind": "praca", "contract_from": "2020-01-01", "fte": "1", "daily_hours": "8",
            "prior_years": "0", "prior_rest": "0", **extra}
    r = client.post("/pracownicy/nowy", data=data, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].rsplit("/", 1)[1])


def _employee(eid):
    from app.db import SessionLocal
    from app.models import Employee
    with SessionLocal() as db:
        return db.get(Employee, eid)


def _login_employee(client, eid, email="jan@example.com"):
    """Szef zaklada konto, pracownik loguje sie i zmienia haslo startowe."""
    r = client.post(f"/pracownicy/{eid}/konto", data={"email": email, "password": PASS}, follow_redirects=False)
    assert r.status_code == 303, r.text
    from app.main import app
    emp = TestClient(app)
    emp.post("/login", data={"login": email, "password": PASS})
    from app.db import SessionLocal
    from app.models import User
    with SessionLocal() as db:
        u = db.query(User).filter_by(login=email).one()
        u.must_change_password = False
        db.commit()
    return emp


# ------------------------------------------------------------------ swieta i norma

def test_holidays_and_month_norm():
    from app import swieta
    h = swieta.holidays(2026)
    assert h[dt.date(2026, 4, 5)] and h[dt.date(2026, 4, 6)]  # Wielkanoc i poniedzialek
    assert dt.date(2026, 6, 4) in h  # Boze Cialo
    assert h[dt.date(2026, 12, 24)] == "Wigilia"
    assert dt.date(2024, 12, 24) not in swieta.holidays(2024)  # Wigilia wolna od 2025
    assert not swieta.is_workday(dt.date(2026, 11, 11)) and swieta.is_workday(dt.date(2026, 11, 12))
    # Grudzien 2026: 23 dni pn-pt, swieta 24 (cz), 25 (pt), 26 (sb) -> 21 dni, 160 h (sobota-swieto obniza wymiar)
    n = swieta.month_norm(2026, 12)
    assert n["workdays"] == 21 and n["minutes"] == 160 * 60
    assert swieta.workdays_between(dt.date(2026, 12, 21), dt.date(2026, 12, 31)) == 7


# ------------------------------------------------------------------ dostep i modul

def test_module_off_by_default_and_owner_access(client):
    assert client.get("/pracownicy", follow_redirects=False).status_code == 403
    assert "/pracownicy" not in client.get("/").text
    _enable()
    r = client.get("/pracownicy")
    assert r.status_code == 200 and "+ Pracownik" in r.text
    assert 'href="/pracownicy"' in client.get("/").text
    for url in ("/pracownicy/wnioski", "/pracownicy/czas", "/pracownicy/kalendarz", "/pracownicy/ustawienia",
                "/pracownicy/nowy", "/moj"):
        assert client.get(url).status_code == 200, url


def test_employee_role_sees_only_own_panel(client):
    _enable()
    eid = _new(client)
    other = _new(client, first_name="Ewa", last_name="Nowak", email="ewa@example.com")
    emp = _login_employee(client, eid)
    r = emp.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/moj"
    page = emp.get("/moj").text
    assert "Dzień dobry, Jan" in page and "Zaczynam pracę" in page
    assert 'href="/faktury"' not in page and "/kontrahenci" not in page
    assert 'action="/firma/' not in page  # bez przelaczania firm
    for url in ("/faktury", "/kontrahenci", "/pracownicy", f"/pracownicy/{other}", "/ustawienia", "/szukaj/wszystko?q=Ewa",
                "/szukaj/podpowiedzi?q=Ewa&typ=pracownik", "/wz", "/poczta", "/zdjecia/1"):
        assert emp.get(url, follow_redirects=False).status_code == 403, url
    assert emp.post(f"/pracownicy/{other}/nieobecnosc", data={}).status_code == 403
    assert emp.post("/firma/1", follow_redirects=False).status_code == 403
    assert emp.get("/konto").status_code == 200


def test_handlowiec_has_no_access_but_ksiegowosc_has():
    from app.users import can_open
    assert not can_open("handlowiec", "/pracownicy") and can_open("handlowiec", "/moj")
    assert can_open("ksiegowosc", "/pracownicy")
    assert can_open("magazyn", "/moj") and not can_open("magazyn", "/pracownicy")
    assert not can_open("pracownik", "/szukaj/podpowiedzi") and not can_open("pracownik", "/firma/2")
    assert can_open("pracownik", "/firma/logo") and can_open("pracownik", "/konto/powiadomienia")
    assert can_open("pracownik", "/ustawienia/kolumny") and not can_open("pracownik", "/ustawienia/plan")


def test_users_page_keeps_employee_role(client):
    _enable()
    eid = _new(client)
    _login_employee(client, eid)
    from app.db import SessionLocal
    from app.models import User
    with SessionLocal() as db:
        u = db.query(User).filter_by(login="jan@example.com").one()
    page = client.get("/ustawienia/uzytkownicy").text
    assert "Pracownik (tylko własny panel)" in page
    client.post(f"/ustawienia/uzytkownicy/{u.id}", data={"name": "Jan", "email": "jan@example.com",
                                                          "role": "wlasciciel", "active": "1"})
    with SessionLocal() as db:
        assert db.get(User, u.id).role == "pracownik"
    # zwyklego konta nie da sie zamienic na pracownika
    client.post("/ustawienia/uzytkownicy", data={"email": "h@example.com", "name": "H", "role": "pracownik",
                                                 "password": "dlugie-haslo-1"})
    with SessionLocal() as db:
        assert db.query(User).filter_by(login="h@example.com").first() is None


# ------------------------------------------------------------------ urlop

def test_leave_days_staz_and_fte():
    from app import pracownicy as P
    from app.models import Employee
    e = Employee(contract_kind="praca", contract_from=dt.date(2020, 1, 1), fte=Decimal("1"), prior_months=0)
    assert P.auto_leave_days(e, 2026) == 20
    e.prior_months = 4 * 12  # 4 lata wczesniej + 6 lat tutaj = 10 lat w 2026
    assert P.auto_leave_days(e, 2026) == 26
    e.prior_months, e.fte = 0, Decimal("0.5")
    assert P.auto_leave_days(e, 2026) == 10
    e.fte, e.contract_from = Decimal("1"), dt.date(2026, 7, 1)  # przyjety w lipcu: 6/12 z 20
    assert P.auto_leave_days(e, 2026) == 10
    e.contract_kind = "zlecenie"
    assert P.auto_leave_days(e, 2026) == 0


def test_request_approve_balance_and_limits(client):
    _enable()
    eid = _new(client)
    emp = _login_employee(client, eid)
    r = emp.post("/moj/wnioski", data={"kind": "wypoczynkowy", "od": "2026-07-06", "do": "2026-07-12",
                                       "comment": "wakacje"}, follow_redirects=False)
    assert r.status_code == 303
    from app import pracownicy as P
    from app.db import SessionLocal
    from app.models import Absence, Notification
    with SessionLocal() as db:
        a = db.query(Absence).one()
        assert a.status == "pending" and a.days == 5  # sobota i niedziela sie nie licza
        assert db.query(Notification).filter_by(event="wniosek").count() == 1
        e = db.get(P.Employee, eid)
        assert P.balance(db, e, 2026)["pending"] == 5 and P.balance(db, e, 2026)["left"] == 15
    assert "Czekają na decyzję (1)" in client.get("/pracownicy/wnioski").text
    assert "Wniosek" in client.get("/").text  # kolejka "Czeka na Ciebie" na Start
    client.post(f"/pracownicy/wnioski/{a.id}/decyzja", data={"approve": "1", "answer": "Udanego urlopu"})
    with SessionLocal() as db:
        a = db.get(Absence, a.id)
        assert a.status == "approved" and a.answer == "Udanego urlopu"
        e = db.get(P.Employee, eid)
        assert P.balance(db, e, 2026)["used"] == 5 and P.balance(db, e, 2026)["left"] == 15
        n = db.query(Notification).filter_by(event="wniosek_decyzja").one()
        assert n.user_id == e.user_id
    # pracownik nie anuluje zaakceptowanego
    r = emp.post(f"/moj/wnioski/{a.id}/anuluj", follow_redirects=False)
    with SessionLocal() as db:
        assert db.get(Absence, a.id).status == "approved"
    # nakladajacy sie wniosek i za duzo urlopu
    emp.post("/moj/wnioski", data={"kind": "wypoczynkowy", "od": "2026-07-08", "do": "2026-07-08"})
    emp.post("/moj/wnioski", data={"kind": "wypoczynkowy", "od": "2026-08-03", "do": "2026-09-30"})
    with SessionLocal() as db:
        assert db.query(Absence).count() == 1
    # urlop na zadanie: limit 4 dni, nie wstecz (pracownik)
    r = emp.post("/moj/wnioski", data={"kind": "na_zadanie", "od": "2026-01-05", "do": "2026-01-05"})
    assert "nie wstecz" in r.text
    # nieusprawiedliwiona: tylko szef
    r = emp.post("/moj/wnioski", data={"kind": "nieusprawiedliwiona", "od": "2026-10-05", "do": "2026-10-05"})
    assert "Wybierz rodzaj" in r.text


def test_blood_donation_two_days_and_setting(client):
    _enable()
    eid = _new(client)
    client.post(f"/pracownicy/{eid}/nieobecnosc", data={"kind": "krwiodawstwo", "od": "2026-10-05", "do": ""})
    from app.db import SessionLocal
    from app.models import Absence
    with SessionLocal() as db:
        a = db.query(Absence).one()
        assert (a.date_from, a.date_to, a.days, a.status) == (dt.date(2026, 10, 5), dt.date(2026, 10, 6), 2, "approved")
    client.post("/pracownicy/ustawienia", data={"krew_dni": "1", "noc_od": "22"})
    client.post(f"/pracownicy/{eid}/nieobecnosc", data={"kind": "krwiodawstwo", "od": "2026-10-12", "do": ""})
    with SessionLocal() as db:
        assert db.query(Absence).filter_by(date_from=dt.date(2026, 10, 12)).one().days == 1


def test_limit_per_year_for_child_care(client):
    _enable()
    eid = _new(client)
    client.post(f"/pracownicy/{eid}/nieobecnosc", data={"kind": "opieka_dziecko", "od": "2026-03-02", "do": "2026-03-03"})
    r = client.post(f"/pracownicy/{eid}/nieobecnosc", data={"kind": "opieka_dziecko", "od": "2026-03-04",
                                                            "hours": "4"})
    assert "limit 2 dni" in r.text


# ------------------------------------------------------------------ czas pracy

def test_employee_records_time_but_cannot_change_it(client):
    _enable()
    eid = _new(client)
    emp = _login_employee(client, eid)
    assert emp.post("/moj/start", follow_redirects=False).status_code == 303
    assert "Pracujesz od" in emp.get("/moj").text
    assert emp.post("/moj/koniec", follow_redirects=False).status_code == 303
    r = emp.post("/moj/czas", data={"day": "2026-11-02", "start": "8:00", "end": "16:30", "brk": "30"},
                 follow_redirects=False)
    assert r.status_code == 303
    from app.db import SessionLocal
    from app.models import TimeEntry
    with SessionLocal() as db:
        t = db.query(TimeEntry).filter_by(day=dt.date(2026, 11, 2)).one()
        assert t.minutes == 480 and t.source == "pracownik"
    # pracownik nie ma zadnej drogi do zmiany ani usuniecia wpisu
    assert emp.post(f"/pracownicy/{eid}/czas/{t.id}", data={"start": "7:00", "end": "17:00", "reason": "x"},
                    follow_redirects=False).status_code == 403
    assert emp.post(f"/pracownicy/{eid}/czas/{t.id}/usun", data={"reason": "x"},
                    follow_redirects=False).status_code == 403
    # nie na przyszlosc i nie nakladajace sie
    future = (dt.date.today() + dt.timedelta(days=3)).isoformat()
    emp.post("/moj/czas", data={"day": future, "start": "8:00", "end": "16:00"})
    emp.post("/moj/czas", data={"day": "2026-11-02", "start": "15:00", "end": "18:00"})
    with SessionLocal() as db:
        assert db.query(TimeEntry).filter(TimeEntry.day != dt.date.today()).count() == 1
    # prosba o poprawke trafia do szefa
    emp.post("/moj/poprawka", data={"day": "2026-11-02", "text": "skończyłem 17:00"})
    assert "skończyłem 17:00" in client.get("/pracownicy/wnioski").text


def test_boss_correction_needs_reason_and_is_logged(client):
    _enable()
    eid = _new(client)
    emp = _login_employee(client, eid)
    emp.post("/moj/czas", data={"day": "2026-11-03", "start": "8:00", "end": "15:00"})
    from app.db import SessionLocal
    from app.models import TimeEntry, TimeEntryChange
    with SessionLocal() as db:
        tid = db.query(TimeEntry).one().id
    client.post(f"/pracownicy/{eid}/czas/{tid}", data={"start": "8:00", "end": "17:00", "reason": ""})
    with SessionLocal() as db:
        assert db.get(TimeEntry, tid).end_at.hour == 15 and db.query(TimeEntryChange).count() == 0
    client.post(f"/pracownicy/{eid}/czas/{tid}", data={"start": "8:00", "end": "17:00", "reason": "zapomniał"})
    with SessionLocal() as db:
        assert db.get(TimeEntry, tid).end_at.hour == 17
        ch = db.query(TimeEntryChange).one()
        assert ch.reason == "zapomniał" and '"do": "15:00"' in ch.before and '"do": "17:00"' in ch.after
    page = client.get(f"/pracownicy/{eid}/czas?m=2026-11").text
    assert "zapomniał" in page and "8:00–15:00" in page.replace("08:00", "8:00")
    client.post(f"/pracownicy/{eid}/czas/{tid}/usun", data={"reason": "pomyłka"})
    with SessionLocal() as db:
        assert db.get(TimeEntry, tid).deleted and db.query(TimeEntryChange).count() == 2
    assert client.get(f"/pracownicy/{eid}/karta.pdf?m=2026-11").headers["content-type"] == "application/pdf"


def test_month_view_overtime_night_and_holiday(client):
    from app import pracownicy as P
    from app.db import SessionLocal
    from app.models import Company, Employee, TimeEntry
    with SessionLocal() as db:
        c = db.query(Company).first()
        e = Employee(company_id=c.id, first_name="A", last_name="B", contract_kind="praca", fte=Decimal("1"),
                     daily_minutes=480)
        db.add(e)
        db.flush()
        # 11.11.2026 (sroda, swieto): 6 h; 12.11: 22:00-06:00 (noc 8 h, ponad norme 0, bo norma 8 h)
        db.add(TimeEntry(company_id=c.id, employee_id=e.id, day=dt.date(2026, 11, 11),
                         start_at=dt.datetime(2026, 11, 11, 8), end_at=dt.datetime(2026, 11, 11, 14)))
        db.add(TimeEntry(company_id=c.id, employee_id=e.id, day=dt.date(2026, 11, 12),
                         start_at=dt.datetime(2026, 11, 12, 22), end_at=dt.datetime(2026, 11, 13, 6)))
        db.flush()
        v = P.month_view(db, e, 2026, 11, 22)
        assert v["tot"]["holiday"] == 360 and v["tot"]["night"] == 480
        d11 = next(d for d in v["days"] if d["date"].day == 11)
        assert d11["norm"] == 0 and d11["over"] == 360
        db.rollback()


def test_closed_month_blocks_changes(client):
    _enable()
    eid = _new(client)
    emp = _login_employee(client, eid)
    emp.post("/moj/czas", data={"day": "2026-10-05", "start": "8:00", "end": "16:00"})
    client.post("/pracownicy/czas/zamknij", data={"m": "2026-10", "closed": "1"})
    r = emp.post("/moj/czas", data={"day": "2026-10-06", "start": "8:00", "end": "16:00"})
    assert "zamknięty" in r.text
    r = client.post(f"/pracownicy/{eid}/nieobecnosc", data={"kind": "l4", "od": "2026-10-07", "do": "2026-10-09"})
    assert "zamknięty" in r.text
    from app.db import SessionLocal
    from app.models import Absence, TimeEntry
    with SessionLocal() as db:
        assert db.query(TimeEntry).count() == 1 and db.query(Absence).count() == 0
    client.post("/pracownicy/czas/zamknij", data={"m": "2026-10", "closed": "0"})
    emp.post("/moj/czas", data={"day": "2026-10-06", "start": "8:00", "end": "16:00"})
    with SessionLocal() as db:
        assert db.query(TimeEntry).count() == 2
    csv = client.get("/pracownicy/czas.csv?m=2026-10")
    assert csv.status_code == 200 and "Kowalski" in csv.content.decode("utf-8-sig")


# ------------------------------------------------------------------ izolacja i cena

def test_other_company_cannot_see_employee(client):
    _enable()
    eid = _new(client)
    from app.db import SessionLocal
    from app.models import Company
    with SessionLocal() as db:
        first = db.query(Company).first()
        c2 = Company(organisation_id=first.organisation_id, short_name="Druga", name="Druga sp. z o.o.", nip="5260250274")
        db.add(c2)
        db.commit()
        c2id = c2.id
    client.post(f"/firma/{c2id}")
    assert client.get(f"/pracownicy/{eid}").status_code == 404
    assert "Kowalski" not in client.get("/pracownicy").text
    assert client.post(f"/pracownicy/{eid}/zakoncz", data={}).status_code == 404


def test_all_module_routes_hide_foreign_org_data(client):
    """Jak tests/test_isolation_all_routes.py, ale z wlaczonym modulem (domyslnie jest wylaczony)."""
    from test_isolation_all_routes import MARK, OBCY_ID, _routes, _seed_foreign_org, _snapshot

    from app.db import SessionLocal
    _enable()
    with SessionLocal() as db:
        _seed_foreign_org(db)
        before = _snapshot(db)
    leaks = []
    for path in _routes("GET"):
        if not path.startswith(("/pracownicy", "/moj")):
            continue
        url = path
        for part in ("{eid}", "{aid}", "{fid}", "{rid}", "{tid}", "{state}"):
            url = url.replace(part, str(OBCY_ID))
        r = client.get(url, follow_redirects=False)
        assert r.status_code < 500, url
        if MARK in r.text or b"TAJNE-BAJTY" in r.content:
            leaks.append(url)
    for path in _routes("POST"):
        if not path.startswith(("/pracownicy", "/moj")):
            continue
        url = path
        for part in ("{eid}", "{aid}", "{fid}", "{rid}", "{tid}"):
            url = url.replace(part, str(OBCY_ID))
        url = url.replace("{state}", "wylacz")
        r = client.post(url, data={"reason": "x", "approve": "1", "start": "8:00", "end": "9:00", "days": "1",
                                   "year": "2026", "email": "x@example.com", "password": "dlugie-haslo-1"},
                        follow_redirects=False)
        assert r.status_code < 500, url
    for url in ("/pracownicy", "/pracownicy/wnioski", "/pracownicy/czas", "/pracownicy/kalendarz", "/moj",
                "/szukaj/podpowiedzi?q=TAJ&typ=pracownik"):
        if MARK in client.get(url).text:
            leaks.append(url)
    with SessionLocal() as db:
        after = _snapshot(db)
    assert not leaks, leaks
    assert [t for t in before if before[t] != after.get(t)] == []


def test_billing_employee_accounts_free_and_9_zl_per_employee(client):
    from app import plan_change
    from app.db import SessionLocal
    from app.models import Organisation
    _enable()
    eid = _new(client)
    _new(client, first_name="Ewa", last_name="Nowak", email="ewa@example.com")
    _login_employee(client, eid)
    with SessionLocal() as db:
        org = db.query(Organisation).first()
        assert plan_change.people_count(db, org) == 1  # konto pracownika nie placi ceny planu
        assert plan_change.employees_count(db, org) == 2
        org.features = ""
        db.flush()
        assert plan_change.employees_count(db, org) == 0
        org.features = "pracownicy"
        org.plan, org.billing_period, org.paid_until = "start", "miesiac", None
        db.flush()
        e = plan_change._employees(db, org, False, False)
        assert e == {"employees": 2, "emp_unit": Decimal("9"), "emp_amount": Decimal("18")}
        assert plan_change._employees(db, org, True, False)["emp_unit"] == Decimal("97.20")
        db.rollback()
    client.post(f"/pracownicy/{eid}/zakoncz", data={"ended_on": "2026-12-31"})
    with SessionLocal() as db:
        org = db.query(Organisation).first()
        assert plan_change.employees_count(db, org) == 1
        from app.models import User
        assert not db.query(User).filter_by(login="jan@example.com").one().active


def test_search_suggestions_for_employees(client):
    _enable()
    _new(client, first_name="Łucja", last_name="Żak", email="l@example.com")
    r = client.get("/szukaj/podpowiedzi", params={"q": "zak", "typ": "pracownik"}).json()
    assert [i["label"] for i in r["items"]] == ["Łucja Żak"]
    assert 'data-suggest="pracownik"' in client.get("/pracownicy").text
    assert "Łucja" in client.get("/pracownicy", params={"q": "lucj"}).text


def test_waiting_tile_comes_back_on_start_when_employee_request_waits(client):
    """Test panel 4.12: zapisany uklad Startu bez kafelka "Czeka na Ciebie" ukrywal wnioski pracownikow."""
    _enable()
    client.post("/start/uklad", json={"items": [{"k": "tasks", "w": 2, "h": 3}]})
    grid = lambda: client.get("/").text.split('id="dash-hidden"')[0]  # noqa: E731
    assert 'data-k="waiting"' not in grid()  # brak spraw pracownikow: uklad wlasciciela bez zmian
    eid = _new(client)
    emp = _login_employee(client, eid)
    emp.post("/moj/wnioski", data={"kind": "wypoczynkowy", "od": "2026-07-06", "do": "2026-07-07"})
    g = grid()
    assert g.index('data-k="waiting"') < g.index('data-k="tasks"') and "Wniosek" in g
    _enable(False)
    assert 'data-k="waiting"' not in grid()  # modul wylaczony: kafelek nie wraca


def test_holiday_tables_wrap_on_settings(client):
    _enable()
    page = client.get("/pracownicy/ustawienia").text
    assert page.count('class="mini prac-hol"') == 2 and "(sobota: inny dzień wolny)" in page


def test_employee_sees_only_own_company_and_its_logo(client):
    """Wlasciciel 5.12: konto pracownika widzialo w Powiadomieniach obie firmy organizacji (Margot i ARI)."""
    _enable()
    from app.db import SessionLocal
    from app.models import Company
    with SessionLocal() as db:
        first = db.query(Company).order_by(Company.id).first()
        other = Company(name="Druga Firma Sp. z o.o.", short_name="DRUGA", nip="1234563218",
                        organisation_id=first.organisation_id)
        db.add(other)
        first.logo, first.logo_type = b"\x89PNG\r\n\x1a\nlogo", "image/png"
        db.commit()
        first_name, other_id = first.short_name, other.id
    eid = _new(client)
    emp = _login_employee(client, eid)
    owner_page = client.get("/konto/powiadomienia").text
    assert "DRUGA" in owner_page  # wlasciciel widzi obie firmy, jak dotad
    page = emp.get("/konto/powiadomienia").text
    assert "DRUGA" not in page and first_name in page
    assert "DRUGA" not in emp.get("/moj").text
    r = emp.get("/firma/logo")
    assert r.status_code == 200 and r.content.startswith(b"\x89PNG")
    # zakres zapytan konta pracownika to tylko firma z jego karta, nawet gdy sesja wskaze druga firme
    from app import users as U
    with SessionLocal() as db:
        u = db.get(U.User, _employee(eid).user_id)
        sess = {"role": "pracownik", "user_id": u.id, "org_id": u.organisation_id, "company_id": other_id}
        assert [c.short_name for c in U.session_companies(db, sess)] == [first_name]


def test_logo_shows_before_first_password_change(client):
    """Prod 5.12: konto z haslem do zmiany dostawalo 303 na /konto zamiast logo firmy (pusty obrazek w menu)."""
    _enable()
    from app.db import SessionLocal
    from app.models import Company
    with SessionLocal() as db:
        c = db.query(Company).order_by(Company.id).first()
        c.logo, c.logo_type = b"\x89PNG\r\n\x1a\nlogo", "image/png"
        db.commit()
    eid = _new(client)
    client.post(f"/pracownicy/{eid}/konto", data={"email": "jan@example.com", "password": PASS})
    from app.main import app
    emp = TestClient(app)
    emp.post("/login", data={"login": "jan@example.com", "password": PASS})
    assert emp.get("/moj", follow_redirects=False).status_code == 303  # najpierw zmiana hasla, jak dotad
    r = emp.get("/firma/logo", follow_redirects=False)
    assert r.status_code == 200 and r.content.startswith(b"\x89PNG")


def test_employee_panel_groups_absences_and_quick_buttons(client):
    """Wlasciciel 5.12: pracownik widzi wnioski czekajace, zaplanowane urlopy, L4, krwiodawstwo."""
    _enable()
    eid = _new(client)
    emp = _login_employee(client, eid)
    today = dt.date.today()
    fut = today + dt.timedelta(days=30)
    while fut.weekday() > 4:
        fut += dt.timedelta(days=1)
    emp.post("/moj/wnioski", data={"kind": "wypoczynkowy", "od": fut.isoformat(), "do": fut.isoformat()})
    krew = fut + dt.timedelta(days=7)  # inny tydzien: wpisy nie moga sie nakladac
    emp.post("/moj/wnioski", data={"kind": "krwiodawstwo", "od": krew.isoformat(), "do": krew.isoformat()})
    page = emp.get("/moj").text
    for href in ("rodzaj=wypoczynkowy", "rodzaj=l4", "rodzaj=krwiodawstwo"):
        assert f"/moj/wnioski/nowy?{href}" in page
    assert "Czekają na decyzję szefa (2)" in page and "Nie ma zaplanowanych nieobecności." in page
    from app.db import SessionLocal
    from app.models import Absence
    with SessionLocal() as db:
        a = db.query(Absence).filter_by(kind="wypoczynkowy").one()
    client.post(f"/pracownicy/wnioski/{a.id}/decyzja", data={"approve": "1", "answer": ""})
    page = emp.get("/moj").text
    assert "Zaplanowane i trwające (1)" in page and "Czekają na decyzję szefa (1)" in page
    assert 'selected>Zwolnienie lekarskie (L4)' in emp.get("/moj/wnioski/nowy?rodzaj=l4").text


def test_calendar_add_absence_from_clicked_day_and_year_view(client):
    """Wlasciciel 5.12: "jak dodawac urlop" (z kalendarza) i "kalendarz calego roku do wgladu"."""
    _enable()
    eid = _new(client)
    page = client.get("/pracownicy/kalendarz?m=2026-07").text
    assert "+ Dodaj nieobecność" in page
    assert f"/pracownicy/nieobecnosc/nowa?pracownik={eid}&amp;od=2026-07-06" in page  # klik w dzien
    form = client.get(f"/pracownicy/nieobecnosc/nowa?pracownik={eid}&od=2026-07-06"
                      "&back=%2Fpracownicy%2Fkalendarz%3Fm%3D2026-07").text
    assert 'value="2026-07-06"' in form and f'<option value="{eid}" selected>' in form and "← Wróć" in form
    # bez pracownika: komunikat, nic sie nie zapisuje
    r = client.post("/pracownicy/nieobecnosc?back=/pracownicy/kalendarz?m=2026-07",
                    data={"employee_id": "", "kind": "wypoczynkowy", "od": "2026-07-06", "do": "2026-07-08"})
    assert "Wybierz pracownika." in r.text
    r = client.post("/pracownicy/nieobecnosc?back=/pracownicy/kalendarz?m=2026-07", follow_redirects=False,
                    data={"employee_id": str(eid), "kind": "wypoczynkowy", "od": "2026-07-06", "do": "2026-07-08"})
    assert r.status_code == 303 and r.headers["location"] == "/pracownicy/kalendarz?m=2026-07"
    from app.db import SessionLocal
    from app.models import Absence
    with SessionLocal() as db:
        a = db.query(Absence).one()
        assert (a.status, a.days, a.employee_id) == ("approved", 3, eid)
    # nakladajacy sie wpis: blad na tej samej stronie, z wybranym pracownikiem
    r = client.post("/pracownicy/nieobecnosc", data={"employee_id": str(eid), "kind": "l4", "od": "2026-07-07"})
    assert "W tym czasie jest już wpis" in r.text and f'<option value="{eid}" selected>' in r.text
    year = client.get("/pracownicy/kalendarz/rok?r=2026").text
    assert "rok 2026" in year and "Urlop wypoczynkowy: <b>3</b> dni" in year
    assert year.count("<td class=\"mo\">") == 12
    assert f"/pracownicy/nieobecnosc/nowa?pracownik={eid}&amp;od=2026-07-09" in year
    assert "Brak nieobecności w 2027." in client.get(f"/pracownicy/kalendarz/rok?r=2027&p={eid}").text


def test_calendar_absence_rejects_foreign_employee(client):
    _enable()
    eid = _new(client)
    from app.db import SessionLocal
    from app.models import Company, Employee
    with SessionLocal() as db:
        first = db.query(Company).order_by(Company.id).first()
        other = Company(name="Obca Sp. z o.o.", short_name="OBCA", nip="1234563218", organisation_id=None)
        db.add(other)
        db.flush()
        e2 = Employee(company_id=other.id, first_name="Obcy", last_name="Pracownik")
        db.add(e2)
        db.commit()
        foreign = e2.id
        assert first.id != other.id
    r = client.post("/pracownicy/nieobecnosc", data={"employee_id": str(foreign), "kind": "wypoczynkowy",
                                                     "od": "2026-07-06"})
    assert "Wybierz pracownika." in r.text
    from app.models import Absence
    with SessionLocal() as db:
        assert db.query(Absence).count() == 0
    assert eid
