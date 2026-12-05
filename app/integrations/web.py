"""Strony integracji: /ustawienia/integracje (konfiguracja) i przesylki przy zamowieniu (/zamowienia/.../paczka)."""
from __future__ import annotations

import json
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import INTEGRATION_KINDS, Contractor, ContractorNote, Integration, Order, Product, ProductLink, Shipment
from .. import sms as sms_mod
from ..services import audit
from . import allegro, apaczka, meta_leads, shopify
from .common import IntegrationError, secrets_of, store_secrets, update_settings
from .service import sync_one

router = APIRouter()
BASE = "/ustawienia/integracje"


def _m():
    from .. import main
    return main


def _get(db: Session, request: Request, iid: int, sms: bool = False) -> Integration:
    """Integracja firmy. SMS (kind "sms") tylko przez strony /ustawienia/sms (sms=True), reszta przez Integracje."""
    integ = db.get(Integration, iid)
    ok_kind = integ is not None and (integ.kind == "sms" if sms else integ.kind in INTEGRATION_KINDS)
    if not ok_kind or integ.company_id != _m().current_company(request, db).id:
        raise HTTPException(404)
    return integ


SMS_BASE = "/ustawienia/sms"


def _sms_integ(db: Session, request: Request, create: bool = False, draft: bool = False) -> Integration | None:
    """Ustawienia SMS firmy. create: zapisuje nowe (dopiero po kliknieciu Zapisz); draft: niezapisany podglad, zeby
    samo otwarcie strony niczego nie wlaczalo."""
    m = _m()
    company = m.current_company(request, db)
    integ = sms_mod.integration(db, company.id)
    if integ is None and (create or draft):
        try:
            sender = sms_mod.normalize_sender(company.short_name or company.name)
        except ValueError:
            sender = ""
        integ = Integration(company_id=company.id, kind="sms", name="Konto SMS Sygnavo", state="new",
                            created_by=m.web_actor(request)[:100])
        integ.settings = {"mode": "sygnavo", "sender": sender}
        if create:
            db.add(integ)
            db.flush()
    return integ


def _page(integ: Integration) -> str:
    return SMS_BASE if integ.kind == "sms" else f"{BASE}/{integ.id}"


def _redirect_allegro(request: Request) -> str:
    from .. import auth
    return auth.base_url(request) + BASE + "/allegro/powrot"


def _device(integ: Integration) -> dict | None:
    """Trwajace laczenie aplikacji Allegro typu Device (kod do zatwierdzenia na allegro.pl)."""
    from .common import now, parse_time
    d = integ.settings.get("device") if integ.kind == "allegro" else None
    if not d or not d.get("url"):
        return None
    until = parse_time(d.get("until"))
    if until is None or until <= now():
        return None
    import datetime as dt
    from zoneinfo import ZoneInfo
    local = until.replace(tzinfo=dt.UTC).astimezone(ZoneInfo("Europe/Warsaw"))
    return {**d, "until_local": local.strftime("%H:%M")}


def mask(v: str) -> str:
    return (v[:4] + "…" + v[-3:]) if v and len(v) > 10 else ("•••" if v else "")


@router.get(BASE, response_class=HTMLResponse)
def integrations_list(request: Request, db: Session = Depends(get_db)):
    m = _m()
    company = m.current_company(request, db)
    rows = db.scalars(select(Integration).where(Integration.company_id == company.id,
                                         Integration.kind.in_(list(INTEGRATION_KINDS))).order_by(Integration.id)).all()
    return m.render(request, db, "integrations.html", rows=rows, KINDS=INTEGRATION_KINDS)


@router.post(BASE + "/nowa")
async def integration_new(request: Request, db: Session = Depends(get_db)):
    m = _m()
    form = await request.form()
    kind = form.get("kind") or ""
    if kind not in INTEGRATION_KINDS:
        return m.redirect(BASE)
    company = m.current_company(request, db)
    integ = Integration(company_id=company.id, kind=kind, name=INTEGRATION_KINDS[kind], state="new",
                        created_by=m.web_actor(request)[:100])
    if kind == "apaczka":
        integ.settings = {"sender": {"name": company.name[:50], "line1": company.street, "postal_code":
                                     company.postal_code, "city": company.city, "email": company.email,
                                     "phone": company.phone, "contact_person": ""},
                          "pickup_type": "SELF", "parcel": {"l": 30, "w": 20, "h": 10, "kg": 1}}
    db.add(integ)
    db.flush()
    audit(db, m.web_actor(request), "integration.create", f"Dodano integrację {integ.kind_label}",
          company_id=company.id, entity="integration", entity_id=integ.id)
    db.commit()
    return m.redirect(f"{BASE}/{integ.id}")


@router.get(BASE + "/allegro/powrot")
def allegro_back(request: Request, code: str = "", state: str = "", error: str = "", db: Session = Depends(get_db)):
    m = _m()
    company = m.current_company(request, db)
    integ = db.scalar(select(Integration).where(Integration.company_id == company.id, Integration.kind == "allegro",
                                                Integration.auth_state == state)) if state else None
    if integ is None:
        m.flash(request, "Nie rozpoznano powrotu z Allegro. Kliknij „Połącz z Allegro” jeszcze raz.")
        return m.redirect(BASE)
    if error or not code:
        integ.auth_state = ""
        db.commit()
        m.flash(request, "Allegro: nie udzielono zgody.")
        return m.redirect(f"{BASE}/{integ.id}")
    try:
        allegro.finish(db, integ, code, _redirect_allegro(request))
        audit(db, m.web_actor(request), "integration.connect", f"Połączono Allegro ({integ.name})",
              company_id=integ.company_id, entity="integration", entity_id=integ.id)
        db.commit()
        m.flash(request, f"Połączono z Allegro: {integ.name}. Zamówienia pobiorą się w ciągu kilku minut.")
    except IntegrationError as e:
        db.rollback()
        m.flash(request, str(e))
    return m.redirect(f"{BASE}/{integ.id}")


@router.get(BASE + "/{iid}", response_class=HTMLResponse)
def integration_view(iid: int, request: Request, db: Session = Depends(get_db)):
    return _view(db, request, _get(db, request, iid))


@router.get(SMS_BASE, response_class=HTMLResponse)
def sms_view(request: Request, db: Session = Depends(get_db)):
    return _view(db, request, _sms_integ(db, request, draft=True))


@router.post(SMS_BASE)
async def sms_save(request: Request, db: Session = Depends(get_db)):
    integ = _sms_integ(db, request, create=True)
    db.commit()
    return await _keys(integ.id, request, db, True)


@router.post(SMS_BASE + "/stan")
async def sms_state(request: Request, db: Session = Depends(get_db)):
    integ = _sms_integ(db, request)
    if integ is None:
        return _m().redirect(SMS_BASE)
    return await _state(integ.id, request, db, True)


def _view(db: Session, request: Request, integ: Integration):
    m = _m()
    sec = secrets_of(integ)
    links = db.scalars(select(ProductLink).where(ProductLink.integration_id == integ.id)).all()
    stats = {"links": len(links), "linked": sum(1 for x in links if x.product_id),
             "orders": db.scalar(select(func.count(Order.id))
                                 .where(Order.integration_id == integ.id)) or 0}
    if integ.kind == "meta_leads":
        stats["leads"] = db.scalar(select(func.count(ContractorNote.id)).join(Contractor)
                                   .where(Contractor.company_id == integ.company_id,
                                          ContractorNote.source_ref.like(f"meta-lead:{integ.id}:%"))) or 0
    return m.render(request, db, "integration.html", i=integ, s=integ.settings,
                    masked={k: mask(v) for k, v in sec.items() if k in ("client_id", "client_secret", "admin_token",
                                                                         "app_id", "app_secret", "page_token",
                                                                         "app_key", "smsapi_token",
                                                                         "serwersms_token")},
                    sms_rows=_sms_rows(db, integ), SMS_MODES=sms_mod.MODES, SMS_OWN=sms_mod.OWN_PROVIDERS,
                    sms_provider=sms_mod.own_provider(integ) if integ.kind == "sms" else "", remind=_remind(db, request, integ),
                    sygnavo_ready=sms_mod.sygnavo_account_ready(),
                    connected=bool(sec.get("refresh_token") or sec.get("admin_token") or sec.get("access_token")
                                   or sec.get("page_token")),
                    stats=stats, redirect_url=_redirect_allegro(request), device=_device(integ),
                    allegro_central=allegro.central_ready(), allegro_own=allegro.own_keys(sec))


@router.post(BASE + "/{iid}/klucze")
async def integration_keys(iid: int, request: Request, db: Session = Depends(get_db)):
    return await _keys(iid, request, db, False)


async def _keys(iid: int, request: Request, db: Session, sms: bool):
    m = _m()
    integ = _get(db, request, iid, sms)
    form = await request.form()
    sec = secrets_of(integ)
    for k in ("client_id", "client_secret", "admin_token", "app_id", "app_secret", "page_token", "app_key",
              "smsapi_token", "serwersms_token"):
        v = (form.get(k) or "").strip()
        if v:
            sec[k] = v
            if k in ("client_id", "client_secret"):
                sec.pop("access_token", None)
                sec.pop("expires_at", None)
    try:
        if integ.kind == "shopify":
            update_settings(integ, shop=shopify.normalize_shop(form.get("shop") or integ.settings.get("shop") or ""),
                            first_days=int(form.get("first_days") or 30))
            store_secrets(integ, sec)
            data = shopify.gql(db, integ, "{ shop { name } }", {})
            integ.name = ((data.get("shop") or {}).get("name") or "Sklep")[:120]
            integ.state = "active"
        elif integ.kind == "allegro":
            update_settings(integ, env="sandbox" if form.get("env") == "sandbox" else "prod",
                            first_days=int(form.get("first_days") or 30))
            store_secrets(integ, sec)
        elif integ.kind == "meta_leads":
            update_settings(integ, page_id=meta_leads.normalize_page(form.get("page_id") or integ.settings.get("page_id") or ""),
                            first_days=min(90, int(form.get("first_days") or 30)))
            store_secrets(integ, sec)
            integ.name = meta_leads.test(integ)
            integ.state = "active"
            m.flash(request, f"Połączono ze stroną {integ.name}: formularzy {integ.settings.get('forms', 0)}. "
                             "Zgłoszenia pobiorą się w ciągu kilku minut albo kliknij „Pobierz teraz”.")
        elif integ.kind == "apaczka":
            sender = {f: (form.get(f"sender_{f}") or "").strip() for f in
                      ("name", "line1", "line2", "postal_code", "city", "contact_person", "email", "phone")}
            parcel = {f: (form.get(f"parcel_{f}") or "").strip() for f in ("l", "w", "h", "kg")}
            update_settings(integ, sender=sender, parcel=parcel,
                            pickup_type="COURIER" if form.get("pickup_type") == "COURIER" else "SELF",
                            cod_account=(form.get("cod_account") or "").strip())
            store_secrets(integ, sec)
            n = apaczka.test(integ)
            integ.state = "active"
            m.flash(request, f"Apaczka działa: {n} usług kurierskich dostępnych.")
        elif integ.kind == "sms":
            mode = "own" if form.get("mode") == "own" else "sygnavo"
            provider = form.get("provider") if form.get("provider") in sms_mod.OWN_PROVIDERS \
                else sms_mod.own_provider(integ)
            update_settings(integ, mode=mode, sender=sms_mod.normalize_sender(form.get("sender") or ""),
                            provider=provider)
            if "remind_form" in form:
                from .. import sms_reminders
                text = (form.get("remind_text") or "").strip() or sms_reminders.DEFAULT_TEXT
                if len(text) > 300:
                    raise ValueError("Treść przypomnienia może mieć najwyżej 300 znaków.")
                try:
                    hours = int(form.get("remind_hours") or sms_reminders.DEFAULT_HOURS)
                except ValueError:
                    hours = sms_reminders.DEFAULT_HOURS
                update_settings(integ, remind=bool(form.get("remind")), remind_text=text,
                                remind_hours=hours if hours in sms_reminders.HOURS_CHOICES
                                else sms_reminders.DEFAULT_HOURS)
            store_secrets(integ, sec)
            if mode == "own":
                label, field, key_name = sms_mod.OWN_PROVIDERS[provider]
                if not sec.get(field):
                    raise ValueError(f"Wklej {key_name} z panelu {label}.")
                integ.name = f"Własne konto {label}"
                if not sms_mod.config.TEST_PANEL:
                    integ.name = f"{label}: saldo " + sms_mod.make_own(provider, sec[field]).balance()
                integ.state = "active"
                m.flash(request, f"Zapisano. Konto {label} odpowiada. Wyślij testowy SMS na swój numer.")
            elif sms_mod.sygnavo_account_ready():
                integ.name, integ.state = "Konto SMS Sygnavo", "active"
                m.flash(request, "Zapisano. SMS-y wychodzą z konta Sygnavo. Wyślij testowy SMS na swój numer.")
            else:
                integ.name, integ.state = "Konto SMS Sygnavo", "new"
                m.flash(request, "Zapisano. Konto SMS Sygnavo jest jeszcze w przygotowaniu: do tego czasu SMS-y "
                                 "zapisują się w historii i wyjdą po uruchomieniu.")
        integ.last_error = ""
        audit(db, m.web_actor(request), "integration.keys", f"Zapisano ustawienia {integ.kind_label}",
              company_id=integ.company_id, entity="integration", entity_id=integ.id)
        db.commit()
        if integ.kind == "shopify":
            m.flash(request, f"Połączono ze sklepem {integ.name}. Kliknij „Pobierz teraz” albo poczekaj kilka minut.")
        elif integ.kind == "allegro":
            m.flash(request, "Zapisano. Teraz kliknij „Połącz z Allegro”.")
    except (IntegrationError, ValueError, sms_mod.SmsError) as e:
        db.rollback()
        integ = _get(db, request, iid, sms)
        integ.last_error = str(e)[:500]
        db.commit()
        m.flash(request, str(e))
    return m.redirect(_page(integ))


def _remind(db: Session, request: Request, integ: Integration) -> dict | None:
    """Ustawienia przypomnien o wizytach, gdy firma ma modul Wizyty."""
    if integ.kind != "sms":
        return None
    from .. import features, sms_reminders
    from ..models import Company, Organisation
    company = db.get(Company, integ.company_id)
    org = db.get(Organisation, company.organisation_id) if company and company.organisation_id else None
    if not features.enabled(org, "wizyty"):
        return None
    from .. import appt_messages
    if appt_messages.moved(db, integ.company_id):  # przypomnienia sa teraz w Recepcja → Wiadomosci
        return {"moved": True}
    st = sms_reminders.settings_of(integ)
    return {**st, "choices": sms_reminders.HOURS_CHOICES, "default": sms_reminders.DEFAULT_TEXT,
            "parts": sms_mod.parts(st["text"].replace("{data}", "24.12").replace("{godzina}", "10:30")
                                   .replace("{firma}", company.short_name or company.name)
                                   .replace("{usluga}", "Manicure hybrydowy"))}


def _sms_rows(db: Session, integ: Integration) -> list:
    if integ.kind != "sms":
        return []
    from ..models import SmsMessage
    return db.scalars(select(SmsMessage).where(SmsMessage.company_id == integ.company_id)
                      .order_by(SmsMessage.id.desc()).limit(10)).all()


@router.post(SMS_BASE + "/test")
async def sms_test(request: Request, db: Session = Depends(get_db)):
    m = _m()
    integ = _sms_integ(db, request)
    if integ is None:
        return m.redirect(SMS_BASE)
    form = await request.form()
    try:
        x = sms_mod.test_send(db, integ, form.get("phone") or "", m.web_actor(request))
        db.flush()
        audit(db, m.web_actor(request), "sms.test", f"Testowy SMS na {x.phone}: {x.status_label}",
              company_id=integ.company_id, entity="integration", entity_id=integ.id)
        db.commit()
        m.flash(request, {"waiting": "SMS zapisany, ale konto SMS jeszcze nie działa: wyjdzie po uruchomieniu.",
                          "test": "Panel testowy: testowy SMS zapisany, ale naprawdę nie wyszedł.",
                          "error": f"SMS nie wyszedł: {x.error}"}.get(x.status,
                                                                    f"Wysłano testowy SMS na {x.phone}. Status "
                                                                    "doręczenia pojawi się poniżej w ciągu kilku minut."))
    except ValueError as e:
        db.rollback()
        m.flash(request, str(e))
    return m.redirect(SMS_BASE + "#sms-test")


@router.post(BASE + "/{iid}/allegro")
def allegro_start(iid: int, request: Request, db: Session = Depends(get_db)):
    m = _m()
    integ = _get(db, request, iid)
    try:
        dev = allegro.start_device(db, integ)
        if dev:
            db.commit()
            return m.redirect(f"{BASE}/{iid}")
        url = allegro.authorize_url(db, integ, _redirect_allegro(request))
        db.commit()
    except IntegrationError as e:
        db.rollback()
        m.flash(request, str(e))
        return m.redirect(f"{BASE}/{iid}")
    return m.redirect(url)


@router.post(BASE + "/{iid}/allegro/wspolna")
def allegro_central(iid: int, request: Request, db: Session = Depends(get_db)):
    """Usuwa stary wlasny klucz klienta; dalej laczy sie przez wspolna aplikacje Sygnavo."""
    m = _m()
    integ = _get(db, request, iid)
    if integ.kind != "allegro" or not allegro.central_ready():
        return m.redirect(f"{BASE}/{iid}")
    allegro.use_central(db, integ)
    audit(db, m.web_actor(request), "integration.keys", "Allegro: przejście na aplikację Sygnavo",
          company_id=integ.company_id, entity="integration", entity_id=integ.id)
    db.commit()
    m.flash(request, "Usunięto własny klucz. Kliknij „Połącz z Allegro” i zatwierdź dostęp dla aplikacji Sygnavo.")
    return m.redirect(f"{BASE}/{iid}")


@router.post(BASE + "/{iid}/allegro/sprawdz")
def allegro_check(iid: int, request: Request, db: Session = Depends(get_db)):
    """Strona z kodem Allegro (aplikacja Device) pyta co kilka sekund, czy zgoda juz jest."""
    m = _m()
    integ = _get(db, request, iid)
    try:
        res = allegro.poll_device(db, integ)
        if res == "ok":
            audit(db, m.web_actor(request), "integration.connect", f"Połączono Allegro ({integ.name})",
                  company_id=integ.company_id, entity="integration", entity_id=integ.id)
            m.flash(request, f"Połączono z Allegro: {integ.name}. Zamówienia pobiorą się w ciągu kilku minut.")
        db.commit()
        return {"state": res}
    except IntegrationError as e:
        db.rollback()
        integ = _get(db, request, iid)
        sec = secrets_of(integ)
        sec.pop("device_code", None)
        store_secrets(integ, sec)
        update_settings(integ, device=None)
        db.commit()
        m.flash(request, str(e))
        return {"state": "error", "msg": str(e)}


@router.post(BASE + "/{iid}/pobierz")
def integration_sync(iid: int, request: Request, db: Session = Depends(get_db)):
    m = _m()
    integ = _get(db, request, iid)
    try:
        res = sync_one(db, integ, m.web_actor(request))
        if integ.kind == "meta_leads":
            m.flash(request, f"Pobrano: {res.get('new', 0)} nowych zgłoszeń "
                             f"(nowych kontrahentów: {res.get('new_contractors', 0)}).")
        else:
            m.flash(request, f"Pobrano: {res.get('new', 0)} nowych, {res.get('updated', 0)} zaktualizowanych zamówień.")
    except IntegrationError as e:
        m.flash(request, str(e))
    return m.redirect(f"{BASE}/{iid}")


@router.post(BASE + "/{iid}/stan")
async def integration_state(iid: int, request: Request, db: Session = Depends(get_db)):
    return await _state(iid, request, db, False)


async def _state(iid: int, request: Request, db: Session, sms: bool):
    m = _m()
    integ = _get(db, request, iid, sms)
    form = await request.form()
    action = form.get("action")
    if action == "off":
        integ.state = "off"
    elif action == "on" and integ.state == "off":
        integ.state = "active"
    elif action == "delete":
        name = integ.kind_label
        for s in db.scalars(select(Shipment).where(Shipment.integration_id == integ.id)):
            s.integration_id = None
        for o in db.scalars(select(Order).where(Order.integration_id == integ.id)):
            o.integration_id = None
        db.delete(integ)
        audit(db, m.web_actor(request), "integration.delete", f"Usunięto integrację {name}",
              company_id=integ.company_id, entity="integration")
        db.commit()
        m.flash(request, "Usunięto ustawienia SMS. Historia wysłanych SMS-ów została przy kontrahentach."
                if integ.kind == "sms" else f"Usunięto integrację {name}. Pobrane zamówienia zostały w Zamówieniach.")
        return m.redirect("/ustawienia" if integ.kind == "sms" else BASE)
    db.commit()
    return m.redirect(_page(integ))


@router.get(BASE + "/{iid}/produkty", response_class=HTMLResponse)
def integration_products(iid: int, request: Request, f: str = "", db: Session = Depends(get_db)):
    m = _m()
    integ = _get(db, request, iid)
    stmt = select(ProductLink).where(ProductLink.integration_id == integ.id)
    if f == "brak":
        stmt = stmt.where(ProductLink.product_id.is_(None))
    rows = db.scalars(stmt.order_by(ProductLink.external_name).limit(2000)).all()
    products = db.scalars(select(Product).where(Product.company_id == integ.company_id, Product.active.is_(True))
                          .order_by(Product.name)).all()
    return m.render(request, db, "integration_products.html", i=integ, rows=rows, products=products, f=f)


@router.post(BASE + "/{iid}/produkty")
async def integration_products_post(iid: int, request: Request, db: Session = Depends(get_db)):
    m = _m()
    integ = _get(db, request, iid)
    form = await request.form()
    action = form.get("action") or "sync"
    try:
        if action == "sync":
            if integ.kind == "allegro":
                res = allegro.sync_offers(db, integ)
                m.flash(request, f"Oferty Allegro: {res['offers']}, powiązane z produktami: {res['linked']}.")
            elif integ.kind == "shopify":
                n = shopify.sync_products(db, integ)
                m.flash(request, f"Pobrano {n} wariantów produktów ze sklepu.")
        elif action == "link":
            link = db.get(ProductLink, int(form.get("link_id") or 0))
            if link is None or link.integration_id != integ.id:
                raise HTTPException(404)
            pid = form.get("product_id") or ""
            p = db.get(Product, int(pid)) if pid.isdigit() else None
            link.product_id = p.id if p is not None and p.company_id == integ.company_id else None
        elif action == "create":
            n = 0
            for link in db.scalars(select(ProductLink).where(ProductLink.integration_id == integ.id,
                                                             ProductLink.product_id.is_(None))):
                code = (link.external_sku or "")[:60]
                gross = link.external_price
                net = (gross / Decimal("1.23")).quantize(Decimal("0.01")) if gross is not None else None
                p = Product(company_id=integ.company_id, code=code, name=link.external_name or code or "Produkt",
                            price_net=net, vat_rate="23", source_ref=f"{integ.kind}:{link.external_id}"[:120])
                db.add(p)
                db.flush()
                link.product_id = p.id
                n += 1
            m.flash(request, f"Dodano {n} produktów do magazynu (cena netto z ceny brutto, VAT 23%: sprawdź).")
        elif action == "stock" and integ.kind == "allegro":
            link = db.get(ProductLink, int(form.get("link_id") or 0))
            if link is None or link.integration_id != integ.id:
                raise HTTPException(404)
            allegro.push_stock(db, integ, link)
            audit(db, m.web_actor(request), "allegro.stock", f"Stan {link.external_stock} → oferta {link.external_id}",
                  company_id=integ.company_id, entity="integration", entity_id=integ.id)
            m.flash(request, f"Wysłano stan {link.external_stock:.0f} szt. do oferty Allegro.")
        db.commit()
    except IntegrationError as e:
        db.rollback()
        m.flash(request, str(e))
    back = f"{BASE}/{iid}/produkty" + (f"?f={form.get('f')}" if form.get("f") else "")
    return m.redirect(back)


# ------------------------------------------------------------------ przesylki


def _order(db: Session, request: Request, zid: int) -> Order:
    z = db.get(Order, zid)
    if z is None or z.company_id != _m().current_company(request, db).id:
        raise HTTPException(404)
    return z


def _courier(db: Session, company_id: int) -> Integration | None:
    return db.scalar(select(Integration).where(Integration.company_id == company_id, Integration.kind == "apaczka",
                                               Integration.state == "active").order_by(Integration.id).limit(1))


def _receiver_from_order(z: Order) -> dict:
    lines = [x for x in (z.delivery_address or z.recipient_address or "").splitlines() if x.strip()]
    postal, city, street = "", "", ""
    for ln in lines:
        import re
        mt = re.match(r"^\s*(\d{2}-\d{3})\s+(.+?)(?:,\s*[A-Z]{2})?\s*$", ln)
        if mt:
            postal, city = mt.group(1), mt.group(2)
        elif not street and any(ch.isdigit() for ch in ln):
            street = ln
    point = ""
    if z.pickup_point:
        point = z.pickup_point.split()[0]
    return {"name": (z.recipient_name or "")[:50], "contact_person": z.contact_person or z.recipient_name,
            "line1": street, "line2": "", "postal_code": postal, "city": city, "email": z.email, "phone": z.phone,
            "is_residential": not z.buyer_tax_id, "point": point}


def _shipment_from_form(form, z: Order, integ: Integration) -> Shipment:
    rec = {f: (form.get(f"r_{f}") or "").strip() for f in
           ("name", "contact_person", "line1", "line2", "postal_code", "city", "email", "phone", "point")}
    rec["is_residential"] = form.get("r_is_residential") == "1"
    parcel = {f: (form.get(f"p_{f}") or "").strip() for f in ("l", "w", "h", "kg", "content", "comment")}
    from ..calc import parse_decimal
    try:
        cod = parse_decimal(form.get("cod") or "", None)
    except ValueError:
        cod = None
    return Shipment(company_id=z.company_id, order_id=z.id, integration_id=integ.id, provider="apaczka",
                    service_id=(form.get("service_id") or "")[:20], receiver_json=json.dumps(rec, ensure_ascii=False),
                    parcel_json=json.dumps(parcel, ensure_ascii=False), cod_amount=cod)


@router.get("/zamowienia/{zid}/paczka", response_class=HTMLResponse)
def shipment_form(zid: int, request: Request, db: Session = Depends(get_db)):
    m = _m()
    z = _order(db, request, zid)
    integ = _courier(db, z.company_id)
    parcel = dict((integ.settings.get("parcel") if integ else None) or {"l": 30, "w": 20, "h": 10, "kg": 1})
    parcel.setdefault("content", "Towar")
    cod = z.total_gross if z.payment_status == "cod" else None
    return m.render(request, db, "shipment_form.html", z=z, integ=integ, rcv=_receiver_from_order(z), pcl=parcel,
                    cod=cod, prices=None, service_id="")


@router.post("/zamowienia/{zid}/paczka", response_class=HTMLResponse)
async def shipment_post(zid: int, request: Request, db: Session = Depends(get_db)):
    m = _m()
    z = _order(db, request, zid)
    integ = _courier(db, z.company_id)
    if integ is None:
        m.flash(request, "Najpierw podłącz Apaczkę w Ustawieniach → Integracje.")
        return m.redirect(f"/zamowienia/{zid}")
    form = await request.form()
    s = _shipment_from_form(form, z, integ)
    r, p = json.loads(s.receiver_json), json.loads(s.parcel_json)
    if form.get("action") != "send":
        prices, error = None, None
        try:
            prices = apaczka.valuation(integ, s)
        except IntegrationError as e:
            error = str(e)
        return m.render(request, db, "shipment_form.html", z=z, integ=integ, rcv=r, pcl=p, cod=s.cod_amount,
                        prices=prices, service_id=s.service_id, error=error)
    if not s.service_id:
        return m.render(request, db, "shipment_form.html", z=z, integ=integ, rcv=r, pcl=p, cod=s.cod_amount,
                        prices=None, service_id="", error="Wybierz kuriera z wyceny.")
    s.service_name = (form.get("service_name") or "")[:120]
    s.created_by = m.web_actor(request)[:100]
    db.add(s)
    try:
        apaczka.send(integ, s)
        try:
            s.label = apaczka.label(integ, s)
        except IntegrationError as e:
            s.last_error = f"Etykieta: {e}"
        audit(db, m.web_actor(request), "shipment.create",
              f"Przesyłka {s.service_name} {s.waybill} do zamówienia {z.display_number}",
              company_id=z.company_id, entity="order", entity_id=z.id)
        db.commit()
        m.flash(request, f"Zamówiono kuriera: {s.service_name}, nr {s.waybill or '(nadawany)'}.")
    except IntegrationError as e:
        db.rollback()
        return m.render(request, db, "shipment_form.html", z=z, integ=integ, rcv=r, pcl=p, cod=s.cod_amount,
                        prices=None, service_id="", error=str(e))
    return m.redirect(f"/zamowienia/{zid}")


def _shipment(db: Session, request: Request, sid: int) -> Shipment:
    s = db.get(Shipment, sid)
    if s is None or s.company_id != _m().current_company(request, db).id:
        raise HTTPException(404)
    return s


@router.get("/zamowienia/przesylki/{sid}/etykieta")
def shipment_label(sid: int, request: Request, db: Session = Depends(get_db)):
    s = _shipment(db, request, sid)
    if not s.label:
        integ = db.get(Integration, s.integration_id or 0)
        if integ is None:
            raise HTTPException(404)
        try:
            s.label = apaczka.label(integ, s)
            db.commit()
        except IntegrationError as e:
            _m().flash(request, str(e))
            return _m().redirect(f"/zamowienia/{s.order_id}")
    return Response(s.label, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="etykieta-{s.waybill or s.id}.pdf"'})


@router.post("/zamowienia/przesylki/{sid}/{action}")
def shipment_action(sid: int, action: str, request: Request, db: Session = Depends(get_db)):
    m = _m()
    s = _shipment(db, request, sid)
    integ = db.get(Integration, s.integration_id or 0)
    try:
        if integ is None:
            raise IntegrationError("Integracja kuriera została usunięta.")
        if action == "sledz":
            apaczka.track(integ, s)
        elif action == "anuluj":
            apaczka.cancel(integ, s)
            audit(db, m.web_actor(request), "shipment.cancel", f"Anulowano przesyłkę {s.waybill}",
                  company_id=s.company_id, entity="order", entity_id=s.order_id)
        db.commit()
    except IntegrationError as e:
        db.rollback()
        m.flash(request, str(e))
    return m.redirect(f"/zamowienia/{s.order_id}")
