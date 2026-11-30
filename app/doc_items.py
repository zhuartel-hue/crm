"""Pozycje dokumentow (oferta, zamowienie, WZ): kolumny widoczne w tabeli pozycji wybiera kazdy uzytkownik.

Nazwa i ilosc sa zawsze. Reszte (Lp., jednostka, cena netto, cena brutto, stawka VAT, wartosc netto, kwota VAT, wartosc brutto)
mozna wlaczyc albo schowac. Wybor jest zapisany per uzytkownik i firma w app_settings (bez migracji).
Schowana kolumna dalej wysyla swoje pole (np. stawka VAT 23), wiec zapis dokumentu dziala tak samo.
"""
from __future__ import annotations

import json

from sqlalchemy.orm import Session

from .models import AppSetting

COLUMNS = {
    "lp": "Lp.",
    "unit": "Jednostka",
    "price": "Cena netto",
    "pgross": "Cena brutto",
    "rate": "Stawka VAT",
    "net": "Wartość netto",
    "vat": "Kwota VAT",
    "gross": "Wartość brutto",
}
DEFAULT = ["lp", "unit", "price", "pgross", "rate", "gross"]


def _key(company_id: int, user: str) -> str:
    return f"poz:{company_id}:{user}"[:60]


def clean(cols) -> list[str]:
    if not isinstance(cols, list):
        return list(DEFAULT)
    return [k for k in COLUMNS if k in cols]


def load(db: Session, company_id: int, user: str) -> list[str]:
    row = db.get(AppSetting, _key(company_id, user))
    if row is None:
        return list(DEFAULT)
    try:
        data = json.loads(row.value)
    except ValueError:
        return list(DEFAULT)
    if isinstance(data, dict):
        return clean(data.get("cols"))
    # Zapis sprzed 2026-11-30 (sama lista): byla jedna kolumna "Cena"; kto ja mial, widzi teraz netto i brutto.
    cols = clean(data)
    if "price" in cols and "pgross" not in cols:
        cols.insert(cols.index("price") + 1, "pgross")
    return clean(cols)


def save(db: Session, company_id: int, user: str, cols) -> list[str]:
    cols = clean(cols)
    key = _key(company_id, user)
    row = db.get(AppSetting, key) or AppSetting(key=key)
    row.value = json.dumps({"v": 2, "cols": cols})
    db.add(row)
    return cols


def item_lists(form) -> list[list[str]]:
    """Pola pozycji z formularza w kolejnosci set_items: nazwy, ilosci, jednostki, produkty, ceny, stawki."""
    return [form.getlist(k) for k in ("item_name", "item_qty", "item_unit", "item_product", "item_price", "item_rate")]
