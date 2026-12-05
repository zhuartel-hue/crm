"""Historia maili z Firmao: import do skrzynki-archiwum, powiazania, brak duplikatow, laczenie z IMAP."""
import gzip
import json

MAILS = [
    {"id": 1, "box": "OUTBOX", "mailAccount": {"id": 2, "label": "ipkam"}, "sender": "info@ipkam.test",
     "senderLabel": "ipkam", "to": ["anna@klient.test"], "subject": "Oferta 2026/10/007",
     "sentDate": "2026-11-25T12:03:22Z", "customer": {"id": 10}, "read": True,
     "htmlContent": "<div><p>Dzień dobry, w załączniku oferta.</p></div>"},
    {"id": 2, "box": "INBOX", "mailAccount": {"id": 2, "label": "ipkam"}, "sender": "Jan <jan@klient.test>",
     "senderLabel": "Jan", "to": ["info@ipkam.test"], "subject": "Re: Oferta", "sentDate": "2026-11-26T08:00:00Z",
     "read": False, "contentMarkdown": "Dziękuję, akceptuję."},
    {"id": 3, "box": "DRAFTS", "mailAccount": {"id": 2}, "sender": "info@ipkam.test", "subject": "szkic"},
    {"id": 4, "box": "INBOX", "mailAccount": {"id": 2}, "sender": "promo@spam.test", "to": ["info@ipkam.test"],
     "subject": "Wygrałeś", "sentDate": "2026-11-27T08:00:00Z", "tags": [{"id": 1, "label": "Spam"}]},
]


def _write(tmp_path, rows):
    p = tmp_path / "maile.jsonl.gz"
    with gzip.open(p, "wt", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    return str(p)


def _setup(db):
    from app.models import Company, Contractor, Invoice

    margot = db.query(Company).filter_by(nip="5551859956").one()
    c = Contractor(company_id=margot.id, name="Klient Sp. z o.o.", source_ref="firmao:10", email="biuro@klient.test",
                   notes="")
    db.add(c)
    from app.models import CompanyBrand
    db.add(CompanyBrand(company_id=margot.id, name="IPKAM"))
    db.flush()
    return margot, c


def test_import_mails(client, tmp_path):
    from app import firmao_mails
    from app.db import SessionLocal
    from app.models import MailAccount, MailMessage

    path = _write(tmp_path, MAILS)
    with SessionLocal() as db:
        margot, c = _setup(db)
        s = firmao_mails.import_mails(db, path, margot, log=lambda *_: None)
        db.commit()
        assert s["dodane"] == 3 and s["pominiete"] == 1 and s["skrzynki_nowe"] == 1
        acc = db.query(MailAccount).filter_by(email="info@ipkam.test").one()
        assert acc.active is False and acc.company_id == margot.id and not acc.smtp_host
        assert acc.brand is not None and acc.brand.name == "IPKAM"
        out = db.query(MailMessage).filter_by(uid=1, folder="firmao").one()
        assert out.direction == "out" and out.contractor_id == c.id and "oferta" in out.body_text
        assert out.date.hour == 13  # 12:03 UTC = 13:03 w Polsce
        inn = db.query(MailMessage).filter_by(uid=2).one()
        # po domenie klient.test: "cala firma" na karcie kontrahenta
        assert inn.direction == "in" and inn.from_addr == "jan@klient.test" and inn.seen is False
        assert inn.body_text == "Dziękuję, akceptuję."
        assert db.query(MailMessage).filter_by(uid=4).one().box == "spam"
        cid = c.id

        # ponowny import: bez duplikatow
        s2 = firmao_mails.import_mails(db, path, margot, log=lambda *_: None)
        db.commit()
        assert s2["dodane"] == 0 and s2["zaktualizowane"] == 3
        assert db.query(MailMessage).count() == 3

    from app import mail_tools
    with SessionLocal() as db:
        found = mail_tools.search_mails(db, "Margot", contractor_id=cid)
        assert {m["subject"] for m in found} == {"Oferta 2026/10/007"}
        assert [a["email"] for a in mail_tools.list_mailboxes(db, "Margot")] == []  # archiwum nie do wysylki

    page = client.get(f"/kontrahenci/{cid}/maile").text
    assert "Oferta 2026/10/007" in page and "Re: Oferta" in page and "Wygrałeś" not in page
    # ze skrzynki-archiwum nic sie nie wysyla
    assert "info@ipkam.test" not in client.get("/poczta/nowa").text


def test_imap_fills_firmao_mail(client, tmp_path):
    from app import firmao_mails
    from app.db import SessionLocal
    from app.mail import service
    from app.models import MailAccount, MailMessage

    path = _write(tmp_path, MAILS[1:2])
    with SessionLocal() as db:
        margot, _ = _setup(db)
        firmao_mails.import_mails(db, path, margot, log=lambda *_: None)
        db.commit()
        acc = db.query(MailAccount).one()
        raw = (b"From: Jan <jan@klient.test>\r\nTo: info@ipkam.test\r\nSubject: Re: Oferta\r\n"
               b"Date: Thu, 26 Nov 2026 09:01:00 +0100\r\nMessage-ID: <abc@klient.test>\r\n"
               b"Content-Type: text/plain; charset=utf-8\r\n\r\nPelna tresc z serwera\r\n")
        m = service.store(db, acc, raw, "INBOX", 77, "in")
        db.commit()
        assert db.query(MailMessage).count() == 1
        assert m.folder == "firmao" and m.message_id == "<abc@klient.test>" and "Pelna tresc" in m.body_text
        # i odwrotnie: kolejny import z Firmao nie dubluje i nie psuje tresci z IMAP
        firmao_mails.import_mails(db, path, margot, log=lambda *_: None)
        db.commit()
        assert db.query(MailMessage).count() == 1
        assert "Pelna tresc" in db.query(MailMessage).one().body_text


def test_settings_reuse_archive_account(client, tmp_path):
    from app import firmao_mails
    from app.db import SessionLocal
    from app.models import MailAccount

    with SessionLocal() as db:
        margot, _ = _setup(db)
        firmao_mails.import_mails(db, _write(tmp_path, MAILS[:1]), margot, log=lambda *_: None)
        db.commit()
    r = client.post("/ustawienia/poczta", data={
        "email": "INFO@ipkam.test", "display_name": "ipkam", "username": "", "password": "x", "imap_host": "imap.t",
        "imap_port": "993", "smtp_host": "smtp.t", "smtp_port": "465", "smtp_security": "ssl", "active": "1",
        "signature": ""}, follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        accs = db.query(MailAccount).filter_by(email="info@ipkam.test").all()
        assert len(accs) == 1 and accs[0].active and accs[0].imap_host == "imap.t"


def test_cli_dry_run(client, tmp_path, capsys):
    from app import firmao_mails
    from app.db import SessionLocal
    from app.models import MailMessage

    with SessionLocal() as db:
        _setup(db)
        db.commit()
    assert firmao_mails.main([_write(tmp_path, MAILS), "--firma", "555-185-99-56", "--dry-run"]) == 0
    assert "PROBA" in capsys.readouterr().out
    with SessionLocal() as db:
        assert db.query(MailMessage).count() == 0


def test_backfill_fills_bodies_without_duplicates(client, tmp_path, monkeypatch):
    """Pelna historia z IMAP: maile z Firmao dostaja tresc i zalaczniki, reszta dochodzi, nic sie nie dubluje."""
    from email.message import EmailMessage

    from app import firmao_mails, mail_backfill, secretbox
    from app.db import SessionLocal
    from app.mail import service
    from app.models import MailAccount, MailMessage
    from tests.test_mail import FakeImap

    def raw(frm, to, subj, date, body, att=None):
        m = EmailMessage()
        m["From"], m["To"], m["Subject"], m["Date"] = frm, to, subj, date
        m["Message-ID"] = f"<{abs(hash(subj + date))}@x>"
        m.set_content(body)
        if att:
            m.add_attachment(b"%PDF-1", maintype="application", subtype="pdf", filename=att)
        return m.as_bytes()

    class Imap(FakeImap):
        folders = {
            "INBOX": {5: raw("Jan <jan@klient.test>", "info@ipkam.test", "re:  OFERTA",  # inny zapis tematu
                             "Thu, 26 Nov 2026 09:01:00 +0100", "Treść z serwera", "umowa.pdf"),
                      6: raw("nowy@klient.test", "info@ipkam.test", "Starszy mail", "Mon, 02 Mar 2020 10:00:00 +0100",
                             "Dawno temu")},
            "INBOX.Sent": {},
        }

    monkeypatch.setattr(service, "imap_factory", Imap)
    with SessionLocal() as db:
        margot, _ = _setup(db)
        firmao_mails.import_mails(db, _write(tmp_path, MAILS[1:2]), margot, log=lambda *_: None)
        acc = db.query(MailAccount).one()
        acc.imap_host, acc.password_enc = "imap.t", secretbox.seal("x")
        db.commit()
        out = mail_backfill.backfill(db, acc, log=lambda *_: None)
        db.commit()
        assert out["uzupelnione_z_firmao"] == 1 and out["nowe"] == 1
        assert db.query(MailMessage).count() == 2
        m = db.query(MailMessage).filter_by(folder="firmao").one()
        assert "Treść z serwera" in m.body_text and [a.filename for a in m.attachments] == ["umowa.pdf"]
        assert acc.active is False  # dalej archiwum: nic z niej nie wysylamy
        # drugie uruchomienie: nic nowego
        again = mail_backfill.backfill(db, acc, log=lambda *_: None)
        db.commit()
        assert again["pobrane"] == 0 and db.query(MailMessage).count() == 2


def test_firmao_attachment_notice(client, tmp_path):
    """Mail z Firmao mial zalacznik (Firmao nie oddaje plikow): widok mowi to wprost (wlasciciel 3.12.2026, mail "CV")."""
    from app import firmao_mails
    from app.db import SessionLocal
    from app.models import MailMessage
    rows = [{"id": 7, "box": "INBOX", "mailAccount": {"id": 2, "label": "ipkam"}, "sender": "k@x.test",
             "to": ["info@ipkam.test"], "subject": "CV", "sentDate": "2026-09-26T19:34:46Z", "attachment": True,
             "contentMarkdown": "W załączniku przesyłam CV"},
            {"id": 8, "box": "INBOX", "mailAccount": {"id": 2, "label": "ipkam"}, "sender": "k@x.test",
             "to": ["info@ipkam.test"], "subject": "Bez", "sentDate": "2026-09-27T08:00:00Z", "attachment": False,
             "contentMarkdown": "x"}]
    path = _write(tmp_path, rows)
    with SessionLocal() as db:
        margot, _ = _setup(db)
        firmao_mails.import_mails(db, path, margot, log=lambda *_: None)
        db.commit()
        cv = db.query(MailMessage).filter_by(uid=7, folder="firmao").one()
        other = db.query(MailMessage).filter_by(uid=8, folder="firmao").one()
        assert cv.firmao_attachment and not other.firmao_attachment
        cv_id, other_id = cv.id, other.id
        # tylko znacznik: zmiana stanu przeczytania w Sygnavo zostaje
        cv.firmao_attachment, cv.seen = False, True
        db.commit()
        assert firmao_mails.mark_attachments(db, path, margot) == 1
        db.commit()
        assert cv.firmao_attachment and cv.seen and not other.firmao_attachment
    page = client.get(f"/poczta/{cv_id}").text
    assert "Ten mail miał załącznik w Firmao" in page and "26.09.2026" in page
    assert "załącznik w Firmao" not in client.get(f"/poczta/{other_id}").text


def test_add_files_from_firmao(client, tmp_path):
    """Zalaczniki pobrane z Firmao trafiaja do wlasciwego maila firmy, bez dubli przy ponownym uruchomieniu."""
    from app import firmao_mails
    from app.db import SessionLocal
    from app.models import Company, MailMessage

    path = _write(tmp_path, MAILS)
    kat = tmp_path / "zal"
    (kat / "2").mkdir(parents=True)
    (kat / "2" / "CV.pdf").write_bytes(b"%PDF-1.5 cv")
    (kat / "2" / "MailImage1.png").write_bytes(b"png")
    (kat / "lista.jsonl").write_text(json.dumps({"fid": 2, "box": "INBOX", "files": [
        {"name": "CV.pdf", "contentType": "application/pdf", "fileSize": 11, "inline": False},
        {"name": "MailImage1.png", "contentType": "image/png", "fileSize": 3, "inline": False},
        {"name": "brak.pdf", "contentType": "application/pdf", "fileSize": 5, "inline": False}]}) + "\n"
        + json.dumps({"fid": 999, "box": "INBOX", "files": []}) + "\n", encoding="utf-8")
    with SessionLocal() as db:
        margot, _ = _setup(db)
        firmao_mails.import_mails(db, path, margot, log=lambda *_: None)
        db.commit()
        ari = db.query(Company).filter(Company.nip != "5551859956").first()
        if ari is not None:  # inna firma (marki osobno): nic jej nie dopinamy
            assert firmao_mails.add_files(db, str(kat), ari)["dodane"] == 0
        s = firmao_mails.add_files(db, str(kat), margot)
        db.commit()
        assert s["dodane"] == 1 and s["obrazki_pominiete"] == 1 and s["nie_pobrane"] == 1 and s["brak_maila"] == 1
        m = db.query(MailMessage).filter_by(uid=2, folder="firmao").one()
        assert [a.filename for a in m.files] == ["CV.pdf"] and m.files[0].data == b"%PDF-1.5 cv"
        assert m.files[0].content_type == "application/pdf"
        again = firmao_mails.add_files(db, str(kat), margot)
        db.commit()
        assert again["dodane"] == 0 and again["juz_byly"] == 1
        assert len(db.query(MailMessage).filter_by(uid=2, folder="firmao").one().attachments) == 1
