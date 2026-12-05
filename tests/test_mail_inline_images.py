"""Obrazki w tresci maila (wlasciciel 3.12.2026: odpowiedzi klientom ze zrzutem ekranu prosto z Sygnavo, nie przez
Gmaila): wklejony obrazek (data:) wychodzi jako czesc cid: w miejscu wstawienia, nie jako zalacznik; Wyslane pokazuje
go w tresci; narzedzie send_email (MCP) wstawia obrazki w miejsce [obraz: nazwa]; obca firma nie widzi obrazka."""
import base64
import io

from test_mail import FakeSmtp, _account, fake_mail  # noqa: F401
from test_mail_order_templates import _foreign_company


def _png(color=(30, 136, 229), size=(40, 20)) -> bytes:
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", size, color).save(b, "PNG")
    return b.getvalue()


def _check_inline(msg, png: bytes, before: str, after: str):
    html = msg.get_body(("html",)).get_content()
    assert "data:" not in html and "cid:" in html
    assert html.index(before) < html.index("cid:") < html.index(after)  # obrazek miedzy akapitami
    parts = [p for p in msg.walk() if p.get_content_maintype() == "image"]
    assert len(parts) == 1 and parts[0].get_payload(decode=True) == png
    cid = parts[0]["Content-ID"].strip("<>")
    assert f"cid:{cid}" in html and parts[0].get_content_disposition() == "inline"
    assert not list(msg.iter_attachments()) or all(p.get_content_maintype() != "image" for p in msg.iter_attachments())
    assert "data:image" not in msg.get_body(("plain",)).get_content()


def test_compose_inline_image_sent_as_cid_and_shown_in_sent(client, fake_mail):  # noqa: F811
    acc = _account(client)
    png = _png()
    body = ("<div>Dzień dobry,</div><div>tak to wygląda:</div><div><img src=\"data:image/png;base64,"
            + base64.b64encode(png).decode() + "\" alt=\"zrzut\" width=\"40\" style=\"max-width:100%;height:auto\"></div>"
            "<div>Pozdrawiam</div>")
    r = client.post("/poczta/nowa", data={"account_id": str(acc), "to": "klient@x.pl", "cc": "", "subject": "Zrzut",
                                          "body": body, "body_fmt": "html", "in_reply_to": "", "invoice_id": ""},
                    follow_redirects=False)
    assert r.status_code == 303, r.text[:500]
    _check_inline(FakeSmtp.sent[-1], png, "tak to wygląda", "Pozdrawiam")
    from app.db import SessionLocal
    from app.models import MailMessage
    with SessionLocal() as db:
        m = db.query(MailMessage).filter_by(direction="out", subject="Zrzut").one()
        mid = m.id
        att = [a for a in m.attachments if a.inline]
        assert len(att) == 1 and att[0].data == png
    # Wyslane: obrazek w tresci (adres w programie), nie na liscie zalacznikow.
    frame = client.get(f"/poczta/{mid}/html").text
    assert f"/poczta/{mid}/cid/{att[0].id}" in frame
    img = client.get(f"/poczta/{mid}/cid/{att[0].id}")
    assert img.status_code == 200 and img.content == png


def test_large_body_with_image_over_1mb_is_accepted(client, fake_mail):  # noqa: F811
    acc = _account(client)
    import os
    from PIL import Image
    b = io.BytesIO()
    Image.frombytes("RGB", (700, 700), os.urandom(700 * 700 * 3)).save(b, "PNG")  # ~1,4 MB, nie da sie skompresowac
    png = b.getvalue()
    assert len(png) > 1024 * 1024
    body = "<div>Zrzut:</div><img src=\"data:image/png;base64," + base64.b64encode(png).decode() + "\"><div>Koniec</div>"
    r = client.post("/poczta/nowa", data={"account_id": str(acc), "to": "klient@x.pl", "subject": "Duzy",
                                          "body": body, "body_fmt": "html"}, follow_redirects=False)
    assert r.status_code == 303, r.text[:300]
    _check_inline(FakeSmtp.sent[-1], png, "Zrzut", "Koniec")


def test_draft_keeps_image_and_svg_data_is_dropped(client, fake_mail):  # noqa: F811
    acc = _account(client)
    png = _png((200, 0, 0))
    svg = base64.b64encode(b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>").decode()
    body = (f"<div>A</div><img src=\"data:image/png;base64,{base64.b64encode(png).decode()}\">"
            f"<img src=\"data:image/svg+xml;base64,{svg}\"><div>B</div>")
    r = client.post("/poczta/nowa", data={"account_id": str(acc), "to": "k@x.pl", "subject": "Rob", "body": body,
                                          "body_fmt": "html", "action": "draft"}, follow_redirects=False)
    assert r.status_code == 303
    from app.db import SessionLocal
    from app.models import MailMessage
    with SessionLocal() as db:
        d = db.query(MailMessage).filter_by(direction="drf", subject="Rob").one()
        did = d.id
        assert "data:image/png" in d.body_html
    page = client.get(f"/poczta/nowa?robocza={did}").text
    assert "data:image/png;base64," in page  # obrazek wraca do edytora
    r = client.post("/poczta/nowa", data={"account_id": str(acc), "to": "k@x.pl", "subject": "Rob", "body": body,
                                          "body_fmt": "html", "draft_id": str(did)}, follow_redirects=False)
    assert r.status_code == 303
    html = FakeSmtp.sent[-1].get_body(("html",)).get_content()
    assert "svg" not in html and "data:" not in html and html.count("cid:") == 1


def test_mcp_send_email_images(client, fake_mail):  # noqa: F811
    acc = _account(client)
    other = _foreign_company()
    png = _png((0, 160, 80))
    from app import mail_tools
    from app.db import SessionLocal
    from app.models import Company, MailAccount
    with SessionLocal() as db:
        c = db.get(Company, db.get(MailAccount, acc).company_id)
        nip = c.id
    import pytest
    from app import services as svc
    with SessionLocal() as db:
        out = mail_tools.send_email(db, "test", {
            "company": nip, "to": "klient@x.pl", "subject": "Odp",
            "body": "Dzień dobry,\n\nproszę kliknąć tutaj:\n[obraz: zrzut.png]\nPozdrawiam",
            "images": [{"name": "zrzut.png", "content_base64": base64.b64encode(png).decode()}]})
    assert out["sent"]
    msg = FakeSmtp.sent[-1]
    _check_inline(msg, png, "kliknąć tutaj", "Pozdrawiam")
    assert "[obraz" not in msg.get_body(("plain",)).get_content() and "[obraz" not in msg.get_body(("html",)).get_content()
    with SessionLocal() as db, pytest.raises(svc.ServiceError):
        mail_tools.send_email(db, "test", {"company": nip, "to": "k@x.pl", "subject": "x", "body": "x",
                                           "images": [{"name": "a.svg", "content_base64": "PHN2Zz4="}]})
    with SessionLocal() as db, pytest.raises(svc.ServiceError):
        mail_tools.send_email(db, "test", {"company": nip, "to": "k@x.pl", "subject": "x", "body": "x",
                                           "images": [{"name": "a.png", "content_base64": "nie base64!"}]})
    # Obca firma: jej skrzynki nie da sie uzyc.
    if other:
        with SessionLocal() as db, pytest.raises(svc.ServiceError):
            mail_tools.send_email(db, "test", {"company": other, "mailbox": "biuro@margot.test", "to": "k@x.pl",
                                               "subject": "x", "body": "x"})
