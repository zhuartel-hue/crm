"""Adresy e-mail w Sygnavo nie moga byc podmieniane przez Cloudflare na "[email protected]" (wlasciciel 3.12.2026,
mail "Re: Zapytanie"): kazda strona HTML ma Cache-Control: no-transform, takze tresc maila w ramce (bez skryptow)."""
from test_mail import _account, fake_mail  # noqa: F401


def test_html_pages_have_no_transform(client, fake_mail):  # noqa: F811
    acc = _account(client)
    from app.db import SessionLocal
    from app.models import MailMessage
    with SessionLocal() as db:
        m = MailMessage(account_id=acc, direction="in", folder="INBOX", uid=1, subject="Zapytanie",
                        from_addr="klient@x.pl", body_text="x",
                        body_html="<div>Pisze klient@x.pl, odpowiedz na info@sygnavo.com</div>")
        db.add(m); db.commit()
        mid = m.id
    r = client.get(f"/poczta/{mid}/html")
    cc = r.headers["cache-control"]
    assert "no-transform" in cc and "no-store" in cc and "private" in cc  # dotychczasowe zostaja
    assert "info@sygnavo.com" in r.text
    for url in ("/poczta", f"/poczta/{mid}", "/kontrahenci", "/ustawienia/poczta", "/login"):
        r = client.get(url)
        assert r.status_code == 200 and "no-transform" in r.headers.get("cache-control", ""), url
    # Pliki (nie HTML) bez zmian.
    r = client.get("/static/app.css")
    assert "no-transform" not in r.headers.get("cache-control", "")
