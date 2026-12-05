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
    # Wlasciciel 5.12: ustawa (art. 9 ust. 1 ustawy o publicznej sluzbie krwi) daje zawsze 2 dni; dawne "1" nie dziala
    client.post("/pracownicy/ustawienia", data={"krew_dni": "1", "noc_od": "22"})
    client.post(f"/pracownicy/{eid}/nieobecnosc", data={"kind": "krwiodawstwo", "od": "2026-10-12", "do": ""})
    with SessionLocal() as db:
        assert db.query(Absence).filter_by(date_from=dt.date(2026, 10, 12)).one().days == 2
    assert "tylko dzień oddania krwi" not in client.get("/pracownicy/ustawienia").text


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
    assert "+ Dodaj nieobecność" in page and "/pracownicy/nieobecnosc/nowa?od=2026-07-06" in page  # klik w dzien
    page = client.get(f"/pracownicy/kalendarz?m=2026-07&p={eid}").text  # wybrany pracownik
    assert f"/pracownicy/nieobecnosc/nowa?pracownik={eid}&amp;od=2026-07-06" in page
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
    year = client.get("/pracownicy/kalendarz/rok?r=2026").text  # wszyscy: zestawienie dni wg rodzaju
    assert "rok 2026" in year and "Urlop wypoczynkowy: <b>3</b> dni" in year and f"?r=2026&amp;p={eid}" in year
    assert "prac-ylist" not in year  # zestawienie bez szerokiej tabeli (mieści się na telefonie)
    year = client.get(f"/pracownicy/kalendarz/rok?r=2026&p={eid}").text  # jedna osoba: 12 kalendarzy miesiecy
    assert "Urlop wypoczynkowy: <b>3</b> dni" in year and year.count('class="card py-mon"') == 12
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


def test_blood_donation_cannot_be_refused_and_certificate_later(client):
    """Wlasciciel 5.12: krwiodawstwa nie mozna odmowic; szef prosi o zaswiadczenie; pracownik dodaje zdjecie pozniej."""
    _enable()
    eid = _new(client)
    emp = _login_employee(client, eid)
    emp.post("/moj/wnioski", data={"kind": "krwiodawstwo", "od": "2026-10-05"})
    from app.db import SessionLocal
    from app.models import Absence, AbsenceFile, Notification
    with SessionLocal() as db:
        a = db.query(Absence).one()
        aid = a.id
    page = client.get("/pracownicy/wnioski").text
    assert "Przyjmij" in page and "Poproś o zaświadczenie" in page and "Tej nieobecności nie można odmówić" in page
    client.post(f"/pracownicy/wnioski/{aid}/decyzja", data={"approve": "0"})
    with SessionLocal() as db:
        assert db.get(Absence, aid).status == "pending"  # odmowa zablokowana
    client.post(f"/pracownicy/wnioski/{aid}/zaswiadczenie", data={"answer": ""})
    with SessionLocal() as db:
        n = db.query(Notification).filter_by(title="Szef prosi o zaświadczenie").one()
        assert n.user_id == _employee(eid).user_id and db.get(Absence, aid).status == "pending"
    assert "Dodaj zaświadczenie" in emp.get("/moj").text
    r = emp.post(f"/moj/wnioski/{aid}/pliki", files={"files": ("zaswiadczenie.jpg", b"\xff\xd8\xffjpeg", "image/jpeg")},
                 follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        assert db.query(AbsenceFile).filter_by(absence_id=aid).count() == 1
        assert db.query(Notification).filter(Notification.event == "wniosek",
                                             Notification.title.like("%dołączono zaświadczenie")).count() == 1
    page = client.get("/pracownicy/wnioski").text
    assert "zaswiadczenie.jpg" in page and "Poproś o zaświadczenie" not in page
    client.post(f"/pracownicy/wnioski/{aid}/decyzja", data={"approve": "1"})
    with SessionLocal() as db:
        assert db.get(Absence, aid).status == "approved"
    # cudzy wniosek: 404
    other = _new(client, first_name="Ewa", last_name="Nowak", email="ewa@example.com")
    emp2 = _login_employee(client, other, email="ewa@example.com")
    r = emp2.post(f"/moj/wnioski/{aid}/pliki", files={"files": ("x.jpg", b"\xff\xd8\xff", "image/jpeg")})
    assert r.status_code == 404
    # zwykly urlop nadal mozna odrzucic
    emp.post("/moj/wnioski", data={"kind": "wypoczynkowy", "od": "2026-11-02", "do": "2026-11-03"})
    with SessionLocal() as db:
        lid = db.query(Absence).filter_by(kind="wypoczynkowy").one().id
    client.post(f"/pracownicy/wnioski/{lid}/decyzja", data={"approve": "0"})
    with SessionLocal() as db:
        assert db.get(Absence, lid).status == "rejected"


def test_law_watch_alerts_on_new_act_once(client):
    from app import prawo_watch
    from app.db import SessionLocal
    from app.models import SygnavoNotice
    known = sorted(prawo_watch.WATCH["swieta"][2])
    acts = {"dniach wolnych od pracy": [{"eli": e, "title": "x", "date": ""} for e in known],
            "publicznej służbie krwi": [{"eli": "DU/2024/281", "title": "tekst jednolity", "date": ""}]}
    with SessionLocal() as db:
        assert prawo_watch.check(db, lambda p: acts[p]) == []  # stan wyjsciowy: bez alarmu
        assert db.query(SygnavoNotice).count() == 0
        acts["dniach wolnych od pracy"].append({"eli": "DU/2027/10", "title": "Ustawa o zmianie ustawy o dniach "
                                                "wolnych od pracy", "date": "2027-01-05"})
        new = prawo_watch.check(db, lambda p: acts[p])
        assert [n["eli"] for n in new] == ["DU/2027/10"]
        n = db.query(SygnavoNotice).one()
        assert "DU/2027/10" in n.body and "swieta.py" in n.body
        assert prawo_watch.check(db, lambda p: acts[p]) == []  # drugi raz ten sam akt: bez powtorki
        assert prawo_watch.status(db)["swieta"]


def test_month_shows_hours_missing_to_norm(client):
    _enable()
    eid = _new(client)
    page = client.get(f"/pracownicy/{eid}/czas?m=2026-07").text
    assert "do wymiaru brakuje" in page
    assert "Do wymiaru" in client.get("/pracownicy/czas?m=2026-07").text
    emp = _login_employee(client, eid)
    assert "do wymiaru brakuje" in emp.get("/moj/czas?m=2026-07").text
    assert "Dni wolne (święta)" in emp.get("/moj").text


def test_employee_documents_with_validity(client):
    """Wlasciciel 5.12: dokumenty pracownika (CV, badania, BHP) z datami waznosci, daty tez w Moim panelu."""
    _enable()
    eid = _new(client)
    today = dt.date.today()
    soon = today + dt.timedelta(days=10)
    later = today + dt.timedelta(days=400)
    r = client.post(f"/pracownicy/{eid}/dokumenty", data={"kind": "cv", "title": ""},
                    files={"file": ("cv.pdf", b"%PDF-1.4 cv", "application/pdf")}, follow_redirects=False)
    assert r.status_code == 303
    client.post(f"/pracownicy/{eid}/dokumenty", data={"kind": "badania_okresowe", "valid_until": soon.isoformat(),
                                                      "issued_on": (today - dt.timedelta(days=700)).isoformat()})
    client.post(f"/pracownicy/{eid}/dokumenty", data={"kind": "bhp_okresowe", "valid_until": later.isoformat()},
                files={"file": ("bhp.jpg", b"\xff\xd8\xffbhp", "image/jpeg")})
    # bez pliku i bez daty: blad, nic nie zapisane
    r = client.post(f"/pracownicy/{eid}/dokumenty", data={"kind": "umowa"})
    assert "Dodaj plik albo wpisz datę." in r.text
    from app.db import SessionLocal
    from app.models import EmployeeDocument
    with SessionLocal() as db:
        docs = db.query(EmployeeDocument).order_by(EmployeeDocument.id).all()
        assert [d.kind for d in docs] == ["cv", "badania_okresowe", "bhp_okresowe"]
        assert docs[0].valid_until is None and docs[0].filename == "cv.pdf"
        cv_id = docs[0].id
    card = client.get(f"/pracownicy/{eid}").text
    assert "kończy się" in card and "ważny" in card and "cv.pdf" in card
    assert client.get(f"/pracownicy/{eid}/dokumenty/{cv_id}").content == b"%PDF-1.4 cv"
    lst = client.get("/pracownicy").text
    assert "Badania lekarskie okresowe" in lst  # znacznik terminu na liscie
    assert "Dokument" in client.get("/").text  # Start: kafelek "Czeka na Ciebie"
    # pracownik: terminy widzi, plikow nie
    emp = _login_employee(client, eid)
    moj = emp.get("/moj").text
    assert "Moje terminy" in moj and soon.strftime("%d.%m.%Y") in moj and "cv.pdf" not in moj
    assert emp.get(f"/pracownicy/{eid}/dokumenty/{cv_id}").status_code == 403
    # nowsze badania zastepuja stare: termin w panelu to najnowszy
    client.post(f"/pracownicy/{eid}/dokumenty", data={"kind": "badania_okresowe", "valid_until": later.isoformat()})
    moj = emp.get("/moj").text
    assert soon.strftime("%d.%m.%Y") not in moj and "zastąpiony" in client.get(f"/pracownicy/{eid}").text
    # zmiana daty i usuniecie
    client.post(f"/pracownicy/{eid}/dokumenty/{cv_id}/edytuj", data={"title": "CV 2026", "note": "z rekrutacji"})
    client.post(f"/pracownicy/{eid}/dokumenty/{cv_id}/usun")
    with SessionLocal() as db:
        assert db.get(EmployeeDocument, cv_id) is None


def test_employee_documents_isolated_between_companies(client):
    _enable()
    eid = _new(client)
    client.post(f"/pracownicy/{eid}/dokumenty", data={"kind": "cv"}, files={"file": ("cv.pdf", b"%PDF-1.4", "application/pdf")})
    from app.db import SessionLocal
    from app.models import Company, Employee, EmployeeDocument
    with SessionLocal() as db:
        did = db.query(EmployeeDocument).one().id
        other = Company(name="Obca Sp. z o.o.", short_name="OBCA", nip="1234563218")
        db.add(other)
        db.flush()
        e2 = Employee(company_id=other.id, first_name="Obcy", last_name="X")
        db.add(e2)
        db.commit()
        e2id = e2.id
    # cudzy pracownik / cudzy dokument przez innego pracownika: 404
    assert client.get(f"/pracownicy/{e2id}/dokumenty/{did}").status_code == 404
    assert client.post(f"/pracownicy/{e2id}/dokumenty", data={"kind": "cv", "issued_on": "2026-01-01"}).status_code == 404


def test_employee_confirms_closed_month_with_signature(client):
    """Wlasciciel 5.12: pracownik podpisuje liste godzin przez telefon."""
    import base64
    _enable()
    eid = _new(client)
    emp = _login_employee(client, eid)
    client.post(f"/pracownicy/{eid}/czas", data={"day": "2026-07-01", "start": "08:00", "end": "16:00",
                                                 "reason": "wpis szefa"})
    page = emp.get("/moj/czas?m=2026-07").text
    assert "potwierdzisz podpisem, gdy szef zamknie miesiąc" in page
    png = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 50).decode()
    emp.post("/moj/czas/potwierdz", data={"m": "2026-07", "signature": png, "zgoda": "1"})
    from app.db import SessionLocal
    from app.models import MonthConfirmation, Notification
    with SessionLocal() as db:
        assert db.query(MonthConfirmation).count() == 0  # miesiac otwarty: nie da sie
    client.post("/pracownicy/czas/zamknij", data={"m": "2026-07", "closed": "1"})
    with SessionLocal() as db:
        assert db.query(Notification).filter(Notification.title.like("Potwierdź godziny%")).count() == 1
    assert "Potwierdzam i podpisuję" in emp.get("/moj/czas?m=2026-07").text
    emp.post("/moj/czas/potwierdz", data={"m": "2026-07", "signature": "", "zgoda": "1"})
    emp.post("/moj/czas/potwierdz", data={"m": "2026-07", "signature": "data:image/png;base64,AAAA", "zgoda": "1"})
    with SessionLocal() as db:
        assert db.query(MonthConfirmation).count() == 0  # bez podpisu albo zly podpis: nic
    emp.post("/moj/czas/potwierdz", data={"m": "2026-07", "signature": png, "zgoda": "1"})
    with SessionLocal() as db:
        c = db.query(MonthConfirmation).one()
        assert c.worked == 480 and c.signature.startswith(b"\x89PNG") and c.by_login == "jan@example.com"
        cid = c.id
    page = emp.get("/moj/czas?m=2026-07").text
    assert "potwierdzone" in page and f"/moj/czas/podpis/{cid}.png" in page
    assert emp.get(f"/moj/czas/podpis/{cid}.png").content.startswith(b"\x89PNG")
    assert "✓" in client.get("/pracownicy/czas?m=2026-07").text
    r = client.get(f"/pracownicy/{eid}/karta.pdf?m=2026-07")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    # inny pracownik nie zobaczy cudzego podpisu
    other = _new(client, first_name="Ewa", last_name="Nowak", email="ewa@example.com")
    emp2 = _login_employee(client, other, email="ewa@example.com")
    assert emp2.get(f"/moj/czas/podpis/{cid}.png").status_code == 404


def test_equivalent_system_in_month_view(client):
    _enable()
    eid = _new(client, work_system="rownowazny")
    for day, end in (("2026-07-01", "19:00"), ("2026-07-02", "15:00"), ("2026-07-03", "20:30")):
        client.post(f"/pracownicy/{eid}/czas", data={"day": day, "start": "07:00", "end": end, "reason": "test"})
    from app import pracownicy as P
    from app.db import SessionLocal
    with SessionLocal() as db:
        e = db.get(P.Employee, eid)
        assert e.work_system == "rownowazny"
        v = P.month_view(db, e, 2026, 7)
        days = {d["date"].day: d for d in v["days"]}
        assert days[1]["over"] == 0 and days[3]["over"] == 90  # 12 h w dniu bez nadgodzin, 13,5 h: 1,5 h ponad 12
        assert v["tot"]["over"] == 90  # wymiar lipca daleko, wiec nadgodziny miesieczne = tylko ponad 12 h
        e.work_system = "podstawowy"
        v2 = P.month_view(db, e, 2026, 7)
        assert v2["tot"]["over"] == 4 * 60 + 330  # podstawowy: 12 h -> 4 h, 13,5 h -> 5,5 h
    assert "Równoważny (art. 135 KP)" in client.get(f"/pracownicy/{eid}").text
    # zadaniowy = bez ewidencji godzin
    eid2 = _new(client, first_name="Ewa", work_system="zadaniowy")
    assert P.Employee and _employee(eid2).no_hours is True


def test_menu_counter_next_to_pracownicy(client):
    """Wlasciciel 5.12: "jesli wejdzie wniosek to musi byc on widoczny rowniez przy Pracownicy"."""
    import re
    _enable()
    eid = _new(client)
    emp = _login_employee(client, eid)
    menu = re.compile(r'href="/pracownicy"[^>]*>.*?</a>', re.S)
    assert "nav-n" not in menu.search(client.get("/faktury").text).group(0)
    emp.post("/moj/wnioski", data={"kind": "wypoczynkowy", "od": "2026-07-06", "do": "2026-07-07"})
    emp.post("/moj/poprawka", data={"day": "2026-07-01", "text": "byłem od 7"})
    item = menu.search(client.get("/faktury").text).group(0)
    from app import pracownicy as P
    from app.db import SessionLocal
    with SessionLocal() as db:
        n = P.pending_count(db, _employee(eid).company_id)
    assert n == 2 and 'class="mbadge nav nav-n"' in item and f">{n}</span>" in item
    # pracownik nie widzi pozycji Pracownicy ani licznika; po decyzji licznik znika
    assert "nav-n" not in emp.get("/moj").text
    from app.models import Absence, TimeCorrection
    with SessionLocal() as db:
        for a in db.query(Absence).filter_by(status="pending"):
            client.post(f"/pracownicy/wnioski/{a.id}/decyzja", data={"approve": "1", "answer": ""})
        for c in db.query(TimeCorrection).filter_by(status="open"):
            c.status = "done"
        db.commit()
    assert "nav-n" not in menu.search(client.get("/faktury").text).group(0)
    _enable(False)
    assert "nav-n" not in client.get("/faktury").text


def test_task_calendar_marks_holidays_and_days_off(client):
    """Wlasciciel 5.12: "w kalendarzu zaznaczac swieta i dni wolne od pracy" (glowny Kalendarz, kazda firma)."""
    import re
    page = client.get("/kalendarz?widok=miesiac&dzien=2026-12-10").text
    cell = re.search(r'<div class="cal-day[^"]*">\s*<a class="cal-num" href="\?widok=dzien&dzien=2026-12-25">.*?</div>',
                     page, re.S).group(0)
    assert " off" in cell and "Boże Narodzenie" in cell
    assert 'class="cal-hol"' in page and "Wigilia" in page
    sat = re.search(r'<div class="cal-day([^"]*)">\s*<a class="cal-num" href="\?widok=dzien&dzien=2026-12-12">', page)
    work = re.search(r'<div class="cal-day([^"]*)">\s*<a class="cal-num" href="\?widok=dzien&dzien=2026-12-10">', page)
    assert "off" in sat.group(1) and "off" not in work.group(1)
    week = client.get("/kalendarz?widok=tydzien&dzien=2026-11-11").text
    assert "Święto Niepodległości · dzień wolny od pracy" in week
    day = client.get("/kalendarz?widok=dzien&dzien=2026-11-12").text
    assert "dzień wolny od pracy" not in day


def test_leave_left_visible_on_list_card_requests_and_own_panel(client):
    """Wlasciciel 5.12: "w panelu pracownika i moim glownym powinno byc widoczne ile pracownikowi zostalo urlopu"."""
    _enable()
    eid = _new(client)
    emp = _login_employee(client, eid)
    year = dt.date.today().year
    mon = dt.date(year, 12, 14)
    while mon.weekday():
        mon += dt.timedelta(days=1)
    emp.post("/moj/wnioski", data={"kind": "wypoczynkowy", "od": mon.isoformat(),
                                   "do": (mon + dt.timedelta(days=1)).isoformat()})
    from app import pracownicy as P
    from app.db import SessionLocal
    with SessionLocal() as db:
        b = P.balance(db, db.get(P.Employee, eid), year)
    assert b["pending"] == 2
    left = f"<b>{b['left']}</b>"
    mine = emp.get("/moj").text
    top = mine[mine.index('class="prac-leftbar"'):]
    assert mine.index('class="prac-leftbar"') < mine.index('id="dzis"')  # na gorze panelu
    assert f"Urlop {year}: zostało" in top[:400] and left in top[:400] and "(2 czeka na decyzję szefa)" in top[:400]
    card = client.get(f"/pracownicy/{eid}").text
    assert f"urlop {year}: zostało" in card and left in card
    lst = client.get("/pracownicy").text
    assert f"Urlop {year}: zostało" in lst and left in lst and "2 czeka na decyzję" in lst
    req = client.get("/pracownicy/wnioski").text
    assert f"Urlop {year}: zostało {left} z {b['total']} dni" in req


def _workday_monday(year, month, day):
    d = dt.date(year, month, day)
    while d.weekday():
        d += dt.timedelta(days=1)
    return d


def test_leave_dates_changed_before_decision_by_employee_and_boss(client):
    """Wlasciciel 5.12: pracownik poprawia daty urlopu (na wniosek), szef moze je edytowac przed akceptacja."""
    _enable()
    eid = _new(client)
    emp = _login_employee(client, eid)
    year = dt.date.today().year + 1
    mon = _workday_monday(year, 3, 1)
    emp.post("/moj/wnioski", data={"kind": "wypoczynkowy", "od": mon.isoformat(), "do": (mon + dt.timedelta(days=1)).isoformat()})
    from app.db import SessionLocal
    from app.models import Absence, AbsenceChange, Notification
    with SessionLocal() as db:
        a = db.query(Absence).one()
    new = mon + dt.timedelta(days=7)
    r = emp.post(f"/moj/wnioski/{a.id}/daty", data={"od": new.isoformat(), "do": (new + dt.timedelta(days=2)).isoformat(),
                                                    "note": "inny tydzień"}, follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        a = db.get(Absence, a.id)
        assert (a.date_from, a.date_to, a.days, a.status) == (new, new + dt.timedelta(days=2), 3, "pending")
        ch = db.query(AbsenceChange).one()
        assert (ch.old_from, ch.new_from, ch.status, ch.note) == (mon, new, "done", "inny tydzień")
        assert db.query(Notification).filter(Notification.title.like("Zmiana dat wniosku%")).count() == 1
    assert "Zmiana dat: " in client.get("/pracownicy/wnioski").text
    # szef w czasie rozmowy skraca wniosek do 1 dnia, wniosek dalej czeka
    client.post(f"/pracownicy/wnioski/{a.id}/daty", data={"od": new.isoformat(), "do": new.isoformat()})
    with SessionLocal() as db:
        a = db.get(Absence, a.id)
        assert (a.date_to, a.days, a.status) == (new, 1, "pending") and db.query(AbsenceChange).count() == 2
        e_user = db.get(Absence, a.id).employee.user_id
        assert db.query(Notification).filter_by(user_id=e_user, title="Szef zmienił daty wniosku").count() == 1
    page = emp.get("/moj").text
    assert page.count("Zmiana dat: ") == 2 and "Zmień daty" in page
    # nakladanie sie z innym wpisem jest blokowane
    emp.post("/moj/wnioski", data={"kind": "wypoczynkowy", "od": mon.isoformat(), "do": mon.isoformat()})
    r = emp.post(f"/moj/wnioski/{a.id}/daty", data={"od": mon.isoformat(), "do": mon.isoformat()})
    with SessionLocal() as db:
        assert db.get(Absence, a.id).date_from == new
    # obcy wniosek: 404
    eid2 = _new(client, first_name="Ola", email="ola@example.com")
    emp2 = _login_employee(client, eid2, "ola@example.com")
    assert emp2.post(f"/moj/wnioski/{a.id}/daty", data={"od": new.isoformat()}).status_code == 404


def test_change_request_for_approved_leave(client):
    _enable()
    eid = _new(client)
    emp = _login_employee(client, eid)
    year = dt.date.today().year + 1
    mon = _workday_monday(year, 4, 1)
    emp.post("/moj/wnioski", data={"kind": "wypoczynkowy", "od": mon.isoformat(), "do": (mon + dt.timedelta(days=4)).isoformat()})
    from app import pracownicy as P
    from app.db import SessionLocal
    from app.models import Absence, AbsenceChange
    with SessionLocal() as db:
        a = db.query(Absence).one()
    client.post(f"/pracownicy/wnioski/{a.id}/decyzja", data={"approve": "1", "answer": ""})
    new = mon + dt.timedelta(days=14)
    emp.post(f"/moj/wnioski/{a.id}/daty", data={"od": new.isoformat(), "do": (new + dt.timedelta(days=1)).isoformat(),
                                               "note": "wesele kolegi"})
    with SessionLocal() as db:
        a = db.get(Absence, a.id)
        assert a.status == "approved" and a.date_from == mon and a.change_from == new  # do decyzji stare daty
        assert P.pending_count(db, a.company_id) == 1
        assert P.balance(db, a.employee, year)["used"] == 5
    w = client.get("/pracownicy/wnioski").text
    assert "Zgadzam się na nowe daty" in w and "wesele kolegi" in w
    assert "Zmiana dat" in client.get("/").text  # Start: Czeka na Ciebie
    assert "Wycofaj prośbę" in emp.get("/moj").text
    # druga prosba, gdy pierwsza czeka: blad
    emp.post(f"/moj/wnioski/{a.id}/daty", data={"od": mon.isoformat(), "do": mon.isoformat()})
    with SessionLocal() as db:
        assert db.get(Absence, a.id).change_from == new
    client.post(f"/pracownicy/wnioski/{a.id}/zmiana", data={"approve": "1", "answer": "ok"})
    with SessionLocal() as db:
        a = db.get(Absence, a.id)
        assert (a.date_from, a.days, a.change_from) == (new, 2, None) and a.status == "approved"
        assert P.balance(db, a.employee, year)["used"] == 2 and P.pending_count(db, a.company_id) == 0
    # odrzucona prosba: zostaja stare daty; wycofana: tez
    emp.post(f"/moj/wnioski/{a.id}/daty", data={"od": mon.isoformat(), "do": mon.isoformat()})
    client.post(f"/pracownicy/wnioski/{a.id}/zmiana", data={"approve": "0", "answer": "nie da się"})
    emp.post(f"/moj/wnioski/{a.id}/daty", data={"od": mon.isoformat(), "do": mon.isoformat()})
    emp.post(f"/moj/wnioski/{a.id}/daty/wycofaj")
    with SessionLocal() as db:
        a = db.get(Absence, a.id)
        assert a.date_from == new and a.change_from is None
        assert [c.status for c in db.query(AbsenceChange).order_by(AbsenceChange.id)] == ["done", "rejected", "cancelled"]
    card = client.get(f"/pracownicy/{eid}").text
    assert "Odrzucona zmiana dat" in card and "Wycofana prośba o zmianę dat" in card


def test_task_calendar_overlay_with_employee_absences(client):
    """Wlasciciel 5.12: w kalendarzu firmy "wyswietl kalendarz pracownika" jako nakladka do planowania prac."""
    assert 'id="cal-prac"' not in client.get("/kalendarz").text  # modul wylaczony: bez nakladki
    _enable()
    eid = _new(client)
    eid2 = _new(client, first_name="Ola", last_name="Nowak", email="ola@example.com")
    year = dt.date.today().year + 1
    mon = _workday_monday(year, 5, 4)
    client.post(f"/pracownicy/{eid}/nieobecnosc", data={"kind": "wypoczynkowy", "od": mon.isoformat(),
                                                         "do": (mon + dt.timedelta(days=6)).isoformat()})
    url = f"/kalendarz?widok=miesiac&dzien={mon.isoformat()}"
    page = client.get(url).text
    assert 'id="cal-prac"' in page and 'class="cal-abs' not in page  # domyslnie nie pokazuje
    page = client.get(url + "&prac=wszyscy").text
    assert page.count("Jan K.</a>") == 5  # pn-pt, bez weekendu
    assert "Ola N." not in page
    assert client.get(url).text.count("Jan K.</a>") == 5  # wybor zapamietany
    assert "Jan K.</a>" not in client.get(url + f"&prac={eid2}").text
    week = client.get(f"/kalendarz?widok=tydzien&dzien={mon.isoformat()}&prac={eid}").text
    assert "Nieobecni:" in week and "Jan K." in week
    assert ">wolne<" not in week and "brak zadań" in week  # "wolne" mylilo sie z dniem wolnym od pracy
    assert "Jan K." not in client.get(f"/kalendarz?widok=tydzien&dzien={mon.isoformat()}&prac=999999").text
    # pracownik nie ma kalendarza firmy
    emp = _login_employee(client, eid)
    assert emp.get("/kalendarz", follow_redirects=False).status_code in (302, 303, 403, 404)


def test_leave_calendar_is_month_grid_with_full_words(client):
    """Wlasciciel 5.12: kalendarz urlopow "malo czytelny jest w jednej linijce" -> siatka tygodni i pelne nazwy."""
    _enable()
    eid = _new(client, first_name="Krystian", last_name="Leper", email="k@example.com")
    client.post(f"/pracownicy/{eid}/nieobecnosc", data={"kind": "wypoczynkowy", "od": "2026-12-14", "do": "2026-12-16"})
    page = client.get("/pracownicy/kalendarz?m=2026-12").text
    assert 'class="card prac-month"' in page and 'class="card prac-cal"' not in page  # bez wiersza 31 dni
    assert page.count('class="pm-day') == 35  # 5 tygodni po 7 dni
    assert page.count("<span>Krystian Leper</span>") == 3  # pn-sr
    assert "Boże Narodzenie (1. dzień)" in page and "Urlop wypoczynkowy</td>" in page  # lista pelnymi slowami
    one = client.get(f"/pracownicy/kalendarz?m=2026-12&p={eid}").text
    assert one.count("<span>Urlop wypoczynkowy</span>") == 3
    assert "&amp;amp;" not in one and "&amp;amp;" not in client.get(f"/pracownicy/kalendarz/rok?r=2026&p={eid}").text
    # legenda tylko z rodzajami, ktore sa w miesiacu
    assert "Krwiodawstwo" not in page.split('class="prac-legend"')[1]


def test_staff_pages_fit_window_on_phone_and_with_bigger_letters(tmp_path):
    """Zasada wlasciciela 5.12: kazda tabela miesci sie w szerokosci okna (telefon, 1024 px, litery +30%).
    Panel testowy: zestawienie roku 668 px w karcie 352 px, historia wnioskow i czas pracy szersze niz telefon."""
    import pytest
    from tests.test_list_width import _node_playwright
    if not _node_playwright():
        pytest.skip("brak node + playwright")
    import json
    import os
    import socket
    import subprocess
    import sys
    import time
    from pathlib import Path

    import httpx
    root = Path(__file__).parent.parent
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path / 'w.db'}", ADMIN_PASSWORD="test-haslo")
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)], cwd=root, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                httpx.get(base + "/login", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.2)
        c = httpx.Client(base_url=base)
        c.post("/login", data={"login": "admin", "password": "test-haslo"})
        import sqlite3
        db = sqlite3.connect(tmp_path / "w.db")
        db.execute("update organisations set features='pracownicy'")
        db.commit()
        db.close()
        ids = []
        for fn, ln in (("Krystian", "Leper-Wiśniewski"), ("Ola", "Nowak"), ("Piotr", "Kowalczyk")):
            r = c.post("/pracownicy/nowy", data={"first_name": fn, "last_name": ln, "position": "Monter instalacji",
                                                 "email": f"{fn.lower()}@example.com", "contract_kind": "praca",
                                                 "contract_from": "2020-01-01", "fte": "1", "daily_hours": "8",
                                                 "prior_years": "0", "prior_rest": "0"})
            assert r.status_code == 303, r.text[-300:]
            ids.append(int(r.headers["location"].rsplit("/", 1)[1]))
        for eid, kind, od, do in ((ids[0], "okolicznosciowy", "2026-12-07", "2026-12-07"),
                                  (ids[0], "wypoczynkowy", "2026-12-14", "2026-12-16"),
                                  (ids[1], "l4", "2026-12-09", "2026-12-11"),
                                  (ids[2], "na_zadanie", "2026-12-02", "2026-12-02"),
                                  (ids[2], "opieka_dziecko", "2026-12-03", "2026-12-03")):
            c.post(f"/pracownicy/{eid}/nieobecnosc", data={"kind": kind, "od": od, "do": do, "comment": "test"})
        urls = ["/pracownicy", "/pracownicy/wnioski", "/pracownicy/czas?m=2026-12", f"/pracownicy/{ids[0]}",
                f"/pracownicy/{ids[0]}/czas?m=2026-12", "/pracownicy/ustawienia", "/pracownicy/kalendarz?m=2026-12",
                "/pracownicy/kalendarz/rok?r=2026", f"/pracownicy/kalendarz/rok?r=2026&p={ids[0]}",
                "/kalendarz?widok=miesiac&dzien=2026-12-10&prac=wszyscy", "/kalendarz?widok=tydzien&dzien=2026-12-14"]
        res = subprocess.run(["node", str(root / "tests" / "js" / "prac_width.js"), base, "test-haslo", *urls],
                             cwd=root / "tests" / "js", capture_output=True, text=True, timeout=240)
        assert res.returncode == 0, res.stderr
        out = json.loads(res.stdout)
        assert not out["errors"], out
        assert not out["over"], out["over"]
    finally:
        srv.terminate()
        srv.wait(10)
