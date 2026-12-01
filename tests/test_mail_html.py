"""Maile HTML z grafika: oczyszczanie tresci, obrazki osadzone (cid:), obrazy z internetu przez serwer
posredniczacy, piksele sledzace, zaufani nadawcy (osobno dla firmy)."""
import base64
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from urllib.parse import parse_qs, urlsplit

from test_mail import _account, fake_mail  # noqa: F401 - fixture

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")

HTML = """<!DOCTYPE html><html><head><meta http-equiv="refresh" content="0;url=https://zly.test/">
<link rel="stylesheet" href="https://fonts.test/a.css"><style>@import url(https://x.test/b.css);
.hero{background-image:url('https://static.paczki.test/tlo.png')}</style></head>
<body onload="alert(1)"><table class="hero"><tr><td background="https://static.paczki.test/td.png">
<img alt="Logo" src="https://static.paczki.test/logo.png" width="108">
<h1>Zegar tyka!</h1><img src="cid:qr-1" alt="kod QR"><img src="cid:bez-nazwy" alt="ikona">
<a href="javascript:alert(2)">zle</a> <a href="https://paczki.test/sledz?n=1">Sledz paczke</a>
<script>alert(3)</script><iframe src="https://zly.test"></iframe><form action="https://zly.test"><input name="x"></form>
<img src="https://api.paczki.test/report-email/pl/abc" height="1" style="height:1px" alt="">
</td></tr></table></body></html>"""


def _inpost_like(uid=40):
    root = MIMEMultipart("mixed")
    root["From"] = "Paczki (via Poczta) <powiadomienia@paczki.test>"
    root["To"] = "biuro@margot.test"
    root["Subject"] = "Paczka czeka"
    root["Date"] = "Mon, 18 Jan 2027 10:00:00 +0100"
    root["Message-ID"] = f"<p{uid}@paczki.test>"
    rel = MIMEMultipart("related")
    rel.attach(MIMEText(HTML, "html", "utf-8"))
    qr = MIMEImage(PNG, "png")
    qr.add_header("Content-Disposition", "inline", filename="qrcode.png")
    qr.add_header("Content-ID", "<qr-1>")
    rel.attach(qr)
    ic = MIMEImage(PNG, "png")  # bez nazwy pliku: wczesniej ginal
    ic.add_header("Content-ID", "<bez-nazwy>")
    rel.attach(ic)
    root.attach(rel)
    return root.as_bytes()


def test_render_sanitizes_and_rewrites():
    from app.mail import html_view

    out, remote = html_view.render(HTML, lambda cid: f"/poczta/1/cid/{cid}", False)
    low = out.lower()
    for bad in ("<script", "alert(", "<iframe", "<form", "<input", "javascript:", "http-equiv=\"refresh\"",
                "<link", "@import", "onload", "report-email", "static.paczki.test"):
        assert bad not in low, bad
    assert 'src="/poczta/1/cid/qr-1"' in out and 'src="/poczta/1/cid/bez-nazwy"' in out
    assert 'href="https://paczki.test/sledz?n=1"' in out and 'target="_blank"' in out and "noreferrer" in out
    assert remote == 3  # logo, tlo z <style>, tlo komorki; piksel sledzacy usuniety, nie liczony
    assert "Zegar tyka!" in out and "color-scheme:light only" in out

    shown, _ = html_view.render(HTML, lambda cid: None, True)
    assert "static.paczki.test" not in shown.split("/poczta/obraz?u=")[0]
    assert shown.count("/poczta/obraz?u=") == 3 and "report-email" not in shown
    url = "https://static.paczki.test/logo.png"
    assert html_view.proxy_url(url) in shown.replace("&amp;", "&")


def test_render_handles_xml_declaration_and_plain_fragment():
    from app.mail import html_view

    out, _ = html_view.render('<?xml version="1.0" encoding="utf-8"?><p>Cześć <b>Jan</b></p>', lambda c: None, False)
    assert "Cześć" in out and "<b>Jan</b>" in out
    assert html_view.render("", lambda c: None, False) == ("", 0)


def test_inpost_like_mail_end_to_end(client, fake_mail):  # noqa: F811
    _account(client)
    fake_mail.folders["INBOX"] = {40: _inpost_like()}
    assert "Nowych wiadomości: 1" in client.post("/poczta/odswiez").text
    from app.db import SessionLocal
    from app.models import MailMessage

    with SessionLocal() as db:
        m = db.query(MailMessage).one()
        mid = m.id
        atts = {a.content_id: a for a in m.attachments}
        assert set(atts) == {"qr-1", "bez-nazwy"} and all(a.inline and a.data == PNG for a in atts.values())
        assert m.files == []  # kod QR nie wisi na liscie zalacznikow
        qr_id = atts["qr-1"].id

    view = client.get(f"/poczta/{mid}").text
    assert 'id="mail-frame"' in view and "Pokaż obrazy" in view and "Zawsze pokazuj od powiadomienia@paczki.test" in view
    assert "Załączniki" not in view
    assert "Zegar tyka!" in client.get(f"/poczta/{mid}?tekst=1").text

    h = client.get(f"/poczta/{mid}/html")
    csp = h.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "img-src 'self' data:" in csp and "allow-scripts" not in csp
    assert f"/poczta/{mid}/cid/{qr_id}" in h.text and "static.paczki.test" not in h.text and "<script" not in h.text
    img = client.get(f"/poczta/{mid}/cid/{qr_id}")
    assert img.content == PNG and img.headers["content-type"] == "image/png" and "sandbox" in img.headers[
        "content-security-policy"]
    assert "/poczta/obraz?u=" in client.get(f"/poczta/{mid}/html?obrazy=1").text

    # Zawsze pokazuj od nadawcy: obrazy od razu, wpis w ustawieniach poczty, mozna cofnac.
    r = client.post(f"/poczta/{mid}/obrazy", follow_redirects=False)
    assert r.status_code == 303
    view = client.get(f"/poczta/{mid}").text
    assert "Nie pokazuj automatycznie od powiadomienia@paczki.test" in view
    assert "/poczta/obraz?u=" in client.get(f"/poczta/{mid}/html").text
    settings = client.get("/ustawienia/poczta").text
    assert "Zawsze pokazuj obrazy od" in settings and "powiadomienia@paczki.test" in settings

    # Druga firma nie widzi maila ani zaufanych nadawcow pierwszej.
    client.post("/firma/2")
    assert client.get(f"/poczta/{mid}").status_code == 404
    assert client.get(f"/poczta/{mid}/cid/{qr_id}").status_code == 404
    assert "powiadomienia@paczki.test" not in client.get("/ustawienia/poczta").text
    client.post("/firma/1")

    client.post(f"/poczta/{mid}/obrazy", data={"usun": "1"})
    assert "Pokaż obrazy" in client.get(f"/poczta/{mid}").text


def test_old_mail_gets_inline_images_from_server(client, fake_mail):  # noqa: F811
    """Mail pobrany przed ta zmiana (kod QR jako zwykly zalacznik bez Content-ID) dostaje obrazek przy otwarciu."""
    _account(client)
    fake_mail.folders["INBOX"] = {41: _inpost_like(41)}
    client.post("/poczta/odswiez")
    from app.db import SessionLocal
    from app.models import MailAttachment, MailMessage

    with SessionLocal() as db:
        m = db.query(MailMessage).one()
        mid = m.id
        for a in list(m.attachments):  # stan sprzed zmiany: qrcode.png bez cid, obrazek bez nazwy pominiety
            if a.content_id == "bez-nazwy":
                db.delete(a)
            else:
                a.content_id, a.inline = "", False
        db.commit()
        assert len(db.query(MailMessage).one().files) == 1

    h = client.get(f"/poczta/{mid}/html").text
    with SessionLocal() as db:
        atts = db.query(MailAttachment).filter_by(message_id=mid).all()
        assert {a.content_id for a in atts} == {"qr-1", "bez-nazwy"} and all(a.inline for a in atts)
        assert len(atts) == 2  # bez dubla qrcode.png
    assert h.count(f"/poczta/{mid}/cid/") == 2


def test_image_proxy_requires_signature_and_public_host(client, monkeypatch):
    from app.mail import html_view

    url = "https://static.paczki.test/logo.png"
    assert client.get("/poczta/obraz", params={"u": url, "s": "zly"}).status_code == 404
    for internal in ("http://127.0.0.1/admin.png", "http://169.254.169.254/latest/meta-data", "http://localhost/x.png"):
        r = client.get("/poczta/obraz", params={"u": internal, "s": html_view.sign(internal)})
        assert r.status_code == 404, internal

    monkeypatch.setattr(html_view, "fetch_image", lambda u: (PNG, "image/png"))
    p = urlsplit(html_view.proxy_url(url))
    q = {k: v[0] for k, v in parse_qs(p.query).items()}
    r = client.get(p.path, params=q)
    assert r.status_code == 200 and r.content == PNG and r.headers["x-content-type-options"] == "nosniff"

    import pytest

    with pytest.raises(html_view.ProxyError):
        html_view._public_host("10.0.0.5", 80)


def test_image_trust_isolated_between_firms(client):
    """Zaufani nadawcy obrazow jednej firmy nie sa widoczni ani usuwalni z drugiej."""
    from app.db import SessionLocal
    from app.models import MailImageTrust

    with SessionLocal() as db:
        t = MailImageTrust(company_id=1, pattern="newsletter@firma-a.test")
        db.add(t)
        db.commit()
        tid = t.id
    client.post("/firma/2")
    assert "newsletter@firma-a.test" not in client.get("/ustawienia/poczta").text
    assert client.post(f"/ustawienia/poczta/obrazy/{tid}/usun").status_code == 404
    with SessionLocal() as db:
        assert db.get(MailImageTrust, tid) is not None
    client.post("/firma/1")
    assert "newsletter@firma-a.test" in client.get("/ustawienia/poczta").text


def test_image_proxy_pins_checked_ip(monkeypatch):
    """Polaczenie idzie na adres IP sprawdzony przy walidacji (bez drugiego zapytania DNS - ochrona przed
    DNS rebinding); Host i SNI zostaja dla prawdziwej nazwy, przekierowanie na adres wewnetrzny jest blokowane."""
    import socket

    import httpx
    import pytest

    from app.mail import html_view

    answers = {"img.paczki.test": "93.184.216.34", "wew.paczki.test": "127.0.0.1"}
    calls = []

    def fake_dns(host, port, *a, **kw):
        calls.append(host)
        ip = answers[host]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]

    seen = []

    def handler(request):
        seen.append((request.url.host, request.headers["host"], request.extensions.get("sni_hostname")))
        if request.url.path == "/przekieruj.png":
            return httpx.Response(302, headers={"location": "http://wew.paczki.test/x.png"})
        return httpx.Response(200, content=PNG, headers={"content-type": "image/png"})

    monkeypatch.setattr(socket, "getaddrinfo", fake_dns)
    monkeypatch.setattr(html_view, "_transport", httpx.MockTransport(handler))
    assert html_view.fetch_image("https://img.paczki.test/logo.png") == (PNG, "image/png")
    assert seen == [("93.184.216.34", "img.paczki.test", "img.paczki.test")]
    assert calls == ["img.paczki.test"]  # jedno zapytanie DNS, polaczenie na sprawdzony adres

    with pytest.raises(html_view.ProxyError):  # przekierowanie na adres wewnetrzny: odrzucone przed polaczeniem
        html_view.fetch_image("https://img.paczki.test/przekieruj.png")
    assert all(h != "127.0.0.1" for h, _, _ in seen)
    answers["img.paczki.test"] = "10.0.0.7"  # DNS wskazuje adres prywatny: bez polaczenia
    n = len(seen)
    with pytest.raises(html_view.ProxyError):
        html_view.fetch_image("https://img.paczki.test/logo.png")
    assert len(seen) == n


def test_file_size_label():
    from app.main import _rozmiar

    assert (_rozmiar(417), _rozmiar(12_800), _rozmiar(3_565_158), _rozmiar(None)) == ("417 B", "12 kB", "3,4 MB", "0 B")


def test_plain_gmail_mail_gets_readable_default_font_but_sender_style_wins():
    """Zwykly mail z Gmaila nie podaje kroju pisma; bez domyslnego stylu ramka pokazywala go szeryfowym
    Times New Roman (zgloszenie wlasciciela 01.12.2026, mail od ksiegowej). Domyslny krój jest bezszeryfowy,
    ale ma wage 0 i stoi przed trescia, wiec style nadawcy (newslettery) wygrywaja i wygladaja jak dotad."""
    from app.mail import html_view

    gmail = ('<div dir="ltr">w załączeniu rachunek<br clear="all"><span class="gmail_signature_prefix">-- </span>'
             '<div class="gmail_signature"><font size="1"><b>KLAUZULA POUFNOŚCI:</b> Ten e-mail</font></div></div>')
    out, _ = html_view.render(gmail, lambda c: None, False)
    base = f"<style>{html_view.BASE_CSS}</style>"
    assert base in out and out.index(base) < out.index("w załączeniu rachunek")
    assert "sans-serif" in html_view.BASE_CSS and html_view.BASE_CSS.startswith(":where(body){")
    # Nic, co zmieniloby zaprojektowane maile: bez !important, bez rozmiaru i interlinii.
    for zakazane in ("!important", "font-size", "line-height", "font:"):
        assert zakazane not in html_view.BASE_CSS
    assert '<font size="1">' in out  # drobna stopka nadawcy zostaje taka, jak ja ustawil

    designed = '<html><head><style>body{font-family:Georgia,serif}</style></head><body><p>Newsletter</p></body></html>'
    out, _ = html_view.render(designed, lambda c: None, False)
    assert out.index(base) < out.index("body{font-family:Georgia,serif}")
