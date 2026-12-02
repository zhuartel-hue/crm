"""Wspolne ponawianie zapytan do serwisow zewnetrznych (KSeF, bank, sklepy, kurierzy).

Zasada (wlasciciel, 2.12.2026): integracje maja dzialac u klientow bez przestojow. Serwis, ktory odmawia z powodu
limitu (HTTP 429) albo chwilowo nie dziala (502/503/504), dostaje kolejna probe po czasie z naglowka Retry-After
albo po rosnacej przerwie. Zapytania zmieniajace dane (POST, PUT, PATCH, DELETE) ponawiamy tylko po 429, bo wtedy
serwis na pewno ich nie wykonal; po 5xx moglby je wykonac dwa razy.
"""
from __future__ import annotations

import time
from collections.abc import Callable

import httpx

RETRIES = 5
MAX_WAIT = 30.0  # przy retries=2 (formularze) najdluzej ok. 1 min
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
RETRY_ANY = {429}
RETRY_SAFE = {502, 503, 504}


def retry_after(r: httpx.Response, attempt: int) -> float:
    """Ile czekac: Retry-After w sekundach, inaczej 1, 2, 4, 8... s; najwyzej MAX_WAIT."""
    try:
        v = float(r.headers.get("Retry-After") or 0)
    except ValueError:
        v = 0
    if v <= 0:
        v = float(2 ** attempt)
    return min(max(v, 0.5), MAX_WAIT)


def should_retry(method: str, status: int) -> bool:
    return status in RETRY_ANY or (method.upper() in SAFE_METHODS and status in RETRY_SAFE)


def send(method: str, do: Callable[[], httpx.Response], *, retries: int = RETRIES,
         sleep: Callable[[float], None] = time.sleep) -> httpx.Response:
    """Wykonuje do() i ponawia wedlug zasad wyzej. Zwraca ostatnia odpowiedz (takze bledna)."""
    for attempt in range(retries + 1):
        r = do()
        if attempt == retries or not should_retry(method, r.status_code):
            return r
        sleep(retry_after(r, attempt))
    return r
