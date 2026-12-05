"""Odczyt danych z Firmao przez API na serwerze Sygnavo (przeniesienie danych klienta; tylko zapytania GET).

To samo co tools/firmao_export.py (uruchamiany wczesniej na komputerze wlasciciela), ale w zadaniu w tle.
Dokumentacja: https://firmao.pl/wp-content/uploads/2026/05/API-Documentation_EN.pdf
- adres: https://system.firmao.pl/{OrganizationID}/svc/v1/{obiekt}, logowanie Basic (login i haslo API),
- do 60 zapytan na minute i 5 naraz (tu jedno naraz, co 1,1 s), 429 = czekamy,
- odpowiedz {"date": [...], "totalSize": N} (totalSize -1 = sa kolejne strony).
"""
from __future__ import annotations

import time
from urllib.parse import quote, urlparse

import httpx

# Obiekty potrzebne do pelnego przeniesienia (app/firmao_archive.import_all). Bez maili i polaczen telefonicznych.
OBJECTS = ["customers", "contacts", "products", "transactions", "transactionentries", "storagedocs", "offers",
           "salesnotes", "tasks", "agreements", "resources"]
PAGE = 100


class FirmaoError(Exception):
    pass


def org_id(text: str) -> str:
    """Identyfikator organizacji: sam identyfikator albo caly adres z przegladarki (system.firmao.pl/<org>/...)."""
    text = (text or "").strip().strip("/")
    if text.startswith("http") or "firmao.pl" in text:
        path = urlparse(text if text.startswith("http") else "https://" + text).path
        text = path.strip("/").split("/")[0] if path.strip("/") else ""
    return text


class Client:
    def __init__(self, org: str, login: str, password: str, http: httpx.Client | None = None, pause: float = 1.1):
        org = org_id(org)
        if not org or not login.strip() or not password:
            raise ValueError("Wpisz identyfikator firmy, login i hasło API z Firmao.")
        self.base = f"https://system.firmao.pl/{quote(org)}/svc/v1/"
        self.auth = (login.strip(), password)
        self.http = http or httpx.Client(timeout=httpx.Timeout(60, connect=15))
        self.pause, self.last, self.calls = pause, 0.0, 0

    def get(self, endpoint: str, params: dict, attempts: int = 6) -> dict:
        for attempt in range(attempts):
            wait = self.pause - (time.monotonic() - self.last)
            if wait > 0:
                time.sleep(wait)
            self.last = time.monotonic()
            self.calls += 1
            try:
                r = self.http.get(self.base + endpoint, params=params, auth=self.auth,
                                  headers={"Accept": "application/json", "User-Agent": "Sygnavo/1.0"})
            except httpx.HTTPError:
                if attempt + 1 < attempts:
                    time.sleep(min(30, 5 * (attempt + 1)) if self.pause else 0)
                continue
            if r.status_code in (401, 403):
                raise FirmaoError("Firmao nie przyjęło loginu albo hasła API. Sprawdź oba (Ustawienia firmy → "
                                  "Integracje → API w Firmao) i spróbuj ponownie.")
            if r.status_code == 404:
                raise FirmaoError("Firmao nie zna takiego identyfikatora firmy. Skopiuj go z adresu strony "
                                  "po zalogowaniu do Firmao.")
            if r.status_code == 429 or r.status_code >= 500:
                if attempt + 1 < attempts:
                    time.sleep(min(60, 5 * (attempt + 1)) if self.pause else 0)
                continue
            if r.status_code >= 400:
                raise FirmaoError(f"Firmao odpowiedziało błędem HTTP {r.status_code}.")
            try:
                return r.json() or {}
            except ValueError:
                raise FirmaoError("Firmao zwróciło odpowiedź, której nie da się odczytać.") from None
        raise FirmaoError("Nie udało się połączyć z Firmao. Spróbuj ponownie za chwilę.")

    def check(self) -> int:
        # sprawdzenie przy zleceniu: jedna proba, klient czeka na odpowiedz strony
        d = self.get("customers", {"start": 0, "limit": 1, "dataFormat": "MEDIUM"}, attempts=1)
        return d.get("totalSize", 0)

    def all(self, endpoint: str, progress=lambda ep, n: None) -> list:
        rows, start = [], 0
        while True:
            data = self.get(endpoint, {"start": start, "limit": PAGE, "sort": "id", "dir": "ASC",
                                       "dataFormat": "MEDIUM"})
            page = data.get("date")
            if page is None:
                page = data.get("data") or []
            rows.extend(page)
            total = data.get("totalSize", -1)
            progress(endpoint, len(rows))
            if len(page) < PAGE or (isinstance(total, int) and total >= 0 and len(rows) >= total):
                return rows
            start += len(page)
