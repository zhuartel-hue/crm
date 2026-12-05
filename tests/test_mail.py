"""Poczta: skrzynki, pobieranie (IMAP), wysylka (SMTP), powiazanie z kontrahentem i faktura."""
from email.message import EmailMessage

import pytest

from test_app import _new_invoice


def _raw(uid, frm, to, subject, body, html=None, attach=None, msgid=None):
    m = EmailMessage()
    m["From"] = frm
    m["To"] = to
    m["Subject"] = subject
    m["Date"] = "Mon, 18 Jan 2027 10:0%d:00 +0100" % (uid % 10)
    m["Message-ID"] = msgid or f"<m{uid}@test.pl>"
    m.set_content(body)
    if html:
        m.add_alternative(html, subtype="html")
    if attach:
        m.add_attachment(attach[1], maintype="application", subtype="pdf", filename=attach[0])
    return m.as_bytes()


class FakeImap:
    folders = {}
    appended = []

    def __init__(self, acc):
        self.cur = None

    def list(self):
        return "OK", [b'(\\HasNoChildren) "." "INBOX"', b'(\\HasNoChildren \\Sent) "." "INBOX.Sent"']

    def select(self, name, readonly=False):
        self.cur = name.strip('"')
        return "OK", [str(len(self.folders.get(self.cur, {}))).encode()]

    def response(self, code):
        return code, [b"777"]

    def uid(self, cmd, *args):
        msgs = self.folders.get(self.cur, {})
        if cmd == "SEARCH":
            crit = args[-1]
            if crit.startswith("UID "):
                lo = int(crit[4:].split(":")[0])
                ids = [u for u in msgs if u >= lo] or ([max(msgs)] if msgs else [])
            else:
                ids = list(msgs)
            return "OK", [" ".join(map(str, sorted(ids))).encode()]
        if cmd == "FETCH":
            u = int(args[0])
            return "OK", [(f"{u} (UID {u} FLAGS (\\Seen) BODY[] {{1}}".encode(), msgs[u]), b")"]
        raise AssertionError(cmd)

    def append(self, folder, flags, date, raw):
        self.appended.append((folder, raw))
        return "OK", []

    def logout(self):
        pass


class FakeSmtp:
    sent = []

    def __init__(self, acc):
        pass

    def send_message(self, msg):
        self.sent.append(msg)

    def quit(self):
        pass


@pytest.fixture()
def fake_mail(monkeypatch):
    from app.mail import service

    FakeImap.folders = {"INBOX": {}, "INBOX.Sent": {}}
    FakeImap.appended = []
    FakeSmtp.sent = []
    monkeypatch.setattr(service, "imap_factory", FakeImap)
    monkeypatch.setattr(service, "smtp_factory", FakeSmtp)
    return FakeImap


def _account(client, **kw):
    data = {"email": "biuro@margot.test", "display_name": "Margot", "username": "", "password": "tajne-haslo-123",
            "imap_host": "imap.test", "imap_port": "993", "smtp_host": "smtp.test", "smtp_port": "465",
            "smtp_security": "ssl", "active": "1", "signature": "Arkadiusz Erdmann"}
    data.update(kw)
    r = client.post("/ustawienia/poczta", data=data, follow_redirects=False)
    assert r.status_code == 303, r.text
    page = client.get("/ustawienia/poczta").text
    assert "biuro@margot.test" in page and "tajne-haslo-123" not in page
    from app.db import SessionLocal
    from app.models import MailAccount

    with SessionLocal() as db:
        acc = db.query(MailAccount).one()
        assert acc.password_enc and "tajne" not in acc.password_enc
        return acc.id


def test_sync_links_contractor_and_invoice(client, fake_mail):
    inv_id = _new_invoice(client, "vat", buyer_name="Jan Kowalski")  # FV/1/01/2027, kontrahent zapisany
    from app.db import SessionLocal
    from app.models import Contractor, Invoice

    with SessionLocal() as db:
        inv = db.get(Invoice, inv_id)
        c = db.get(Contractor, inv.contractor_id)
        c.email = "jan@kowalski.test, biuro@kowalski.test"
        db.commit()
        cid = c.id
    acc_id = _account(client)
    fake_mail.folders["INBOX"] = {
        5: _raw(5, "Jan Kowalski <Biuro@Kowalski.test>", "biuro@margot.test", "Pytanie o FV/1/01/2027", "Dzień dobry,\nkiedy auto?"),
        6: _raw(6, "Sklep <news@sklep.test>", "biuro@margot.test", "Promocja", "", html="<p>Super <b>oferta</b></p><script>x()</script>",
                attach=("cennik.pdf", b"%PDF-1.4 test")),
    }
    fake_mail.folders["INBOX.Sent"] = {3: _raw(3, "biuro@margot.test", "jan@kowalski.test", "Oferta", "W załączniku")}
    r = client.post("/poczta/odswiez")
    assert "Nowych wiadomości: 3" in r.text
    page = client.get("/poczta").text
    assert "Pytanie o FV/1/01/2027" in page and "Promocja" in page and "Jan Kowalski" in page

    from app.models import MailMessage
    with SessionLocal() as db:
        msgs = {m.subject: m for m in db.query(MailMessage)}
        q = msgs["Pytanie o FV/1/01/2027"]
        assert q.contractor_id == cid and q.invoice_id == inv_id and q.direction == "in"
        promo = msgs["Promocja"]
        assert promo.contractor_id is None and "Super oferta" in promo.body_text and "x()" not in promo.body_text
        assert promo.attachments[0].filename == "cennik.pdf"
        assert msgs["Oferta"].direction == "out" and msgs["Oferta"].contractor_id == cid
        qid, pid, att = q.id, promo.id, promo.attachments[0].id

    # Ponowne pobranie nie dubluje, nowy UID dochodzi
    fake_mail.folders["INBOX"][7] = _raw(7, "jan@kowalski.test", "biuro@margot.test", "Re: oferta", "ok")
    assert "Nowych wiadomości: 1" in client.post("/poczta/odswiez").text

    view = client.get(f"/poczta/{qid}").text
    assert "kiedy auto?" in view and "Odpowiedz" in view
    h = client.get(f"/poczta/{pid}/html")
    assert "default-src 'none'" in h.headers["content-security-policy"] and h.headers["x-frame-options"] == "SAMEORIGIN"
    a = client.get(f"/poczta/zalacznik/{att}")
    assert a.content == b"%PDF-1.4 test" and "attachment" in a.headers["content-disposition"]
    assert "Pytanie o FV/1/01/2027" in client.get(f"/kontrahenci/{cid}").text
    assert "Korespondencja" in client.get(f"/faktury/{inv_id}").text

    # Odpowiedz
    form = client.get(f"/poczta/nowa?odpowiedz={qid}").text
    assert "Re: Pytanie o FV/1/01/2027" in form and "biuro@kowalski.test" in form
    r = client.post("/poczta/nowa", data={"account_id": str(acc_id), "to": "biuro@kowalski.test", "cc": "",
                                          "subject": "Re: Pytanie", "body": "Jutro.", "in_reply_to": "<m5@test.pl>",
                                          "invoice_id": ""}, follow_redirects=False)
    assert r.status_code == 303
    sent = FakeSmtp.sent[-1]
    # Podpis skrzynki nie jest juz doklejany (wlasciciel 2.12.2026: podpis i stopka tylko w tresci szablonu).
    assert sent["In-Reply-To"] == "<m5@test.pl>" and "Arkadiusz Erdmann" not in sent.get_content()
    assert FakeImap.appended and FakeImap.appended[-1][0] == '"INBOX.Sent"'


def test_send_invoice_by_email(client, fake_mail):
    inv_id = _new_invoice(client, "vat")
    acc_id = _account(client)
    form = client.get(f"/poczta/nowa?faktura={inv_id}").text
    assert "FV/1/01/2027" in form and "Załącz PDF" in form
    r = client.post("/poczta/nowa", data={"account_id": str(acc_id), "to": "klient@test.pl", "cc": "",
                                          "subject": "Faktura FV/1/01/2027", "body": "W załączniku faktura.",
                                          "in_reply_to": "", "invoice_id": str(inv_id), "attach_invoice": "1"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/faktury/{inv_id}"
    msg = FakeSmtp.sent[-1]
    att = [p for p in msg.iter_attachments()]
    assert att[0].get_filename() == "FV-1-01-2027.pdf" and att[0].get_content()[:4] == b"%PDF"
    page = client.get(f"/faktury/{inv_id}").text
    assert "Korespondencja" in page and "Faktura FV/1/01/2027" in page
    # zly adres
    r = client.post("/poczta/nowa", data={"account_id": str(acc_id), "to": "to-nie-adres", "subject": "x", "body": "",
                                          "invoice_id": "", "in_reply_to": "", "cc": ""})
    assert "Niepoprawny adres" in r.text


def test_mail_requires_own_company(client, fake_mail):
    _account(client)
    client.post("/firma/2")
    assert "Nie ma jeszcze skrzynki" in client.get("/poczta").text


def test_mail_logo_only_where_placed(client, fake_mail):
    """Logo firmy nie dochodzi samo; jest tylko w miejscu znacznika {logo} / [logo firmy] (np. stopka w szablonie)."""
    import io

    from PIL import Image

    from app.db import SessionLocal
    from app.models import Company
    buf = io.BytesIO()
    Image.new("RGB", (120, 40), (10, 143, 220)).save(buf, "PNG")
    with SessionLocal() as db:
        c = db.get(Company, 1)
        c.logo, c.logo_type = buf.getvalue(), "image/png"
        db.commit()
    acc_id = _account(client)
    client.post("/poczta/nowa", data={"account_id": str(acc_id), "to": "klient@test.pl", "cc": "", "subject": "Oferta",
                                      "body": "Dzień dobry,\nbez logo.", "in_reply_to": "", "invoice_id": ""})
    msg = FakeSmtp.sent[-1]
    assert msg.get_body(("html",)) is None and not any(p.get_content_type() == "image/png" for p in msg.walk())
    client.post("/poczta/nowa", data={"account_id": str(acc_id), "to": "klient@test.pl", "cc": "", "subject": "Oferta",
                                      "body": "Dzień dobry,\nw załączniku <oferta>.\n\nStopka\n[logo firmy]\n",
                                      "in_reply_to": "", "invoice_id": ""})
    msg = FakeSmtp.sent[-1]
    html_part = msg.get_body(("html",))
    assert "&lt;oferta&gt;" in html_part.get_content() and "cid:" in html_part.get_content()
    assert any(p.get_content_type() == "image/png" for p in msg.walk())
    plain = msg.get_body(("plain",)).get_content()
    assert "w załączniku <oferta>" in plain and "[logo firmy]" not in plain
    from app import mail_templates
    assert mail_templates.render("Pozdrawiam\n{logo}", {"logo": mail_templates.LOGO_MARK}) == "Pozdrawiam\n[logo firmy]"


def test_contractor_card_mail_sms_timeline(client, fake_mail):
    import datetime as dt

    from app.db import SessionLocal
    from app.models import Contractor, MailAttachment, MailMessage, SmsMessage
    acc_id = _account(client)
    r = client.post("/kontrahenci/nowy", data={"name": "Muzeum Test", "is_company": "1", "email": "muzeum@test.pl",
                                              "phone": "600 100 200", "country": "PL", "customer_type": "CUSTOMER",
                                              "regon": "000286166", "next_contact": "2020-01-01"},
                    follow_redirects=False)
    with SessionLocal() as db:
        c = db.query(Contractor).filter_by(name="Muzeum Test").one()
        cid = c.id
        assert c.customer_type == "CUSTOMER" and c.regon == "000286166" and c.next_contact == dt.date(2020, 1, 1)
        m = MailMessage(account_id=acc_id, direction="in", folder="INBOX", subject="Zapytanie o kamerę",
                        from_addr="muzeum@test.pl", from_name="Muzeum", to_addrs="biuro@margot.test",
                        date=dt.datetime(2026, 11, 20, 10, 0), body_text="Prosimy o ofertę.")
        m.attachments.append(MailAttachment(filename="plan.pdf", content_type="application/pdf", size=2048, data=b"%PDF"))
        db.add(m)
        db.commit()
        mid = m.id
    assert "kontakt" in client.get("/kontrahenci?widok=kontakt").text and "Muzeum Test" in client.get("/kontrahenci?widok=kontakt").text
    card = client.get(f"/kontrahenci/{cid}").text
    for part in ("Zapytanie o kamerę", "Prosimy o ofertę.", "plan.pdf", f"/poczta/nowa?odpowiedz={mid}",
                 'id="sms"', "Wyślij SMS", 'id="os"', "REGON 000286166", "Klient", "Napisz e-mail"):
        assert part in card, part
    # e-mail z karty wraca na karte
    r = client.post("/poczta/nowa", data={"account_id": str(acc_id), "to": "muzeum@test.pl", "subject": "Oferta",
                                          "body": "W załączeniu.", "back": f"/kontrahenci/{cid}#maile"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/kontrahenci/{cid}#maile"
    # SMS: zapisany w historii, czeka na bramke
    r = client.post(f"/kontrahenci/{cid}/sms", data={"phone": "600 100 200", "body": "Przypominamy o przeglądzie."})
    assert "czeka" in r.text or "bramki" in r.text
    with SessionLocal() as db:
        x = db.query(SmsMessage).one()
        assert x.phone == "+48600100200" and x.status == "waiting" and x.contractor_id == cid
    card = client.get(f"/kontrahenci/{cid}").text
    assert "Przypominamy o przeglądzie." in card and "czeka na bramkę SMS" in card
    assert "Podaj poprawny numer" in client.post(f"/kontrahenci/{cid}/sms", data={"phone": "12", "body": "x"}).text
    # inna firma nie wysle SMS-a z cudzego kontrahenta
    client.post("/firma/2")
    assert client.post(f"/kontrahenci/{cid}/sms", data={"phone": "600100200", "body": "x"}).status_code == 404
    client.post("/firma/1")


def test_alias_mailbox_is_separate(client, fake_mail):
    """Alias Google Workspace (adres != login) to osobna skrzynka: tylko maile na alias; glowna pomija je."""
    from app.db import SessionLocal
    from app.mail import service
    from app.models import MailAccount, MailMessage

    main_id = _account(client, email="biuro@margot.test", username="biuro@margot.test")
    r = client.post("/ustawienia/poczta", data={
        "email": "info@alias.test", "display_name": "Alias", "username": "biuro@margot.test",
        "password": "tajne-haslo-123", "imap_host": "imap.test", "imap_port": "993", "smtp_host": "smtp.test",
        "smtp_port": "465", "smtp_security": "ssl", "active": "1"}, follow_redirects=False)
    assert r.status_code == 303
    assert "alias konta biuro@margot.test" in client.get("/ustawienia/poczta").text
    fake_mail.folders["INBOX"] = {
        1: _raw(1, "Jan <jan@x.test>", "biuro@margot.test", "Do glownej", "a"),
        2: _raw(2, "Ola <ola@y.test>", "info@alias.test", "Do aliasu", "b"),
        3: _raw(3, "Ewa <ewa@z.test>", "biuro@margot.test, info@alias.test", "Do obu", "c"),
    }
    fake_mail.folders["INBOX.Sent"] = {
        4: _raw(4, "Alias <info@alias.test>", "ola@y.test", "Re: Do aliasu", "d"),
        5: _raw(5, "Margot <biuro@margot.test>", "jan@x.test", "Re: Do glownej", "e"),
    }
    with SessionLocal() as db:
        alias = db.query(MailAccount).filter(MailAccount.email == "info@alias.test").one()
        assert service.alias_address(alias) == "info@alias.test"
        for acc in db.query(MailAccount).all():
            service.sync_account(db, acc)
        db.commit()
        subj = lambda aid: sorted(m.subject for m in db.query(MailMessage).filter(MailMessage.account_id == aid))
        assert subj(main_id) == ["Do glownej", "Do obu", "Re: Do glownej"]
        assert subj(alias.id) == ["Do aliasu", "Do obu", "Re: Do aliasu"]
        sent = service.send(db, alias, "ola@y.test", "Odpowiedz", "tresc")
        assert sent is not None and sent.account_id == alias.id
    assert "info@alias.test" in FakeSmtp.sent[-1]["From"]


def test_spam_moves_on_server_and_block_sender(client, fake_mail, monkeypatch):
    from app.db import SessionLocal
    from app.mail import service
    from app.models import MailAccount, MailBlock, MailMessage

    moved = []

    class SpamImap(FakeImap):
        def list(self):
            return "OK", [b'(\\HasNoChildren) "/" "INBOX"', b'(\\HasNoChildren \\Sent) "/" "[Gmail]/Sent Mail"',
                          b'(\\HasNoChildren \\Junk) "/" "[Gmail]/Spam"']

        def uid(self, cmd, *args):
            if cmd == "MOVE":
                moved.append((self.cur, args))
                return "OK", []
            return super().uid(cmd, *args)

    monkeypatch.setattr(service, "imap_factory", SpamImap)
    _account(client)
    SpamImap.folders = {"INBOX": {
        1: _raw(1, "Spamer <promo@spam.test>", "biuro@margot.test", "Wygrałeś!", "kliknij"),
        2: _raw(2, "Inny <inny@spam.test>", "biuro@margot.test", "Też spam", "x"),
        3: _raw(3, "Jan <jan@ok.test>", "biuro@margot.test", "Normalny", "dzień dobry")}, "[Gmail]/Sent Mail": {}}
    with SessionLocal() as db:
        service.sync_account(db, db.query(MailAccount).one())
        db.commit()
        mid = db.query(MailMessage).filter_by(subject="Wygrałeś!").one().id
        mid2 = db.query(MailMessage).filter_by(subject="Też spam").one().id
    assert "Spam" in client.get(f"/poczta/{mid}").text
    client.post(f"/poczta/{mid}/spam")
    assert moved == [("INBOX", ("1", '"[Gmail]/Spam"'))]
    client.post(f"/poczta/{mid2}/blokuj", data={"domena": "1"})
    with SessionLocal() as db:
        assert [m.subject for m in db.query(MailMessage)] == ["Normalny"]
        assert [b.pattern for b in db.query(MailBlock)] == ["@spam.test"]
        acc = db.query(MailAccount).one()
        acc.sync_state = "{}"
        service.sync_account(db, acc)
        db.commit()
        assert sorted(m.subject for m in db.query(MailMessage)) == ["Normalny"]
        bid = db.query(MailBlock).one().id
    assert "@spam.test" in client.get("/ustawienia/poczta").text
    client.post(f"/ustawienia/poczta/blokady/{bid}/usun")
    client.post("/firma/2")
    assert client.post(f"/poczta/{mid2}/spam").status_code == 404


def test_folders_archive_drafts(client, fake_mail):
    from app.db import SessionLocal
    from app.mail import service
    from app.models import MailAccount, MailMessage
    acc_id = _account(client)
    fake_mail.folders["INBOX"] = {1: _raw(1, "Jan <jan@ok.test>", "biuro@margot.test", "Pytanie", "treść")}
    with SessionLocal() as db:
        service.sync_account(db, db.get(MailAccount, acc_id))
        db.commit()
        mid = db.query(MailMessage).one().id
    page = client.get("/poczta").text
    for f in ("Odebrane", "Wysłane", "Robocze", "Archiwum", "Spam"):
        assert f in page
    assert "Pytanie" in page and "mrow" in page
    client.post(f"/poczta/{mid}/archiwum")
    assert "Pytanie" not in client.get("/poczta").text and "Pytanie" in client.get("/poczta?f=archiwum").text
    client.post(f"/poczta/{mid}/archiwum")
    assert "Pytanie" in client.get("/poczta").text
    r = client.post("/poczta/nowa", data={"account_id": str(acc_id), "to": "", "cc": "", "subject": "Szkic oferty",
                                          "body": "do dokończenia", "in_reply_to": "", "invoice_id": "", "action": "draft"},
                    follow_redirects=False)
    assert r.status_code == 303 and not FakeSmtp.sent
    assert "Szkic oferty" in client.get("/poczta?f=robocze").text
    with SessionLocal() as db:
        did = db.query(MailMessage).filter_by(direction="drf").one().id
    assert "do dokończenia" in client.get(f"/poczta/nowa?robocza={did}").text
    client.post("/poczta/nowa", data={"account_id": str(acc_id), "to": "k@test.pl", "cc": "", "subject": "Szkic oferty",
                                      "body": "gotowe", "in_reply_to": "", "invoice_id": "", "draft_id": str(did)})
    assert FakeSmtp.sent
    with SessionLocal() as db:
        assert db.query(MailMessage).filter_by(direction="drf").count() == 0
    assert "Szkic oferty" in client.get("/poczta?f=wyslane").text


def test_order_to_supplier_without_prices(client, fake_mail):
    from test_orders import _order

    acc_id = _account(client)
    zid = _order(client, direction="purchase", title="Kamery od dostawcy")
    assert client.get(f"/zamowienia/{zid}").text.count("Wyślij do dostawcy") >= 1
    r = client.get(f"/zamowienia/{zid}/pdf?ceny=0")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    form = client.get(f"/poczta/nowa?zamowienie={zid}").text
    assert "Zamówienie do dostawcy" in form and 'name="order_id"' in form
    assert 'name="order_prices" value="1" checked' not in form
    r = client.post("/poczta/nowa", data={"account_id": str(acc_id), "to": "dostawca@test.pl", "cc": "",
                                          "subject": "Zamówienie", "body": "Prosimy o potwierdzenie.",
                                          "in_reply_to": "", "invoice_id": "", "order_id": str(zid),
                                          "attach_order": "1"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    att = list(FakeSmtp.sent[-1].iter_attachments())
    assert att[0].get_filename().endswith("-bez-cen.pdf") and att[0].get_content()[:4] == b"%PDF"


def test_old_history_backfilled_from_all_mail(client, fake_mail, monkeypatch):
    """Gmail: starsze maile (tez zarchiwizowane) dochodza paczkami z [Gmail]/All Mail; zalacznik pobierany przy otwarciu."""
    from app.db import SessionLocal
    from app.mail import service
    from app.models import MailAccount, MailAttachment, MailMessage

    class GmailImap(FakeImap):
        def list(self):
            return "OK", [b'(\\HasNoChildren) "/" "INBOX"', b'(\\HasNoChildren \\Sent) "/" "[Gmail]/Sent Mail"',
                          b'(\\HasNoChildren \\All) "/" "[Gmail]/All Mail"']

    monkeypatch.setattr(service, "imap_factory", GmailImap)
    monkeypatch.setattr(service, "FIRST_SYNC_MAX", 1)
    monkeypatch.setattr(service, "BACKFILL_BATCH", 2)
    _account(client)
    new = _raw(50, "Nowy <nowy@firma.test>", "biuro@margot.test", "Nowy mail", "x")
    fake_mail.folders["INBOX"] = {50: new}
    fake_mail.folders["[Gmail]/Sent Mail"] = {}
    fake_mail.folders["[Gmail]/All Mail"] = {
        1: _raw(1, "Honorata <h.k@polipol.test>", "biuro@margot.test", "Stary 1", "a", attach=("stary.pdf", b"%PDF-old")),
        2: _raw(2, "biuro@margot.test", "h.k@polipol.test", "Odp stara", "b"),
        3: _raw(3, "Honorata <h.k@polipol.test>", "biuro@margot.test", "Stary 3", "c"),
        4: new,
    }
    client.post("/poczta/odswiez")
    client.post("/poczta/odswiez")
    with SessionLocal() as db:
        subj = {m.subject: m.direction for m in db.query(MailMessage)}
        assert subj == {"Nowy mail": "in", "Stary 3": "in", "Odp stara": "out", "Stary 1": "in"}
        assert service.history_status(db.query(MailAccount).one()) == "done"
        att = db.query(MailAttachment).one()
        assert att.data is None and att.filename == "stary.pdf"
        aid = att.id
    r = client.get(f"/poczta/zalacznik/{aid}")
    assert r.status_code == 200 and r.content == b"%PDF-old"


def test_read_state_list_counter_and_server(client, fake_mail, monkeypatch):
    """Otwarcie maila: lista bez pogrubienia, licznik Odebranych mniejszy, \\Seen na serwerze przy pobraniu;
    przeczytany w innym programie staje sie przeczytany w Sygnavo; powrot do listy, z ktorej przyszlismy."""
    from app.db import SessionLocal
    from app.mail import service
    from app.models import MailAccount, MailMessage

    stored = []

    class FlagImap(FakeImap):
        unseen = set()

        def uid(self, cmd, *args):
            msgs = self.folders.get(self.cur, {})
            if cmd == "FETCH":
                u = int(args[0])
                fl = b"" if u in self.unseen else b"\\Seen"
                return "OK", [(f"{u} (UID {u} FLAGS (".encode() + fl + b") BODY[] {1}", msgs[u]), b")"]
            if cmd == "SEARCH" and args[-1] == "UNSEEN":
                return "OK", [" ".join(str(u) for u in sorted(self.unseen) if u in msgs).encode()]
            if cmd == "STORE":
                stored.append((self.cur, args))
                for u in args[0].split(","):
                    self.unseen.discard(int(u))
                return "OK", []
            return super().uid(cmd, *args)

    monkeypatch.setattr(service, "imap_factory", FlagImap)
    acc_id = _account(client)
    fake_mail.folders["INBOX"] = {
        1: _raw(1, "Jan <jan@ok.test>", "biuro@margot.test", "Pierwszy", "a"),
        2: _raw(2, "Ewa <ewa@ok.test>", "biuro@margot.test", "Drugi", "b"),
        3: _raw(3, "Ola <ola@ok.test>", "biuro@margot.test", "Trzeci", "c")}
    FlagImap.unseen = {1, 2, 3}

    def sync():
        with SessionLocal() as db:
            service.sync_account(db, db.get(MailAccount, acc_id))
            db.commit()

    sync()
    with SessionLocal() as db:
        ids = {m.subject: m.id for m in db.query(MailMessage)}
    page = client.get("/poczta")
    assert page.headers["cache-control"] == "no-store, no-transform" and "pageshow" in page.text
    assert page.text.count('class="mrow unread') == 3 and "Odebrane<b>3</b>" in page.text

    view = client.get(f"/poczta/{ids['Pierwszy']}", headers={"referer": "http://testserver/poczta?f=odebrane&q=Pierw"}).text
    assert 'href="/poczta?f=odebrane&amp;q=Pierw">← Wróć do listy' in view
    # "Wroc do listy" i "Odpowiedz" maja te sama szerokosc (wlasciciel 1.12.2026).
    assert 'class="btn reply eqw" href="/poczta/nowa?odpowiedz=' in view  # zielony (2.12.2026)
    # "Wroc do listy" niebieski, w tym samym wierszu, przed "Odpowiedz" (wlasciciel 2.12.2026).
    back = '<a class="btn primary eqw" href="/poczta?f=odebrane&amp;q=Pierw">← Wróć do listy</a>'
    assert view.count("← Wróć do listy") == 1 and back in view
    row = view[view.index(back):view.index("/poczta/nowa?odpowiedz=")]
    assert "</div>" not in row and view.index("<h1>") < view.index(back)
    page = client.get("/poczta").text
    assert page.count('class="mrow unread') == 2 and "Odebrane<b>2</b>" in page
    with SessionLocal() as db:
        m = db.get(MailMessage, ids["Pierwszy"])
        assert m.seen and m.seen_push
    # Bez strony listy w naglowku: powrot do folderu wiadomosci.
    assert 'href="/poczta?f=odebrane">← Wróć do listy' in client.get(f"/poczta/{ids['Pierwszy']}").text

    # Rozwiniecie na karcie kontrahenta / liscie (POST w tle).
    assert client.post(f"/poczta/{ids['Drugi']}/przeczytany").status_code == 204

    # Mail Trzeci przeczytany w Gmailu na telefonie.
    FlagImap.unseen.discard(3)
    sync()
    assert stored == [("INBOX", ("1,2", "+FLAGS", "(\\Seen)"))]
    assert FlagImap.unseen == set()
    with SessionLocal() as db:
        assert all(m.seen and not m.seen_push for m in db.query(MailMessage))
    page = client.get("/poczta").text
    assert "unread" not in page.split('<div class="card mlist')[1] and "Odebrane<b>" not in page
    # Kolejne pobranie nic juz nie oznacza na serwerze.
    sync()
    assert len(stored) == 1
    # Cudza firma nie oznaczy maila.
    client.post("/firma/2")
    assert client.post(f"/poczta/{ids['Drugi']}/przeczytany").status_code == 404


def test_mail_view_without_invoice_field(client, fake_mail):
    from app.db import SessionLocal
    from app.mail import service
    from app.models import MailAccount, MailMessage
    acc_id = _account(client)
    fake_mail.folders["INBOX"] = {1: _raw(1, "Instagram <no-reply@ig.test>", "biuro@margot.test", "Kod", "123")}
    with SessionLocal() as db:
        service.sync_account(db, db.get(MailAccount, acc_id))
        db.commit()
        mid = db.query(MailMessage).one().id
    view = client.get(f"/poczta/{mid}").text
    # Wlasciciel 2026-11-29: bez pola "numer faktury / Przypisz" w podgladzie maila (powiazanie automatyczne zostaje).
    assert "numer faktury" not in view and "Przypisz" not in view and "/przypisz" not in view


def test_password_pasted_with_spaces_is_trimmed(client, fake_mail):
    from app import secretbox
    from app.db import SessionLocal
    from app.models import MailAccount

    _account(client, password=" tajne-haslo-123 \n")
    with SessionLocal() as db:
        assert secretbox.open_(db.query(MailAccount).one().password_enc) == "tajne-haslo-123"
