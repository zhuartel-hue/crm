"""Logo marki w edytorze i w mailu (3.12.2026): w stronie edytora podpisany adres /logo/... zamiast kilku kopii data:
(strona ok. 800 KB), logo zmniejszone do 600 px w mailu i podgladzie; zly podpis = 404; obca firma nie widzi adresu."""
import io

from test_mail import FakeSmtp, _account, fake_mail  # noqa: F401


def _png(w, h):
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (w, h), (30, 136, 229)).save(b, "PNG")
    return b.getvalue()


def test_logo_url_scaled_and_signed(client, fake_mail):  # noqa: F811
    acc = _account(client)
    from PIL import Image
    from app import brands
    from app.db import SessionLocal
    from app.models import CompanyBrand, EmailTemplate, MailAccount
    with SessionLocal() as db:
        a = db.get(MailAccount, acc)
        b = CompanyBrand(company_id=a.company_id, name="IPKAM", logo=_png(1280, 586), logo_type="image/png")
        db.add(b); db.flush()
        a.brand_id = b.id
        t = EmailTemplate(company_id=a.company_id, kind="general", name="Z logo", subject="T", account_id=acc,
                          body_html="<div>Dzień dobry</div>{logo}", body="Dzień dobry")
        db.add(t); db.commit()
        bid, tid = b.id, t.id
    page = client.get(f"/szablony/{tid}").text
    assert "data:image/png;base64" not in page and f"/logo/{brands.logo_token('b', bid)}" in page
    page = client.get(f"/poczta/nowa?szablon={tid}").text
    assert "data:image/png;base64" not in page and f"/logo/{brands.logo_token('b', bid)}" in page
    # Adres dziala bez logowania (ramka podgladu nie ma ciasteczek), logo ma 600 px.
    client.cookies.clear()
    r = client.get(f"/logo/{brands.logo_token('b', bid)}")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(r.content)).width == 600
    assert client.get(f"/logo/b{bid}-00000000000000000000").status_code == 404
    assert client.get(f"/logo/c{bid}-{brands.logo_token('b', bid).split('-')[1]}").status_code == 404


def test_mail_logo_scaled_on_send(client, fake_mail):  # noqa: F811
    acc = _account(client)
    from PIL import Image
    from app.db import SessionLocal
    from app.models import CompanyBrand, MailAccount
    with SessionLocal() as db:
        a = db.get(MailAccount, acc)
        b = CompanyBrand(company_id=a.company_id, name="IPKAM", logo=_png(1280, 586), logo_type="image/png")
        db.add(b); db.flush()
        a.brand_id = b.id
        db.commit()
    r = client.post("/poczta/nowa", data={"account_id": str(acc), "to": "k@x.pl", "subject": "L",
                                          "body": "<div>Dzień dobry</div><div>[logo firmy]</div>", "body_fmt": "html"},
                    follow_redirects=False)
    assert r.status_code == 303
    imgs = [p for p in FakeSmtp.sent[-1].walk() if p.get_content_maintype() == "image"]
    assert len(imgs) == 1 and Image.open(io.BytesIO(imgs[0].get_payload(decode=True))).width == 600
    with SessionLocal() as db:
        assert len(db.get(CompanyBrand, b.id).logo) > 0  # oryginal w bazie bez zmian
        assert Image.open(io.BytesIO(db.get(CompanyBrand, b.id).logo)).width == 1280
