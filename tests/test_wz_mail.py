"""WZ: "Wyslij mailem" (wlasciciel 5.12.2026 "tutaj nie ma opcji wyslij mailem") - jak na ofercie:
nowa wiadomosc z szablonem "Wysylka WZ", Do = kontrahent (jego osoby po kliknieciu), PDF WZ z cenami albo bez.
Nic nie wysyla sie samo: wysylka dopiero przyciskiem "Wyslij" w Poczcie."""
import datetime as dt
import io
import re

from pypdf import PdfReader

from test_mail import FakeSmtp, _account, fake_mail  # noqa: F401
from test_wz import _doc, _new_product


def _contractor(email="magazyn@klub.test"):
    from app.db import SessionLocal
    from app.models import Company, Contractor
    with SessionLocal() as db:
        cid = db.query(Company).order_by(Company.id).first().id
        c = Contractor(company_id=cid, name="Klub Sportowy Test", nip="5550001122", email=email)
        db.add(c)
        db.commit()
        return c.id


def _wz_for(client, ctr_id, kind="wz"):
    wid = _doc(client, kind, _new_product(client, code=f"K-{kind}-{ctr_id}", stock="50"), "3")
    from app.db import SessionLocal
    from app.models import Delivery
    with SessionLocal() as db:
        d = db.get(Delivery, wid)
        d.contractor_id = ctr_id
        db.commit()
        return wid, d.number


def _pdf_text(data: bytes) -> str:
    return "".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages)


def _attachments(msg):
    return {p.get_filename(): p.get_payload(decode=True) for p in msg.walk() if p.get_filename()}


def test_wz_view_has_send_button_only_for_issued_wz_with_mailbox(client, fake_mail):  # noqa: F811
    ctr = _contractor()
    wid, _ = _wz_for(client, ctr)
    # bez skrzynki pocztowej przycisku nie ma (nie ma czym wyslac)
    assert "Wyślij mailem" not in client.get(f"/wz/{wid}").text
    _account(client)
    view = client.get(f"/wz/{wid}").text
    assert f'href="/poczta/nowa?wz={wid}"' in view
    # dotychczasowe przyciski WZ zostaja na miejscu, w tej samej kolejnosci
    order = [view.index(x) for x in (f"/wz/{wid}/pdf\"", "PDF bez cen", f"/wz/{wid}/edytuj", "Wyślij mailem",
                                     "Wystaw fakturę z WZ")]
    assert order == sorted(order)
    # PZ (przyjecie od dostawcy) nie ma wysylki
    pz, _ = _wz_for(client, ctr, kind="pz")
    assert "Wyślij mailem" not in client.get(f"/wz/{pz}").text


def test_compose_from_wz_prefills_and_sends_pdf_with_or_without_prices(client, fake_mail):  # noqa: F811
    acc = _account(client)
    ctr = _contractor()
    wid, number = _wz_for(client, ctr)
    page = client.get(f"/poczta/nowa?wz={wid}").text
    assert 'value="magazyn@klub.test"' in page  # Do = kontrahent
    assert f'data-suggest-kontrahent="{ctr}"' in page  # po kliknieciu lista jego osob
    assert f'name="wz_id" value="{wid}"' in page
    assert f"Załącz PDF: WZ {number}" in page and 'name="wz_prices" value="1" checked' in page and "bez cen" in page
    assert f"WZ {number}" in re.search(r'name="subject" value="([^"]*)"', page).group(1)  # szablon "Wysylka WZ"
    assert "Wysyłka WZ" in page
    assert not FakeSmtp.sent  # samo otwarcie nic nie wysyla

    base = {"account_id": str(acc), "to": "magazyn@klub.test", "subject": f"WZ {number}", "body": "Dzień dobry",
            "wz_id": str(wid), "attach_wz": "1", "action": "send"}
    r = client.post("/poczta/nowa", data={**base, "wz_prices": "1"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/wz/{wid}", r.text
    files = _attachments(FakeSmtp.sent[-1])
    name = number.replace("/", "-") + ".pdf"
    assert list(files) == [name]
    assert "brutto" in _pdf_text(files[name]).lower()

    r = client.post("/poczta/nowa", data={**base, "wz_prices": "0"}, follow_redirects=False)
    assert r.status_code == 303
    files = _attachments(FakeSmtp.sent[-1])
    name = number.replace("/", "-") + "-bez-cen.pdf"
    assert list(files) == [name]
    text = _pdf_text(files[name])
    assert "Kabel C6" in text and "brutto" not in text.lower()

    # bez zaznaczenia "Zalacz PDF" mail idzie bez pliku
    client.post("/poczta/nowa", data={k: v for k, v in base.items() if k != "attach_wz"})
    assert _attachments(FakeSmtp.sent[-1]) == {}
    # wpis w historii zmian WZ
    from app.db import SessionLocal
    from app.models import AuditLog
    with SessionLocal() as db:
        assert db.query(AuditLog).filter_by(action="wz.mail", entity_id=wid).count() == 3


def test_compose_from_draft_wz_or_other_company_refused(client, fake_mail):  # noqa: F811
    _account(client)
    ctr = _contractor()
    pid = _new_product(client, code="K-szkic")
    data = {"kind": "wz", "issue_date": "2027-02-03", "contractor_id": str(ctr), "recipient_name": "Klub",
            "recipient_address": "", "item_name": ["Kabel C6"], "item_qty": ["1"], "item_unit": ["m"],
            "item_product": [str(pid)], "item_price": ["2,00"], "item_rate": ["23"], "notes": "", "action": "draft"}
    r = client.post("/wz/nowa", data=data, follow_redirects=False)
    draft_id = int(r.headers["location"].rsplit("/", 1)[1])
    assert "Wyślij mailem" not in client.get(f"/wz/{draft_id}").text
    r = client.get(f"/poczta/nowa?wz={draft_id}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/wz/{draft_id}"
    assert client.get("/poczta/nowa?wz=999999").status_code == 404


def test_wz_without_prices_has_single_pdf_option(client, fake_mail):  # noqa: F811
    _account(client)
    ctr = _contractor()
    wid = _doc(client, "wz", _new_product(client, code="K-bc", stock="9"), "2", price="")
    from app.db import SessionLocal
    from app.models import Delivery
    with SessionLocal() as db:
        db.get(Delivery, wid).contractor_id = ctr
        db.commit()
    page = client.get(f"/poczta/nowa?wz={wid}").text
    assert 'name="attach_wz"' in page and 'name="wz_prices"' not in page


def test_schedule_from_wz_keeps_pdf_and_returns_to_wz(client, fake_mail):  # noqa: F811
    acc = _account(client)
    wid, number = _wz_for(client, _contractor())
    r = client.post("/poczta/nowa", data={"account_id": str(acc), "to": "magazyn@klub.test", "subject": f"WZ {number}",
                                          "body": "Dzień dobry", "wz_id": str(wid), "attach_wz": "1", "wz_prices": "0",
                                          "action": "schedule", "send_date": (dt.date.today() + dt.timedelta(days=3)).isoformat(), "send_time": "08:00"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/wz/{wid}", r.text
    assert not FakeSmtp.sent
    from app.db import SessionLocal
    from app.models import MailMessage
    with SessionLocal() as db:
        m = db.query(MailMessage).filter_by(direction="sch").one()
        assert [a.filename for a in m.attachments] == [number.replace("/", "-") + "-bez-cen.pdf"]
        assert '"wz_id": ' in m.send_meta
        mid = m.id
    # otwarcie zaplanowanej: PDF jest w zachowanych zalacznikach, WZ zostaje przypisana
    page = client.get(f"/poczta/nowa?robocza={mid}").text
    assert f'name="wz_id" value="{wid}"' in page and "-bez-cen.pdf" in page
