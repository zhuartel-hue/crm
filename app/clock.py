"""Czas w programie: jedna strefa dla uzytkownika, Europe/Warsaw (z czasem letnim i zimowym).

Serwer (kontener) dziala w UTC. Dlatego w kodzie aplikacji nie uzywamy naiwnego ``datetime.now()``
ani ``date.today()``: o polnocy i godzinie zegarowej decyduje Warszawa, nie serwer
(tests/test_clock.py pilnuje, zeby takie wywolania nie wrocily).

Co jest w jakiej strefie w bazie (stan 2026-12-04):
- ``created_at``/``updated_at`` i inne kolumny z ``server_default=func.now()`` oraz pola zapisywane przez
  ``now(dt.UTC)`` (logowanie, tokeny, synchronizacje integracji i banku, KSeF) sa w UTC bez strefy.
  Do pokazania uzytkownikowi przechodza przez ``to_local`` (filtr ``|lokalnie`` w szablonach).
- Pola, ktore uzytkownik wpisuje lub ktore program liczy "po ludzku" (termin zadania, data maila,
  zaplanowana wysylka, notatki, daty dokumentow) sa w czasie warszawskim bez strefy: ``now_local``.
"""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

WARSAW = ZoneInfo("Europe/Warsaw")


def _utc_now() -> dt.datetime:
    """Jedyne miejsce, ktore pyta system o czas (testy podmieniaja je, zeby sprawdzic polnoc i zmiane czasu)."""
    return dt.datetime.now(dt.UTC)


def now_local() -> dt.datetime:
    """Teraz w Warszawie, bez strefy (tak jak zapisujemy godziny wpisywane przez uzytkownika)."""
    return _utc_now().astimezone(WARSAW).replace(tzinfo=None)


def today_local() -> dt.date:
    """Dzisiejsza data w Warszawie (o polnocy w Warszawie, nie o polnocy UTC)."""
    return _utc_now().astimezone(WARSAW).date()


def now_utc() -> dt.datetime:
    """Teraz w UTC, bez strefy (do porownan z ``created_at`` i innymi polami zapisywanymi w UTC)."""
    return _utc_now().replace(tzinfo=None)


def to_local(value: dt.datetime | None) -> dt.datetime | None:
    """Godzina zapisana w UTC bez strefy -> czas warszawski bez strefy (do wyswietlenia)."""
    if value is None or not isinstance(value, dt.datetime):
        return value
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.UTC)
    return value.astimezone(WARSAW).replace(tzinfo=None)


def local_to_utc(value: dt.datetime) -> dt.datetime:
    """Czas warszawski bez strefy -> UTC bez strefy (np. polnoc w Warszawie do porownania z created_at)."""
    return value.replace(tzinfo=WARSAW).astimezone(dt.UTC).replace(tzinfo=None)
