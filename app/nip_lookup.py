"""Dane firmy po NIP: rejestr REGON (GUS) + wykaz podatnikow VAT Ministerstwa Finansow (biala lista).

Funkcja podstawowa programu (kazdy plan, bez przelacznika). GUS daje nazwe, adres, REGON i KRS takze firm
spoza VAT; MF daje status VAT i rachunki bankowe z wykazu. Oba darmowe.

Limity MF z jednego adresu IP: 100 wyszukiwan "search" i 5000 sprawdzen "check" dziennie. Dlatego wyniki
trzymamy w tabeli nip_registry (wspolnej, to publiczne dane rejestrow), a konta na kosztach sprawdzamy
metoda "check" (wynik + identyfikator zapytania MF jako dowod dla urzedu).
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy.orm import Session

from . import clock
from . import gus
from .models import NipRegistry, PurchaseInvoice

log = logging.getLogger("sygnavo.nip")
API = "https://wl-api.mf.gov.pl"
WL_MAX_AGE = dt.timedelta(hours=24)
GUS_MAX_AGE = dt.timedelta(days=30)
CARD_REFRESH_AGE = dt.timedelta(days=7)
# Prog z art. 117ba Ordynacji podatkowej / art. 15d CIT i 22p PIT: platnosc powyzej 15 000 zl na konto spoza
# wykazu = brak kosztu i odpowiedzialnosc solidarna za VAT sprzedawcy (chyba ze ZAW-NR w ciagu 7 dni).
WL_THRESHOLD = 15000
WL_STATUSES = {"ok": "konto na białej liście", "brak": "konta NIE MA na białej liście",
               "nievat": "sprzedawca nie jest czynnym podatnikiem VAT", "blad": "nie udało się sprawdzić"}


def offline() -> bool:
    """Automatyczne sprawdzenia (zapis kontrahenta, karta, koszt) wylaczone, np. w testach."""
    return os.environ.get("REJESTRY_WYLACZONE", "").strip().lower() in ("1", "true", "tak")


def _now() -> dt.datetime:
    return dt.datetime.now(ZoneInfo("Europe/Warsaw")).replace(tzinfo=None)


# Do testow mozna podmienic: http_get(url) -> httpx.Response
def http_get(url: str) -> httpx.Response:
    from . import net
    return net.send("GET", lambda: httpx.get(url, timeout=8.0, headers={"Accept": "application/json"}), retries=2)


class NipLookupError(ValueError):
    pass


def clean_nip(nip: str) -> str:
    nip = re.sub(r"[^0-9A-Za-z]", "", nip or "")
    return re.sub(r"^PL", "", nip, flags=re.I)


def valid_nip(nip: str) -> bool:
    if not re.fullmatch(r"\d{10}", nip or ""):
        return False
    weights = (6, 5, 7, 2, 3, 4, 5, 6, 7)
    return sum(int(nip[i]) * w for i, w in enumerate(weights)) % 11 == int(nip[9])


def clean_account(acc: str) -> str:
    """Polski numer rachunku (26 cyfr, bez PL i spacji) albo "" (konto zagraniczne / brak)."""
    acc = re.sub(r"[\s-]", "", acc or "").upper()
    acc = acc[2:] if acc.startswith("PL") else acc
    return acc if re.fullmatch(r"\d{26}", acc) else ""


def fmt_account(acc: str) -> str:
    a = clean_account(acc)
    return f"{a[:2]} {' '.join(a[i:i + 4] for i in range(2, 26, 4))}" if a else acc


def split_address(text: str) -> tuple[str, str, str]:
    """"UL. PROCHOWA 5, 89-600 CHOJNICE" -> ("UL. PROCHOWA 5", "89-600", "CHOJNICE")."""
    text = (text or "").strip()
    street, _, rest = text.rpartition(",")
    if not street:
        street, rest = "", text
    m = re.match(r"\s*(\d{2}-\d{3})\s+(.*)", rest)
    if m:
        return street.strip(), m.group(1), m.group(2).strip()
    return text, "", ""


def _today() -> str:
    return clock.today_local().isoformat()


def _mf(url: str) -> dict:
    try:
        r = http_get(url)
    except httpx.HTTPError as e:
        raise NipLookupError(f"Brak połączenia z wykazem VAT: {e}") from None
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code >= 400:
        raise NipLookupError(f"Wykaz VAT: {data.get('message') or r.status_code}")
    return data.get("result") or {}


def wl_search(nip: str) -> dict:
    """Wyszukanie w wykazie VAT (liczy sie do limitu 100 dziennie). status "brak" = nie ma w wykazie."""
    res = _mf(f"{API}/api/search/nip/{nip}?date={_today()}")
    subject = res.get("subject")
    if not subject:
        return dict(nip=nip, status="brak", request_id=res.get("requestId") or "", accounts=[])
    address = subject.get("workingAddress") or subject.get("residenceAddress") or ""
    street, postal, city = split_address(address)
    return dict(
        nip=nip, status=subject.get("statusVat") or "brak", request_id=res.get("requestId") or "",
        name=subject.get("name") or "", regon=subject.get("regon") or "", krs=subject.get("krs") or "",
        street=street, postal_code=postal, city=city, address=address,
        accounts=list(subject.get("accountNumbers") or []),
        registered=subject.get("registrationLegalDate") or "", removed=subject.get("removalDate") or "",
        virtual_accounts=bool(subject.get("hasVirtualAccounts")),
    )


def wl_check_account(nip: str, account: str) -> tuple[bool, str]:
    """Czy konto jest w wykazie dla NIP (metoda "check", limit 5000 dziennie). -> (tak/nie, requestId)."""
    res = _mf(f"{API}/api/check/nip/{nip}/bank-account/{account}?date={_today()}")
    return (res.get("accountAssigned") == "TAK"), (res.get("requestId") or "")


def _load(text: str) -> dict:
    try:
        return json.loads(text) if text else {}
    except ValueError:
        return {}


class Registry:
    """Widok wpisu nip_registry dla szablonow."""

    def __init__(self, row: NipRegistry | None):
        self.row = row
        self.wl = _load(row.wl_json) if row else {}
        self.gus = _load(row.gus_json) if row else {}

    @property
    def checked(self) -> bool:
        return bool(self.row and self.row.wl_checked_at)

    @property
    def checked_at(self) -> dt.datetime | None:
        return self.row.wl_checked_at if self.row else None

    @property
    def status(self) -> str:
        return self.row.wl_status if self.row else ""

    @property
    def active(self) -> bool:
        return self.status == "Czynny"

    @property
    def accounts(self) -> list[str]:
        return list(self.wl.get("accounts") or [])

    def has_account(self, acc: str) -> bool:
        a = clean_account(acc)
        return bool(a) and a in self.accounts


def cached(db: Session, nip: str) -> Registry:
    nip = clean_nip(nip)
    return Registry(db.get(NipRegistry, nip) if valid_nip(nip) else None)


def refresh(db: Session, nip: str, wl_age: dt.timedelta = WL_MAX_AGE, use_gus: bool = True) -> tuple[NipRegistry, list[str]]:
    """Odswieza wpis, gdy starszy niz wl_age (MF) / GUS_MAX_AGE (GUS). Zwraca (wpis, bledy). Zapisuje (commit)."""
    row = db.get(NipRegistry, nip) or NipRegistry(nip=nip)
    now, errors = _now(), []
    if not row.wl_checked_at or now - row.wl_checked_at > wl_age:
        try:
            wl = wl_search(nip)
            row.wl_json, row.wl_status = json.dumps(wl, ensure_ascii=False), wl["status"][:20]
            row.wl_request_id, row.wl_checked_at = wl["request_id"][:40], now
        except NipLookupError as e:
            errors.append(str(e))
    if use_gus and gus.settings() and (not row.gus_checked_at or now - row.gus_checked_at > GUS_MAX_AGE):
        try:
            data = gus.lookup(nip)
            row.gus_json, row.gus_checked_at = (json.dumps(data, ensure_ascii=False) if data else ""), now
        except gus.GusError as e:
            log.warning("GUS %s: %s", nip, e)
            errors.append(str(e))
    db.add(row)
    db.commit()
    return row, errors


def lookup(nip: str, db: Session) -> dict:
    """Dane do uzupelnienia formularza: nazwa i adres z GUS (albo MF), status VAT i konta z MF."""
    nip = clean_nip(nip)
    if not valid_nip(nip):
        raise NipLookupError("Niepoprawny NIP (10 cyfr z poprawną sumą kontrolną).")
    row, errors = refresh(db, nip)
    reg = Registry(row)
    g, w = reg.gus, reg.wl
    if not g and (not w or w.get("status") == "brak"):
        if errors:
            raise NipLookupError(" · ".join(errors))
        raise NipLookupError("Nie ma tego NIP-u w rejestrze REGON ani w wykazie podatników VAT. Wpisz dane ręcznie.")
    src = g or w
    street, postal, city = src.get("street", ""), src.get("postal_code", ""), src.get("city", "")
    return dict(
        nip=nip, name=src.get("name", ""), street=street, postal_code=postal, city=city,
        address=", ".join(x for x in (street, f"{postal} {city}".strip()) if x),
        regon=g.get("regon") or w.get("regon") or "", krs=g.get("krs") or w.get("krs") or "",
        legal_form=g.get("legal_form", ""), ended=g.get("ended", ""),
        status_vat=w.get("status", "") if w else "", accounts=reg.accounts,
        sources=[s for s, d in (("GUS", g), ("MF", w)) if d], warnings=errors,
        checked_at=row.wl_checked_at.strftime("%d.%m.%Y %H:%M") if row.wl_checked_at else "",
    )


def company_data(nip: str, db: Session) -> dict:
    """Dane nowej firmy (rejestracja klienta / ustawienia) po NIP: pola modelu Company."""
    d = lookup(nip, db)
    return dict(nip=d["nip"], name=d["name"], street=d["street"], postal_code=d["postal_code"], city=d["city"],
                bank_account=fmt_account(d["accounts"][0]) if d["accounts"] else "")


def check_purchase(db: Session, p: PurchaseInvoice) -> str:
    """Sprawdza konto sprzedawcy z faktury kosztowej na bialej liscie i zapisuje wynik na koszcie."""
    nip = clean_nip(p.seller_nip)
    if not valid_nip(nip):
        return p.wl_status
    acc = clean_account(p.bank_account)
    try:
        if acc:
            ok, req = wl_check_account(nip, acc)
            status = "ok" if ok else "brak"
        else:
            ok, req, status = False, "", ""
        if not ok:  # rozroznij "konta brak" od "nie jest podatnikiem VAT"
            row, _ = refresh(db, nip, use_gus=False)
            if row.wl_status and row.wl_status != "Czynny":
                status = "nievat"
            req = req or row.wl_request_id
    except NipLookupError as e:
        log.warning("Biala lista %s: %s", nip, e)
        status, req = "blad", ""
    p.wl_status, p.wl_request_id, p.wl_checked_at = status, req[:40], _now()
    db.commit()
    return status


def purchase_warning(p: PurchaseInvoice) -> str:
    """Tekst ostrzezenia na koszcie albo ""."""
    if p.wl_status == "nievat":
        return "Sprzedawca nie jest czynnym podatnikiem VAT (biała lista MF). VAT z tej faktury może nie podlegać odliczeniu."
    if p.wl_status == "brak":
        big = p.currency == "PLN" and p.gross > WL_THRESHOLD
        return ("Konta z faktury NIE MA na białej liście sprzedawcy." +
                (f" Przy płatności powyżej {WL_THRESHOLD:,} zł: brak kosztu podatkowego i odpowiedzialność solidarna za VAT. "
                 "Zapłać na konto z wykazu albo zgłoś ZAW-NR do urzędu w ciągu 7 dni od przelewu.".replace(",", " ")
                 if big else " Zapłać na konto z wykazu."))
    return ""
