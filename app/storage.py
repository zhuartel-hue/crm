"""Pliki klientow (zalaczniki maili, pliki umow, kontrahentow, kosztow, zdjecia produktow) poza baza danych.

Decyzja wlasciciela 30.11.2026: tresc maili zostaje w bazie (jest mala), a pliki ida do Hetzner Object
Storage (S3). Dzieki temu kopia bazy co godzine zostaje mala i szybka, a miejsce na pliki rosnie bez
powiekszania dysku serwera.

- Bez ustawien PLIKI_S3_* wszystko dziala jak dotad: plik jest w kolumnie `data` w bazie.
- Z ustawieniami nowy plik idzie do bucketa, a w bazie zostaje tylko klucz (`storage_key`) i rozmiar.
- Pliki w buckecie sa szyfrowane (AES-256-GCM) kluczem PLIKI_KLUCZ. Klucz nie jest w bazie ani w kopii
  bazy; jego kopia musi lezec poza serwerem (jak haslo restic). Bez niego plikow nie da sie odczytac.
- Kasowanie: wiersz w bazie znika (takze kaskadowo), a obiekt usuwa sprzatanie `sweep_orphans`
  (obiekty bez wiersza, starsze niz doba). Dzieki temu wycofana transakcja nie zostawia smieci na zawsze.
- Kazde srodowisko ma swoj przedrostek (PLIKI_PRZEDROSTEK: "prod", "test"). Zapis i sprzatanie dzialaja
  tylko w swoim przedrostku; odczyt dziala dla kazdego klucza (panel testowy czyta pliki z kopii produkcji).
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import logging
import os
import uuid
from functools import lru_cache

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from . import clock

log = logging.getLogger(__name__)

MAGIC = b"SGF1"
ORPHAN_MIN_AGE = dt.timedelta(days=1)


class StorageError(RuntimeError):
    pass


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def enabled() -> bool:
    return bool(_env("PLIKI_S3_BUCKET") and _env("PLIKI_S3_ENDPOINT") and _env("PLIKI_S3_KLUCZ_DOSTEPU")
                and _env("PLIKI_S3_SEKRET") and _env("PLIKI_KLUCZ"))


def prefix() -> str:
    return (_env("PLIKI_PRZEDROSTEK") or "prod").strip("/")


def _aes() -> AESGCM:
    raw = _env("PLIKI_KLUCZ")
    if not raw:
        raise StorageError("Brak PLIKI_KLUCZ: nie mozna zaszyfrowac ani odczytac plikow.")
    # Dowolny dlugi napis -> 32 bajty (AES-256). Ten sam napis zawsze daje ten sam klucz.
    return AESGCM(hashlib.sha256(b"sygnavo-pliki|" + raw.encode()).digest())


def encrypt(data: bytes) -> bytes:
    nonce = os.urandom(12)
    return MAGIC + nonce + _aes().encrypt(nonce, data, MAGIC)


def decrypt(blob: bytes) -> bytes:
    if not blob.startswith(MAGIC):
        raise StorageError("Nieznany format pliku w magazynie.")
    nonce, ct = blob[4:16], blob[16:]
    try:
        return _aes().decrypt(nonce, ct, MAGIC)
    except Exception as e:  # noqa: BLE001 - zly klucz albo uszkodzony plik
        raise StorageError("Nie mozna odszyfrowac pliku (inny PLIKI_KLUCZ albo uszkodzony plik).") from e


# --- Backend ---------------------------------------------------------------------------------------------

class S3Backend:
    def __init__(self):
        import boto3
        from botocore.config import Config

        self.bucket = _env("PLIKI_S3_BUCKET")
        self.client = boto3.client(
            "s3", endpoint_url=_env("PLIKI_S3_ENDPOINT"), region_name=_env("PLIKI_S3_REGION") or "nbg1",
            aws_access_key_id=_env("PLIKI_S3_KLUCZ_DOSTEPU"), aws_secret_access_key=_env("PLIKI_S3_SEKRET"),
            # Hetzner (jak wiekszosc dostawcow S3 poza AWS) nie obsluguje nowych domyslnych sum kontrolnych boto3.
            config=Config(retries={"max_attempts": 5, "mode": "standard"}, connect_timeout=10, read_timeout=60,
                          request_checksum_calculation="when_required",
                          response_checksum_validation="when_required"))

    def put(self, key: str, data: bytes) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType="application/octet-stream")

    def get(self, key: str) -> bytes:
        return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def list(self, pfx: str):
        """(klucz, rozmiar, data ostatniej zmiany UTC) dla wszystkich obiektow z przedrostkiem."""
        token = None
        while True:
            kw = {"Bucket": self.bucket, "Prefix": pfx, "MaxKeys": 1000}
            if token:
                kw["ContinuationToken"] = token
            r = self.client.list_objects_v2(**kw)
            for o in r.get("Contents", []):
                yield o["Key"], int(o["Size"]), o["LastModified"].astimezone(dt.timezone.utc).replace(tzinfo=None)
            if not r.get("IsTruncated"):
                return
            token = r.get("NextContinuationToken")


class MemoryBackend:
    """Magazyn w pamieci do testow."""

    def __init__(self):
        self.objects: dict[str, tuple[bytes, dt.datetime]] = {}

    def put(self, key, data):
        self.objects[key] = (data, dt.datetime.now(dt.timezone.utc).replace(tzinfo=None))

    def get(self, key):
        if key not in self.objects:
            raise StorageError(f"Brak pliku {key}")
        return self.objects[key][0]

    def delete(self, key):
        self.objects.pop(key, None)

    def list(self, pfx):
        for k, (d, t) in list(self.objects.items()):
            if k.startswith(pfx):
                yield k, len(d), t


_override = None


def set_backend(backend) -> None:
    """Tylko testy: podmienia magazyn (None = wylacza podmiane)."""
    global _override
    _override = backend
    _backend.cache_clear()


@lru_cache(maxsize=1)
def _backend():
    if _override is not None:
        return _override
    return S3Backend()


def active() -> bool:
    return _override is not None or enabled()


def new_key(kind: str) -> str:
    return f"{prefix()}/{kind}/{clock.today_local():%Y/%m}/{uuid.uuid4().hex}"


def put(kind: str, data: bytes) -> str:
    key = new_key(kind)
    _backend().put(key, encrypt(data))
    return key


def get(key: str) -> bytes:
    try:
        raw = _backend().get(key)
    except Exception as e:  # noqa: BLE001 - blad sieci / brak obiektu
        log.warning("Nie mozna pobrac pliku %s: %s", key, e)
        raise StorageError("Plik jest chwilowo niedostępny. Spróbuj ponownie za chwilę.") from e
    return decrypt(raw)


def delete(key: str) -> None:
    _backend().delete(key)


# --- Mixin dla modeli z plikiem -------------------------------------------------------------------------

class StoredFile:
    """Wspolna obsluga `data` dla modeli z plikiem.

    Model ma kolumny `blob` (kolumna `data` w bazie, plik gdy trzymany w bazie) i `storage_key`.
    `obj.data` zwraca tresc pliku (z bazy albo z magazynu), `obj.data = b"..."` zapisuje w magazynie,
    gdy jest wlaczony, inaczej w bazie. `obj.stored` mowi, czy plik w ogole jest (bez pobierania go).
    """

    STORAGE_KIND = "plik"

    @property
    def stored(self) -> bool:
        return bool(self.storage_key) or self.blob is not None

    @property
    def data(self) -> bytes | None:
        if self.storage_key:
            cache = self.__dict__.get("_file_cache")
            if cache is None or cache[0] != self.storage_key:
                cache = (self.storage_key, get(self.storage_key))
                self.__dict__["_file_cache"] = cache
            return cache[1]
        return self.blob

    @data.setter
    def data(self, value: bytes | None) -> None:
        if value is not None and active():
            key = put(self.STORAGE_KIND, value)
            self.storage_key = key
            self.blob = None
            self.__dict__["_file_cache"] = (key, value)
        else:
            self.storage_key = ""
            self.blob = value
            self.__dict__.pop("_file_cache", None)


# --- Przeniesienie istniejacych plikow i sprzatanie --------------------------------------------------

def file_models():
    from .models import (AbsenceFile, CleaningPhoto, ContractFile, ContractorFile, Document, EmployeeDocument,
                         MailAttachment, ProductPhoto, PurchaseFile)
    return [MailAttachment, ContractFile, ContractorFile, PurchaseFile, ProductPhoto, AbsenceFile, Document,
            CleaningPhoto, EmployeeDocument]


def migrate_to_storage(db, batch: int = 50, limit: int | None = None) -> dict[str, int]:
    """Przenosi pliki z bazy do magazynu partiami (kazda partia osobno zatwierdzona, mozna przerwac i wznowic).

    Po zapisie kazdy plik jest od razu czytany z magazynu i porownywany z oryginalem; dopiero wtedy kolumna
    w bazie jest czyszczona. Zwraca liczbe przeniesionych plikow dla kazdej tabeli."""
    from sqlalchemy import select

    if not active():
        raise StorageError("Magazyn plikow nie jest skonfigurowany (PLIKI_S3_*, PLIKI_KLUCZ).")
    moved: dict[str, int] = {}
    for model in file_models():
        n = 0
        while limit is None or n < limit:
            ids = db.scalars(select(model.id).where(model.blob.is_not(None), model.storage_key == "")
                             .order_by(model.id).limit(batch)).all()
            if not ids:
                break
            for obj in db.scalars(select(model).where(model.id.in_(ids))).all():
                raw = obj.blob
                key = put(obj.STORAGE_KIND, raw)
                if get(key) != raw:
                    raise StorageError(f"Kontrola po zapisie nie zgadza sie: {model.__tablename__} id={obj.id}")
                obj.storage_key = key
                obj.blob = None
                n += 1
            db.commit()
        moved[model.__tablename__] = n
    return moved


def migrate_to_db(db, batch: int = 50) -> dict[str, int]:
    """Odwrotnie: pliki z magazynu z powrotem do bazy (wycofanie zmiany). Obiekty w magazynie zostaja;
    usunie je dopiero sprzatanie, gdy nikt na nie nie wskazuje."""
    from sqlalchemy import select

    moved: dict[str, int] = {}
    for model in file_models():
        n = 0
        while True:
            objs = db.scalars(select(model).where(model.storage_key != "").order_by(model.id).limit(batch)).all()
            if not objs:
                break
            for obj in objs:
                obj.blob = get(obj.storage_key)
                obj.storage_key = ""
                n += 1
            db.commit()
        moved[model.__tablename__] = n
    return moved


def verify(db) -> dict[str, int]:
    """Sprawdza, czy kazdy plik z bazy jest w magazynie i da sie go odszyfrowac. Zwraca liczby ok/brak."""
    from sqlalchemy import select

    res = {"ok": 0, "bledy": 0}
    for model in file_models():
        for oid, key in db.execute(select(model.id, model.storage_key).where(model.storage_key != "")).all():
            try:
                get(key)
                res["ok"] += 1
            except StorageError:
                log.error("Magazyn plikow: brak lub uszkodzony %s id=%s (%s)", model.__tablename__, oid, key)
                res["bledy"] += 1
    return res


def sweep_orphans(db, now: dt.datetime | None = None) -> int:
    """Usuwa z magazynu obiekty z naszego przedrostka, do ktorych nie prowadzi zaden wiersz w bazie.

    Tylko obiekty starsze niz doba (swiezy plik moze nalezec do transakcji, ktora jeszcze trwa)."""
    from sqlalchemy import select

    if not active():
        return 0
    now = now or dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    known: set[str] = set()
    for model in file_models():
        known.update(k for k in db.scalars(select(model.storage_key).where(model.storage_key != "")))
    removed = 0
    for key, _, modified in _backend().list(prefix() + "/"):
        if key not in known and now - modified > ORPHAN_MIN_AGE:
            delete(key)
            removed += 1
    if removed:
        log.info("Magazyn plikow: usunieto %s osieroconych obiektow", removed)
    return removed


def b64(data: bytes | None) -> str:
    return base64.b64encode(data or b"").decode()
