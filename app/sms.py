"""SMS-y z Sygnavo (karta kontrahenta, pozniej przypomnienia o wizytach).

Kto wysyla (ustawienie firmy: Ustawienia → Integracje → SMS, integracja kind="sms"):
- ``mode="sygnavo"``: z konta SMS Sygnavo (ARI ERDMANN WORLDS sp. z o.o.) u dostawcy z konfiguracji serwera
  (``SMS_DOSTAWCA``, klucz ``JUSTSEND_APP_KEY``). Klient niczego nie zaklada; SMS-y rozliczamy w Sygnavo.
- ``mode="own"``: z wlasnego konta klienta u SMSAPI, SerwerSMS.pl albo JustSend (``settings.provider``; token
  klienta zaszyfrowany w integracji). Decyzja wlasciciela 5.12.2026: „Oba sposoby”, domyslnie konto Sygnavo.

Dostawca jest za jednym interfejsem (``Provider``): zmiana dostawcy = jedno ustawienie (``SMS_DOSTAWCA``) i jedna
klasa. Na panelu testowym (TRYB_TESTOWY) zawsze dziala dostawca "test": SMS dostaje status „wysłany (test)”,
ale nic nie wychodzi do sieci.

Bez wlaczonej integracji SMS zapisuje sie w historii kontrahenta ze statusem „czeka na bramkę SMS”, jak dotad.
"""
from __future__ import annotations

import datetime as dt
import logging
import re
import unicodedata
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from .models import Contractor, Integration, SmsMessage

log = logging.getLogger("sygnavo.sms")

MAX_LEN = 640  # 4 czesci SMS
SENDER_MAX = 11
STATUS_POLL_HOURS = 48  # po tym czasie przestajemy pytac dostawce o doreczenie
FINAL = ("delivered", "undelivered", "error", "received")

# Znaki alfabetu GSM-7 (bez rozszerzen). Tekst spoza nich (np. polskie litery) idzie jako UCS-2: 70 znakow w SMS.
_GSM7 = set("@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§"
            "¿abcdefghijklmnopqrstuvwxyzäöñüà")
_GSM7_EXT = set("^{}\\[~]|€")


class SmsError(Exception):
    """Blad wysylki, ktory pokazujemy uzytkownikowi (bez kluczy)."""


def normalize_phone(phone: str) -> str:
    digits = re.sub(r"[^0-9+]", "", phone or "")
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    if re.fullmatch(r"[0-9]{9}", digits):
        digits = "+48" + digits
    if not re.fullmatch(r"\+[0-9]{8,15}", digits):
        raise ValueError("Podaj poprawny numer telefonu (np. 600 100 200 albo +48600100200).")
    return digits


def parts(body: str) -> int:
    """Ile SMS-ow (czesci) zuzyje tresc: GSM-7 160/153 znaki, z polskimi literami (UCS-2) 70/67."""
    body = body or ""
    if all(ch in _GSM7 or ch in _GSM7_EXT for ch in body):
        n = sum(2 if ch in _GSM7_EXT else 1 for ch in body)
        return 1 if n <= 160 else -(-n // 153)
    n = len(body)
    return 1 if n <= 70 else -(-n // 67)


def normalize_sender(v: str) -> str:
    """Nazwa nadawcy: do 11 znakow, litery bez polskich znakow, cyfry, spacja, kropka, myslnik."""
    v = unicodedata.normalize("NFKD", (v or "").strip().translate(str.maketrans("Łł", "Ll"))).encode("ascii", "ignore").decode()
    v = re.sub(r"[^A-Za-z0-9 .\-]", "", v).strip()
    if not v:
        raise ValueError("Wpisz nazwę nadawcy (np. nazwę firmy), do 11 znaków.")
    if len(v) > SENDER_MAX:
        raise ValueError(f"Nazwa nadawcy może mieć najwyżej {SENDER_MAX} znaków (bez polskich liter).")
    if not re.search(r"[A-Za-z]", v):
        raise ValueError("Nazwa nadawcy musi zawierać literę (same cyfry to numer telefonu).")
    return v


# --- dostawcy -------------------------------------------------------------------------------------------------


@dataclass
class Sent:
    ref: str
    test: bool = False


class Provider:
    name = ""

    def send(self, phone: str, body: str, sender: str) -> Sent:  # pragma: no cover - interfejs
        raise NotImplementedError

    def status(self, ref: str) -> tuple[str, dt.datetime | None] | None:
        """("delivered"|"undelivered", kiedy) albo None, gdy jeszcze nie wiadomo."""
        return None


class TestProvider(Provider):
    """Panel testowy i testy: nic nie wysyla, SMS dostaje status „wysłany (test)”."""

    name = "test"

    def send(self, phone: str, body: str, sender: str) -> Sent:
        return Sent(ref="test:" + uuid.uuid4().hex[:12], test=True)


class JustSendProvider(Provider):
    """JustSend (Digital Virgo Polska), REST API v3: https://justsend.io/api, naglowek App-Key.

    POST /sender/singlemessage/send {sender, msisdn, bulkVariant, content} → {id};
    GET /sender/singlemessage/{id} → acknowledgeStatus DELIVERED / NOT_DELIVERED / BUSY / NO_ANSWER.
    Wariant z wlasna nazwa nadawcy ustawia JUSTSEND_WARIANT (dokumentacja API i PDF podaja rozne nazwy:
    sprawdzamy na prawdziwym koncie przed uruchomieniem).
    """

    name = "justsend"
    BASE = "https://justsend.io/api"
    _ERRORS = {
        "INVALID_APP_KEY": "Dostawca SMS odrzucił klucz App-Key. Sprawdź klucz w ustawieniach SMS.",
        "INVALID_MSISDN": "Dostawca SMS nie przyjął numeru telefonu.",
        "MESSAGE_TOO_LONG": "SMS jest za długi.",
        "RECIPIENT_ON_BLACKLIST": "Ten numer jest na liście zablokowanych u dostawcy SMS (odbiorca wypisał się).",
        "INVALID_SENDER": "Dostawca SMS nie przyjął nazwy nadawcy. Sprawdź nazwę w ustawieniach SMS.",
        "INSUFFICIENT_FUNDS": "Brak środków na koncie SMS.",
        "SMS_RATE_LIMIT_EXCEEDED": "Dostawca SMS chwilowo ogranicza wysyłkę. Spróbuj za chwilę.",
    }

    def __init__(self, app_key: str, variant: str = ""):
        if not app_key:
            raise SmsError("Brak klucza App-Key do JustSend.")
        self.app_key = app_key
        self.variant = variant or config.JUSTSEND_VARIANT

    def _call(self, method: str, path: str, **kw):
        from .integrations import http
        from .integrations.common import IntegrationError
        try:
            return http.request(method, self.BASE + path, headers={"App-Key": self.app_key,
                                                                   "Accept": "application/json"}, **kw)
        except IntegrationError as e:
            raise SmsError(str(e)) from None
        except Exception as e:  # noqa: BLE001 - siec: pokazujemy krotko, bez szczegolow
            log.warning("JustSend %s %s: %s", method, path, e)
            raise SmsError("Brak połączenia z dostawcą SMS. Spróbuj ponownie za chwilę.") from None

    def _error(self, r) -> SmsError:
        try:
            data = r.json()
        except ValueError:
            data = {}
        code = (data.get("errorCode") or data.get("title") or "") if isinstance(data, dict) else ""
        if r.status_code == 401:
            code = code or "INVALID_APP_KEY"
        if r.status_code == 402:
            code = code or "INSUFFICIENT_FUNDS"
        msg = self._ERRORS.get(code) or f"Dostawca SMS odrzucił wiadomość (HTTP {r.status_code}{', ' + code if code else ''})."
        return SmsError(msg)

    def send(self, phone: str, body: str, sender: str) -> Sent:
        r = self._call("POST", "/sender/singlemessage/send",
                       json={"sender": sender, "msisdn": phone.lstrip("+"), "bulkVariant": self.variant,
                             "content": body})
        if r.status_code not in (200, 201):
            raise self._error(r)
        ref = str((r.json() or {}).get("id") or "")
        if not ref:
            raise SmsError("Dostawca SMS nie zwrócił numeru wiadomości.")
        return Sent(ref=ref)

    def status(self, ref: str):
        r = self._call("GET", f"/sender/singlemessage/{ref}")
        if r.status_code != 200:
            return None
        data = r.json() or {}
        ack = (data.get("acknowledgeStatus") or "").upper()
        if not ack:
            return None
        when = None
        if data.get("deliveryDate"):
            try:
                when = dt.datetime.fromisoformat(str(data["deliveryDate"]).replace("Z", "+00:00"))
                when = when.astimezone(dt.UTC).replace(tzinfo=None) if when.tzinfo else when
            except ValueError:
                when = None
        return ("delivered" if ack == "DELIVERED" else "undelivered"), when

    def balance(self) -> str:
        r = self._call("GET", "/payment/account/summary")
        if r.status_code != 200:
            raise self._error(r)
        data = r.json() or {}
        pts = data.get("accountBalance")
        return f"{pts} pkt (1 pkt = 1 gr netto)" if pts is not None else "nieznane"


def _http(name: str, method: str, url: str, **kw):
    """Wspolne wywolanie HTTP dostawcow: blad sieci jako krotki komunikat, bez kluczy w logach."""
    from .integrations import http
    from .integrations.common import IntegrationError
    try:
        return http.request(method, url, **kw)
    except IntegrationError as e:
        raise SmsError(str(e)) from None
    except Exception as e:  # noqa: BLE001
        log.warning("%s %s: %s", name, method, type(e).__name__)
        raise SmsError("Brak połączenia z dostawcą SMS. Spróbuj ponownie za chwilę.") from None


def _json(r) -> dict:
    try:
        data = r.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


class SmsapiProvider(Provider):
    """SMSAPI (LINK Mobility Poland), https://www.smsapi.pl/docs/: naglowek Authorization: Bearer <token OAuth>.

    POST https://api.smsapi.pl/sms.do (to, message, from, encoding=utf-8, format=json) → {count, list:[{id, ...}]}
    albo {error, message}. Status: GET sms.do?status=<id>&format=json (kody 401–412: DELIVERED, UNDELIVERED,
    EXPIRED, REJECTED, FAILED...). Punkty: GET /profile → points.
    """

    name = "smsapi"
    BASE = "https://api.smsapi.pl"
    _ERRORS = {
        101: "SMSAPI odrzuciło token albo token nie ma potrzebnych uprawnień. Wygeneruj nowy token w panelu SMSAPI "
             "(Ustawienia API → Tokeny API) z uprawnieniami SMS i Profil i wklej go tutaj.",
        102: "SMSAPI odrzuciło token. Wygeneruj nowy token w panelu SMSAPI i wklej go tutaj.",
        103: "Brak punktów na koncie SMSAPI. Doładuj konto w panelu SMSAPI.",
        13: "SMSAPI nie przyjęło numeru telefonu (błędny albo na czarnej liście).",
        14: "SMSAPI nie przyjęło nazwy nadawcy. Nazwę trzeba najpierw dodać i zatwierdzić w panelu SMSAPI.",
        11: "SMS jest za długi albo pusty.",
        105: "SMSAPI blokuje adres serwera (filtr IP w ustawieniach API). Wyłącz filtr IP albo dodaj adres Sygnavo.",
    }
    _UNDELIVERED = {"UNDELIVERED", "EXPIRED", "REJECTED", "FAILED", "STOP"}

    def __init__(self, token: str):
        if not token:
            raise SmsError("Brak tokenu SMSAPI.")
        self.token = token

    def _call(self, method: str, path: str, **kw):
        return _http("SMSAPI", method, self.BASE + path,
                     headers={"Authorization": f"Bearer {self.token}", "Accept": "application/json"}, **kw)

    def _error(self, r, data: dict) -> SmsError:
        code = data.get("error")
        try:
            code = int(code)
        except (TypeError, ValueError):
            code = 101 if r.status_code == 401 else None
        return SmsError(self._ERRORS.get(code) or f"SMSAPI odrzuciło wiadomość (błąd {code or r.status_code}).")

    def send(self, phone: str, body: str, sender: str) -> Sent:
        r = self._call("POST", "/sms.do", data={"to": phone.lstrip("+"), "message": body, "from": sender,
                                                "encoding": "utf-8", "format": "json"})
        data = _json(r)
        if r.status_code >= 400 or data.get("error"):
            raise self._error(r, data)
        items = data.get("list") or []
        ref = str((items[0] or {}).get("id") or "") if items else ""
        if not ref:
            raise SmsError("SMSAPI nie zwróciło numeru wiadomości.")
        return Sent(ref=ref)

    def status(self, ref: str):
        r = self._call("GET", "/sms.do", params={"status": ref, "format": "json"})
        data = _json(r)
        if r.status_code != 200 or data.get("error"):
            return None
        items = data.get("list") or []
        st = str((items[0] or {}).get("status") or "").upper() if items else ""
        if st == "DELIVERED":
            return "delivered", None
        if st in self._UNDELIVERED:
            return "undelivered", None
        return None

    def balance(self) -> str:
        r = self._call("GET", "/profile")
        data = _json(r)
        if r.status_code >= 400 or data.get("error"):
            raise self._error(r, data)
        pts = data.get("points")
        return f"{pts} pkt" if pts is not None else "nieznane"


class SerwerSmsProvider(Provider):
    """SerwerSMS.pl, HTTPS API v2 (https://dev.serwersms.pl/https-api-v2): naglowek Authorization: Bearer <token>.

    POST https://api2.serwersms.pl/messages/send_sms (phone, text, sender, utf, details=1) → {success, queued,
    unsent, items:[{id, status queued|unsent, error_code, error_message}]} albo {error:{code, type, message}}.
    Raporty: POST messages/reports (id) → items[].status delivered|undelivered|sent|unsent. Limity: account/limits.
    """

    name = "serwersms"
    BASE = "https://api2.serwersms.pl"
    _ERRORS = {
        1001: "SerwerSMS odrzucił dane logowania API. Wygeneruj token w panelu SerwerSMS i wklej go tutaj.",
        1011: "Token SerwerSMS wygasł. Wygeneruj nowy token w panelu SerwerSMS i wklej go tutaj.",
        1012: "SerwerSMS odrzucił token. Wygeneruj token w panelu SerwerSMS (Ustawienia interfejsów → HTTPS API → "
              "Tokeny API) i wklej go tutaj.",
        1002: "Użytkownik SerwerSMS nie ma uprawnień do API.",
        1003: "SerwerSMS blokuje adres serwera (filtr IP). Wyłącz filtr IP albo dodaj adres Sygnavo.",
        1007: "Konto SerwerSMS nie jest jeszcze w pełni aktywne.",
        3002: "Brak SMS-ów FULL na koncie SerwerSMS. Doładuj konto w panelu SerwerSMS.",
        3000: "Brak SMS-ów na koncie SerwerSMS. Doładuj konto w panelu SerwerSMS.",
        3106: "SerwerSMS nie przyjął nazwy nadawcy. Nazwę trzeba najpierw dodać i zatwierdzić w panelu SerwerSMS.",
        3103: "SerwerSMS nie przyjął numeru telefonu.",
        2001: "SerwerSMS nie przyjął numeru telefonu.",
    }

    def __init__(self, token: str):
        if not token:
            raise SmsError("Brak tokenu SerwerSMS.")
        self.token = token

    def _call(self, path: str, data: dict):
        return _http("SerwerSMS", "POST", f"{self.BASE}/{path}",
                     headers={"Authorization": f"Bearer {self.token}", "Accept": "application/json"}, data=data)

    def _error(self, code, r) -> SmsError:
        try:
            code = int(code)
        except (TypeError, ValueError):
            code = 1012 if r.status_code == 401 else None
        return SmsError(self._ERRORS.get(code) or f"SerwerSMS odrzucił wiadomość (błąd {code or r.status_code}).")

    def send(self, phone: str, body: str, sender: str) -> Sent:
        unicode = any(ch not in _GSM7 and ch not in _GSM7_EXT for ch in body)  # polskie litery: utf=1
        r = self._call("messages/send_sms", {"phone": phone, "text": body, "sender": sender,
                                             "utf": "1" if unicode else "0", "details": "1"})
        data = _json(r)
        if r.status_code >= 400 or data.get("error"):
            raise self._error((data.get("error") or {}).get("code") if isinstance(data.get("error"), dict)
                              else None, r)
        items = data.get("items") or []
        item = items[0] if items else {}
        if (item.get("status") or "") == "unsent" or not item.get("id"):
            raise self._error(item.get("error_code"), r)
        return Sent(ref=str(item["id"]))

    def status(self, ref: str):
        r = self._call("messages/reports", {"id": ref})
        data = _json(r)
        if r.status_code != 200 or data.get("error"):
            return None
        items = data.get("items") or []
        st = str((items[0] or {}).get("status") or "") if items else ""
        if st == "delivered":
            when = None
            try:
                when = dt.datetime.fromisoformat(str(items[0].get("delivered") or ""))
            except ValueError:
                when = None
            return "delivered", when
        if st in ("undelivered", "unsent"):
            return "undelivered", None
        return None

    def balance(self) -> str:
        r = self._call("account/limits", {})
        data = _json(r)
        if r.status_code >= 400 or data.get("error"):
            raise self._error((data.get("error") or {}).get("code") if isinstance(data.get("error"), dict)
                              else None, r)
        for x in data.get("items") or []:
            if (x or {}).get("type") == "full":
                return f"{x.get('value')} SMS FULL"
        return "nieznane"


PROVIDERS = {"justsend": JustSendProvider, "smsapi": SmsapiProvider, "serwersms": SerwerSmsProvider}
MODES = {"sygnavo": "Z konta SMS Sygnavo (najprościej)", "own": "Z mojego konta u dostawcy SMS"}
# Wlasne konto klienta: dostawca → (nazwa, pole sekretu w integracji, nazwa klucza w panelu dostawcy)
OWN_PROVIDERS = {
    "smsapi": ("SMSAPI", "smsapi_token", "token API (OAuth)"),
    "serwersms": ("SerwerSMS.pl", "serwersms_token", "token API"),
    "justsend": ("JustSend", "app_key", "klucz App-Key"),
}


def own_provider(integ: Integration) -> str:
    v = integ.settings.get("provider") or "justsend"  # wczesniej jedynym wlasnym dostawca byl JustSend
    return v if v in OWN_PROVIDERS else "justsend"


def make_own(provider: str, key: str, variant: str = "") -> Provider:
    if provider == "justsend":
        return JustSendProvider(key, variant)
    return PROVIDERS[provider](key)


# --- ustawienia firmy -----------------------------------------------------------------------------------------


def integration(db: Session, company_id: int) -> Integration | None:
    return db.scalar(select(Integration).where(Integration.company_id == company_id, Integration.kind == "sms")
                     .order_by(Integration.id))


def provider_for(integ: Integration | None) -> Provider | None:
    """Dostawca dla firmy albo None (SMS czeka w historii)."""
    if integ is None or integ.state == "off":
        return None
    if config.TEST_PANEL:
        return TestProvider()
    s = integ.settings
    if s.get("mode") == "own":
        from .integrations.common import secrets_of
        prov = own_provider(integ)
        key = secrets_of(integ).get(OWN_PROVIDERS[prov][1]) or ""
        return make_own(prov, key, s.get("variant") or "") if key else None
    cls = PROVIDERS.get(config.SMS_PROVIDER)
    if cls is None or not config.JUSTSEND_APP_KEY:
        return None
    return cls(config.JUSTSEND_APP_KEY)


def module_on(db: Session, company_id: int) -> bool:
    from . import features
    from .models import Company, Organisation
    company = db.get(Company, company_id)
    org = db.get(Organisation, company.organisation_id) if company and company.organisation_id else None
    return features.enabled(org, "sms")


def sygnavo_account_ready() -> bool:
    return config.TEST_PANEL or (config.SMS_PROVIDER in PROVIDERS and bool(config.JUSTSEND_APP_KEY))


def provider_configured(db: Session | None, company_id: int | None = None) -> bool:
    if db is None or company_id is None:
        return False
    try:
        return module_on(db, company_id) and provider_for(integration(db, company_id)) is not None
    except SmsError:
        return False


# --- wysylka --------------------------------------------------------------------------------------------------


def _now() -> dt.datetime:
    from . import clock
    return clock.now_utc()


def deliver(db: Session, sms: SmsMessage, integ: Integration | None = None) -> SmsMessage:
    """Wysyla zapisany SMS przez dostawce firmy. Bez dostawcy zostaje „czeka na bramkę”."""
    integ = integ if integ is not None else integration(db, sms.company_id)
    if not module_on(db, sms.company_id):
        return sms  # modul SMS poza planem firmy: SMS czeka w historii
    try:
        prov = provider_for(integ)
    except SmsError as e:
        sms.status, sms.error = "error", str(e)[:500]
        return sms
    if prov is None:
        return sms
    sender = (integ.settings.get("sender") or "").strip() if integ is not None else ""
    if not sender:
        sms.status, sms.error = "error", "Brak nazwy nadawcy w ustawieniach SMS."
        return sms
    try:
        res = prov.send(sms.phone, sms.body, sender)
    except SmsError as e:
        sms.status, sms.error = "error", str(e)[:500]
        return sms
    sms.status = "test" if res.test else "sent"
    sms.provider_ref = f"{prov.name}:{res.ref}"[:100]
    sms.error = ""
    sms.sent_at = _now()
    return sms


def create(db: Session, actor: str, contractor: Contractor, phone: str, body: str) -> SmsMessage:
    body = (body or "").strip()
    if not body:
        raise ValueError("Wpisz treść SMS-a.")
    if len(body) > MAX_LEN:
        raise ValueError(f"SMS jest za długi (maksymalnie {MAX_LEN} znaków).")
    sms = SmsMessage(company_id=contractor.company_id, contractor_id=contractor.id, phone=normalize_phone(phone),
                     body=body, status="waiting", created_by=actor[:100], direction="out", provider_ref="", error="")
    db.add(sms)
    deliver(db, sms)
    return sms


def poll_statuses(db: Session) -> int:
    """Zadanie w tle: dopytuje dostawce o doreczenie wyslanych SMS-ow (do STATUS_POLL_HOURS godzin)."""
    since = _now() - dt.timedelta(hours=STATUS_POLL_HOURS)
    rows = db.scalars(select(SmsMessage).where(SmsMessage.status == "sent", SmsMessage.sent_at >= since)
                      .order_by(SmsMessage.id).limit(500)).all()
    done = 0
    cache: dict[int, Provider | None] = {}
    for sms in rows:
        if sms.company_id not in cache:
            try:
                cache[sms.company_id] = provider_for(integration(db, sms.company_id))
            except SmsError:
                cache[sms.company_id] = None
        prov = cache[sms.company_id]
        prefix = f"{prov.name}:" if prov else ""
        if prov is None or not sms.provider_ref.startswith(prefix):
            continue
        try:
            st = prov.status(sms.provider_ref[len(prefix):])
        except SmsError as e:
            log.info("Status SMS %s: %s", sms.id, e)
            break  # dostawca nie odpowiada: sprobujemy przy kolejnym uruchomieniu
        if st:
            sms.status = st[0]
            done += 1
        db.commit()
    return done


def test_send(db: Session, integ: Integration, phone: str, actor: str) -> SmsMessage:
    """Testowy SMS z ustawien (na numer wpisany przez uzytkownika), zapisany w historii bez kontrahenta."""
    sms = SmsMessage(company_id=integ.company_id, contractor_id=None, phone=normalize_phone(phone),
                     body=f"Test SMS z Sygnavo ({integ.settings.get('sender') or ''}). Wszystko działa.",
                     status="waiting", created_by=actor[:100], direction="out", provider_ref="", error="")
    db.add(sms)
    deliver(db, sms, integ)
    return sms
