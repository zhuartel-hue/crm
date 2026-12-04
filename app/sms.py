"""SMS-y z Sygnavo (karta kontrahenta, pozniej przypomnienia o wizytach).

Kto wysyla (ustawienie firmy: Ustawienia → Integracje → SMS, integracja kind="sms"):
- ``mode="sygnavo"``: z konta SMS Sygnavo (ARI ERDMANN WORLDS sp. z o.o.) u dostawcy z konfiguracji serwera
  (``SMS_DOSTAWCA``, klucz ``JUSTSEND_APP_KEY``). Klient niczego nie zaklada; SMS-y rozliczamy w Sygnavo.
- ``mode="own"``: z wlasnego konta klienta w JustSend (klucz App-Key klienta, zaszyfrowany w integracji).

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


PROVIDERS = {"justsend": JustSendProvider}
MODES = {"sygnavo": "Z konta SMS Sygnavo (najprościej)", "own": "Z mojego konta JustSend (własny klucz)"}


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
        key = secrets_of(integ).get("app_key") or ""
        return JustSendProvider(key, s.get("variant") or "") if key else None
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
