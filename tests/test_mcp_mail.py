"""Poczta przez konektor Claude: skrzynki firmy, wyszukiwanie, odczyt, wysylka (uprawnienie issue)."""
import datetime as dt

from tests.test_mcp import call, connect


def _setup(db):
    from app import secretbox
    from app.models import Company, MailAccount, MailMessage

    c = db.query(Company).order_by(Company.id).first()
    acc = MailAccount(company_id=c.id, email="biuro@firma.pl", display_name="Biuro", imap_host="imap.x", smtp_host="smtp.x",
                      username="biuro@firma.pl", password_enc=secretbox.seal("h"), sync_state="{}", last_error="")
    db.add(acc)
    db.flush()
    db.add(MailMessage(account_id=acc.id, direction="in", subject="Zapytanie o ofertę", from_addr="klient@abc.pl",
                       from_name="Klient", to_addrs="biuro@firma.pl", date=dt.datetime(2026, 11, 20, 10, 0),
                       body_text="Dzień dobry, proszę o ofertę na kamery."))
    db.commit()
    return c.short_name


def test_mail_tools_read_and_send(client, monkeypatch):
    from app.db import SessionLocal
    from app.mail import service as mail

    with SessionLocal() as db:
        firm = _setup(db)
    _, tok = connect(client, scopes=("read", "write"))
    t = tok["access_token"]
    boxes = call(client, t, "list_mailboxes", company=firm)["structuredContent"]["mailboxes"]
    assert boxes[0]["email"] == "biuro@firma.pl"
    found = call(client, t, "search_mails", company=firm, query="ofert")["structuredContent"]["mails"]
    assert found and found[0]["subject"] == "Zapytanie o ofertę" and "kamery" in found[0]["snippet"]
    one = call(client, t, "get_mail", mail_id=found[0]["id"])["structuredContent"]["mail"]
    assert "proszę o ofertę" in one["body"]
    # bez uprawnienia issue wysylka jest zablokowana
    r = call(client, t, "send_email", company=firm, to="klient@abc.pl", subject="Oferta", body="W załączeniu")
    assert r["isError"]
    sent = []

    class FakeSMTP:
        def send_message(self, msg):
            sent.append(msg)

        def quit(self):
            pass

    monkeypatch.setattr(mail, "connect_smtp", lambda acc: FakeSMTP())
    monkeypatch.setattr(mail, "connect_imap", lambda acc: (_ for _ in ()).throw(OSError("brak")))
    _, tok2 = connect(client, scopes=("read", "write", "issue"))
    r = call(client, tok2["access_token"], "send_email", company=firm, to="klient@abc.pl", subject="Oferta",
             body="W załączeniu oferta.")
    assert not r["isError"], r
    assert sent and sent[0]["To"] == "klient@abc.pl" and "biuro@firma.pl" in sent[0]["From"]
    names = [m["subject"] for m in call(client, t, "search_mails", company=firm)["structuredContent"]["mails"]]
    assert "Oferta" in names  # wyslany mail jest w historii


def test_send_email_in_mailbox_default_template(client, monkeypatch):
    """template=true: tresc idzie w domyslny szablon ogolny skrzynki (w miejsce pustych linii), z jej stopka;
    dry_run zwraca podglad i niczego nie wysyla ani nie zapisuje (wlasciciel 4.12.2026)."""
    from app.db import SessionLocal
    from app.mail import service as mail
    from app.models import EmailTemplate, MailAccount, MailMessage

    with SessionLocal() as db:
        firm = _setup(db)
        acc = db.query(MailAccount).filter_by(email="biuro@firma.pl").one()
        db.add(EmailTemplate(company_id=acc.company_id, account_id=acc.id, kind="general", name="Biuro",
                             subject="", body="", is_default=True,
                             body_html="<p>Dzień dobry,</p><p><br></p><p><br></p><p>Pozdrawiam</p>"
                                       "<div>STOPKA-BIURO {firma}</div>"))
        db.commit()
        before = db.query(MailMessage).count()
    sent = []

    class FakeSMTP:
        def send_message(self, msg):
            sent.append(msg)

        def quit(self):
            pass

    monkeypatch.setattr(mail, "connect_smtp", lambda acc: FakeSMTP())
    monkeypatch.setattr(mail, "connect_imap", lambda acc: (_ for _ in ()).throw(OSError("brak")))
    _, tok = connect(client, scopes=("read", "write", "issue"))
    t = tok["access_token"]
    r = call(client, t, "send_email", company=firm, mailbox="biuro@firma.pl", to="klient@abc.pl", subject="Re: Pytanie",
             body="Pakiet +100 GB kosztuje 49 zł.", template=True, dry_run=True)
    assert not r["isError"], r
    prev = r["structuredContent"]
    assert prev["dry_run"] and not prev["sent"] and not sent
    h = prev["body_html"]
    assert h.index("Dzień dobry,") < h.index("Pakiet +100 GB") < h.index("Pozdrawiam") < h.index("STOPKA-BIURO")
    with SessionLocal() as db:
        assert db.query(MailMessage).count() == before  # podglad nie trafia do historii
    r = call(client, t, "send_email", company=firm, mailbox="biuro@firma.pl", to="klient@abc.pl", subject="Re: Pytanie",
             body="Pakiet +100 GB kosztuje 49 zł.", template=True)
    assert not r["isError"], r
    html_part = sent[0].get_body(("html",)).get_content()
    assert "Pakiet +100 GB" in html_part and "STOPKA-BIURO" in html_part
    text_part = sent[0].get_body(("plain",)).get_content()
    assert "Pakiet +100 GB" in text_part and "Pozdrawiam" in text_part


def test_send_email_template_missing_is_error(client, monkeypatch):
    from app.db import SessionLocal

    with SessionLocal() as db:
        firm = _setup(db)
    _, tok = connect(client, scopes=("read", "write", "issue"))
    r = call(client, tok["access_token"], "send_email", company=firm, mailbox="biuro@firma.pl", to="klient@abc.pl",
             subject="X", body="Treść", template=True, dry_run=True)
    assert r["isError"] and "szablonu" in str(r)


def test_send_email_company_by_nip_and_preview_logo(client):
    """Firma po NIP (tez z kreskami / PL) i logo marki w podgladzie dry_run zamiast "[logo firmy]" (4.12.2026)."""
    from app.db import SessionLocal
    from app.models import Company, EmailTemplate, MailAccount

    with SessionLocal() as db:
        _setup(db)
        acc = db.query(MailAccount).filter_by(email="biuro@firma.pl").one()
        c = db.get(Company, acc.company_id)
        c.logo, c.logo_type = b"\x89PNG\r\n\x1a\nLOGO", "image/png"
        nip = c.nip
        db.add(EmailTemplate(company_id=acc.company_id, account_id=acc.id, kind="general", name="Biuro",
                             subject="", body="", is_default=True,
                             body_html="<p>Dzień dobry,</p><p><br></p><p><br></p><p>Pozdrawiam</p><div>{logo}</div>"))
        db.commit()
    assert nip
    _, tok = connect(client, scopes=("read", "write", "issue"))
    t = tok["access_token"]
    pretty = f"PL {nip[:3]}-{nip[3:6]}-{nip[6:8]}-{nip[8:]}"
    for ref in (nip, pretty):
        assert call(client, t, "list_mailboxes", company=ref)["structuredContent"]["mailboxes"][0]["email"] == "biuro@firma.pl"
    r = call(client, t, "send_email", company=nip, mailbox="biuro@firma.pl", to="klient@abc.pl", subject="Re: X",
             body="Treść.", template=True, dry_run=True)
    assert not r["isError"], r
    h = r["structuredContent"]["body_html"]
    assert "[logo firmy]" not in h and 'src="data:image/png;base64,' in h
