"""Obsluga magazynu plikow z wiersza polecen (na serwerze w kontenerze aplikacji).

    python -m app.pliki stan          # ile plikow w bazie, ile w magazynie, zajetosc firm
    python -m app.pliki do-magazynu   # przenosi pliki z bazy do magazynu (partiami, z kontrola po zapisie)
    python -m app.pliki sprawdz       # czy kazdy plik z magazynu da sie pobrac i odszyfrowac
    python -m app.pliki sprzataj      # usuwa z magazynu obiekty bez wiersza w bazie (starsze niz doba)
    python -m app.pliki do-bazy       # wycofanie: pliki z magazynu z powrotem do bazy
"""
from __future__ import annotations

import sys

from sqlalchemy import func, or_, select

from . import storage, storage_usage
from .db import SessionLocal
from .models import Company


def stan(db) -> None:
    print("Magazyn:", "wlaczony" if storage.active() else "WYLACZONY (pliki w bazie)",
          f"przedrostek={storage.prefix()}" if storage.active() else "")
    for model in storage.file_models():
        in_db = db.scalar(select(func.count()).select_from(model).where(model.blob.is_not(None), model.storage_key == ""))
        in_s3 = db.scalar(select(func.count()).select_from(model).where(model.storage_key != ""))
        none = db.scalar(select(func.count()).select_from(model).where(model.blob.is_(None), or_(model.storage_key == "")))
        print(f"  {model.__tablename__:18} w bazie: {in_db:6}  w magazynie: {in_s3:6}  bez pliku: {none:6}")
    firms = db.execute(select(Company.id, Company.name)).all()
    per = storage_usage.by_company(db, [f.id for f in firms])
    for f in firms:
        print(f"  firma {f.id} {f.name[:40]:40} {storage_usage.human(sum(per[f.id].values()))}")


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "stan"
    from . import tenancy

    with SessionLocal() as db, tenancy.scope(None):
        if cmd == "stan":
            stan(db)
        elif cmd == "do-magazynu":
            print(storage.migrate_to_storage(db))
            stan(db)
        elif cmd == "do-bazy":
            print(storage.migrate_to_db(db))
            stan(db)
        elif cmd == "sprawdz":
            r = storage.verify(db)
            print(r)
            return 1 if r["bledy"] else 0
        elif cmd == "sprzataj":
            print("usunieto:", storage.sweep_orphans(db))
        else:
            print(__doc__)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
