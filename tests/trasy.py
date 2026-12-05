"""Wszystkie adresy programu, niezaleznie od tego, jak zostaly dopisane (app.get czy include_router).

Od FastAPI 0.165 trasy z app.include_router(...) nie leza w app.routes jako APIRoute, tylko jako
opakowanie _IncludedRouter. Testy, ktore braly tylko APIRoute z app.routes, po cichu pomijaly
wtedy cale moduly (API, panel operatora, rejestracja, integracje...). Ten plik zbiera trasy
publiczna funkcja FastAPI iter_route_contexts (sciezka z prefiksem) i sprawdza sie sam: kazda trasa
z kazdego APIRouter w module app.* musi sie znalezc na liscie (assert_complete).
"""
from __future__ import annotations

import importlib
import pkgutil
from dataclasses import dataclass

from fastapi.routing import APIRoute, APIRouter

# Dolna granica liczby adresow. Dzis (4.12.2026, FastAPI 0.165) program ma 403 trasy APIRoute,
# z tego 230 z parametrem (stary sposob zbierania widzial 245 i 160). Jesli liczba spadnie ponizej, ktos usunal duzo adresow albo
# zbieranie znow cos gubi: wtedy test ma zawiesc, a nie przejsc na pustej liscie.
MIN_ALL = 390
MIN_WITH_PARAM = 220


@dataclass(frozen=True)
class Trasa:
    path: str
    methods: frozenset[str]
    endpoint: object


def all_routes(app) -> list[Trasa]:
    try:
        from fastapi.routing import iter_route_contexts
    except ImportError:  # starsze FastAPI: wszystko lezy plasko w app.routes
        iter_route_contexts = None
    out: list[Trasa] = []
    if iter_route_contexts is not None:
        for ctx in iter_route_contexts(app.routes):
            if isinstance(ctx.original_route, APIRoute):
                out.append(Trasa(ctx.path, frozenset(ctx.methods or ()), ctx.original_route.endpoint))
    else:
        for r in app.routes:
            if isinstance(r, APIRoute):
                out.append(Trasa(r.path, frozenset(r.methods), r.endpoint))
    return out


def _module_routers() -> list[tuple[str, APIRouter]]:
    import app as pkg

    found = []
    for m in pkgutil.walk_packages(pkg.__path__, "app."):
        try:
            mod = importlib.import_module(m.name)
        except Exception:  # noqa: BLE001  modul, ktory nie laduje sie w testach, i tak nie dziala w programie
            continue
        for name, obj in vars(mod).items():
            if isinstance(obj, APIRouter) and not type(obj).__name__ == "FastAPI":
                found.append((f"{m.name}.{name}", obj))
    return found


def assert_complete(app, routes: list[Trasa]) -> None:
    """Zawodzi, gdy zbieranie tras cos gubi albo gdy adresow nagle ubylo."""
    got = {(t.endpoint, m) for t in routes for m in t.methods}
    missing = []
    for where, router in _module_routers():
        if router is app.router:
            continue
        for r in router.routes:
            if isinstance(r, APIRoute):
                for m in r.methods:
                    if (r.endpoint, m) not in got:
                        missing.append(f"{where}: {m} {r.path}")
    assert not missing, "Testy nie widza tych adresow:\n" + "\n".join(sorted(set(missing)))
    with_param = [t for t in routes if "{" in t.path]
    assert len(routes) >= MIN_ALL, f"Tylko {len(routes)} adresow (minimum {MIN_ALL}); zbieranie tras cos gubi"
    assert len(with_param) >= MIN_WITH_PARAM, (
        f"Tylko {len(with_param)} adresow z parametrem (minimum {MIN_WITH_PARAM}); zbieranie tras cos gubi")
