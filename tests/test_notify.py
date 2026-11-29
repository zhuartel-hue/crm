"""Powiadomienia push: szyfrowanie Web Push, VAPID, urzadzenia, wybory per firma, role i izolacja organizacji."""
import datetime as dt
import hashlib
import hmac
import json
from decimal import Decimal

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select

from test_app import _new_invoice
from test_users import _login, _second_org


class Phone:
    """Udawane urzadzenie: ma klucze jak przegladarka i umie odszyfrowac wiadomosc (strona odbiorcy RFC 8291)."""

    def __init__(self, name="iphone"):
        from app import push
        self.priv = ec.generate_private_key(ec.SECP256R1())
        self.raw = self.priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        self.auth = b"0123456789abcdef"
        self.endpoint = f"https://web.push.apple.com/{name}"
        self.json = {"endpoint": self.endpoint, "keys": {"p256dh": push.b64u(self.raw), "auth": push.b64u(self.auth)},
                     "device": "iPhone"}

    def decrypt(self, body: bytes) -> dict:
        salt, idlen = body[:16], body[20]
        as_raw, cipher = body[21:21 + idlen], body[21 + idlen:]
        as_pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_raw)
        shared = self.priv.exchange(ec.ECDH(), as_pub)
        exp = lambda prk, info, n: hmac.new(prk, info + b"\x01", hashlib.sha256).digest()[:n]  # noqa: E731
        ikm = exp(hmac.new(self.auth, shared, hashlib.sha256).digest(), b"WebPush: info\x00" + self.raw + as_raw, 32)
        prk = hmac.new(salt, ikm, hashlib.sha256).digest()
        plain = AESGCM(exp(prk, b"Content-Encoding: aes128gcm\x00", 16)).decrypt(
            exp(prk, b"Content-Encoding: nonce\x00", 12), cipher, None)
        assert plain.endswith(b"\x02")
        return json.loads(plain[:-1])


class Provider:
    """Udawany serwer Apple/Google: zbiera wiadomosci; dla wybranych adresow odpowiada 410 (urzadzenie wypisane)."""

    def __init__(self):
        self.got, self.gone = [], set()

    def client(self):
        def handle(req: httpx.Request):
            self.got.append(req)
            return httpx.Response(410 if str(req.url) in self.gone else 201)
        return httpx.Client(transport=httpx.MockTransport(handle))


def test_encrypt_roundtrip_and_vapid_signature():
    from app import push
    from app.db import SessionLocal

    phone = Phone()
    body = push.encrypt(b'{"title":"Hej"}', phone.json["keys"]["p256dh"], phone.json["keys"]["auth"])
    assert phone.decrypt(body) == {"title": "Hej"}
    with SessionLocal() as db:
        from app.db import Base, engine
        Base.metadata.create_all(engine)
        v = push.vapid(db)
        db.commit()
        assert push.vapid(db).public_b64 == v.public_b64  # zapisane, nie losowane od nowa
        hdr = push.vapid_header(v, "https://web.push.apple.com/abc", "https://sygnavo.com")
    token = hdr.split("t=")[1].split(",")[0]
    head, claims, sig = token.split(".")
    assert json.loads(push.unb64u(claims))["aud"] == "https://web.push.apple.com"
    raw = push.unb64u(sig)
    pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), push.unb64u(v.public_b64))
    pub.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
               f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))


def test_device_prefs_and_delivery(client):
    from app import notify
    from app.db import SessionLocal
    from app.models import Company, Notification, PushSubscription

    page = client.get("/konto/powiadomienia")
    assert page.status_code == 200 and "Do ekranu początkowego" in page.text and "Nowy koszt z KSeF" in page.text
    phone = Phone()
    assert client.post("/konto/powiadomienia/urzadzenie", json=phone.json).json()["ok"]
    assert client.post("/konto/powiadomienia/urzadzenie", json=phone.json).json()["ok"]  # ponownie: bez duplikatu
    assert client.post("/konto/powiadomienia/urzadzenie", json={"endpoint": "http://zly"}).status_code == 422
    st = client.get("/konto/powiadomienia/stan.json").json()
    assert len(st["devices"]) == 1 and st["public_key"] and st["enabled"]

    with SessionLocal() as db:
        c1, c2 = db.scalars(select(Company).order_by(Company.id)).all()[:2]
        c1_id, c2_id = c1.id, c2.id
    # Wylaczam zamowienia w firmie 2; wszystko inne zostaje wlaczone.
    form = {f"p_{cid}_{ev}": "on" for cid in (c1_id, c2_id) for ev in notify.EVENTS if not (cid == c2_id and ev == "zamowienie")}
    client.post("/konto/powiadomienia/ustawienia", data=form)

    prov = Provider()
    with SessionLocal() as db:
        notify.shop_orders(db, c1_id, "Shopify", 2)
        notify.shop_orders(db, c2_id, "Allegro", 1)
        notify.ksef_costs(db, db.get(Company, c2_id), 1)
        db.commit()
        assert notify.send_pending(db, prov.client()) == 2
    msgs = [phone.decrypt(r.content) for r in prov.got]
    assert sorted(m["url"] for m in msgs) == ["/koszty", "/zamowienia"]
    assert any("2 nowe zamówienia (Shopify)" in m["title"] for m in msgs)
    req = prov.got[0]
    assert req.headers["Content-Encoding"] == "aes128gcm" and req.headers["Authorization"].startswith("vapid t=")

    # Proba z przycisku
    prov2 = Provider()
    import app.notify as n_mod
    orig = n_mod.push.send
    n_mod.push.send = lambda *a, **k: orig(*a, **{**k, "client": prov2.client()})
    try:
        r = client.post("/konto/powiadomienia/test", headers={"accept": "application/json"})
    finally:
        n_mod.push.send = orig
    assert r.json() == {"ok": True, "delivered": 1}
    assert phone.decrypt(prov2.got[0].content)["title"].startswith("Sygnavo: powiadomienia")

    # Urzadzenie wypisane u dostawcy (410): usuwamy je.
    prov3 = Provider()
    prov3.gone.add(phone.endpoint)
    with SessionLocal() as db:
        notify.shop_orders(db, c1_id, "Shopify", 1)
        db.commit()
        notify.send_pending(db, prov3.client())
        assert db.scalar(select(PushSubscription.id)) is None
        assert db.scalar(select(Notification).where(Notification.sent_at.is_(None))) is None
    assert "Ostatnie powiadomienia" in client.get("/konto/powiadomienia").text


def test_roles_and_other_organisation(client):
    from app import notify
    from app import password as pw
    from app.db import SessionLocal
    from app.models import Company, PushSubscription, User

    _new = client.post("/konto/powiadomienia/urzadzenie", json=Phone("wlasciciel").json)
    assert _new.json()["ok"]
    with SessionLocal() as db:
        admin = db.scalar(select(User).where(User.login == "admin"))
        db.add(User(organisation_id=admin.organisation_id, login="handel", role="handlowiec",
                    password_hash=pw.hash_password("handel-haslo-123")))
        db.commit()
        obca_id, _ = _second_org(db)
        c1_id = db.scalar(select(Company.id).where(Company.organisation_id == admin.organisation_id).order_by(Company.id))

    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as h:
        _login(h, "handel", "handel-haslo-123")
        page = h.get("/konto/powiadomienia").text
        assert "Nowe zamówienie ze sklepu" in page and "Nowy koszt z KSeF" not in page  # handlowiec nie widzi kosztow
        assert h.post("/konto/powiadomienia/urzadzenie", json=Phone("handlowiec").json).json()["ok"]
        # Nie usunie cudzego urzadzenia
        with SessionLocal() as db:
            owner_sub = db.scalar(select(PushSubscription.id).where(PushSubscription.endpoint.like("%wlasciciel")))
        h.post("/konto/powiadomienia/urzadzenie/usun", data={"id": str(owner_sub)})
    with TestClient(app) as o:
        _login(o, "obcy", "obce-haslo-123")
        assert o.post("/konto/powiadomienia/urzadzenie", json=Phone("obcy").json).json()["ok"]
        assert "Obca" in o.get("/konto/powiadomienia").text

    prov = Provider()
    with SessionLocal() as db:
        assert db.get(PushSubscription, owner_sub) is not None
        notify.ksef_costs(db, db.get(Company, c1_id), 3)   # tylko wlasciciel (handlowiec bez /koszty)
        notify.shop_orders(db, c1_id, "Shopify", 1)       # wlasciciel i handlowiec, nie obca organizacja
        notify.shop_orders(db, obca_id, "Shopify", 1)     # tylko obcy
        db.commit()
        notify.send_pending(db, prov.client())
    urls = sorted(str(r.url).rsplit("/", 1)[1] for r in prov.got)
    assert urls == ["handlowiec", "obcy", "wlasciciel", "wlasciciel"]


def test_events_from_bank_and_overdue(client):
    from app import notify
    from app.bank import service as bank
    from app.db import SessionLocal
    from app.models import Company, Invoice, Notification

    inv_id = _new_invoice(client, "vat", item_price=["150,00"], due_date="2027-01-12")
    with SessionLocal() as db:
        inv = db.get(Invoice, inv_id)
        company = db.get(Company, inv.company_id)
        bank.store(db, "test", company, [{"fingerprint": "fp1", "booking_date": dt.date(2027, 1, 10), "amount": Decimal("150.00"),
                                          "title": f"Zaplata {inv.number}", "counterparty": "JAN KOWALSKI"}], "test")
        db.commit()
        n = db.scalar(select(Notification).where(Notification.event == "wplata"))
        assert n and "150,00 zł" in n.title and n.url == f"/faktury/{inv_id}" and "Opłacona w całości" in n.body

        inv2 = _new_invoice(client, "vat", item_price=["99,00"], due_date="2027-01-12")
        assert notify.overdue_scan(db, today=dt.date(2027, 1, 13)) == 1
        assert notify.overdue_scan(db, today=dt.date(2027, 1, 13)) == 0  # raz dziennie
        assert notify.overdue_scan(db, today=dt.date(2027, 1, 14)) == 0  # tylko te, ktorym minal termin wczoraj
        od = db.scalar(select(Notification).where(Notification.event == "po_terminie"))
        assert "1 faktura po terminie" in od.title and "99,00" in od.body and inv2
