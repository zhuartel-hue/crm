"""Pliki w magazynie (Object Storage) i licznik zajetosci miejsca (app/storage.py, app/storage_usage.py)."""
import datetime as dt
import re

import pytest

from app import storage


@pytest.fixture()
def s3(monkeypatch):
    monkeypatch.setenv("PLIKI_KLUCZ", "testowy-klucz-plikow")
    monkeypatch.setenv("PLIKI_PRZEDROSTEK", "prod")
    mem = storage.MemoryBackend()
    storage.set_backend(mem)
    yield mem
    storage.set_backend(None)


def _contractor():
    from app.db import SessionLocal
    from app.models import Contractor
    with SessionLocal() as db:
        c = Contractor(company_id=1, name="Plikowa", is_company=True, country="PL")
        db.add(c)
        db.commit()
        return c.id


def test_contractor_file_goes_to_storage_encrypted(client, s3):
    from app.db import SessionLocal
    from app.models import ContractorFile
    cid = _contractor()
    body = b"%PDF-1.4 tajny skan " * 50
    r = client.post(f"/kontrahenci/{cid}/pliki", data={"title": "Skan"},
                    files={"files": ("pismo.pdf", body, "application/octet-stream")})
    assert "Dodano plików: 1" in r.text
    with SessionLocal() as db:
        f = db.query(ContractorFile).one()
        assert f.blob is None and f.storage_key.startswith("prod/kontrahenci/") and f.size == len(body)
        key, fid = f.storage_key, f.id
    raw = s3.objects[key][0]
    assert raw.startswith(storage.MAGIC) and b"tajny skan" not in raw  # zaszyfrowany
    got = client.get(f"/kontrahenci/{cid}/pliki/{fid}")
    assert got.status_code == 200 and got.content == body
    client.post("/firma/2")
    assert client.get(f"/kontrahenci/{cid}/pliki/{fid}").status_code == 404
    client.post("/firma/1")
    client.post(f"/kontrahenci/{cid}/pliki/{fid}/usun")
    with SessionLocal() as db:
        assert db.query(ContractorFile).count() == 0
    # obiekt zostaje do sprzatania (po dobie)
    assert key in s3.objects
    with SessionLocal() as db:
        assert storage.sweep_orphans(db) == 0
        assert storage.sweep_orphans(db, now=dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) + dt.timedelta(days=2)) == 1
    assert key not in s3.objects


def test_without_storage_files_stay_in_database(client):
    from app.db import SessionLocal
    from app.models import ContractorFile
    cid = _contractor()
    client.post(f"/kontrahenci/{cid}/pliki", data={"title": "Skan"},
                files={"files": ("a.pdf", b"%PDF-1.4 x", "application/octet-stream")})
    with SessionLocal() as db:
        f = db.query(ContractorFile).one()
        assert f.storage_key == "" and f.blob == b"%PDF-1.4 x" and f.stored


def test_product_photo_in_storage(client, s3):
    import io

    from PIL import Image

    from app.db import SessionLocal
    from app.models import Product, ProductPhoto
    from app.products import add_photos
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 10, 10)).save(buf, "PNG")
    with SessionLocal() as db:
        p = Product(company_id=1, name="Kamera")
        db.add(p)
        db.flush()
        assert add_photos(p, [("a.png", buf.getvalue())]) == []
        db.commit()
        ph = db.query(ProductPhoto).one()
        assert ph.storage_key.startswith("prod/zdjecia/") and ph.blob is None and ph.size > 0 and ph.thumb
        pid, phid = p.id, ph.id
    assert f"/zdjecia/{phid}" in client.get(f"/produkty/{pid}").text
    got = client.get(f"/zdjecia/{phid}")
    assert got.status_code == 200 and got.content[:3] == b"\xff\xd8\xff"
    assert client.get(f"/zdjecia/{phid}?mini=1").status_code == 200
    with SessionLocal() as db:
        assert db.get(ProductPhoto, phid).data[:3] == b"\xff\xd8\xff"


def test_mail_attachment_in_storage(client, s3):
    from email.message import EmailMessage

    from app.db import SessionLocal
    from app.mail import service as mail
    from app.models import MailAccount, MailAttachment
    msg = EmailMessage()
    msg["From"] = "klient@firma.pl"
    msg["To"] = "info@margot.pl"
    msg["Subject"] = "Skan"
    msg["Message-ID"] = "<a1@firma.pl>"
    msg.set_content("W zalaczniku skan.")
    msg.add_attachment(b"%PDF-1.4 zalacznik", maintype="application", subtype="pdf", filename="skan.pdf")
    with SessionLocal() as db:
        acc = MailAccount(company_id=1, email="info@margot.pl")
        db.add(acc)
        db.flush()
        m = mail.store(db, acc, msg.as_bytes(), "INBOX", 1, "in")
        assert m is not None
        db.commit()
        a = db.query(MailAttachment).one()
        assert a.storage_key.startswith("prod/poczta/") and a.blob is None and a.stored
        aid = a.id
    got = client.get(f"/poczta/zalacznik/{aid}")
    assert got.status_code == 200 and got.content == b"%PDF-1.4 zalacznik"


def test_migrate_verify_and_back(client):
    from app.db import SessionLocal
    from app.models import ContractorFile
    cid = _contractor()
    for i in range(3):
        client.post(f"/kontrahenci/{cid}/pliki", data={"title": f"S{i}"},
                    files={"files": (f"{i}.pdf", b"%PDF-1.4 " + bytes([65 + i]) * 100, "application/octet-stream")})
    import os
    os.environ["PLIKI_KLUCZ"] = "klucz-migracji"
    mem = storage.MemoryBackend()
    storage.set_backend(mem)
    try:
        with SessionLocal() as db:
            assert storage.migrate_to_storage(db, batch=2)["contractor_files"] == 3
            assert all(f.blob is None and f.storage_key for f in db.query(ContractorFile))
            assert storage.verify(db) == {"ok": 3, "bledy": 0}
            assert [f.data[-1:] for f in db.query(ContractorFile).order_by(ContractorFile.id)] == [b"A", b"B", b"C"]
            # uszkodzony obiekt jest wykryty
            k = db.query(ContractorFile).first().storage_key
            mem.objects[k] = (b"SGF1" + b"x" * 40, mem.objects[k][1])
            assert storage.verify(db)["bledy"] == 1
            mem.objects.pop(k)
            db.query(ContractorFile).filter_by(storage_key=k).delete()
            db.commit()
            assert storage.migrate_to_db(db)["contractor_files"] == 2
            assert all(f.blob and not f.storage_key for f in db.query(ContractorFile))
    finally:
        storage.set_backend(None)
        os.environ.pop("PLIKI_KLUCZ", None)


def test_sweep_only_own_prefix(client, s3):
    from app.db import SessionLocal
    old = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) - dt.timedelta(days=3)
    s3.objects["test/poczta/2026/11/x"] = (b"1", old)
    s3.objects["prod/poczta/2026/11/y"] = (b"1", old)
    with SessionLocal() as db:
        assert storage.sweep_orphans(db) == 1
    assert "test/poczta/2026/11/x" in s3.objects and "prod/poczta/2026/11/y" not in s3.objects


def test_wrong_key_cannot_read(monkeypatch):
    monkeypatch.setenv("PLIKI_KLUCZ", "pierwszy")
    blob = storage.encrypt(b"dane")
    assert storage.decrypt(blob) == b"dane"
    monkeypatch.setenv("PLIKI_KLUCZ", "drugi")
    with pytest.raises(storage.StorageError):
        storage.decrypt(blob)


def test_unavailable_storage_gives_503(client, s3):
    from app.db import SessionLocal
    from app.models import ContractorFile
    cid = _contractor()
    client.post(f"/kontrahenci/{cid}/pliki", data={"title": "S"},
                files={"files": ("a.pdf", b"%PDF-1.4 z", "application/octet-stream")})
    with SessionLocal() as db:
        f = db.query(ContractorFile).one()
        s3.objects.clear()
        fid = f.id
    r = client.get(f"/kontrahenci/{cid}/pliki/{fid}")
    assert r.status_code == 503 and "niedostępny" in r.text


def test_s3_backend_with_moto(monkeypatch):
    moto = pytest.importorskip("moto")
    import boto3
    with moto.mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="sygnavo-pliki")
        for k, v in {"PLIKI_S3_BUCKET": "sygnavo-pliki", "PLIKI_S3_ENDPOINT": "https://s3.amazonaws.com",
                     "PLIKI_S3_REGION": "us-east-1", "PLIKI_S3_KLUCZ_DOSTEPU": "a", "PLIKI_S3_SEKRET": "b",
                     "PLIKI_KLUCZ": "k", "PLIKI_PRZEDROSTEK": "test"}.items():
            monkeypatch.setenv(k, v)
        storage.set_backend(None)
        assert storage.enabled() and storage.active()
        key = storage.put("umowy", b"plik umowy")
        assert key.startswith("test/umowy/") and storage.get(key) == b"plik umowy"
        assert [k for k, _, _ in storage._backend().list("test/")] == [key]
        storage.delete(key)
        assert list(storage._backend().list("test/")) == []
        storage._backend.cache_clear()


def test_usage_counter_and_plan_page(client, s3):
    from app import storage_usage
    from app.db import SessionLocal
    cid = _contractor()
    client.post(f"/kontrahenci/{cid}/pliki", data={"title": "S"},
                files={"files": ("a.pdf", b"%PDF-1.4 " + b"x" * 3000, "application/octet-stream")})
    with SessionLocal() as db:
        u = storage_usage.by_company(db, [1, 2])
        assert u[1]["contractor_files"] == 3009 and sum(u[2].values()) == 0
    page = client.get("/ustawienia/plan").text
    assert "Miejsce na dane" in page and "Pliki kontrahentów" in page and "2,9 kB" in page
    assert storage_usage.human(3 * 1024 ** 3) == "3,0 GB" and storage_usage.human(500) == "500 B"
