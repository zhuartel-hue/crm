"""Przelaczniki funkcji per organizacja (feature flags).

Wszyscy klienci korzystaja z tego samego programu, ale nowa funkcja moze najpierw dzialac tylko w
wybranych organizacjach (np. Margot i ARI), a dopiero po sprawdzeniu u wszystkich. Ustawienia firmy
(logo, numeracja, szablony, statusy) zawsze byly i sa osobne dla kazdej firmy.

Etapy funkcji:
- "beta": wlaczona tylko organizacjom, ktore maja jej klucz w Organisation.features,
- "all": wlaczona wszystkim (klucz w Organisation.features nie ma juz znaczenia),
- "off": wylaczona wszystkim (np. awaryjnie).
Nowa funkcja: dopisz ja do FEATURES ze stage="beta", w kodzie/szablonie sprawdzaj enabled()/feature(),
po sprawdzeniu zmien stage na "all", a gdy jest u wszystkich - usun przelacznik z kodu.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from .models import Organisation


@dataclass(frozen=True)
class Feature:
    label: str
    stage: str  # beta / all / off


FEATURES: dict[str, Feature] = {
    # Przyklad i test mechanizmu; prawdziwe funkcje dopisujemy tu przy ich budowie.
    "dwuetapowe_wymuszone": Feature("Wymuszona weryfikacja dwuetapowa dla właściciela i księgowości", "beta"),
    "asystent_ai": Feature("Asystent AI (okienko Pomoc ze zrzutami ekranu)", "beta"),
    "czytnik_kodow": Feature("Czytnik kodów kreskowych na fakturze, WZ, zamówieniu i ofercie", "beta"),
    "powiadomienia": Feature("Powiadomienia push na telefon i komputer (app/notify.py)", "all"),
}


def org_keys(org: Organisation | None) -> set[str]:
    return {k.strip() for k in (org.features or "").split(",") if k.strip()} if org else set()


def enabled(org: Organisation | None, key: str) -> bool:
    f = FEATURES.get(key)
    if f is None or f.stage == "off":
        return False
    return f.stage == "all" or key in org_keys(org)


def set_enabled(db: Session, org: Organisation, key: str, on: bool) -> None:
    if key not in FEATURES:
        raise ValueError(f"Nieznana funkcja: {key}")
    keys = org_keys(org)
    keys.add(key) if on else keys.discard(key)
    org.features = ",".join(sorted(keys))


def _cli(argv: list[str]) -> int:
    """python -m app.features wlacz|wylacz <klucz> <id organizacji|wszystkie> - przelacznik funkcji."""
    from sqlalchemy import select

    from .db import SessionLocal

    if len(argv) != 3 or argv[0] not in ("wlacz", "wylacz") or argv[1] not in FEATURES:
        print(_cli.__doc__)
        print("Klucze: " + ", ".join(FEATURES))
        return 2
    with SessionLocal() as db:
        q = select(Organisation)
        if argv[2] != "wszystkie":
            q = q.where(Organisation.id == int(argv[2]))
        for org in db.scalars(q).all():
            set_enabled(db, org, argv[1], argv[0] == "wlacz")
            print(f"{org.id} {org.name}: {argv[1]} {'włączony' if argv[0] == 'wlacz' else 'wyłączony'}")
        db.commit()
    return 0


if __name__ == "__main__":
    import sys

    raise SystemExit(_cli(sys.argv[1:]))
