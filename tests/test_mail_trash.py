"""Poczta: usuwanie do Kosza (tez na serwerze), przywracanie, usun na zawsze, ptaszki i akcje zbiorcze,
skrzynki w bocznym menu (kolor, foldery, licznik) i zapamietana skrzynka."""
import email

from test_mail import FakeImap, _account, _raw, fake_mail  # noqa: F401


class GmailImap(FakeImap):
    """Serwer jak Gmail: MOVE naprawde przenosi (nowy UID w folderze docelowym), SEARCH po Message-ID, flagi."""
    flags: dict = {}
    next_uid = 100

    def list(self):
        return "OK", [b'(\\HasNoChildren) "/" "INBOX"', b'(\\HasNoChildren \\Sent) "/" "[Gmail]/Wys&AUI-ane"',
                      b'(\\HasNoChildren \\Trash) "/" "[Gmail]/Kosz"']

    def uid(self, cmd, *args):
        msgs = self.folders.setdefault(self.cur, {})
        if cmd == "SEARCH" and len(args) >= 3 and args[1] == "HEADER":
            want = args[3].strip('"')
            ids = [u for u, raw in msgs.items() if email.message_from_bytes(raw)["Message-ID"] == want]
            return "OK", [" ".join(map(str, ids)).encode()]
        if cmd == "MOVE":
            target = args[1].strip('"')
            target = "[Gmail]/Kosz" if "Kosz" in target else target
            for u in [int(x) for x in args[0].split(",")]:
                GmailImap.next_uid += 1
                self.folders.setdefault(target, {})[GmailImap.next_uid] = msgs.pop(u)
            return "OK", []
        if cmd == "STORE":
            for u in [int(x) for x in args[0].split(",")]:
                self.flags.setdefault((self.cur, u), set())
                (self.flags[(self.cur, u)].add if args[1].startswith("+") else self.flags[(self.cur, u)].discard)(args[2])
            return "OK", []
        return super().uid(cmd, *args)

    def expunge(self):
        msgs = self.folders.get(self.cur, {})
        for u in [u for u in msgs if "(\\Deleted)" in self.flags.get((self.cur, u), set())]:
            del msgs[u]
        return "OK", []


def _setup(monkeypatch, n=3):
    from app.db import SessionLocal
    from app.mail import service
    from app.models import MailAccount, MailMessage

    monkeypatch.setattr(service, "imap_factory", GmailImap)
    GmailImap.flags = {}
    GmailImap.folders = {"INBOX": {i: _raw(i, f"Jan <jan{i}@x.test>", "biuro@margot.test", f"Temat {i}", "tresc")
                                   for i in range(1, n + 1)}, "[Gmail]/Wysłane": {}, "[Gmail]/Kosz": {}}
    with SessionLocal() as db:
        service.sync_account(db, db.query(MailAccount).one())
        db.commit()
        return {m.subject: m.id for m in db.query(MailMessage)}


def test_delete_restore_and_forever_on_server(client, fake_mail, monkeypatch):  # noqa: F811
    from app.db import SessionLocal
    from app.models import MailMessage

    _account(client)
    ids = _setup(monkeypatch)
    view = client.get(f"/poczta/{ids['Temat 1']}").text
    assert f'action="/poczta/{ids["Temat 1"]}/usun"' in view and "Usuń" in view
    client.post(f"/poczta/{ids['Temat 1']}/usun")
    assert sorted(GmailImap.folders["INBOX"]) == [2, 3] and len(GmailImap.folders["[Gmail]/Kosz"]) == 1
    with SessionLocal() as db:
        m = db.get(MailMessage, ids["Temat 1"])
        assert m.box == "kosz" and m.folder == "INBOX" and m.uid is None
    assert "Temat 1" not in client.get("/poczta?f=odebrane").text
    kosz = client.get("/poczta?f=kosz").text
    assert "Temat 1" in kosz and "Usuń na zawsze" in kosz and "Przywróć" in kosz
    # przywroc: wraca do Odebranych w Sygnavo i do INBOX na serwerze, z nowym UID
    client.post(f"/poczta/{ids['Temat 1']}/przywroc")
    assert not GmailImap.folders["[Gmail]/Kosz"] and len(GmailImap.folders["INBOX"]) == 3
    with SessionLocal() as db:
        m = db.get(MailMessage, ids["Temat 1"])
        assert m.box == "" and m.uid in GmailImap.folders["INBOX"]
    assert "Temat 1" in client.get("/poczta?f=odebrane").text
    # pobranie poczty nie dubluje przywroconego maila
    from app.mail import service
    from app.models import MailAccount
    with SessionLocal() as db:
        service.sync_account(db, db.query(MailAccount).one())
        db.commit()
        assert db.query(MailMessage).filter_by(subject="Temat 1").count() == 1
    # usun na zawsze tylko z Kosza: znika z Sygnavo i z kosza na serwerze
    assert client.post(f"/poczta/{ids['Temat 2']}/usun-na-zawsze").status_code == 400
    client.post(f"/poczta/{ids['Temat 2']}/usun")
    client.post(f"/poczta/{ids['Temat 2']}/usun-na-zawsze")
    assert not GmailImap.folders["[Gmail]/Kosz"] and sorted(GmailImap.folders["INBOX"])[0] != 2
    with SessionLocal() as db:
        assert db.get(MailMessage, ids["Temat 2"]) is None


def test_bulk_checkboxes(client, fake_mail, monkeypatch):  # noqa: F811
    from app.db import SessionLocal
    from app.models import MailMessage

    _account(client)
    ids = _setup(monkeypatch, 4)
    page = client.get("/poczta").text
    assert 'id="mall"' in page and 'name="ids"' in page and 'value="usun"' in page
    two = [ids["Temat 1"], ids["Temat 2"]]
    client.post("/poczta/zaznaczone", data={"akcja": "przeczytane", "ids": two, "f": "odebrane"})
    with SessionLocal() as db:
        assert all(db.get(MailMessage, i).seen for i in two)
    client.post("/poczta/zaznaczone", data={"akcja": "nieprzeczytane", "ids": two, "f": "odebrane"})
    with SessionLocal() as db:
        assert not any(db.get(MailMessage, i).seen for i in two)
    r = client.post("/poczta/zaznaczone", data={"akcja": "usun", "ids": two, "f": "odebrane"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/poczta?f=odebrane")
    assert len(GmailImap.folders["[Gmail]/Kosz"]) == 2 and len(GmailImap.folders["INBOX"]) == 2
    client.post("/poczta/zaznaczone", data={"akcja": "archiwum", "ids": [ids["Temat 3"]], "f": "odebrane"})
    with SessionLocal() as db:
        assert db.get(MailMessage, ids["Temat 3"]).box == "archiwum"
    client.post("/poczta/zaznaczone", data={"akcja": "przywroc", "ids": two, "f": "kosz"})
    with SessionLocal() as db:
        assert [db.get(MailMessage, i).box for i in two] == ["", ""]
    assert len(GmailImap.folders["INBOX"]) == 4
    # obca firma nie usunie cudzych maili
    client.post("/firma/2")
    client.post("/poczta/zaznaczone", data={"akcja": "usun", "ids": two, "f": "odebrane"})
    with SessionLocal() as db:
        assert [db.get(MailMessage, i).box for i in two] == ["", ""]


def test_server_failure_keeps_state(client, fake_mail, monkeypatch):  # noqa: F811
    from app.db import SessionLocal
    from app.mail import service
    from app.models import MailMessage

    _account(client)
    ids = _setup(monkeypatch, 1)

    class NoTrash(GmailImap):
        def list(self):
            return "OK", [b'(\\HasNoChildren) "/" "INBOX"']

    monkeypatch.setattr(service, "imap_factory", NoTrash)
    r = client.post(f"/poczta/{ids['Temat 1']}/usun")
    with SessionLocal() as db:
        assert db.get(MailMessage, ids["Temat 1"]).box == ""
    assert "nie ma folderu kosza" in r.text and "w Sygnavo bez zmian" in r.text


def test_mailboxes_in_sidebar_and_remembered(client, fake_mail, monkeypatch):  # noqa: F811
    _account(client)
    _account2 = client.post("/ustawienia/poczta", data={
        "email": "info@decor.test", "display_name": "Decor", "username": "", "password": "x-haslo-2",
        "imap_host": "imap.test", "imap_port": "993", "smtp_host": "smtp.test", "smtp_port": "465",
        "smtp_security": "ssl", "active": "1", "signature": ""}, follow_redirects=False)
    assert _account2.status_code == 303
    from app.db import SessionLocal
    from app.models import MailAccount
    with SessionLocal() as db:
        a1, a2 = [a.id for a in db.query(MailAccount).order_by(MailAccount.id)]
    page = client.get("/poczta").text
    assert "Wszystkie skrzynki" in page and "info@decor.test" in page and "biuro@margot.test" in page
    assert page.count('class="mkdot"') >= 4  # menu komputer + przelacznik telefonu
    assert f'href="/poczta?f=spam&konto={a2}"' not in page  # foldery tylko otwartej skrzynki
    assert f'href="/poczta?f=spam&konto={a2}"' in client.get(f"/poczta?konto={a2}").text
    # wybor skrzynki jest zapamietany; Nowa wiadomosc wysyla z otwartej skrzynki
    page = client.get(f"/poczta?konto={a2}").text
    assert f'href="/poczta/nowa?konto={a2}"' in page
    page = client.get("/poczta").text
    assert f'name="konto" value="{a2}"' in page
    compose = client.get(f"/poczta/nowa?konto={a2}").text
    assert f'<option value="{a2}" selected' in compose
    client.get("/poczta?konto=0")
    assert 'name="konto" value="0"' in client.get("/poczta").text
    assert a1
