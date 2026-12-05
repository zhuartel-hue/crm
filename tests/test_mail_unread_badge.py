"""Licznik nieprzeczytanych maili przy nazwie firmy (gora menu): liczy jak Poczta, osobno dla kazdej firmy,
bez cudzych organizacji, odswiezany bez przeladowania (GET /poczta/nieprzeczytane)."""
import datetime as dt
import re

import sqlalchemy as sa


def _box(db, company_id, email):
    from app import secretbox
    from app.models import MailAccount

    acc = MailAccount(company_id=company_id, email=email, imap_host="imap.x", smtp_host="smtp.x", username=email,
                      password_enc=secretbox.seal("h"), sync_state="{}", last_error="")
    db.add(acc)
    db.flush()
    return acc


def _mail(db, acc, **kw):
    from app.models import MailMessage

    m = MailMessage(account_id=acc.id, direction=kw.pop("direction", "in"), subject=kw.pop("subject", "Temat"),
                    from_addr="k@x.pl", to_addrs=acc.email, date=dt.datetime(2026, 11, 30, 9, 0), **kw)
    db.add(m)
    db.flush()
    return m


def _setup(db):
    from tests.test_users import _second_org
    from app.models import Company

    a, b = db.scalars(sa.select(Company).order_by(Company.id)).all()[:2]
    acc_a, acc_a2, acc_b = _box(db, a.id, "a@x.pl"), _box(db, a.id, "a2@x.pl"), _box(db, b.id, "b@x.pl")
    for _ in range(3):
        _mail(db, acc_a)
    _mail(db, acc_a2)                                  # druga skrzynka tej samej firmy tez sie liczy
    _mail(db, acc_a, seen=True)                        # przeczytany
    _mail(db, acc_a, box="archiwum")                   # archiwum
    _mail(db, acc_a, box="spam")                       # spam
    _mail(db, acc_a, direction="out")                  # wyslany
    _mail(db, acc_a, direction="drf")                  # roboczy
    archiwum = _box(db, a.id, "archiwum-firmao@x.pl")  # nieaktywna skrzynka z importu (np. Firmao) nie liczy sie
    archiwum.active = False
    for _ in range(5):
        _mail(db, archiwum)
    for i in range(3):                                 # historia z Firmao w AKTYWNEJ skrzynce: tez sie nie liczy
        _mail(db, acc_a, folder="firmao", uid=900 + i)
    first_b = _mail(db, acc_b)
    _mail(db, acc_b)
    db.commit()
    obca_id, _ = _second_org(db)
    acc_o = _box(db, obca_id, "o@x.pl")
    for _ in range(7):
        _mail(db, acc_o)
    db.commit()
    return a.id, b.id, obca_id, first_b.id


def test_badge_counts_per_company_like_mailbox(client):
    from app.db import SessionLocal

    with SessionLocal() as db:
        a, b, obca, first_b = _setup(db)
    d = client.get("/poczta/nieprzeczytane").json()["firmy"]
    assert d == {str(a): 4, str(b): 2}                 # obca organizacja nie wystepuje wcale
    assert client.get("/poczta/nieprzeczytane").headers["cache-control"] == "no-store"

    page = client.get("/faktury").text
    badges = dict(re.findall(r'data-mnew-co="(\d+)"[^>]*>(\d+)<', page))
    assert badges[str(a)] == "4" and badges[str(b)] == "2" and str(obca) not in badges
    # ten sam licznik co w Poczcie (Odebrane)
    assert re.search(r"Odebrane.{0,200}?\b4\b", client.get("/poczta").text, re.S)
    # kropka na menu (telefon): inna firma ma nowe maile
    assert re.search(r'id="mdot"(?![^>]*hidden)', page)

    # przeczytanie maila w drugiej firmie zmniejsza jej licznik
    client.post(f"/firma/{b}")
    assert client.get(f"/poczta/{first_b}").status_code == 200
    assert client.get("/poczta/nieprzeczytane").json()["firmy"] == {str(a): 4, str(b): 1}


def test_badge_hidden_when_zero_and_for_role_without_mail(client):
    from app import password as pw
    from app.db import SessionLocal
    from app.models import Company, User

    with SessionLocal() as db:
        a = db.scalars(sa.select(Company).order_by(Company.id)).first()
        _box(db, a.id, "a@x.pl")
        admin = db.scalar(sa.select(User).where(User.login == "admin"))
        db.add(User(organisation_id=admin.organisation_id, login="mag@x.pl", role="magazyn",
                    password_hash=pw.hash_password("haslo-magazynu-1")))
        db.commit()
    page = client.get("/").text
    assert re.search(rf'data-mnew-co="{a.id}" hidden', page)
    assert 'id="mdot" title="Nowe maile w innej firmie" hidden' in page

    client.get("/logout")
    client.post("/login", data={"login": "mag@x.pl", "password": "haslo-magazynu-1"})
    assert "data-mnew-co" not in client.get("/wz").text
    assert client.get("/poczta/nieprzeczytane").status_code == 403


def test_unread_follows_server_inbox_also_for_history_folders(client):
    """Mail dociagniety z folderu "Wszystkie" (Gmail) i nieobecny jako nieprzeczytany w Odebranych na serwerze
    nie moze wisiec jako nieprzeczytany w Sygnavo (wlasciciel: 99+, a w skrzynce 1 nieprzeczytany)."""
    from app.db import SessionLocal
    from app.mail import service
    from app.models import Company, MailMessage

    class Im:
        def select(self, name, readonly=False):
            self.cur = name.strip('"')
            return "OK", [b"1"]

        def uid(self, cmd, *args):
            if cmd == "SEARCH":
                assert self.cur == "INBOX" and args[-1] == "UNSEEN"
                return "OK", [b"7 9"]
            if cmd == "FETCH":
                assert args[0] == "7,9" and "MESSAGE-ID" in args[1] and "PEEK" in args[1]
                return "OK", [(b"7 (UID 7 BODY[HEADER.FIELDS (MESSAGE-ID)] {30}", b"Message-ID: <nowy@x.pl>\r\n\r\n"), b")",
                              (b"9 (UID 9 BODY[HEADER.FIELDS (MESSAGE-ID)] {30}", b"Message-ID: <inny@x.pl>\r\n\r\n"), b")"]
            raise AssertionError(cmd)

    with SessionLocal() as db:
        a = db.scalars(sa.select(Company).order_by(Company.id)).first()
        acc = _box(db, a.id, "a@x.pl")
        keep = [_mail(db, acc, folder="INBOX", uid=7, message_id="<nowy@x.pl>").id,              # nieprzecz. w INBOX
                _mail(db, acc, folder="[Gmail]/Wszystkie", uid=500, message_id="<inny@x.pl>").id]  # ten sam co UID 9
        gone = [_mail(db, acc, folder="INBOX", uid=8, message_id="<czytany@x.pl>").id,          # przeczytany gdzie indziej
                _mail(db, acc, folder="[Gmail]/Wszystkie", uid=400, message_id="<stary@x.pl>").id,  # stary, poza Odebranymi
                _mail(db, acc, folder="[Gmail]/Wszystkie", uid=401, message_id="").id]
        firmao = _mail(db, acc, folder="firmao", uid=None).id                                     # bez serwera: bez zmian
        db.commit()
        assert service.pull_seen(db, acc, Im()) == 3
        db.commit()
        seen = {m.id: m.seen for m in db.query(MailMessage)}
        assert [seen[i] for i in keep] == [False, False] and all(seen[i] for i in gone) and seen[firmao] is False
    assert client.get("/poczta/nieprzeczytane").json()["firmy"][str(a.id)] == 2  # firmao (archiwum) sie nie liczy


def test_badge_next_to_poczta_in_menu_on_every_screen(client):
    """Wlasciciel 5.12.2026: licznik nieprzeczytanych przy pozycji "Poczta" w menu, na kazdym ekranie, dla wybranej
    firmy, ta sama liczba co Odebrane i suma skrzynek; odswiezany bez przeladowania (data-mnew-co)."""
    from app.db import SessionLocal

    with SessionLocal() as db:
        a, b, _obca, _ = _setup(db)
    nav_badge = re.compile(r'<a href="/poczta"[^>]*>.{0,400}?<span>Poczta</span>'
                           r'<span class="mbadge nav" data-mnew-co="(\d+)"( hidden)?>(\d+)</span></a>', re.S)
    for url in ("/", "/faktury", "/kontrahenci", "/poczta"):
        m = nav_badge.search(client.get(url).text)
        assert m, url
        assert (m.group(1), m.group(2), m.group(3)) == (str(a), None, "4"), url
    page = client.get("/poczta").text
    assert re.search(r"Odebrane<b>4</b>", page)                       # ta sama liczba w Odebranych
    assert re.search(r'Wszystkie skrzynki<b>4</b>', page)             # i przy "Wszystkie skrzynki" (3 + 1)
    assert "window.mailUnreadRefresh = poll" in page                   # odswiezanie bez przeladowania

    client.post(f"/firma/{b}")                                         # druga firma: jej licznik
    m = nav_badge.search(client.get("/faktury").text)
    assert (m.group(1), m.group(3)) == (str(b), "2")


def test_menu_poczta_badge_hidden_when_nothing_unread(client):
    from app.db import SessionLocal
    from app.models import Company

    with SessionLocal() as db:
        a = db.scalars(sa.select(Company).order_by(Company.id)).first()
        _mail(db, _box(db, a.id, "a@x.pl"), seen=True)
        db.commit()
    assert re.search(rf'<span>Poczta</span><span class="mbadge nav" data-mnew-co="{a.id}" hidden>0</span>',
                     client.get("/").text)


def test_test_panel_counts_mailboxes_switched_off_there(client, monkeypatch):
    """Panel testowy wylacza wszystkie skrzynki (panel-testowy.sh: active=false). Wlasciciel 5.12.2026 widzial tam
    brak znacznika, choc w programie mial 42 nieprzeczytane: na panelu licznik liczy jak program."""
    from app import config
    from app.db import SessionLocal
    from app.models import Company

    with SessionLocal() as db:
        a = db.scalars(sa.select(Company).order_by(Company.id)).first()
        acc = _box(db, a.id, "a@x.pl")
        acc.active = False
        for _ in range(2):
            _mail(db, acc)
        _mail(db, acc, folder="firmao", uid=1)                     # historia z Firmao nadal sie nie liczy
        db.commit()
    assert client.get("/poczta/nieprzeczytane").json()["firmy"][str(a.id)] == 0   # program: archiwum sie nie liczy
    monkeypatch.setattr(config, "TEST_PANEL", True)
    assert client.get("/poczta/nieprzeczytane").json()["firmy"][str(a.id)] == 2
    page = client.get("/poczta").text
    assert re.search(rf'<span>Poczta</span><span class="mbadge nav" data-mnew-co="{a.id}">2</span>', page)
    assert re.search(r"Odebrane<b>2</b>", page)
