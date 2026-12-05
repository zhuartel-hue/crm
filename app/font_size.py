"""Wielkosc liter w programie: ustawienie kazdego uzytkownika (nie firmy), jak motyw kolorow.

Zapis w app_settings pod kluczem "font:<user_id>" (bez migracji). W static/app.css kazdy rozmiar
liter jest zapisany jako calc(Npx*var(--fs,1)); wybrany stopien ustawia --fs przez atrybut
<html data-font=...>. Odstepy, ikony i szerokosci kolumn zostaja bez zmian, wiec uklad stron sie
nie rozjezdza: dluzszy tekst w tabelach dalej konczy sie "…". "standard" = bez atrybutu, czyli
dokladnie tak jak przed ta funkcja. Dokumenty PDF, wydruki i maile do klientow nie zaleza od tego.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from .models import AppSetting

# klucz -> (nazwa, opis, mnoznik)
SIZES: dict[str, tuple[str, str, float]] = {
    "standard": ("Standardowa", "Jak dotąd. Najwięcej informacji na ekranie.", 1.0),
    "wieksza": ("Większa", "Litery o około 15% większe.", 1.15),
    "najwieksza": ("Największa", "Litery o około 30% większe. Dla najwygodniejszego czytania.", 1.3),
}
DEFAULT = "standard"


def _key(user_id: int) -> str:
    return f"font:{int(user_id)}"


def get(db: Session, user_id: int | None) -> str:
    if not user_id:
        return DEFAULT
    row = db.get(AppSetting, _key(user_id))
    v = (row.value if row else "") or DEFAULT
    return v if v in SIZES else DEFAULT


def save(db: Session, user_id: int, size: str) -> str:
    if size not in SIZES:
        raise ValueError("Nieznana wielkość liter.")
    row = db.get(AppSetting, _key(user_id)) or AppSetting(key=_key(user_id))
    row.value = size
    db.add(row)
    return size


def for_request(request, db: Session) -> str:
    """Wielkosc liter zalogowanej osoby; zapamietana w sesji, zeby nie czytac bazy przy kazdej stronie."""
    v = request.session.get("font")
    if v in SIZES:
        return v
    v = get(db, request.session.get("user_id"))
    if request.session.get("user_id"):
        request.session["font"] = v
    return v
