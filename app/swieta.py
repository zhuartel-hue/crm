"""Kalendarz pracy w Polsce: swieta ustawowe, dni robocze i wymiar czasu pracy (modul "pracownicy").

Zrodla (sprawdzone 4.12.2026):
- ustawa z 18 stycznia 1951 r. o dniach wolnych od pracy; Wigilia (24 grudnia) wolna od 1 lutego 2025 r.
  (Dz.U. 2024 poz. 1965, art. 1: "ka) 24 grudnia – Wigilia Bozego Narodzenia"),
- Kodeks pracy art. 130: wymiar czasu pracy = 8 godzin x dni od poniedzialku do piatku, pomniejszony o 8 godzin
  za kazde swieto "przypadajace w innym dniu niz niedziela". Swieto w sobote daje wiec dodatkowy dzien wolny,
  swieto w niedziele nie.

Liczymy w kodzie (bez tabeli): swieta ruchome z daty Wielkanocy (algorytm gregorianski).
"""
from __future__ import annotations

import datetime as dt
from functools import lru_cache

WIGILIA_FROM = 2025  # Wigilia dniem wolnym od 2025 r.


def easter(year: int) -> dt.date:
    """Niedziela Wielkanocna (anonimowy algorytm gregorianski)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7  # noqa: E741
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return dt.date(year, month, day + 1)


@lru_cache(maxsize=64)
def _holidays(year: int) -> tuple[tuple[dt.date, str], ...]:
    e = easter(year)
    days = [
        (dt.date(year, 1, 1), "Nowy Rok"),
        (dt.date(year, 1, 6), "Trzech Króli"),
        (e, "Wielkanoc"),
        (e + dt.timedelta(days=1), "Poniedziałek Wielkanocny"),
        (dt.date(year, 5, 1), "Święto Pracy"),
        (dt.date(year, 5, 3), "Święto Konstytucji 3 Maja"),
        (e + dt.timedelta(days=49), "Zielone Świątki"),
        (e + dt.timedelta(days=60), "Boże Ciało"),
        (dt.date(year, 8, 15), "Wniebowzięcie NMP"),
        (dt.date(year, 11, 1), "Wszystkich Świętych"),
        (dt.date(year, 11, 11), "Święto Niepodległości"),
        (dt.date(year, 12, 25), "Boże Narodzenie (1. dzień)"),
        (dt.date(year, 12, 26), "Boże Narodzenie (2. dzień)"),
    ]
    if year >= WIGILIA_FROM:
        days.append((dt.date(year, 12, 24), "Wigilia"))
    return tuple(sorted(days))


def holidays(year: int) -> dict[dt.date, str]:
    """Swieta ustawowe roku: {data: nazwa}."""
    return dict(_holidays(year))


def holiday_name(d: dt.date) -> str:
    return holidays(d.year).get(d, "")


def is_workday(d: dt.date) -> bool:
    """Dzien roboczy w podstawowym systemie: poniedzialek-piatek, ktory nie jest swietem."""
    return d.weekday() < 5 and d not in holidays(d.year)


def days(start: dt.date, end: dt.date):
    d = start
    while d <= end:
        yield d
        d += dt.timedelta(days=1)


def workdays_between(start: dt.date, end: dt.date) -> int:
    """Liczba dni roboczych od start do end wlacznie (0, gdy end < start)."""
    return sum(1 for d in days(start, end) if is_workday(d)) if end >= start else 0


def month_bounds(year: int, month: int) -> tuple[dt.date, dt.date]:
    first = dt.date(year, month, 1)
    nxt = dt.date(year + (month == 12), month % 12 + 1, 1)
    return first, nxt - dt.timedelta(days=1)


def month_norm(year: int, month: int, daily_minutes: int = 480) -> dict:
    """Wymiar czasu pracy w miesiacu (okres rozliczeniowy 1 miesiac, podstawowy system).

    workdays = dni robocze; minutes = norma dobowa x (dni pn-pt) - norma dobowa x swieta w pn-sob (art. 130 KP).
    saturday_holidays = swieta w sobote, za ktore pracodawca wyznacza inny dzien wolny."""
    first, last = month_bounds(year, month)
    weekdays = sum(1 for d in days(first, last) if d.weekday() < 5)
    hol = holidays(year)
    reducing = [d for d in hol if first <= d <= last and d.weekday() < 6]
    sat = [d for d in sorted(hol) if first <= d <= last and d.weekday() == 5]
    minutes = max(0, (weekdays - len(reducing)) * daily_minutes)
    return {"workdays": workdays_between(first, last), "minutes": minutes, "saturday_holidays": sat,
            "holidays": [(d, hol[d]) for d in sorted(hol) if first <= d <= last]}
