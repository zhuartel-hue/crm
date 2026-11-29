"""Panel Sygnavo: strona wlasciciela Sygnavo (operatora platformy), nie klientow.

Lista organizacji (klientow abonamentu) z ich firmami, planem, statusem i przelacznikami modulow
(app/features.py). Widzi ja tylko operator: konto z dawnego loginu ADMIN_LOGIN albo login/e-mail z
SYGNAVO_OPERATORZY. Wlasciciel organizacji klienta (rola "wlasciciel") jej nie widzi - dostaje 404.
Kazda zmiana trafia do dziennika zdarzen.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import config, features, tenancy
from .db import get_db
from .models import Company, Organisation, User
from .services import audit

router = APIRouter()


def is_operator(db: Session, request: Request) -> bool:
    user = db.get(User, request.session.get("user_id") or 0)
    if user is None or not user.active:
        return False
    names = {(user.login or "").lower(), (user.email or "").lower()} - {""}
    allowed = set(config.OPERATORS) or {config.ADMIN_LOGIN.lower()}
    return bool(names & allowed)


def _require(db: Session, request: Request) -> None:
    if not is_operator(db, request):
        raise HTTPException(404)  # nie zdradzamy, ze taka strona istnieje


def _actor(request: Request) -> str:
    return f"operator ({request.session.get('user', '?')})"


def _org_rows(db: Session) -> list[dict]:
    with tenancy.scope(None):  # operator widzi wszystkie organizacje
        orgs = list(db.scalars(select(Organisation).order_by(Organisation.id)))
        companies: dict[int, list[Company]] = {}
        for c in db.scalars(select(Company).order_by(Company.id)):
            companies.setdefault(c.organisation_id or 0, []).append(c)
        users = dict(db.execute(select(User.organisation_id, func.count(User.id))
                                .where(User.active.is_(True)).group_by(User.organisation_id)).all())
        last = dict(db.execute(select(User.organisation_id, func.max(User.last_login_at))
                               .group_by(User.organisation_id)).all())
        rows = []
        for o in orgs:
            mods = [{"key": k, "label": f.label, "on": features.enabled(o, k), "source": features.source(o, k),
                     "in_plan": features.plan_has(o.plan, k), "plan": f.plan} for k, f in features.MODULES.items()]
            betas = [{"key": k, "label": f.label, "on": features.enabled(o, k), "stage": f.stage}
                     for k, f in features.FEATURES.items() if f.stage != "off"]
            rows.append({"org": o, "firms": [(c.short_name or c.name, c.nip) for c in companies.get(o.id, [])],
                         "users": users.get(o.id, 0), "last_login": last.get(o.id), "modules": mods, "betas": betas,
                         "on_count": sum(m["on"] for m in mods)})
    return rows


def _log(db: Session, request: Request, action: str, summary: str) -> None:
    """Wpis w dzienniku firmy operatora (nie klienta: klient nie widzi notatek operatora)."""
    me = db.get(User, request.session.get("user_id") or 0)
    cid = db.scalar(select(Company.id).where(Company.organisation_id == me.organisation_id).order_by(Company.id)) if me else None
    audit(db, _actor(request), action, summary, company_id=cid or -1, entity="organisation")


def _org(db: Session, oid: int) -> Organisation:
    org = db.get(Organisation, oid)
    if org is None:
        raise HTTPException(404)
    return org


@router.get("/operator", response_class=HTMLResponse)
def panel(request: Request, org: int | None = None, db: Session = Depends(get_db)):
    from .main import render

    _require(db, request)
    rows = _org_rows(db)
    return render(request, db, "operator.html", rows=rows, plans=features.PLANS, open_org=org,
                  modules=features.MODULES)


def _back(oid: int) -> RedirectResponse:
    return RedirectResponse(f"/operator?org={oid}#org-{oid}", status_code=303)


@router.post("/operator/{oid}/plan")
def set_plan(oid: int, request: Request, plan: str = Form(...), status: str = Form("active"),
             db: Session = Depends(get_db)):
    _require(db, request)
    if plan not in features.PLANS or status not in ("active", "blocked"):
        raise HTTPException(400, "Nieznany plan lub status")
    with tenancy.scope(None):
        org = _org(db, oid)
        if status == "blocked" and org.id == db.get(User, request.session.get("user_id")).organisation_id:
            raise HTTPException(400, "Nie można zablokować własnej organizacji")
        old = (org.plan, org.status)
        org.plan, org.status = plan, status
        _log(db, request, "operator.plan",
              f"Organizacja {org.id} {org.name}: plan {old[0]} → {plan}, status {old[1]} → {status}")
        db.commit()
    request.session["flash"] = f"Zapisano plan i status: {org.name}."
    return _back(oid)


@router.post("/operator/{oid}/modul")
def set_module(oid: int, request: Request, key: str = Form(...), state: str = Form(...),
               db: Session = Depends(get_db)):
    """state: on / off / plan (przywroc stan z planu)."""
    _require(db, request)
    if features.get(key) is None or state not in ("on", "off", "plan"):
        raise HTTPException(400, "Nieznany moduł")
    with tenancy.scope(None):
        org = _org(db, oid)
        features.set_enabled(db, org, key, {"on": True, "off": False, "plan": None}[state])
        word = {"on": "włączony", "off": "wyłączony", "plan": "jak w planie"}[state]
        _log(db, request, "operator.modul", f"Organizacja {org.id} {org.name}: {features.get(key).label} - {word}")
        db.commit()
        request.session["flash"] = f"{features.get(key).label}: {word} ({org.name})."
    return _back(oid)
