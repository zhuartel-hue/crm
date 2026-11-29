"""Motywy kolorystyczne programu: ustawienie kazdego uzytkownika (nie firmy).

Zapis w app_settings pod kluczem "theme:<user_id>" (bez migracji). Kolory sa w static/app.css
jako zmienne CSS pod :root[data-theme=...]. "auto" = bez atrybutu, czyli jasny albo ciemny jak w systemie.
Dokumenty PDF i wydruki maja zawsze wlasne, jasne kolory i nie zaleza od motywu.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from .models import AppSetting

# klucz -> (nazwa, opis, kolory podgladu: tlo, karta, akcent, tekst, kolor paska telefonu)
THEMES: dict[str, tuple[str, str, tuple[str, str, str, str], str]] = {
    "auto": ("Automatyczny", "Jasny w dzień, ciemny gdy telefon lub komputer ma tryb ciemny.",
             ("#f4f6fa", "#121826", "#2563eb", "#111827"), "#0f172a"),
    "jasny": ("Jasny", "Białe karty, jasne tło. Najlepszy w biurze i na słońcu.",
              ("#f4f6fa", "#ffffff", "#2563eb", "#111827"), "#f4f6fa"),
    "szary": ("Szary", "Miękki, przygaszony jasny. Mniej męczy oczy przy długiej pracy.",
              ("#e9ebef", "#f6f7f9", "#4c5fd5", "#1f2933"), "#e2e5ea"),
    "ciemny": ("Ciemny", "Grafitowy, ciemne tło i jasne litery. Dobry wieczorem.",
               ("#0b0f17", "#121826", "#6d9bff", "#e5e7eb"), "#0b0f17"),
    "granat": ("Granatowy", "Ciemny niebieski z turkusowymi przyciskami.",
               ("#0b1a33", "#11264a", "#38bdf8", "#e6edf7"), "#0b1a33"),
}
DEFAULT = "auto"


def _key(user_id: int) -> str:
    return f"theme:{int(user_id)}"


def get(db: Session, user_id: int | None) -> str:
    if not user_id:
        return DEFAULT
    row = db.get(AppSetting, _key(user_id))
    v = (row.value if row else "") or DEFAULT
    return v if v in THEMES else DEFAULT


def save(db: Session, user_id: int, theme: str) -> str:
    if theme not in THEMES:
        raise ValueError("Nieznany motyw.")
    row = db.get(AppSetting, _key(user_id)) or AppSetting(key=_key(user_id))
    row.value = theme
    db.add(row)
    return theme


def for_request(request, db: Session) -> str:
    """Motyw zalogowanej osoby; zapamietany w sesji, zeby nie czytac bazy przy kazdej stronie."""
    t = request.session.get("theme")
    if t in THEMES:
        return t
    t = get(db, request.session.get("user_id"))
    if request.session.get("user_id"):
        request.session["theme"] = t
    return t
