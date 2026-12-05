"""Izolacja organizacji sprawdzana na WSZYSTKICH adresach programu, nie tylko na wybranych.

Obca organizacja dostaje po jednym rekordzie w kazdej tabeli z danymi klienta, zawsze z id = OBCY_ID
i z tekstem TAJNE w polach tekstowych. Nasza organizacja nie ma zadnego rekordu o tym id, wiec:

- kazdy adres z parametrem (np. /faktury/{iid}/pdf) wywolany z OBCY_ID musi odpowiedziec bez tekstu
  TAJNE i bez bledu serwera (zwykle 404),
- po wywolaniu wszystkich adresow POST (usun, zapisz, wyslij...) dane obcej organizacji sa nietkniete,
- to samo przez REST API kluczem naszej organizacji.

Nowy adres lub nowa tabela sa sprawdzane automatycznie, bez dopisywania testu.
"""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal

import sqlalchemy as sa

OBCY_ID = 900001
MARK = "TAJNE"
# Tabele wspolne dla calego programu (nie dane klienta) albo zakladane osobno ponizej.
GLOBAL_TABLES = {"app_settings", "oauth_clients", "alembic_version", "organisations", "companies", "users"}
# Adresy, ktore celowo nie dotycza danych po id albo koncza sesje.
SKIP_PATHS = {"/logout", "/wyloguj"}
# Panel Sygnavo (operator platformy) z zalozenia widzi wszystkie organizacje. Zalogowany w testach "admin"
# jest operatorem, wiec tych adresow nie sprawdzamy jego kontem, tylko osobno kontem klienta:
# kazdy musi mu odpowiedziec 404 i niczego nie zmienic (test_operator_pages_closed_to_clients).
OPERATOR_PREFIX = "/operator"


def _value(col):
    t = col.type
    py = None
    try:
        py = t.python_type
    except NotImplementedError:
        pass
    if col.foreign_keys:
        return OBCY_ID
    if py is bool:
        return False
    if py is int:
        return 1
    if py is Decimal or py is float:
        return Decimal("1")
    if py is dt.datetime:
        return dt.datetime(2026, 1, 1, 12, 0)
    if py is dt.date:
        return dt.date(2026, 1, 1)
    if py is bytes:
        return b"TAJNE-BAJTY"
    if py is str:
        length = getattr(t, "length", None)
        return MARK if not length or length >= len(MARK) else MARK[:length]
    if py in (dict, list):
        return {}
    return None


def _seed_foreign_org(db) -> dict[str, int]:
    """Obca organizacja z rekordem w kazdej tabeli; zwraca liczbe rekordow per tabela (do porownania)."""
    from app import password as pw
    from app.db import Base
    from app.models import Company, Organisation, User

    db.add(Organisation(id=OBCY_ID, name="Obca TAJNE"))
    db.flush()
    db.add(Company(id=OBCY_ID, organisation_id=OBCY_ID, short_name="ObcaT", name="OBCA TAJNE", nip="1111111111"))
    db.flush()
    db.add(User(id=OBCY_ID, organisation_id=OBCY_ID, login="obcy-tajne", role="wlasciciel",
                password_hash=pw.hash_password("obce-haslo-123")))
    db.flush()
    conn = db.connection()
    for table in Base.metadata.sorted_tables:
        if table.name in GLOBAL_TABLES:
            continue
        row = {}
        for col in table.columns:
            if col.name == "id":
                row["id"] = OBCY_ID
                continue
            fk_self = any(fk.column.table is table for fk in col.foreign_keys)
            if fk_self:
                row[col.name] = None
                continue
            if col.name in ("company_id", "organisation_id"):
                row[col.name] = OBCY_ID
                continue
            if col.nullable and not col.foreign_keys and not isinstance(col.type, sa.String):
                continue
            if col.nullable and col.foreign_keys:
                # opcjonalne powiazania tez ustawiamy, zeby sciezki przez relacje byly sprawdzone
                pass
            v = _value(col)
            if v is not None:
                row[col.name] = v
        conn.execute(table.insert().values(**row))
    # Wpis dziennika BEZ firmy (company_id NULL), jak stare wpisy na produkcji: nie nalezy do nikogo,
    # wiec zaden klient nie moze go zobaczyc (wyciek 5.12.2026 w /dziennik).
    conn.execute(Base.metadata.tables["audit_log"].insert().values(
        id=OBCY_ID + 1, actor="obcy TAJNE", action="x.tajne", summary="TAJNE wpis bez firmy", company_id=None,
        entity="contractor", entity_id=1))
    db.commit()
    return _counts(db)


def _counts(db) -> dict[str, int]:
    from app.db import Base

    out = {}
    for table in Base.metadata.sorted_tables:
        if table.name in GLOBAL_TABLES - {"organisations", "companies", "users"}:
            continue
        idcol = table.c.get("id")
        if idcol is None:
            continue
        out[table.name] = db.execute(sa.select(sa.func.count()).select_from(table).where(idcol == OBCY_ID)).scalar()
    return out


def _snapshot(db) -> dict:
    """Wszystkie wartosci rekordow obcej organizacji, do sprawdzenia, ze nic sie nie zmienilo."""
    from app.db import Base

    out = {}
    for table in Base.metadata.sorted_tables:
        if table.name in ("app_settings", "oauth_clients"):
            continue
        idcol = table.c.get("id")
        if idcol is None:
            continue
        rows = db.execute(sa.select(table).where(idcol == OBCY_ID)).mappings().all()
        out[table.name] = [{k: v for k, v in r.items() if k not in ("updated_at", "last_login_at", "last_used_at")}
                           for r in rows]
    return out


def _all():
    from app.main import app
    from tests.trasy import all_routes

    return all_routes(app)


def _routes(method: str):
    seen = set()
    for t in _all():
        if (method in t.methods and "{" in t.path and t.path not in SKIP_PATHS and t.path not in seen
                and not t.path.startswith(OPERATOR_PREFIX)):
            if ":path}" in t.path:
                continue
            seen.add(t.path)
            yield t.path


def test_route_list_is_complete():
    """Testy izolacji widza KAZDY adres programu (FastAPI 0.165 schowal include_router w opakowaniu)."""
    from app.main import app
    from tests.trasy import all_routes, assert_complete

    assert_complete(app, all_routes(app))
    paths = {t.path for t in all_routes(app)}
    # adresy, ktore stary test po cichu pomijal (dodane przez include_router)
    for p in ("/api/v1/invoices/{invoice_id}", "/ustawienia/integracje/{iid}",
              "/operator/maile/szablon/{tid}", "/rejestracja/potwierdz/{token}"):
        assert p in paths, p


def _fill(path: str) -> str:
    return re.sub(r"\{[^}]+\}", str(OBCY_ID), path)


def test_foreign_ids_are_invisible_on_every_page(client, monkeypatch):
    from app import config
    from app.db import SessionLocal

    monkeypatch.setattr(config, "SIGNUP_OPEN", True)  # w testach rejestracja jest zamknieta (503)

    with SessionLocal() as db:
        _seed_foreign_org(db)
        before = _snapshot(db)
    leaks, errors = [], []
    for path in _routes("GET"):
        url = _fill(path)
        try:
            r = client.get(url, follow_redirects=False)
        except Exception as e:  # noqa: BLE001
            errors.append(f"GET {path}: {type(e).__name__}: {e}")
            continue
        if r.status_code >= 500:
            errors.append(f"GET {path}: {r.status_code}")
        elif MARK in r.text or b"TAJNE-BAJTY" in r.content:
            leaks.append(f"GET {path}: {r.status_code}")
    for path in _routes("POST"):
        url = _fill(path)
        try:
            r = client.post(url, data={}, follow_redirects=False)
        except Exception as e:  # noqa: BLE001
            errors.append(f"POST {path}: {type(e).__name__}: {e}")
            continue
        if r.status_code >= 500:
            errors.append(f"POST {path}: {r.status_code}")
        elif MARK in r.text:
            leaks.append(f"POST {path}: {r.status_code}")
    with SessionLocal() as db:
        after = _snapshot(db)
    changed = [t for t in before if before[t] != after.get(t)]
    assert not leaks, "Obce dane widoczne:\n" + "\n".join(leaks)
    assert not changed, "Obce dane zmienione lub usuniete: " + ", ".join(changed)
    assert not errors, "Bledy serwera:\n" + "\n".join(errors)


def test_foreign_ids_are_invisible_through_api(client):
    from app import auth
    from app.db import SessionLocal
    from app.models import User

    with SessionLocal() as db:
        _seed_foreign_org(db)
        before = _snapshot(db)
        admin = db.scalar(sa.select(User).where(User.login == "admin"))
        key = auth.create_api_key(db, "nasza", ["read", "write", "issue", "mail", "ksef"] , admin.organisation_id)
    h = {"Authorization": f"Bearer {key}"}
    leaks, errors = [], []
    for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        for path in _routes(method):
            if not path.startswith("/api/"):
                continue
            try:
                r = client.request(method, _fill(path), headers=h, json={})
            except Exception as e:  # noqa: BLE001
                errors.append(f"{method} {path}: {type(e).__name__}: {e}")
                continue
            if r.status_code >= 500:
                errors.append(f"{method} {path}: {r.status_code}")
            elif MARK in r.text:
                leaks.append(f"{method} {path}: {r.status_code}")
    with SessionLocal() as db:
        after = _snapshot(db)
    changed = [t for t in before if before[t] != after.get(t)]
    assert not leaks, "Obce dane widoczne przez API:\n" + "\n".join(leaks)
    assert not changed, "Obce dane zmienione przez API: " + ", ".join(changed)
    assert not errors, "Bledy serwera w API:\n" + "\n".join(errors)


def _mcp_args(schema: dict) -> dict:
    """Argumenty narzedzia MCP: kazde id = OBCY_ID, firma = obca firma."""
    out = {}
    for name, prop in (schema.get("properties") or {}).items():
        t = prop.get("type")
        if name == "company":
            out[name] = "ObcaT"
        elif t == "integer":
            out[name] = OBCY_ID
        elif t == "object":
            out[name] = _mcp_args(prop)
        elif t == "string":
            out[name] = str(OBCY_ID)
    return out


def test_foreign_ids_are_invisible_through_mcp(client):
    from app import auth
    from app.db import SessionLocal
    from app.mcp_server import TOOLS
    from app.models import User

    with SessionLocal() as db:
        _seed_foreign_org(db)
        before = _snapshot(db)
        admin = db.scalar(sa.select(User).where(User.login == "admin"))
        key = auth.create_api_key(db, "nasza", list(auth.SCOPES), admin.organisation_id)
    h = {"Authorization": f"Bearer {key}"}
    leaks, errors = [], []
    for i, tool in enumerate(TOOLS):
        for args in (_mcp_args(tool.schema), {"company": str(OBCY_ID), **_mcp_args(tool.schema)}):
            msg = {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": tool.name, "arguments": args}}
            r = client.post("/mcp", json=msg, headers=h)
            assert r.status_code != 401, "klucz API nie zadzialal"
            if r.status_code >= 500:
                errors.append(f"{tool.name}: {r.status_code}")
            elif MARK in r.text:
                leaks.append(f"{tool.name}: {r.text[:200]}")
    with SessionLocal() as db:
        after = _snapshot(db)
    changed = [t for t in before if before[t] != after.get(t)]
    assert not leaks, "Obce dane widoczne przez MCP:\n" + "\n".join(leaks)
    assert not changed, "Obce dane zmienione przez MCP: " + ", ".join(changed)
    assert not errors, "Bledy serwera w MCP:\n" + "\n".join(errors)


def test_foreign_data_not_in_lists_search_or_exports(client, monkeypatch):
    """Listy, wyszukiwarki, raporty i eksporty (CSV/PDF) bez obcych danych, takze przy szukaniu."""
    from app import config
    from app.db import SessionLocal

    monkeypatch.setattr(config, "SIGNUP_OPEN", True)  # w testach rejestracja jest zamknieta (503)

    with SessionLocal() as db:
        _seed_foreign_org(db)
    leaks, errors = [], []
    simple = sorted({t.path for t in _all() if "GET" in t.methods and "{" not in t.path and t.path not in SKIP_PATHS
                     and not t.path.startswith(OPERATOR_PREFIX)})
    for path in simple:
        for params in ({}, {"q": "TAJ"}, {"szukaj": "TAJ"}, {"rok": "2026"}, {"od": "2025-01-01", "do": "2026-12-31"}):
            try:
                resp = client.get(path, params=params, follow_redirects=False)
            except Exception as e:  # noqa: BLE001
                errors.append(f"{path} {params}: {type(e).__name__}: {e}")
                continue
            if resp.status_code >= 500:
                errors.append(f"{path} {params}: {resp.status_code}")
            elif MARK in resp.text or b"TAJNE-BAJTY" in resp.content:
                leaks.append(f"{path} {params}")
    assert not leaks, "Obce dane na listach:\n" + "\n".join(leaks)
    assert not errors, "Bledy serwera:\n" + "\n".join(errors)


def test_operator_pages_closed_to_clients(client):
    """Kazdy adres Panelu Sygnavo (z parametrem i bez, GET i POST) dla wlasciciela firmy klienta = 404, bez zmian."""
    from fastapi.testclient import TestClient

    from app.db import SessionLocal
    from app.main import app

    with SessionLocal() as db:
        _seed_foreign_org(db)
        before = _snapshot(db)
    ops = sorted({(m, t.path) for t in _all() if t.path.startswith(OPERATOR_PREFIX)
                  for m in t.methods if m in ("GET", "POST")})
    assert len(ops) >= 25, f"Tylko {len(ops)} adresow Panelu Sygnavo; zbieranie tras cos gubi"
    bad = []
    with TestClient(app) as c:
        r = c.post("/login", data={"login": "obcy-tajne", "password": "obce-haslo-123"}, follow_redirects=False)
        assert r.status_code == 303 and "/login" not in r.headers.get("location", ""), r.text[:300]
        assert c.get("/", follow_redirects=False).status_code == 200, "klient nie jest zalogowany"
        for method, path in ops:
            resp = c.request(method, _fill(path), data={} if method == "POST" else None, follow_redirects=False)
            # 422 = formularz odrzucony przez FastAPI, zanim kod adresu w ogole ruszyl
            if resp.status_code not in (404, 422):
                bad.append(f"{method} {path}: {resp.status_code}")
    with SessionLocal() as db:
        after = _snapshot(db)
    changed = [t for t in before if before[t] != after.get(t)]
    assert not bad, "Panel Sygnavo dostepny dla klienta:\n" + "\n".join(bad)
    assert not changed, "Klient zmienil dane przez Panel Sygnavo: " + ", ".join(changed)
