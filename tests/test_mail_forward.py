"""Przekaz dalej (wlasciciel 3.12.2026): bialy przycisk przy mailu (Poczta, karta kontrahenta, karta osoby),
wybor z zalacznikami / bez, wysylka ze skrzynki, do ktorej nalezy mail, tresc oryginalu pod Twoim tekstem."""
import datetime as dt
import re

from test_mail import FakeSmtp, _account, fake_mail  # noqa: F401
from test_mail_order_templates import _foreign_company, _second


def _orig(acc_id, to="info@decor.test", files=True, missing=False, inline=False, firmao=False):
    from app.db import SessionLocal
    from app.models import MailAttachment, MailMessage
    with SessionLocal() as db:
        m = MailMessage(account_id=acc_id, direction="in", folder="firmao" if firmao else "INBOX",
                        subject="Zamówienie 15", message_id="<z15@dostawca.test>",
                        from_addr="jan@dostawca.test", from_name="Jan Dostawca", to_addrs=to, cc_addrs="kasia@dostawca.test",
                        date=dt.datetime(2026, 12, 1, 9, 30), body_text="Dzień dobry,\nw załączniku zamówienie.\nJan",
                        body_html='<p><b>Dzień dobry</b>, w załączniku zamówienie.</p><img src="cid:logo7">' if inline else "")
        if files:
            m.attachments.append(MailAttachment(filename="zamowienie.pdf", content_type="application/pdf", size=4, data=b"%PDF"))
        if missing:
            m.attachments.append(MailAttachment(filename="duzy-film.mp4", content_type="video/mp4", size=90_000_000, data=None))
        if inline:
            m.attachments.append(MailAttachment(filename="logo.png", content_type="image/png", size=3, data=b"PNG",
                                                inline=True, content_id="logo7"))
        db.add(m)
        db.commit()
        return m.id


def test_forward_button_white_with_choice_on_mail_view(client, fake_mail):  # noqa: F811
    _account(client)
    a2 = _second(email="info@decor.test", name="Decor")
    mid = _orig(a2)
    view = client.get(f"/poczta/{mid}").text
    assert 'class="btn fwd eqw"' in view and "Przekaż dalej" in view
    assert f"/poczta/nowa?przekaz={mid}&amp;zal=1" in view and "Z załącznikami (1)" in view
    assert f"/poczta/nowa?przekaz={mid}&amp;zal=0" in view and "Bez załączników" in view
    # dotychczasowe przyciski bez zmian
    assert 'class="btn reply eqw"' in view and 'class="btn del"' in view and 'class="btn arch"' in view
    no_files = _orig(a2, files=False)
    v2 = client.get(f"/poczta/{no_files}").text
    assert 'class="fwd-dd"' not in v2 and f'href="/poczta/nowa?przekaz={no_files}&amp;zal=0"' in v2


def test_forward_with_attachments_from_mail_mailbox(client, fake_mail):  # noqa: F811
    _account(client)
    a2 = _second(email="info@decor.test", name="Decor")
    mid = _orig(a2, missing=True)
    page = client.get(f"/poczta/nowa?przekaz={mid}&zal=1").text
    assert "<h1" in page and "Przekaż dalej</h1>" in page
    assert 'value="Fwd: Zamówienie 15"' in page
    assert re.search(r'name="to" id="c-to" value=""', page)  # odbiorce wpisujesz sam
    assert 'data-suggest="email"' in page  # wspolne podpowiedzi (kontrahenci, osoby)
    assert f'name="account_id" value="{a2}"' in page  # Od: skrzynka, do ktorej przyszedl mail
    assert 'name="fwd" value="1"' in page and "Przekazana wiadomość" in page
    assert 'name="fwd_att"' in page and "zamowienie.pdf" in page
    assert "duzy-film.mp4: pliku nie ma w Sygnavo" in page
    att = re.search(r'name="fwd_att" value="(\d+)"', page).group(1)
    r = client.post("/poczta/nowa", data={"account_id": str(a2), "to": "szef@firma.test", "subject": "Fwd: Zamówienie 15",
                                          "body": "Zobacz proszę.", "reply_id": str(mid), "fwd": "1", "quote_on": "1",
                                          "fwd_att": [att]}, follow_redirects=False)
    assert r.status_code == 303, r.text
    msg = FakeSmtp.sent[-1]
    assert "info@decor.test" in msg["From"] and msg["To"] == "szef@firma.test"
    assert "In-Reply-To" not in msg  # przekazanie nie jest odpowiedzia w watku
    plain = msg.get_body(("plain",)).get_content()
    assert plain.startswith("Zobacz proszę.")
    assert "---------- Przekazana wiadomość ----------" in plain and "Od: Jan Dostawca <jan@dostawca.test>" in plain
    assert "Data: 01.12.2026 09:30" in plain and "Temat: Zamówienie 15" in plain and "DW: kasia@dostawca.test" in plain
    assert "\nDzień dobry,\nw załączniku zamówienie." in plain and "> Dzień" not in plain
    assert [p.get_filename() for p in msg.iter_attachments()] == ["zamowienie.pdf"]
    from app.db import SessionLocal
    from app.models import MailAttachment
    with SessionLocal() as db:
        assert db.query(MailAttachment).filter_by(message_id=mid).count() == 2  # oryginal nietkniety
    assert "Przekazano do szef@firma.test" in client.get("/poczta?kierunek=out").text


def test_forward_without_attachments(client, fake_mail):  # noqa: F811
    acc = _account(client)
    mid = _orig(acc, to="biuro@margot.test")
    page = client.get(f"/poczta/nowa?przekaz={mid}&zal=0").text
    assert 'name="fwd_att"' not in page and "Przekazana wiadomość" in page
    r = client.post("/poczta/nowa", data={"account_id": str(acc), "to": "a@b.test", "subject": "Fwd: Zamówienie 15",
                                          "body": "", "reply_id": str(mid), "fwd": "1", "quote_on": "1"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    msg = FakeSmtp.sent[-1]
    assert list(msg.iter_attachments()) == []
    assert "Przekazana wiadomość" in msg.get_body(("plain",)).get_content()


def test_forward_keeps_inline_images_and_html(client, fake_mail):  # noqa: F811
    acc = _account(client)
    mid = _orig(acc, to="biuro@margot.test", files=False, inline=True)
    client.post("/poczta/nowa", data={"account_id": str(acc), "to": "a@b.test", "subject": "Fwd: Zamówienie 15",
                                      "body": "Do wiadomości.", "reply_id": str(mid), "fwd": "1", "quote_on": "1"})
    msg = FakeSmtp.sent[-1]
    h = msg.get_body(("html",)).get_content()
    assert "<b>Dzień dobry</b>" in h and 'src="cid:logo7"' in h and "Przekazana wiadomość" in h
    assert "blockquote" not in h
    assert any(p.get("Content-ID") == "<logo7>" for p in msg.walk())


def test_reply_unchanged_by_forward(client, fake_mail):  # noqa: F811
    acc = _account(client)
    mid = _orig(acc, to="biuro@margot.test", files=False)
    form = client.get(f"/poczta/nowa?odpowiedz={mid}").text
    assert 'name="fwd"' not in form and "… pokaż cytowaną wiadomość" in form and "Nowa wiadomość" in form
    client.post("/poczta/nowa", data={"account_id": str(acc), "to": "jan@dostawca.test", "subject": "Re: Zamówienie 15",
                                      "body": "Dziękuję.", "in_reply_to": "<z15@dostawca.test>", "reply_id": str(mid),
                                      "quote_on": "1"})
    plain = FakeSmtp.sent[-1].get_body(("plain",)).get_content()
    assert "> Dzień dobry," in plain and "Przekazana wiadomość" not in plain


def test_forward_draft_and_schedule_keep_mode(client, fake_mail):  # noqa: F811
    acc = _account(client)
    mid = _orig(acc, to="biuro@margot.test")
    page = client.get(f"/poczta/nowa?przekaz={mid}&zal=1").text
    att = re.search(r'name="fwd_att" value="(\d+)"', page).group(1)
    r = client.post("/poczta/nowa", data={"account_id": str(acc), "to": "a@b.test", "subject": "Fwd: Zamówienie 15",
                                          "body": "x", "reply_id": str(mid), "fwd": "1", "quote_on": "1",
                                          "fwd_att": [att], "action": "draft"}, follow_redirects=False)
    assert r.status_code == 303
    from app.db import SessionLocal
    from app.models import MailMessage
    from app.mail import schedule as mail_schedule
    with SessionLocal() as db:
        d = db.query(MailMessage).filter_by(direction="drf").one()
        did = d.id
        assert [a.filename for a in d.attachments] == ["zamowienie.pdf"]
    again = client.get(f"/poczta/nowa?robocza={did}").text
    assert 'name="fwd" value="1"' in again and "Przekazana wiadomość" in again
    when = (dt.date.today() + dt.timedelta(days=2)).isoformat()
    r = client.post("/poczta/nowa", data={"account_id": str(acc), "to": "a@b.test", "subject": "Fwd: Zamówienie 15",
                                          "body": "x", "reply_id": str(mid), "fwd": "1", "quote_on": "1",
                                          "fwd_att": [att], "action": "schedule", "send_date": when, "send_time": "09:00"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    with SessionLocal() as db:
        s = db.query(MailMessage).filter_by(direction="sch").one()
        mail_schedule.deliver(db, s, "test")
        db.commit()
    msg = FakeSmtp.sent[-1]
    plain = msg.get_body(("plain",)).get_content()
    assert "Przekazana wiadomość" in plain and "> Dzień" not in plain
    assert [p.get_filename() for p in msg.iter_attachments()] == ["zamowienie.pdf"]


def test_forward_firmao_mail_without_files(client, fake_mail):  # noqa: F811
    acc = _account(client)
    mid = _orig(acc, to="biuro@margot.test", files=False, firmao=True)
    view = client.get(f"/poczta/{mid}").text
    assert 'class="fwd-dd"' not in view and f"przekaz={mid}&amp;zal=0" in view
    assert client.get(f"/poczta/nowa?przekaz={mid}&zal=1").status_code == 200


def test_forward_on_contractor_and_contact_cards(client, fake_mail):  # noqa: F811
    acc = _account(client)
    from app.db import SessionLocal
    from app.models import Company, Contact, Contractor
    with SessionLocal() as db:
        comp = db.query(Company).order_by(Company.id).first().id
        c = Contractor(company_id=comp, name="Dostawca Jan", email="jan@dostawca.test")
        db.add(c); db.flush()
        p = Contact(company_id=comp, contractor_id=c.id, first_name="Jan", last_name="Dostawca", email="jan@dostawca.test")
        db.add(p); db.commit()
        cid, pid = c.id, p.id
    mid = _orig(acc, to="biuro@margot.test")
    card = client.get(f"/kontrahenci/{cid}").text
    assert 'class="btn fwd small"' in card and f"przekaz={mid}&amp;zal=1&amp;wroc=/kontrahenci/{cid}" in card
    assert 'class="btn small reply"' in card  # Odpowiedz bez zmian
    page = client.get(f"/kontakty/{pid}").text
    assert 'class="btn fwd small"' in page and f"przekaz={mid}&amp;zal=0&amp;wroc=/kontakty/{pid}" in page


def test_forward_other_company_mail_404(client, fake_mail):  # noqa: F811
    _account(client)
    other = _foreign_company()
    from app.db import SessionLocal
    from app.models import MailAccount, MailMessage
    with SessionLocal() as db:
        fa = MailAccount(company_id=other, email="x@obca.test", username="x", password_enc="", imap_host="i", smtp_host="s")
        db.add(fa); db.commit()
        om = MailMessage(account_id=fa.id, direction="in", folder="INBOX", subject="Obcy", from_addr="a@b.test",
                         to_addrs="x@obca.test", date=dt.datetime(2026, 12, 1), body_text="tajne")
        db.add(om); db.commit(); oid = om.id
    r = client.get(f"/poczta/nowa?przekaz={oid}&zal=1")
    assert r.status_code == 404 and "tajne" not in r.text


def test_forward_preview_shows_original_look_and_text_fallback(client, fake_mail):  # noqa: F811
    acc = _account(client)
    html_mail = _orig(acc, to="biuro@margot.test", files=False, inline=True)
    page = client.get(f"/poczta/nowa?przekaz={html_mail}&zal=0").text
    assert f'<iframe id="fwd-frame" class="fwd-frame" title="Przekazywana wiadomość" src="/poczta/{html_mail}/html"' in page
    frame = client.get(f"/poczta/{html_mail}/html").text
    assert "<b>Dzień dobry</b>" in frame and f"/poczta/{html_mail}/cid/" in frame  # obrazek z tresci widoczny
    text_mail = _orig(acc, to="biuro@margot.test", files=False)
    page = client.get(f"/poczta/nowa?przekaz={text_mail}&zal=0").text
    assert 'id="fwd-frame"' not in page and "w załączniku zamówienie." in page


def test_forward_back_kept_after_send_error(client, fake_mail):  # noqa: F811
    acc = _account(client)
    mid = _orig(acc, to="biuro@margot.test")
    page = client.get(f"/poczta/nowa?przekaz={mid}&zal=0&wroc=/kontakty/5").text
    assert 'name="back" value="/kontakty/5"' in page
    r = client.post("/poczta/nowa", data={"account_id": str(acc), "to": "", "subject": "Fwd: Zamówienie 15", "body": "x",
                                          "reply_id": str(mid), "fwd": "1", "quote_on": "1", "back": "/kontakty/5"})
    assert r.status_code == 200 and "Podaj adres odbiorcy" in r.text
    assert 'name="back" value="/kontakty/5"' in r.text and 'name="fwd" value="1"' in r.text


def test_forward_attachment_stays_checked_after_send_error(client, fake_mail):  # noqa: F811
    acc = _account(client)
    mid = _orig(acc, to="biuro@margot.test")
    page = client.get(f"/poczta/nowa?przekaz={mid}&zal=1").text
    att = re.search(r'name="fwd_att" value="(\d+)"', page).group(1)
    r = client.post("/poczta/nowa", data={"account_id": str(acc), "to": "", "subject": "Fwd: Zamówienie 15", "body": "x",
                                          "reply_id": str(mid), "fwd": "1", "quote_on": "1", "fwd_att": [att]})
    assert "Podaj adres odbiorcy" in r.text
    assert re.search(rf'name="fwd_att" value="{att}" checked', r.text), r.text[r.text.find("fwd-att"):][:600]


def test_forward_attachment_checked_after_blocked_send_on_test_panel(client, fake_mail, monkeypatch):  # noqa: F811
    acc = _account(client)
    mid = _orig(acc, to="biuro@margot.test")
    page = client.get(f"/poczta/nowa?przekaz={mid}&zal=1").text
    att = re.search(r'name="fwd_att" value="(\d+)"', page).group(1)
    from app import config
    monkeypatch.setattr(config, "TEST_PANEL", True)
    r = client.post("/poczta/nowa", data={"account_id": str(acc), "to": "a@b.test", "subject": "Fwd: Zamówienie 15",
                                          "body": "x", "reply_id": str(mid), "fwd": "1", "quote_on": "1", "fwd_att": [att]})
    assert r.status_code == 200 and FakeSmtp.sent == []
    assert re.search(rf'name="fwd_att" value="{att}" checked', r.text), r.text[r.text.find("fwd-att"):][:600]
