"""Recepcja → Wiadomosci (wlasciciel 5.12.2026): automatyczne wiadomosci do klientek: e-mail i SMS, przed i po
wizycie, po umowieniu; edycja tresci, komu, wl./wyl.; raz na wizyte; izolacja firm. Nic nie wychodzi naprawde."""
import datetime as dt

import pytest

from tests.test_sms import _appointment, _at, _sms_setup, _wizyty, fake, sygnavo_key  # noqa: F401


@pytest.fixture()
def mails(monkeypatch):
    from app.mail import service
    sent = []

    def fake_send(db, acc, to, subject, body, **kw):
        sent.append(dict(acc=acc.email, to=to, subject=subject, body=body, html=kw.get("body_html", "")))
    monkeypatch.setattr(service, "send", fake_send)
    return sent


def _mailbox(company_id=1, email="recepcja@salon.pl"):
    from app.db import SessionLocal
    from app.models import MailAccount
    with SessionLocal() as db:
        db.add(MailAccount(company_id=company_id, email=email, display_name="Salon"))
        db.commit()


def _rules():
    from app.db import SessionLocal
    from app.models import AppointmentMessageRule
    with SessionLocal() as db:
        return {r.name: r.id for r in db.query(AppointmentMessageRule).filter_by(company_id=1)}


def _email(cid_phone_start, email="klientka@example.com"):
    from app.db import SessionLocal
    from app.models import Appointment
    with SessionLocal() as db:
        a = db.get(Appointment, cid_phone_start)
        a.contractor.email = email
        db.commit()


def _run(now):
    from app import appt_messages
    from app.db import SessionLocal
    with SessionLocal() as db:
        return appt_messages.run(db, now)


def test_defaults_are_off_and_page_works(client, mails):
    _wizyty()
    page = client.get("/wizyty/wiadomosci").text
    assert "Wiadomości do klientek" in page and "Przypomnienie o wizycie (e-mail)" in page
    assert "Podziękowanie za wizytę" in page and "Potwierdzenie umówienia wizyty" in page
    assert 'aria-checked="true"' not in page  # wszystko wylaczone
    assert "E-maile nie wyjdą" in page  # brak skrzynki
    assert 'href="/wizyty/wiadomosci"' in client.get("/wizyty").text  # zakladka w Recepcji
    aid = _appointment(dt.datetime(2026, 12, 8, 9, 30))
    _email(aid)
    _mailbox()
    assert _run(dt.datetime(2026, 12, 7, 10, 0)) == 0 and mails == []  # nic nie wlaczone: nic nie wychodzi


def test_reminder_before_once_with_tags(client, mails):
    _wizyty()
    _mailbox()
    client.get("/wizyty/wiadomosci")
    rid = _rules()["Przypomnienie o wizycie (e-mail)"]
    soon = _appointment(dt.datetime(2026, 12, 8, 9, 30))
    _email(soon)
    later = _appointment(dt.datetime(2026, 12, 9, 12, 0))
    _email(later)
    no_mail = _appointment(dt.datetime(2026, 12, 8, 9, 45))
    r = client.post(f"/wizyty/wiadomosci/{rid}/wlacz", data={"on": "1"}, headers={"Accept": "application/json"})
    assert r.json()["on"] is True
    assert _run(dt.datetime(2026, 12, 7, 21, 30)) == 0  # noc: nic
    assert _run(dt.datetime(2026, 12, 7, 10, 0)) == 1
    assert _run(dt.datetime(2026, 12, 7, 10, 5)) == 0  # drugi raz nie
    m = mails[0]
    assert m["to"] == "klientka@example.com" and m["acc"] == "recepcja@salon.pl"
    assert m["subject"].startswith("Przypomnienie: wizyta 08.12 o 09:30")
    assert "Dzień dobry Klientka," in m["body"] and "wtorek 08.12" in m["body"] and "{" not in m["body"]
    page = client.get("/wizyty/wiadomosci").text
    assert "wysłana" in page and "Klientka nie ma e-maila." in page  # pominieta wizyta bez e-maila widoczna
    from app.db import SessionLocal
    from app.models import AppointmentMessage
    with SessionLocal() as db:
        rows = {x.appointment_id: x.status for x in db.query(AppointmentMessage)}
    assert rows == {soon: "sent", no_mail: "skipped"} and later not in rows


def test_after_visit_only_after_switch_on_and_not_cancelled(client, mails, monkeypatch):
    _wizyty()
    _mailbox()
    client.get("/wizyty/wiadomosci")
    rid = _rules()["Podziękowanie za wizytę"]
    old = _appointment(dt.datetime(2026, 12, 7, 8, 0))  # skonczyla sie przed wlaczeniem: bez podziekowania
    _email(old)
    _at(monkeypatch, dt.datetime(2026, 12, 7, 12, 0))
    client.post(f"/wizyty/wiadomosci/{rid}/wlacz", data={"on": "1"})
    ok = _appointment(dt.datetime(2026, 12, 7, 13, 0))
    _email(ok, "ok@example.com")
    for status in ("cancelled", "no_show"):
        _email(_appointment(dt.datetime(2026, 12, 7, 13, 0), status), f"{status}@example.com")
    assert _run(dt.datetime(2026, 12, 7, 16, 30)) == 0  # koniec 14:00 + 3 h = 17:00
    assert _run(dt.datetime(2026, 12, 7, 17, 5)) == 1
    assert [m["to"] for m in mails] == ["ok@example.com"] and mails[0]["subject"].startswith("Dziękujemy za wizytę")


def test_booked_message_only_for_new_visits(client, mails):
    _wizyty()
    _mailbox()
    client.get("/wizyty/wiadomosci")
    rid = _rules()["Potwierdzenie umówienia wizyty"]
    before = _appointment(dt.datetime(2026, 12, 9, 10, 0))
    _email(before)
    client.post(f"/wizyty/wiadomosci/{rid}/wlacz", data={"on": "1"})
    new = _appointment(dt.datetime(2026, 12, 9, 12, 0))
    _email(new, "nowa@example.com")
    assert _run(dt.datetime(2026, 12, 7, 10, 0)) == 1
    assert mails[0]["to"] == "nowa@example.com" and mails[0]["subject"].startswith("Potwierdzenie wizyty 09.12 o 12:00")


def test_edit_rule_who_and_validation(client, mails):
    from app.db import SessionLocal
    from app.models import AppointmentMessageRule, Resource
    _wizyty()
    _mailbox()
    client.get("/wizyty/wiadomosci")
    with SessionLocal() as db:
        anna = Resource(company_id=1, kind="person", name="Anna", color="#000000", hours="")
        ewa = Resource(company_id=1, kind="person", name="Ewa", color="#000000", hours="")
        db.add_all([anna, ewa])
        db.commit()
        anna_id, ewa_id = anna.id, ewa.id
    rid = _rules()["Przypomnienie o wizycie (e-mail)"]
    page = client.get(f"/wizyty/wiadomosci/{rid}").text
    assert "← Wróć" in page or "Wróć" in page
    assert "Podgląd" in page and "{imie}" in page and "Wyślij próbną" in page
    r = client.post(f"/wizyty/wiadomosci/{rid}", data={"name": "", "channel": "email", "trigger": "before",
                                                       "hours": "24", "subject": "x", "body": "y"})
    assert "Wpisz nazwę" in r.text
    r = client.post(f"/wizyty/wiadomosci/{rid}", data={"name": "Dzień przed u Anny", "channel": "email",
                                                       "trigger": "before", "hours": "48", "staff_id": str(anna_id),
                                                       "subject": "Hej {imie}", "body": "Do jutra {godzina}"},
                    follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        x = db.get(AppointmentMessageRule, rid)
        assert (x.name, x.hours, x.staff_id, x.active) == ("Dzień przed u Anny", 48, anna_id, False)
    client.post(f"/wizyty/wiadomosci/{rid}/wlacz", data={"on": "1"})
    a1 = _appointment(dt.datetime(2026, 12, 8, 9, 0))
    a2 = _appointment(dt.datetime(2026, 12, 8, 10, 0))
    with SessionLocal() as db:
        from app.models import Appointment
        db.get(Appointment, a1).staff_id = anna_id
        db.get(Appointment, a2).staff_id = ewa_id
        db.commit()
    _email(a1, "a1@example.com")
    _email(a2, "a2@example.com")
    assert _run(dt.datetime(2026, 12, 7, 10, 0)) == 1
    assert mails[0]["to"] == "a1@example.com" and mails[0]["subject"] == "Hej Klientka"
    # nowa wiadomosc, usuniecie
    r = client.post("/wizyty/wiadomosci/nowa", data={"name": "Urodziny", "channel": "sms", "trigger": "after",
                                                     "hours": "24", "subject": "", "body": "Dziekujemy {imie}"},
                    follow_redirects=False)
    assert r.status_code == 303 and "Urodziny" in _rules()
    nid = _rules()["Urodziny"]
    client.post(f"/wizyty/wiadomosci/{nid}/usun")
    assert "Urodziny" not in _rules()


def test_sms_rule_and_old_sms_reminder_moves_here(client, fake, sygnavo_key, monkeypatch):
    from app import sms_reminders
    from app.db import SessionLocal
    from app.models import SmsMessage
    sent = []
    fake.on("/sender/singlemessage/send", lambda m, u, kw: sent.append(kw["json"]) or {"id": f"w{len(sent)}"})
    _wizyty()
    _sms_setup(client, remind_form="1", remind="1", remind_hours="24", remind_text="Wizyta {data} {godzina}")
    page = client.get("/wizyty/wiadomosci").text  # zasady powstaja: SMS przejmuje dawne ustawienia
    assert 'aria-checked="true"' in page
    rid = _rules()["Przypomnienie o wizycie (SMS)"]
    html = client.get("/ustawienia/sms").text
    assert "Recepcja → Wiadomości" in html and 'name="remind_text"' not in html
    aid = _appointment(dt.datetime(2026, 12, 8, 9, 30))
    now = dt.datetime(2026, 12, 7, 10, 0)
    _at(monkeypatch, now)
    with SessionLocal() as db:
        assert sms_reminders.run(db) == 0  # dawny mechanizm nie wysyla drugi raz
    assert _run(now) == 1 and _run(now) == 0
    assert sent[0]["content"] == "Wizyta 08.12 09:30"
    with SessionLocal() as db:
        assert db.query(SmsMessage).filter_by(appointment_id=aid).count() == 1
    assert rid


def test_test_message_and_isolation(client, mails):
    from app.db import SessionLocal
    from app.models import AppointmentMessageRule, Company, Organisation
    _wizyty()
    _mailbox()
    client.get("/wizyty/wiadomosci")
    rid = _rules()["Podziękowanie za wizytę"]
    r = client.post(f"/wizyty/wiadomosci/{rid}/probna", data={"to": "ja@salon.pl"})
    assert "Wysłano wiadomość próbną do ja@salon.pl" in r.text
    assert mails[-1]["subject"].startswith("[Próbna] Dziękujemy za wizytę") and "Anna" in mails[-1]["body"]
    with SessionLocal() as db:
        org = Organisation(name="Obca5", plan="wewnetrzny", status="active", features="wizyty")
        db.add(org)
        db.flush()
        co = Company(name="Obcy5", short_name="Obcy5", nip="5555500000", organisation_id=org.id)
        db.add(co)
        db.flush()
        x = AppointmentMessageRule(company_id=co.id, name="TAJNA wiadomość", channel="email", trigger="before",
                                   hours=24, subject="s", body="b", active=False)
        db.add(x)
        db.commit()
        xid = x.id
    assert "TAJNA" not in client.get("/wizyty/wiadomosci").text
    assert client.get(f"/wizyty/wiadomosci/{xid}").status_code == 404
    assert client.post(f"/wizyty/wiadomosci/{xid}/wlacz", data={"on": "1"}).status_code == 404
    assert client.post(f"/wizyty/wiadomosci/{xid}/probna", data={"to": "x@y.pl"}).status_code == 404
    assert client.post(f"/wizyty/wiadomosci/{xid}/usun").status_code == 404
    with SessionLocal() as db:
        assert db.get(AppointmentMessageRule, xid).active is False


def test_client_confirms_or_cancels_from_link(client, mails, monkeypatch):
    """Wlasciciel 5.12: klientka potwierdza albo odwoluje wizyte z linku w przypomnieniu; status widac w Recepcji."""
    from app import appt_messages
    from app.db import SessionLocal
    from app.models import Appointment
    _wizyty()
    _mailbox()
    client.get("/wizyty/wiadomosci")
    rid = _rules()["Przypomnienie o wizycie (e-mail)"]
    a1 = _appointment(dt.datetime(2026, 12, 8, 9, 30))
    a2 = _appointment(dt.datetime(2026, 12, 8, 11, 0))
    _email(a1)
    client.post(f"/wizyty/wiadomosci/{rid}/wlacz", data={"on": "1"})
    assert _run(dt.datetime(2026, 12, 7, 10, 0)) == 1
    with SessionLocal() as db:
        t1, t2 = appt_messages.token(db.get(Appointment, a1)), appt_messages.token(db.get(Appointment, a2))
    assert f"/wizyta/{t1}" in mails[0]["body"]
    _at(monkeypatch, dt.datetime(2026, 12, 7, 12, 0))
    client.get("/logout")  # klientka nie jest zalogowana
    page = client.get(f"/wizyta/{t1}").text
    assert "Potwierdzam wizytę" in page and "08.12.2026" in page
    assert "wizyta jest potwierdzona" in client.post(f"/wizyta/{t1}", data={"action": "potwierdz"}).text
    assert "została odwołana" in client.post(f"/wizyta/{t2}", data={"action": "odwolaj"}).text
    with SessionLocal() as db:
        assert db.get(Appointment, a1).status == "confirmed"
        x = db.get(Appointment, a2)
        assert x.status == "cancelled" and "Odwołana przez klientkę" in x.notes
    # zly podpis / obca wizyta: 404, nic sie nie zmienia
    assert client.get(f"/wizyta/{a1}-zlypodpis").status_code == 404
    assert client.post(f"/wizyta/{a2}-{t1.split('-')[1]}", data={"action": "potwierdz"}).status_code == 404
    # po terminie: nie da sie odwolac
    _at(monkeypatch, dt.datetime(2026, 12, 8, 12, 0))
    client.post(f"/wizyta/{t1}", data={"action": "odwolaj"})
    with SessionLocal() as db:
        assert db.get(Appointment, a1).status == "confirmed"
