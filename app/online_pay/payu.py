"""PayU REST API (v2.1): token OAuth, zalozenie zamowienia, odczyt statusu, podpis powiadomienia.

Dokumentacja: https://developers.payu.com/europe/docs/ . Piaskownica (sandbox) z publicznym punktem
platnosci, bez rejestracji: https://developers.payu.com/europe/docs/testing/sandbox/ .
Pieniadze trafiaja prosto na konto PayU firmy (jej wlasne klucze); Sygnavo ich nie przyjmuje.
"""
from __future__ import annotations

import hashlib
import hmac
import time
from decimal import Decimal

import httpx

SANDBOX_URL = "https://secure.snd.payu.com"
PROD_URL = "https://secure.payu.com"
TIMEOUT = 30.0

# Publiczny punkt platnosci piaskownicy PayU (PLN), podany na stronie developers.payu.com/europe/docs/testing/sandbox/.
PUBLIC_SANDBOX = {"pos_id": "300746", "client_id": "300746", "client_secret": "2ee86a66e5d97e3fadc400c9f19b065d",
                  "md5": "b6ca15b0d1020e8094d9b5f8d163db54"}

# Statusy zamowienia PayU -> nasz stan proby platnosci.
STATES = {"NEW": "pending", "PENDING": "pending", "WAITING_FOR_CONFIRMATION": "pending", "COMPLETED": "paid",
          "CANCELED": "cancelled", "REJECTED": "failed"}


class PayUError(Exception):
    """Blad do pokazania (bez kluczy)."""


def request(method: str, url: str, **kw) -> httpx.Response:
    """Jedno miejsce na HTTP (w testach podmieniane). Na panelu testowym tylko piaskownica PayU."""
    from .. import config

    if config.TEST_PANEL and not url.startswith(SANDBOX_URL):
        raise PayUError("Panel testowy: działa tylko piaskownica PayU (płatności testowe).")
    kw.setdefault("timeout", TIMEOUT)
    from .. import net
    return net.send(method, lambda: httpx.request(method, url, **kw), retries=2)


def base(sandbox: bool) -> str:
    return SANDBOX_URL if sandbox else PROD_URL


_tokens: dict[tuple[str, str], tuple[str, float]] = {}


def token(keys: dict, sandbox: bool) -> str:
    cache_key = (base(sandbox), keys.get("client_id", ""))
    hit = _tokens.get(cache_key)
    if hit and hit[1] > time.time() + 60:
        return hit[0]
    try:
        r = request("POST", base(sandbox) + "/pl/standard/user/oauth/authorize",
                    data={"grant_type": "client_credentials", "client_id": keys.get("client_id", ""),
                          "client_secret": keys.get("client_secret", "")})
    except httpx.HTTPError as e:
        raise PayUError("Brak połączenia z PayU. Spróbuj za chwilę.") from e
    if r.status_code != 200:
        raise PayUError("PayU nie przyjął kluczy (client_id / client_secret). Sprawdź je w panelu PayU.")
    data = r.json()
    tok = data.get("access_token") or ""
    if not tok:
        raise PayUError("PayU nie zwrócił tokenu.")
    _tokens[cache_key] = (tok, time.time() + int(data.get("expires_in") or 300))
    return tok


def grosze(amount: Decimal) -> str:
    return str(int((Decimal(amount) * 100).quantize(Decimal("1"))))


def create_order(keys: dict, sandbox: bool, *, ext_id: str, amount: Decimal, description: str, notify_url: str,
                 continue_url: str, customer_ip: str, buyer_email: str = "", method: str = "") -> dict:
    """Zaklada zamowienie w PayU. Zwraca {"order_id", "redirect"}; klienta przekierowujemy na "redirect".
    method="blik" otwiera od razu BLIK; puste = klient wybiera (szybki przelew, BLIK, karta)."""
    body = {"notifyUrl": notify_url, "continueUrl": continue_url, "customerIp": customer_ip or "127.0.0.1",
            "merchantPosId": keys.get("pos_id", ""), "description": description[:255], "currencyCode": "PLN",
            "totalAmount": grosze(amount), "extOrderId": ext_id,
            "products": [{"name": description[:255], "unitPrice": grosze(amount), "quantity": "1"}]}
    if buyer_email:
        body["buyer"] = {"email": buyer_email, "language": "pl"}
    if method == "blik":
        body["payMethods"] = {"payMethod": {"type": "PBL", "value": "blik"}}
    try:
        r = request("POST", base(sandbox) + "/api/v2_1/orders", json=body, follow_redirects=False,
                    headers={"Authorization": "Bearer " + token(keys, sandbox)})
    except httpx.HTTPError as e:
        raise PayUError("Brak połączenia z PayU. Spróbuj za chwilę.") from e
    try:
        data = r.json()
    except ValueError:
        data = {}
    status = (data.get("status") or {}).get("statusCode", "")
    if r.status_code not in (200, 201, 302) or status not in ("SUCCESS", "WARNING_CONTINUE_3DS", "WARNING_CONTINUE_REDIRECT"):
        raise PayUError("PayU odrzucił płatność" + (f" ({status})" if status else "") + ".")
    if not data.get("redirectUri"):
        raise PayUError("PayU nie podał adresu płatności.")
    return {"order_id": data.get("orderId", ""), "redirect": data["redirectUri"]}


def get_order(keys: dict, sandbox: bool, order_id: str) -> dict:
    """Aktualny stan zamowienia w PayU: {"status": "COMPLETED", "ext_id": ...}."""
    try:
        r = request("GET", base(sandbox) + f"/api/v2_1/orders/{order_id}",
                    headers={"Authorization": "Bearer " + token(keys, sandbox)})
    except httpx.HTTPError as e:
        raise PayUError("Brak połączenia z PayU.") from e
    if r.status_code != 200:
        raise PayUError("Nie udało się odczytać płatności w PayU.")
    orders = r.json().get("orders") or [{}]
    o = orders[0]
    return {"status": o.get("status", ""), "ext_id": o.get("extOrderId", ""), "amount": o.get("totalAmount", "")}


def parse_signature(header: str) -> dict:
    out = {}
    for part in (header or "").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def signature_ok(body: bytes, header: str, md5_key: str) -> bool:
    """Naglowek OpenPayu-Signature: "sender=checkout;signature=...;algorithm=MD5". Podpis = hash(tresc + drugi klucz)."""
    sig = parse_signature(header)
    algo = (sig.get("algorithm") or "MD5").upper().replace("-", "")
    algos = {"MD5": hashlib.md5, "SHA256": hashlib.sha256, "SHA1": hashlib.sha1}
    if not md5_key or algo not in algos or not sig.get("signature"):
        return False
    expected = algos[algo](body + md5_key.encode()).hexdigest()
    return hmac.compare_digest(expected, sig["signature"].lower())
