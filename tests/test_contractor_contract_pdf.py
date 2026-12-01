"""Podpisana umowa PDF dodawana z karty kontrahenta (zakladka Umowy)."""
import datetime as dt

from app import notify
from app.db import SessionLocal
from app.models import ContractFile, Contractor, Notification, RecurringInvoice

PDF = b"%PDF-1.7 podpisana umowa"


def _contractor(company_id=1, name="Klient Umowa"):
    with SessionLocal() as db:
        c = Contractor(company_id=company_id, name=name, nip="5551859956")
        db.add(c)
        db.commit()
        return c.id


def test_new_contract_from_card(client, monkeypatch):
    monkeypatch.setattr(notify, "OVERDUE_HOUR", 0)  # test nie zalezy od godziny uruchomienia
    cid = _contractor()
    end = dt.date.today() + dt.timedelta(days=20)
    r = client.post(f"/kontrahenci/{cid}/umowa-pdf",
                    data={"number": "12/2026", "signed_date": "2026-11-20", "start_date": "2026-12-01",
                          "end_date": end.isoformat(), "kind": "contract"},
                    files={"file": ("umowa podpisana.pdf", PDF, "application/octet-stream")}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/kontrahenci/{cid}#umowy"
    with SessionLocal() as db:
        u = db.query(RecurringInvoice).filter_by(contractor_id=cid).one()
        assert u.name == "Umowa 12/2026" and not u.invoicing and u.active and u.end_date == end
        assert u.signed_date == dt.date(2026, 11, 20) and u.start_date == dt.date(2026, 12, 1)
        f = db.query(ContractFile).filter_by(recurring_id=u.id).one()
        assert f.content_type == "application/pdf" and f.kind == "contract" and f.company_id == 1
        rid, fid = u.id, f.id
    page = client.get(f"/kontrahenci/{cid}").text
    assert "Dodaj podpisaną umowę" in page and f"/umowy/{rid}/pliki/{fid}" in page and "kończy się za 20 dni" in page
    assert client.get(f"/umowy/{rid}/pliki/{fid}").content == PDF
    # aneks do tej samej umowy
    r = client.post(f"/kontrahenci/{cid}/umowa-pdf", data={"umowa": str(rid), "kind": "annex", "title": "Aneks 1"},
                    files={"file": ("aneks.jpg", b"\xff\xd8\xff obraz", "image/jpeg")}, follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        assert db.query(RecurringInvoice).filter_by(contractor_id=cid).count() == 1
        assert sorted(f.kind for f in db.query(ContractFile).filter_by(recurring_id=rid)) == ["annex", "contract"]
    # przypomnienie o koncu umowy (raz na prog)
    with SessionLocal() as db:
        assert notify.contracts_ending_scan(db, today=end - dt.timedelta(days=20)) == 1
        assert notify.contracts_ending_scan(db, today=end - dt.timedelta(days=19)) == 0
        assert notify.contracts_ending_scan(db, today=end - dt.timedelta(days=7)) == 1
        n = db.query(Notification).filter_by(event="umowa_konczy").order_by(Notification.id).all()
        assert len(n) == 2 and "12/2026" in n[0].body and n[0].url == f"/umowy/{rid}"


def test_rejects_bad_files(client):
    cid = _contractor(name="Klient Złe Pliki")
    for name, raw in [("wirus.exe", b"MZ\x90\x00"), ("pusty.pdf", b"")]:
        client.post(f"/kontrahenci/{cid}/umowa-pdf", data={"number": "1"}, files={"file": (name, raw, "application/pdf")})
    with SessionLocal() as db:
        assert db.query(RecurringInvoice).filter_by(contractor_id=cid).count() == 0
        assert db.query(ContractFile).count() == 0


def test_other_company_cannot_attach(client):
    cid = _contractor(name="Klient A")
    with SessionLocal() as db:
        other = db.query(RecurringInvoice).count()
    client.post("/firma/2")
    r = client.post(f"/kontrahenci/{cid}/umowa-pdf", data={"number": "X"},
                    files={"file": ("u.pdf", PDF, "application/pdf")}, follow_redirects=False)
    assert r.status_code == 404
    cid2 = _contractor(company_id=2, name="Klient B")
    client.post(f"/kontrahenci/{cid2}/umowa-pdf", data={"number": "B1"}, files={"file": ("u.pdf", PDF, "application/pdf")})
    with SessionLocal() as db:
        rid_b = db.query(RecurringInvoice).filter_by(contractor_id=cid2).one().id
    client.post("/firma/1")
    # firma A nie dolaczy pliku do umowy firmy B ani nie otworzy jej pliku
    assert client.post(f"/kontrahenci/{cid}/umowa-pdf", data={"umowa": str(rid_b)},
                       files={"file": ("u.pdf", PDF, "application/pdf")}, follow_redirects=False).status_code == 404
    with SessionLocal() as db:
        assert db.query(RecurringInvoice).count() == other + 1
