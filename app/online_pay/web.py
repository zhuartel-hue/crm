"""Strony platnosci online: ustawienia firmy (/ustawienia/platnosci) i publiczna strona klienta (/zaplac/<token>)."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import calc, config
from ..db import get_db
from ..integrations.common import secrets_of, store_secrets
from ..models import Integration, OnlinePayment, PayLink
from ..services import audit
from . import payu, service
from ..mail import linkstat

router = APIRouter()
BASE = "/ustawienia/platnosci"


def _m():
    from .. import main
    return main


def _base_url(request: Request) -> str:
    from .. import auth
    return auth.base_url(request)


def _ip(request: Request) -> str:
    fwd = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    return fwd or (request.client.host if request.client else "")


# --- ustawienia firmy

@router.get(BASE, response_class=HTMLResponse)
def settings_page(request: Request, db: Session = Depends(get_db)):
    m = _m()
    company = m.current_company(request, db)
    integ = service.integration(db, company.id)
    keys = secrets_of(integ) if integ else {}
    recent = list(db.scalars(select(OnlinePayment).where(OnlinePayment.company_id == company.id)
                             .order_by(OnlinePayment.id.desc()).limit(20)))
    return m.render(request, db, "payments_settings.html", integ=integ, s=integ.settings if integ else {},
                    has_secret=bool(keys.get("client_secret")), has_md5=bool(keys.get("md5")),
                    client_id=keys.get("client_id", ""), recent=recent, test_panel=config.TEST_PANEL)


@router.post(BASE)
async def settings_save(request: Request, db: Session = Depends(get_db)):
    m = _m()
    company = m.current_company(request, db)
    form = await request.form()
    action = form.get("action") or "save"
    integ = service.integration(db, company.id)
    if integ is None:
        integ = Integration(company_id=company.id, kind="payu", name="PayU", state="new",
                            created_by=m.web_actor(request)[:100])
        db.add(integ)
        db.flush()
    if action == "off":
        integ.state = "off"
        audit(db, m.web_actor(request), "payments.off", "Wyłączono płatności online", company_id=company.id,
              entity="integration", entity_id=integ.id)
        db.commit()
        m.flash(request, "Płatności online wyłączone. Linki w mailach przestaną działać do ponownego włączenia.")
        return m.redirect(BASE)
    if action == "demo":
        integ.settings = {"sandbox": True, "public_sandbox": True, "pos_id": payu.PUBLIC_SANDBOX["pos_id"]}
    else:
        mode = form.get("mode") or "sandbox"
        if mode == "prod" and config.TEST_PANEL:
            m.flash(request, config.TEST_PANEL_MSG)
            return m.redirect(BASE)
        old = secrets_of(integ)
        new = {k: (form.get(k) or "").strip() or old.get(k, "") for k in ("client_id", "client_secret", "md5")}
        pos_id = (form.get("pos_id") or "").strip() or integ.settings.get("pos_id", "")
        if not (pos_id and new["client_id"] and new["client_secret"] and new["md5"]):
            m.flash(request, "Wpisz wszystkie 4 dane z panelu PayU: Id punktu płatności, Drugi klucz (MD5), "
                             "client_id i client_secret.")
            return m.redirect(BASE)
        store_secrets(integ, new)
        integ.settings = {"sandbox": mode != "prod", "public_sandbox": False, "pos_id": pos_id}
    try:
        payu.token(service.keys_of(integ), service.is_sandbox(integ))
        integ.state = "active"
        integ.last_error = ""
        msg = "Połączono z PayU" + (" w trybie testowym (pieniądze nie są pobierane)." if service.is_sandbox(integ)
                                    else ". Klienci mogą płacić online.")
    except payu.PayUError as e:
        integ.state = "error"
        integ.last_error = str(e)[:500]
        msg = str(e)
    audit(db, m.web_actor(request), "payments.setup", f"Płatności online PayU: {integ.state}"
          + (" (test)" if service.is_sandbox(integ) else ""), company_id=company.id, entity="integration",
          entity_id=integ.id)
    db.commit()
    m.flash(request, msg)
    return m.redirect(BASE)


# --- strona klienta (publiczna)

def _link(db: Session, token: str) -> PayLink:
    link = db.scalar(select(PayLink).where(PayLink.token == token)) if token else None
    if link is None:
        raise HTTPException(404)
    return link


def _page(request: Request, db: Session, link: PayLink, **ctx) -> HTMLResponse:
    integ = service.active(db, link.company)
    ctx.setdefault("error", "")
    return _m().templates.TemplateResponse(request, "pay_page.html", {
        "link": link, "company": link.company, "doc": service.doc_label(link), "due": service.due(link),
        "enabled": integ is not None, "sandbox": bool(integ and service.is_sandbox(integ)), "money": calc.format_money,
        "inv": link.invoice, **ctx})


@router.get("/zaplac/{token}", response_class=HTMLResponse)
def pay_page(token: str, request: Request, db: Session = Depends(get_db)):
    return _page(request, db, _link(db, token))


@router.post("/zaplac/{token}/w")
def pay_visit(token: str, request: Request, db: Session = Depends(get_db)):
    """Sygnal z przegladarki klienta, ze strone platnosci ogladal czlowiek (status "otworzyl link" przy mailu)."""
    link = _link(db, token)
    linkstat.record_visit(db, link, request.headers.get("user-agent", ""), request.session.get("user_id"))
    db.commit()
    return PlainTextResponse("", status_code=204)


@router.post("/zaplac/{token}")
async def pay_start(token: str, request: Request, db: Session = Depends(get_db)):
    link = _link(db, token)
    linkstat.record_visit(db, link, request.headers.get("user-agent", ""), request.session.get("user_id"))
    form = await request.form()
    try:
        url = service.start(db, link, method=form.get("method") or "", base_url=_base_url(request),
                            customer_ip=_ip(request))
    except payu.PayUError as e:
        db.rollback()
        return _page(request, db, link, error=str(e))
    return _m().redirect(url)


@router.get("/zaplac/{token}/powrot", response_class=HTMLResponse)
def pay_back(token: str, request: Request, p: str = "", error: str = "", db: Session = Depends(get_db)):
    link = _link(db, token)
    pay = db.scalar(select(OnlinePayment).where(OnlinePayment.ext_id == p, OnlinePayment.link_id == link.id)) if p else None
    if pay is not None:
        service.refresh(db, pay)
    return _page(request, db, link, back=True, pay=pay, provider_error=error)


@router.post("/zaplac/powiadomienie/{ext_id}")
async def pay_notify(ext_id: str, request: Request, db: Session = Depends(get_db)):
    body = await request.body()
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        data = {}
    ok = service.notification(db, ext_id, body, request.headers.get("openpayu-signature", ""), data)
    # PayU powtarza powiadomienie, dopoki nie dostanie 200; przy zlym podpisie zwracamy blad.
    return PlainTextResponse("OK" if ok else "bad", status_code=200 if ok else 400)
