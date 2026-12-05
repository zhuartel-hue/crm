"""Maile Sygnavo do klientow: powitanie, koniec okresu probnego, faktura (po zatwierdzeniu operatora), edycja
wzorow, wlasne maile do firm; klient nie widzi Panelu; Margot/ARI nigdy nie sa adresatem."""
import datetime as dt

import sqlalchemy as sa

from tests.test_plan_change import seller  # noqa: F401
from tests.test_recovery import _FakeSMTP, _system_mailbox
from tests.test_signup import _form, _link, _new_org_id, _register, _send, anon  # noqa: F401


def _deliver(monkeypatch):
    """Wysyla zatwierdzone maile Sygnavo (jak zadanie account-mail)."""
    from app import sygnavo_mails
    from app.db import SessionLocal
    from app.mail import service as mail

    _FakeSMTP.sent = []
    monkeypatch.setattr(mail, "smtp_factory", _FakeSMTP)
    monkeypatch.setattr(mail, "connect_imap", lambda acc: (_ for _ in ()).throw(mail.MailError("x")))
    with SessionLocal() as db:
        return sygnavo_mails.send_due(db)


def _mails(**where):
    from app.db import SessionLocal
    from app.models import SygnavoMail

    with SessionLocal() as db:
        q = sa.select(SygnavoMail).order_by(SygnavoMail.id)
        for k, v in where.items():
            q = q.where(getattr(SygnavoMail, k) == v)
        rows = db.scalars(q).all()
        for r in rows:
            db.expunge(r)
        return rows


def _now():
    return dt.datetime.now(dt.UTC).replace(tzinfo=None)


def test_welcome_waits_for_approval_then_goes(anon, client, monkeypatch):  # noqa: F811
    _register(anon, monkeypatch)
    [m] = _mails(kind="powitanie")
    assert m.status == "czeka" and m.to_email == "jan@nowafirma.pl" and "Witaj w Sygnavo" in m.subject
    assert "Jan Nowak" in m.body and "/login" in m.body
    assert _deliver(monkeypatch) == 0  # nic nie wychodzi bez zatwierdzenia
    from app.db import SessionLocal
    from app.models import SygnavoNotice

    with SessionLocal() as db:
        n = db.scalar(sa.select(SygnavoNotice).where(SygnavoNotice.kind == "rejestracja"))
        assert "czeka na Twoje zatwierdzenie" in n.body and "/operator/maile" in n.body
    # klient nie widzi Panelu Sygnavo ani kolejki
    assert anon.get("/operator/maile").status_code == 404
    assert anon.post(f"/operator/maile/{m.id}/wyslij").status_code == 404
    page = client.get("/operator/maile").text
    assert "Czekają na zatwierdzenie (1)" in page and "jan@nowafirma.pl" in page
    assert "Maile do klientów (1 do zatwierdzenia)" in client.get("/operator").text
    r = client.post(f"/operator/maile/{m.id}/wyslij", data={"subject": "Witaj, NOWA FIRMA!", "body": "Cześć {osoba}",
                                                             "body_fmt": "html"}, follow_redirects=True)
    assert "Wysyłamy" in r.text
    assert _deliver(monkeypatch) == 1
    msg = _FakeSMTP.sent[-1]
    assert msg["To"] == "jan@nowafirma.pl" and msg["Subject"] == "Witaj, NOWA FIRMA!"
    assert _mails(kind="powitanie")[0].status == "wyslany"
    assert "wysłany" in client.get("/operator/maile").text
    # drugi raz nie wyslemy
    assert "nie czeka" in client.post(f"/operator/maile/{m.id}/wyslij", follow_redirects=True).text


def test_reject_and_automatic_mode(anon, client, monkeypatch):  # noqa: F811
    _register(anon, monkeypatch)
    [m] = _mails(kind="powitanie")
    client.post(f"/operator/maile/{m.id}/odrzuc")
    assert _mails(kind="powitanie")[0].status == "odrzucony" and _deliver(monkeypatch) == 0
    # wzor bez zatwierdzania: nastepny klient dostaje powitanie od razu
    t = client.get("/operator/maile/wzor/powitanie").text
    assert "Wysyłaj dopiero po moim zatwierdzeniu" in t and "checked" in t
    client.post("/operator/maile/wzor/powitanie", data={"subject": "Witaj {firma}", "body": "Konto działa: {logowanie}"})
    from app import sygnavo_mails
    from app.db import SessionLocal
    from app.models import Organisation

    with SessionLocal() as db:
        org = db.get(Organisation, _new_org_id())
        m2 = sygnavo_mails.event(db, "powitanie", org)
        db.commit()
        assert m2.status == "do_wyslania" and m2.subject.startswith("Witaj NOWA FIRMA")
    assert _deliver(monkeypatch) == 1 and "Konto działa: http" in _FakeSMTP.sent[-1].get_body(("plain",)).get_content()


def test_plan_change_invoice_mail_with_pdf(anon, client, seller, monkeypatch):  # noqa: F811
    _register(anon, monkeypatch, plan="firma", okres="miesiac")
    anon.post("/ustawienia/plan", data={"plan": "handel"})
    [m] = _mails(kind="faktura")
    assert m.status == "czeka" and m.invoice_ref and "FV/" in m.subject and "170,97" in m.body
    client.post(f"/operator/maile/{m.id}/wyslij")
    assert _deliver(monkeypatch) == 1
    msg = _FakeSMTP.sent[-1]
    pdfs = [p for p in msg.iter_attachments() if p.get_content_type() == "application/pdf"]
    assert len(pdfs) == 1 and pdfs[0].get_content()[:4] == b"%PDF" and msg["To"] == "jan@nowafirma.pl"


def test_trial_end_mail_to_client(client, monkeypatch):
    from app import owner_notify
    from app import password as pw
    from app.db import SessionLocal
    from app.models import Organisation, User

    _system_mailbox()
    with SessionLocal() as db:
        org = Organisation(name="Skończona", plan="start", chosen_plan="handel", trial_ends_at=_now() - dt.timedelta(hours=2))
        db.add(org)
        db.flush()
        db.add(User(organisation_id=org.id, login="w@sk.pl", email="w@sk.pl", role="wlasciciel",
                    password_hash=pw.hash_password("x" * 12)))
        db.commit()
        owner_notify.trial_ends(db)
        owner_notify.trial_ends(db)  # raz
    [m] = _mails(kind="koniec")
    assert m.status == "czeka" and m.to_email == "w@sk.pl" and "Handel" in m.body and "planie Start" in m.body


def test_reminder_can_require_approval(client, monkeypatch):
    from app import password as pw
    from app.db import SessionLocal
    from app.models import Organisation, User

    _system_mailbox()
    client.post("/operator/maile/wzor/przyp3", data={"subject": "Za {kiedy} koniec", "approve": "1",
                                                     "body": "Okres próbny {firma} kończy się {data_konca}."})
    with SessionLocal() as db:
        org = Organisation(name="Próbna", plan="start", chosen_plan="handel", trial_ends_at=_now() + dt.timedelta(days=2))
        db.add(org)
        db.flush()
        db.add(User(organisation_id=org.id, login="p@p.pl", email="p@p.pl", role="wlasciciel",
                    password_hash=pw.hash_password("x" * 12)))
        db.commit()
    assert _send(monkeypatch) == 0
    [m] = _mails(kind="przyp3")
    assert m.status == "czeka" and m.subject == "Za za 2 dni koniec" and "Próbna" in m.body


def test_system_template_validation_and_reset(anon, client, monkeypatch):  # noqa: F811
    r = client.post("/operator/maile/wzor/aktywacja", data={"subject": "Aktywuj", "body": "Bez linku"})
    assert "musi mieć {link_aktywacji}" in r.text
    r = client.post("/operator/maile/wzor/powitanie", data={"subject": "Hej {nieznany}", "body": "x"})
    assert "Nieznane znaczniki: {nieznany}" in r.text
    client.post("/operator/maile/wzor/aktywacja", data={"subject": "Aktywuj konto {firma}",
                                                        "body": "Kliknij {link_aktywacji}"})
    assert client.get("/operator/maile/wzor/aktywacja").status_code == 200
    _system_mailbox()
    assert anon.post("/rejestracja", data=_form(anon)).status_code == 200
    _send(monkeypatch)
    assert _FakeSMTP.sent[-1]["Subject"].startswith("Aktywuj konto NOWA FIRMA")
    assert anon.post(_link(), follow_redirects=False).status_code == 303  # link nadal dziala
    client.post("/operator/maile/wzor/aktywacja/domyslny")
    assert "Sygnavo: potwierdź rejestrację firmy" in client.get("/operator/maile/wzor/aktywacja").text
    assert client.get("/operator/maile/wzor/nieistnieje").status_code == 404


def test_own_mail_to_firms(anon, client, monkeypatch):  # noqa: F811
    _register(anon, monkeypatch)
    oid = _new_org_id()
    r = client.post("/operator/maile/szablon/nowy", data={"name": "Nowość", "subject": "Nowość dla {firma}",
                                                          "body": "Dzień dobry {osoba}, mamy magazyn."},
                    follow_redirects=True)
    assert "Zapisano szablon" in r.text and "Nowość" in r.text
    page = client.get("/operator/maile/nowy").text
    assert "NOWA FIRMA" in page and "jan@nowafirma.pl" in page and "Margot" not in page.split("Do kogo")[1]
    data = {"group": "wszyscy", "subject": "Nowość dla {firma}", "body": "Dzień dobry {osoba}, mamy magazyn."}
    r = client.post("/operator/maile/nowy", data=data | {"action": "check"})
    assert "Wyślesz" in r.text and "Potwierdzam, wyślij do 1" in r.text and not _mails(kind="wlasny")
    # test do operatora: przykladowa firma, temat z [TEST], na adresy powiadomien
    client.post("/operator/maile/nowy", data=data | {"action": "test"})
    [t] = _mails(kind="test")
    assert t.subject.startswith("[TEST] Nowość dla Przykładowa") and t.to_email == "info@sygnavo.com"
    # liczba firm sie zmienila (inna niz potwierdzona): znowu lista do potwierdzenia
    r = client.post("/operator/maile/nowy", data=data | {"action": "send", "count": "5"})
    assert "Potwierdzam" in r.text and not _mails(kind="wlasny")
    r = client.post("/operator/maile/nowy", data=data | {"action": "send", "count": "1"}, follow_redirects=True)
    assert "do 1 firm" in r.text
    [m] = _mails(kind="wlasny")
    assert m.org_ref == oid and m.status == "do_wyslania" and m.subject == "Nowość dla NOWA FIRMA SPÓŁKA Z OGRANICZONĄ ODPOWIEDZIALNOŚCIĄ"
    assert "Jan Nowak" in m.body
    _deliver(monkeypatch)
    assert {x["To"] for x in _FakeSMTP.sent} == {"jan@nowafirma.pl", "info@sygnavo.com"}
    # zaznaczone firmy: obca/nieistniejaca organizacja (Margot = 1) nie trafia na liste
    r = client.post("/operator/maile/nowy", data=data | {"group": "wybrane", "org": ["1"], "action": "check"})
    assert "Nie wybrano żadnej firmy" in r.text
    assert anon.get("/operator/maile/nowy").status_code == 404
    assert anon.post("/operator/maile/nowy", data=data | {"action": "send", "count": "1"}).status_code == 404


def test_deleting_test_firm_removes_its_mails(anon, client, monkeypatch):  # noqa: F811
    from app.db import SessionLocal
    from app.models import Organisation

    _register(anon, monkeypatch)
    oid = _new_org_id()
    assert _mails(org_ref=oid)
    with SessionLocal() as db:
        name = db.get(Organisation, oid).name
    client.post(f"/operator/{oid}/usun", data={"confirm": name})
    assert not _mails(org_ref=oid)


def _trial_org(ends_in):
    from app import password as pw
    from app.db import SessionLocal
    from app.models import Organisation, User

    with SessionLocal() as db:
        org = Organisation(name="Próbna", plan="start", chosen_plan="handel", trial_ends_at=_now() + ends_in)
        db.add(org)
        db.flush()
        db.add(User(organisation_id=org.id, login="p@p.pl", email="p@p.pl", role="wlasciciel",
                    password_hash=pw.hash_password("x" * 12)))
        db.commit()
        return org.id


def _set_trial_end(oid, ends_in):
    from app.db import SessionLocal
    from app.models import Organisation

    with SessionLocal() as db:
        db.get(Organisation, oid).trial_ends_at = _now() + ends_in if ends_in is not None else None
        db.commit()


def test_reminders_wait_by_default_with_owner_notice(client, monkeypatch):
    from app.db import SessionLocal
    from app.models import SygnavoNotice

    _system_mailbox()
    assert "po zatwierdzeniu" in client.get("/operator/maile").text.split("Przypomnienie 3 dni")[1].split("</tr>")[0]
    oid = _trial_org(dt.timedelta(days=2, hours=3))
    assert _send(monkeypatch) == 0 and not _FakeSMTP.sent
    [m] = _mails(kind="przyp3")
    assert m.status == "czeka" and "za 3 dni" in m.subject and m.org_ref == oid
    assert _send(monkeypatch) == 0 and len(_mails(kind="przyp3")) == 1  # raz
    with SessionLocal() as db:
        n = db.scalar(sa.select(SygnavoNotice).where(SygnavoNotice.kind == "przypomnienie"))
        assert "czeka na Ciebie" in n.subject and "czeka na Twoje zatwierdzenie" in n.body and "za 3 dni" in n.body
    # zatwierdzone dzien pozniej (bez zmian w tresci): temat liczony na nowo
    _set_trial_end(oid, dt.timedelta(days=1, hours=12))
    client.post(f"/operator/maile/{m.id}/wyslij", data={"subject": m.subject, "body": m.body})
    assert _deliver(monkeypatch) == 1
    assert _FakeSMTP.sent[-1]["Subject"] == "Sygnavo: okres próbny kończy się za 2 dni"
    assert _FakeSMTP.sent[-1]["To"] == "p@p.pl"


def test_late_reminder_becomes_stale(client, monkeypatch):
    _system_mailbox()
    oid = _trial_org(dt.timedelta(days=2, hours=3))
    _send(monkeypatch)
    [m3] = _mails(kind="przyp3")
    # przyszedl czas na "jutro": stare "za 3 dni" nie wyjdzie, czeka tylko nowe
    _set_trial_end(oid, dt.timedelta(hours=20))
    _send(monkeypatch)
    assert _mails(kind="przyp3")[0].status == "nieaktualny"
    [m1] = _mails(kind="przyp1")
    assert m1.status == "czeka" and "jutro" in m1.subject
    r = client.post(f"/operator/maile/{m3.id}/wyslij", follow_redirects=True)
    assert "nie czeka" in r.text
    # okres probny minal, zanim operator kliknal: nie wysylamy, stan "nieaktualny"
    _set_trial_end(oid, dt.timedelta(hours=-1))
    r = client.post(f"/operator/maile/{m1.id}/wyslij", data={"subject": m1.subject, "body": m1.body},
                    follow_redirects=True)
    assert "Okres próbny już się skończył" in r.text
    assert _mails(kind="przyp1")[0].status == "nieaktualny" and _deliver(monkeypatch) == 0
    assert "nie wysłany (nieaktualny)" in client.get("/operator/maile").text


def test_paid_plan_expires_waiting_reminder(client, monkeypatch):
    _system_mailbox()
    oid = _trial_org(dt.timedelta(days=2, hours=3))
    _send(monkeypatch)
    _set_trial_end(oid, None)  # klient oplacil plan
    page = client.get("/operator/maile").text
    assert "Nic nie czeka" in page and _mails(kind="przyp3")[0].error == "Klient wybrał już płatny plan."
