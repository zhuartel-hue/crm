"""Przeniesienie danych z iFirma.pl do Sygnavo (tylko w jedna strone: w iFirma niczego nie zmieniamy).

Dokumentacja API iFirma (sprawdzona 5.12.2026):
- naglowek: https://api.ifirma.pl/naglowek-autoryzacji/  "IAPIS user=<login>, hmac-sha1=<hash>",
  hash = HMAC-SHA1(klucz w postaci szesnastkowej, url bez parametrow + login + nazwa klucza + tresc zadania)
- lista faktur: https://api.ifirma.pl/lista-faktur/  GET /iapi/faktury.json?dataOd&dataDo&strona&iloscNaStronie
  (bez dataDo: 30 dni od dataOd), klucz "faktura", pola m.in. FakturaId, PelnyNumer, Rodzaj, Brutto, Zaplacono,
  TerminPlatnosci, IdentyfikatorKontrahenta, NIPKontrahenta, KsefNumer, CzySzkic; bez pozycji
- kontrahent: https://api.ifirma.pl/pobieranie-danych-kontrahenta/  GET /iapi/kontrahenci/id/{IDENTYFIKATOR}.json
- faktura krajowa: GET /iapi/fakturakraj/{id}.json (ksztalt odpowiedzi nie jest opisany w dokumentacji)
Pozycje faktur z 2026 r. bierzemy z KSeF (app/ksef/sales.py), laczac po numerze KSeF.
"""
from __future__ import annotations
from . import clock

import datetime as dt
import hashlib
import hmac
import logging
import re
import time
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import address as addr
from . import countries
from .models import Company, Contractor, Invoice, InvoiceItem

log = logging.getLogger("sygnavo.ifirma")
BASE = "https://www.ifirma.pl/iapi"
KEY_NAME = "faktura"
WINDOW_DAYS = 30  # API zwraca najwyzej 30 dni naraz (bez dataDo)
PAGE_SIZE = 100
ZERO = Decimal("0")
KEY_RE = re.compile(r"^[0-9A-Fa-f]{16,128}$")
# Rodzaj z listy faktur -> rodzaj w Sygnavo. Rachunki (nie-VAT-owcy) zapisujemy jako fakture bez VAT.
KINDS = {"prz_faktura_zal": "advance", "prz_faktura_kon": "final"}
# Pozycje pobieramy tylko tam, gdzie adres dokumentu jest w dokumentacji iFirma.
ITEM_PATHS = {"prz_faktura_kraj": "fakturakraj"}


class IfirmaError(Exception):
    pass


def check_key(key: str) -> str:
    key = re.sub(r"\s+", "", key or "")
    if not KEY_RE.fullmatch(key) or len(key) % 2:
        raise ValueError("Klucz z iFirma to ciąg cyfr i liter A–F (bez spacji). Skopiuj go jeszcze raz.")
    return key


class Client:
    def __init__(self, login: str, key: str, http: httpx.Client | None = None, attempts: int = 3):
        self.login, self.key, self.attempts = login.strip(), check_key(key), attempts
        self.http = http or httpx.Client(timeout=httpx.Timeout(60, connect=15))

    def auth(self, url: str, body: str = "") -> str:
        msg = (url.split("?")[0] + self.login + KEY_NAME + body).encode("utf-8")
        digest = hmac.new(bytes.fromhex(self.key), msg, hashlib.sha1).hexdigest()
        return f"IAPIS user={self.login}, hmac-sha1={digest}"

    def get(self, path: str, params: dict | None = None) -> dict:
        url = f"{BASE}/{path}"
        for attempt in range(self.attempts):
            try:
                r = self._get(url, params)
            except httpx.HTTPError:
                r = None
            if r is not None and r.status_code != 429 and r.status_code < 500:
                return self._parse(r)
            if attempt + 1 < self.attempts:
                time.sleep(5 * (attempt + 1))
        if r is None:
            raise IfirmaError("Nie udało się połączyć z iFirma. Spróbuj za chwilę.")
        return self._parse(r)

    def _get(self, url: str, params: dict | None):
        return self.http.get(url, params=params, headers={
            "Accept": "application/json", "Content-Type": "application/json; charset=UTF-8",
            "Authentication": self.auth(url)})

    @staticmethod
    def _parse(r: httpx.Response) -> dict:
        if r.status_code in (401, 403):
            raise IfirmaError("iFirma nie przyjęła loginu albo klucza „faktura”. Sprawdź oba i spróbuj ponownie.")
        if r.status_code >= 400:
            raise IfirmaError(f"iFirma odpowiedziała błędem HTTP {r.status_code}.")
        try:
            data = r.json()
        except ValueError:
            raise IfirmaError("iFirma zwróciła odpowiedź, której nie da się odczytać.") from None
        resp = data.get("response", data) if isinstance(data, dict) else {}
        kod = resp.get("Kod", 0) if isinstance(resp, dict) else 0
        if kod not in (0, "0", 208, "208"):  # 208 = brak wynikow
            raise IfirmaError(f"iFirma: {resp.get('Informacja') or 'błąd ' + str(kod)}")
        return resp

    def invoices(self, date_from: dt.date, date_to: dt.date, page: int) -> list[dict]:
        resp = self.get("faktury.json", {"dataOd": date_from.isoformat(), "dataDo": date_to.isoformat(),
                                         "strona": page, "iloscNaStronie": PAGE_SIZE})
        return resp.get("Wynik") or []

    def contractor(self, ident: str) -> dict | None:
        resp = self.get(f"kontrahenci/id/{quote(ident, safe='')}.json")
        w = resp.get("Wynik")
        if isinstance(w, list):
            w = w[0] if w else None
        return w or None

    def invoice_detail(self, path: str, invoice_id) -> dict:
        return self.get(f"{path}/{invoice_id}.json")


# --- zapis w Sygnavo ----------------------------------------------------------------------------------------------

def _dec(v) -> Decimal:
    try:
        return Decimal(str(v).replace(",", ".").replace(" ", "")) if v not in (None, "") else ZERO
    except InvalidOperation:
        return ZERO


def _date(v) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def _nip(v) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", str(v or ""))[:20]


def _country(v) -> str:
    v = (v or "").strip()
    if not v:
        return "PL"
    if len(v) == 2:
        return countries.norm(v)
    for code, name in countries.COUNTRIES.items():
        if name.lower() == v.lower():
            return code
    return "PL"


def upsert_contractor(db: Session, company: Company, ident: str, d: dict) -> Contractor:
    """Kontrahent z iFirma: najpierw po source_ref, potem po NIP, inaczej nowy. Istniejace dane w Sygnavo zostaja;
    puste pola uzupelniamy."""
    ref = f"ifirma:{ident}"[:120]
    nip = _nip(d.get("NIP"))
    c = db.scalar(select(Contractor).where(Contractor.company_id == company.id, Contractor.source_ref == ref))
    if c is None and nip:
        c = db.scalar(select(Contractor).where(Contractor.company_id == company.id, Contractor.nip == nip).limit(1))
    new = c is None
    if new:
        c = Contractor(company_id=company.id, name="", source_ref=ref)
        db.add(c)
    elif not c.source_ref:
        c.source_ref = ref
    name = " ".join(x for x in (d.get("Nazwa"), d.get("Nazwa2")) if x).strip() or ident
    corr = addr.join(d.get("AdresKorespondencyjnyUlica") or "", d.get("AdresKorespondencyjnyKodPocztowy") or "",
                     d.get("AdresKorespondencyjnyMiejscowosc") or "").replace("\n", ", ")
    vals = {"name": name[:300], "nip": nip, "street": (d.get("Ulica") or "")[:200],
            "postal_code": addr.norm_postal(d.get("KodPocztowy") or "")[:10], "city": (d.get("Miejscowosc") or "")[:100],
            "country": _country(d.get("Kraj")), "email": (d.get("Email") or "")[:200],
            "invoice_email": (d.get("EmailDlaFaktury") or "")[:300], "phone": (d.get("Telefon") or "")[:40],
            "phone2": (d.get("DrugiTelefon") or "")[:40], "website": (d.get("Www") or "")[:200],
            "bank_account": re.sub(r"\s+", "", d.get("NumerKonta") or "")[:40], "corr_address": corr[:300],
            "notes": d.get("Uwagi") or ""}
    for k, v in vals.items():
        if v and (new or not getattr(c, k)):
            setattr(c, k, v)
    if new:
        c.is_company = not bool(d.get("OsobaFizyczna"))
        c.customer_type = "SUPPLIER" if d.get("JestDostawca") and not d.get("JestOdbiorca") else "CUSTOMER"
    return c


def detail_items(detail: dict) -> tuple[list[InvoiceItem], bool]:
    """Pozycje z odpowiedzi GET faktury. Pola jak przy wystawianiu (https://api.ifirma.pl/wystawianie-faktury-
    sprzedaz%CC%87y-krajowej-towarow-i-uslug/): NazwaPelna, Ilosc, CenaJednostkowa, Jednostka, StawkaVat, TypStawkiVat.
    Ksztalt odpowiedzi GET nie jest opisany: gdy nie ma listy Pozycje, zwracamy pusta liste."""
    d = detail.get("Wynik", detail) if isinstance(detail, dict) else {}
    rows = d.get("Pozycje") if isinstance(d, dict) else None
    gross = str(d.get("LiczOd") or "").upper() == "BRT" if isinstance(d, dict) else False
    out = []
    for n, p in enumerate(rows or [], start=1):
        typ = str(p.get("TypStawkiVat") or "PRC").upper()
        pct = _dec(p.get("StawkaVat"))
        if pct and pct < 1:
            pct = pct * 100
        rate = {"ZW": "zw", "NP": "np"}.get(typ) or (str(int(pct)) if pct in (23, 8, 5, 0) else "23")
        qty, price = _dec(p.get("Ilosc")) or Decimal("1"), _dec(p.get("CenaJednostkowa"))
        value = (qty * price).quantize(Decimal("0.01"))
        mult = 1 + Decimal(rate) / 100 if rate.isdigit() else Decimal("1")
        net = (value / mult).quantize(Decimal("0.01")) if gross else value
        brutto = value if gross else (value * mult).quantize(Decimal("0.01"))
        out.append(InvoiceItem(position=n, name=(p.get("NazwaPelna") or "Pozycja")[:500], quantity=qty,
                               unit=(p.get("Jednostka") or "szt.")[:10], vat_rate=rate, unit_price=price,
                               net=net, vat=brutto - net, gross=brutto))
    return out, gross


def store_invoice(db: Session, company: Company, row: dict, contractor: Contractor | None, client: Client | None,
                  out: dict) -> None:
    """Faktura z listy iFirma. Gdy jest juz w Sygnavo (ten sam numer KSeF z pobrania z KSeF albo wczesniejsze
    przeniesienie), uzupelniamy platnosc, termin i kontrahenta. Inaczej zapisujemy nowa fakture archiwalna."""
    if str(row.get("CzySzkic") or "").lower() in ("1", "true", "tak"):
        out["drafts"] += 1
        return
    fid = row.get("FakturaId")
    ref = f"ifirma:{fid}"[:120]
    ksef = (row.get("KsefNumer") or "").strip()
    inv = db.scalar(select(Invoice).where(Invoice.company_id == company.id, Invoice.source_ref == ref))
    if inv is None and ksef:
        inv = db.scalar(select(Invoice).where(Invoice.company_id == company.id, Invoice.ksef_number == ksef))
    gross = _dec(row.get("Brutto"))
    paid = min(_dec(row.get("Zaplacono")), gross) if gross >= 0 else _dec(row.get("Zaplacono"))
    if inv is not None:
        inv.paid = paid
        inv.due_date = _date(row.get("TerminPlatnosci")) or inv.due_date
        if contractor is not None and inv.contractor_id is None:
            inv.contractor_id = contractor.id
        out["updated"] += 1
        return
    rodzaj = str(row.get("Rodzaj") or "")
    number = (row.get("PelnyNumer") or f"iFirma {fid}")[:60]
    if db.scalar(select(Invoice.id).where(Invoice.company_id == company.id, Invoice.number == number)):
        number = f"{number[:50]} (iFirma)"
    issue = _date(row.get("DataWystawienia")) or clock.today_local()
    inv = Invoice(company_id=company.id, kind=KINDS.get(rodzaj, "vat"), status="issued", number=number, seq=None,
                  issue_date=issue, sale_date=issue, due_date=_date(row.get("TerminPlatnosci")),
                  issue_place=company.issue_place or "", contractor_id=contractor.id if contractor else None,
                  buyer_name=(row.get("KontrahentNazwa") or (contractor.name if contractor else ""))[:300],
                  buyer_nip=_nip(row.get("NIPKontrahenta")),
                  buyer_address=addr.join(contractor.street, contractor.postal_code, contractor.city) if contractor else "",
                  ksef_status="accepted" if ksef else "external", ksef_number=ksef[:40],
                  ksef_env=company.ksef_env if ksef else "", source_ref=ref,
                  internal_notes=f"Przeniesiona z iFirma ({rodzaj or 'faktura'})." +
                  (f" Waluta: {row.get('Waluta')}." if (row.get("Waluta") or "PLN") != "PLN" else ""))
    items, prices_gross = [], True
    path = ITEM_PATHS.get(rodzaj)
    if client is not None and path:
        try:
            items, prices_gross = detail_items(client.invoice_detail(path, fid))
        except IfirmaError as e:
            log.warning("iFirma pozycje %s: %s", fid, e)
    inv.prices_gross = prices_gross
    if items:
        inv.items.extend(items)
        inv.total_net = sum((i.net for i in items), ZERO)
        inv.total_vat = sum((i.vat for i in items), ZERO)
    else:
        out["no_items"] += 1
        inv.total_net, inv.total_vat = gross, ZERO
    inv.total_gross = gross
    inv.paid = paid
    db.add(inv)
    out["added"] += 1


def run(db: Session, company: Company, client: Client, date_from: dt.date, progress=lambda text: None,
        today: dt.date | None = None) -> dict:
    """Wszystkie faktury z iFirma od date_from: kontrahenci (pelne dane) i faktury (platnosci, terminy)."""
    today = today or clock.today_local()
    out = {"added": 0, "updated": 0, "drafts": 0, "no_items": 0, "contractors": 0}
    cache: dict[str, Contractor | None] = {}
    start = date_from
    while start <= today:
        end = min(start + dt.timedelta(days=WINDOW_DAYS - 1), today)
        page = 1
        while True:
            rows = client.invoices(start, end, page)
            for row in rows:
                ident = str(row.get("IdentyfikatorKontrahenta") or "").strip()
                if ident and ident not in cache:
                    d = client.contractor(ident)
                    cache[ident] = upsert_contractor(db, company, ident, d) if d else None
                    if d:
                        out["contractors"] += 1
                store_invoice(db, company, row, cache.get(ident), client, out)
            db.flush()
            if len(rows) < PAGE_SIZE:
                break
            page += 1
        db.commit()
        progress(f"iFirma: faktury do {end.strftime('%d.%m.%Y')}, {out['added'] + out['updated']} przeniesionych")
        start = end + dt.timedelta(days=1)
    return out
