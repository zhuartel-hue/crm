"""Wgranie ujednoliconych opisow produktow Margot (company_id=1) i cofniecie.

Uruchomienie w kontenerze aplikacji (crm-app-1), plik JSON obok:
  python wgraj-opisy.py zmiana-opisow-margot.json --proba     # tylko sprawdza, nic nie zapisuje
  python wgraj-opisy.py zmiana-opisow-margot.json --wgraj     # zapisuje nowe opisy
  python wgraj-opisy.py zmiana-opisow-margot.json --cofnij    # przywraca stare opisy

Zasada bezpieczenstwa: wiersz zmienia sie tylko wtedy, gdy obecny opis w bazie jest dokladnie taki,
jak w pliku (przy --wgraj: stary; przy --cofnij: nowy). Inaczej wiersz jest pomijany i wypisany.
Wszystko w jednej transakcji: albo cala zmiana, albo nic.
"""
import json
import sys

sys.path.insert(0, "/srv")
from sqlalchemy import select  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.models import Product  # noqa: E402


def main() -> int:
    if len(sys.argv) != 3 or sys.argv[2] not in ("--proba", "--wgraj", "--cofnij"):
        print(__doc__)
        return 2
    data = json.load(open(sys.argv[1], encoding="utf-8"))
    company_id, mode = data["company_id"], sys.argv[2]
    rows = {r["id"]: r for r in data["rows"]}
    db = SessionLocal()
    try:
        products = {p.id: p for p in db.scalars(select(Product).where(
            Product.company_id == company_id, Product.id.in_(list(rows))))}
        ok, skipped = 0, []
        for pid, r in rows.items():
            p = products.get(pid)
            expect, target = (r["new"], r["old"]) if mode == "--cofnij" else (r["old"], r["new"])
            if p is None:
                skipped.append((pid, "brak produktu w tej firmie"))
            elif (p.description or "") == target:
                ok += 1  # juz zrobione
            elif (p.description or "") != expect:
                skipped.append((pid, "opis zmieniony w miedzyczasie – pomijam"))
            else:
                ok += 1
                if mode != "--proba":
                    p.description = target
        print(f"tryb {mode}: do zmiany/zgodne {ok}, pominiete {len(skipped)} z {len(rows)}")
        for pid, why in skipped:
            print(f"  pominiety {pid} {rows[pid]['name']}: {why}")
        if mode == "--proba":
            db.rollback()
        else:
            db.commit()
            print("zapisane")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
