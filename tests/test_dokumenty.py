"""Modul Dokumenty: foldery, pliki, kosz, powiazania, izolacja firm, limit miejsca, dodatek 19 zl (app/dokumenty.py)."""
import datetime as dt
import re
from decimal import Decimal

import sqlalchemy as sa

from tests.test_plan_change import seller  # noqa: F401
from tests.test_quota import _company, _contractor, _start_after_trial, small_gb  # noqa: F401
from tests.test_signup import _new_org_id, _register, anon  # noqa: F401

PDF = b"%PDF-1.4 skan umowy " * 20


def _folder_id(name):
    from app.db import SessionLocal
    from app.models import DocFolder

    with SessionLocal() as db:
        return db.scalar(sa.select(DocFolder.id).where(DocFolder.name == name))


def _upload(c, folder="", **extra):
    files = extra.pop("files", [("files", ("umowa.pdf", PDF, "application/pdf"))])
    return c.post("/dokumenty/pliki", data={"folder": folder, **extra}, files=files, follow_redirects=True)


def test_folders_upload_preview_and_search(client):
    from app.db import SessionLocal
    from app.models import Document

    assert "Nie ma jeszcze dokumentów" in client.get("/dokumenty").text
    r = client.post("/dokumenty/foldery", data={"name": "Kadry"}, follow_redirects=True)
    kadry = _folder_id("Kadry")
    assert r.url.path == "/dokumenty" and f"f={kadry}" in str(r.url)
    assert "już tu jest" in client.post("/dokumenty/foldery", data={"name": "kadry"}, follow_redirects=True).text
    client.post("/dokumenty/foldery", data={"name": "Umowy o pracę", "parent": kadry})
    sub = _folder_id("Umowy o pracę")
    k = _contractor(1)
    r = _upload(client, sub, contractor_id=k, title="Umowa Jan Kowalski",
                files=[("files", ("a.pdf", PDF, "application/pdf")),
                       ("files", ("zdjecie.png", b"\x89PNG\r\n\x1a\n" + b"0" * 50, "image/png")),
                       ("files", ("pusty.txt", b"", "text/plain"))])
    assert "Dodano plików: 2" in r.text and "Pominięte (puste albo ponad 25 MB): pusty.txt" in r.text
    page = client.get(f"/dokumenty?f={sub}").text
    assert "Umowa Jan Kowalski" in page and "Kadry" in page and "← Wróć" in page
    with SessionLocal() as db:
        d = db.scalar(sa.select(Document).where(Document.filename == "a.pdf"))
        did, png = d.id, db.scalar(sa.select(Document.id).where(Document.filename == "zdjecie.png"))
        assert d.contractor_id == k and d.content_type == "application/pdf"
    card = client.get(f"/dokumenty/{did}").text
    assert "<iframe" in card and "← Wróć" in card and "Umowy o pracę" in card
    assert "<img" in client.get(f"/dokumenty/{png}").text
    f = client.get(f"/dokumenty/{did}/plik")
    assert f.status_code == 200 and f.content == PDF and f.headers["content-type"] == "application/pdf"
    assert f.headers["x-frame-options"] == "SAMEORIGIN"
    assert "attachment" in client.get(f"/dokumenty/{did}/plik?pobierz=1").headers["content-disposition"]
    # wyszukiwanie bez ogonkow i po kontrahencie
    assert "Umowa Jan Kowalski" in client.get("/dokumenty?q=KOWALSKI").text
    assert "Umowa Jan Kowalski" in client.get("/dokumenty?q=klient").text
    assert "Kadry / Umowy o pracę" in client.get("/dokumenty?q=umowa").text
    # karta kontrahenta pokazuje plik
    kpage = client.get(f"/kontrahenci/{k}").text
    assert f"/dokumenty/{did}" in kpage and "dokumenty" in kpage
    # zapis opisu, folderu i historii
    client.post(f"/dokumenty/{did}", data={"title": "Umowa JK", "folder": kadry, "contractor_id": "", "note": "do 2027"})
    with SessionLocal() as db:
        d = db.get(Document, did)
        assert d.title == "Umowa JK" and d.folder_id == kadry and d.contractor_id is None and d.note == "do 2027"
    assert "zmieniono nazwa, folder, kontrahent, opis" in client.get(f"/dokumenty/{did}").text


def test_html_upload_is_not_rendered_inline(client):
    from app.db import SessionLocal
    from app.models import Document

    _upload(client, files=[("files", ("x.html", b"<script>alert(1)</script>", "text/html")),
                           ("files", ("fake.pdf", b"<html>nie pdf</html>", "application/pdf"))])
    with SessionLocal() as db:
        ids = {d.filename: (d.id, d.content_type) for d in db.query(Document)}
    assert ids["fake.pdf"][1] == "application/octet-stream"  # bez sygnatury PDF nie ma podgladu
    for did, _ in ids.values():
        r = client.get(f"/dokumenty/{did}/plik")
        assert r.headers["content-type"] == "application/octet-stream" and "attachment" in r.headers["content-disposition"]


def test_trash_restore_purge_and_bulk_move(client):
    from app import dokumenty
    from app.db import SessionLocal
    from app.models import AuditLog, Document

    client.post("/dokumenty/foldery", data={"name": "Archiwum"})
    arch = _folder_id("Archiwum")
    _upload(client, files=[("files", ("1.pdf", PDF, "application/pdf")), ("files", ("2.pdf", PDF, "application/pdf"))])
    with SessionLocal() as db:
        a, b = [d.id for d in db.query(Document).order_by(Document.id)]
    r = client.post("/dokumenty/zaznaczone", data={"ids": [a, b], "action": "przenies", "target": arch},
                    follow_redirects=True)
    assert "Przeniesiono plików: 2" in r.text
    assert "Folder nie jest pusty" in client.post(f"/dokumenty/foldery/{arch}/usun", follow_redirects=True).text
    r = client.post(f"/dokumenty/{a}/usun", follow_redirects=True)
    assert "jest w koszu" in r.text and "1.pdf" not in client.get(f"/dokumenty?f={arch}").text
    kosz = client.get("/dokumenty?kosz=1").text
    assert "1.pdf" in kosz and "Przywróć" in kosz and "Usuń na stałe" in kosz
    client.post(f"/dokumenty/{a}/przywroc")
    assert "1.pdf" in client.get(f"/dokumenty?f={arch}").text
    client.post("/dokumenty/zaznaczone", data={"ids": [a, b], "action": "usun"})
    assert "Folder „Archiwum”" not in client.post(f"/dokumenty/foldery/{arch}/usun", follow_redirects=True).text
    with SessionLocal() as db:
        assert _folder_id("Archiwum") is None
        assert all(d.folder_id is None and d.deleted_at for d in db.query(Document))
        # po 30 dniach kosz sam sie opróżnia
        assert dokumenty.purge_trash(db, at=dokumenty.now() + dt.timedelta(days=29)) == 0
        assert dokumenty.purge_trash(db, at=dokumenty.now() + dt.timedelta(days=31)) == 2
        assert db.query(Document).count() == 0
        assert db.scalar(sa.select(sa.func.count()).select_from(AuditLog).where(AuditLog.action == "document.purge")) == 2
    _upload(client)
    with SessionLocal() as db:
        c = db.query(Document).one().id
    client.post(f"/dokumenty/{c}/usun")
    client.post("/dokumenty/kosz/oproznij")
    with SessionLocal() as db:
        assert db.query(Document).count() == 0


def test_other_company_cannot_see_documents(client):
    """Margot (firma 1) i druga firma tej samej organizacji: dokumenty tylko biezacej firmy."""
    _upload(client, title="Tajny skan Margot")
    from app.db import SessionLocal
    from app.models import Document

    with SessionLocal() as db:
        did = db.query(Document).one().id
    client.post("/firma/2")
    assert "Tajny skan Margot" not in client.get("/dokumenty").text
    assert "Tajny skan Margot" not in client.get("/dokumenty?q=tajny").text
    for url in (f"/dokumenty/{did}", f"/dokumenty/{did}/plik"):
        assert client.get(url).status_code == 404
    assert client.post(f"/dokumenty/{did}/usun").status_code == 404
    r = client.post("/dokumenty/zaznaczone", data={"ids": [did], "action": "usun"}, follow_redirects=True)
    assert "Zaznacz pliki" in r.text
    with SessionLocal() as db:
        assert db.get(Document, did).deleted_at is None


def test_roles(client):
    from app import password as pw
    from app.db import SessionLocal
    from app.models import Document, User

    _upload(client)
    with SessionLocal() as db:
        did = db.query(Document).one().id
        org = db.scalar(sa.select(User.organisation_id).where(User.login == "admin"))
        for login, role in (("mag-dok", "magazyn"), ("hand-dok", "handlowiec")):
            db.add(User(organisation_id=org, login=login, name=login, email="", role=role, active=True,
                        password_hash=pw.hash_password("haslo-dokumenty-1")))
        db.commit()
    client.post("/logout")
    client.post("/login", data={"login": "mag-dok", "password": "haslo-dokumenty-1"})
    assert client.get("/dokumenty").status_code == 403
    client.post("/logout")
    client.post("/login", data={"login": "hand-dok", "password": "haslo-dokumenty-1"})
    assert client.get("/dokumenty").status_code == 200
    client.post(f"/dokumenty/{did}/usun")
    assert client.post(f"/dokumenty/{did}/usun-na-zawsze").status_code == 403  # na stale tylko wlasciciel
    assert "Usuń na stałe" not in client.get("/dokumenty?kosz=1").text


def test_quota_blocks_upload(anon, client, monkeypatch, small_gb):  # noqa: F811
    _register(anon, monkeypatch, plan="firma", okres="miesiac")
    r = _upload(anon, files=[("files", ("a.pdf", b"%PDF" + b"x" * 700, "application/pdf"))])
    assert "Dodano plików: 1" in r.text
    r = _upload(anon, files=[("files", ("b.pdf", b"%PDF" + b"y" * 9500, "application/pdf"))])
    assert "Brak miejsca na dane, pominięte: b.pdf" in r.text
    plan = anon.get("/ustawienia/plan").text
    assert "Dokumenty" in plan


def test_plan_firma_has_module_lower_plans_buy_addon(anon, client, seller, monkeypatch):  # noqa: F811
    from app import features
    from app.db import SessionLocal
    from app.models import Invoice, Organisation, RecurringInvoice

    _register(anon, monkeypatch, plan="faktury", okres="miesiac")
    oid = _new_org_id()
    assert anon.get("/dokumenty").status_code == 403  # Faktury: bez modulu
    page = anon.get("/ustawienia/plan").text
    assert "Moduły dodatkowe" in page and "Włącz Dokumenty" in page and "19 zł / firma / mies." in page
    r = anon.post("/ustawienia/plan/dokumenty", follow_redirects=True)
    assert "moduł Dokumenty działa od razu" in r.text
    assert anon.get("/dokumenty").status_code == 200
    with SessionLocal() as db:
        o = db.get(Organisation, oid)
        assert features.enabled(o, "dokumenty") and features.source(o, "dokumenty") == "recznie"
        inv = db.scalar(sa.select(Invoice).where(Invoice.source_ref == f"sygnavo-org:{oid}"))
        assert inv.status == "issued" and inv.total_net == Decimal("19.00") and "moduł Dokumenty" in inv.items[0].name
        r = db.scalar(sa.select(RecurringInvoice).where(RecurringInvoice.source_ref == f"sygnavo-org:{oid}"))
        assert "moduł Dokumenty" in r.items_json
    assert "Włącz Dokumenty" not in anon.get("/ustawienia/plan").text
    assert "już działa" in anon.post("/ustawienia/plan/dokumenty", follow_redirects=True).text
    # przejscie na Firme: modul w planie, pozycja dodatku znika z umowy
    anon.post("/ustawienia/plan", data={"plan": "firma"})
    with SessionLocal() as db:
        r = db.scalar(sa.select(RecurringInvoice).where(RecurringInvoice.source_ref == f"sygnavo-org:{oid}"))
        assert "moduł Dokumenty" not in r.items_json
        o = db.get(Organisation, oid)
        assert features.plan_has(o.plan, "dokumenty", db)


def test_firma_trial_has_module_and_start_after_trial_read_only(anon, client, monkeypatch):  # noqa: F811
    _register(anon, monkeypatch, plan="firma", okres="miesiac")
    oid = _new_org_id()
    assert anon.get("/dokumenty").status_code == 200
    assert "Włącz Dokumenty" not in anon.get("/ustawienia/plan").text
    _upload(anon)
    _start_after_trial(oid)
    page = anon.get("/dokumenty")
    assert page.status_code == 200 and "tylko do odczytu" in page.text and "umowa.pdf" in page.text
    assert anon.post("/dokumenty/foldery", data={"name": "X"}).status_code == 403
    assert "Włącz Dokumenty" in anon.get("/ustawienia/plan").text


def test_api_lists_documents(client):
    from app import auth
    from app.db import SessionLocal
    from app.models import Document, User

    _upload(client, title="Polisa OC")
    with SessionLocal() as db:
        admin = db.scalar(sa.select(User).where(User.login == "admin"))
        key = auth.create_api_key(db, "dok", ["read"], admin.organisation_id)
        did = db.query(Document).one().id
    h = {"Authorization": f"Bearer {key}"}
    r = client.get("/api/v1/documents?company=1&q=polisa", headers=h)
    assert r.status_code == 200 and r.json()["documents"][0]["title"] == "Polisa OC"
    f = client.get(f"/api/v1/documents/{did}/file", headers=h)
    assert f.status_code == 200 and f.content == PDF


def test_usage_counts_documents(client):
    from app import storage_usage
    from app.db import SessionLocal

    _upload(client)
    with SessionLocal() as db:
        assert storage_usage.by_company(db, [1])[1]["documents"] == len(PDF)
    assert re.search(r"<td>Dokumenty</td><td class=\"n\">", client.get("/ustawienia/plan").text)


def test_new_module_reaches_plans_saved_before_it(client):
    """Plany zapisane w Panelu Sygnavo przed dodaniem modulu Dokumenty dostaja go same od planu Firma;
    po ponownym zapisie bez modulu (wylaczony recznie) juz nie wraca."""
    import json

    from app import features
    from app.db import SessionLocal
    from app.models import AppSetting

    with SessionLocal() as db:
        old = [{k: v for k, v in p.items()} for p in features.default_plans()]
        for p in old:
            p["modules"] = [m for m in p["modules"] if m not in ("dokumenty", "poprawki_ai", "sms")]
        db.merge(AppSetting(key=features.PLANS_KEY, value=json.dumps(old, ensure_ascii=False)))
        db.commit()
    with SessionLocal() as db:
        has = {p["key"]: "dokumenty" in p["modules"] for p in features.load_plans(db)}
        assert has == {"start": False, "faktury": False, "firma": True, "handel": True, "biznes": True}
        # starsze moduly usuniete z zapisanego wiersza (poprawki_ai, sms) NIE wracaja same
        assert not any(m in p["modules"] for p in features.load_plans(db) for m in ("poprawki_ai", "sms"))
        plans = features.load_plans(db)
        for p in plans:
            if p["key"] == "handel":
                p["modules"] = [m for m in p["modules"] if m != "dokumenty"]
        features.save_plans(db, plans)
        db.commit()
    with SessionLocal() as db:
        has = {p["key"]: "dokumenty" in p["modules"] for p in features.load_plans(db)}
        assert has["handel"] is False and has["firma"] is True
