"""Szablony z grafika (Grafika / HTML), domyslny szablon skrzynki, odpowiedz zawsze z adresu odbiorcy."""
import datetime as dt
import re

from test_mail import FakeSmtp, _account, fake_mail  # noqa: F401
from test_mail_order_templates import _second


def _tpl_id(name):
    from app.db import SessionLocal
    from app.models import EmailTemplate
    with SessionLocal() as db:
        return db.query(EmailTemplate).filter_by(name=name).one()


def test_html_template_saved_clean_and_sent(client, fake_mail):  # noqa: F811
    acc = _account(client)
    a2 = _second()
    client.get("/poczta/nowa")  # firma ma juz domyslne szablony (jak na produkcji)
    html_body = ('<p>Dzień dobry,</p><p><b>Firma {firma}</b></p><table><tr><td>{logo}</td>'
                 '<td style="color:#a00">Margot Decor<br>tel. 1</td></tr></table>'
                 '<img src="x" onerror="alert(1)"><script>alert(2)</script><a href="javascript:x()">z</a>')
    r = client.post("/szablony/nowy", data={"name": "Decor stopka", "kind": "general", "subject": "Temat",
                                           "body": html_body, "body_fmt": "html", "account_id": str(a2),
                                           "is_default": "1"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    t = _tpl_id("Decor stopka")
    assert "<b>Firma {firma}</b>" in t.body_html and "onerror" not in t.body_html and "<script" not in t.body_html
    assert "javascript:" not in t.body_html and "Dzień dobry," in t.body and "<" not in t.body
    assert t.is_default and t.account_id == a2
    # wspolny domyslny szablon ogolny nie stracil oznaczenia (domyslny jest per skrzynka)
    from app.db import SessionLocal
    from app.models import EmailTemplate
    with SessionLocal() as db:
        assert db.query(EmailTemplate).filter_by(kind="general", account_id=None, is_default=True).count() == 1
    form = client.get("/szablony/%d" % t.id).text
    assert "data-html-editor" in form and "&lt;b&gt;Firma {firma}&lt;/b&gt;" in form
    # nowa wiadomosc z tej skrzynki: domyslny szablon wstawiony; z innej skrzynki nie
    page = client.get(f"/poczta/nowa?konto={a2}").text
    assert "Firma Margot" in page or "Firma " in page
    assert f'value="{t.id}" data-acc="{a2}" selected' in page
    page1 = client.get(f"/poczta/nowa?konto={acc}").text
    assert f'value="{t.id}" data-acc="{a2}" selected' not in page1
    # wysylka tresci HTML: czesc HTML z formatowaniem, tekstowa bez znacznikow
    r = client.post("/poczta/nowa", data={"account_id": str(a2), "to": "k@x.test", "cc": "", "subject": "S",
                                          "body": '<p><b>Gruba</b> treść</p><img src=x onerror="alert(1)">',
                                          "body_fmt": "html", "in_reply_to": "", "invoice_id": ""}, follow_redirects=False)
    assert r.status_code == 303, r.text
    msg = FakeSmtp.sent[-1]
    h = msg.get_body(("html",)).get_content()
    assert "<b>Gruba</b>" in h and "onerror" not in h
    assert msg.get_body(("plain",)).get_content().startswith("Gruba treść")


def test_reply_from_receiving_address_locked(client, fake_mail):  # noqa: F811
    acc = _account(client)
    a2 = _second()
    from app.db import SessionLocal
    from app.models import MailMessage
    with SessionLocal() as db:
        # przyszla do info@decor.test, ale pobrala ja pierwsza skrzynka (alias / przekierowanie)
        m = MailMessage(account_id=acc, direction="in", folder="INBOX", box="", message_id="<r1@x>",
                        from_addr="klient@x.test", to_addrs="Decor <info@decor.test>", subject="Pytanie",
                        body_text="Pytanie?", seen=True, date=dt.datetime(2026, 11, 30, 9, 0))
        db.add(m)
        db.commit()
        mid = m.id
    page = client.get(f"/poczta/nowa?odpowiedz={mid}").text
    assert f'name="account_id" value="{a2}"' in page and 'class="c-from-fixed"' in page
    assert '<select name="account_id"' not in page
    # proba podmiany nadawcy w formularzu: i tak idzie z adresu odbiorcy
    client.post("/poczta/nowa", data={"account_id": str(acc), "to": "klient@x.test", "cc": "", "subject": "Re: Pytanie",
                                      "body": "<p>Odpowiedź</p>", "body_fmt": "html", "in_reply_to": "<r1@x>",
                                      "invoice_id": "", "reply_id": str(mid), "quote_on": "1"})
    assert "info@decor.test" in FakeSmtp.sent[-1]["From"]


def test_reply_from_archive_mailbox_uses_active_twin(client, fake_mail):  # noqa: F811
    acc = _account(client)
    from app.db import SessionLocal
    from app.models import MailAccount, MailMessage
    arch = _second(email="biuro@margot.test", name="Archiwum")
    with SessionLocal() as db:
        db.get(MailAccount, arch).active = False
        m = MailMessage(account_id=arch, direction="in", folder="INBOX", box="", message_id="<a1@x>",
                        from_addr="klient@x.test", to_addrs="", subject="Stara", body_text="x", seen=True)
        db.add(m)
        db.commit()
        mid = m.id
    page = client.get(f"/poczta/nowa?odpowiedz={mid}").text
    assert f'name="account_id" value="{acc}"' in page


def test_reply_inserts_mailbox_default_template(client, fake_mail):  # noqa: F811
    acc = _account(client)
    client.post("/szablony/nowy", data={"name": "Odp domyslna", "kind": "general", "subject": "Nie ten temat",
                                       "body": "<p>Pozdrawiam, <i>Zespół</i></p>", "body_fmt": "html",
                                       "account_id": str(acc), "is_default": "1"})
    _second()  # dwie skrzynki: pole skrzynki w szablonie
    from app.db import SessionLocal
    from app.models import MailMessage
    with SessionLocal() as db:
        m = MailMessage(account_id=acc, direction="in", folder="INBOX", box="", message_id="<d1@x>",
                        from_addr="k@x.test", to_addrs="biuro@margot.test", subject="Hej", body_text="x", seen=True)
        db.add(m)
        db.commit()
        mid = m.id
    page = client.get(f"/poczta/nowa?odpowiedz={mid}").text
    assert "Re: Hej" in page and "Nie ten temat" not in page
    assert re.search(r"&lt;i&gt;Zespół&lt;/i&gt;", page)


def test_footer_presets_from_firm_data(client, fake_mail):  # noqa: F811
    acc = _account(client)
    from app import mail_templates
    from app.db import SessionLocal
    from app.models import Company, MailAccount
    with SessionLocal() as db:
        c = db.query(Company).order_by(Company.id).first()
        p = mail_templates.footer_presets(c, db.get(MailAccount, acc))
        assert len(p) == 3 and all("{logo}" in h and "biuro@margot.test" in h and "margot.test" in h for _, h in p)
        assert all(c.name.replace("&", "&amp;") in h for _, h in p)
    page = client.get("/szablony/nowy").text
    assert 'id="presets"' in page and "pionowa linia" in page


def test_seed_recurring_templates_per_mailbox(client, fake_mail):  # noqa: F811
    acc = _account(client)
    a2 = _second()
    from app import mail_seed_templates, mail_templates
    from app.db import SessionLocal
    from app.models import Company, EmailTemplate
    with SessionLocal() as db:
        c = db.query(Company).order_by(Company.id).first()
        assert len(mail_seed_templates.seed(db, c)) == 2
        db.commit()
        assert "jest już" in mail_seed_templates.seed(db, c)[0]
        db.commit()
        rows = db.query(EmailTemplate).filter_by(kind="recurring").filter(EmailTemplate.account_id.isnot(None)).all()
        assert sorted(t.account_id for t in rows) == sorted([acc, a2]) and all(t.is_default for t in rows)
        assert all("{logo}" in t.body_html and "border-left:3px" in t.body_html for t in rows)
        assert mail_templates.default_for(db, c, "recurring", a2).account_id == a2


def test_one_recurring_template_with_mailbox_footer(client, fake_mail):  # noqa: F811
    """Jeden szablon "Faktura cykliczna" z {stopka}: kazda skrzynka wysyla swoja stopke (marki osobno)."""
    acc = _account(client)
    a2 = _second(email="info@decor.test", name="Decor Marka")
    from app import mail_seed_templates, mail_templates, recurring
    from app.db import SessionLocal
    from app.models import Company, EmailTemplate, MailAccount, RecurringInvoice
    client.get("/szablony")
    with SessionLocal() as db:
        c = db.query(Company).order_by(Company.id).first()
        mail_seed_templates.seed(db, c)  # stan jak na produkcji: szablony per skrzynka
        db.commit()
        own = db.query(EmailTemplate).filter(EmailTemplate.account_id == a2).one()
        own_id = own.id
    from test_recurring import _form
    r = client.post("/umowy/nowa", data=_form(mode="send", email_to="klient@x.pl", mail_account_id=str(a2),
                                              template_id=str(own_id), next_date=dt.date.today().isoformat(),
                                              day_of_month=str(min(dt.date.today().day, 28))), follow_redirects=False)
    rid = int(r.headers["location"].rsplit("/", 1)[1])
    with SessionLocal() as db:
        c = db.query(Company).order_by(Company.id).first()
        dry = mail_seed_templates.merge(db, c, dry_run=True)
        db.rollback()
        assert any("usuwam" in x for x in dry)
        mail_seed_templates.merge(db, c)
        db.commit()
        rows = db.query(EmailTemplate).filter_by(kind="recurring").all()
        assert len(rows) == 1 and rows[0].is_default and rows[0].account_id is None and "{stopka}" in rows[0].body_html
        assert db.get(RecurringInvoice, rid).template_id == rows[0].id
        assert mail_seed_templates.merge(db, c) == ["już jeden szablon z {stopka}, nic do zmiany"]
    r = client.post(f"/umowy/{rid}/teraz", follow_redirects=False)
    assert r.status_code == 303, r.text
    msg = FakeSmtp.sent[-1]
    h = msg.get_body(("html",)).get_content()
    p = msg.get_body(("plain",)).get_content()
    assert "info@decor.test" in msg["From"] and "Decor Marka" in h and "info@decor.test" in h and "border-left:3px" in h
    assert "{stopka}" not in h and "{stopka}" not in p and "Decor Marka" in p
    assert "biuro@margot.test" not in h  # stopka innej skrzynki nie trafia do tego maila
    page = client.get(f"/szablony/{rows[0].id}").text
    # Stary szablon z {stopka} dalej sie otwiera, ale znacznika nie ma juz na liscie do wstawienia (2.12.2026).
    assert "{stopka}" in page and 'data-tag="{stopka}"' not in page


def test_mail_invoice_link_rules(client, fake_mail):  # noqa: F811
    """Faktura przy mailu: tid Firmao dokladnie; odebrany mail od innego kontrahenta z tym samym numerem nie przypina sie."""
    acc = _account(client)
    from app import mail_invoice_links
    from app.db import SessionLocal
    from app.mail import service
    from app.models import Company, Contractor, Invoice, MailMessage
    with SessionLocal() as db:
        c = db.query(Company).order_by(Company.id).first()
        buyer = Contractor(company_id=c.id, name="Nabywca", email="nab@x.test")
        other = Contractor(company_id=c.id, name="Dostawca", email="dost@x.test")
        db.add_all([buyer, other]); db.flush()
        inv = Invoice(company_id=c.id, kind="vat", status="issued", number="2026/10/030", contractor_id=buyer.id,
                      buyer_name="Nabywca", source_ref="firmao:5856", issue_date=dt.date(2026, 10, 5),
                      sale_date=dt.date(2026, 10, 5))
        db.add(inv); db.flush()
        assert service.invoice_for(db, c.id, "Faktura 2026/10/030", other.id) is None
        assert service.invoice_for(db, c.id, "Faktura 2026/10/030", buyer.id).id == inv.id
        assert service.invoice_for(db, c.id, "Monika - Faktura 2026/10/030 (tid 5856)", other.id).id == inv.id
        good = MailMessage(account_id=acc, direction="out", folder="firmao", subject="X - Faktura 2026/10/030 (tid 5856)",
                           contractor_id=other.id, invoice_id=inv.id, seen=True)
        bad = MailMessage(account_id=acc, direction="in", folder="INBOX", subject="Faktura 2026/10/030 od dostawcy",
                          contractor_id=other.id, invoice_id=inv.id, seen=True)
        db.add_all([good, bad]); db.commit()
        r = mail_invoice_links.check(db)
        assert r["odpiete"] == 1 and r["przepiete"] == 0
        db.rollback()
        mail_invoice_links.check(db, fix=True); db.commit()
        assert db.get(MailMessage, good.id).invoice_id == inv.id and db.get(MailMessage, bad.id).invoice_id is None
        iid = inv.id
    page = client.get(f"/faktury/{iid}").text
    assert "Korespondencja" in page


def test_template_form_preview_below_with_footer_warning(client, fake_mail):  # noqa: F811
    _account(client)
    _second(email="info@druga.test", name="Druga")
    html = client.get("/szablony/nowy?rodzaj=recurring").text
    assert 'class="card tpl-preview"' in html and 'class="split"' not in html
    # Bez ostrzezenia o stopce (2.12.2026: stopki osobno nie ma); tylko szara informacja o przycisku Zaplac.
    assert 'id="p_warn"' not in html and 'id="p_note"' in html and "nie ma logo" not in html and "const PAY_ON = false" in html
    assert "Własny domyślny skrzynki ma pierwszeństwo" in html
