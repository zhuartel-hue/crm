"""Panel Sygnavo (/operator): plany i moduly per organizacja, widoczne tylko dla wlasciciela Sygnavo."""
import re

import sqlalchemy as sa
from fastapi.testclient import TestClient

from tests.test_users import _login, _second_org


def _orgs(db):
    from app.models import Organisation

    return db.query(Organisation).order_by(Organisation.id).all()


def test_plan_modules():
    from app import features
    from app.models import Organisation

    start, firma, handel, wew = (Organisation(name=p, plan=p, features="") for p in ("start", "firma", "handel", "wewnetrzny"))
    assert not features.enabled(start, "oferty") and not features.enabled(start, "naleznosci")
    assert features.enabled(firma, "oferty") and features.enabled(firma, "naleznosci")
    assert not features.enabled(firma, "integracje") and features.enabled(handel, "integracje")
    faktury = Organisation(name="f", plan="faktury", features="")
    assert not features.enabled(faktury, "umowy") and features.enabled(firma, "umowy")  # cykliczne od Firmy
    assert all(features.enabled(wew, k) for k in features.MODULES if not features.MODULES[k].optin)
    assert not features.enabled(wew, "wizyty")  # moduly branzowe (salon) tylko po wlaczeniu dla firmy
    assert not features.enabled(handel, "auta")  # dodatek: tylko recznie
    assert "/oferty" in features.blocked_paths(start) and features.blocked_paths(wew) == ("/wizyty", "/ustawienia/grafik",
                                                                                      "/pracownicy", "/moj",
                                                                                      "/apartamenty", "/sprzatanie")
    assert not features.enabled(wew, "pracownicy")  # Pracownicy (9 zl za osobe): tylko po wlaczeniu dla firmy


def test_manual_switch_and_reset():
    from app import features
    from app.models import Organisation

    org = Organisation(name="x", plan="firma", features="czytnik_kodow")
    features.set_enabled(None, org, "auta", True)
    features.set_enabled(None, org, "oferty", False)
    assert features.enabled(org, "auta") and not features.enabled(org, "oferty")
    assert features.enabled(org, "czytnik_kodow")  # funkcje probne zostaja
    assert features.source(org, "oferty") == "recznie"
    features.set_enabled(None, org, "oferty", None)
    assert features.enabled(org, "oferty") and features.source(org, "oferty") == "plan"


def test_operator_panel_lists_all_orgs_and_switches(client):
    from app.db import SessionLocal

    with SessionLocal() as db:
        _second_org(db)
        ours, other = _orgs(db)
        oid = other.id
    page = client.get("/operator")
    assert page.status_code == 200 and "Obca Sp. z o.o." in page.text and "Panel Sygnavo" in page.text
    assert client.post(f"/operator/{oid}/plan", data={"plan": "start", "status": "active"}).status_code == 200
    assert client.post(f"/operator/{oid}/modul", data={"key": "oferty", "state": "on"}).status_code == 200
    with SessionLocal() as db:
        other = _orgs(db)[1]
        assert other.plan == "start" and "oferty" in other.features
    assert client.post(f"/operator/{oid}/plan", data={"plan": "zly", "status": "active"}).status_code == 400

    # klient na planie Start: oferty (wlaczone recznie) dzialaja, zamowienia nie i nie ma ich w menu
    c2 = TestClient(client.app)
    assert _login(c2, "obcy", "obce-haslo-123").status_code == 303
    assert c2.get("/oferty").status_code == 200
    assert c2.get("/zamowienia").status_code == 403
    menu = c2.get("/").text
    assert 'href="/zamowienia"' not in menu and 'href="/oferty"' in menu
    # wlasciciel organizacji klienta nie widzi Panelu Sygnavo
    assert "Panel Sygnavo" not in menu
    assert c2.get("/operator").status_code == 404
    assert c2.post(f"/operator/{oid}/modul", data={"key": "zamowienia", "state": "on"}).status_code == 404
    # wpis w dzienniku: u operatora, nie u klienta
    assert "operator (" not in c2.get("/dziennik").text
    assert "operator (" in client.get("/dziennik").text


def test_operator_cannot_block_own_org(client):
    from app.db import SessionLocal

    with SessionLocal() as db:
        oid = _orgs(db)[0].id
    assert client.post(f"/operator/{oid}/plan", data={"plan": "wewnetrzny", "status": "blocked"}).status_code == 400


def test_start_hides_widgets_of_disabled_modules(client):
    from app import features
    from app.db import SessionLocal

    with SessionLocal() as db:
        org = _orgs(db)[0]
        features.set_enabled(db, org, "oferty", False)
        db.commit()
    page = client.get("/").text
    assert "Oferty do przypomnienia" not in page
    assert client.get("/oferty").status_code == 403


def test_plan_editor_changes_plan_contents(client):
    from app import features
    from app.db import SessionLocal

    with SessionLocal() as db:
        _second_org(db)
        oid = _orgs(db)[1].id
    client.post(f"/operator/{oid}/plan", data={"plan": "start", "status": "active"})
    assert "Zapisz plany" in client.get("/operator/plany").text
    # dodaj Oferty do planu Start i zmien cene
    form = {f"name_{p['key']}": p["name"] for p in features.default_plans()}
    form.update({f"price_{p['key']}": p["price"] for p in features.default_plans()})
    form["price_start"] = "5 zł"
    data = dict(form, mod_start=["oferty"], **{f"mod_{p['key']}": p["modules"] for p in features.default_plans()
                                               if p["key"] != "start"})
    assert client.post("/operator/plany", data=data).status_code == 200
    with SessionLocal() as db:
        other = _orgs(db)[1]
        assert features.enabled(other, "oferty") and not features.enabled(other, "zamowienia")
        assert features.plan_names(db)["start"] == ("Start", "5 zł")
    # nowy plan z modulami jak Firma, potem przypisanie i usuwanie
    client.post("/operator/plany/nowy", data={"name": "Komis", "price": "99 zł", "kopiuj": "firma"})
    client.post(f"/operator/{oid}/plan", data={"plan": "komis", "status": "active"})
    with SessionLocal() as db:
        other = _orgs(db)[1]
        assert other.plan == "komis" and features.enabled(other, "magazyn") and not features.enabled(other, "bank")
    assert "używa 1 firm" in client.post("/operator/plany/komis/usun").text
    client.post(f"/operator/{oid}/plan", data={"plan": "start", "status": "active"})
    client.post("/operator/plany/komis/usun")
    with SessionLocal() as db:
        assert "komis" not in features.plan_names(db)
    # klient nie ma dostepu do edytora
    c2 = TestClient(client.app)
    _login(c2, "obcy", "obce-haslo-123")
    assert c2.get("/operator/plany").status_code == 404
    assert c2.post("/operator/plany/nowy", data={"name": "X"}).status_code == 404


def test_operator_restores_client_access(client):
    """Sytuacja wyjatkowa: obsluga Sygnavo przywraca dostep osobie z firmy klienta (z 2FA operatora i powodem)."""
    import re

    from app import password as pw
    from app import recovery, secretbox, totp
    from app.db import SessionLocal
    from app.models import User

    with SessionLocal() as db:
        _second_org(db)
        oid = _orgs(db)[1].id
        obcy = db.scalar(sa.select(User).where(User.login == "obcy"))
        obcy.email, obcy.totp_secret_enc, obcy.recovery_codes = "obcy@obca.pl", secretbox.seal(totp.new_secret()), '["x"]'
        uid = obcy.id
        db.commit()
    url = f"/operator/{oid}/uzytkownik/{uid}/dostep"
    # bez 2FA operatora: nic sie nie dzieje
    client.post(url, data={"action": "haslo", "reason": "telefon od klienta", "code": "123456"})
    with SessionLocal() as db:
        assert pw._verify_hash("obce-haslo-123", db.get(User, uid).password_hash)
    secret = totp.new_secret()
    with SessionLocal() as db:
        admin = db.scalar(sa.select(User).where(User.login == "admin"))
        admin.totp_secret_enc = secretbox.seal(secret)
        db.commit()
    # zly kod albo brak powodu: bez zmian
    client.post(url, data={"action": "haslo", "reason": "telefon od klienta", "code": "000000"})
    client.post(url, data={"action": "haslo", "reason": "x", "code": totp.now_code(secret)})
    with SessionLocal() as db:
        assert pw._verify_hash("obce-haslo-123", db.get(User, uid).password_hash)
    # haslo tymczasowe: pokazane raz, wymuszona zmiana, e-mail do osoby, wpis u klienta
    page = client.post(url, data={"action": "haslo", "reason": "telefon od klienta", "code": totp.now_code(secret)}).text
    temp = re.search(r'user-select:all">([A-Za-z0-9]{16})<', page).group(1)
    assert temp not in client.get("/operator").text
    with SessionLocal() as db:
        u = db.get(User, uid)
        assert pw._verify_hash(temp, u.password_hash) and u.must_change_password
        assert "hasło tymczasowe" in u.account_notice
    client.post(url, data={"action": "2fa", "reason": "zgubiony telefon", "code": totp.now_code(secret)})
    client.post(url, data={"action": "link", "reason": "prośba mailowa", "code": totp.now_code(secret)})
    with SessionLocal() as db:
        u = db.get(User, uid)
        assert u.totp_secret_enc == "" and u.recovery_codes == "" and u.reset_mail_pending
        assert recovery.notice_mail(u)[1].count("obsługa Sygnavo") == 2
    c2 = TestClient(client.app)
    r = _login(c2, "obcy", temp)
    assert r.status_code == 303 and r.headers["location"] == "/konto"  # bez 2FA, wymuszona zmiana hasla
    c2.post("/konto/haslo", data={"old": temp, "new": "nowe-haslo-obcego", "repeat": "nowe-haslo-obcego"})
    log = c2.get("/dziennik").text
    assert "obsługa Sygnavo" in log and "telefon od klienta" in log
    # klient nie moze uzyc tej akcji
    assert c2.post(url, data={"action": "haslo", "reason": "telefon od klienta", "code": "1"}).status_code in (303, 404)


def test_operator_panel_shows_space_limit_and_packs(client):
    """Panel Sygnavo: przy kazdej firmie zajete miejsce z limitem puli i dokupionymi pakietami; plan wewnetrzny bez limitu."""
    import datetime as dt
    import re

    from app.db import SessionLocal

    with SessionLocal() as db:
        _second_org(db)
        ours, other = _orgs(db)
        ours.plan = "wewnetrzny"
        other.plan, other.trial_ends_at = "firma", None
        other.storage_extra_gb, other.storage_extra_until = 10, dt.date.today() + dt.timedelta(days=20)
        db.commit()
        oid, qid = other.id, ours.id
    def summary(org_id):
        page = client.get(f"/operator/klient/{org_id}").text
        return re.search(r'class="op-facts.*?</div>', page, re.S).group(0)

    s = summary(oid)
    # Firma 10 GB na osobe x 1 uzytkownik + 10 GB dokupione = 20 GB
    assert "z 20,0 GB" in s, s
    assert "+10 GB dokupione" in s
    assert "(bez limitu)" in summary(qid)


def test_operator_space_levels(monkeypatch):
    """Kolor przy miejscu: ostrzezenie od 80%, czerwony po przekroczeniu, plan wewnetrzny bez limitu."""
    from app import operator_panel, quota
    from app.models import Organisation

    monkeypatch.setattr(quota, "limit_bytes", lambda db, o: None if o.plan == "wewnetrzny" else 1000)
    firma = Organisation(name="k", plan="firma", features="")
    assert operator_panel._space(None, firma, 500)["space_level"] == ""
    assert operator_panel._space(None, firma, 850)["space_level"] == "warn"
    assert operator_panel._space(None, firma, 1000)["space_level"] == "over"
    wew = operator_panel._space(None, Organisation(name="w", plan="wewnetrzny", features=""), 10 ** 12)
    assert wew["space_limit"] is None and wew["space_level"] == ""


def test_client_cannot_take_operator_address(client, monkeypatch):
    """Klient nie moze dodac ani przestawic swojego uzytkownika na adres operatora Sygnavo (SYGNAVO_OPERATORZY):
    inaczej to konto widzialoby Panel Sygnavo z danymi wszystkich firm. Rejestracja blokowala to juz wczesniej."""
    from fastapi.testclient import TestClient

    from app import config
    from app.db import SessionLocal
    from app.main import app
    from tests.test_users import _login, _second_org

    monkeypatch.setattr(config, "OPERATORS", ["szef@sygnavo.example"])
    with SessionLocal() as db:
        _second_org(db)
    with TestClient(app) as c2:
        assert _login(c2, "obcy", "obce-haslo-123").status_code == 303
        r = c2.post("/ustawienia/uzytkownicy", data={"email": "Szef@Sygnavo.example", "role": "wlasciciel",
                                                     "password": "dlugie-haslo-123"})
        assert r.status_code == 200 and "ma już konto" in r.text
        page = c2.get("/ustawienia/uzytkownicy").text
        uid = re.search(r'/ustawienia/uzytkownicy/(\d+)', page).group(1)
        r = c2.post(f"/ustawienia/uzytkownicy/{uid}", data={"email": "szef@sygnavo.example", "role": "wlasciciel",
                                                             "active": "1", "name": "x"})
        assert r.status_code == 200 and "ma już inne konto" in r.text
        assert c2.get("/operator").status_code == 404
    with SessionLocal() as db:
        from sqlalchemy import func, select

        from app.models import User
        assert db.scalar(select(func.count()).select_from(User).where(
            func.lower(User.email) == "szef@sygnavo.example")) == 0


def test_operator_can_still_use_own_operator_address(client, monkeypatch):
    """Operator (konto admin) dalej moze wpisac sobie swoj adres operatora i logowac sie nim (bez zmian)."""
    from app import config
    from app.db import SessionLocal
    from app.main import app
    from app.models import User

    monkeypatch.setattr(config, "OPERATORS", ["admin", "szef@sygnavo.example"])
    with SessionLocal() as db:
        admin = db.scalar(sa.select(User).where(User.login == "admin"))
    r = client.post(f"/ustawienia/uzytkownicy/{admin.id}", data={"name": "Szef", "email": "szef@sygnavo.example",
                                                               "role": "wlasciciel", "active": "1"},
                    follow_redirects=False)
    assert r.status_code == 303
    c2 = TestClient(app)
    assert _login(c2, "szef@sygnavo.example", "test-haslo").headers["location"] == "/"
    assert c2.get("/operator").status_code == 200
    # ponowny zapis tego samego adresu tez przechodzi
    r = client.post(f"/ustawienia/uzytkownicy/{admin.id}", data={"name": "Szef", "email": "szef@sygnavo.example",
                                                               "role": "wlasciciel", "active": "1"},
                    follow_redirects=False)
    assert r.status_code == 303


def test_operator_panel_is_client_list(client):
    """Wlasciciel 5.12.2026: Panel Sygnavo to lista klientow (szukanie live, kwota, platnosc), szczegoly po kliknieciu,
    jego wlasne konto osobno na dole, rejestracje bez aktywacji widoczne. Zmiany na stronie klienta wracaja na nia."""
    import datetime as dt
    import json

    from app.db import SessionLocal
    from app.models import Signup

    with SessionLocal() as db:
        _second_org(db)
        ours, other = _orgs(db)
        ours.plan = "wewnetrzny"
        other.plan, other.trial_ends_at, other.status = "firma", None, "active"
        other.paid_until = dt.date.today() + dt.timedelta(days=10)
        now = dt.datetime.now(dt.UTC).replace(tzinfo=None)
        db.add(Signup(email="nowa@firma.pl", nonce="n" * 32, password_hash="x", mail_pending=False,
                      data_json=json.dumps({"name": "Nowa Kwiaciarnia", "nip": "1234563218", "person": "Jan Ś", "plan": "firma"}),
                      expires_at=now + dt.timedelta(days=7)))
        db.commit()
        oid, qid, oname = other.id, ours.id, other.name
    page = client.get("/operator").text
    clients = page.split('data-testid="clients"')[1].split("</table>")[0]
    mine = page.split('data-testid="mine"')[1].split("</table>")[0]
    assert f'/operator/klient/{oid}"' in clients and f'/operator/klient/{qid}"' not in clients
    assert f'/operator/klient/{qid}"' in mine
    assert "opłacony do" in clients and "89,00 zł" in clients  # Firma 89 zl x 1 osoba
    assert "Nowa Kwiaciarnia" in page.split('data-testid="pending"')[1]
    assert 'data-suggest="klient"' in page and 'name="q"' in page
    # szukanie bez wielkosci liter i ogonkow, po fragmencie NIP-u; nic nie pasuje = pusta lista
    assert f"/operator/klient/{oid}" in client.get("/operator", params={"q": oname[:4].upper()}).text.split('data-testid="clients"')[1]
    assert f"/operator/klient/{oid}" not in client.get("/operator", params={"q": "zzzzqq"}).text.split('data-testid="clients"')[1]
    sug = client.get("/szukaj/podpowiedzi", params={"typ": "klient", "q": oname[:4].lower()}).json()["items"]
    assert any(i["url"] == f"/operator/klient/{oid}" for i in sug)
    # stary link z powiadomien prowadzi na strone klienta
    r = client.get(f"/operator?org={oid}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/operator/klient/{oid}"
    # strona klienta: Wroc, dodatki osobno od planu, zmiana wraca na te sama strone przy przelaczniku
    card = client.get(f"/operator/klient/{oid}").text
    assert 'id="dn-back"' in card and 'href="/operator"' in card
    addons = card.split('data-testid="addons"')[1].split("</section>")[0]
    assert "Auta" in addons and 'id="m-oferty"' not in addons
    r = client.post(f"/operator/{oid}/modul", data={"key": "auta", "state": "on"}, follow_redirects=False)
    assert r.headers["location"] == f"/operator/klient/{oid}#m-auta"
    assert "Auta" in client.get("/operator").text.split('data-testid="clients"')[1]  # widac w kolumnie dodatkow
    r = client.post(f"/operator/{oid}/plan", data={"plan": "handel", "status": "active"}, follow_redirects=False)
    assert r.headers["location"] == f"/operator/klient/{oid}"  # u gory strony: widac komunikat
    # klient nie widzi ani listy, ani strony klienta, ani podpowiedzi klientow
    from fastapi.testclient import TestClient

    c2 = TestClient(client.app)
    assert _login(c2, "obcy", "obce-haslo-123").status_code == 303
    assert 'data-testid="own-note"' in client.get(f"/operator/klient/{qid}").text
    assert 'data-testid="own-note"' not in client.get(f"/operator/klient/{oid}").text
    assert c2.get(f"/operator/klient/{oid}").status_code == 404
    assert c2.get("/szukaj/podpowiedzi", params={"typ": "klient", "q": oname[:4]}).json()["items"] == []


def test_operator_free_of_charge_tester(client):
    """Wlasciciel 5.12.2026: kilku klientow dostaje Sygnavo za darmo (testuja). "Nie placi (tester)" na stronie klienta:
    plan i dodatki zostaja, klient nie kupuje planu ani dodatkow, przypomnienia o koncu okresu probnego nie wyjda;
    po odznaczeniu od tego dnia placi za plan (Ustawienia -> Plan i platnosc pokazuje plany do oplacenia)."""
    import datetime as dt

    from app import features, plan_change
    from app.db import SessionLocal
    from app.models import AuditLog, Organisation, SygnavoMail

    with SessionLocal() as db:
        _second_org(db)
        other = _orgs(db)[1]
        now = dt.datetime.now(dt.UTC).replace(tzinfo=None)
        other.plan, other.chosen_plan, other.trial_ends_at = "start", "firma", now + dt.timedelta(days=5)
        db.add(SygnavoMail(kind="przyp3", org_ref=other.id, to_email="obcy@x.pl", subject="Koniec okresu", body="x",
                           status="czeka"))
        db.commit()
        oid = other.id
    # stary formularz bez pola nie zmienia znacznika
    client.post(f"/operator/{oid}/plan", data={"plan": "start", "status": "active"})
    with SessionLocal() as db:
        assert not features.free_of_charge(db.get(Organisation, oid))
    r = client.post(f"/operator/{oid}/plan", data={"plan": "start", "status": "active", "bez_oplat_pole": "1",
                                                    "bez_oplat": "1"}, follow_redirects=True)
    assert "nie płaci (tester)" in r.text and "bez opłat (tester)" in r.text
    with SessionLocal() as db:
        org = db.get(Organisation, oid)
        assert features.free_of_charge(org) and org.plan == "firma" and org.trial_ends_at is None  # zostaje na Firmie
        assert features.enabled(org, "oferty")
        assert plan_change.options(db, org) == [] and plan_change.pack_options(db, org) == []
        assert db.query(SygnavoMail).filter_by(org_ref=oid).one().status == "nieaktualny"
        assert "tester" in db.query(AuditLog).filter(AuditLog.action == "operator.plan").order_by(AuditLog.id.desc()).first().summary
    lst = client.get("/operator").text.split('data-testid="clients"')[1].split("</table>")[0]
    assert "bez opłat" in lst and "nieopłacony" not in lst
    # klient: Plan i platnosc bez kupowania, zakup odrzucony
    from fastapi.testclient import TestClient

    c2 = TestClient(client.app)
    assert _login(c2, "obcy", "obce-haslo-123").status_code == 303
    page = c2.get("/ustawienia/plan").text
    assert 'data-testid="free-plan"' in page and 'action="/ustawienia/plan"' not in page
    r = c2.post("/ustawienia/plan", data={"plan": "biznes"}, follow_redirects=True)
    assert "bez opłat" in r.text
    # odznaczenie: od dzis placi, plan zostaje, klient widzi plany do oplacenia
    r = client.post(f"/operator/{oid}/plan", data={"plan": "firma", "status": "active", "bez_oplat_pole": "1"},
                    follow_redirects=True)
    assert "od dziś płaci za plan Firma" in r.text
    with SessionLocal() as db:
        org = db.get(Organisation, oid)
        assert not features.free_of_charge(org) and org.plan == "firma"
        assert any(o["key"] == "firma" for o in plan_change.options(db, org))
    assert "nieopłacony" in client.get("/operator").text.split('data-testid="clients"')[1].split("</table>")[0]
