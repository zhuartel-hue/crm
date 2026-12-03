"""Osobny szablon ogolny dla kazdej skrzynki z zakonczeniem w jej marce (wlasciciel 3.12.2026); logo tylko wlasne marki;
reczny tekst "Wstaw A" usuwany ze wspolnego szablonu; nic nie nadpisuje; izolacja firm."""
from test_mail import _account, fake_mail  # noqa: F401
from test_mail_order_templates import _foreign_company, _second


def test_brand_general_templates(client, fake_mail):  # noqa: F811
    a1 = _account(client, display_name="ipkam.pl")
    a2 = _second(email="info@decor.test", name="Decor Marka")
    client.get("/szablony")  # szablony domyslne firmy (w tym wspolny "Ogolny mail")
    other = _foreign_company()
    from app import mail_brand_templates as mb
    from app.db import SessionLocal
    from app.models import Company, EmailTemplate, MailAccount
    with SessionLocal() as db:
        c = db.query(Company).order_by(Company.id).first()
        c.logo, c.logo_type = b"\x89PNG", "image/png"
        shared = db.query(EmailTemplate).filter_by(company_id=c.id, kind="general", account_id=None).first()
        shared.body_html = "<div>Dzień dobry,</div><div>Wstaw A</div><div>Pozdrawiam</div>"
        fa = MailAccount(company_id=other, email="x@obca.test", display_name="Obca", username="x", password_enc="",
                         imap_host="i", smtp_host="s", active=True)
        db.add(fa); db.commit(); nip, sid = c.nip, shared.id
    assert mb.main(["--firma", nip, "--dry-run"]) == 0
    with SessionLocal() as db:
        assert db.query(EmailTemplate).filter(EmailTemplate.account_id.in_([a1, a2])).count() == 0
    assert mb.main(["--firma", nip]) == 0
    with SessionLocal() as db:
        t1 = db.query(EmailTemplate).filter_by(account_id=a1, kind="general").one()
        t2 = db.query(EmailTemplate).filter_by(account_id=a2, kind="general").one()
        assert t1.is_default and t2.is_default and t1.name == "Ogólny – ipkam.pl"
        assert "ipkam.pl" in t1.body_html and "Decor Marka" not in t1.body_html and "{logo}" not in t1.body_html
        assert "Decor Marka" in t2.body_html and "ipkam" not in t2.body_html and "Pozdrawiam" in t2.body_html
        assert "Wstaw A" not in db.get(EmailTemplate, sid).body_html
        assert db.query(EmailTemplate).filter_by(account_id=fa.id).count() == 0  # obca firma bez zmian
        t1.body_html = "moja tresc"; db.commit()
    assert mb.main(["--firma", nip]) == 0  # drugi raz: nic nie nadpisuje
    with SessionLocal() as db:
        assert db.query(EmailTemplate).filter_by(account_id=a1, kind="general").one().body_html == "moja tresc"
    # Nowa wiadomosc z ipkam startuje od jej szablonu.
    page = client.get(f"/poczta/nowa?konto={a1}").text
    assert "moja tresc" in page.split('id="c-body"')[1].split("</textarea>")[0]


def test_logo_only_for_own_brand():
    from types import SimpleNamespace as N
    from app import mail_brand_templates as mb
    c = N(name="Margot Arkadiusz Erdmann", logo=b"x")
    assert mb.has_own_logo(c, N(brand=None, display_name="Margot Arkadiusz Erdmann"))
    assert not mb.has_own_logo(c, N(brand=None, display_name="ipkam.pl"))
    assert mb.has_own_logo(c, N(brand=N(logo=b"y"), display_name="ipkam.pl"))
    assert not mb.has_own_logo(N(name="ARI", logo=None), N(brand=None, display_name="ARI"))


def test_brand_data_file(client, fake_mail, tmp_path):  # noqa: F811
    import json
    a1 = _account(client, display_name="ipkam.pl")
    from app import mail_brand_templates as mb
    from app.db import SessionLocal
    from app.models import Company, EmailTemplate
    with SessionLocal() as db:
        nip = db.query(Company).order_by(Company.id).first().nip
    f = tmp_path / "marki.json"
    f.write_text(json.dumps({"biuro@margot.test": {"nazwa": "IPKAM", "haslo": "Monitoring <i sieci>", "telefon": "+48 1",
                                                   "www": "ipkam.test", "kolor": "#1e88e5"}}))
    assert mb.main(["--firma", nip, "--dane", str(f)]) == 0
    with SessionLocal() as db:
        h = db.query(EmailTemplate).filter_by(account_id=a1, kind="general").one().body_html
    assert "IPKAM" in h and "Monitoring &lt;i sieci&gt;" in h and "tel:+481" in h and "border-left:3px solid #1e88e5" in h
    # Wlasciciel 3.12.2026: linia z nazwa firmy, adresem i NIP na dole jest zbedna.
    with SessionLocal() as db:
        c = db.query(Company).order_by(Company.id).first()
        assert c.name not in h and "NIP" not in h and (not c.street or c.street not in h)
