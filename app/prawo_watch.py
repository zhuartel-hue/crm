"""Straz przepisow (wlasciciel 5.12.2026: "jak czesto bedziesz sprawdzal ustawowe dni wolne?").

Swieta liczy app/swieta.py wedlug art. 1 ustawy o dniach wolnych od pracy (Dz.U. 2025 poz. 296), a krwiodawstwo
wedlug art. 9 ustawy o publicznej sluzbie krwi. Program nie zmieni sie sam, gdy zmieni sie ustawa, wiec raz
w tygodniu pytamy wyszukiwarke aktow prawnych Sejmu (API ELI, api.sejm.gov.pl) o akty z tymi tytulami. Nowy akt
(nowelizacja albo nowy tekst jednolity) = mail do wlasciciela Sygnavo (owner_notify), zeby sprawdzic kod.
Pierwsze sprawdzenie zapisuje stan wyjsciowy; dla swiat znamy go z gory (stan na 5.12.2026).
"""
from __future__ import annotations

import json
import logging
from typing import Callable

from sqlalchemy.orm import Session

from . import clock
from .models import AppSetting

log = logging.getLogger(__name__)

KEY = "prawo_watch"
SEARCH = "https://api.sejm.gov.pl/eli/acts/search"

# klucz: (fraza w tytule, nazwa dla czlowieka, akty znane na 5.12.2026 albo None = zapisz przy pierwszym sprawdzeniu)
WATCH: dict[str, tuple[str, str, frozenset[str] | None]] = {
    "swieta": ("dniach wolnych od pracy", "dni wolne od pracy (święta)", frozenset({
        "DU/2025/296", "DU/2024/1965", "DU/2020/1920", "DU/2015/90", "DU/1973/160", "DU/1972/203",
        "DU/1960/297", "DU/1951/28"})),
    "krew": ("publicznej służbie krwi", "krwiodawstwo (dni wolne dla dawców)", None),
}


def _fetch(phrase: str) -> list[dict]:
    import httpx

    from . import net
    r = net.send("GET", lambda: httpx.get(SEARCH, params={"title": phrase, "limit": 200}, timeout=30.0,
                                         headers={"Accept": "application/json"}), retries=2)
    r.raise_for_status()
    return [{"eli": it.get("ELI", ""), "title": it.get("title", ""), "date": it.get("promulgation", "")}
            for it in r.json().get("items", []) if it.get("ELI")]


def _load(db: Session) -> dict:
    row = db.get(AppSetting, KEY)
    try:
        return json.loads(row.value) if row is not None else {}
    except ValueError:
        return {}


def check(db: Session, fetch: Callable[[str], list[dict]] | None = None) -> list[dict]:
    """Zwraca nowe akty (i wysyla o nich mail). Blad sieci: nic nie zmienia, wyjatek leci do zadania w tle."""
    from . import owner_notify

    fetch = fetch or _fetch
    data = _load(db)
    found = []
    for key, (phrase, name, known) in WATCH.items():
        items = fetch(phrase)
        seen = set(data.get(key, {}).get("acts", []))
        first = not seen
        if first:
            seen = set(known or ()) if known is not None else {it["eli"] for it in items}
        new = [it for it in items if it["eli"] not in seen]
        for it in new:
            it["watch"] = name
        found += new
        data[key] = {"acts": sorted(seen | {it["eli"] for it in items}), "checked": clock.today_local().isoformat()}
    if found:
        lines = "\n".join(f"- {it['watch']}: {it['title']} ({it['eli']}, ogłoszono {it['date']})\n"
                          f"  https://eli.gov.pl/eli/{it['eli']}/ogl" for it in found)
        owner_notify.queue(db, "awaria", "Sygnavo: nowy akt prawny do sprawdzenia (moduł Pracownicy)",
                           "Wyszukiwarka aktów Sejmu pokazuje nowy akt, który może zmienić zasady w module Pracownicy:\n\n"
                           f"{lines}\n\nSprawdź, czy trzeba poprawić app/swieta.py (lista świąt) albo zasady "
                           "krwiodawstwa w app/pracownicy.py. Do czasu poprawki program liczy po staremu.")
    row = db.get(AppSetting, KEY) or AppSetting(key=KEY)
    row.value = json.dumps(data, ensure_ascii=False)
    db.add(row)
    db.commit()
    return found


def status(db: Session) -> dict:
    """Kiedy ostatnio sprawdzono (do pokazania w ustawieniach modulu)."""
    data = _load(db)
    return {k: data.get(k, {}).get("checked") for k in WATCH}
