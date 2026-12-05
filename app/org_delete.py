"""Calkowite usuniecie organizacji zalozonej przez samodzielna rejestracje (np. firma testowa).

Kolejnosc i zakres liczymy z kluczy obcych w modelach, wiec nowa tabela z company_id / organisation_id
(albo podrzedna przez klucz obcy) jest usuwana automatycznie, bez dopisywania jej tutaj. Pliki (zalaczniki,
zdjecia, logo) leza w bazie, wiec znikaja razem z wierszami.

Zabezpieczenia: tylko organizacje z rejestracji (jest Signup z ich id), nigdy plan wewnetrzny ani organizacja
operatora; przed usunieciem sprawdzamy, czy zaden usuwany wiersz nie nalezy do firmy innej organizacji.
"""
from __future__ import annotations

from sqlalchemy import Table, delete, false, func, or_, select
from sqlalchemy.orm import Session

from . import features, tenancy
from .db import Base
from .models import Company, Organisation, Signup


def can_delete(db: Session, org: Organisation, operator_org_id: int | None) -> str | None:
    """None = mozna usunac, inaczej powod odmowy."""
    if org.plan == features.INTERNAL:
        return "Organizacji z planem wewnętrznym nie można usunąć."
    if operator_org_id is not None and org.id == operator_org_id:
        return "Nie można usunąć własnej organizacji."
    if db.scalar(select(Signup.id).where(Signup.organisation_id == org.id).limit(1)) is None:
        return "Usunąć można tylko firmę założoną przez rejestrację na stronie."
    return None


def _conditions(org_id: int, company_ids: list[int]) -> dict[Table, object]:
    """Dla kazdej tabeli warunek "wiersz nalezy do usuwanej organizacji" (albo brak tabeli = nie ruszamy)."""
    conds: dict[Table, object] = {}
    for t in Base.metadata.sorted_tables:  # rodzice przed dziecmi
        parts = []
        if t.name == "organisations":
            parts.append(t.c.id == org_id)
        if t.name == "companies":
            parts.append(t.c.organisation_id == org_id)
        if "company_id" in t.c and t.name != "companies":
            parts.append(t.c.company_id.in_(company_ids) if company_ids else false())
        if "organisation_id" in t.c and t.name != "organisations":
            parts.append(t.c.organisation_id == org_id)
        for fk in t.foreign_keys:
            parent = fk.column.table
            if parent is t or parent not in conds:
                continue
            parts.append(fk.parent.in_(select(fk.column).where(conds[parent])))
        if parts:
            conds[t] = or_(*parts)
    return conds


def plan(db: Session, org_id: int) -> tuple[dict[str, int], str | None]:
    """Ile wierszy w ktorej tabeli zostanie usunietych i ewentualny konflikt z inna organizacja."""
    with tenancy.scope(None):
        company_ids = list(db.scalars(select(Company.id).where(Company.organisation_id == org_id)))
        counts, conflict = {}, None
        for t, cond in _conditions(org_id, company_ids).items():
            n = db.execute(select(func.count()).select_from(t).where(cond)).scalar()
            if n:
                counts[t.name] = n
            if "company_id" in t.c and t.name != "companies" and company_ids:
                foreign = db.execute(select(func.count()).select_from(t).where(
                    cond, t.c.company_id.is_not(None), t.c.company_id.not_in(company_ids))).scalar()
                if foreign:
                    conflict = f"{t.name}: {foreign} wierszy innej organizacji powiązanych z tą firmą"
        return counts, conflict


def delete_org(db: Session, org_id: int) -> dict[str, int]:
    """Usuwa organizacje ze wszystkimi danymi. Wywolujacy sprawdza can_delete() i robi commit."""
    counts, conflict = plan(db, org_id)
    if conflict:
        raise ValueError("Przerwano, nic nie usunięto: " + conflict)
    with tenancy.scope(None):
        company_ids = list(db.scalars(select(Company.id).where(Company.organisation_id == org_id)))
        conds = _conditions(org_id, company_ids)
        # Warunki dzieci odwoluja sie do rodzicow, wiec najpierw ustalamy id do usuniecia, potem kasujemy
        # od dzieci do rodzicow (klucze obce nie blokuja).
        ids = {}
        for t, cond in conds.items():
            pk = list(t.primary_key.columns)
            if len(pk) == 1:
                ids[t] = (pk[0], list(db.execute(select(pk[0]).where(cond)).scalars()))
        for t in reversed(list(conds)):
            if t in ids:
                col, rows = ids[t]
                selfref = [fk.parent for fk in t.foreign_keys if fk.column.table is t]
                for i in range(0, len(rows), 500):
                    if selfref:  # np. korekta -> faktura: najpierw zrywamy powiazania w tej tabeli
                        db.execute(t.update().where(col.in_(rows[i:i + 500])).values({c.name: None for c in selfref}))
                for i in range(0, len(rows), 500):
                    db.execute(delete(t).where(col.in_(rows[i:i + 500])))
            else:
                db.execute(delete(t).where(conds[t]))
    return counts
