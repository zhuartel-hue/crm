"""SMS (INTEGRACJA SMS, wlasciciel 4.12.2026): dostawca za jednym ustawieniem, JustSend REST v3, panel testowy bez
wysylki, status doreczenia w tle, izolacja firm. Zapytania HTTP podmienione: zaden SMS nie wychodzi."""
import httpx
import pytest

from tests.test_integrations import FakeHttp, _new


@pytest.fixture()
def fake(monkeypatch):
    from app.integrations import http
    f = FakeHttp()
    monkeypatch.setattr(http, "request", f)
    return f


@pytest.fixture()
def sygnavo_key(monkeypatch):
    from app import config
    monkeypatch.setattr(config, "JUSTSEND_APP_KEY", "klucz-sygnavo-123")
    monkeypatch.setattr(config, "SMS_PROVIDER", "justsend")
    monkeypatch.setattr(config, "TEST_PANEL", False)


def _contractor(client, name="SMS Klient"):
    from app.db import SessionLocal
    from app.models import Contractor
    client.post("/kontrahenci/nowy", data={"name": name, "is_company": "1", "phone": "600 100 200", "country": "PL",
                                          "customer_type": "CUSTOMER"}, follow_redirects=False)
    with SessionLocal() as db:
        return db.query(Contractor).filter_by(name=name).one().id


def _sms_setup(client, **data):
    iid = _new(client, "sms")
    r = client.post(f"/ustawienia/integracje/{iid}/klucze", data={"mode": "sygnavo", "sender": "Salon Anna", **data})
    assert r.status_code == 200
    return iid, r.text


def _last_sms():
    from app.db import SessionLocal
    from app.models import SmsMessage
    with SessionLocal() as db:
        x = db.query(SmsMessage).order_by(SmsMessage.id.desc()).first()
        db.expunge(x)
        return x


def test_parts_and_sender():
    from app import sms
    assert sms.parts("a" * 160) == 1 and sms.parts("a" * 161) == 2 and sms.parts("a" * 306) == 2
    assert sms.parts("ą" * 70) == 1 and sms.parts("ą" * 71) == 2  # polskie litery: 70 znakow
    assert sms.parts("[" * 80) == 1 and sms.parts("[" * 81) == 2  # znaki rozszerzone licza sie podwojnie
    assert sms.normalize_sender("Łódź Spa") == "Lodz Spa"
    for bad in ("", "12345", "Bardzo dluga nazwa"):
        with pytest.raises(ValueError):
            sms.normalize_sender(bad)


def test_without_setup_sms_waits_as_before(client, fake):
    cid = _contractor(client)
    r = client.post(f"/kontrahenci/{cid}/sms", data={"phone": "600100200", "body": "Dzień dobry"})
    assert "Wyśle się po podłączeniu bramki SMS" in r.text and "Włącz SMS w Integracjach" in r.text
    assert _last_sms().status == "waiting" and fake.calls == []


def test_sygnavo_account_sends_via_justsend_and_polls_status(client, fake, sygnavo_key):
    from app import sms
    from app.db import SessionLocal
    seen = {}

    def send(method, url, kw):
        seen.update(kw)
        return {"id": "abc-123"}
    fake.on("/sender/singlemessage/send", send)
    iid, page = _sms_setup(client)
    assert "SMS-y wychodzą z konta Sygnavo" in page
    cid = _contractor(client)
    r = client.post(f"/kontrahenci/{cid}/sms", data={"phone": "600 100 200", "body": "Przypominamy o wizycie"})
    assert "Wysłano SMS." in r.text
    assert seen["headers"]["App-Key"] == "klucz-sygnavo-123"
    assert seen["json"] == {"sender": "Salon Anna", "msisdn": "48600100200", "bulkVariant": "FULL",
                            "content": "Przypominamy o wizycie"}
    x = _last_sms()
    assert x.status == "sent" and x.provider_ref == "justsend:abc-123" and x.sent_at
    # status doreczenia w tle
    fake.on("/sender/singlemessage/abc-123", lambda m, u, kw: {"id": "abc-123", "acknowledgeStatus": "DELIVERED",
                                                                "deliveryDate": "2026-12-04T18:00:03Z"})
    with SessionLocal() as db:
        assert sms.poll_statuses(db) == 1
    assert _last_sms().status == "delivered"
    assert "doręczony" in client.get(f"/kontrahenci/{cid}").text


def test_provider_error_is_shown_not_hidden(client, fake, sygnavo_key):
    fake.on("/sender/singlemessage/send", lambda m, u, kw: (402, {"errorCode": "INSUFFICIENT_FUNDS"}))
    _sms_setup(client)
    cid = _contractor(client)
    r = client.post(f"/kontrahenci/{cid}/sms", data={"phone": "600100200", "body": "x"})
    assert "SMS nie został wysłany: Brak środków na koncie SMS." in r.text
    x = _last_sms()
    assert x.status == "error" and "Brak środków" in x.error


def test_rate_limit_is_retried(client, fake, sygnavo_key, monkeypatch):
    from app import net
    monkeypatch.setattr(net.time, "sleep", lambda s: None)
    n = {"i": 0}

    def send(method, url, kw):
        n["i"] += 1
        return (429, {"errorCode": "SMS_RATE_LIMIT_EXCEEDED"}) if n["i"] == 1 else {"id": "r-2"}
    from app.integrations import http
    real = fake

    def via_net(method, url, **kw):  # przepuszczamy przez wspolne ponawianie (net.send) jak prawdziwe http.request
        return net.send(method, lambda: real(method, url, **kw))
    monkeypatch.setattr(http, "request", via_net)
    fake.on("/sender/singlemessage/send", send)
    _sms_setup(client)
    cid = _contractor(client)
    assert "Wysłano SMS." in client.post(f"/kontrahenci/{cid}/sms", data={"phone": "600100200", "body": "x"}).text
    assert n["i"] == 2 and _last_sms().provider_ref == "justsend:r-2"


def test_sygnavo_mode_without_server_key_waits(client, fake, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "JUSTSEND_APP_KEY", "")
    monkeypatch.setattr(config, "TEST_PANEL", False)
    _, page = _sms_setup(client)
    assert "Konto SMS Sygnavo jest jeszcze w przygotowaniu" in page
    cid = _contractor(client)
    client.post(f"/kontrahenci/{cid}/sms", data={"phone": "600100200", "body": "x"})
    assert _last_sms().status == "waiting" and fake.calls == []


def test_own_key_mode_checks_balance_and_uses_client_key(client, fake, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "TEST_PANEL", False)
    monkeypatch.setattr(config, "JUSTSEND_APP_KEY", "klucz-sygnavo-123")
    fake.on("/payment/account/summary", lambda m, u, kw: {"id": 1, "accountBalance": 5000})
    seen = {}
    fake.on("/sender/singlemessage/send", lambda m, u, kw: seen.update(kw) or {"id": "own-1"})
    iid, page = _sms_setup(client, mode="own", app_key="klucz-klienta-999")
    assert "Konto JustSend odpowiada" in page
    view = client.get(f"/ustawienia/integracje/{iid}").text
    assert "klucz-klienta-999" not in view and "(zapisany kluc…999)" in view and "5000 pkt" in view
    cid = _contractor(client)
    client.post(f"/kontrahenci/{cid}/sms", data={"phone": "600100200", "body": "x"})
    assert seen["headers"]["App-Key"] == "klucz-klienta-999"
    # zly klucz: komunikat, bez zapisu jako dzialajacy
    fake.on("/payment/account/summary", lambda m, u, kw: (401, {"errorCode": "INVALID_APP_KEY"}))
    r = client.post(f"/ustawienia/integracje/{iid}/klucze", data={"mode": "own", "sender": "Salon", "app_key": "zly"})
    assert "odrzucił klucz App-Key" in r.text


def test_test_panel_never_sends(client, fake, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "TEST_PANEL", True)
    iid, _ = _sms_setup(client)
    r = client.post(f"/ustawienia/integracje/{iid}/sms-test", data={"phone": "600100200"})
    assert "Panel testowy: testowy SMS zapisany, ale naprawdę nie wyszedł." in r.text
    assert "wysłany (test)" in r.text and fake.calls == []
    cid = _contractor(client)
    r = client.post(f"/kontrahenci/{cid}/sms", data={"phone": "600100200", "body": "x"})
    assert "naprawdę nie wyszedł" in r.text and fake.calls == []


def test_one_sms_setting_per_firm_and_isolation(client, fake, sygnavo_key):
    iid, _ = _sms_setup(client)
    assert _new(client, "sms") == iid  # drugi klik "+ SMS" otwiera te same ustawienia
    client.post("/firma/2")
    assert client.get(f"/ustawienia/integracje/{iid}").status_code == 404
    assert client.post(f"/ustawienia/integracje/{iid}/sms-test", data={"phone": "600100200"}).status_code == 404
    # firma 2 bez ustawien SMS: jej SMS czeka, nie idzie z konta firmy 1
    cid = _contractor(client, "Klient firmy 2")
    client.post(f"/kontrahenci/{cid}/sms", data={"phone": "600100200", "body": "x"})
    assert _last_sms().status == "waiting" and fake.calls == []
    client.post("/firma/1")


def test_settings_page_has_back_button_and_guide(client, fake, sygnavo_key):
    iid, _ = _sms_setup(client)
    html = client.get(f"/ustawienia/integracje/{iid}").text
    assert "← Integracje" in html and "Testowy SMS na Twój numer" in html and "justsend.pl/register" in html
    assert "Jeszcze nie wysłano" in html or "Test SMS" in html


# --- przypomnienia o wizytach ----------------------------------------------------------------------------------


def _wizyty(on=True):
    from app.db import SessionLocal
    from app.models import Organisation
    with SessionLocal() as db:
        for o in db.query(Organisation).all():
            o.features = "wizyty" if on else ""
        db.commit()


def _appointment(start, status="planned", phone="600 100 200", company_id=1):
    import datetime as dt

    from app.db import SessionLocal
    from app.models import Appointment, Contractor
    with SessionLocal() as db:
        c = Contractor(company_id=company_id, name=f"Klientka {start:%H%M}{status}", is_company=False, phone=phone)
        db.add(c)
        db.flush()
        a = Appointment(company_id=company_id, contractor_id=c.id, start_at=start,
                        end_at=start + dt.timedelta(hours=1), status=status)
        db.add(a)
        db.commit()
        return a.id


def _at(monkeypatch, when):
    from app import clock
    monkeypatch.setattr(clock, "now_local", lambda: when)


def test_visit_reminders_once_in_window_and_hours(client, fake, sygnavo_key, monkeypatch):
    import datetime as dt

    from app import sms_reminders
    from app.db import SessionLocal
    from app.models import SmsMessage
    sent = []
    fake.on("/sender/singlemessage/send", lambda m, u, kw: sent.append(kw["json"]) or {"id": f"w{len(sent)}"})
    _wizyty()
    iid, _ = _sms_setup(client, remind_form="1", remind="1", remind_hours="24")
    now = dt.datetime(2026, 12, 7, 10, 0)
    _at(monkeypatch, now)
    soon = _appointment(dt.datetime(2026, 12, 8, 9, 30))       # za 23,5 h: tak
    _appointment(dt.datetime(2026, 12, 8, 11, 0))              # za 25 h: jeszcze nie
    _appointment(dt.datetime(2026, 12, 7, 15, 0), "cancelled")  # odwolana: nie
    _appointment(dt.datetime(2026, 12, 7, 16, 0), phone="")     # bez telefonu: nie
    _appointment(dt.datetime(2026, 12, 7, 9, 0))               # juz minela: nie
    with SessionLocal() as db:
        assert sms_reminders.run(db) == 1
        assert sms_reminders.run(db) == 0  # drugi raz nie przypomina
        x = db.query(SmsMessage).filter_by(appointment_id=soon).one()
        assert x.status == "sent" and x.created_by == "przypomnienie o wizycie"
    assert sent[0]["content"].startswith("Przypominamy o wizycie 08.12 o 09:30 w ")
    assert sent[0]["msisdn"] == "48600100200"
    from app import sms
    assert sms.parts(sms_reminders.DEFAULT_TEXT) == 1  # domyslna tresc bez polskich liter: 1 SMS


def test_visit_reminders_respect_quiet_hours_switch_and_module(client, fake, sygnavo_key, monkeypatch):
    import datetime as dt

    from app import sms_reminders
    from app.db import SessionLocal
    fake.on("/sender/singlemessage/send", lambda m, u, kw: {"id": "x"})
    _wizyty()
    _sms_setup(client, remind_form="1", remind="1", remind_hours="24")
    _appointment(dt.datetime(2026, 12, 8, 9, 30))
    _at(monkeypatch, dt.datetime(2026, 12, 7, 21, 30))  # noc: nic
    with SessionLocal() as db:
        assert sms_reminders.run(db) == 0
    _wizyty(False)  # bez modulu Wizyty: nic
    _at(monkeypatch, dt.datetime(2026, 12, 7, 10, 0))
    with SessionLocal() as db:
        assert sms_reminders.run(db) == 0
    assert fake.calls == []


def test_visit_reminders_off_by_default_and_settings_visible_only_with_module(client, fake, sygnavo_key, monkeypatch):
    import datetime as dt

    from app import sms_reminders
    from app.db import SessionLocal
    _wizyty(False)
    iid, _ = _sms_setup(client)
    assert "Przypomnienia o wizytach" not in client.get(f"/ustawienia/integracje/{iid}").text
    _wizyty()
    html = client.get(f"/ustawienia/integracje/{iid}").text
    assert "Przypomnienia o wizytach" in html and "24 godz. przed wizytą" in html and "to 1 SMS." in html
    _appointment(dt.datetime(2026, 12, 8, 9, 30))
    _at(monkeypatch, dt.datetime(2026, 12, 7, 10, 0))
    with SessionLocal() as db:
        assert sms_reminders.run(db) == 0  # przypomnienia wylaczone, dopoki firma ich nie wlaczy
    assert fake.calls == []
    # zapis wlasnej tresci
    client.post(f"/ustawienia/integracje/{iid}/klucze", data={"mode": "sygnavo", "sender": "Salon", "remind_form": "1",
                                                              "remind": "1", "remind_hours": "2",
                                                              "remind_text": "Wizyta {data} {godzina}, {usluga}"})
    html = client.get(f"/ustawienia/integracje/{iid}").text
    assert "Wizyta {data} {godzina}, {usluga}" in html and 'value="2" selected' in html
