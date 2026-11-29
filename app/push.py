"""Web Push (RFC 8030/8291/8292): szyfrowanie wiadomosci i podpis VAPID bez dodatkowych bibliotek.

Telefon (Safari na iPhonie po dodaniu do ekranu poczatkowego, Chrome, Firefox, Edge) daje nam adres
"endpoint" u swojego dostawcy (Apple, Google, Mozilla) i dwa klucze. Wiadomosc szyfrujemy kluczami
telefonu (aes128gcm), podpisujemy kluczem VAPID serwera i wysylamy jednym zapytaniem HTTP POST.
Dostawca nie widzi tresci. Klucze VAPID sa wspolne dla calego programu (jak certyfikat), prywatny
zapisany zaszyfrowany (app/secretbox.py) w app_settings.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import struct
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy.orm import Session

from . import secretbox
from .models import AppSetting

KEY_PUBLIC = "vapid_public"
KEY_PRIVATE = "vapid_private_enc"
RECORD_SIZE = 4096


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64u(text: str) -> bytes:
    text = (text or "").strip()
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _hkdf_expand(prk: bytes, info: bytes, length: int) -> bytes:
    # Wystarcza jeden blok (length <= 32).
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()[:length]


def _raw_public(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


# ------------------------------------------------------------------ klucze VAPID


@dataclass(frozen=True)
class Vapid:
    private: ec.EllipticCurvePrivateKey
    public_b64: str  # do przegladarki (applicationServerKey) i naglowka Authorization


def _generate(db: Session) -> Vapid:
    priv = ec.generate_private_key(ec.SECP256R1())
    pem = priv.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption()).decode()
    pub = b64u(_raw_public(priv.public_key()))
    for key, value in ((KEY_PUBLIC, pub), (KEY_PRIVATE, secretbox.seal(pem))):
        row = db.get(AppSetting, key)
        if row is None:
            db.add(AppSetting(key=key, value=value))
        else:
            row.value = value
    db.flush()
    return Vapid(priv, pub)


def vapid(db: Session) -> Vapid:
    """Klucze VAPID programu; tworzone przy pierwszym uzyciu."""
    pub, enc = db.get(AppSetting, KEY_PUBLIC), db.get(AppSetting, KEY_PRIVATE)
    if pub is None or enc is None or not pub.value or not enc.value:
        return _generate(db)
    try:
        priv = serialization.load_pem_private_key(secretbox.open_(enc.value).encode(), password=None)
    except ValueError:
        # Zmieniony SECRET_KEY (np. kopia bazy na innym serwerze): nowe klucze, telefony zapisza sie od nowa.
        return _generate(db)
    return Vapid(priv, pub.value)


def vapid_header(v: Vapid, endpoint: str, subject: str, now: float | None = None) -> str:
    parts = urlsplit(endpoint)
    claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int((now or time.time()) + 12 * 3600), "sub": subject}
    head = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    body = b64u(json.dumps(claims, separators=(",", ":")).encode())
    der = v.private.sign(f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    sig = b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={head}.{body}.{sig}, k={v.public_b64}"


# ------------------------------------------------------------------ szyfrowanie (RFC 8291)


def encrypt(payload: bytes, p256dh: str, auth: str, salt: bytes | None = None,
            server_key: ec.EllipticCurvePrivateKey | None = None) -> bytes:
    ua_raw = unb64u(p256dh)
    auth_secret = unb64u(auth)
    if len(ua_raw) != 65 or len(auth_secret) < 16:
        raise ValueError("Nieprawidłowe klucze urządzenia.")
    if len(payload) > RECORD_SIZE - 17 - 86:
        raise ValueError("Za długa wiadomość.")
    ua_pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_raw)
    as_priv = server_key or ec.generate_private_key(ec.SECP256R1())
    as_raw = _raw_public(as_priv.public_key())
    shared = as_priv.exchange(ec.ECDH(), ua_pub)
    prk_key = hmac.new(auth_secret, shared, hashlib.sha256).digest()
    ikm = _hkdf_expand(prk_key, b"WebPush: info\x00" + ua_raw + as_raw, 32)
    salt = salt or os.urandom(16)
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    cek = _hkdf_expand(prk, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf_expand(prk, b"Content-Encoding: nonce\x00", 12)
    cipher = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    return salt + struct.pack("!IB", RECORD_SIZE, len(as_raw)) + as_raw + cipher


# ------------------------------------------------------------------ wysylka


@dataclass(frozen=True)
class Result:
    ok: bool
    gone: bool  # urzadzenie wypisane (404/410): usuwamy subskrypcje
    status: int
    error: str = ""


def send(v: Vapid, endpoint: str, p256dh: str, auth: str, message: dict, subject: str,
         ttl: int = 24 * 3600, urgency: str = "normal", client: httpx.Client | None = None) -> Result:
    if not endpoint.startswith("https://"):
        return Result(False, True, 0, "Adres urządzenia musi zaczynać się od https://")
    try:
        body = encrypt(json.dumps(message, ensure_ascii=False).encode(), p256dh, auth)
    except ValueError as e:
        return Result(False, True, 0, str(e))
    headers = {"Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": str(ttl),
               "Urgency": urgency, "Authorization": vapid_header(v, endpoint, subject)}
    own = client is None
    client = client or httpx.Client(timeout=10)
    try:
        r = client.post(endpoint, content=body, headers=headers)
    except httpx.HTTPError as e:
        return Result(False, False, 0, f"Brak połączenia z dostawcą powiadomień: {type(e).__name__}")
    finally:
        if own:
            client.close()
    if r.status_code in (200, 201, 202):
        return Result(True, False, r.status_code)
    return Result(False, r.status_code in (404, 410), r.status_code, (r.text or "")[:200])
