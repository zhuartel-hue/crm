"""Kolejnosc skrzynek (strzalki), szablony przypisane do skrzynki, skrzynka nadawcy w fakturach cyklicznych."""
import datetime as dt
import re

from test_mail import FakeSmtp, _account, fake_mail  # noqa: F401
from test_recurring import _form


def _second(company_id: int | None = None, email="info@decor.test", name="Decor"):
    from app.db import SessionLocal
    from app.models import Company, MailAccount
    with SessionLocal() as db:
        cid = company_id or db.query(MailAccount).first().company_id
        a = MailAccount(company_id=cid, email=email, display_name=name, username=email, password_enc="",
                        imap_host="imap.test", imap_port=993, smtp_host="smtp.test", smtp_port=465,
                        smtp_security="ssl", active=True)
        db.add(a)
        db.commit()
        return a.id


def _foreign_company():
    from app.db import SessionLocal
    from app.models import Company
    with SessionLocal() as db:
        mine = db.query(Company).order_by(Company.id).first()
        c = Company(name="Obca firma", short_name="Obca", nip="1111111111")
        db.add(c)
        db.commit()
        return c.id if c.id != mine.id else None


def test_mailbox_order_arrows(client, fake_mail):  # noqa: F811
    a1 = _account(client)
    a2 = _second()
    page = client.get("/poczta").text
    assert page.index("info@decor.test") > page.index("biuro@margot.test")
    r = client.post("/poczta/skrzynki/kolejnosc", data={"ruch": f"gora:{a2}", "wroc": "/poczta"}, follow_redirects=False)
    assert r.status_code == 303
    page = client.get("/poczta").text
    side = page[page.index("Wszystkie skrzynki"):]
    assert side.index("info@decor.test") < side.index("biuro@margot.test")
    # skrajna pozycja: dalej w gore nic nie zmienia; obca skrzynka ignorowana
    client.post("/poczta/skrzynki/kolejnosc", data={"ruch": f"gora:{a2}", "wroc": "/poczta"})
    client.post("/poczta/skrzynki/kolejnosc", data={"ruch": "dol:999999", "wroc": "/poczta"})
    side = client.get("/poczta").text
    side = side[side.index("Wszystkie skrzynki"):]
    assert side.index("info@decor.test") < side.index("biuro@margot.test")
    client.post("/poczta/skrzynki/kolejnosc", data={"ruch": f"dol:{a2}", "wroc": "/poczta"})
    side = client.get("/poczta").text
    side = side[side.index("Wszystkie skrzynki"):]
    assert side.index("biuro@margot.test") < side.index("info@decor.test")
    assert a1


def _tpl(client, **kw):
    data = {"name": "Decor ogólny", "kind": "general", "subject": "Temat Decor", "body": "Dzień dobry, Decor", "brand_id": ""}
    data.update(kw)
    r = client.post("/szablony/nowy", data=data, follow_redirects=False)
    assert r.status_code == 303, r.text
    from app.db import SessionLocal
    from app.models import EmailTemplate
    with SessionLocal() as db:
        return db.query(EmailTemplate).filter_by(name=data["name"]).one()


def test_template_assigned_to_mailbox(client, fake_mail):  # noqa: F811
    a1 = _account(client)
    a2 = _second()
    t = _tpl(client, account_id=str(a2))
    assert t.account_id == a2
    assert "Decor ogólny" in client.get("/szablony").text
    # skrzynka innej firmy nie moze byc przypisana
    other = _foreign_company()
    if other:
        a3 = _second(other, email="x@obca.test", name="Obca")
        t2 = _tpl(client, name="Proba obcej", account_id=str(a3))
        assert t2.account_id is None
    # w nowej wiadomosci szablon ma oznaczenie skrzynki (JS ukrywa go dla innych skrzynek)
    page = client.get(f"/poczta/nowa?konto={a1}").text
    assert re.search(rf'value="{t.id}" data-acc="{a2}"', page)


def test_recurring_mailbox_and_template(client, fake_mail):  # noqa: F811
    _account(client)
    a2 = _second()
    t = _tpl(client, name="Decor faktura", kind="recurring", subject="Decor {numer}", body="Faktura Decor {numer}",
             account_id=str(a2))
    # pole skrzynki widac takze w trybie szkicu (domyslny)
    page = client.get("/umowy/nowa").text
    assert 'name="mail_account_id"' in page and "Decor · info@decor.test" in page
    r = client.post("/umowy/nowa", data=_form(mode="send", email_to="klient@x.pl", mail_account_id=str(a2),
                                              next_date=dt.date.today().isoformat(),
                                              day_of_month=str(min(dt.date.today().day, 28))),
                    follow_redirects=False)
    rid = int(r.headers["location"].rsplit("/", 1)[1])
    r = client.post(f"/umowy/{rid}/teraz", follow_redirects=False)
    assert r.status_code == 303 and "/faktury/" in r.headers["location"]
    msg = FakeSmtp.sent[-1]
    assert "info@decor.test" in msg["From"] and msg["Subject"].startswith("Decor FV/1/"), msg["Subject"]
    assert t.id


def test_default_template_per_mailbox(client):
    from app.db import SessionLocal
    from app.models import Company, EmailTemplate
    from app import mail_templates
    with SessionLocal() as db:
        c = db.query(Company).order_by(Company.id).first()
        mail_templates.ensure_defaults(db, c)
        common = mail_templates.default_for(db, c, "invoice")
        own = EmailTemplate(company_id=c.id, kind="invoice", name="Zz skrzynki", subject="s", body="b", account_id=None)
        db.add(own)
        db.flush()
        assert mail_templates.default_for(db, c, "invoice", account_id=12345).id == common.id
        db.rollback()


def test_recurring_template_field_always_visible(client, fake_mail):  # noqa: F811
    _account(client)
    a2 = _second()
    _tpl(client, name="Decor cykliczna", kind="recurring", subject="S", body="B", account_id=str(a2), is_default="1")
    page = client.get("/umowy/nowa").text
    send_opts = page.split('id="send-opts"', 1)[1]
    assert 'name="template_id"' in page and 'name="template_id"' not in send_opts
    t = [x for x in re.findall(r'"(\d+)": (\d+)', page.split("const EFF = ", 1)[1].split(";", 1)[0])]
    eff = dict(t)
    from app.db import SessionLocal
    from app.models import EmailTemplate
    with SessionLocal() as db:
        own = db.query(EmailTemplate).filter_by(name="Decor cykliczna").one().id
    assert eff[str(a2)] == str(own) and len(set(eff)) == len(eff)
    assert "(domyślny)" not in page.split('id="tpl"', 1)[1].split("</select>", 1)[0]


def test_templates_list_one_table_with_filters(client, fake_mail):  # noqa: F811
    _account(client)
    a2 = _second()
    _tpl(client, name="Decor cykliczna", kind="recurring", account_id=str(a2))
    page = client.get("/szablony").text
    assert page.count('<table class="one-line">') == 1 and "Decor cykliczna" in page and "Wysyłka faktury" in page
    only = client.get("/szablony?rodzaj=recurring").text
    assert "Decor cykliczna" in only and "Ogólny mail" not in only
    box = client.get(f"/szablony?skrzynka={a2}").text
    assert "Decor cykliczna" in box and "Wysyłka faktury</a>" not in box
    shared = client.get("/szablony?skrzynka=wspolne").text
    assert "Decor cykliczna" not in shared and "Ogólny mail" in shared
    assert "Decor cykliczna" in client.get("/szablony?skrzynka=999999&rodzaj=xx").text


def test_default_mailbox_for_new_message(client, fake_mail):  # noqa: F811
    a1 = _account(client)
    a2 = _second()
    page = client.get("/poczta/nowa").text
    assert re.search(rf'<option value="{a1}"[^>]*selected', page)  # bez wyboru: pierwsza skrzynka
    assert f'value="{a2}" title="Ustaw jako domyślną' in client.get("/poczta").text
    r = client.post("/poczta/skrzynki/domyslna", data={"konto": str(a2), "wroc": "/poczta"}, follow_redirects=False)
    assert r.status_code == 303
    page = client.get("/poczta/nowa").text
    assert re.search(rf'<option value="{a2}"[^>]*selected', page)
    assert re.search(rf'<option value="{a1}"[^>]*selected', client.get(f"/poczta/nowa?konto={a1}").text)  # otwarta skrzynka wygrywa
    # Podglad szablonu startuje od domyslnej skrzynki (wlasciciel 3.12.2026: chce info@ipkam.pl).
    form = client.get("/szablony/nowy?rodzaj=invoice").text.split('id="p_acc"')[1].split("</select>")[0]
    assert re.search(rf'<option value="{a2}"[^>]*selected', form) and not re.search(rf'<option value="{a1}"[^>]*selected', form)
    assert 'class="mdef"' in client.get("/poczta").text
    other = _foreign_company()
    from app.db import SessionLocal
    from app.models import MailAccount
    with SessionLocal() as db:
        f = MailAccount(company_id=other, email="x@obca.test", username="x", password_enc="", imap_host="i", smtp_host="s")
        db.add(f); db.commit(); fid = f.id
    client.post("/poczta/skrzynki/domyslna", data={"konto": str(fid)}, follow_redirects=False)
    assert re.search(rf'<option value="{a2}"[^>]*selected', client.get("/poczta/nowa").text)  # obca skrzynka ignorowana
    assert "szablony rodzaju „Ogólny”" in client.get("/poczta/nowa").text


def test_new_message_focuses_to_and_suggests_by_nip(client, fake_mail):  # noqa: F811
    _account(client)
    page = client.get("/poczta/nowa").text
    assert 'id="c-to"' in page and "!to.value.trim() && !false)" in page  # nowa wiadomosc: kursor w "Do"
    from app.db import SessionLocal
    from app.models import Company, Contractor
    with SessionLocal() as db:
        cid = db.query(Company).order_by(Company.id).first().id
        db.add(Contractor(company_id=cid, name="Nipowa Sp. z o.o.", nip="5559876543", email="nip@x.test"))
        db.commit()
    r = client.get("/szukaj/podpowiedzi", params={"typ": "email", "q": "987654"}).json()
    items = r["items"] if isinstance(r, dict) else r
    assert any(i.get("email") == "nip@x.test" for i in items)
