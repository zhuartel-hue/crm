"""Koszt ze zdjecia (app/koszty_ai.py): przygotowanie pliku, sprawdzenie odczytu, limit miesieczny firmy,
modul per firma, brak zapisu tresci, plik zapisany przy koszcie, alarmy i licznik w Panelu Sygnavo."""
import io
import json
from types import SimpleNamespace

import pytest
import sqlalchemy as sa

GOOD = {"typ": "faktura", "numer": "FV/12/2026", "sprzedawca": "Hurtownia Kabel Sp. z o.o.",
        "nip_sprzedawcy": "PL 555-185-99-56", "nip_nabywcy": "", "data_wystawienia": "2026-12-02",
        "termin_platnosci": "2026-12-16", "netto": "100.00", "vat": "23.00", "brutto": "123.00", "waluta": "PLN",
        "konto": "", "zaplacono": False, "opis": "kable", "uwagi": []}


def _jpeg(w=1200, h=1600) -> bytes:
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(out, "JPEG")
    return out.getvalue()


def _fake(calls, data=None, stop="end_turn"):
    def call(cfg, block):
        calls.append({"cfg": cfg, "block": block})
        text = json.dumps(data if data is not None else GOOD)
        return SimpleNamespace(stop_reason=stop, model=cfg["model"], content=[SimpleNamespace(type="text", text=text)],
                               usage=SimpleNamespace(input_tokens=4600, output_tokens=700))
    return call


@pytest.fixture()
def key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.delenv("AI_OCR_LIMIT", raising=False)
    monkeypatch.delenv("AI_OCR_MODEL", raising=False)


def _read(client, raw=None, name="faktura.jpg", ctype="image/jpeg"):
    return client.post("/koszty/odczytaj", files={"file": (name, raw or _jpeg(), ctype)}).json()


def test_prepare_resizes_photo_and_passes_pdf():
    import base64

    from PIL import Image

    from app import koszty_ai

    b = koszty_ai.prepare(_jpeg(3000, 4000), "image/jpeg", "a.jpg")
    img = Image.open(io.BytesIO(base64.b64decode(b["source"]["data"])))
    assert b["type"] == "image" and max(img.size) == koszty_ai.MAX_EDGE and img.size == (1500, 2000)
    pdf = b"%PDF-1.4 test"
    assert koszty_ai.prepare(pdf, "application/pdf", "a.pdf")["type"] == "document"
    with pytest.raises(koszty_ai.FileError, match="HEIC"):
        koszty_ai.prepare(b"\x00\x00\x00 ftypheic", "image/heic", "IMG_1.HEIC")
    with pytest.raises(koszty_ai.FileError, match="JPG"):
        koszty_ai.prepare(b"to nie obrazek", "text/plain", "a.txt")
    with pytest.raises(koszty_ai.FileError, match="za małe"):
        koszty_ai.prepare(_jpeg(100, 100), "image/jpeg", "a.jpg")


def test_check_validates_reading():
    import datetime as dt

    from app import koszty_ai

    today = dt.date(2026, 12, 4)
    f, w = koszty_ai.check(GOOD, "5552144076", today)
    assert f["seller_nip"] == "5551859956" and f["gross"] == "123,00" and f["net"] == "100,00" and not w
    assert f["issue_date"] == "2026-12-02" and f["due_date"] == "2026-12-16" and f["currency"] == "PLN"
    bad = {**GOOD, "nip_sprzedawcy": "5551859957", "nip_nabywcy": "1234563218", "brutto": "130.00",
           "konto": "PL61109010140000071219812875", "data_wystawienia": "2020-01-01", "waluta": "zł",
           "uwagi": ["nieczytelna data"]}
    f, w = koszty_ai.check(bad, "5552144076", today)
    text = " ".join(w)
    assert "sumę kontrolną" in text and "inny NIP nabywcy (1234563218)" in text and "Netto + VAT" in text
    assert "Nietypowa data" in text and "AI: nieczytelna data" in text and f["currency"] == "PLN"
    assert koszty_ai.iban_ok("61109010140000071219812874") and not koszty_ai.iban_ok("61109010140000071219812875")
    f, w = koszty_ai.check({**GOOD, "typ": "paragon", "numer": "", "netto": "", "zaplacono": True}, "", today)
    assert f["invoice_number"] == "Paragon 02.12.2026" and f["net"] == "100,00" and "Zapłacono" in f["notes"]
    f, w = koszty_ai.check({**GOOD, "brutto": "", "netto": "", "vat": ""}, "", today)
    assert f["gross"] == "" and any("kwoty" in x for x in w)


def test_hidden_without_key_or_module(client, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert "data-ocr" not in client.get("/koszty/nowa").text
    assert "Dodaj ze zdjęcia" not in client.get("/koszty").text
    assert _read(client)["ok"] is False
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    page = client.get("/koszty/nowa").text
    assert "data-ocr" in page and 'accept="image/*,application/pdf"' in page and "koszty_ai.js" in page
    assert "Dodaj ze zdjęcia" in client.get("/koszty").text
    from app import features
    from app.db import SessionLocal
    from app.models import Organisation

    with SessionLocal() as db:
        for org in db.scalars(sa.select(Organisation)).all():
            features.set_enabled(db, org, "koszty_ai", False)
        db.commit()
    assert "data-ocr" not in client.get("/koszty/nowa").text
    assert client.post("/koszty/odczytaj", files={"file": ("a.jpg", _jpeg(), "image/jpeg")}).status_code == 404


def test_read_fills_fields_and_stores_no_content(client, key, monkeypatch):
    from app import koszty_ai
    from app.db import SessionLocal
    from app.models import AiCostRead, PurchaseInvoice

    calls = []
    monkeypatch.setattr(koszty_ai, "call_model", _fake(calls))
    j = _read(client)
    assert j["ok"] and j["fields"]["invoice_number"] == "FV/12/2026" and j["fields"]["seller_nip"] == "5551859956"
    assert j["duplicate"] is None and j["kind"] == "faktura"
    assert calls[0]["cfg"]["model"] == "claude-opus-5-5" and calls[0]["block"]["type"] == "image"
    with SessionLocal() as db:
        row = db.scalars(sa.select(AiCostRead)).one()
        assert row.ok and row.input_tokens == 4600 and row.output_tokens == 700 and row.kind == "faktura"
        assert str(row.cost_usd) == "0.032400"  # 4600 x 4 $ + 700 x 20 $ za 1 mln tokenow
        cols = {c.name for c in AiCostRead.__table__.columns}
        assert not cols & {"data", "text", "json", "image", "content"}  # tresci dokumentu nie zapisujemy
        assert db.scalar(sa.select(sa.func.count()).select_from(PurchaseInvoice)) == 0  # nic sie samo nie zapisalo


def test_not_a_document_and_refusal(client, key, monkeypatch):
    from app import koszty_ai

    monkeypatch.setattr(koszty_ai, "call_model", _fake([], data={**GOOD, "typ": "nie_dokument"}))
    j = _read(client)
    assert j["ok"] is False and "nie wygląda na fakturę" in j["error"]
    monkeypatch.setattr(koszty_ai, "call_model", _fake([], stop="refusal"))
    assert _read(client)["ok"] is False
    from app.db import SessionLocal
    from app.models import Organisation

    with SessionLocal() as db:
        org = db.scalars(sa.select(Organisation)).first()
        assert koszty_ai.used_this_month(db, org.id) == 0  # nieudane nie zjadaja limitu


def test_monthly_limit_per_firm_with_extra_reads(client, key, monkeypatch):
    from app import koszty_ai
    from app.db import SessionLocal
    from app.models import Organisation

    monkeypatch.setenv("AI_OCR_LIMIT", "2")
    calls = []
    monkeypatch.setattr(koszty_ai, "call_model", _fake(calls))
    assert _read(client)["ok"] and _read(client)["ok"]
    j = _read(client)
    assert j["ok"] is False and j["left"] == 0 and "pakiet" in j["error"] and len(calls) == 2  # po limicie bez API
    with SessionLocal() as db:
        oid = db.scalars(sa.select(Organisation)).first().id
    assert client.post(f"/operator/{oid}/odczyty", data={"extra": "1"}).status_code == 200
    assert _read(client)["ok"] and len(calls) == 3
    assert _read(client)["ok"] is False


def test_paid_addon_pack_enables_module(client, key, monkeypatch):
    """Wlasciciel 4.12.2026: odczyt to platny dodatek. Plany maja 0 odczytow; pakiet z Panelu Sygnavo wlacza modul."""
    from app import features, koszty_ai
    from app.db import SessionLocal
    from app.models import Organisation

    assert features.MODULES["koszty_ai"].plan == ""
    assert all(v == 0 for k, v in koszty_ai.OCR_LIMITS.items() if k != features.INTERNAL)
    with SessionLocal() as db:
        org = db.scalars(sa.select(Organisation)).first()
        oid = org.id
        org.plan = "firma"
        db.commit()
    assert "data-ocr" not in client.get("/koszty/nowa").text  # plan bez dodatku
    assert client.post(f"/operator/{oid}/odczyty", data={"extra": "50"}).status_code == 200
    with SessionLocal() as db:
        org = db.get(Organisation, oid)
        assert features.enabled(org, "koszty_ai") and koszty_ai.monthly_limit(org) == 50
    assert "data-ocr" in client.get("/koszty/nowa").text
    assert client.post(f"/operator/{oid}/odczyty", data={"extra": "0"}).status_code == 200
    with SessionLocal() as db:
        assert not features.enabled(db.get(Organisation, oid), "koszty_ai")


def test_duplicate_is_flagged(client, key, monkeypatch):
    from app import koszty_ai
    from app.db import SessionLocal
    from app.models import Company, PurchaseInvoice

    with SessionLocal() as db:
        c = db.scalars(sa.select(Company)).first()
        db.add(PurchaseInvoice(company_id=c.id, ksef_number="5551859956-20261202-ABC", invoice_number="FV/12/2026",
                               seller_nip="5551859956", seller_name="Hurtownia"))
        db.commit()
    monkeypatch.setattr(koszty_ai, "call_model", _fake([]))
    j = _read(client)
    assert j["ok"] and j["duplicate"]["label"] == "FV/12/2026" and j["duplicate"]["ksef"] is True


def test_photo_is_saved_with_the_cost(client):
    """Plik z pola zdjecia (name="files") zapisuje sie razem z kosztem przez zwykly formularz."""
    from app.db import SessionLocal
    from app.models import PurchaseFile, PurchaseInvoice

    r = client.post("/koszty/nowa", data={"invoice_number": "FV/12/2026", "seller_name": "Hurtownia", "seller_nip": "5551859956",
                                          "issue_date": "2026-12-02", "net": "100,00", "vat": "23,00", "gross": "123,00",
                                          "currency": "PLN"},
                    files=[("files", ("zdjecie.jpg", _jpeg(), "image/jpeg"))])
    assert r.status_code == 200
    with SessionLocal() as db:
        p = db.scalars(sa.select(PurchaseInvoice)).one()
        f = db.scalars(sa.select(PurchaseFile)).one()
        assert f.purchase_id == p.id and f.filename == "zdjecie.jpg" and p.status == "new" and str(p.gross) == "123.00"


def test_owner_alerts(client, key, monkeypatch):
    from app import koszty_ai
    from app.db import SessionLocal
    from app.models import SygnavoNotice

    monkeypatch.setattr(koszty_ai, "DAILY_ALERT", 2)
    monkeypatch.setenv("AI_OCR_ALERT_USD", "0.05")
    monkeypatch.setenv("AI_OCR_LIMIT", "10")
    monkeypatch.setattr(koszty_ai, "call_model", _fake([]))
    for _ in range(3):
        assert _read(client)["ok"]
    with SessionLocal() as db:
        subjects = [n.subject for n in db.scalars(sa.select(SygnavoNotice).where(SygnavoNotice.kind == "odczyty_ai"))]
    assert len([s for s in subjects if s.startswith("Dużo odczytów")]) == 1
    assert len([s for s in subjects if "przekroczył 0,05 USD" in s]) == 1  # 2 x 0,0324 USD: raz, przy przekroczeniu


def test_operator_panel_shows_usage(client, key, monkeypatch):
    from app import koszty_ai

    monkeypatch.setattr(koszty_ai, "call_model", _fake([]))
    _read(client)
    page = client.get("/operator").text
    assert 'data-testid="ocr-total"' in page and "0,03 USD" in page and "0.03 USD" not in page
    card = client.get("/operator/klient/1").text  # strona klienta: zuzycie tej firmy
    assert "Koszt ze zdjęcia: 1 z" in card and "0.03 USD" not in card


def test_anthropic_spend_limit_tells_client_and_owner_once(client, key, monkeypatch):
    import anthropic
    import httpx

    from app import koszty_ai
    from app.db import SessionLocal
    from app.models import AiCostRead, SygnavoNotice

    def over(cfg, block):
        req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
        raise anthropic.BadRequestError("You have reached your specified API usage limits. You will regain access on 2027-01-01",
                                        response=httpx.Response(400, request=req), body=None)

    monkeypatch.setattr(koszty_ai, "call_model", over)
    for _ in range(2):
        j = _read(client)
        assert j["ok"] is False and "Dodaj koszt ręcznie" in j["error"]
    with SessionLocal() as db:
        n = db.scalars(sa.select(SygnavoNotice).where(SygnavoNotice.kind == "odczyty_ai")).all()
        assert len(n) == 1 and "limit wydatków" in n[0].subject
        assert db.scalar(sa.select(sa.func.count()).select_from(AiCostRead)) == 0
