"""Aplikacja www: faktury, kontrahenci, auta, ustawienia firm."""
from __future__ import annotations

import datetime as dt
from types import SimpleNamespace
import email.utils
import hmac
import html
import imaplib
import json
import logging
import os
import re
from urllib.parse import quote, urlencode, urlsplit
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path

from fastapi import Depends, FastAPI, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy import true as sa_true
from sqlalchemy.orm import Session, defer, selectinload
from starlette.concurrency import run_in_threadpool
from starlette.middleware.sessions import SessionMiddleware

from . import migracje
from . import clock
from . import dashboard as dash
from . import doc_items
from . import offer_statuses as ost
from . import calls, font_size, global_search, orders, reports, search, start_panel, themes
from . import ai_text, assistant, features, jobs, koszty_ai, quota, swieta, tenancy
from . import storage as storage_mod
from . import operator_panel as operator_mod
from . import invoice_delete as invoice_delete_mod
from . import users as users_mod
from . import sms as sms_mod
from . import api, auth, calc, config, firmao_import, mail_templates, mcp_server, migrate, nip_lookup, numbering, offers, password, payments, pdf, recurring, secretbox, wz
from . import address as addr
from . import bank_accounts as bank_acc
from . import brands as brands_mod
from . import countries
from . import recipient as recipient_mod
from . import products as prod
from . import tasks as tasks_mod
from . import appointments as appt
from . import appt_messages as appt_msgs
from .bank import service as bank
from .bank import connect as bank_connect
from .bank import enablebanking
from .mail import service as mail
from .mail.service import MailError
from .mail import schedule as mail_schedule
from .mail import html_view as mail_html_view
from .mail import thread as mail_thread
from .bank.mt940 import MT940Error
from .ksef import ENVIRONMENTS as KSEF_ENVS
from .ksef import qr as ksef_qr
from .ksef import service as ksef
from .ksef import incoming as ksef_incoming
from .ksef import purchases
from . import services
from . import sorting
from .sorting import col as scol, text as stext
from .services import ServiceError, audit, car_item_name
from .db import SessionLocal, get_db
from .models import (
    Document,
    APPOINTMENT_STATUSES,
    Appointment,
    AppointmentItem,
    Resource,
    ResourceAbsence,
    ABSENCE_KINDS,
    AppointmentMessageRule,
    APPT_MSG_CHANNELS,
    APPT_MSG_TRIGGERS,
    CALL_DIRECTIONS,
    CALL_STATUSES,
    PhoneCall,
    ORDER_DIRECTIONS,
    Order,
    CONTRACT_FILE_KINDS,
    ContractFile,
    CAR_STATUSES,
    DELIVERY_KINDS,
    SCOPES,
    ApiToken,
    AppSetting,
    AuditLog,
    BankConnection,
    BankTransaction,
    MailAccount,
    MailAttachment,
    MailBlock,
    MailImageTrust,
    MailMessage,
    mail_visible,
    OFFER_STATUSES,
    Offer,
    OfferTemplate,
    INVOICE_KINDS,
    MARGIN_KINDS,
    MARGIN_PROCEDURES,
    MARGIN_RATES,
    INVOICE_TEMPLATES,
    OFFER_PDF_TEMPLATES,
    NEW_KINDS,
    PAYMENT_METHODS,
    VAT_RATES,
    Car,
    Company,
    Contact,
    Contractor,
    ContractorFile,
    CUSTOMER_TYPES,
    SmsMessage,
    ContractorNote,
    Delivery,
    DeliveryItem,
    Invoice,
    InvoiceItem,
    Product,
    ProductPhoto,
    PURCHASE_STATUSES,
    PurchaseFile,
    PurchaseInvoice,
    StockMovement,
    TEMPLATE_KINDS,
    TEMPLATE_KINDS_UI,
    EmailTemplate,
    RECURRING_INTERVALS,
    RECURRING_MODES,
    RecurringInvoice,
    SERVICE_KINDS,
    TASK_PRIORITIES,
    TASK_STATUSES,
    Equipment,
    ServiceEntry,
    Task,
)
from .seed import seed

HERE = Path(__file__).parent
log = logging.getLogger("sygnavo")
if not log.handlers:  # pod uvicornem: wlasny wypis na stderr (docker logs), z data i pelnym sladem bledu
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)
    log.propagate = False
templates = Jinja2Templates(directory=HERE / "templates")
templates.env.filters["money"] = calc.format_money
templates.env.filters["qty"] = calc.format_qty
templates.env.filters["rate"] = calc.rate_label
templates.env.filters["plnwords"] = calc.amount_in_words
templates.env.filters["date"] = lambda d: d.strftime("%d.%m.%Y") if d else ""
# Godzina zapisana w UTC (created_at, logowanie, synchronizacje) -> czas warszawski do pokazania.
templates.env.filters["lokalnie"] = clock.to_local
templates.env.globals.update(
    INVOICE_KINDS=INVOICE_KINDS, NEW_KINDS=NEW_KINDS, MARGIN_PROCEDURES=MARGIN_PROCEDURES, MARGIN_RATES=MARGIN_RATES, PAYMENT_METHODS=PAYMENT_METHODS, VAT_RATES=VAT_RATES, CAR_STATUSES=CAR_STATUSES
)

templates.env.globals["ksef_cert_info"] = ksef.cert_info


def _mail_statuses(rows) -> dict:
    """Status doreczenia i otwarcia linku dla listy maili (jedno zapytanie na liste)."""
    from .db import SessionLocal
    from .mail import linkstat
    rows = [r for r in (rows or []) if getattr(r, "direction", "") == "out"]
    if not rows:
        return {}
    with SessionLocal() as sdb:
        return linkstat.for_mails(sdb, rows)


templates.env.globals["mail_statuses"] = _mail_statuses
templates.env.globals["ksef_can_send"] = ksef.can_send
templates.env.globals["wz_payment"] = wz.payment_state
templates.env.globals["wz_paid"] = wz.paid_checked
templates.env.globals["wz_paid_hint"] = wz.paid_hint
templates.env.globals["wz_summary_name"] = wz.SUMMARY_NAME
templates.env.globals["CUSTOMER_TYPES"] = CUSTOMER_TYPES
templates.env.globals["RECIPIENT_ROLES"] = recipient_mod.ROLES
templates.env.globals["RECIPIENT_ROLE_SHORT"] = recipient_mod.ROLE_SHORT
templates.env.globals["TEST_PANEL"] = config.TEST_PANEL


def _rozmiar(n) -> str:
    """Rozmiar pliku dla ludzi: 417 B, 12 kB, 3,4 MB (male pliki nie jako "0 KB")."""
    n = int(n or 0)
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{round(n / 1024)} kB"
    return f"{n / 1024 / 1024:.1f} MB".replace(".", ",")


templates.env.filters["rozmiar"] = _rozmiar
templates.env.globals["signup_open"] = lambda: config.SIGNUP_OPEN or config.TEST_PANEL
from . import storage_usage as _storage_usage
templates.env.globals["human_size"] = _storage_usage.human
templates.env.globals["THEMES"] = themes.THEMES
templates.env.globals["FONT_SIZES"] = font_size.SIZES
from . import pay_qr as _pay_qr  # noqa: E402

templates.env.globals["pay_qr_svg"] = _pay_qr.invoice_svg
templates.env.globals["split_address"] = addr.split
templates.env.globals["COUNTRIES"] = countries.COUNTRIES
templates.env.globals["country_name"] = countries.name


def _klink(contractor_id, name, cls: str = "klink", inner: bool = False):
    """Nazwa kontrahenta jako wyrazny link do jego karty (gdy jest w bazie), inaczej sam tekst.

    inner=True: wewnatrz innego linku (wiersz kafelka, wiersz poczty), gdzie <a> w <a> jest niedozwolone,
    zwraca <span data-href>, ktory obsluguje skrypt w base.html."""
    from markupsafe import Markup, escape
    if contractor_id and inner:
        return Markup('<span class="{}" role="link" tabindex="0" data-href="/kontrahenci/{}">{}</span>').format(
            cls, int(contractor_id), name or "kontrahent")
    if contractor_id:
        return Markup('<a class="{}" href="/kontrahenci/{}">{}</a>').format(cls, int(contractor_id), name or "kontrahent")
    return escape(name or "")


templates.env.globals["klink"] = _klink


def _plink(product_id, name, new_tab: bool = False):
    """Nazwa produktu z bazy jako link do karty produktu, w tym samym wygladzie co nazwa kontrahenta (klink).

    Pozycja wpisana recznie (bez produktu z bazy) zostaje zwyklym tekstem."""
    from markupsafe import Markup, escape
    if not product_id:
        return escape(name or "")
    extra = Markup(' target="_blank" rel="noopener"') if new_tab else Markup("")
    return Markup('<a class="klink" href="/produkty/{}" title="Karta produktu"{}>{}</a>').format(
        int(product_id), extra, name or "produkt")


templates.env.globals["plink"] = _plink
templates.env.globals["INVOICE_TEMPLATES"] = INVOICE_TEMPLATES
templates.env.globals["OFFER_PDF_TEMPLATES"] = OFFER_PDF_TEMPLATES
templates.env.globals["ksef_status_label"] = ksef.status_label
templates.env.globals["pomoc_ai"] = assistant.ai_enabled
import jinja2 as _jinja2  # noqa: E402

templates.env.globals["sched_presets"] = mail_schedule.presets
templates.env.globals["sched_default"] = mail_schedule.default_when
templates.env.globals["sched_label"] = mail_schedule.label
templates.env.globals["sth"] = _jinja2.pass_context(sorting.th_global)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    migrate.upgrade()
    with SessionLocal() as db:
        seed(db)
        users_mod.ensure_default_org(db)
        auth.backfill_token_orgs(db)  # tokeny bez organizacji: authenticate() je odrzuca (izolacja klientow)
    # Zadania w tle w tym procesie (BACKGROUND_JOBS=app) albo w osobnym workerze (off), app/jobs.py.
    stop = jobs.start() if config.BACKGROUND_JOBS == "app" and not config.TEST_PANEL else None
    yield
    if stop is not None:
        stop.set()


app = FastAPI(title="Sygnavo", docs_url=None, redoc_url=None, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

PUBLIC_PATHS = ("/logo/", "/polityka-prywatnosci", "/regulamin", "/login", "/rejestracja", "/static", "/health", "/sw.js", "/api/", "/mcp", "/oauth/", "/.well-known/", "/zaplac/", "/strona/kontakt",
                "/wizyta/")


def _no_transform(response):
    """Strony HTML z naglowkiem Cache-Control: no-transform. Cloudflare (proxy app.sygnavo.com) wtedy nie podmienia
    adresow e-mail na "[email protected]" (Email Address Obfuscation). Podmiana psula adresy w tresci maili: ramka
    z trescia maila nie uruchamia skryptow, wiec skrypt Cloudflare nie mogl ich odtworzyc (wlasciciel 3.12.2026)."""
    if (response.headers.get("content-type") or "").startswith("text/html"):
        cc = response.headers.get("cache-control") or ""
        if "no-transform" not in cc.lower():
            response.headers["Cache-Control"] = (cc + ", " if cc else "") + "no-transform"
    return response


@app.middleware("http")
async def require_login(request: Request, call_next):
    if not request.url.path.startswith(PUBLIC_PATHS) and not request.session.get("user"):
        if request.method == "GET" and request.url.path == "/bank/powrot":
            # Powrot z banku moze otworzyc sie w innej karcie: po zalogowaniu wracamy tutaj.
            request.session["next"] = request.url.path + ("?" + request.url.query if request.url.query else "")
        return RedirectResponse("/login", status_code=303)
    if request.session.get("user") and not request.url.path.startswith(PUBLIC_PATHS):
        ids = await run_in_threadpool(_check_session, request)
        if ids is None:
            request.session.clear()
            return RedirectResponse("/login", status_code=303)
        path = request.url.path
        # Logo w menu i service worker tez: inaczej przed zmiana hasla logo bylo pustym obrazkiem (5.12.2026).
        if request.session.get("must_change") and not path.startswith(("/konto", "/logout", "/static", "/firma/logo",
                                                                        "/sw.js")):
            return RedirectResponse("/konto", status_code=303)
        if not users_mod.can_open(request.session.get("role"), path):
            return HTMLResponse("<p>Ta część programu nie jest dostępna dla Twojej roli. "
                                "<a href=\"/\">Wróć na Start</a></p>", status_code=403)
        ids, blocked, readonly = ids
        if blocked and path.startswith(blocked):
            return HTMLResponse("<p>Ten moduł nie jest włączony w Twoim planie Sygnavo. "
                                "<a href=\"/\">Wróć na Start</a></p>", status_code=403)
        if readonly and request.method not in ("GET", "HEAD") and path.startswith(readonly):
            return HTMLResponse("<p>Ten moduł jest w Twoim planie tylko do odczytu: dane są bezpieczne i możesz je "
                                "przeglądać, ale żeby coś dodać lub zmienić, zmień plan w "
                                "<a href=\"/ustawienia/plan\">Ustawienia → Plan i płatność</a>.</p>", status_code=403)
        # Od tej chwili wszystkie zapytania tej strony widza tylko firmy organizacji (app/tenancy.py).
        token = tenancy.set_scope(ids)
        try:
            response = await call_next(request)
        finally:
            tenancy.reset_scope(token)
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        return _no_transform(response)
    response = await call_next(request)
    # Strona zgody OAuth i formularze nie moga byc osadzone w cudzej ramce (clickjacking).
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    return _no_transform(response)


def _check_session(request: Request) -> tuple[list[int], tuple[str, ...], tuple[str, ...]] | None:
    """Sprawdza konto zalogowanej osoby; zwraca (id firm jej organizacji, strony wylaczonych modulow,
    strony modulow tylko do odczytu)
    albo None (wyloguj)."""
    with SessionLocal() as db:
        if not users_mod.refresh_session(db, request):
            return None
        user = db.get(users_mod.User, request.session["user_id"])
        request.session["must_change"] = bool(user and user.must_change_password)
        org = db.get(users_mod.Organisation, request.session.get("org_id") or 0)
        ids = [c.id for c in users_mod.session_companies(db, request.session)]
        if not ids and request.session.get("role") == users_mod.EMPLOYEE_ROLE:
            return None  # konto pracownika bez aktywnej karty w zadnej firmie: wyloguj
        return (ids,
                features.blocked_paths(org), features.readonly_paths(org))


app.include_router(auth.router)
app.include_router(users_mod.router)
from . import recovery  # noqa: E402

app.include_router(recovery.router)
from . import signup  # noqa: E402

app.include_router(signup.router)
from . import site_contact  # noqa: E402

app.include_router(site_contact.router)
from . import plan_change  # noqa: E402

app.include_router(plan_change.router)
from . import dokumenty as dokumenty_mod  # noqa: E402

app.include_router(dokumenty_mod.router)
app.include_router(mcp_server.router)
app.include_router(assistant.router)
app.include_router(ai_text.router)
app.include_router(koszty_ai.router)
app.include_router(operator_mod.router)
from . import operator_mails  # noqa: E402
app.include_router(operator_mails.router)
from . import notify  # noqa: E402

app.include_router(notify.router)
from .integrations import web as integrations_web  # noqa: E402

app.include_router(integrations_web.router)
from .online_pay import web as online_pay_web  # noqa: E402
from .online_pay import service as online_pay  # noqa: E402

app.include_router(online_pay_web.router)
from . import pracownicy_web  # noqa: E402

app.include_router(pracownicy_web.router)
from . import apartamenty_web  # noqa: E402

app.include_router(apartamenty_web.router)
api.install(app)

# SessionMiddleware musi byc dodany po require_login, zeby dzialal przed nim.
app.add_middleware(
    SessionMiddleware,
    secret_key=config.SECRET_KEY,
    https_only=config.COOKIE_SECURE,
    same_site="lax",
    max_age=60 * 60 * 24 * 30,
)


def script_json(value) -> str:
    """JSON do wstawienia w <script>: bez "</script>" i znakow HTML (nazwy produktow z importu)."""
    return (json.dumps(value, ensure_ascii=False)
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


def _own(db: Session, request: Request, model, oid):
    """Rekord (kontrahent, produkt, osoba) bieżącej firmy albo None. Nie pokazujemy danych innej firmy."""
    try:
        oid = int(oid)
    except (TypeError, ValueError):
        return None
    obj = db.get(model, oid) if oid else None
    return obj if obj is not None and obj.company_id == current_company(request, db).id else None


def _contractors(db: Session, company_id: int) -> list[Contractor]:
    return list(db.scalars(select(Contractor).where(Contractor.company_id == company_id).order_by(Contractor.name)))


def current_company(request: Request, db: Session) -> Company:
    companies = users_mod.session_companies(db, request.session)
    if not companies:
        raise HTTPException(409, "Ta organizacja nie ma jeszcze żadnej firmy.")
    cid = request.session.get("company_id")
    for c in companies:
        if c.id == cid:
            return c
    request.session["company_id"] = companies[0].id
    return companies[0]


def render(request: Request, db: Session, name: str, **ctx) -> HTMLResponse:
    ctx.setdefault("company", current_company(request, db))
    ctx["companies"] = users_mod.session_companies(db, request.session)
    ctx["role"] = request.session.get("role", "wlasciciel")
    org = db.get(users_mod.Organisation, request.session.get("org_id") or 0)
    blocked = features.blocked_paths(org)
    ctx["can_open"] = lambda path: users_mod.can_open(ctx["role"], path) and not (blocked and path.startswith(blocked))
    ctx["is_operator"] = operator_mod.is_operator(db, request)
    ctx["feature"] = lambda key: features.enabled(org, key)
    ctx["readonly_paths"] = features.readonly_paths(org)
    ctx["quota_state"] = lambda: quota.state(db, org) if org is not None and not quota.unlimited(org) else None
    ctx["flash"] = request.session.pop("flash", None)
    ctx.setdefault("theme", themes.for_request(request, db))
    ctx.setdefault("font_size", font_size.for_request(request, db))
    ctx.setdefault("item_cols", lambda: doc_items.load(db, ctx["company"].id, request.session.get("user", "")))
    ctx.setdefault("ITEM_COLUMNS", doc_items.COLUMNS)
    ctx.setdefault("brands", lambda: brands_mod.for_company(db, ctx["company"].id))
    ctx.setdefault("brand_info", lambda: brands_mod.picker_info(db, ctx["company"]))
    ctx.setdefault("bank_accounts", lambda: bank_acc.for_company(db, ctx["company"].id))
    ctx.setdefault("bank_selected", lambda doc: bank_acc.selected_id(db, doc, ctx["company"].id))
    ctx.setdefault("corrections_for", lambda invs: services.corrections_by_invoice(db, ctx["company"].id, invs))
    ctx.setdefault("scheduled_mails", lambda kind, did: mail_schedule.for_document(db, ctx["company"].id, kind, did))
    ctx.setdefault("mail_unread", lambda: _mail_unread(db, request, ctx["companies"]) if ctx["can_open"]("/poczta") else {})
    ctx.setdefault("doc_nav_ctr", lambda cid, nip=None: _doc_nav_contractor(db, request, cid, nip))
    ctx.setdefault("my_employee", lambda: _my_employee(db, request))
    ctx.setdefault("nav_count", lambda href: _nav_count(db, ctx, href))
    return templates.TemplateResponse(request, name, ctx)


def _nav_count(db: Session, ctx: dict, href: str) -> int:
    """Licznik przy pozycji menu: wnioski i prosby o poprawke czasu czekajace na decyzje (Pracownicy)."""
    if href != "/pracownicy" or not ctx["feature"]("pracownicy") or not ctx["can_open"]("/pracownicy"):
        return 0
    from . import pracownicy

    return pracownicy.pending_count(db, ctx["company"].id)


def _my_employee(db: Session, request: Request):
    """Karta pracownika zalogowanej osoby (menu "Mój panel"), raz na strone."""
    if not hasattr(request.state, "my_employee"):
        from . import pracownicy

        request.state.my_employee = pracownicy.for_user(db, request.session.get("user_id"))
    return request.state.my_employee


def _doc_nav_contractor(db: Session, request: Request, cid, nip=None):
    """Kontrahent dokumentu do paska nawigacji (_doc_nav.html), tylko z biezacej firmy. Koszt bez powiazania: po NIP."""
    c = _own(db, request, Contractor, cid) if cid else None
    digits = "".join(ch for ch in (nip or "") if ch.isdigit())
    if c is None and len(digits) == 10:
        c = db.scalar(select(Contractor).where(Contractor.company_id == current_company(request, db).id,
                                               Contractor.nip.in_((digits, nip))).order_by(Contractor.id).limit(1))
    if c is None:
        return None
    has_mail = db.scalar(select(MailAccount.id).where(MailAccount.company_id == c.company_id,
                                                      MailAccount.active.is_(True)).limit(1)) is not None
    return SimpleNamespace(id=c.id, name=c.name, short_name=c.short_name, dn_mail=has_mail)


def web_actor(request: Request) -> str:
    return f"www ({request.session.get('user', '?')})"


def flash(request: Request, text: str) -> None:
    request.session["flash"] = text


# --- logowanie ---------------------------------------------------------


@app.get("/health")
def health():
    """Dla strazy serwera i zewnetrznego monitoringu: 200 tylko gdy program ORAZ baza odpowiadaja."""
    from sqlalchemy import text as sql_text

    try:
        with SessionLocal() as db:
            db.execute(sql_text("SELECT 1"))
    except Exception:  # noqa: BLE001
        log.exception("health: baza nie odpowiada")
        return JSONResponse({"ok": False, "db": False, "version": config.APP_VERSION, "test": config.TEST_PANEL},
                            status_code=503)
    return {"ok": True, "version": config.APP_VERSION, "test": config.TEST_PANEL}


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    """Nieoczekiwany blad: zapis w logu z kodem (straz serwera liczy te wpisy) i czytelna strona dla osoby."""
    import secrets as _secrets

    code = _secrets.token_hex(3).upper()
    log.error("SYGNAVO-BLAD %s %s %s: %s: %s", code, request.method, request.url.path, type(exc).__name__, exc,
              exc_info=(type(exc), exc, exc.__traceback__))
    if request.url.path.startswith(("/api/", "/mcp")) or "application/json" in request.headers.get("accept", ""):
        return JSONResponse({"error": "internal_error", "code": code}, status_code=500)
    return HTMLResponse(
        "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
        "<title>Błąd</title><body style='font-family:system-ui;max-width:36em;margin:3em auto;padding:0 1em'>"
        f"<h1>Coś poszło nie tak</h1><p>Program zapisał ten błąd (kod <b>{code}</b>) i zajmiemy się nim. "
        "Twoje dane są bezpieczne. Spróbuj ponownie za chwilę.</p><p><a href='/'>Wróć na Start</a></p>",
        status_code=500)


@app.exception_handler(storage_mod.StorageError)
async def storage_error(request: Request, exc: storage_mod.StorageError):
    """Magazyn plikow chwilowo nie odpowiada: plik nie zginal, tylko nie da sie go teraz pobrac."""
    log.error("SYGNAVO-PLIKI %s %s: %s", request.method, request.url.path, exc)
    return PlainTextResponse(str(exc) or "Plik jest chwilowo niedostępny. Spróbuj ponownie za chwilę.", status_code=503)


@app.get("/login", response_class=HTMLResponse)
def login_form(request: Request):
    return templates.TemplateResponse(request, "login.html", {"error": None, "notice": request.session.pop("flash_login", None)})


@app.post("/login")
def login(request: Request, login: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = users_mod.authenticate(db, login, password)
    if user is None:
        return templates.TemplateResponse(request, "login.html", {"error": "Zły login lub hasło."}, status_code=401)
    nxt = request.session.pop("next", None)
    if users_mod.has_2fa(user):
        users_mod.begin_2fa_login(request, user, nxt)
        return redirect("/login/kod")
    request.session.clear()  # nowa sesja po zalogowaniu (ochrona przed przejeciem sesji)
    users_mod.start_session(request, user)
    if user.must_change_password:
        request.session["must_change"] = True
        flash(request, "Ustaw własne hasło, zanim zaczniesz pracę.")
        return redirect("/konto")
    return redirect(nxt if nxt and nxt.startswith("/") and not nxt.startswith("//") else "/")


def password_check(db: Session, login: str, pw: str) -> bool:
    return password.check_login(db, login, pw)


@app.get("/konto", response_class=HTMLResponse)
def account(request: Request, db: Session = Depends(get_db)):
    return render(request, db, "account.html", **users_mod.account_context(request, db))


@app.post("/konto/motyw")
def account_theme(request: Request, theme: str = Form(""), db: Session = Depends(get_db)):
    uid = request.session.get("user_id")
    if not uid:
        return redirect("/login")
    try:
        themes.save(db, uid, theme)
    except ValueError as e:
        flash(request, str(e))
        return redirect("/konto#motyw")
    db.commit()
    request.session["theme"] = theme
    flash(request, f"Ustawiono motyw: {themes.THEMES[theme][0]}.")
    return redirect("/konto#motyw")


@app.post("/konto/litery")
def account_font_size(request: Request, size: str = Form(""), db: Session = Depends(get_db)):
    uid = request.session.get("user_id")
    if not uid:
        return redirect("/login")
    try:
        font_size.save(db, uid, size)
    except ValueError as e:
        flash(request, str(e))
        return redirect("/konto#litery")
    db.commit()
    request.session["font"] = size
    flash(request, f"Ustawiono wielkość liter: {font_size.SIZES[size][0]}.")
    return redirect("/konto#litery")


@app.post("/konto/haslo")
def account_password(request: Request, old: str = Form(""), new: str = Form(""), repeat: str = Form(""),
                     db: Session = Depends(get_db)):
    user = db.get(users_mod.User, request.session.get("user_id") or 0)
    if user is None:
        return redirect("/login")
    try:
        users_mod.change_password(db, user, old, new, repeat)
    except ValueError as e:
        return render(request, db, "account.html", error=str(e), **users_mod.account_context(request, db))
    audit(db, web_actor(request), "account.password", "Zmieniono hasło logowania")
    db.commit()
    request.session.pop("must_change", None)
    flash(request, "Hasło zmienione. Od teraz loguj się nowym hasłem.")
    return redirect("/konto")


@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return redirect("/login")


@app.post("/firma/{company_id}")
def switch_company(company_id: int, request: Request, db: Session = Depends(get_db)):
    c = db.get(Company, company_id)
    org_id = request.session.get("org_id")
    if c is None or (org_id is not None and c.organisation_id != org_id):
        raise HTTPException(404)
    request.session["company_id"] = company_id
    back = request.headers.get("referer") or "/"
    # Po zmianie firmy nie zostajemy na fakturze innej firmy.
    if "/faktury/" in back:
        back = "/faktury"
    return redirect(back)


# --- pulpit -------------------------------------------------------------


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request, okres: str = "dzis", db: Session = Depends(get_db)):
    if request.session.get("role") == users_mod.EMPLOYEE_ROLE:
        return redirect("/moj")  # konto pracownika: tylko wlasny panel (modul Pracownicy)
    if request.session.get("role") in users_mod.HOME:  # np. Recepcja: od razu kalendarz wizyt, bez pulpitu z pieniedzmi
        home = users_mod.HOME[request.session["role"]]
        org_home = db.get(users_mod.Organisation, request.session.get("org_id") or 0)
        if home == "/wizyty" and not features.enabled(org_home, "wizyty") and features.enabled(org_home, "apartamenty"):
            home = "/apartamenty"  # Recepcja w firmie z samymi apartamentami
        return redirect(home)
    company = current_company(request, db)
    today = clock.today_local()
    month_start = today.replace(day=1)
    issued = [Invoice.company_id == company.id, Invoice.status == "issued", Invoice.kind != "proforma"]
    month_count, month_gross = db.execute(select(func.count(), func.coalesce(func.sum(Invoice.total_gross), 0))
                                          .where(*issued, Invoice.issue_date >= month_start)).one()
    open_cond = [*issued, Invoice.paid < Invoice.total_gross]
    unpaid_count, unpaid_sum = db.execute(select(func.count(), func.coalesce(func.sum(Invoice.total_gross - Invoice.paid), 0))
                                          .where(*open_cond)).one()
    overdue = db.scalars(select(Invoice).where(*open_cond, Invoice.due_date < today)
                         .order_by(Invoice.due_date.desc()).limit(8)).all()
    overdue_count = db.scalar(select(func.count()).select_from(Invoice).where(*open_cond, Invoice.due_date < today))
    recent = db.scalars(select(Invoice).where(Invoice.company_id == company.id)
                        .order_by(Invoice.issue_date.desc(), Invoice.id.desc()).limit(8)).all()
    deliveries = db.scalars(select(Delivery).where(Delivery.company_id == company.id)
                            .order_by(*_issue_order(Delivery)).limit(8)).all()
    mails = db.scalars(select(MailMessage).join(MailAccount, MailMessage.account_id == MailAccount.id)
                       .where(MailAccount.company_id == company.id, MailMessage.direction == "in", MailMessage.box == "")
                       .order_by(MailMessage.date.desc()).limit(8)).all()
    cars_on_lot = db.scalars(
        select(Car).where(Car.company_id == company.id, Car.status != "sold").order_by(Car.id.desc())
    ).all()
    ksef_todo = db.scalar(select(func.count()).select_from(Invoice).where(
        *issued, Invoice.ksef_status.in_(("", "rejected", "error")))) if ksef.enabled(company) else None
    stats = dict(month_count=month_count, month_gross=month_gross, unpaid_count=unpaid_count, unpaid_sum=unpaid_sum,
                 overdue_count=overdue_count, ksef_todo=ksef_todo)
    equipment_due = [e for e in db.scalars(select(Equipment).where(
        Equipment.company_id == company.id, Equipment.active,
        or_(Equipment.next_service <= today + dt.timedelta(days=14),
            Equipment.warranty_until.between(today, today + dt.timedelta(days=90))))
        .order_by(Equipment.next_service, Equipment.warranty_until).limit(30)).all()
        if e.service_state(today) in ("over", "soon") or e.warranty_state(today) == "soon"][:8]
    tasks_today = tasks_mod.today_tasks(db, company.id, today, limit=8)
    layout, custom = dash.load(db, company.id, request.session.get("user", ""), has_cars=bool(cars_on_lot))
    # Kafelki wylaczonych modulow (Panel Sygnavo) nie pokazujemy i nie proponujemy.
    off = features.blocked_paths(db.get(users_mod.Organisation, request.session.get("org_id") or 0))
    gone = {k for k, path in dash.WIDGET_PATHS.items() if off and path.startswith(off)}
    layout = [it for it in layout if it["k"] not in gone]
    shown = {it["k"] for it in layout} | gone
    bank_warn = bank_connect.warnings(db, company.id)
    from . import sync_watch
    sync_warn = sync_watch.for_company(db, company.id)
    org_now = db.get(users_mod.Organisation, request.session.get("org_id") or 0)
    waiting = start_panel.queue(db, company.id, today, ksef_on=stats["ksef_todo"] is not None,
                                employees=features.enabled(org_now, "pracownicy")
                                and users_mod.can_open(request.session.get("role"), "/pracownicy"))
    if waiting.get("staff") and "waiting" not in {it["k"] for it in layout}:
        # Wniosek pracownika nie moze zginac: przy wlaczonym module Pracownicy kafelek "Czeka na Ciebie"
        # wraca na gore Startu, gdy sa sprawy pracownikow (zapisany uklad sie nie zmienia).
        layout = [{"k": "waiting", "w": dash.WIDGETS["waiting"][1], "h": dash.WIDGETS["waiting"][2]}] + layout
        shown.add("waiting")
    return render(request, db, "dashboard.html", company=company, hero=start_panel.hero(db, company.id, okres, today),
                  waiting=waiting, top_alert=start_panel.alert(waiting, bank_warn), PERIODS=start_panel.PERIODS,
                  long_date=start_panel.long_date(today), recent=recent, stats=stats, cars=cars_on_lot,
                  equipment_due=equipment_due, tasks_today=tasks_today, now=clock.now_local(),
                  bank_warnings=bank_warn, sync_warnings=sync_warn, overdue=overdue, deliveries=deliveries,
                  mails=mails, offers_expiring=offers.expiring(db, company.id), today=today,
                  orders_due=orders.due_soon(db, company.id),
                  layout=layout, custom_layout=custom, WIDGETS=dash.WIDGETS, DASH_COLS=dash.COLS, DASH_MAX_H=dash.MAX_H,
                  hidden=[k for k in dash.WIDGETS if k not in shown])


@app.post("/start/koszt/{pid}")
async def dashboard_cost_decide(pid: int, request: Request, db: Session = Depends(get_db)):
    """Zatwierdz / odrzuc koszt prosto z kolejki "Czeka na Ciebie" (to samo co na karcie kosztu)."""
    p = _get_purchase(db, request, pid)
    action = (await request.form()).get("action") or ""
    if action not in ("accepted", "rejected"):
        raise HTTPException(400)
    p.status = action
    if action == "accepted":
        p.verified_at = clock.now_local()
        p.verified_by = str(request.session.get("user", ""))[:60]
    audit(db, web_actor(request), "purchase.update", f"Koszt {p.invoice_number} od {p.seller_name[:80]}: "
          f"{p.status_label} (ze Startu)", company_id=p.company_id, entity="purchase", entity_id=p.id)
    db.commit()
    flash(request, f"Koszt {p.invoice_number}: " + ("zweryfikowany." if action == "accepted"
                                                    else "odrzucony (jest w folderze Odrzucone)."))
    return redirect("/")


@app.post("/start/zamowienie/{zid}")
def dashboard_order_confirm(zid: int, request: Request, db: Session = Depends(get_db)):
    """Potwierdz nowe zamowienie z kolejki na Start."""
    z = _get_order(db, request, zid)
    if z.status == "new":
        orders.set_status(z, "confirmed")
        audit(db, web_actor(request), "order.status", f"{z.number}: status {z.status_label} (ze Startu)",
              company_id=z.company_id, entity="order", entity_id=z.id)
        db.commit()
        flash(request, f"Zamówienie {z.display_number} potwierdzone.")
    return redirect("/")


def _cols_key(request: Request, table: str) -> str:
    import hashlib

    user = request.session.get("user", "")
    return "cols:" + hashlib.sha1(f"{user}|{table}".encode()).hexdigest()[:40]


@app.get("/ustawienia/kolumny")
def table_columns_get(request: Request, t: str = "", db: Session = Depends(get_db)):
    """Zapamietane kolumny listy (kolejnosc i szerokosci) dla zalogowanego uzytkownika."""
    row = db.get(AppSetting, _cols_key(request, t[:300]))
    try:
        return json.loads(row.value) if row else {}
    except ValueError:
        return {}


@app.post("/ustawienia/kolumny")
async def table_columns_save(request: Request, db: Session = Depends(get_db)):
    try:
        data = await request.json()
    except ValueError:
        raise HTTPException(400)
    key = _cols_key(request, str(data.get("t") or "")[:300])
    row = db.get(AppSetting, key)
    if data.get("reset"):
        if row is not None:
            db.delete(row)
        db.commit()
        return {"ok": True}
    order = [int(x) for x in (data.get("order") or []) if isinstance(x, int) and 0 <= x < 60][:60]
    widths = {str(int(k)): min(max(int(v), 40), 2000) for k, v in (data.get("widths") or {}).items()
              if str(k).isdigit() and isinstance(v, (int, float))}
    value = {"order": order, "widths": widths}
    if data.get("v") == 2:  # zapis z przeciagniecia (tables.js v7+); bez "v" = stary, tylko wskazowka
        value["v"] = 2
    # wlasna szerokosc kolumny z nazwa (Nabywca/Klient) tylko po jej przeciagnieciu; stare zapisy maja ja w widths,
    # ale tam jest ignorowana (zamrozona przez dawny kod), wiec osobne pole
    flex = data.get("flex")
    if isinstance(flex, dict) and str(flex.get("ci", "")).isdigit() and isinstance(flex.get("w"), (int, float)):
        value["flex"] = {"ci": int(flex["ci"]), "w": min(max(int(flex["w"]), 40), 2000)}
    row = row or AppSetting(key=key)
    row.value = json.dumps(value)
    db.add(row)
    db.commit()
    return {"ok": True}


@app.post("/start/uklad")
async def dashboard_layout_save(request: Request, db: Session = Depends(get_db)):
    """Zapis ukladu Startu (JSON z edytora) albo powrot do domyslnego."""
    company = current_company(request, db)
    user = request.session.get("user", "")
    try:
        data = await request.json()
    except ValueError:
        raise HTTPException(400)
    if data.get("reset"):
        dash.reset(db, company.id, user)
        db.commit()
        return {"ok": True}
    layout = dash.save(db, company.id, user, data.get("items"))
    db.commit()
    return {"ok": True, "items": layout}


@app.post("/ustawienia/kolumny-pozycji")
async def item_columns_save(request: Request, db: Session = Depends(get_db)):
    """Kolumny tabeli pozycji (oferta, zamowienie, WZ) wybrane przez uzytkownika."""
    company = current_company(request, db)
    try:
        data = await request.json()
    except ValueError:
        raise HTTPException(400)
    cols = doc_items.save(db, company.id, request.session.get("user", ""), data.get("cols"))
    db.commit()
    return {"ok": True, "cols": cols}


def _products_json(db: Session, company_id: int) -> str:
    return script_json(prod.picker_json(prod.search(db, company_id, "", active_only=True)))


async def _inline_items_save(request: Request, db: Session, doc, set_items, save, url: str, action: str, entity: str,
                             label: str):
    """Pozycje zmienione prosto na podgladzie dokumentu (dodaj, usun, nazwa, ilosc, cena)."""
    form = await request.form()
    try:
        set_items(db, doc, *doc_items.item_lists(form))
        save(db, doc)
        audit(db, web_actor(request), action, f"{label}: zmienione pozycje ({len(doc.items)})",
              company_id=doc.company_id, entity=entity, entity_id=doc.id)
        db.commit()
    except ValueError as e:
        db.rollback()
        flash(request, f"Nie zapisano pozycji. {e}")
        return redirect(url)
    flash(request, "Zapisano pozycje.")
    return redirect(url)


# --- faktury --------------------------------------------------------------


LIST_LIMIT = 200

INVOICE_SORT = {
    "numer": scol("Numer", Invoice.issue_date, Invoice.seq, desc=True),
    "data": scol("Data", Invoice.issue_date, Invoice.seq, desc=True),
    "nabywca": scol("Nabywca", stext(Invoice.buyer_name)),
    "termin": scol("Termin", Invoice.due_date, desc=True),
    "netto": scol("Netto", Invoice.total_net, desc=True),
    "vat": scol("VAT", Invoice.total_vat, desc=True),
    "brutto": scol("Brutto", Invoice.total_gross, desc=True),
}


INVOICE_PAY_TABS = {"": "Wszystkie", "nieoplacone": "Niezapłacone", "po-terminie": "Po terminie", "oplacone": "Zapłacone"}


def _parse_day(v: str) -> dt.date | None:
    """Data z pola tekstowego: 5.11.2026, 5,11,2026 (klawiatura iPhone), 05.11.2026, 5-11-2026, 5/11/2026 albo 2026-11-05. Zla = brak filtra."""
    v = (v or "").strip()
    if not v:
        return None
    m = re.fullmatch(r"(\d{1,2})[.,\-/ ](\d{1,2})[.,\-/ ](\d{4})", v)
    try:
        if m:
            return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        return dt.date.fromisoformat(v)
    except ValueError:
        return None


def _invoice_filters(request: Request, db: Session, rodzaj: str, od: str, do: str, miesiac: str, q: str, ksef_f: str,
                     zaplata: str) -> dict:
    """Warunki listy faktur (wspolne dla listy i zestawienia do druku/PDF/CSV)."""
    company = current_company(request, db)
    cond = [Invoice.company_id == company.id]
    if rodzaj in INVOICE_KINDS:
        cond.append(Invoice.kind == rodzaj)
    start = end = None
    if miesiac and not (od or do):  # stary link ?miesiac=RRRR-MM (np. ze Startu)
        try:
            start, end = reports.month_range(dt.date.fromisoformat(miesiac + "-01"))
        except ValueError:
            pass
    else:
        start, end = _parse_day(od), _parse_day(do)
        if start and end and start > end:
            start, end = end, start
    if start:
        cond.append(Invoice.issue_date >= start)
    if end:
        cond.append(Invoice.issue_date <= end)
    if q:
        cond.append(global_search.invoice_cond(q))
    if ksef_f == "do-wyslania":
        cond += [Invoice.status == "issued", Invoice.kind != "proforma",
                 Invoice.ksef_status.in_(("", "rejected", "error"))]
    if zaplata not in INVOICE_PAY_TABS:
        zaplata = ""
    # jak w Naleznosciach: wystawione VAT, zaliczkowe i koncowe (bez proform, korekt i szkicow)
    payable = [Invoice.status == "issued", Invoice.kind.in_(payments.PAYABLE_KINDS)]
    pay_cond = {"nieoplacone": payable + [Invoice.paid < Invoice.total_gross],
                "po-terminie": payable + [Invoice.paid < Invoice.total_gross, Invoice.due_date < clock.today_local()],
                "oplacone": payable + [Invoice.paid >= Invoice.total_gross]}
    counts = {k: db.scalar(select(func.count()).select_from(Invoice).where(*cond, *pay_cond.get(k, []))) or 0
              for k in INVOICE_PAY_TABS}
    cond += pay_cond.get(zaplata, [])
    return dict(company=company, cond=cond, start=start, end=end, zaplata=zaplata, counts=counts)


@app.get("/faktury", response_class=HTMLResponse)
def invoice_list(request: Request, rodzaj: str = "", od: str = "", do: str = "", miesiac: str = "", q: str = "",
                 ksef_f: str = Query("", alias="ksef"), zaplata: str = "", wszystkie: int = 0,
                 db: Session = Depends(get_db)):
    f = _invoice_filters(request, db, rodzaj, od, do, miesiac, q, ksef_f, zaplata)
    company, cond = f["company"], f["cond"]
    count = f["counts"][f["zaplata"]]
    total = db.scalar(select(func.coalesce(func.sum(Invoice.total_gross), 0)).where(
        *cond, Invoice.status == "issued", Invoice.kind != "proforma")) or Decimal("0")
    to_pay = db.scalar(select(func.coalesce(func.sum(Invoice.total_gross - Invoice.paid), 0)).where(
        *cond, Invoice.status == "issued", Invoice.kind.in_(payments.PAYABLE_KINDS),
        Invoice.paid < Invoice.total_gross)) or Decimal("0")
    sorter = sorting.resolve(request, db, "faktury", INVOICE_SORT, "-data", Invoice.id)
    stmt = sorter.apply(select(Invoice).where(*cond))
    if not wszystkie:
        stmt = stmt.limit(LIST_LIMIT)
    invoices = db.scalars(stmt).all()
    del_actions = {i.id: invoice_delete_mod.action(db, i) for i in invoices}
    # parametry filtrow bez zakladki zaplaty (do linkow zakladek) i pelne (do zestawienia)
    base = {k: v for k, v in (("od", f["start"] and f["start"].isoformat()), ("do", f["end"] and f["end"].isoformat()),
                              ("rodzaj", rodzaj if rodzaj in INVOICE_KINDS else ""), ("q", q),
                              ("ksef", ksef_f if ksef_f == "do-wyslania" else "")) if v}
    full = dict(base, **({"zaplata": f["zaplata"]} if f["zaplata"] else {}))
    return render(request, db, "invoices.html", invoices=invoices, rodzaj=rodzaj, od=f["start"], do=f["end"], q=q,
                  total=total, to_pay=to_pay, ksef_f=ksef_f, count=count, limited=len(invoices) < count,
                  ksef_select=True, ksef_on=ksef.enabled(company), sorter=sorter, zaplata=f["zaplata"],
                  PAY_TABS=INVOICE_PAY_TABS, pay_counts=f["counts"], tab_qs=urlencode(base),
                  statement_qs=urlencode(full), presets=reports.presets(clock.today_local()),
                  del_actions=del_actions, list_url=str(request.url.path) + ("?" + request.url.query if request.url.query else ""))


STATEMENT_PDF_MAX = 500


@app.get("/faktury/zestawienie/{fmt}")
def invoice_statement(fmt: str, request: Request, rodzaj: str = "", od: str = "", do: str = "", miesiac: str = "",
                      q: str = "", ksef_f: str = Query("", alias="ksef"), zaplata: str = "",
                      db: Session = Depends(get_db)):
    """Zestawienie faktur dokladnie z biezacego widoku listy (wszystkie, bez limitu 200): druk, PDF, CSV."""
    if fmt not in ("druk", "pdf", "csv"):
        raise HTTPException(404)
    f = _invoice_filters(request, db, rodzaj, od, do, miesiac, q, ksef_f, zaplata)
    company = f["company"]
    sorter = sorting.resolve(request, db, "faktury", INVOICE_SORT, "-data", Invoice.id)
    if fmt == "pdf":
        # PDF (WeasyPrint) zuzywa ok. 0,3 MB pamieci na wiersz: 5 tys. faktur = ponad 1 GB i serwer pada.
        # Wiecej niz STATEMENT_PDF_MAX: komunikat z Drukuj (przegladarka zapisze PDF) i Excelem, bez generowania.
        n = db.scalar(select(func.count()).select_from(Invoice).where(*f["cond"])) or 0
        if n > STATEMENT_PDF_MAX:
            qs = request.url.query
            return HTMLResponse(
                templates.get_template("statement_too_big.html").render(
                    n=n, limit=STATEMENT_PDF_MAX, druk_url=f"/faktury/zestawienie/druk?{qs}",
                    csv_url=f"/faktury/zestawienie/csv?{qs}", back_url=f"/faktury?{qs}"))
    rows = db.scalars(sorter.apply(select(Invoice).where(*f["cond"]))).all()
    labels = [INVOICE_PAY_TABS[f["zaplata"]] if f["zaplata"] else "Wszystkie faktury"]
    if rodzaj in INVOICE_KINDS:
        labels.append(INVOICE_KINDS[rodzaj])
    if q:
        labels.append(f"szukane: „{q}”")
    if ksef_f == "do-wyslania":
        labels.append("KSeF: do wysłania")
    rep = reports.invoice_statement(rows, f["start"], f["end"], ", ".join(labels))
    fname = f"zestawienie-faktur-{company.short_name}-{f['start'] or 'od-poczatku'}-{f['end'] or clock.today_local()}"
    fname = "".join(ch if ch.isascii() and (ch.isalnum() or ch in "-_") else "_" for ch in fname)
    if fmt == "csv":
        return Response(reports.statement_csv(rep), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{fname}.csv"'})
    qs = request.url.query
    ctx = dict(rep=rep, title="Zestawienie faktur", subtitle=rep["filters"], partial="_invoice_statement.html",
               company=company, now=clock.now_local(), pdf_url=f"/faktury/zestawienie/pdf?{qs}",
               back_url=f"/faktury?{qs}", link=False)
    html = templates.get_template("report_doc.html").render(**ctx, for_pdf=fmt == "pdf")
    if fmt == "druk":
        return HTMLResponse(html)
    from weasyprint import HTML

    return Response(HTML(string=html, base_url=str(HERE)).write_pdf(), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{fname}.pdf"'})


@app.post("/faktury/ksef")
async def invoice_ksef_send_many(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    form = await request.form()
    ids = [int(x) for x in form.getlist("ids") if str(x).isdigit()]
    back = form.get("back") or "/faktury"
    if not back.startswith("/faktury"):
        back = "/faktury"
    if not ids:
        flash(request, "Zaznacz faktury do wysłania.")
        return redirect(back)
    res = ksef.send_many(db, web_actor(request), ids, company.id)
    parts = []
    if res["accepted"]:
        parts.append(f"KSeF przyjął {len(res['accepted'])}: {', '.join(res['accepted'])}")
    if res["pending"]:
        parts.append(f"w trakcie {len(res['pending'])}: {', '.join(res['pending'])} (sprawdź status za chwilę)")
    if res["failed"]:
        parts.append(f"nie poszło {len(res['failed'])}: {'; '.join(res['failed'])}")
    flash(request, ". ".join(parts) or "Nic nie wysłano.")
    return redirect(back)


def _form_context(db: Session, company: Company) -> dict:
    contractors = _contractors(db, company.id)
    cars = db.scalars(select(Car).where(Car.company_id == company.id).order_by(Car.id.desc())).all()
    # script_json: nazwa kontrahenta (np. z zamowienia ze sklepu) nie moze zamknac znacznika <script>
    contractors_json = script_json({
        c.id: dict(name=c.name, nip=c.nip, street=c.street, postal=c.postal_code, city=c.city, country=c.country or "PL",
                   email=c.email, invoice_email=c.invoice_email, phone=c.phone)
        for c in contractors
    })
    products = prod.search(db, company.id, active_only=True)
    products_json = script_json(prod.picker_json(products))
    return dict(contractors=contractors, cars=cars, contractors_json=contractors_json,
                products=products, products_json=products_json)


@app.get("/faktury/nowa", response_class=HTMLResponse)
def invoice_new(request: Request, rodzaj: str = "vat", auto: int | None = None, kontrahent: int = 0,
                marza: str = "", db: Session = Depends(get_db)):
    company = current_company(request, db)
    kind = rodzaj if rodzaj in NEW_KINDS else "vat"
    margin = marza if marza in MARGIN_PROCEDURES and kind in MARGIN_KINDS else ""
    today = clock.today_local()
    inv = Invoice(
        company_id=company.id,
        kind=kind,
        issue_date=today,
        sale_date=today,
        issue_place=company.issue_place or company.city,
        due_date=today + dt.timedelta(days=company.default_payment_days),
        payment_method="transfer",
        prices_gross=True,
        buyer_name="",
        buyer_nip="",
        buyer_address="",
        notes="",
        paid=Decimal("0"),
        correction_reason="",
        margin_procedure=margin,
    )
    inv.items = []
    buyer = _own(db, request, Contractor, kontrahent) if kontrahent else None
    payer = db.get(Contractor, buyer.invoice_buyer_id) if buyer is not None and buyer.invoice_buyer_id else None
    if payer is not None and payer.company_id == buyer.company_id:
        # Jednostka z karty ma nabywce (np. szkola -> powiat): nabywca to on, a jednostka jest odbiorca.
        recipient_mod.from_contractor(inv, buyer)
        buyer = payer
    if buyer is not None:
        inv.contractor_id, inv.buyer_name, inv.buyer_nip = buyer.id, buyer.name, buyer.nip
        inv.buyer_address, inv.buyer_country = "\n".join(buyer.address_lines), countries.norm(buyer.country)
    car = db.get(Car, auto) if auto else None
    if car and car.company_id == company.id:
        inv.car_id = car.id
        inv.items.append(
            InvoiceItem(
                name=car_item_name(car),
                quantity=Decimal("1"),
                unit="szt.",
                unit_price=car.asking_price or Decimal("0"),
                vat_rate="23",
                purchase_price=car.purchase_price if margin else None,
            )
        )
    return render(request, db, "invoice_form.html", inv=inv, **_form_context(db, company))


def _apply_form(db: Session, inv: Invoice, form) -> None:
    def date(name, required=True):
        v = form.get(name) or ""
        if not v:
            if required:
                raise ValueError("Brak daty.")
            return None
        return dt.date.fromisoformat(v)

    if inv.id is None:  # rodzaj ustala sie przy zakladaniu; korekta i koncowa powstaja z innych faktur
        kind = form.get("kind") or inv.kind or "vat"
        inv.kind = kind if kind in NEW_KINDS else "vat"
    # Procedura marzy: wybierana na fakturze VAT i proformie; korekta dziedziczy ja z faktury korygowanej.
    if inv.kind in ("vat", "proforma") and "margin_procedure" in form:
        mp = form.get("margin_procedure") or ""
        inv.margin_procedure = mp if mp in MARGIN_PROCEDURES else ""
    elif inv.kind not in MARGIN_KINDS:
        inv.margin_procedure = ""
    margin = bool(inv.margin_procedure)
    inv.issue_date = date("issue_date")
    inv.sale_date = date("sale_date")
    inv.due_date = date("due_date", required=False)
    inv.issue_place = form.get("issue_place", "").strip()
    inv.payment_method = form.get("payment_method", "transfer")
    if "brand_id" in form:  # marka (logo) wybrana w formularzu; tylko marki tej firmy
        b = brands_mod.own(db, inv.company_id, form.get("brand_id"))
        inv.brand_id = b.id if b else None
    if "bank_account_id" in form:
        bank_acc.choose(db, inv, inv.company_id, form.get("bank_account_id"))
    if inv.kind != "correction":  # korekta liczy ceny tak jak faktura korygowana
        inv.prices_gross = margin or form.get("prices_gross") == "1"
    inv.paid = calc.parse_decimal(form.get("paid"), Decimal("0"))
    inv.notes = form.get("notes", "").strip()
    if "internal_notes" in form:
        inv.internal_notes = form.get("internal_notes", "").strip()
    inv.buyer_name = form.get("buyer_name", "").strip()
    inv.buyer_nip = form.get("buyer_nip", "").replace("-", "").replace(" ", "").strip()
    inv.buyer_address = addr.from_form(form, "buyer_address")
    if "buyer_country" in form:
        inv.buyer_country = countries.norm(form.get("buyer_country"))
    if inv.kind == "correction":
        inv.correction_reason = form.get("correction_reason", "").strip()
    if inv.kind == "advance":
        inv.advance_gross = calc.parse_decimal(form.get("advance_gross"), None)
    inv.exemption_basis = (form.get("exemption_basis") or "").strip()[:256]
    inv.split_payment = form.get("split_payment") == "1"
    recipient_mod.apply_form(db, inv, form, inv.company_id)

    cid = form.get("contractor_id") or ""
    own = db.get(Contractor, int(cid)) if cid.isdigit() else None
    inv.contractor_id = own.id if own is not None and own.company_id == inv.company_id else None
    email = (form.get("buyer_email") or "").strip()[:200]
    invoice_email = (form.get("buyer_invoice_email") or "").strip()[:300]
    phone = (form.get("buyer_phone") or "").strip()[:40]
    if inv.contractor_id is None and form.get("save_contractor") == "1" and inv.buyer_name:
        street, postal, city, _ = addr.split(inv.buyer_address)
        c = Contractor(
            company_id=inv.company_id, name=inv.buyer_name, nip=inv.buyer_nip, is_company=bool(inv.buyer_nip),
            street=street[:200], postal_code=postal[:10], city=city[:100], email=email, phone=phone,
            invoice_email=invoice_email, country=inv.buyer_country or "PL",
            ksef_auto=_ksef_default(db.get(Company, inv.company_id)),
        )
        db.add(c)
        db.flush()
        inv.contractor_id = c.id
    elif own is not None and inv.contractor_id == own.id:
        # E-mail i telefon nabywcy to dane kontrahenta: zmiana na fakturze poprawia jego karte.
        if "buyer_email" in form and email != (own.email or ""):
            own.email = email
        if "buyer_phone" in form and phone != (own.phone or ""):
            own.phone = phone
        if "buyer_invoice_email" in form and invoice_email != (own.invoice_email or ""):
            own.invoice_email = invoice_email

    car_id = form.get("car_id") or ""
    inv.car_id = int(car_id) if car_id.isdigit() else None

    names = form.getlist("item_name")
    qtys = form.getlist("item_qty")
    units = form.getlist("item_unit")
    prices = form.getlist("item_price")
    rates = form.getlist("item_rate")
    purchases = form.getlist("item_purchase")
    product_ids = form.getlist("item_product")
    valid_products = set(db.scalars(select(Product.id).where(Product.company_id == inv.company_id)).all()) if any(product_ids) else set()
    # Pozycje "przed korekta" sa kopia faktury korygowanej i nie zmieniaja sie w formularzu.
    for it in [i for i in inv.items if not i.is_before]:
        inv.items.remove(it)
    for i, name in enumerate(names):
        name = name.strip()
        if not name:
            continue
        price = calc.parse_decimal(prices[i] if i < len(prices) else "", None)
        if price is None:
            raise ValueError(f"Brak ceny w pozycji „{name}”.")
        rate = rates[i] if i < len(rates) and rates[i] in VAT_RATES else "23"
        purchase = None
        if margin:
            purchase = calc.parse_decimal(purchases[i] if i < len(purchases) else "", None)
            if purchase is None:
                raise ValueError(f"Podaj cenę nabycia w pozycji „{name}” (procedura marży).")
            if rate not in MARGIN_RATES:
                raise ValueError(f"Pozycja „{name}”: w procedurze marży stawka VAT od marży to 23%, 8% albo 5%.")
        pid = product_ids[i] if i < len(product_ids) else ""
        pid = int(pid) if pid.isdigit() and int(pid) in valid_products else None
        inv.items.append(
            InvoiceItem(
                name=name,
                quantity=calc.parse_decimal(qtys[i] if i < len(qtys) else "", Decimal("1")),
                unit=(units[i] if i < len(units) else "").strip() or "szt.",
                unit_price=price,
                vat_rate=rate,
                product_id=pid,
                purchase_price=purchase,
            )
        )
    calc.recalculate(inv)


def _issued_msg(inv: Invoice) -> str:
    """Komunikat po wystawieniu: „proformę”, „korektę” albo „fakturę” (wlasciciel 2026-12-03)."""
    what = {"proforma": "proformę", "correction": "korektę"}.get(inv.kind, "fakturę")
    return f"Wystawiono {what} {inv.number}."


async def _save(request: Request, db: Session, inv: Invoice, is_new: bool):
    form = await request.form()
    company = current_company(request, db)
    try:
        _apply_form(db, inv, form)
        if is_new:
            db.add(inv)
        db.flush()
        if form.get("action") == "issue":
            numbering.issue(db, inv)
            audit(db, web_actor(request), "invoice.issue",
                  f"Wystawiono {inv.number} dla {inv.buyer_name} na {calc.format_money(inv.total_gross)} zł",
                  company_id=inv.company_id, entity="invoice", entity_id=inv.id)
        db.commit()
    except ValueError as e:
        db.rollback()
        ctx = _form_context(db, company)
        return render(request, db, "invoice_form.html", inv=inv, error=str(e), **ctx)
    flash(request, _issued_msg(inv) if inv.status == "issued" else "Zapisano szkic.")
    if inv.status == "issued":
        msg = ksef.auto_send(db, web_actor(request), inv)
        if msg:
            flash(request, msg)
    return redirect(f"/faktury/{inv.id}")


@app.post("/faktury/nowa")
async def invoice_create(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    inv = Invoice(company_id=company.id, kind="vat", correction_reason="")
    inv.company = company
    inv.items = []
    return await _save(request, db, inv, is_new=True)


def get_invoice(db: Session, request: Request, invoice_id: int) -> Invoice:
    inv = db.get(Invoice, invoice_id)
    if inv is None:
        raise HTTPException(404, "Nie ma takiej faktury.")
    # Link do faktury drugiej firmy (np. od Claude) przelacza firme.
    request.session["company_id"] = inv.company_id
    return inv


@app.get("/faktury/{invoice_id}", response_class=HTMLResponse)
def invoice_view(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    inv = get_invoice(db, request, invoice_id)
    corrections = db.scalars(
        select(Invoice).where(Invoice.related_id == inv.id).order_by(Invoice.issue_date, Invoice.id)
    ).all()
    url = ksef.qr_url(inv)
    bank_payments = bank.invoice_bank_payments(db, inv.id)
    deliveries = db.scalars(select(Delivery).where(Delivery.invoice_id == inv.id).order_by(Delivery.id)).all()
    mails = db.scalars(select(MailMessage).where(MailMessage.invoice_id == inv.id, mail_visible())
                       .order_by(MailMessage.date.desc()).limit(20)).all()
    return render(request, db, "invoice_view.html", inv=inv, summary=calc.invoice_summary(inv), derived=corrections,
                  today_iso=clock.today_local().isoformat(),
                  bank_payments=bank_payments, mails=mails, deliveries=deliveries, has_mail=_company_accounts(db, inv.company_id) != [],
                  ksef_enabled=ksef.enabled(inv.company), ksef_can_send=ksef.can_send(inv),
                  ksef_label=ksef.status_label(inv), ksef_url=url, ksef_qr=ksef_qr.svg(url) if url else "",
                  pay=online_pay.view_info(db, auth.base_url(request), invoice=inv),
                  del_action=invoice_delete_mod.action(db, inv))


@app.get("/faktury/{invoice_id}/edytuj", response_class=HTMLResponse)
def invoice_edit(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    inv = get_invoice(db, request, invoice_id)
    if not _editable_invoice(inv):
        flash(request, "Wystawionej faktury nie można zmieniać. Zmiany robi się fakturą korygującą.")
        return redirect(f"/faktury/{inv.id}")
    return render(request, db, "invoice_form.html", inv=inv, **_form_context(db, inv.company),
                  proforma_vat=_proforma_vat(db, inv))


def _editable_invoice(inv: Invoice) -> bool:
    """Szkic zawsze; wystawiona tylko proforma (nie jest faktura VAT i nie idzie do KSeF, wlasciciel 2026-12-03)."""
    return inv.status == "draft" or inv.kind == "proforma"


def _proforma_vat(db: Session, inv: Invoice) -> Invoice | None:
    if inv.kind != "proforma" or inv.status != "issued":
        return None
    return db.scalar(select(Invoice).where(Invoice.related_id == inv.id, Invoice.kind == "vat").order_by(Invoice.id).limit(1))


@app.post("/faktury/{invoice_id}/edytuj")
async def invoice_update(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    inv = get_invoice(db, request, invoice_id)
    if not _editable_invoice(inv):
        raise HTTPException(409, "Faktura jest już wystawiona.")
    if inv.status == "issued":
        return await _save_issued_proforma(request, db, inv)
    return await _save(request, db, inv, is_new=False)


async def _save_issued_proforma(request: Request, db: Session, inv: Invoice):
    """Zmiana wystawionej proformy: numer zostaje, data tylko w tym samym okresie numeracji."""
    form = await request.form()
    old_date = inv.issue_date
    try:
        _apply_form(db, inv, form)
        if not inv.items:
            raise ValueError("Faktura nie ma pozycji.")
        if not inv.buyer_name.strip():
            raise ValueError("Brak nabywcy.")
        if numbering.period_for(inv.company, inv.issue_date) != numbering.period_for(inv.company, old_date):
            okres = "miesiącu" if inv.company.numbering_reset == "month" else "roku"
            raise ValueError(f"Datę wystawienia można zmienić tylko w tym samym {okres}, z którego jest numer "
                             f"{inv.number} (inaczej numer nie pasowałby do daty).")
        db.flush()
        audit(db, web_actor(request), "invoice.edit",
              f"Zmieniono wystawioną proformę {inv.number} ({inv.buyer_name}, {calc.format_money(inv.total_gross)} zł)",
              company_id=inv.company_id, entity="invoice", entity_id=inv.id)
        db.commit()
    except ValueError as e:
        db.rollback()
        return render(request, db, "invoice_form.html", inv=inv, error=str(e), proforma_vat=_proforma_vat(db, inv),
                      **_form_context(db, inv.company))
    msg = f"Zapisano zmiany w proformie {inv.number}."
    vat = _proforma_vat(db, inv)
    if vat is not None:
        msg += f" Faktura VAT {vat.display_number} z tej proformy nie zmieniła się sama."
    flash(request, msg)
    return redirect(f"/faktury/{inv.id}")


@app.post("/faktury/{invoice_id}/wystaw")
def invoice_issue(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    inv = get_invoice(db, request, invoice_id)
    try:
        numbering.issue(db, inv)
        audit(db, web_actor(request), "invoice.issue",
              f"Wystawiono {inv.number} dla {inv.buyer_name} na {calc.format_money(inv.total_gross)} zł",
              company_id=inv.company_id, entity="invoice", entity_id=inv.id)
        db.commit()
        flash(request, _issued_msg(inv))
    except ValueError as e:
        db.rollback()
        flash(request, str(e))
        return redirect(f"/faktury/{inv.id}")
    msg = ksef.auto_send(db, web_actor(request), inv)
    if msg:
        flash(request, msg)
    return redirect(f"/faktury/{inv.id}")


@app.post("/faktury/{invoice_id}/zaplacona")
def invoice_mark_paid(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    inv = get_invoice(db, request, invoice_id)
    try:
        p = payments.add_payment(db, inv, inv.to_pay, note="Oznaczono jako zapłaconą")
    except ValueError as e:
        flash(request, str(e))
        return redirect(f"/faktury/{inv.id}")
    audit(db, web_actor(request), "invoice.paid", f"{inv.number}: zapłacono {calc.format_money(p.amount)} zł",
          company_id=inv.company_id, entity="invoice", entity_id=inv.id)
    db.commit()
    flash(request, "Oznaczono jako zapłaconą.")
    return redirect(_back(request, f"/faktury/{inv.id}"))


def _back(request: Request, default: str) -> str:
    """Powrot na liste naleznosci, gdy akcja byla wywolana stamtad (tylko wlasne sciezki)."""
    ref = request.headers.get("referer") or ""
    base = str(request.base_url)
    if ref.startswith(base + "naleznosci"):
        return "/" + ref[len(base):]
    return default


@app.post("/faktury/{invoice_id}/wplata")
async def invoice_add_payment(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    inv = get_invoice(db, request, invoice_id)
    form = await request.form()
    try:
        amount = calc.parse_decimal(form.get("amount"), None)
        try:
            date = dt.date.fromisoformat(form.get("date") or "")
        except ValueError:
            date = clock.today_local()
        p = payments.add_payment(db, inv, amount, date, form.get("method") or "transfer", (form.get("note") or "").strip())
    except ValueError as e:
        db.rollback()
        flash(request, str(e))
        return redirect(_back(request, f"/faktury/{inv.id}"))
    audit(db, web_actor(request), "invoice.paid",
          f"{inv.number}: wpłata {calc.format_money(p.amount)} zł ({p.date:%d.%m.%Y}, {p.method_label})",
          company_id=inv.company_id, entity="invoice", entity_id=inv.id)
    db.commit()
    flash(request, f"Zapisano wpłatę {calc.format_money(p.amount)} zł. Pozostało {calc.format_money(max(inv.to_pay, 0))} zł.")
    return redirect(_back(request, f"/faktury/{inv.id}"))


@app.post("/faktury/{invoice_id}/wplata/{payment_id}/usun")
def invoice_delete_payment(invoice_id: int, payment_id: int, request: Request, db: Session = Depends(get_db)):
    inv = get_invoice(db, request, invoice_id)
    try:
        p = payments.delete_payment(db, inv, payment_id)
    except ValueError as e:
        flash(request, str(e))
        return redirect(f"/faktury/{inv.id}")
    audit(db, web_actor(request), "invoice.unpaid", f"{inv.number}: usunięto wpłatę {calc.format_money(p.amount)} zł",
          company_id=inv.company_id, entity="invoice", entity_id=inv.id)
    db.commit()
    flash(request, "Usunięto wpłatę.")
    return redirect(f"/faktury/{inv.id}")


RECEIVABLE_SORT = {
    "faktura": scol("Data faktury", Invoice.issue_date, Invoice.seq, desc=True),
    "nabywca": scol("Nabywca", stext(Invoice.buyer_name)),
    "termin": scol("Termin", Invoice.due_date),
    "kwota": scol("Do zapłaty", Invoice.total_gross - Invoice.paid, desc=True),
    "przypomnienia": scol("Przypomnienia", Invoice.last_reminder_at, desc=True),
}


@app.get("/naleznosci", response_class=HTMLResponse)
def receivables_view(request: Request, filtr: str = "", q: str = "", db: Session = Depends(get_db)):
    company = current_company(request, db)
    filtr = filtr if filtr in payments.FILTERS else ""
    sorter = sorting.resolve(request, db, "naleznosci", RECEIVABLE_SORT, "termin", Invoice.id)
    rows = payments.receivables(db, company, filtr, q, order=sorter.order_by())
    # Sumy u gory: cala firma, a przy wyszukiwaniu (np. z karty kontrahenta) tylko to, co pasuje do wyszukiwania;
    # zakladki (po terminie, 7 dni) nie zmieniaja sum, tylko liste.
    everything = rows if not filtr else payments.receivables(db, company, q=q)
    return render(request, db, "receivables.html", rows=rows, filtr=filtr, q=q, FILTERS=payments.FILTERS,
                  total=payments.summary(everything), shown=payments.summary(rows), today=clock.today_local(),
                  has_mail=_company_accounts(db, company.id) != [], sorter=sorter)


def _list_back(form, default: str = "/faktury") -> str:
    """Powrot na liste faktur z tymi samymi filtrami (tylko wlasne sciezki /faktury)."""
    back = str(form.get("back") or "")
    return back if back.startswith("/faktury") and not back.startswith("//") else default


@app.post("/faktury/{invoice_id}/usun")
async def invoice_delete(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    inv = get_invoice(db, request, invoice_id)
    form = await request.form()
    back = _list_back(form)
    try:
        if inv.status == "draft":
            services.delete_draft(db, web_actor(request), inv)
            flash(request, "Usunięto szkic.")
        else:
            number = invoice_delete_mod.delete_issued(db, web_actor(request), inv)
            flash(request, f"Usunięto fakturę {number}. Wpis jest w dzienniku zmian.")
    except ServiceError as e:
        flash(request, str(e))
        return redirect(f"/faktury/{invoice_id}")
    return redirect(back)


@app.post("/faktury/{invoice_id}/korekta-zero")
def invoice_zero_correction(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    return _derive(request, db, invoice_id, invoice_delete_mod.zero_correction,
                   "Szkic korekty do zera: wszystkie pozycje po korekcie mają ilość 0. Sprawdź i kliknij Wystaw.")


def _derive(request: Request, db: Session, invoice_id: int, fn, done: str):
    get_invoice(db, request, invoice_id)
    try:
        inv = fn(db, web_actor(request), invoice_id)
    except ServiceError as e:
        flash(request, str(e))
        return redirect(f"/faktury/{invoice_id}")
    flash(request, done)
    return redirect(f"/faktury/{inv.id}/edytuj")


@app.post("/faktury/{invoice_id}/korekta")
def invoice_correction(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    return _derive(request, db, invoice_id, services.start_correction,
                   "Szkic korekty: zmień pozycje „po korekcie” i wpisz przyczynę.")


@app.post("/faktury/{invoice_id}/z-proformy")
def invoice_from_proforma(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    return _derive(request, db, invoice_id, services.start_from_proforma, "Szkic faktury VAT z proformy.")


@app.post("/faktury/{invoice_id}/koncowa")
def invoice_final(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    return _derive(request, db, invoice_id, services.start_final,
                   "Szkic faktury końcowej: całe zamówienie minus otrzymane zaliczki.")


@app.post("/faktury/{invoice_id}/kopiuj")
def invoice_copy(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    src = get_invoice(db, request, invoice_id)
    if src.kind not in NEW_KINDS:
        flash(request, "Tę fakturę można skorygować, ale nie skopiować.")
        return redirect(f"/faktury/{src.id}")
    today = clock.today_local()
    inv = Invoice(
        company_id=src.company_id, kind=src.kind, advance_gross=src.advance_gross, correction_reason="", issue_date=today, sale_date=today,
        issue_place=src.issue_place, due_date=today + dt.timedelta(days=src.company.default_payment_days),
        payment_method=src.payment_method, prices_gross=src.prices_gross, contractor_id=src.contractor_id,
        buyer_name=src.buyer_name, buyer_nip=src.buyer_nip, buyer_address=src.buyer_address, buyer_country=src.buyer_country, notes=src.notes,
        internal_notes=src.internal_notes or "", paid=Decimal("0"), margin_procedure=src.margin_procedure or "",
    )
    recipient_mod.copy(src, inv)
    inv.items = [
        InvoiceItem(name=i.name, quantity=i.quantity, unit=i.unit, unit_price=i.unit_price, vat_rate=i.vat_rate,
                    product_id=i.product_id, purchase_price=i.purchase_price)
        for i in src.after_items
    ]
    inv.company = src.company
    bank_acc.copy_if_current(db, src, inv)
    calc.recalculate(inv)
    db.add(inv)
    db.commit()
    flash(request, "Utworzono szkic na podstawie faktury.")
    return redirect(f"/faktury/{inv.id}/edytuj")


@app.get("/faktury/{invoice_id}/pdf")
def invoice_pdf(invoice_id: int, request: Request, db: Session = Depends(get_db), pobierz: int = 0):
    inv = get_invoice(db, request, invoice_id)
    online_pay.ensure_pdf_link(db, inv)
    db.commit()
    data = pdf.render_invoice(inv)
    filename = (inv.number or f"szkic-{inv.id}").replace("/", "-") + ".pdf"
    disposition = "attachment" if pobierz else "inline"
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'{disposition}; filename="{filename}"'})


# --- KSeF -------------------------------------------------------------------


@app.post("/faktury/{invoice_id}/ksef")
def invoice_ksef_send(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    inv = get_invoice(db, request, invoice_id)
    try:
        inv = ksef.send(db, web_actor(request), inv.id)
        if inv.ksef_status == "accepted":
            flash(request, f"KSeF przyjął fakturę {inv.number}. Numer KSeF: {inv.ksef_number}")
        elif inv.ksef_status == "sent":
            flash(request, "KSeF jeszcze przetwarza fakturę. Sprawdź status za chwilę.")
        else:
            flash(request, f"KSeF odrzucił fakturę: {inv.ksef_message}")
    except ServiceError as e:
        flash(request, str(e))
    return redirect(f"/faktury/{invoice_id}")


@app.post("/faktury/{invoice_id}/ksef/status")
def invoice_ksef_refresh(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    inv = get_invoice(db, request, invoice_id)
    try:
        inv = ksef.refresh(db, web_actor(request), inv.id)
        flash(request, f"Status KSeF: {ksef.status_label(inv)} {inv.ksef_number}".strip())
    except ServiceError as e:
        flash(request, str(e))
    return redirect(f"/faktury/{invoice_id}")


@app.get("/faktury/{invoice_id}/ksef/xml")
def invoice_ksef_xml(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    """Wyslany plik XML, a przed wysylka podglad (bez zapisu)."""
    inv = get_invoice(db, request, invoice_id)
    if inv.ksef_xml:
        data = inv.ksef_xml.encode("utf-8")
    else:
        try:
            data = ksef.preview_xml(inv)
        except ServiceError as e:
            return Response(str(e), status_code=422, media_type="text/plain; charset=utf-8")
        if inv.ksef_number:
            # Faktura wyslana do KSeF innym programem (np. Firmao): to nie jest plik, ktory poszedl do KSeF.
            note = ("<!-- PODGLĄD, nie wysłany z Sygnavo: faktura trafiła do KSeF z innego programu "
                    f"(numer KSeF {inv.ksef_number}); ten plik zbudowano teraz z danych faktury w Sygnavo. -->\n")
            head, sep, rest = data.partition(b"?>")
            data = head + sep + b"\n" + note.encode("utf-8") + rest.lstrip(b"\n") if sep else note.encode("utf-8") + data
    name = (inv.number or f"szkic-{inv.id}").replace("/", "-") + ".xml"
    return Response(data, media_type="application/xml", headers={"Content-Disposition": f'inline; filename="{name}"'})


@app.get("/faktury/{invoice_id}/ksef/upo")
def invoice_ksef_upo(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    inv = get_invoice(db, request, invoice_id)
    if not inv.ksef_upo:
        raise HTTPException(404)
    name = "UPO-" + (inv.number or str(inv.id)).replace("/", "-") + ".xml"
    return Response(inv.ksef_upo, media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


# --- kontrahenci ----------------------------------------------------------


CONTRACTOR_SORT = {
    # Lista pokazuje nazwe skrocona (gdy jest), wiec po niej tez sortujemy.
    "nazwa": scol("Nazwa", stext(func.coalesce(func.nullif(Contractor.short_name, ""), Contractor.name))),
    "nip": scol("NIP", Contractor.nip),
    "miasto": scol("Miasto", stext(Contractor.city)),
    "telefon": scol("Telefon", Contractor.phone),
}


@app.get("/kontrahenci", response_class=HTMLResponse)
def contractor_list(request: Request, q: str = "", widok: str = "", db: Session = Depends(get_db)):
    stmt = select(Contractor).where(Contractor.company_id == current_company(request, db).id)
    if widok == "kontakt":
        stmt = stmt.where(Contractor.next_contact.is_not(None), Contractor.next_contact <= clock.today_local())
    elif widok in CUSTOMER_TYPES:
        stmt = stmt.where(Contractor.customer_type == widok)
    if q:
        stmt = stmt.where(global_search.contractor_cond(q))
    sorter = sorting.resolve(request, db, "kontrahenci", CONTRACTOR_SORT, "nazwa", Contractor.id)
    return render(request, db, "contractors.html", contractors=db.scalars(sorter.apply(stmt)).all(), q=q,
                  widok=widok, CUSTOMER_TYPES=CUSTOMER_TYPES, today=clock.today_local(), sorter=sorter)


CONTRACTOR_FIELDS = ["name", "short_name", "nip", "pesel", "street", "postal_code", "city", "country", "email", "invoice_email", "phone", "website",
                     "notes", "regon", "krs", "bank_account", "corr_address"]


def _ksef_default(company) -> bool:
    from .ksef import service as ksef
    return bool(company) and ksef.enabled(company)


@app.get("/kontrahenci/nowy", response_class=HTMLResponse)
def contractor_new(request: Request, db: Session = Depends(get_db)):
    from .ksef import service as ksef
    # Nowy kontrahent: "KSeF automatycznie" zaznaczone od razu, gdy firma ma wlaczony KSeF (decyzja wlasciciela)
    return render(request, db, "contractor_form.html",
                  c=Contractor(is_company=True, country="PL", ksef_auto=ksef.enabled(current_company(request, db))))


@app.get("/kontrahenci/po-nip")
def contractor_by_nip(request: Request, nip: str = "", pomin: int = 0, db: Session = Depends(get_db)):
    """Podpowiedzi kontrahentow po cyfrach NIP (pole NIP w formularzach dziala jak pole nazwy).
    Myslniki, spacje i prefiks PL sa pomijane; wystarcza 3 cyfry."""
    digits = re.sub(r"\D", "", nip)
    if len(digits) < 3:
        return JSONResponse([])
    rows = db.execute(select(Contractor.id, Contractor.name, Contractor.nip, Contractor.city, Contractor.street,
                             Contractor.postal_code, Contractor.bank_account)
                      .where(Contractor.company_id == current_company(request, db).id, Contractor.nip != "")
                      .order_by(Contractor.name)).all()
    out = []
    for r in rows:
        if r.id == pomin or digits not in re.sub(r"\D", "", r.nip or ""):
            continue
        out.append({"id": r.id, "name": r.name, "nip": r.nip, "city": r.city or "", "street": r.street or "",
                    "postal_code": r.postal_code or "", "bank_account": r.bank_account or ""})
        if len(out) >= 12:
            break
    return JSONResponse(out)


def _contractor_email_options(db: Session, company_id: int, contractor_id: int, q: str) -> list[dict]:
    """Pole "Do" przy kontrahencie (karta kontrahenta, mail z jego faktury/oferty): jego adresy i WSZYSTKIE jego osoby
    z zakladki Osoby, od razu po kliknieciu w pole (bez wpisywania), zawezane tym, co wpisano (fragment imienia,
    nazwiska albo adresu, bez wielkosci liter i polskich znakow). Osoba bez adresu e-mail jest na liscie, ale
    nie da sie jej wybrac (podpowiedz mowi, zeby uzupelnic adres w karcie osoby)."""
    c = db.get(Contractor, contractor_id) if contractor_id else None
    if c is None or c.company_id != company_id:
        return []
    words = search.fold(q).split()

    def hit(*texts: str) -> bool:
        f = " ".join(search.fold(t) for t in texts if t)
        return all(w in f for w in words)

    out, seen = [], set()
    people = sorted(c.contacts, key=lambda p: (not (p.email or "").strip(), search.fold(p.last_name), search.fold(p.first_name), p.id))
    for p in people:
        addrs = [a.strip() for a in (p.email or "").replace(";", ",").split(",") if a.strip()]
        if not hit(p.first_name, p.last_name, p.position, p.email):
            continue
        if not addrs:
            out.append({"label": p.name, "email": "", "disabled": True, "url": f"/kontakty/{p.id}",
                        "sub": "brak adresu e-mail – uzupełnij w karcie osoby"})
            continue
        for a in addrs:
            if a.lower() in seen:
                continue
            seen.add(a.lower())
            out.append({"label": f"{p.name} <{a}>", "email": a, "url": "", "sub": p.position or "Osoba kontrahenta"})
    for a, what in [(x, "E-mail kontrahenta") for x in (c.email or "").replace(";", ",").split(",")] + \
            [(x, "E-mail do faktur") for x in (c.invoice_email or "").replace(";", ",").split(",")]:
        a = a.strip()
        if a and a.lower() not in seen and hit(c.name, c.short_name, a):
            seen.add(a.lower())
            out.append({"label": f"{c.short_name or c.name} <{a}>", "email": a, "url": "", "sub": what})
    has_mail = any((p.email or "").strip() for p in c.contacts) or (c.email or "").strip() or (c.invoice_email or "").strip()
    if not has_mail:
        # Kontrahent bez zadnego adresu: lista mowi to wprost zamiast nie pokazywac nic (wygladalo jak blad).
        out.append({"label": "+ Dodaj osobę z adresem e-mail", "email": "", "go": f"/kontakty/nowy?kontrahent={c.id}",
                    "url": "", "add": True,
                    "sub": "Ten kontrahent nie ma jeszcze osób z adresem e-mail (zakładka Osoby). Otworzy się w nowej karcie."})
    return out


@app.get("/szukaj/podpowiedzi")
def search_suggestions(request: Request, q: str = "", typ: str = "kontrahent", kontrahent: int = 0,
                       db: Session = Depends(get_db)):
    """Lista podpowiedzi pod kazda wyszukiwarka (static/livesearch.js): kontrahenci albo produkty biezacej firmy.
    Od 2 znakow, bez wielkosci liter i polskich znakow, w dowolnym miejscu nazwy albo po cyfrach NIP/EAN.
    Gdy w biezacej firmie nic nie ma, "inne" mowi, w ktorej firmie organizacji sa trafienia (szukamy per firma)."""
    company = current_company(request, db)
    own = _contractor_email_options(db, company.id, kontrahent, q) if typ == "email" and kontrahent else []
    if len(search.fold(q).strip()) < 2:
        return JSONResponse({"items": own, "inne": [], "firma": company.short_name})
    key = search.fold(q).strip()

    def rank(name: str) -> tuple:
        f = search.fold(name)
        return (not f.startswith(key), not any(w.startswith(key) for w in f.split()), f)

    if typ == "email":
        # Pole "Do" w poczcie: kontrahenci i ich osoby kontaktowe, ktore maja adres e-mail.
        cond = [search.match(q, Contractor.name, Contractor.short_name, Contractor.email, Contractor.invoice_email, nip_cols=(Contractor.nip,)),
                or_(Contractor.email != "", Contractor.invoice_email != "")]
        found = [(c.name, c.email or c.invoice_email, c.name, f"/kontrahenci/{c.id}") for c in db.scalars(
            select(Contractor).where(Contractor.company_id == company.id, *cond).order_by(Contractor.name).limit(40))]
        found += [(f"{p.first_name} {p.last_name}".strip(), p.email, (p.contractor.name if p.contractor else ""), "")
                  for p in db.scalars(select(Contact).outerjoin(Contractor, Contact.contractor_id == Contractor.id).where(
                      Contact.company_id == company.id, Contact.email != "",
                      search.match(q, Contact.first_name, Contact.last_name, Contact.email, Contractor.name, Contractor.short_name,
                                   nip_cols=(Contractor.nip,)))
                      .order_by(Contact.last_name).limit(40))]
        seen, items = {o["email"].lower() for o in own if o.get("email")}, []
        for label, email, firm, url in sorted(found, key=lambda x: rank(x[0])):
            if email.lower() in seen or (own and all(x.strip().lower() in seen
                                                     for x in re.split(r"[,;]", email) if x.strip())):
                continue
            seen.add(email.lower())
            items.append({"label": f"{label} <{email}>", "email": email, "url": url,
                          "sub": firm if firm and firm != label else ""})
        items = own + items[:10]
        model, owner = Contractor, Contractor.company_id
    elif typ == "produkt":
        cond = [search.match(q, Product.code, Product.name, Product.ean)]
        rows = db.scalars(select(Product).where(Product.company_id == company.id, *cond)
                          .order_by(Product.active.desc(), Product.name).limit(60)).all()
        rows = sorted(rows, key=lambda p: (not p.active, *rank(p.name)))[:10]
        items = [{"id": p.id, "label": p.name, "sub": " · ".join(x for x in (p.code, p.ean) if x),
                  "url": f"/produkty/{p.id}"} for p in rows]
        model, owner = Product, Product.company_id
    elif typ == "klient":
        # Panel Sygnavo: klienci abonamentu (organizacje) po nazwie, firmie albo NIP-ie. Tylko operator.
        from . import operator_panel

        if not operator_panel.is_operator(db, request):
            return JSONResponse({"items": [], "inne": [], "firma": company.short_name})
        rows = [r for r in operator_panel._org_rows(db) if operator_panel._match(r, q)]
        rows = sorted(rows, key=lambda r: rank(r["org"].name))[:10]
        plans = features.plan_names(db)
        items = [{"id": r["org"].id, "label": r["org"].name, "url": f"/operator/klient/{r['org'].id}",
                  "sub": " · ".join(x for x in (", ".join(f"{n} NIP {nip}" if nip else n for n, nip in r["firms"]),
                                                plans.get(r["org"].plan, (r["org"].plan,))[0]) if x)} for r in rows]
        return JSONResponse({"items": items, "inne": [], "firma": company.short_name})
    elif typ == "pracownik":
        # Kartoteka pracownikow (modul Pracownicy): tylko dla rol, ktore moga ja otworzyc.
        from .models import Employee

        if not _can_open_for(request, db)("/pracownicy"):
            return JSONResponse({"items": [], "inne": [], "firma": company.short_name})
        cond = [search.match(q, Employee.first_name, Employee.last_name, Employee.position, Employee.email,
                             Employee.phone)]
        rows = db.scalars(select(Employee).where(Employee.company_id == company.id, *cond)
                          .order_by(Employee.active.desc(), Employee.last_name).limit(60)).all()
        rows = sorted(rows, key=lambda e: (not e.active, *min(rank(e.name), rank(f"{e.last_name} {e.first_name}"))))[:10]
        items = [{"id": e.id, "label": e.name, "url": f"/pracownicy/{e.id}", "name": e.name,
                  "sub": " · ".join(x for x in (e.position, "" if e.active else "zakończona współpraca") if x)}
                 for e in rows]
        model, owner = Employee, Employee.company_id
    elif typ == "rezerwacja":
        # Rezerwacje apartamentow (modul Apartamenty): gosc (nazwa, telefon, e-mail) albo nazwa apartamentu.
        from .models import Apartment, Reservation

        if not _can_open_for(request, db)("/apartamenty"):
            return JSONResponse({"items": [], "inne": [], "firma": company.short_name})
        cond = [search.match(q, Contractor.name, Contractor.short_name, Contractor.phone, Contractor.phone2,
                             Contractor.email, Apartment.name)]
        rows = db.scalars(select(Reservation).join(Apartment, Apartment.id == Reservation.apartment_id)
                          .outerjoin(Contractor, Contractor.id == Reservation.contractor_id)
                          .where(Reservation.company_id == company.id, *cond)
                          .order_by(Reservation.date_from.desc()).limit(10)).all()
        items = [{"id": r.id, "label": r.guest_label, "url": f"/apartamenty/rezerwacje/{r.id}", "name": r.guest_label,
                  "sub": f"{r.apartment.name} · {r.date_from:%d.%m}–{r.date_to:%d.%m.%Y} · {r.status_label}"}
                 for r in rows]
        model, owner = Reservation, Reservation.company_id
        cond = [Reservation.id.in_([r.id for r in rows] or [0])]
    else:
        cond = [search.match(q, Contractor.name, Contractor.short_name, Contractor.city, nip_cols=(Contractor.nip,))]
        rows = db.scalars(select(Contractor).where(Contractor.company_id == company.id, *cond)
                          .order_by(Contractor.name).limit(60)).all()
        rows = sorted(rows, key=lambda c: min(rank(c.name), rank(c.short_name or c.name)))[:10]
        items = [{"id": c.id, "label": c.name, "url": f"/kontrahenci/{c.id}",
                  "sub": " · ".join(x for x in (c.short_name or "", f"NIP {c.nip}" if c.nip else "", c.city or "") if x),
                  "name": c.name, "nip": c.nip or "", "email": c.invoice_email or c.email or "",
                  "account": c.bank_account or "", "street": c.street or "", "postal_code": c.postal_code or "",
                  "city": c.city or ""} for c in rows]
        model, owner = Contractor, Contractor.company_id
    inne = []
    if not items:
        for other in users_mod.org_companies(db, request.session.get("org_id")):
            if other.id == company.id:
                continue
            n = db.scalar(select(func.count()).select_from(model).where(owner == other.id, *cond)) or 0
            if n:
                inne.append({"id": other.id, "name": other.short_name, "n": n})
    return JSONResponse({"items": items, "inne": inne, "firma": company.short_name})


def _can_open_for(request: Request, db: Session):
    """To samo co can_open w szablonach: rola i moduly planu organizacji."""
    org = db.get(users_mod.Organisation, request.session.get("org_id") or 0)
    blocked = features.blocked_paths(org)
    role = request.session.get("role", "wlasciciel")
    return lambda path: users_mod.can_open(role, path) and not (blocked and path.startswith(blocked))


@app.get("/szukaj/wszystko")
def search_everything(request: Request, q: str = "", db: Session = Depends(get_db)):
    """Wyszukiwarka calego programu (gorny pasek): kontrahenci, osoby kontaktowe, maile biezacej firmy.
    Gdy w biezacej firmie nic nie ma, "inne" mowi, w ktorej firmie organizacji sa trafienia."""
    company = current_company(request, db)
    can = _can_open_for(request, db)
    q = q.strip()[:120]
    groups = global_search.run(db, company.id, q, can)
    inne = []
    if groups and not any(g["total"] for g in groups):
        for other in users_mod.org_companies(db, request.session.get("org_id")):
            if other.id != company.id:
                n = global_search.count_only(db, other.id, q, can)
                if n:
                    inne.append({"id": other.id, "name": other.short_name, "n": n})
    return JSONResponse({"q": q, "groups": groups, "inne": inne, "firma": company.short_name},
                        headers={"Cache-Control": "no-store"})


def _issue_order(model) -> tuple:
    """Kolejnosc dokumentow jak na listach z kolumna Data: najnowsze na gorze, a w tym samym dniu wg numeru
    (kolejnosc wystawienia), szkice bez numeru na koncu dnia, na koniec id. Wlasciciel 2026-12-03: na karcie
    kontrahenta WZ z jednego dnia staly w przypadkowej kolejnosci (003, 005, 004)."""
    return (model.issue_date.desc(), model.seq.desc().nulls_last(), model.id.desc())


@app.get("/kontrahenci/{cid}", response_class=HTMLResponse)
def contractor_edit(cid: int, request: Request, db: Session = Depends(get_db)):
    c = _own(db, request, Contractor, cid)
    if c is None:
        raise HTTPException(404)
    invoices = db.scalars(select(Invoice).where(Invoice.contractor_id == cid)
                          .order_by(*_issue_order(Invoice)).limit(100)).all()
    mail_stmt = _contractor_mail_stmt(db, c, current_company(request, db).id)
    mails = db.scalars(mail_stmt.options(selectinload(MailMessage.attachments).defer(MailAttachment.blob))
                       .order_by(MailMessage.date.desc().nulls_last()).limit(25)).all() \
        if mail_stmt is not None else []
    mail_count = db.scalar(select(func.count()).select_from(mail_stmt.subquery())) if mail_stmt is not None else 0
    offer_rows = db.scalars(select(Offer).where(Offer.contractor_id == cid,
                                                Offer.company_id == current_company(request, db).id)
                            .order_by(*_issue_order(Offer)).limit(50)).all()
    deliveries = db.scalars(select(Delivery).where(Delivery.contractor_id == cid,
                                                   Delivery.company_id == current_company(request, db).id)
                            .order_by(*_issue_order(Delivery)).limit(30)).all()
    equipment = db.scalars(select(Equipment).where(Equipment.contractor_id == cid,
                                                   Equipment.company_id == current_company(request, db).id)
                           .order_by(Equipment.active.desc(), Equipment.name)).all()
    contracts = db.scalars(select(RecurringInvoice).where(RecurringInvoice.contractor_id == cid,
                                                          RecurringInvoice.company_id == current_company(request, db).id)
                           .order_by(RecurringInvoice.active.desc(), RecurringInvoice.id.desc())).all()
    order_rows = db.scalars(select(Order).where(Order.contractor_id == cid,
                                                Order.company_id == current_company(request, db).id)
                            .order_by(*_issue_order(Order)).limit(30)).all()
    call_rows = db.scalars(select(PhoneCall).where(PhoneCall.contractor_id == cid,
                                                   PhoneCall.company_id == current_company(request, db).id)
                           .order_by(PhoneCall.started_at.desc()).limit(15)).all()
    company_id = current_company(request, db).id
    task_rows = db.scalars(select(Task).where(Task.contractor_id == cid, Task.parent_id.is_(None),
                                              Task.company_id == company_id)
                           .order_by(Task.status.in_(("done", "cancelled")), Task.due_at.desc()).limit(30)).all()
    # koszty od tego kontrahenta (powiazane albo po NIP sprzedawcy)
    pcond = PurchaseInvoice.contractor_id == cid
    nip = "".join(ch for ch in (c.nip or "") if ch.isdigit())
    if len(nip) == 10:
        pcond = or_(pcond, PurchaseInvoice.seller_nip == nip)
    purchase_rows = db.scalars(select(PurchaseInvoice).where(PurchaseInvoice.company_id == company_id, pcond)
                               .order_by(PurchaseInvoice.issue_date.desc(), PurchaseInvoice.id.desc()).limit(30)).all()
    # naleznosci od kontrahenta (wszystkie faktury, nie tylko pokazane)
    unpaid = db.scalars(select(Invoice).where(Invoice.contractor_id == cid, Invoice.company_id == company_id,
                                              Invoice.status == "issued", Invoice.kind.in_(payments.PAYABLE_KINDS),
                                              Invoice.paid < Invoice.total_gross)).all()
    owed = payments.summary(list(unpaid))
    sales_total = db.scalar(select(func.coalesce(func.sum(Invoice.total_gross), 0)).where(
        Invoice.contractor_id == cid, Invoice.company_id == company_id, Invoice.status == "issued",
        Invoice.kind.in_(payments.PAYABLE_KINDS)))
    # historia zmian: kontrahent i jego dokumenty
    refs = {"contractor": [cid], "invoice": [i.id for i in invoices], "wz": [d.id for d in deliveries],
            "offer": [o.id for o in offer_rows], "order": [z.id for z in order_rows],
            "recurring": [r.id for r in contracts], "equipment": [e.id for e in equipment],
            "task": [t.id for t in task_rows], "purchase": [x.id for x in purchase_rows]}
    conds = [and_(AuditLog.entity == k, AuditLog.entity_id.in_(v)) for k, v in refs.items() if v]
    history = db.scalars(select(AuditLog).where(or_(AuditLog.company_id == company_id, AuditLog.entity == "contractor"),
                                                or_(*conds))
                         .order_by(AuditLog.id.desc()).limit(40)).all()
    sms_rows = db.scalars(select(SmsMessage).where(SmsMessage.contractor_id == cid, SmsMessage.company_id == company_id)
                          .order_by(SmsMessage.id.desc()).limit(30)).all()
    timeline = _contractor_timeline(c, invoices, deliveries, offer_rows, order_rows, mails, call_rows, sms_rows,
                                    task_rows, purchase_rows, history)
    files = db.scalars(select(ContractorFile).options(defer(ContractorFile.blob))
                       .where(ContractorFile.contractor_id == cid, ContractorFile.company_id == company_id)
                       .order_by(ContractorFile.id.desc())).all()
    contract_files = db.scalars(select(ContractFile).options(defer(ContractFile.blob))
                                .where(ContractFile.recurring_id.in_([r.id for r in contracts]),
                                       ContractFile.company_id == company_id)
                                .order_by(ContractFile.id.desc())).all() if contracts else []
    mail_files = [(m, a) for m in mails for a in m.attachments]
    doc_files = db.scalars(select(Document).options(defer(Document.blob))
                           .where(Document.contractor_id == cid, Document.company_id == company_id,
                                  Document.deleted_at.is_(None)).order_by(Document.id.desc()).limit(200)).all()
    accounts = [a for a in _company_accounts(db, company_id) if a.active]
    phones = [x for x in [c.phone] + [p.phone for p in c.contacts] if x]
    emails = [x for x in [c.email, c.invoice_email] + [p.email for p in c.contacts] if x]
    reg = nip_lookup.cached(db, c.nip)
    if c.is_company and (reg.row is None or reg.checked_at and clock.now_local() - reg.checked_at > nip_lookup.CARD_REFRESH_AGE):
        _contractor_registry(db, c)
        reg = nip_lookup.cached(db, c.nip)
    org = db.get(users_mod.Organisation, request.session.get("org_id") or 0)
    visits = appt.for_contractor(db, company_id, c.id) if features.enabled(org, "wizyty") else None
    return render(request, db, "contractor_form.html", c=c, invoices=invoices, mails=mails, offers=offer_rows,
                  visits=visits, OFFER_ST=ost.visible(db, company_id), ORDER_ST=ost.visible(db, company_id, kind="order"),
                  CSTATUSES=ost.visible(db, company_id, kind="contract"), totals={r.id: recurring.totals(r) for r in contracts},
                  reg=reg, fmt_account=nip_lookup.fmt_account, mail_count=mail_count, sms_rows=sms_rows, files=files, contract_files=contract_files, doc_files=doc_files, CONTRACT_FILE_KINDS=CONTRACT_FILE_KINDS,
                  mail_files=mail_files, timeline=timeline, accounts=accounts, phones=phones,
                  mail_default=_mail_default_id(db, request, company_id, accounts),
                  emails=emails, CUSTOMER_TYPES=CUSTOMER_TYPES, sms_ready=sms_mod.provider_configured(db, c.company_id),
                  orders=order_rows, calls=call_rows, CALL_DIRECTIONS=CALL_DIRECTIONS,
                  deliveries=deliveries, equipment=equipment, contracts=contracts, today=clock.today_local(),
                  task_rows=task_rows, purchases=purchase_rows, owed=owed, sales_total=sales_total,
                  history=history, now=clock.now_local(), ksef_on=ksef.enabled(db.get(Company, company_id)),
                  all_contractors=_contractors(db, company_id))


def _contractor_timeline(c, invoices, deliveries, offers_, orders_, mails, calls, sms_rows, tasks, purchases_, history):
    """Jedna os czasu kontrahenta (najnowsze na gorze): wszystko, co sie z nim dzialo."""
    def at(d):
        if d is None:
            return dt.datetime.min
        return d if isinstance(d, dt.datetime) else dt.datetime.combine(d, dt.time())
    ev = []
    for n in c.note_rows:
        ev.append((at(n.at), "notatka", n.text[:300], "", n.author))
    for m in mails:
        ev.append((at(m.date), "e-mail wysłany" if m.direction == "out" else "e-mail odebrany",
                   m.subject or "(bez tematu)", f"/poczta/{m.id}", m.from_name or m.from_addr))
    for x in sms_rows:
        ev.append((at(clock.to_local(x.created_at)), "SMS", f"{x.body[:200]} ({x.status_label})", "", x.created_by))
    for x in calls:
        ev.append((at(x.started_at), "rozmowa", (x.note or x.status_label)[:200], "", x.user_label))
    for i in invoices:
        ev.append((at(i.issue_date), "faktura", f"{i.kind_label} {i.display_number}, {calc.format_money(i.total_gross)} zł",
                   f"/faktury/{i.id}", ""))
    for d in deliveries:
        ev.append((at(d.issue_date), d.kind_short, d.display_number, f"/wz/{d.id}", ""))
    for o in offers_:
        ev.append((at(o.issue_date), "oferta", f"{o.display_number} {o.title or ''}".strip(), f"/oferty/{o.id}", ""))
    for z in orders_:
        ev.append((at(z.issue_date), "zamówienie", f"{z.display_number} {z.title or ''}".strip(), f"/zamowienia/{z.id}", ""))
    for t in tasks:
        ev.append((at(t.due_at or clock.to_local(t.created_at)), "zadanie", t.title, f"/zadania/{t.id}", ""))
    for p in purchases_:
        ev.append((at(p.issue_date), "koszt", f"{p.invoice_number}, {calc.format_money(p.gross)} {p.currency}",
                   f"/koszty/{p.id}", ""))
    for h in history:
        if h.action.endswith(".issue") or h.action == "mail.send":
            continue  # wystawienie/wysylka sa juz wyzej jako dokument albo mail
        ev.append((at(clock.to_local(h.at)), "zmiana", h.summary[:300], "", h.actor))
    ev.sort(key=lambda e: e[0], reverse=True)
    return [dict(at=e[0], kind=e[1], text=e[2], href=e[3], who=e[4]) for e in ev[:60]]


PUBLIC_MAIL_DOMAINS = {"gmail.com", "googlemail.com", "wp.pl", "o2.pl", "onet.pl", "onet.eu", "op.pl", "poczta.onet.pl",
                       "interia.pl", "interia.eu", "poczta.fm", "tlen.pl", "gazeta.pl", "vp.pl", "go2.pl", "autograf.pl",
                       "buziaczek.pl", "outlook.com", "hotmail.com", "live.com", "msn.com", "yahoo.com", "icloud.com",
                       "me.com", "mac.com", "proton.me", "protonmail.com", "gmx.com", "gmx.de", "aol.com"}


def _contractor_mail_stmt(db: Session, c: Contractor, company_id: int, contact: Contact | None = None):
    """Maile z firma (adresy kontrahenta i jego osob) albo tylko z jedna osoba kontaktowa, w skrzynkach tej firmy."""
    from .mail.service import _emails_of

    accounts = select(MailAccount.id).where(MailAccount.company_id == company_id)
    emails = _emails_of(contact.email) if contact else \
        _emails_of(c.email) + _emails_of(c.invoice_email) + [e for p in c.contacts for e in _emails_of(p.email)]
    conds = [MailMessage.from_addr.ilike(e) for e in emails]
    conds += [f.ilike(f"%{e}%") for e in emails for f in (MailMessage.to_addrs, MailMessage.cc_addrs)]
    if contact is None:
        conds.append(MailMessage.contractor_id == c.id)
        # Cala firma: tez inni ludzie z jej domeny (np. ktos@zremb.pl), ale nie z darmowych poczt.
        for d in sorted({e.rsplit("@", 1)[1] for e in emails} - PUBLIC_MAIL_DOMAINS):
            conds.append(MailMessage.from_addr.ilike(f"%@{d}"))
            conds += [f.ilike(f"%@{d}%") for f in (MailMessage.to_addrs, MailMessage.cc_addrs)]
    if not conds:
        return None
    return select(MailMessage).where(MailMessage.account_id.in_(accounts), mail_visible(), or_(*conds))


@app.get("/kontrahenci/{cid}/maile", response_class=HTMLResponse)
def contractor_mails(cid: int, request: Request, osoba: int = 0, kierunek: str = "", q: str = "",
                     db: Session = Depends(get_db)):
    c = _own(db, request, Contractor, cid)
    if c is None:
        raise HTTPException(404)
    contact = next((p for p in c.contacts if p.id == osoba), None)
    stmt = _contractor_mail_stmt(db, c, current_company(request, db).id, contact)
    rows = []
    if stmt is not None:
        if kierunek in ("in", "out"):
            stmt = stmt.where(MailMessage.direction == kierunek)
        if q:
            stmt = stmt.where(search.match(q, MailMessage.subject, MailMessage.body_text, MailMessage.from_name,
                                           MailMessage.from_addr))
        rows = db.scalars(stmt.order_by(MailMessage.date.desc().nulls_last()).limit(500)).all()
    return render(request, db, "contractor_mails.html", c=c, contact=contact, rows=rows, osoba=osoba,
                  kierunek=kierunek, q=q)


def _contractor_registry(db: Session, c: Contractor, force: bool = False) -> list[str]:
    """Odswieza dane z GUS i bialej listy VAT dla NIP kontrahenta i uzupelnia puste REGON/KRS. Zwraca bledy."""
    nip = nip_lookup.clean_nip(c.nip)
    if not c.is_company or not nip_lookup.valid_nip(nip) or (nip_lookup.offline() and not force):
        return []
    try:
        row, errors = nip_lookup.refresh(db, nip, wl_age=dt.timedelta(0) if force else nip_lookup.WL_MAX_AGE)
    except Exception as e:  # noqa: BLE001  - rejestry nie moga blokowac pracy na kontrahencie
        logging.getLogger("sygnavo.nip").warning("Rejestry %s: %s", nip, e)
        db.rollback()
        return [str(e)]
    reg = nip_lookup.Registry(row)
    regon = reg.gus.get("regon") or reg.wl.get("regon") or ""
    krs = reg.gus.get("krs") or reg.wl.get("krs") or ""
    if (regon and not c.regon) or (krs and not c.krs):
        c.regon, c.krs = c.regon or regon, c.krs or krs
        db.commit()
    return errors


def _apply_contractor_form(c: Contractor, form, only: set[str] | None = None) -> None:
    """Przepisuje pola z formularza do kontrahenta (pelny formularz albo, z only, tylko wybrane pola z karty)."""
    want = (lambda f: True) if only is None else (lambda f: f in only)
    for f in CONTRACTOR_FIELDS:
        if want(f):
            setattr(c, f, (form.get(f) or "").strip())
    if want("short_name"):
        c.short_name = (c.short_name or "")[:120]
    if want("phone2") and "phone2" in form:  # tylko z formularzy, ktore maja to pole
        c.phone2 = (form.get("phone2") or "").strip()[:40]
    if want("invoice_buyer_id") and "invoice_buyer_id" in form:
        # Wlasciwosc (ta sama firma, nie on sam) sprawdza _check_invoice_buyer.
        v = str(form.get("invoice_buyer_id") or "")
        c.invoice_buyer_id = int(v) if v.isdigit() else None
        role = form.get("invoice_role") or ""
        c.invoice_role = (role if role in recipient_mod.ROLES else recipient_mod.DEFAULT_ROLE) if c.invoice_buyer_id else ""
    if want("nip"):
        c.nip = c.nip.replace("-", "").replace(" ", "")
    if want("country"):
        c.country = (c.country or "PL").upper()[:2]
    if only is None:
        c.is_company = form.get("is_company") == "1"
        c.ksef_auto = form.get("ksef_auto") == "1"
    if want("customer_type"):
        c.customer_type = form.get("customer_type") if form.get("customer_type") in CUSTOMER_TYPES else ""
    if want("next_contact"):
        try:
            c.next_contact = dt.date.fromisoformat(form.get("next_contact") or "")
        except ValueError:
            c.next_contact = None


# Pola edytowane wprost w naglowku karty kontrahenta: nazwa pola na karcie -> pola w bazie i etykieta do historii.
CARD_FIELDS = {
    "name": (("name",), "nazwa"), "nip": (("nip",), "NIP"), "regon": (("regon",), "REGON"), "krs": (("krs",), "KRS"),
    "adres": (("street", "postal_code", "city", "country"), "adres"), "phone": (("phone", "phone2"), "telefon"),
    "email": (("email",), "e-mail"), "invoice_email": (("invoice_email",), "e-mail do faktur"),
    "website": (("website",), "strona www"), "bank_account": (("bank_account",), "numer konta"),
    "corr_address": (("corr_address",), "adres do korespondencji"), "customer_type": (("customer_type",), "typ"),
    "next_contact": (("next_contact",), "następny kontakt"),
    "short_name": (("short_name",), "nazwa skrócona"),
    "invoice_buyer": (("invoice_buyer_id", "invoice_role"), "nabywca na fakturach"),
}


def _check_invoice_buyer(db: Session, c: Contractor) -> None:
    """Nabywca na fakturach musi byc innym kontrahentem tej samej firmy."""
    if c.invoice_buyer_id:
        b = db.get(Contractor, c.invoice_buyer_id)
        if b is None or b.company_id != c.company_id or b.id == c.id:
            c.invoice_buyer_id, c.invoice_role = None, ""


async def _save_contractor(request: Request, db: Session, c: Contractor):
    form = await request.form()
    _apply_contractor_form(c, form)
    if not c.name:
        if c.id:
            db.rollback()
            flash(request, "Podaj nazwę albo imię i nazwisko.")
            return redirect(f"/kontrahenci/{c.id}")
        return render(request, db, "contractor_form.html", c=c, error="Podaj nazwę albo imię i nazwisko.")
    if c.company_id is None:
        c.company_id = current_company(request, db).id
    is_new = c.id is None
    db.add(c)
    db.commit()
    _contractor_registry(db, c)
    flash(request, "Zapisano kontrahenta.")
    return redirect("/kontrahenci" if is_new else f"/kontrahenci/{c.id}")


@app.post("/kontrahenci/nowy")
async def contractor_create(request: Request, db: Session = Depends(get_db)):
    return await _save_contractor(request, db, Contractor())


@app.post("/kontrahenci/{cid}")
async def contractor_update(cid: int, request: Request, db: Session = Depends(get_db)):
    c = _own(db, request, Contractor, cid)
    if c is None:
        raise HTTPException(404)
    return await _save_contractor(request, db, c)


@app.post("/kontrahenci/{cid}/pliki")
async def contractor_file_add(cid: int, request: Request, db: Session = Depends(get_db)):
    """Pliki na karcie kontrahenta; kilka naraz, do 25 MB kazdy."""
    c = _own(db, request, Contractor, cid)
    if c is None:
        raise HTTPException(404)
    form = await request.form()
    title = (form.get("title") or "").strip()[:200]
    added, skipped, full = 0, [], []
    space = quota.room(db, c.company_id)
    for f in form.getlist("files"):
        if not getattr(f, "filename", None):
            continue
        raw = await f.read()
        name = os.path.basename(f.filename.replace("\\", "/"))[:200]
        if not raw or len(raw) > CONTRACT_FILE_MAX:
            skipped.append(name)
            continue
        if space is not None and len(raw) > space:
            full.append(name)
            continue
        if space is not None:
            space -= len(raw)
        ctype = (f.content_type or "").split(";")[0].strip().lower()[:100] or "application/octet-stream"
        if raw[:4] == b"%PDF":
            ctype = "application/pdf"
        db.add(ContractorFile(company_id=c.company_id, contractor_id=c.id, title=title or name, filename=name,
                              content_type=ctype, size=len(raw), data=raw,
                              added_by=str(request.session.get("user", ""))[:60]))
        added += 1
    if added:
        audit(db, web_actor(request), "contractor.file_add", f"{c.name}: dodano {added} plik(i)",
              company_id=c.company_id, entity="contractor", entity_id=c.id)
        db.commit()
    msg = f"Dodano plików: {added}." if added else "Nie wybrano pliku."
    if skipped:
        msg += " Pominięte (puste albo ponad 25 MB): " + ", ".join(skipped)
    if full:
        msg += " " + quota.FULL_MSG.format(names=", ".join(full))
    flash(request, msg)
    return redirect(f"/kontrahenci/{c.id}#pliki")


def _contractor_file(db: Session, request: Request, cid: int, fid: int) -> ContractorFile:
    c = _own(db, request, Contractor, cid)
    f = db.get(ContractorFile, fid)
    if c is None or f is None or f.contractor_id != c.id or f.company_id != c.company_id:
        raise HTTPException(404)
    return f


@app.get("/kontrahenci/{cid}/pliki/{fid}")
def contractor_file_get(cid: int, fid: int, request: Request, pobierz: int = 0, db: Session = Depends(get_db)):
    f = _contractor_file(db, request, cid, fid)
    inline = f.content_type in _INLINE_TYPES and not pobierz
    ctype = f.content_type if f.content_type in _INLINE_TYPES else "application/octet-stream"
    safe = "".join(ch if ch.isascii() and ch.isprintable() and ch not in '"\\' else "_" for ch in f.filename) or "plik"
    disp = f"{'inline' if inline else 'attachment'}; filename=\"{safe}\"; filename*=UTF-8''{quote(f.filename)}"
    return Response(f.data, media_type=ctype, headers={"Content-Disposition": disp, "X-Content-Type-Options": "nosniff",
                                                       "Content-Security-Policy": "sandbox"})


@app.post("/kontrahenci/{cid}/pliki/{fid}/usun")
def contractor_file_delete(cid: int, fid: int, request: Request, db: Session = Depends(get_db)):
    f = _contractor_file(db, request, cid, fid)
    audit(db, web_actor(request), "contractor.file_delete", f"Usunięto plik „{f.title}” ({f.filename})",
          company_id=f.company_id, entity="contractor", entity_id=cid)
    db.delete(f)
    db.commit()
    flash(request, "Plik usunięty.")
    return redirect(f"/kontrahenci/{cid}#pliki")


_CONTRACT_MAGIC = ((b"%PDF", "application/pdf"), (b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG", "image/png"))


@app.post("/kontrahenci/{cid}/umowa-pdf")
async def contractor_contract_pdf(cid: int, request: Request, db: Session = Depends(get_db)):
    """Podpisana umowa (PDF albo zdjecie) prosto z karty kontrahenta: nowa umowa bez faktur
    albo dodatkowy dokument (aneks, wypowiedzenie) do istniejacej umowy tego kontrahenta."""
    c = _own(db, request, Contractor, cid)
    if c is None:
        raise HTTPException(404)
    form = await request.form()
    back = f"/kontrahenci/{c.id}#umowy"
    f = form.get("file")
    raw = await f.read() if getattr(f, "filename", None) else b""
    ctype = next((t for magic, t in _CONTRACT_MAGIC if raw.startswith(magic)), None)
    if not raw:
        flash(request, "Wybierz plik umowy (PDF).")
        return redirect(back)
    if len(raw) > CONTRACT_FILE_MAX:
        flash(request, "Plik jest za duży (najwyżej 25 MB).")
        return redirect(back)
    if ctype is None:
        flash(request, "To nie jest PDF ani zdjęcie (JPG, PNG). Zapisz umowę jako PDF i dodaj ponownie.")
        return redirect(back)
    space = quota.room(db, c.company_id)
    if space is not None and len(raw) > space:
        flash(request, quota.FULL_MSG.format(names=os.path.basename(f.filename.replace("\\", "/"))[:200]))
        return redirect(back)
    name = os.path.basename(f.filename.replace("\\", "/"))[:200] or "umowa.pdf"
    kind = form.get("kind") if form.get("kind") in CONTRACT_FILE_KINDS else "contract"

    def day(key):
        try:
            return dt.date.fromisoformat(form.get(key) or "") if form.get(key) else None
        except ValueError:
            return None

    signed, start, end = day("signed_date"), day("start_date"), day("end_date")
    number = (form.get("number") or "").strip()[:60]
    title = (form.get("title") or "").strip()[:200]
    rid = form.get("umowa") or ""
    if rid.isdigit():
        r = db.get(RecurringInvoice, int(rid))
        if r is None or r.company_id != c.company_id or r.contractor_id != c.id:
            raise HTTPException(404)
        is_new = False
    else:
        today = clock.today_local()
        r = RecurringInvoice(company_id=c.company_id, contractor_id=c.id, buyer_name=c.name[:300], buyer_nip=c.nip or "",
                             buyer_address="\n".join(c.address_lines), buyer_country=countries.norm(c.country),
                             email_to=(c.invoice_to or "")[:300], name=title or (f"Umowa {number}" if number else
                                                                                   f"Umowa z {c.name}")[:200],
                             number=number, signed_date=signed, start_date=start or signed, end_date=end,
                             invoicing=False, active=True, mode="draft", interval_months=1, day_of_month=1,
                             due_days=14, next_date=start or signed or today, items_json="[]", last_error="",
                             contract_status="active")
        if end and end < today:
            r.contract_status = "expired"
        try:
            recurring.validate(r)
        except ValueError as e:
            flash(request, str(e))
            return redirect(back)
        db.add(r)
        db.flush()
        is_new = True
    db.add(ContractFile(company_id=c.company_id, recurring_id=r.id, kind=kind,
                        title=title or (f"Umowa {number}" if number and kind == "contract" else name)[:200],
                        doc_date=signed, filename=name, content_type=ctype, size=len(raw), data=raw,
                        added_by=str(request.session.get("user", ""))[:60]))
    audit(db, web_actor(request), "recurring.file_add",
          f"{'Nowa umowa' if is_new else 'Umowa'} „{r.name}” ({c.name}): dodano plik {name} ({CONTRACT_FILE_KINDS[kind]})",
          company_id=c.company_id, entity="recurring", entity_id=r.id)
    db.commit()
    flash(request, f"Dodano umowę „{r.name}” z plikiem." if is_new else f"Dodano plik do umowy „{r.name}”.")
    return redirect(back)


@app.post("/kontrahenci/{cid}/sms")
async def contractor_sms(cid: int, request: Request, db: Session = Depends(get_db)):
    c = _own(db, request, Contractor, cid)
    if c is None:
        raise HTTPException(404)
    form = await request.form()
    try:
        x = sms_mod.create(db, web_actor(request), c, form.get("phone") or "", form.get("body") or "")
        db.flush()
        audit(db, web_actor(request), "sms.create", f"SMS do {c.name} ({x.phone}): {x.body[:120]}",
              company_id=c.company_id, entity="contractor", entity_id=c.id)
        db.commit()
        flash(request, {"waiting": "SMS zapisany w historii. Wyśle się po podłączeniu bramki SMS.",
                        "test": "Panel testowy: SMS zapisany jako wysłany, ale naprawdę nie wyszedł.",
                        "error": f"SMS nie został wysłany: {x.error}"}.get(x.status, "Wysłano SMS."))
    except ValueError as e:
        db.rollback()
        flash(request, str(e))
    return redirect(f"/kontrahenci/{c.id}#sms")


@app.post("/kontrahenci/{cid}/biala-lista")
def contractor_registry_check(cid: int, request: Request, db: Session = Depends(get_db)):
    """Sprawdz teraz: status VAT i konta z bialej listy MF (+ dane z GUS)."""
    c = _own(db, request, Contractor, cid)
    if c is None:
        raise HTTPException(404)
    errors = _contractor_registry(db, c, force=True)
    reg = nip_lookup.cached(db, c.nip)
    flash(request, ("Nie udało się sprawdzić: " + " · ".join(errors)) if errors and not reg.checked else
          f"Biała lista VAT: {reg.status or 'brak w wykazie'}" + (f", rachunków: {len(reg.accounts)}" if reg.accounts else ""))
    return redirect(f"/kontrahenci/{cid}#dane-rejestry")


@app.post("/kontrahenci/{cid}/ksef-auto")
async def contractor_ksef_toggle(cid: int, request: Request, db: Session = Depends(get_db)):
    c = _own(db, request, Contractor, cid)
    if c is None:
        raise HTTPException(404)
    form = await request.form()
    # "set" = stan docelowy (przycisk na karcie i "Cofnij" wysylaja go jawnie, wiec podwojne klikniecie nie przelacza
    # dwa razy); bez "set" przelacza, jak kolumna KSeF na liscie kontrahentow.
    want = {"1": True, "0": False}.get(str(form.get("set") or ""), not c.ksef_auto)
    if want != c.ksef_auto:
        c.ksef_auto = want
        audit(db, web_actor(request), "contractor.ksef_auto",
              f"{c.name}: automatyczna wysyłka do KSeF {'włączona' if c.ksef_auto else 'wyłączona'}", entity="contractor",
              entity_id=c.id)
        db.commit()
    if "application/json" in (request.headers.get("accept") or ""):
        return JSONResponse({"ksef_auto": c.ksef_auto})
    back = form.get("back") or "/kontrahenci"
    return redirect(back if back.startswith("/kontrahenci") else "/kontrahenci")


@app.post("/kontrahenci/{cid}/notatki")
async def contractor_note_add(cid: int, request: Request, db: Session = Depends(get_db)):
    c = _own(db, request, Contractor, cid)
    if c is None:
        raise HTTPException(404)
    form = await request.form()
    text = (form.get("text") or "").strip()
    if text:
        db.add(ContractorNote(contractor_id=c.id, text=text[:20000], author=web_actor(request)[:100],
                              at=clock.now_local().replace(microsecond=0)))
        db.commit()
        flash(request, "Dodano notatkę.")
    return redirect(f"/kontrahenci/{cid}#notatki")


@app.post("/kontrahenci/{cid}/notatki/{nid}")
async def contractor_note_edit(cid: int, nid: int, request: Request, db: Session = Depends(get_db)):
    """Zmiana tresci notatki w miejscu, na karcie kontrahenta."""
    n = db.get(ContractorNote, nid)
    if n is None or n.contractor_id != cid or _own(db, request, Contractor, cid) is None:
        raise HTTPException(404)
    form = await request.form()
    text = (form.get("text") or "").strip()[:20000]
    if not text:
        flash(request, "Notatka nie może być pusta. Aby ją usunąć, kliknij „Usuń”.")
    elif text != n.text:
        n.text = text
        audit(db, web_actor(request), "contractor.note_edit", f"{n.contractor.name}: zmieniono notatkę z {n.at:%d.%m.%Y}",
              entity="contractor", entity_id=cid)
        db.commit()
        flash(request, "Zapisano notatkę.")
    return redirect(f"/kontrahenci/{cid}#notatka-{nid}")


@app.post("/kontrahenci/{cid}/pole")
async def contractor_field(cid: int, request: Request, db: Session = Depends(get_db)):
    """Edycja jednego pola (albo adresu) wprost w naglowku karty; reszta danych zostaje bez zmian."""
    c = _own(db, request, Contractor, cid)
    if c is None:
        raise HTTPException(404)
    form = await request.form()
    spec = CARD_FIELDS.get(form.get("pole") or "")
    if spec is None:
        raise HTTPException(400)
    fields, label = spec
    def one(f) -> str:
        if f == "customer_type":
            return c.customer_type_label
        if f == "next_contact" and c.next_contact:
            return c.next_contact.strftime("%d.%m.%Y")
        if f == "invoice_buyer_id":
            b = db.get(Contractor, c.invoice_buyer_id)
            return b.name if b is not None else str(c.invoice_buyer_id)
        if f == "invoice_role":
            return recipient_mod.ROLE_SHORT.get(c.invoice_role, c.invoice_role)
        return str(getattr(c, f))

    def show() -> str:
        vals = [one(f) for f in fields if getattr(c, f)]
        return ", ".join(vals) or "(puste)"

    before, old_nip = show(), c.nip
    _apply_contractor_form(c, form, set(fields))
    _check_invoice_buyer(db, c)
    if not c.name:
        db.rollback()
        flash(request, "Podaj nazwę albo imię i nazwisko.")
        return redirect(f"/kontrahenci/{cid}")
    after = show()
    if after != before:
        audit(db, web_actor(request), "contractor.field", f"{c.name}: {label}: {before} → {after}",
              entity="contractor", entity_id=c.id)
        db.commit()
        if c.nip != old_nip:
            _contractor_registry(db, c)
        flash(request, f"Zapisano: {label}.")
    else:
        db.rollback()
    return redirect(f"/kontrahenci/{cid}")


@app.post("/kontrahenci/{cid}/notatka-stala")
async def contractor_pinned_note(cid: int, request: Request, db: Session = Depends(get_db)):
    """Stala notatka kontrahenta (pole Notatki z danych), edytowana wprost na karcie."""
    c = _own(db, request, Contractor, cid)
    if c is None:
        raise HTTPException(404)
    form = await request.form()
    text = (form.get("notes") or "").strip()
    if text != (c.notes or ""):
        c.notes = text
        audit(db, web_actor(request), "contractor.notes", f"{c.name}: zmieniono stałą notatkę", entity="contractor",
              entity_id=c.id)
        db.commit()
        flash(request, "Zapisano stałą notatkę.")
    return redirect(f"/kontrahenci/{cid}#notatki")


@app.post("/kontrahenci/{cid}/notatki/{nid}/usun")
def contractor_note_delete(cid: int, nid: int, request: Request, db: Session = Depends(get_db)):
    n = db.get(ContractorNote, nid)
    if n is None or n.contractor_id != cid or _own(db, request, Contractor, cid) is None:
        raise HTTPException(404)
    db.delete(n)
    db.commit()
    flash(request, "Usunięto notatkę.")
    return redirect(f"/kontrahenci/{cid}#notatki")


@app.post("/kontrahenci/{cid}/usun")
def contractor_delete(cid: int, request: Request, db: Session = Depends(get_db)):
    c = _own(db, request, Contractor, cid)
    if c is None:
        raise HTTPException(404)
    invoices = db.scalars(select(Invoice).where(Invoice.contractor_id == cid)).all()
    if any(i.status != "draft" for i in invoices):
        flash(request, "Kontrahent ma wystawione faktury, nie można go usunąć.")
        return redirect(f"/kontrahenci/{cid}")
    for inv in invoices:  # szkice zachowuja dane nabywcy, tracą tylko powiazanie
        inv.contractor_id = None
    audit(db, web_actor(request), "contractor.delete", f"Usunięto kontrahenta {c.name}", entity="contractor")
    db.delete(c)
    db.commit()
    flash(request, f"Usunięto kontrahenta {c.name}.")
    return redirect("/kontrahenci")


# --- auta ---------------------------------------------------------------


CAR_SORT = {
    "auto": scol("Auto", stext(Car.make), stext(Car.model)),
    "vin": scol("VIN", Car.vin),
    "przebieg": scol("Przebieg", Car.mileage_km, desc=True),
    "zakup": scol("Zakup", Car.purchase_price, desc=True),
    "cena": scol("Cena", Car.asking_price, desc=True),
    "dodane": scol("Ostatnio dodane", Car.id, desc=True),
}


@app.get("/auta", response_class=HTMLResponse)
def car_list(request: Request, status: str = "", db: Session = Depends(get_db)):
    company = current_company(request, db)
    stmt = select(Car).where(Car.company_id == company.id)
    if status in CAR_STATUSES:
        stmt = stmt.where(Car.status == status)
    sorter = sorting.resolve(request, db, "auta", CAR_SORT, "-dodane", Car.id)
    return render(request, db, "cars.html", cars=db.scalars(sorter.apply(stmt)).all(), status=status, sorter=sorter)


@app.get("/auta/nowe", response_class=HTMLResponse)
def car_new(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    return render(request, db, "car_form.html", car=Car(company_id=company.id, status="available"))


@app.get("/auta/{car_id}", response_class=HTMLResponse)
def car_edit(car_id: int, request: Request, db: Session = Depends(get_db)):
    car = db.get(Car, car_id)
    if car is None or car.company_id != current_company(request, db).id:
        raise HTTPException(404)
    invoices = db.scalars(select(Invoice).where(Invoice.car_id == car_id)).all()
    return render(request, db, "car_form.html", car=car, invoices=invoices)


async def _save_car(request: Request, db: Session, car: Car):
    form = await request.form()

    def opt_int(name):
        v = (form.get(name) or "").replace(" ", "")
        return int(v) if v.isdigit() else None

    try:
        car.make = (form.get("make") or "").strip()
        car.model = (form.get("model") or "").strip()
        car.vin = (form.get("vin") or "").strip().upper()
        car.year = opt_int("year")
        car.mileage_km = opt_int("mileage_km")
        car.registration = (form.get("registration") or "").strip().upper()
        pd = form.get("purchase_date") or ""
        car.purchase_date = dt.date.fromisoformat(pd) if pd else None
        car.purchase_price = calc.parse_decimal(form.get("purchase_price"), Decimal("0"))
        car.purchase_document = (form.get("purchase_document") or "").strip()
        car.asking_price = calc.parse_decimal(form.get("asking_price"), None)
        st = form.get("status") or "available"
        car.status = st if st in CAR_STATUSES else "available"
        car.notes = (form.get("notes") or "").strip()
        if not car.make:
            raise ValueError("Podaj markę.")
        if car.vin and len(car.vin) != 17:
            raise ValueError("VIN powinien mieć 17 znaków.")
    except ValueError as e:
        return render(request, db, "car_form.html", car=car, error=str(e))
    db.add(car)
    db.commit()
    flash(request, f"Zapisano {car.label}.")
    return redirect("/auta")


@app.post("/auta/nowe")
async def car_create(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    return await _save_car(request, db, Car(company_id=company.id))


@app.post("/auta/{car_id}")
async def car_update(car_id: int, request: Request, db: Session = Depends(get_db)):
    car = db.get(Car, car_id)
    if car is None or car.company_id != current_company(request, db).id:
        raise HTTPException(404)
    return await _save_car(request, db, car)


@app.post("/auta/{car_id}/usun")
def car_delete(car_id: int, request: Request, db: Session = Depends(get_db)):
    car = db.get(Car, car_id)
    if car is None or car.company_id != current_company(request, db).id:
        raise HTTPException(404)
    invoices = db.scalars(select(Invoice).where(Invoice.car_id == car_id)).all()
    if any(i.status != "draft" for i in invoices):
        flash(request, "Auto ma wystawioną fakturę, nie można go usunąć.")
        return redirect(f"/auta/{car_id}")
    for inv in invoices:
        inv.car_id = None
    label = car.label
    audit(db, web_actor(request), "car.delete", f"Usunięto auto {label}", company_id=car.company_id, entity="car")
    db.delete(car)
    db.commit()
    flash(request, f"Usunięto auto {label}.")
    return redirect("/auta")


# --- produkty -------------------------------------------------------------


PRODUCT_SORT = {
    "produkt": scol("Produkt", stext(Product.code), stext(Product.name)),
    "nazwa": scol("Nazwa", stext(Product.name)),
    "netto": scol("Netto", Product.price_net, desc=True),
    "stan": scol("Stan", Product.stock, desc=True),
}


@app.get("/produkty", response_class=HTMLResponse)
def product_list(request: Request, q: str = "", pokaz: str = "", przypisz: str = "", db: Session = Depends(get_db)):
    company = current_company(request, db)
    # Zeskanowany EAN w wyszukiwarce: od razu karta produktu.
    if q.strip() and not przypisz and prod.clean_code(q) == q.strip().upper():
        hit = prod.ean_owner(db, company.id, q)
        if hit is not None:
            return redirect(f"/produkty/{hit.id}")
    sorter = sorting.resolve(request, db, "produkty", PRODUCT_SORT, "produkt", Product.id)
    rows = prod.search(db, company.id, q, active_only=pokaz != "wszystkie", order=sorter.order_by())
    return render(request, db, "products.html", products=rows, q=q, pokaz=pokaz, przypisz=prod.clean_code(przypisz),
                  suppliers=_last_suppliers(db, [r.id for r in rows]), sorter=sorter)


def _last_suppliers(db: Session, product_ids: list[int]) -> dict[int, str]:
    """Dostawca produktu = odbiorca/dostawca z ostatniego wystawionego PZ z tym produktem."""
    if not product_ids:
        return {}
    q = (select(DeliveryItem.product_id, Delivery.recipient_name)
         .join(Delivery, Delivery.id == DeliveryItem.delivery_id)
         .where(Delivery.kind == "pz", Delivery.status == "issued", DeliveryItem.product_id.in_(product_ids))
         .order_by(Delivery.issue_date.desc(), Delivery.id.desc()))
    out: dict[int, str] = {}
    for pid, name in db.execute(q):
        out.setdefault(pid, name)
    return out


@app.get("/produkty/nowy", response_class=HTMLResponse)
def product_new(request: Request, ean: str = "", db: Session = Depends(get_db)):
    return render(request, db, "product_form.html", product=Product(name="", code="", unit="szt.", vat_rate="23",
                                                              ean=prod.clean_code(ean), description="", active=True))


def _get_product(db: Session, pid: int, request: Request) -> Product:
    p = _own(db, request, Product, pid)
    if p is None:
        raise HTTPException(404)
    return p


@app.get("/produkty/{pid}", response_class=HTMLResponse)
def product_edit(pid: int, request: Request, ean: str = "", db: Session = Depends(get_db)):
    p = _get_product(db, pid, request)

    used = db.scalar(select(func.count()).select_from(InvoiceItem).where(InvoiceItem.product_id == pid))
    moves = db.scalars(select(StockMovement).where(StockMovement.product_id == pid)
                       .order_by(StockMovement.date.desc(), StockMovement.id.desc()).limit(50)).all()
    # Przypisanie zeskanowanego kodu z dokumentu: pole EAN wypelnione, zapis po kliknieciu Zapisz.
    new_ean = prod.clean_code(ean) if not p.ean else ""
    return render(request, db, "product_form.html", product=p, used=used, moves=moves, new_ean=new_ean)


async def _save_product(request: Request, db: Session, p: Product):
    form = await request.form()
    is_new = p.id is None
    if p.company_id is None:
        p.company_id = current_company(request, db).id
    try:
        p.code = (form.get("code") or "").strip()
        p.name = (form.get("name") or "").strip()
        p.unit = (form.get("unit") or "").strip() or "szt."
        p.vat_rate = form.get("vat_rate") or "23"
        p.ean = (form.get("ean") or "").strip()
        other = prod.ean_owner(db, p.company_id, p.ean, exclude_id=p.id)
        if other is not None:
            raise ValueError(f"Kod EAN {p.ean} ma już produkt {other.label}. Jeden kod może mieć tylko jeden produkt.")
        p.description = (form.get("description") or "").strip()
        p.active = form.get("active") == "1"
        p.is_service = form.get("is_service") == "1"
        if "duration_minutes" in form:  # modul Wizyty: czas uslugi
            try:
                p.duration_minutes = max(0, min(720, int(form.get("duration_minutes") or 0)))
            except ValueError:
                raise ValueError("Czas usługi wpisz w minutach.") from None
        net = calc.parse_decimal(form.get("price_net"), None)
        gross = calc.parse_decimal(form.get("price_gross"), None)
        if form.get("price_mode") == "gross" and gross is not None:
            pct = Decimal(p.vat_rate) if p.vat_rate.isdigit() else Decimal("0")
            net = (gross * 100 / (100 + pct)).quantize(Decimal("0.01"))
        p.price_net = net
        prod.validate(p)
        stock = calc.parse_decimal(form.get("stock"), None)
        if stock is not None and not p.is_service:
            if is_new:
                p.stock = Decimal("0")
                db.add(p)
                db.flush()
            wz.adjust_stock(db, p, stock, (form.get("stock_note") or "").strip())
    except ValueError as e:
        db.rollback()
        return render(request, db, "product_form.html", product=p, error=str(e))
    files = [(f.filename or "", await f.read()) for f in form.getlist("photos") if getattr(f, "filename", None)]
    space = quota.room(db, p.company_id) if files else None
    full = []
    if space is not None:
        kept = []
        for name, raw in files:
            if len(raw) > space:
                full.append(name)
            else:
                space -= len(raw)
                kept.append((name, raw))
        files = kept
    errors = prod.add_photos(p, files)
    if full:
        errors.append(quota.FULL_MSG.format(names=", ".join(full)))
    db.add(p)
    db.flush()
    audit(db, web_actor(request), "product.create" if is_new else "product.update",
          f"{'Dodano' if is_new else 'Zmieniono'} produkt {p.label}", entity="product", entity_id=p.id)
    db.commit()
    flash(request, f"Zapisano {p.label}." + (" " + " ".join(errors) if errors else ""))
    return redirect(f"/produkty/{p.id}")


@app.post("/produkty/nowy")
async def product_create(request: Request, db: Session = Depends(get_db)):
    return await _save_product(request, db, Product())


@app.post("/produkty/{pid}")
async def product_update(pid: int, request: Request, db: Session = Depends(get_db)):
    return await _save_product(request, db, _get_product(db, pid, request))


@app.post("/produkty/{pid}/usun")
def product_delete(pid: int, request: Request, db: Session = Depends(get_db)):
    p = _get_product(db, pid, request)
    label = p.label
    # Pozycje faktur zachowuja nazwe i cene; traca tylko powiazanie z katalogiem.
    db.execute(update(InvoiceItem).where(InvoiceItem.product_id == pid).values(product_id=None))
    db.execute(update(DeliveryItem).where(DeliveryItem.product_id == pid).values(product_id=None))
    audit(db, web_actor(request), "product.delete", f"Usunięto produkt {label}", entity="product")
    db.delete(p)
    db.commit()
    flash(request, f"Usunięto {label}.")
    return redirect("/produkty")


@app.post("/produkty/{pid}/zdjecie/{photo_id}/usun")
def product_photo_delete(pid: int, photo_id: int, request: Request, db: Session = Depends(get_db)):
    p = _get_product(db, pid, request)
    photo = next((ph for ph in p.photos if ph.id == photo_id), None)
    if photo is None:
        raise HTTPException(404)
    p.photos.remove(photo)
    audit(db, web_actor(request), "product.photo_delete", f"Usunięto zdjęcie produktu {p.label}",
          entity="product", entity_id=p.id)
    db.commit()
    return redirect(f"/produkty/{pid}")


@app.post("/produkty/{pid}/zdjecie/{photo_id}/glowne")
def product_photo_main(pid: int, photo_id: int, request: Request, db: Session = Depends(get_db)):
    p = _get_product(db, pid, request)
    prod.set_main_photo(p, photo_id)
    db.commit()
    return redirect(f"/produkty/{pid}")


@app.get("/zdjecia/{photo_id}")
def product_photo(photo_id: int, request: Request, mini: int = 0, db: Session = Depends(get_db)):
    photo = db.get(ProductPhoto, photo_id)
    if photo is None or _own(db, request, Product, photo.product_id) is None:
        raise HTTPException(404)
    return Response(photo.thumb if mini else photo.data, media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=86400"})


# --- ustawienia firmy -----------------------------------------------------

# Konto bankowe nie jest tu: lista kont w sekcji „Konta bankowe” (/ustawienia/konta), domyslne kopiowane do firmy.
COMPANY_FIELDS = ["short_name", "name", "nip", "street", "postal_code", "city",
                  "email", "phone", "issue_place", "pattern_vat", "pattern_proforma", "pattern_advance", "pattern_wz",
                  "pattern_pz", "pattern_correction", "pattern_offer", "pattern_margin"]


@app.get("/ustawienia", response_class=HTMLResponse)
def settings_form(request: Request, db: Session = Depends(get_db)):
    if bank_acc.ensure_rows(db, current_company(request, db)):
        db.commit()
    return render(request, db, "settings.html", KSEF_ENVS=KSEF_ENVS,
                  pattern_order=numbering.extra_pattern(db, current_company(request, db), "order"))


@app.post("/ustawienia/ksef")
async def settings_ksef(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    form = await request.form()
    async def _file(name):
        f = form.get(name)
        if getattr(f, "filename", None):
            data = await f.read()
            return data[:200_000] or None
        return None
    try:
        ksef.set_token(db, web_actor(request), company, form.get("ksef_env") or "off",
                       (form.get("ksef_token") or "").strip() or None, auth=form.get("ksef_auth") or None,
                       cert=await _file("ksef_cert"), key=await _file("ksef_key"),
                       key_password=form.get("ksef_key_password") or "")
    except ServiceError as e:
        db.rollback()
        return render(request, db, "settings.html", KSEF_ENVS=KSEF_ENVS, error=str(e))
    flash(request, "Zapisano ustawienia KSeF.")
    return redirect("/ustawienia")


@app.post("/ustawienia/wyglad")
async def settings_look(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    form = await request.form()
    tpl = form.get("invoice_template") or ""
    if tpl in INVOICE_TEMPLATES:
        company.invoice_template = tpl
    f = form.get("logo")
    if getattr(f, "filename", None):
        data = await f.read()
        if len(data) > 5_000_000:
            flash(request, "Logo jest za duże (maks. 5 MB).")
            return redirect("/ustawienia#wyglad")
        try:
            company.logo, company.logo_type = pdf.prepare_logo(data)
        except ValueError as e:
            flash(request, str(e))
            return redirect("/ustawienia#wyglad")
    elif form.get("logo_remove") == "1":
        company.logo, company.logo_type = None, ""
    db.commit()
    flash(request, "Zapisano wygląd faktury.")
    return redirect("/ustawienia#wyglad")


@app.post("/ustawienia/marki")
async def settings_brand_add(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    form = await request.form()
    b = brands_mod.own(db, company.id, form.get("id")) if form.get("id") else None
    name = (form.get("name") or "").strip()[:200]
    if not name:
        flash(request, "Podaj nazwę marki.")
        return redirect("/ustawienia#marki")
    if b is None:
        b = brands_mod.CompanyBrand(company_id=company.id, name=name, logo_type="")
        db.add(b)
    b.name = name
    f = form.get("logo")
    if getattr(f, "filename", None):
        data = await f.read()
        if len(data) > 5_000_000:
            flash(request, "Logo jest za duże (maks. 5 MB).")
            return redirect("/ustawienia#marki")
        try:
            b.logo, b.logo_type = pdf.prepare_logo(data)
        except ValueError as e:
            flash(request, str(e))
            return redirect("/ustawienia#marki")
    audit(db, web_actor(request), "settings.brand", f"Marka „{name}” zapisana", company_id=company.id)
    db.commit()
    flash(request, f"Zapisano markę {name}.")
    return redirect("/ustawienia#marki")


@app.post("/ustawienia/marki/{bid}/usun")
def settings_brand_delete(bid: int, request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    b = brands_mod.own(db, company.id, bid)
    if b is None:
        raise HTTPException(404)
    for model in (Invoice, Offer, RecurringInvoice, MailAccount, Delivery, Order):
        db.execute(model.__table__.update().where(model.brand_id == b.id).values(brand_id=None))
    audit(db, web_actor(request), "settings.brand", f"Usunięto markę „{b.name}” (dokumenty wracają do logo firmy)",
          company_id=company.id)
    db.delete(b)
    db.commit()
    flash(request, "Usunięto markę. Dokumenty z tą marką mają teraz logo firmy.")
    return redirect("/ustawienia#marki")


@app.get("/ustawienia/marki/{bid}/logo")
def settings_brand_logo(bid: int, request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    b = brands_mod.own(db, company.id, bid)
    if b is None or not b.logo:
        raise HTTPException(404)
    return Response(b.logo, media_type=b.logo_type or "image/png")


@app.post("/faktury/{iid}/informacje")
@app.post("/faktury/{iid}/informacje-wewnetrzne")
async def invoice_info_notes(iid: int, request: Request, db: Session = Depends(get_db)):
    """Oba pola informacji na podgladzie faktury. Niewidoczne: zawsze (nie ma ich na PDF ani w KSeF).
    Widoczne: dopoki faktura nie poszla do KSeF (Invoice.notes_editable); potem tylko korekta."""
    inv = get_invoice(db, request, iid)
    form = await request.form()
    changed = []
    if "notes" in form:
        text = (form.get("notes") or "").strip()
        if text != (inv.notes or ""):
            if not inv.notes_editable:
                flash(request, "Faktura jest już w KSeF, więc informacji widocznych na dokumencie nie można zmienić. "
                               "Zmianę robi się korektą. Informacje niewidoczne możesz zmieniać zawsze.")
                return redirect(f"/faktury/{iid}")
            inv.notes = text
            changed.append("widoczne")
    if "internal_notes" in form:
        text = (form.get("internal_notes") or "").strip()
        if text != (inv.internal_notes or ""):
            inv.internal_notes = text
            changed.append("niewidoczne")
    if changed:
        audit(db, web_actor(request), "invoice.notes" if "widoczne" in changed else "invoice.internal_notes",
              f"{inv.display_number}: zmieniono informacje " + " i ".join(changed) + " na dokumencie",
              company_id=inv.company_id, entity="invoice", entity_id=inv.id)
        db.commit()
        flash(request, "Zapisano informacje.")
    return redirect(f"/faktury/{iid}")


@app.post("/faktury/{iid}/marka")
async def invoice_set_brand(iid: int, request: Request, db: Session = Depends(get_db)):
    inv = get_invoice(db, request, iid)
    b = brands_mod.own(db, inv.company_id, (await request.form()).get("brand_id"))
    inv.brand_id = b.id if b else None
    db.commit()
    return redirect(f"/faktury/{iid}")


@app.post("/wz/{wid}/marka")
async def wz_set_brand(wid: int, request: Request, db: Session = Depends(get_db)):
    d = _get_wz(db, request, wid)
    b = brands_mod.own(db, d.company_id, (await request.form()).get("brand_id"))
    d.brand_id = b.id if b else None
    db.commit()
    return redirect(f"/wz/{wid}")


@app.post("/zamowienia/{zid}/marka")
async def order_set_brand(zid: int, request: Request, db: Session = Depends(get_db)):
    z = _get_order(db, request, zid)
    b = brands_mod.own(db, z.company_id, (await request.form()).get("brand_id"))
    z.brand_id = b.id if b else None
    db.commit()
    return redirect(f"/zamowienia/{zid}")


@app.post("/oferty/{oid}/marka")
async def offer_set_brand(oid: int, request: Request, db: Session = Depends(get_db)):
    o = _get_offer(db, request, oid)
    b = brands_mod.own(db, o.company_id, (await request.form()).get("brand_id"))
    o.brand_id = b.id if b else None
    db.commit()
    return redirect(f"/oferty/{oid}")


@app.get("/firma/logo")
def company_logo(request: Request, db: Session = Depends(get_db)):
    """Logo biezacej firmy w menu programu (dla kazdej zalogowanej osoby tej firmy)."""
    company = current_company(request, db)
    if not company.logo:
        raise HTTPException(404)
    return Response(company.logo, media_type=company.logo_type or "image/png",
                    headers={"Cache-Control": "private, max-age=300"})


@app.get("/ustawienia/logo")
def settings_logo(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    if not company.logo:
        raise HTTPException(404)
    return Response(company.logo, media_type=company.logo_type or "image/png")


@app.get("/ustawienia/wzor/{tpl}")
def settings_template_preview(tpl: str, request: Request, db: Session = Depends(get_db)):
    """Podglad wzoru na ostatniej fakturze firmy (albo na przykladzie, gdy jeszcze nie ma faktur)."""
    if tpl not in INVOICE_TEMPLATES:
        raise HTTPException(404)
    company = current_company(request, db)
    inv = db.scalar(select(Invoice).where(Invoice.company_id == company.id, Invoice.kind == "vat")
                    .order_by(Invoice.issue_date.desc(), Invoice.id.desc()).limit(1))
    if inv is None:
        today = clock.today_local()
        inv = Invoice(company=company, kind="vat", status="draft", issue_date=today, sale_date=today,
                      issue_place=company.issue_place or company.city, payment_method="transfer",
                      due_date=today + dt.timedelta(days=company.default_payment_days or 7), prices_gross=False,
                      buyer_name="Przykładowy Klient Sp. z o.o.", buyer_nip="1234563218",
                      buyer_address="ul. Przykładowa 1\n00-001 Warszawa", paid=Decimal("0"))
        inv.items = [InvoiceItem(position=1, name="Przykładowa usługa", quantity=Decimal("1"), unit="szt.",
                                 unit_price=Decimal("100.00"), vat_rate="23")]
        calc.recalculate(inv)
    data = pdf.render_invoice(inv, tpl)
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="wzor-{tpl}.pdf"'})


@app.post("/ustawienia/konta")
async def settings_bank_account_save(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    bank_acc.ensure_rows(db, company)
    form = await request.form()
    a = bank_acc.own(db, company.id, form.get("id")) if form.get("id") else None
    if form.get("id") and a is None:
        raise HTTPException(404)
    number = bank_acc.clean(form.get("account") or "")
    if len(re.sub(r"[^0-9A-Za-z]", "", number)) < 10:
        flash(request, "Wpisz pełny numer konta.")
        return redirect("/ustawienia#konta")
    dup = bank_acc.matching(db, company.id, number)
    if dup is not None and dup is not a:
        flash(request, "To konto jest już na liście.")
        return redirect("/ustawienia#konta")
    new = a is None
    if new:
        a = bank_acc.CompanyBankAccount(company_id=company.id, position=len(bank_acc.for_company(db, company.id)))
        db.add(a)
    a.account = number
    a.label = (form.get("label") or "").strip()[:100]
    a.bank_name = (form.get("bank_name") or "").strip()[:100]
    if form.get("is_default") == "1":
        for other in bank_acc.for_company(db, company.id):
            other.is_default = False
        a.is_default = True
    bank_acc.sync_company(db, company)
    audit(db, web_actor(request), "settings.bank_account",
          f"{'Dodano' if new else 'Zmieniono'} konto bankowe {a.account}" + (" (domyślne)" if a.is_default else ""),
          company_id=company.id)
    db.commit()
    flash(request, "Dodano konto bankowe." if new else "Zapisano konto bankowe.")
    return redirect("/ustawienia#konta")


@app.post("/ustawienia/konta/{aid}/domyslne")
def settings_bank_account_default(aid: int, request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    a = bank_acc.own(db, company.id, aid)
    if a is None:
        raise HTTPException(404)
    for other in bank_acc.for_company(db, company.id):
        other.is_default = other.id == a.id
    bank_acc.sync_company(db, company)
    audit(db, web_actor(request), "settings.bank_account", f"Konto domyślne: {a.account}", company_id=company.id)
    db.commit()
    flash(request, "Ustawiono konto domyślne. Wystawione faktury zachowują swoje konto.")
    return redirect("/ustawienia#konta")


@app.post("/ustawienia/konta/{aid}/usun")
def settings_bank_account_delete(aid: int, request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    a = bank_acc.own(db, company.id, aid)
    if a is None:
        raise HTTPException(404)
    db.execute(RecurringInvoice.__table__.update().where(RecurringInvoice.bank_account_id == a.id)
               .values(bank_account_id=None))
    audit(db, web_actor(request), "settings.bank_account",
          f"Usunięto konto bankowe {a.account} (umowy cykliczne z tym kontem: konto domyślne)", company_id=company.id)
    db.delete(a)
    bank_acc.sync_company(db, company)
    db.commit()
    flash(request, "Usunięto konto. Wystawione dokumenty zachowują swój numer konta.")
    return redirect("/ustawienia#konta")


@app.post("/ustawienia")
async def settings_save(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    form = await request.form()
    for f in COMPANY_FIELDS:
        if f in form:
            setattr(company, f, (form.get(f) or "").strip())
    company.nip = company.nip.replace("-", "").replace(" ", "")
    company.numbering_reset = "year" if form.get("numbering_reset") == "year" else "month"
    days = form.get("default_payment_days") or "7"
    company.default_payment_days = int(days) if days.isdigit() else 7
    for p in (company.pattern_vat, company.pattern_margin, company.pattern_correction, company.pattern_advance, company.pattern_proforma, company.pattern_wz,
              company.pattern_pz, company.pattern_offer, form.get("pattern_order") or "{nr}"):
        if "{nr}" not in p and "{NNN}" not in p:
            db.rollback()
            return render(request, db, "settings.html", KSEF_ENVS=KSEF_ENVS, error="Wzór numeru musi zawierać {nr} albo {NNN}.",
                          pattern_order=form.get("pattern_order") or "")
    if form.get("pattern_order"):
        numbering.set_extra_pattern(db, company, "order", form.get("pattern_order"))
    db.commit()
    flash(request, "Zapisano ustawienia firmy.")
    return redirect("/ustawienia")


# --- dziennik i dostep dla Claude -------------------------------------------


@app.get("/dziennik", response_class=HTMLResponse)
def audit_log(request: Request, db: Session = Depends(get_db)):
    entries = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(200)).all()
    return render(request, db, "audit.html", entries=entries)


def _org_tokens(request: Request):
    """Warunek: tokeny organizacji zalogowanej osoby."""
    return ApiToken.organisation_id == request.session.get("org_id")


def _grants(db: Session, request: Request) -> list[dict]:
    """Aktywne polaczenia organizacji: zgody OAuth (po tokenie odswiezania) i klucze API."""
    rows = db.scalars(
        select(ApiToken).where(ApiToken.revoked.is_(False), ApiToken.kind.in_(["refresh", "key"]), _org_tokens(request))
        .order_by(ApiToken.id.desc())
    ).all()
    out = []
    for t in rows:
        if t.kind == "refresh" and t.expires_at and t.expires_at < auth.now():
            continue
        last = db.scalar(select(ApiToken.last_used_at).where(ApiToken.grant_id == t.grant_id)
                         .order_by(ApiToken.last_used_at.desc().nulls_last()).limit(1))
        out.append(dict(grant_id=t.grant_id, name=t.name, kind=t.kind, scopes=[SCOPES.get(s, s) for s in t.scope_list],
                        created_at=t.created_at, last_used_at=last))
    return out


@app.get("/dostep", response_class=HTMLResponse)
def access_page(request: Request, db: Session = Depends(get_db)):
    new_key = request.session.pop("new_key", None)
    return render(request, db, "access.html", grants=_grants(db, request), scopes=SCOPES, new_key=new_key,
                  mcp_url=auth.base_url(request) + "/mcp")


@app.post("/dostep/klucz")
async def access_new_key(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    scopes = [s for s in form.getlist("scope") if s in SCOPES] or ["read"]
    name = (form.get("name") or "").strip() or "Klucz API"
    request.session["new_key"] = auth.create_api_key(db, name, scopes, request.session.get("org_id"))
    audit(db, web_actor(request), "access.key", f"Nowy klucz API „{name}” ({', '.join(scopes)})")
    db.commit()
    return redirect("/dostep")


@app.post("/dostep/{grant_id}/cofnij")
def access_revoke(grant_id: str, request: Request, db: Session = Depends(get_db)):
    if db.scalar(select(ApiToken.id).where(ApiToken.grant_id == grant_id, _org_tokens(request)).limit(1)) is None:
        raise HTTPException(404)
    auth.revoke_grant(db, grant_id)
    audit(db, web_actor(request), "access.revoke", f"Cofnięto dostęp {grant_id}")
    db.commit()
    flash(request, "Dostęp cofnięty.")
    return redirect("/dostep")


# ---------------------------------------------------------------- bank

BANK_FILTERS = {
    "do-sprawdzenia": ("suggested", "none", "check"),
    "wplywy": ("auto", "manual", "suggested", "none", "ignored", "settled", "own", "payout", "check"),
    "zaksiegowane": ("auto", "manual", "settled"),
    "inne": ("own", "payout", "ignored"),
    "wszystkie": None,
}


@app.get("/bank", response_class=HTMLResponse)
def bank_list(request: Request, pokaz: str = "do-sprawdzenia", zostaw: int = 0, bylo: str = "",
              db: Session = Depends(get_db)):
    company = current_company(request, db)
    if pokaz not in BANK_FILTERS:
        pokaz = "do-sprawdzenia"
    stmt = select(BankTransaction).where(BankTransaction.company_id == company.id)
    states = BANK_FILTERS[pokaz]
    if states:
        # "zostaw": operacja, ktora wlasnie zmienila stan, zostaje na ekranie (z opisem i Cofnij), nie znika.
        cond = BankTransaction.state.in_(states)
        stmt = stmt.where(or_(cond, BankTransaction.id == zostaw) if zostaw else cond)
    rows = db.scalars(stmt.order_by(BankTransaction.booking_date.desc(), BankTransaction.id.desc()).limit(300)).all()
    counts = dict(db.execute(select(BankTransaction.state, func.count()).where(BankTransaction.company_id == company.id)
                             .group_by(BankTransaction.state)).all())
    return render(request, db, "bank.html", rows=rows, pokaz=pokaz, counts=counts, states=bank.STATES,
                  zostaw=zostaw, bylo=bylo if bylo in ("own", "payout", "settled") else "", tab_states=states or (),
                  open_invoices=bank.open_invoices(db, company.id), conns=bank_connect.connections(db, company.id),
                  bank_warnings=bank_connect.warnings(db, company.id))


@app.post("/bank/import")
async def bank_import(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    form = await request.form()
    files = [f for f in form.getlist("files") if getattr(f, "filename", None)]
    if not files:
        flash(request, "Wybierz plik MT940 z iPKO.")
        return redirect("/bank")
    msgs = []
    for f in files:
        data = await f.read()
        if len(data) > 10 * 1024 * 1024:
            msgs.append(f"{f.filename}: plik za duży.")
            continue
        try:
            res = bank.import_file(db, web_actor(request), data, f.filename or "plik", company)
            db.commit()
            msgs.append(res["summary"])
        except MT940Error as e:
            db.rollback()
            msgs.append(f"{f.filename}: {e}")
    flash(request, " ".join(msgs))
    return redirect("/bank")


def _bank_action(request: Request, db: Session, fn, *args) -> RedirectResponse:
    company = current_company(request, db)
    back = request.headers.get("referer") or ""
    base = str(request.base_url)
    back = "/" + back[len(base):] if back.startswith(base) else "/bank"
    try:
        fn(db, web_actor(request), company.id, *args)
        db.commit()
    except ValueError as e:
        db.rollback()
        flash(request, str(e))
    return redirect(back)


@app.post("/bank/{tx_id}/potwierdz")
async def bank_confirm(tx_id: int, request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    company = current_company(request, db)
    invoice_id = None
    chosen = (form.get("invoice") or "").strip()
    if chosen:
        inv = bank.find_invoice_by_number(db, company.id, chosen)
        if inv is None:
            flash(request, f"Nie znalazłem wystawionej faktury {chosen}.")
            return redirect("/bank")
        invoice_id = inv.id
    return _bank_action(request, db, bank.confirm, tx_id, invoice_id)


@app.post("/bank/{tx_id}/cofnij")
def bank_undo(tx_id: int, request: Request, db: Session = Depends(get_db)):
    return _bank_action(request, db, bank.undo, tx_id)


def _tx_label(tx: BankTransaction) -> str:
    return f"{tx.booking_date:%d.%m.%Y} {calc.format_money(tx.amount)} zł ({(tx.counterparty or '—')[:50]})"


@app.post("/bank/{tx_id}/klient")
async def bank_to_client(tx_id: int, request: Request, db: Session = Depends(get_db)):
    """"To wpłata klienta": z Wlasne i platformy do sprawdzenia. Wiersz zostaje na ekranie (ta sama zakladka) z Cofnij."""
    form = await request.form()
    company = current_company(request, db)
    tx = db.get(BankTransaction, tx_id)
    if tx is None or tx.company_id != company.id or tx.state not in ("own", "payout", "settled"):
        flash(request, "Tej operacji nie można przenieść.")
        return redirect("/bank?pokaz=inne")
    was = tx.state
    bank.undo(db, web_actor(request), company.id, tx_id)
    db.commit()
    flash(request, f"Operacja {_tx_label(tx)} przeniesiona do „Do sprawdzenia”: przypisz fakturę.")
    tab = str(form.get("back") or "")
    tab = tab if tab in BANK_FILTERS else ("zaksiegowane" if was == "settled" else "inne")
    return redirect(f"/bank?pokaz={tab}&zostaw={tx_id}&bylo={was}#tx-{tx_id}")


@app.post("/bank/{tx_id}/oznacz")
async def bank_mark(tx_id: int, request: Request, db: Session = Depends(get_db)):
    """Recznie: wlasny przelew / wyplata z platformy (takze Cofnij po "To wpłata klienta")."""
    form = await request.form()
    company = current_company(request, db)
    kind = str(form.get("kind") or "")
    back = str(form.get("back") or "do-sprawdzenia")
    back = back if back in BANK_FILTERS else "do-sprawdzenia"
    try:
        tx = bank.mark_kind(db, web_actor(request), company.id, tx_id, kind)
        db.commit()
        flash(request, f"Operacja {_tx_label(tx)}: {bank.STATES[kind]}. Widać ją w zakładce „Własne i platformy”.")
    except ValueError as e:
        db.rollback()
        flash(request, str(e))
        return redirect(f"/bank?pokaz={back}")
    return redirect(f"/bank?pokaz={back}&zostaw={tx_id}#tx-{tx_id}")


@app.post("/bank/{tx_id}/pomin")
def bank_ignore(tx_id: int, request: Request, db: Session = Depends(get_db)):
    return _bank_action(request, db, bank.ignore, tx_id)


@app.get("/polityka-prywatnosci", response_class=HTMLResponse)
@app.get("/regulamin", response_class=HTMLResponse)
def legal_page(request: Request, db: Session = Depends(get_db)):
    """Publiczne strony wymagane przy rejestracji aplikacji u posrednika bankowego."""
    operator = db.scalars(select(Company).order_by(Company.id)).first()
    kind = "regulamin" if request.url.path == "/regulamin" else "prywatnosc"
    return templates.TemplateResponse(request, "legal.html", {"kind": kind, "operator": operator})


# --- polaczenie z bankiem (Enable Banking, PSD2)

def _psu_ip(request: Request) -> str:
    fwd = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    return fwd or (request.client.host if request.client else "")


def _bank_conn(db: Session, request: Request, cid: int) -> BankConnection:
    company = current_company(request, db)
    conn = db.get(BankConnection, cid)
    if conn is None or conn.company_id != company.id:
        raise HTTPException(404)
    return conn


@app.get("/bank/polaczenie", response_class=HTMLResponse)
def bank_connection_page(request: Request, psu: str = "business", db: Session = Depends(get_db)):
    company = current_company(request, db)
    configured = enablebanking.is_configured(db)
    app_id, _ = enablebanking.get_config(db) if configured else ("", "")
    banks, banks_error = [], ""
    psu = psu if psu in ("business", "personal") else "business"
    if configured:
        try:
            banks = bank_connect.banks(enablebanking.Client.from_db(db), "PL", psu)
        except (enablebanking.BankApiError, ValueError) as e:
            banks_error = str(e)
    return render(request, db, "bank_connection.html", configured=configured, app_id=app_id, banks=banks,
                  banks_error=banks_error, psu=psu, conns=bank_connect.connections(db, company.id),
                  redirect_url=auth.base_url(request) + "/bank/powrot", warnings=bank_connect.warnings(db, company.id))


@app.post("/bank/polaczenie/konfiguracja")
async def bank_connection_config(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    pem = ""
    f = form.get("key_file")
    if getattr(f, "filename", None):
        raw = await f.read()
        pem = raw[:20000].decode("utf-8", "replace")
    pem = pem or (form.get("key_text") or "")
    try:
        enablebanking.save_config(db, form.get("app_id") or "", pem or None)
        audit(db, web_actor(request), "bank.config", "Zapisano dane aplikacji Enable Banking (klucz zaszyfrowany)")
        db.commit()
        flash(request, "Zapisano. Teraz wybierz bank i kliknij „Podłącz”.")
    except enablebanking.BankApiError as e:
        db.rollback()
        flash(request, str(e))
    return redirect("/bank/polaczenie")


@app.post("/bank/polaczenie/nowe")
async def bank_connection_start(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    form = await request.form()
    try:
        url = bank_connect.start(db, web_actor(request), enablebanking.Client.from_db(db), company,
                                 form.get("aspsp") or "", form.get("psu_type") or "business",
                                 auth.base_url(request) + "/bank/powrot", _psu_ip(request))
        db.commit()
    except (enablebanking.BankApiError, ValueError) as e:
        db.rollback()
        flash(request, str(e))
        return redirect("/bank/polaczenie")
    return RedirectResponse(url, status_code=303)


@app.get("/bank/powrot")
def bank_connection_return(request: Request, state: str = "", code: str = "", error: str = "",
                           error_description: str = "", db: Session = Depends(get_db)):
    actor = web_actor(request)
    try:
        client = enablebanking.Client.from_db(db)
        conn = bank_connect.finish(db, actor, client, state, code, error, error_description, _psu_ip(request))
        db.commit()
    except (enablebanking.BankApiError, ValueError) as e:
        db.rollback()
        flash(request, str(e))
        return redirect("/bank/polaczenie")
    if conn.state != "active":
        flash(request, conn.last_error or "Nie udało się podłączyć banku.")
        return redirect("/bank/polaczenie")
    request.session["company_id"] = conn.company_id
    for old in bank_connect.connections(db, conn.company_id):
        if old.id != conn.id and old.aspsp_name == conn.aspsp_name and old.state in ("active", "expired", "error"):
            bank_connect.disconnect(db, actor, None, old)
    msg = f"Podłączono {conn.aspsp_name} ({len(conn.accounts)} rach.). Zgoda ważna do {conn.valid_until:%d.%m.%Y}."
    try:
        res = bank_connect.sync(db, actor, client, conn)
        msg += f" Pobrano {res['added']} operacji, {res['auto']} wpłat zaksięgowanych automatycznie."
    except (enablebanking.BankApiError, ValueError) as e:
        conn.last_error = str(e)[:1000]
        msg += f" Pierwsze pobranie nie udało się: {e}"
    db.commit()
    flash(request, msg)
    return redirect("/bank")


@app.post("/bank/polaczenie/{cid}/pobierz")
def bank_connection_sync(cid: int, request: Request, db: Session = Depends(get_db)):
    conn = _bank_conn(db, request, cid)
    try:
        res = bank_connect.sync(db, web_actor(request), enablebanking.Client.from_db(db), conn)
        db.commit()
        flash(request, f"{conn.aspsp_name}: {res['added']} nowych operacji, {res['auto']} wpłat zaksięgowanych, "
                       f"{res['suggested']} propozycji." if conn.state == "active" else conn.last_error)
    except (enablebanking.BankApiError, ValueError) as e:
        db.rollback()
        conn = db.get(BankConnection, cid)
        conn.last_error = str(e)[:1000]
        db.commit()
        flash(request, str(e))
    return redirect("/bank")


@app.post("/bank/polaczenie/{cid}/odlacz")
def bank_connection_delete(cid: int, request: Request, db: Session = Depends(get_db)):
    conn = _bank_conn(db, request, cid)
    try:
        client = enablebanking.Client.from_db(db)
    except enablebanking.BankApiError:
        client = None
    bank_connect.disconnect(db, web_actor(request), client, conn)
    db.commit()
    flash(request, f"Odłączono {conn.aspsp_name}. Pobrane operacje zostają w Banku.")
    return redirect("/bank/polaczenie")


# ---------------------------------------------------------------- poczta

def _company_accounts(db: Session, company_id: int) -> list[MailAccount]:
    return list(db.scalars(select(MailAccount).where(MailAccount.company_id == company_id).order_by(MailAccount.id)))


def _get_message(db: Session, request: Request, mid: int) -> MailMessage:
    m = db.get(MailMessage, mid)
    # skrzynka innej organizacji jest odfiltrowana (app/tenancy.py), wtedy m.account to None
    if m is None or m.account is None or m.account.company_id != current_company(request, db).id:
        raise HTTPException(404)
    return m


def _mail_counted(a: MailAccount) -> bool:
    """Skrzynka liczy sie do nieprzeczytanych: aktywna (nieaktywna to archiwum). Na panelu testowym wszystkie skrzynki
    sa celowo wylaczone (kopia danych, bez wysylki): licznik ma tam pokazywac to samo co program (wlasciciel 5.12.2026)."""
    return bool(a.active) or config.TEST_PANEL


def _mail_counted_cond():
    return sa_true() if config.TEST_PANEL else MailAccount.active.is_(True)


def _mail_unread(db: Session, request: Request, companies: list[Company]) -> dict[int, int]:
    """Nieprzeczytane w Odebranych aktywnych skrzynek (archiwa bez synchronizacji pomijamy), osobno dla kazdej firmy."""
    ids = [c.id for c in companies]
    if not ids:
        return {}
    rows = db.execute(
        select(MailAccount.company_id, func.count()).select_from(MailMessage)
        .join(MailAccount, MailAccount.id == MailMessage.account_id)
        .where(MailAccount.company_id.in_(ids), _mail_counted_cond(),  # bez archiwow (np. import z Firmao)
               _folder_cond("odebrane"), MailMessage.seen.is_(False), MailMessage.folder != "firmao")
        .group_by(MailAccount.company_id)).all()
    found = {cid: n for cid, n in rows}
    return {cid: int(found.get(cid, 0)) for cid in ids}


@app.get("/poczta/nieprzeczytane")
def mail_unread_counts(request: Request, db: Session = Depends(get_db)):
    """Licznik przy nazwie firmy u gory: odswiezany co minute bez przeladowania strony. Rola bez Poczty
    i plan bez modulu poczty dostaja 403 juz w middleware (adres zaczyna sie od /poczta)."""
    counts = _mail_unread(db, request, users_mod.org_companies(db, request.session.get("org_id")))
    return JSONResponse({"firmy": {str(k): v for k, v in counts.items()}},
                        headers={"Cache-Control": "no-store"})


MAIL_FOLDERS = {"odebrane": "Odebrane", "wyslane": "Wysłane", "zaplanowane": "Zaplanowane", "robocze": "Robocze",
                "archiwum": "Archiwum", "spam": "Spam", "kosz": "Kosz"}
# Kolory skrzynek w Poczcie (kropka w menu i etykieta przy mailu w widoku "Wszystkie skrzynki").
MAIL_COLORS = ("#2f6bed", "#c0398a", "#1f9d6b", "#e07a12", "#7a4ddb", "#0f8fa8")
MAIL_KONTO_COOKIE = "poczta_konto"


def _folder_cond(f: str):
    return {
        "odebrane": and_(MailMessage.direction == "in", MailMessage.box == ""),
        "wyslane": and_(MailMessage.direction == "out", MailMessage.box == ""),
        "zaplanowane": MailMessage.direction == "sch",
        "robocze": MailMessage.direction == "drf",
        "archiwum": MailMessage.box == "archiwum",
        "spam": MailMessage.box == "spam",
        "kosz": MailMessage.box == "kosz",
        global_search.MAIL_FOLDER: global_search.mail_search_folder(),
    }[f]


def _mail_order_key(request: Request, company_id: int) -> str:
    return f"mailorder:{int(request.session.get('user_id') or 0)}:{int(company_id)}"


def _mail_ordered(db: Session, request: Request, company_id: int, accounts: list[MailAccount]) -> list[MailAccount]:
    """Skrzynki w kolejnosci ustawionej przez uzytkownika (strzalki w Poczcie); nowe na koncu."""
    row = db.get(AppSetting, _mail_order_key(request, company_id))
    order = [int(x) for x in (row.value if row else "").split(",") if x.isdigit()]
    pos = {aid: i for i, aid in enumerate(order)}
    return sorted(accounts, key=lambda a: (pos.get(a.id, len(order)), a.id))


def _mail_default_key(request: Request, company_id: int) -> str:
    return f"maildefault:{int(request.session.get('user_id') or 0)}:{int(company_id)}"


def _mail_default_id(db: Session, request: Request, company_id: int, accounts: list[MailAccount]) -> int:
    """Skrzynka dla nowej wiadomosci: zaznaczona gwiazdka przez zalogowana osobe (w tej firmie), inaczej pierwsza
    aktywna w jej kolejnosci skrzynek. Odpowiedz i tak idzie z adresu, na ktory przyszla wiadomosc."""
    active = [a for a in accounts if a.active]
    row = db.get(AppSetting, _mail_default_key(request, company_id))
    aid = int(row.value) if row and (row.value or "").isdigit() else 0
    if any(a.id == aid for a in active):
        return aid
    ordered = _mail_ordered(db, request, company_id, active)
    return ordered[0].id if ordered else 0


@app.post("/poczta/skrzynki/domyslna")
async def mail_default_account(request: Request, db: Session = Depends(get_db)):
    """Gwiazdka przy skrzynce: z niej startuje nowa wiadomosc (zapamietane dla zalogowanej osoby i firmy)."""
    company = current_company(request, db)
    form = await request.form()
    konto = form.get("konto") or ""
    acc = next((a for a in _company_accounts(db, company.id) if a.active and str(a.id) == konto), None)
    if acc is not None and request.session.get("user_id"):
        key = _mail_default_key(request, company.id)
        row = db.get(AppSetting, key) or AppSetting(key=key)
        row.value = str(acc.id)
        db.add(row)
        db.commit()
        flash(request, f"Nowe wiadomości będą wychodzić z {acc.email}.")
    back = form.get("wroc") or "/poczta"
    return redirect(back if back.startswith("/") and not back.startswith("//") else "/poczta")


@app.post("/poczta/skrzynki/kolejnosc")
async def mail_reorder(request: Request, db: Session = Depends(get_db)):
    """Przesuwa skrzynke w gore albo w dol w menu Poczty (zapamietane dla zalogowanej osoby i firmy)."""
    company = current_company(request, db)
    form = await request.form()
    accounts = _mail_ordered(db, request, company.id, _company_accounts(db, company.id))
    ids = [a.id for a in accounts]
    kierunek, _, konto = (form.get("ruch") or "").partition(":")  # np. "gora:5"
    aid = int(konto) if konto.isdigit() else 0
    if aid in ids and request.session.get("user_id"):
        i = ids.index(aid)
        j = i - 1 if kierunek == "gora" else i + 1
        if 0 <= j < len(ids):
            ids[i], ids[j] = ids[j], ids[i]
            key = _mail_order_key(request, company.id)
            row = db.get(AppSetting, key) or AppSetting(key=key)
            row.value = ",".join(map(str, ids))
            db.add(row)
            db.commit()
    back = form.get("wroc") or "/poczta"
    return redirect(back if back.startswith("/") and not back.startswith("//") else "/poczta")


def _mail_label(a: MailAccount) -> str:
    """Krotka nazwa skrzynki: marka, nazwa nadawcy albo adres."""
    return (a.brand.name if a.brand else "") or a.display_name or a.email


@app.get("/poczta", response_class=HTMLResponse)
def mail_list(request: Request, konto: int | None = None, q: str = "", kierunek: str = "", f: str = "odebrane",
              db: Session = Depends(get_db)):
    company = current_company(request, db)
    by_id = _company_accounts(db, company.id)
    accounts = _mail_ordered(db, request, company.id, by_id)
    acc_ids = {a.id for a in accounts}
    chosen = konto is not None
    if konto is None:
        # Program pamieta ostatnio otwarta skrzynke (osobno dla kazdej firmy).
        raw = request.cookies.get(MAIL_KONTO_COOKIE, "")
        prev = dict(x.split(":", 1) for x in raw.split(",") if x.count(":") == 1)
        try:
            konto = int(prev.get(str(company.id), 0))
        except ValueError:
            konto = 0
    if konto not in acc_ids:
        konto = 0
    if kierunek == "out" and f == "odebrane":
        f = "wyslane"
    # "szukaj" (z wyszukiwarki calego programu): wszystkie foldery poza roboczymi, zaplanowanymi, spamem i koszem.
    f = f if f in MAIL_FOLDERS or f == global_search.MAIL_FOLDER else "odebrane"
    ids = [a.id for a in accounts if not konto or a.id == konto]
    rows, counts = [], {}
    labels = [_mail_label(a) for a in accounts]
    # Kolor wg kolejnosci zalozenia skrzynki, zeby nie zmienial sie po przestawieniu kolejnosci.
    color = {a.id: MAIL_COLORS[i % len(MAIL_COLORS)] for i, a in enumerate(by_id)}
    # Dwie skrzynki z ta sama nazwa nadawcy (np. nazwa firmy) rozrozniamy adresem.
    meta = {a.id: {"color": color[a.id],
                   "label": labels[i] if labels.count(labels[i]) == 1 else a.email, "unread": 0,
                   "counts": {}} for i, a in enumerate(accounts)}
    if ids:
        stmt = select(MailMessage).where(MailMessage.account_id.in_(ids), _folder_cond(f))
        if q:
            stmt = stmt.where(global_search.mail_cond(q))
        order = (MailMessage.send_at, MailMessage.id) if f == "zaplanowane" else \
            (MailMessage.date.desc(), MailMessage.id.desc())
        rows = db.scalars(stmt.options(selectinload(MailMessage.attachments).defer(MailAttachment.blob),
                                       selectinload(MailMessage.contractor), selectinload(MailMessage.invoice))
                          .order_by(*order).limit(200)).all()
        all_ids = [a.id for a in accounts]
        # Liczniki dla kazdej skrzynki: nieprzeczytane w Odebranych, robocze, zaplanowane, spam.
        for key in ("odebrane", "robocze", "zaplanowane", "spam"):
            cond = _folder_cond(key)
            if key == "odebrane":
                # Historia z Firmao to archiwum, nie nowe maile: nie liczy sie do nieprzeczytanych.
                cond = and_(cond, MailMessage.seen.is_(False), MailMessage.folder != "firmao")
            for acc_id, n in db.execute(select(MailMessage.account_id, func.count()).where(
                    MailMessage.account_id.in_(all_ids), cond).group_by(MailMessage.account_id)).all():
                meta[acc_id]["counts"][key] = n
        for a in accounts:
            meta[a.id]["unread"] = meta[a.id]["counts"].get("odebrane", 0)
        # Licznik "Wszystkie" jak przy nazwie firmy: bez nieaktywnych archiwow, chyba ze wybrano te skrzynke.
        scope = [a for a in accounts if a.id == konto] if konto else [a for a in accounts if _mail_counted(a)]
        for key in ("odebrane", "robocze", "zaplanowane", "spam"):
            src = scope if key == "odebrane" else [a for a in accounts if a.id in ids]
            counts[key] = sum(meta[a.id]["counts"].get(key, 0) for a in src)
    resp = render(request, db, "mail_list.html", accounts=accounts, rows=rows, konto=konto, q=q, folder=f,
                  FOLDERS=MAIL_FOLDERS, counts=counts, today=clock.today_local(), when_label=mail_schedule.label,
                  meta=meta, all_unread=sum(meta[a.id]["unread"] for a in accounts if _mail_counted(a)),
                  kontr=mail.list_contractors(db, company.id, rows),
                  mail_default=_mail_default_id(db, request, company.id, accounts))
    # Po powrocie z wiadomosci (przycisk Wstecz) przegladarka nie moze pokazac starej listy z pamieci:
    # wiadomosc jest juz przeczytana, a licznik mniejszy.
    resp.headers["Cache-Control"] = "no-store"
    if chosen:
        raw = request.cookies.get(MAIL_KONTO_COOKIE, "")
        prev = {k: v for k, v in (x.split(":", 1) for x in raw.split(",") if x.count(":") == 1)
                if k.isdigit() and v.isdigit()}
        prev[str(company.id)] = str(konto)
        resp.set_cookie(MAIL_KONTO_COOKIE, ",".join(f"{k}:{v}" for k, v in list(prev.items())[-20:]),
                        max_age=365 * 86400, httponly=True, samesite="lax", secure=request.url.scheme == "https")
    return resp


def _mail_back(form_or_query, default: str = "odebrane") -> str:
    f = form_or_query.get("f") or default
    f = f if f in MAIL_FOLDERS else default
    konto = str(form_or_query.get("konto") or "")
    q = form_or_query.get("q") or ""
    url = f"/poczta?f={f}" + (f"&konto={konto}" if konto.isdigit() else "")
    return url + (f"&q={quote(q)}" if q else "")


def _flash_mail_errors(request: Request, done: str, errors: list[str]) -> None:
    if errors:
        flash(request, (done + " " if done else "") + "Nie udało się na serwerze poczty, w Sygnavo bez zmian dla: "
              + "; ".join(errors))
    elif done:
        flash(request, done)


@app.post("/poczta/zaznaczone")
async def mail_bulk(request: Request, db: Session = Depends(get_db)):
    """Akcje na zaznaczonych mailach z listy (ptaszki): usun, przywroc, usun na zawsze, archiwum, przeczytane."""
    company = current_company(request, db)
    form = await request.form()
    action = form.get("akcja") or ""
    back = _mail_back(form)
    ids = [int(x) for x in form.getlist("ids") if str(x).isdigit()]
    accs = select(MailAccount.id).where(MailAccount.company_id == company.id)
    msgs = list(db.scalars(select(MailMessage).where(MailMessage.id.in_(ids or [-1]),
                                                     MailMessage.account_id.in_(accs))))
    if not msgs:
        flash(request, "Zaznacz wiadomości ptaszkami.")
        return redirect(back)
    n, errors, done = len(msgs), [], ""
    if action == "usun":
        drafts = [m for m in msgs if m.direction == "drf"]
        planned = [m for m in msgs if m.direction == "sch"]
        for m in drafts:
            db.delete(m)
        errors = mail.move_to_trash(db, [m for m in msgs if m.direction in ("in", "out")])
        done = f"Przeniesiono do kosza: {n - len(planned) - len(drafts)}." if n - len(planned) - len(drafts) else ""
        if drafts:
            done += f" Usunięto wersje robocze: {len(drafts)}."
        if planned:
            done += f" Zaplanowanych ({len(planned)}) nie usunięto: najpierw anuluj ich wysyłkę."
    elif action == "przywroc":
        errors = mail.restore_from_trash(db, msgs)
        done = f"Przywrócono: {sum(1 for m in msgs if m.box == '')}."
    elif action == "usun_na_zawsze":
        errors = mail.delete_forever(db, msgs)
        done = "Usunięto na zawsze." if not errors else ""
    elif action == "archiwum":
        for m in msgs:
            if m.direction in ("in", "out") and m.box in ("", "archiwum"):
                m.box = "" if form.get("f") == "archiwum" else "archiwum"
                mail.mark_seen(m)
        done = "Przywrócono z archiwum." if form.get("f") == "archiwum" else "Przeniesiono do archiwum."
    elif action == "przeczytane":
        for m in msgs:
            mail.mark_seen(m)
        done = "Oznaczono jako przeczytane."
    elif action == "nieprzeczytane":
        errors = mail.mark_unseen(db, msgs)
        done = "Oznaczono jako nieprzeczytane."
    else:
        raise HTTPException(400)
    audit(db, web_actor(request), "mail.bulk", f"Poczta: {action} ({n} wiad.)", company_id=company.id)
    db.commit()
    _flash_mail_errors(request, done.strip(), errors)
    return redirect(back)


@app.post("/poczta/{mid}/usun")
async def mail_delete(mid: int, request: Request, db: Session = Depends(get_db)):
    m = _get_message(db, request, mid)
    form = await request.form()
    back = _mail_back(form, "wyslane" if m.direction == "out" else "odebrane")
    if m.direction not in ("in", "out"):
        raise HTTPException(400)
    errors = mail.move_to_trash(db, [m])
    audit(db, web_actor(request), "mail.trash", f"Do kosza: {m.subject or '(bez tematu)'}", company_id=m.account.company_id)
    db.commit()
    _flash_mail_errors(request, "" if errors else "Przeniesiono do kosza. Cofniesz w folderze Kosz → Przywróć.", errors)
    return redirect(back if not errors else f"/poczta/{mid}")


@app.post("/poczta/{mid}/przywroc")
def mail_restore(mid: int, request: Request, db: Session = Depends(get_db)):
    m = _get_message(db, request, mid)
    errors = mail.restore_from_trash(db, [m])
    db.commit()
    _flash_mail_errors(request, "" if errors else "Przywrócono z kosza.", errors)
    return redirect(f"/poczta/{mid}")


@app.post("/poczta/{mid}/usun-na-zawsze")
def mail_delete_forever(mid: int, request: Request, db: Session = Depends(get_db)):
    m = _get_message(db, request, mid)
    if m.box != "kosz":
        raise HTTPException(400)
    company_id, subject = m.account.company_id, m.subject
    errors = mail.delete_forever(db, [m])
    audit(db, web_actor(request), "mail.delete", f"Usunięto na zawsze: {subject or '(bez tematu)'}", company_id=company_id)
    db.commit()
    _flash_mail_errors(request, "" if errors else "Usunięto na zawsze.", errors)
    return redirect("/poczta?f=kosz" if not errors else f"/poczta/{mid}")


@app.post("/poczta/{mid}/archiwum")
def mail_archive(mid: int, request: Request, db: Session = Depends(get_db)):
    m = _get_message(db, request, mid)
    back = "wyslane" if m.direction == "out" else "odebrane"
    m.box = "" if m.box == "archiwum" else "archiwum"
    mail.mark_seen(m)
    db.commit()
    flash(request, "Przeniesiono do archiwum." if m.box else "Przywrócono z archiwum.")
    return redirect(f"/poczta?f={back if m.box else 'archiwum'}")


@app.post("/poczta/{mid}/nie-spam")
def mail_not_spam(mid: int, request: Request, db: Session = Depends(get_db)):
    m = _get_message(db, request, mid)
    m.box = ""
    db.commit()
    flash(request, "Przywrócono do Odebranych w Sygnavo. Na serwerze poczty mail został w spamie; "
                   "jeśli chcesz, oznacz go tam jako „To nie spam”.")
    return redirect("/poczta?f=spam")


@app.post("/poczta/robocze/{mid}/usun")
def mail_draft_delete(mid: int, request: Request, db: Session = Depends(get_db)):
    m = _get_message(db, request, mid)
    if m.direction != "drf":
        raise HTTPException(404)
    db.delete(m)
    db.commit()
    flash(request, "Usunięto wersję roboczą.")
    return redirect("/poczta?f=robocze")


@app.post("/poczta/odswiez")
def mail_refresh(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    n, errors = 0, []
    for acc in _company_accounts(db, company.id):
        if acc.active:
            n += mail.sync_account(db, acc)
            db.commit()
            if acc.last_error:
                errors.append(f"{acc.email}: {acc.last_error}")
    flash(request, f"Nowych wiadomości: {n}." + (" Błędy: " + "; ".join(errors) if errors else ""))
    return redirect("/poczta")


def _fwd_attachments(db: Session, request: Request, ids) -> list[MailAttachment]:
    """Zalaczniki maili biezacej firmy do "Wyslij zalaczniki" (sam plik, bez tresci i cytatu oryginalu)."""
    want = [int(x) for x in ids if str(x).isdigit()][:30]
    if not want:
        return []
    company = current_company(request, db)
    rows = db.scalars(select(MailAttachment).join(MailMessage, MailAttachment.message_id == MailMessage.id)
                      .join(MailAccount, MailMessage.account_id == MailAccount.id)
                      .where(MailAttachment.id.in_(want), MailAccount.company_id == company.id,
                             MailAttachment.inline.is_(False))).all()
    order = {aid: i for i, aid in enumerate(want)}
    return sorted([a for a in rows if a.stored], key=lambda a: order.get(a.id, 0))


@app.get("/poczta/nowa", response_class=HTMLResponse)
def mail_compose(request: Request, faktura: int = 0, odpowiedz: int = 0, kontrahent: int = 0, do: str = "",
                 przypomnienie: int = 0, szablon: int = 0, oferta: int = 0, kontakt: int = 0, robocza: int = 0,
                 zamowienie: int = 0, konto: int = 0, zalaczniki: list[str] = Query([]),
                 przekaz: int = 0, zal: int = 1, wz: int = 0, db: Session = Depends(get_db)):
    company = current_company(request, db)
    accounts = [a for a in _company_accounts(db, company.id) if a.active]
    fwd_orig = _get_message(db, request, przekaz) if przekaz else None
    fwd_missing: list[str] = []
    if fwd_orig is not None and mail.needs_inline(fwd_orig):
        try:
            mail.ensure_inline(db, fwd_orig)  # stary mail: obrazki z tresci doczytujemy raz, zeby poszly z przekazaniem
        except (mail.MailError, OSError, ValueError, imaplib.IMAP4.error):
            db.rollback()
            fwd_orig = _get_message(db, request, przekaz)
    if fwd_orig is not None:
        # "Przekaz dalej": z zalacznikami (zapisane pliki oryginalu) albo bez; plikow niezapisanych w Sygnavo
        # (za duze, historia z Firmao) nie da sie dolaczyc, formularz pokazuje ich nazwy.
        zalaczniki = [",".join(str(a.id) for a in fwd_orig.files if a.stored)] if zal else []
        fwd_missing = [a.filename or "załącznik" for a in fwd_orig.files if not a.stored] if zal else []
    fwd = _fwd_attachments(db, request, [x for v in zalaczniki for x in str(v).split(",")])
    if fwd and not konto:
        # "Wyslij zalaczniki": z tej skrzynki, na ktora przyszedl oryginal (jak odpowiedz), bez jego tresci.
        racc = _reply_account(fwd[0].message, accounts) if fwd[0].message else None
        konto = racc.id if racc else 0
    # "Nowa wiadomosc" z otwartej skrzynki wysyla z tej skrzynki.
    draft = {"to": do, "cc": "", "subject": "", "body": "", "in_reply_to": "", "invoice_id": 0,
             "account_id": konto if any(a.id == konto for a in accounts) else
             _mail_default_id(db, request, company.id, accounts),
             "reminder": "", "offer_id": 0, "brand_id": "", "draft_id": 0, "order_id": 0, "reply_id": 0, "fwd": False,
             "wz_id": 0, "back": request.query_params.get("wroc", "")}
    if fwd:
        import os.path as _osp
        draft["subject"] = ", ".join(dict.fromkeys(_osp.splitext(a.filename)[0] for a in fwd))[:200]
    kept = []
    if robocza:
        d = _get_message(db, request, robocza)
        if d.direction in ("drf", "sch"):
            draft.update(to=d.to_addrs, cc=d.cc_addrs, subject=d.subject, in_reply_to=d.in_reply_to,
                         body=d.body_html or mail_templates.text_to_html(d.body_text),
                         invoice_id=d.invoice_id or 0, account_id=d.account_id, draft_id=d.id)
            info = mail_schedule.meta(d)
            draft.update(brand_id=info.get("brand_id") or "", offer_id=int(info.get("offer_id") or 0),
                         order_id=int(info.get("order_id") or 0), reminder=info.get("reminder") or "",
                         reply_id=int(info.get("reply_id") or 0), quote_on=info.get("quote", "1") != "0",
                         wz_id=int(info.get("wz_id") or 0),
                         fwd=info.get("fwd") == "1")
            if d.direction == "sch" and d.send_at:
                draft.update(send_date=d.send_at.strftime("%Y-%m-%d"), send_time=d.send_at.strftime("%H:%M"),
                             scheduled=mail_schedule.label(d.send_at, True))
            kept = [a for a in d.attachments if a.stored]
    inv = offer = order = dlv = None
    tpl_kind, tpls, tpl = "general", [], None
    if wz:
        # "Wyslij mailem" z WZ: szablon "Wysylka WZ", PDF WZ w zalaczniku (z cenami albo bez), Do = kontrahent.
        dlv = _get_wz(db, request, wz)
        if dlv.status != "issued":
            flash(request, "Szkic WZ nie wysyła się mailem. Najpierw wystaw dokument.")
            return redirect(f"/wz/{dlv.id}")
        draft["wz_id"] = dlv.id
        draft["brand_id"] = getattr(dlv, "brand_id", None) or ""  # marka WZ (galaz z wyborem marki na WZ)
        if dlv.contractor is not None:
            draft["to"] = draft["to"] or next((x for raw in (dlv.contractor.email, dlv.contractor.invoice_email)
                                               for x in [(raw or "").replace(";", ",").split(",")[0].strip()] if x), "")
        tpl_kind = "wz"
    elif draft["wz_id"]:
        dlv = db.get(Delivery, draft["wz_id"])  # wersja robocza / zaplanowana wysylka WZ
        if dlv is None or dlv.company_id != company.id:
            dlv, draft["wz_id"] = None, 0
    if zamowienie:
        order = _get_order(db, request, zamowienie)
        draft["order_id"] = order.id
        draft["brand_id"] = order.brand_id or ""
        draft["to"] = draft["to"] or order.email.split(",")[0].strip() or \
            (order.contractor.email.split(",")[0].strip() if order.contractor and order.contractor.email else "")
        tpl_kind = "order" if order.direction == "purchase" else "general"
    if faktura:
        inv = get_invoice(db, request, faktura)
        draft["invoice_id"] = inv.id
        draft["brand_id"] = inv.brand_id or ""
        draft["to"] = draft["to"] or (inv.contractor.invoice_to if inv.contractor else "")
        tpl_kind = "invoice"
        if przypomnienie and inv.status == "issued" and inv.to_pay > 0:
            tpl_kind = "reminder"
            draft["reminder"] = "1"
    if oferta:
        offer = _get_offer(db, request, oferta)
        draft["offer_id"] = offer.id
        draft["brand_id"] = offer.brand_id or ""
        draft["to"] = draft["to"] or offer.email.split(",")[0].strip() or \
            (offer.contractor.email.split(",")[0].strip() if offer.contractor and offer.contractor.email else "")
        tpl_kind = "offer"
    if odpowiedz:
        orig = _get_message(db, request, odpowiedz)
        racc = _reply_account(orig, accounts)
        draft["account_id"] = racc.id if racc else 0
    if fwd_orig is not None:
        # Przekazanie idzie ze skrzynki, do ktorej nalezy wiadomosc (tak samo jak odpowiedz).
        racc = _reply_account(fwd_orig, accounts)
        draft["account_id"] = racc.id if racc else draft["account_id"]
    if True:
        # Lista szablonow w nowej wiadomosci i w odpowiedzi; domyslny szablon skrzynki wstawia sie od razu.
        mail_templates.ensure_defaults(db, company)
        tpls = db.scalars(select(EmailTemplate).where(EmailTemplate.company_id == company.id)
                          .order_by(EmailTemplate.kind, EmailTemplate.is_default.desc(), EmailTemplate.name)).all()
        tpls = [t for t in tpls if t.kind != "podpis"]  # podpisy wybiera sie osobno (pole Podpis)
        if not (faktura or oferta or zamowienie or wz):
            # Bez dokumentu tylko szablony ogolne: w szablonach faktury/oferty znaczniki {numer}, {kwota}
            # zostalyby puste i psulyby tekst.
            tpls = [t for t in tpls if t.kind == "general"]
        acc_id = draft["account_id"] or (accounts[0].id if accounts else 0)
        tpl = next((t for t in tpls if t.id == szablon and t.account_id in (None, acc_id)), None)
        if tpl is None and not robocza and not (faktura or oferta or zamowienie or wz):
            # Zwykly mail i odpowiedz: domyslny szablon ogolny tej skrzynki (zaznaczony w Szablonach), inaczej nic.
            tpl = next((t for t in tpls if t.kind == "general" and t.account_id == acc_id and t.is_default), None)
        if tpl is None and (faktura or oferta or zamowienie or wz):
            # Domyslny szablon rodzaju: najpierw przypisany do skrzynki, z ktorej wysylamy, potem wspolny.
            acc_id = draft["account_id"] or (accounts[0].id if accounts else 0)
            kinds = [t for t in tpls if t.kind == tpl_kind and t.account_id in (None, acc_id)]
            kinds.sort(key=lambda t: (t.account_id != acc_id, not t.is_default, t.name))
            tpl = kinds[0] if kinds else mail_templates.default_for(db, company, tpl_kind)
        db.commit()
        if tpl is not None:
            ctx = mail_templates.context(company, inv, delivery=dlv, offer=offer, order=order)
            sender = next((a for a in accounts if a.id == acc_id), None)
            if sender is not None:
                mail_templates.with_account(ctx, company, sender)
            mail_templates.with_footer(ctx, tpl.footer)
            pay_url = online_pay.link_for_mail(db, company, auth.base_url(request), invoice=inv) if inv else ""
            ctx["link_platnosci"] = pay_url
            if not (odpowiedz or fwd_orig is not None):
                draft["subject"] = mail_templates.render_subject(tpl.subject, ctx)
            if tpl.body_html:
                draft["body"] = mail_templates.render_html(tpl.body_html, ctx)
                if "{link_platnosci}" not in tpl.body_html:
                    draft["body"] = online_pay.insert_into_html(draft["body"], pay_url)
            else:
                body = mail_templates.render(tpl.body, ctx)
                if "{link_platnosci}" not in (tpl.body or ""):
                    body = online_pay.insert_into_body(body, pay_url)
                draft["body"] = online_pay.text_to_html_with_button(body, pay_url)
            db.commit()
            draft["brand_id"] = draft["brand_id"] or tpl.brand_id or ""
    # Pole "Do" przy kontrahencie (z karty, osoby, faktury, oferty, zamowienia): po kliknieciu lista jego osob.
    ctr = (inv.contractor_id if inv else None) or (offer.contractor_id if offer else None) \
        or (order.contractor_id if order else None) or (dlv.contractor_id if dlv else None)
    if kontakt:
        p = _own(db, request, Contact, kontakt)
        if p and p.email and not draft["to"]:
            draft["to"] = p.email.split(",")[0].strip()
        ctr = ctr or (p.contractor_id if p else None)
    if kontrahent:
        c = _own(db, request, Contractor, kontrahent)
        if c and c.email and not draft["to"]:
            draft["to"] = c.email.split(",")[0].strip()
        ctr = ctr or (c.id if c else None)
    draft["contractor_id"] = ctr or 0
    if odpowiedz:
        draft["to"] = orig.from_addr if orig.direction == "in" else orig.to_addrs
        subj = orig.subject or ""
        draft["subject"] = subj if subj.lower().startswith(("re:", "odp:")) else f"Re: {subj}"
        draft["in_reply_to"] = orig.message_id
        # Cytat nie trafia do pola tresci: piszesz na gorze, oryginal dolacza sie przy wysylce (jak w Gmailu).
        draft["reply_id"] = orig.id
        if orig.invoice_id:
            draft["invoice_id"] = orig.invoice_id
    if fwd_orig is not None:
        # Odbiorce wpisujesz sam; temat "Fwd: ...", tresc oryginalu dolacza sie pod Twoim tekstem przy wysylce.
        subj = fwd_orig.subject or ""
        draft["subject"] = subj if subj.lower().startswith(("fwd:", "fw:", "pd:")) else f"Fwd: {subj}".strip()
        draft["reply_id"], draft["fwd"] = fwd_orig.id, True
    return _compose(request, db, accounts, draft, inv=inv, offer=offer, tpls=tpls, tpl=tpl,
                    query=dict(request.query_params), order=order, kept=kept, fwd=fwd, fwd_missing=fwd_missing,
                    dlv=dlv)


def _reply_account(orig: MailMessage, accounts: list[MailAccount]) -> MailAccount | None:
    """Odpowiedz idzie zawsze z adresu, na ktory przyszla wiadomosc: najpierw skrzynka o adresie z pola Do/DW
    (np. alias w tej samej firmie), potem skrzynka, ktora ja pobrala; archiwum (nieaktywna) -> aktywna o tym adresie."""
    active = {a.email.lower(): a for a in accounts if a.active}
    if orig.direction == "in":
        rcpt = [addr.lower() for _, addr in email.utils.getaddresses([orig.to_addrs or "", orig.cc_addrs or ""])]
    else:
        rcpt = [(orig.from_addr or "").lower()]
    for addr in rcpt:
        if addr in active:
            return active[addr]
    if orig.account is not None and orig.account.active and orig.account.email.lower() in active:
        return orig.account
    if orig.account is not None and orig.account.email.lower() in active:
        return active[orig.account.email.lower()]
    return None


def _reply_original(db: Session, request: Request, rid) -> MailMessage | None:
    """Wiadomosc, na ktora odpowiadamy (cytat), tylko z biezacej firmy; usunieta albo obca: brak cytatu."""
    m = db.get(MailMessage, int(rid or 0)) if str(rid or "").isdigit() and int(rid or 0) else None
    if m is None or m.account is None or m.account.company_id != current_company(request, db).id:
        return None
    return m


def _compose(request: Request, db: Session, accounts, draft: dict, **kw):
    """Ekran nowej wiadomosci; termin "Zaplanuj" domyslnie jutro 8:00 (czas polski)."""
    if not draft.get("send_date"):
        when = mail_schedule.default_when()
        draft["send_date"], draft["send_time"] = when.strftime("%Y-%m-%d"), when.strftime("%H:%M")
    kw.setdefault("kept", [])
    kw.setdefault("fwd", [])
    kw.setdefault("fwd_missing", [])
    orig = _reply_original(db, request, draft.get("reply_id"))
    draft["reply_id"] = orig.id if orig else 0
    draft["fwd"] = bool(draft.get("fwd")) and orig is not None
    draft.setdefault("quote_on", True)
    kw["quote"] = (mail.forward_quote(orig) if draft["fwd"] else mail.reply_quote(orig)) if orig else None
    # Podglad przekazywanej wiadomosci z wygladem i obrazkami (ta sama ramka co w widoku maila).
    kw["fwd_frame"] = orig.id if orig is not None and draft["fwd"] and (orig.body_html or "").strip() else 0
    # Odpowiedz: nadawca ustalony (adres, na ktory przyszla wiadomosc), bez zmiany w polu Od.
    racc = _reply_account(orig, list(accounts)) if orig else None
    kw["reply_acc"] = racc
    if racc is not None:
        draft["account_id"] = racc.id
    kw["logos_json"] = script_json(_logo_uris(db, current_company(request, db)))
    kw["mail_default"] = _mail_default_id(db, request, current_company(request, db).id, accounts)
    kw["ai_left"] = ai_text.remaining(db, request) if ai_text.available(db, request) else None
    return render(request, db, "mail_compose.html", accounts=accounts, draft=draft, presets=mail_schedule.presets(),
                  sched_label=mail_schedule.label, **kw)


@app.post("/poczta/nowa")
async def mail_send(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    # Tresc moze miec wklejone obrazki (zrzuty ekranu jako data:), wiec pole tresci bywa wieksze niz domyslny 1 MB.
    form = await request.form(max_part_size=30 * 1024 * 1024)
    accounts = {a.id: a for a in _company_accounts(db, company.id) if a.active}
    draft = {k: (form.get(k) or "") for k in ("to", "cc", "subject", "body", "in_reply_to", "reminder", "brand_id",
                                              "send_date", "send_time")}
    draft["account_id"] = int(form.get("account_id") or 0)
    draft["invoice_id"] = int(form.get("invoice_id") or 0)
    draft["offer_id"] = int(form.get("offer_id") or 0)
    draft["draft_id"] = int(form.get("draft_id") or 0)
    draft["order_id"] = int(form.get("order_id") or 0)
    draft["wz_id"] = int(form.get("wz_id") or 0) if str(form.get("wz_id") or "").isdigit() else 0
    rid = form.get("reply_id") or ""
    draft["reply_id"] = int(rid) if rid.isdigit() else 0
    draft["quote_on"] = form.get("quote_on") == "1"
    draft["fwd"] = form.get("fwd") == "1" and bool(draft["reply_id"])
    draft["back"] = form.get("back") or ""  # powrot na karte kontrahenta / osoby zostaje tez po bledzie wysylki
    # Tresc z edytora Grafika / HTML: HTML oczyszczony + wersja tekstowa (czesc text/plain, wyszukiwanie).
    body_html = mail.clean_html(draft["body"]) if form.get("body_fmt") == "html" else ""
    body_text = mail.html_to_text(body_html) if body_html else draft["body"]
    if not body_html:
        draft["body"] = mail_templates.text_to_html(draft["body"])
    order = _get_order(db, request, draft["order_id"]) if draft["order_id"] else None
    dlv = _get_wz(db, request, draft["wz_id"]) if draft["wz_id"] else None
    reply_orig = _reply_original(db, request, draft["reply_id"])
    if reply_orig is not None:
        # Odpowiedz zawsze z adresu, na ktory przyszla wiadomosc (pole Od jest zablokowane, tu pilnujemy tego samego).
        racc = _reply_account(reply_orig, list(accounts.values()))
        if racc is not None:
            draft["account_id"] = racc.id
    acc = accounts.get(draft["account_id"])
    if draft["draft_id"] and db.get(MailMessage, draft["draft_id"]) is None:
        # Zaplanowany mail wyszedl (albo wersja robocza zostala usunieta), zanim zapisano zmiany.
        flash(request, "Tej wiadomości już nie ma w Zaplanowanych ani w Roboczych. Jeśli była zaplanowana, "
                       "została wysłana o czasie: sprawdź folder Wysłane.")
        return redirect("/poczta?f=wyslane")
    old_draft = _get_message(db, request, draft["draft_id"]) if draft["draft_id"] else None
    if old_draft is not None and old_draft.direction not in ("drf", "sch"):
        old_draft = None
    if old_draft is not None and old_draft.direction == "sch" and old_draft.send_state == "sending":
        flash(request, "Ten mail jest właśnie wysyłany. Sprawdź folder Wysłane.")
        return redirect("/poczta?f=wyslane")
    # Zalaczniki zapisane przy wersji roboczej / zaplanowanej: zostaja te zaznaczone w formularzu.
    keep_ids = {int(x) for x in form.getlist("keep_att") if str(x).isdigit()}
    kept = [a for a in (old_draft.attachments if old_draft is not None else []) if a.stored]
    if old_draft is not None:
        for a in list(old_draft.attachments):
            if a.id not in keep_ids:
                old_draft.attachments.remove(a)
        kept = [a for a in kept if a.id in keep_ids]
    meta = json.dumps({k: v for k, v in {"brand_id": draft["brand_id"], "offer_id": draft["offer_id"],
                                         "order_id": draft["order_id"], "reminder": draft["reminder"],
                                         "wz_id": draft["wz_id"],
                                         "reply_id": draft["reply_id"], "fwd": "1" if draft["fwd"] else "",
                                         "quote": "" if draft["quote_on"] or not draft["reply_id"] else "0"}.items() if v})
    fwd = _fwd_attachments(db, request, form.getlist("fwd_att"))
    if form.get("action") == "draft":
        if acc is None:
            return _compose(request, db, list(accounts.values()), draft, error="Wybierz skrzynkę.", kept=kept, fwd=fwd)
        d = old_draft or MailMessage(direction="drf", folder="", seen=True)
        d.direction, d.send_at, d.send_state, d.send_error = "drf", None, "", ""
        d.account_id, d.to_addrs, d.cc_addrs = acc.id, draft["to"][:2000], draft["cc"][:2000]
        d.subject, d.body_text, d.in_reply_to = draft["subject"][:500], body_text, draft["in_reply_to"][:300]
        d.body_html = body_html
        d.from_addr, d.from_name = acc.email, acc.display_name[:200]
        d.invoice_id = draft["invoice_id"] or None
        d.send_meta = meta
        d.date = clock.now_local()
        for a in fwd:  # "Wyslij zalaczniki": pliki zostaja w wersji roboczej
            d.attachments.append(MailAttachment(filename=a.filename, content_type=a.content_type, size=a.size, data=a.data))
        db.add(d)
        db.commit()
        flash(request, "Zapisano wersję roboczą (bez nowych załączników z dysku).")
        return redirect("/poczta?f=robocze")
    inv = get_invoice(db, request, draft["invoice_id"]) if draft["invoice_id"] else None
    offer = _get_offer(db, request, draft["offer_id"]) if draft["offer_id"] else None
    files = []
    if offer is not None and form.get("attach_offer") == "1":
        files.append(((offer.number or f"oferta-{offer.id}").replace("/", "-") + ".pdf", "application/pdf",
                      offers.render_pdf(offer)))
    if order is not None and form.get("attach_order") == "1":
        with_prices = form.get("order_prices") == "1"
        files.append((orders.pdf_name(order, with_prices), "application/pdf", orders.render_pdf(order, with_prices)))
    if dlv is not None and form.get("attach_wz") == "1":
        # Jak przyciski "PDF" / "PDF bez cen" na WZ; WZ bez cen w pozycjach ma tylko jedna wersje.
        with_prices = form.get("wz_prices") != "0" and any(it.unit_price is not None for it in dlv.items)
        files.append(((dlv.number or f"wz-{dlv.id}").replace("/", "-") + ("" if with_prices else "-bez-cen") + ".pdf",
                      "application/pdf", wz.render_pdf(dlv, prices=with_prices)))
    if inv is not None and form.get("attach_invoice") == "1":
        name = (inv.number or f"szkic-{inv.id}").replace("/", "-") + ".pdf"
        online_pay.ensure_pdf_link(db, inv)
        files.append((name, "application/pdf", pdf.render_invoice(inv)))
    for f in form.getlist("files"):
        if getattr(f, "filename", None):
            data = await f.read()
            if data:
                files.append((f.filename, f.content_type or "application/octet-stream", data))
    files += [(a.filename, a.content_type, a.data) for a in fwd]
    ctx = dict(inv=inv, offer=offer, order=order, kept=kept, fwd=fwd, dlv=dlv)
    if sum(len(d) for _, _, d in files) + sum(len(a.data) for a in kept) > 20 * 1024 * 1024:
        return _compose(request, db, list(accounts.values()), draft,
                        error="Załączniki są za duże (razem ponad 20 MB).", **ctx)
    if form.get("action") == "schedule":
        try:
            if acc is None:
                raise MailError("Wybierz skrzynkę, z której wysłać.")
            when = mail_schedule.parse(draft["send_date"], draft["send_time"])
            if not mail._valid_list(draft["to"]):
                raise MailError("Podaj adres odbiorcy.")
            mail._valid_list(draft["cc"])
        except (MailError, ValueError) as e:
            db.rollback()
            return _compose(request, db, list(accounts.values()), draft, error=str(e), sched_open=True, **ctx)
        twin = None if old_draft is not None else mail_schedule.find_twin(
            db, acc.id, draft["to"][:2000], draft["subject"][:500], body_text, when, inv.id if inv else None)
        if twin is not None:
            # Ten sam mail (np. drugi klik w "Zaplanuj" albo ponowne wyslanie formularza) jest juz zaplanowany.
            db.rollback()
            flash(request, f"Ten mail był już zaplanowany na {mail_schedule.label(when, True)} (czas polski). "
                           "Nie dodano drugiej kopii.")
            return redirect(f"/poczta/{twin.id}")
        m = old_draft or MailMessage(folder="", seen=True)
        m.direction, m.send_at, m.send_state, m.send_error = "sch", when, "", ""
        m.account_id, m.to_addrs, m.cc_addrs = acc.id, draft["to"][:2000], draft["cc"][:2000]
        m.subject, m.body_text, m.in_reply_to = draft["subject"][:500], body_text, draft["in_reply_to"][:300]
        m.body_html = body_html
        m.from_addr, m.from_name = acc.email, acc.display_name[:200]
        m.invoice_id = inv.id if inv else None
        m.send_meta = meta
        m.date = clock.now_local()
        for name, ctype, data in files:
            m.attachments.append(MailAttachment(filename=name[:300], content_type=(ctype or "")[:100],
                                                size=len(data), data=data))
        db.add(m)
        db.flush()
        audit(db, web_actor(request), "mail.schedule",
              f"E-mail z {acc.email} do {draft['to']} zaplanowany na {mail_schedule.label(when, True)}: "
              f"{draft['subject'][:120]}", company_id=company.id, entity="mail", entity_id=m.id)
        db.commit()
        flash(request, f"Zaplanowano wysyłkę do {draft['to']} na {mail_schedule.label(when, True)} (czas polski), "
                       f"ze skrzynki {acc.email}. Mail czeka w Poczta → Zaplanowane.")
        back = form.get("back") or ""
        if back.startswith("/kontrahenci/"):
            return redirect(back)
        return redirect(f"/faktury/{inv.id}" if inv else f"/oferty/{offer.id}" if offer
                        else f"/zamowienia/{order.id}" if order else f"/wz/{dlv.id}" if dlv else "/poczta?f=zaplanowane")
    try:
        if acc is None:
            raise MailError("Wybierz skrzynkę, z której wysłać.")
        files += [(a.filename, a.content_type, a.data) for a in kept]
        quote = ((mail.forward_quote(reply_orig) if draft["fwd"] else mail.reply_quote(reply_orig))
                 if reply_orig is not None and draft["quote_on"] else None)
        msg = mail.send(db, acc, draft["to"], draft["subject"], body_text, cc=draft["cc"], attachments=files,
                        in_reply_to=draft["in_reply_to"], invoice_id=inv.id if inv else None,
                        brand=brands_mod.own(db, company.id, draft["brand_id"]), quote=quote, body_html=body_html)
        if inv is not None and draft["reminder"] == "1":
            payments.record_reminder(inv)
        if offer is not None:
            offers.mark_sent(offer)
        if old_draft is not None:
            db.delete(old_draft)
        if dlv is not None:
            audit(db, web_actor(request), "wz.mail", f"{dlv.kind_short} {dlv.display_number} wysłana do {draft['to']}",
                  company_id=company.id, entity="wz", entity_id=dlv.id)
        if order is not None:
            audit(db, web_actor(request), "order.mail", f"Zamówienie {order.display_number} wysłane do {draft['to']}",
                  company_id=company.id, entity="order", entity_id=order.id)
        audit(db, web_actor(request), "mail.send", f"E-mail z {acc.email} do {draft['to']}: {draft['subject'][:120]}",
              company_id=company.id, entity="invoice" if inv else "mail", entity_id=inv.id if inv else (msg.id if msg else None))
        db.commit()
    except MailError as e:
        db.rollback()
        return _compose(request, db, list(accounts.values()), draft, error=str(e), **ctx)
    flash(request, f"Przekazano do {draft['to']}." if draft["fwd"] else
          f"Wysłano {'przypomnienie ' if inv is not None and draft['reminder'] == '1' else ''}do {draft['to']}.")
    back = form.get("back") or ""
    if back.startswith("/kontrahenci/"):
        return redirect(back)
    return redirect(f"/faktury/{inv.id}" if inv else f"/oferty/{offer.id}" if offer
                    else f"/wz/{dlv.id}" if dlv else "/poczta?kierunek=out")


def _scheduled(db: Session, request: Request, mid: int) -> MailMessage | None:
    """Zaplanowany mail tej firmy albo None (juz wyslany lub anulowany; komunikat ustawiony)."""
    m = _get_message(db, request, mid)
    if m.direction != "sch":
        flash(request, "Tego maila nie ma już w Zaplanowanych (mógł zostać wysłany albo anulowany).")
        return None
    return m


@app.post("/poczta/{mid}/wyslij-teraz")
def mail_send_now(mid: int, request: Request, db: Session = Depends(get_db)):
    m = _scheduled(db, request, mid)
    if m is None:
        return redirect("/poczta?f=zaplanowane")
    to = m.to_addrs
    m.send_state, m.send_error = "sending", ""
    db.commit()
    try:
        mail_schedule.deliver(db, m, web_actor(request))
        db.commit()
    except MailError as e:
        db.rollback()
        m = db.get(MailMessage, mid)
        m.send_state, m.send_error = "error", str(e)[:500]
        db.commit()
        flash(request, f"Nie wysłano: {e}")
        return redirect(f"/poczta/{mid}")
    flash(request, f"Wysłano do {to}.")
    return redirect("/poczta?f=wyslane")


@app.post("/poczta/{mid}/termin")
async def mail_reschedule(mid: int, request: Request, db: Session = Depends(get_db)):
    m = _scheduled(db, request, mid)
    if m is None:
        return redirect("/poczta?f=zaplanowane")
    form = await request.form()
    if m.send_state == "sending":
        flash(request, "Ten mail jest właśnie wysyłany. Sprawdź folder Wysłane.")
        return redirect(f"/poczta/{mid}")
    try:
        when = mail_schedule.parse(form.get("send_date") or "", form.get("send_time") or "")
    except ValueError as e:
        flash(request, str(e))
        return redirect(f"/poczta/{mid}?termin=1")
    m.send_at, m.send_state, m.send_error = when, "", ""
    audit(db, web_actor(request), "mail.schedule", f"Nowy termin wysyłki do {m.to_addrs}: {mail_schedule.label(when, True)}",
          company_id=m.account.company_id, entity="mail", entity_id=m.id)
    db.commit()
    flash(request, f"Nowy termin: {mail_schedule.label(when, True)} (czas polski).")
    return redirect("/poczta?f=zaplanowane")


@app.post("/poczta/{mid}/anuluj-wysylke")
def mail_unschedule(mid: int, request: Request, db: Session = Depends(get_db)):
    m = _scheduled(db, request, mid)
    if m is None:
        return redirect("/poczta?f=zaplanowane")
    if m.send_state == "sending":
        flash(request, "Ten mail jest właśnie wysyłany. Sprawdź folder Wysłane.")
        return redirect(f"/poczta/{mid}")
    m.direction, m.send_at, m.send_state, m.send_error = "drf", None, "", ""
    audit(db, web_actor(request), "mail.unschedule", f"Anulowano zaplanowaną wysyłkę do {m.to_addrs}: {m.subject[:120]}",
          company_id=m.account.company_id, entity="mail", entity_id=m.id)
    db.commit()
    flash(request, "Anulowano wysyłkę. Mail jest w Roboczych.")
    return redirect("/poczta?f=robocze")


@app.get("/poczta/obraz")
def mail_image_proxy(request: Request, u: str = "", s: str = ""):
    """Obraz z internetu do maila HTML, pobierany przez serwer Sygnavo: nadawca nie widzi adresu IP ani przegladarki.
    Tylko adresy podpisane przez Sygnavo (z tresci maila), wiec nie da sie uzyc tego jako otwartego proxy."""
    if not u or not hmac.compare_digest(s, mail_html_view.sign(u)):
        raise HTTPException(404)
    try:
        data, ctype = mail_html_view.fetch_image(u)
    except Exception:  # noqa: BLE001 - kazdy blad obrazka = brak obrazka, mail i tak sie wyswietla
        return Response(status_code=404, headers={"Cache-Control": "private, max-age=600"})
    return Response(data, media_type=ctype, headers={
        "Cache-Control": "private, max-age=604800", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox", "Referrer-Policy": "no-referrer"})


def _images_trusted(db: Session, m: MailMessage) -> bool:
    a = (m.from_addr or "").strip().lower()
    return bool(a) and db.scalar(select(MailImageTrust.id).where(
        MailImageTrust.company_id == m.account.company_id, MailImageTrust.pattern == a).limit(1)) is not None


@app.get("/poczta/{mid}", response_class=HTMLResponse)
def mail_view(mid: int, request: Request, db: Session = Depends(get_db)):
    m = _get_message(db, request, mid)
    if m.direction == "drf":
        return redirect(f"/poczta/nowa?robocza={m.id}")
    if m.direction == "sch":
        return render(request, db, "mail_scheduled.html", m=m, when=mail_schedule.label(m.send_at, True),
                      presets=mail_schedule.presets(), open_sheet=request.query_params.get("termin") == "1")
    if not m.seen:
        mail.mark_seen(m)
        db.commit()
    # Powrot do listy, z ktorej przyszlismy (folder, skrzynka, wyszukiwanie); inaczej do folderu wiadomosci.
    ref = urlsplit(request.headers.get("referer") or "")
    if ref.path == "/poczta" and (not ref.netloc or ref.netloc == request.url.netloc):
        back = "/poczta" + (f"?{ref.query}" if ref.query else "")
    else:
        back = "/poczta?f=" + ("spam" if m.box == "spam" else "archiwum" if m.box == "archiwum"
                               else "kosz" if m.box == "kosz"
                               else "wyslane" if m.direction == "out" else "odebrane")
    has_html = bool((m.body_html or "").strip())
    trusted = _images_trusted(db, m)
    show = trusted or request.query_params.get("obrazy") == "1"
    remote = mail_html_view.count_remote(m.body_html) if has_html else 0
    as_text = not has_html or request.query_params.get("tekst") == "1"
    convo = mail_thread.conversation(db, m)
    talk = []
    if len(convo) > 1:
        for r in convo:
            main_txt, quoted = mail_thread.split_quote(mail_thread.body_of(r))
            talk.append({"m": r, "text": main_txt, "quote": quoted, "current": r.id == m.id})
    return render(request, db, "mail_view.html", m=m, back=back, has_html=has_html, as_text=as_text,
                  show_images=show, trusted=trusted, remote_images=remote, talk=talk)


@app.post("/poczta/{mid}/przeczytany")
def mail_mark_read(mid: int, request: Request, db: Session = Depends(get_db)):
    """Rozwiniecie maila na liscie (np. na karcie kontrahenta) oznacza go jako przeczytany."""
    m = _get_message(db, request, mid)
    if not m.seen:
        mail.mark_seen(m)
        db.commit()
    return Response(status_code=204)


@app.get("/poczta/{mid}/html")
def mail_html(mid: int, request: Request, db: Session = Depends(get_db)):
    """Oczyszczona tresc HTML maila do ramki (sandbox bez skryptow). Obrazy z internetu tylko przez serwer
    posredniczacy i tylko po "Pokaz obrazy" albo od zaufanego nadawcy; piksele sledzace zawsze usuniete."""
    m = _get_message(db, request, mid)
    if mail.needs_inline(m):
        try:
            mail.ensure_inline(db, m)  # stary mail: kody QR i obrazki z tresci doczytujemy raz z serwera poczty
        except (mail.MailError, OSError, ValueError, imaplib.IMAP4.error):
            db.rollback()
    cids = {a.content_id.lower(): a.id for a in m.attachments if a.content_id and a.stored}

    def cid_url(cid: str):
        aid = cids.get(cid.lower())
        return f"/poczta/{m.id}/cid/{aid}" if aid else None

    show = request.query_params.get("obrazy") == "1" or _images_trusted(db, m)
    body, _ = mail_html_view.render(m.body_html or "", cid_url, show)
    return HTMLResponse(body, headers={
        "Content-Security-Policy": mail_html_view.CSP, "X-Frame-Options": "SAMEORIGIN",
        "Referrer-Policy": "no-referrer", "Cache-Control": "private, no-store"})


@app.get("/poczta/{mid}/cid/{aid}")
def mail_inline_image(mid: int, aid: int, request: Request, db: Session = Depends(get_db)):
    """Obrazek osadzony w tresci maila (cid:), np. kod QR. Tylko obrazki, z naglowkami blokujacymi skrypty."""
    m = _get_message(db, request, mid)
    a = next((x for x in m.attachments if x.id == aid), None)
    if a is None or not a.stored:
        raise HTTPException(404)
    ctype = (a.content_type or "").lower()
    if ctype not in mail_html_view.IMAGE_TYPES:
        raise HTTPException(404)
    return Response(a.data, media_type=ctype, headers={
        "Cache-Control": "private, max-age=604800", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox"})


@app.post("/poczta/{mid}/obrazy")
async def mail_images_trust(mid: int, request: Request, db: Session = Depends(get_db)):
    """Zawsze pokazuj obrazy od tego nadawcy (albo cofnij) – osobno dla kazdej firmy."""
    m = _get_message(db, request, mid)
    form = await request.form()
    addr = (m.from_addr or "").strip().lower()
    if "@" not in addr:
        raise HTTPException(400)
    company_id = m.account.company_id
    row = db.scalar(select(MailImageTrust).where(MailImageTrust.company_id == company_id,
                                                 MailImageTrust.pattern == addr))
    if form.get("usun") == "1":
        if row is not None:
            db.delete(row)
        audit(db, web_actor(request), "mail.images", f"Obrazy od {addr}: nie pokazuj automatycznie",
              company_id=company_id)
        flash(request, f"Obrazy od {addr} będą znów ukryte do kliknięcia „Pokaż obrazy”.")
    else:
        if row is None:
            db.add(MailImageTrust(company_id=company_id, pattern=addr[:200]))
        audit(db, web_actor(request), "mail.images", f"Obrazy od {addr}: zawsze pokazuj", company_id=company_id)
        flash(request, f"Obrazy od {addr} będą zawsze pokazywane. Zmienisz w Poczta → Skrzynki.")
    db.commit()
    return redirect(f"/poczta/{mid}")


@app.post("/ustawienia/poczta/obrazy/{tid}/usun")
def mail_images_untrust(tid: int, request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    t = db.get(MailImageTrust, tid)
    if t is None or t.company_id != company.id:
        raise HTTPException(404)
    audit(db, web_actor(request), "mail.images", f"Obrazy od {t.pattern}: nie pokazuj automatycznie",
          company_id=company.id)
    db.delete(t)
    db.commit()
    flash(request, f"Obrazy od {t.pattern} będą znów ukryte do kliknięcia „Pokaż obrazy”.")
    return redirect("/ustawienia/poczta#obrazy")


@app.get("/poczta/zalacznik/{aid}")
def mail_attachment(aid: int, request: Request, db: Session = Depends(get_db)):
    a = db.get(MailAttachment, aid)
    if a is None:
        raise HTTPException(404)
    _get_message(db, request, a.message_id)
    body = None
    if not a.stored and a.size <= mail.MAX_ATTACHMENT:
        try:
            # stary mail albo organizacja ponad limitem miejsca: zalacznik pobieramy z serwera poczty przy otwarciu
            body = mail.fetch_attachment(db, a)
        except (mail.MailError, OSError, ValueError, imaplib.IMAP4.error):
            pass
    if body is None and not a.stored:
        raise HTTPException(404)
    safe = re.sub(r'[^\w.\- ]', "_", a.filename) or "zalacznik"
    return Response(body if body is not None else a.data, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{safe}"',
                             "Content-Security-Policy": "sandbox"})


@app.post("/poczta/{mid}/spam")
def mail_spam(mid: int, request: Request, db: Session = Depends(get_db)):
    m = _get_message(db, request, mid)
    company_id, sender = m.account.company_id, m.from_addr
    note = mail.report_spam(db, m)
    audit(db, web_actor(request), "mail.spam", f"Spam od {sender}", company_id=company_id)
    db.commit()
    flash(request, "Oznaczono jako spam. " + note)
    return redirect("/poczta")


@app.post("/poczta/{mid}/blokuj")
async def mail_block(mid: int, request: Request, db: Session = Depends(get_db)):
    m = _get_message(db, request, mid)
    form = await request.form()
    addr = (m.from_addr or "").lower()
    pattern = mail.block_pattern("@" + addr.split("@", 1)[1] if form.get("domena") == "1" and "@" in addr else addr)
    if not pattern:
        flash(request, "Ta wiadomość nie ma poprawnego adresu nadawcy.")
        return redirect(f"/poczta/{mid}")
    company_id = m.account.company_id
    if not mail.is_blocked(db, company_id, addr):
        db.add(MailBlock(company_id=company_id, pattern=pattern))
    accs = select(MailAccount.id).where(MailAccount.company_id == company_id)
    olds = db.scalars(select(MailMessage).where(MailMessage.account_id.in_(accs), MailMessage.direction == "in")).all()
    n = 0
    for old in olds:
        a = (old.from_addr or "").lower()
        if a == pattern or (pattern.startswith("@") and a.endswith(pattern)):
            db.delete(old)
            n += 1
    audit(db, web_actor(request), "mail.block", f"Zablokowano nadawcę {pattern}", company_id=company_id)
    db.commit()
    flash(request, f"Zablokowano {pattern}. Usunięto z Sygnavo {n} wiadomości od tego nadawcy (na serwerze poczty zostają). "
                   "Odblokujesz w Poczta → Skrzynki.")
    return redirect("/poczta")


@app.post("/ustawienia/poczta/blokady/{bid}/usun")
def mail_unblock(bid: int, request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    b = db.get(MailBlock, bid)
    if b is None or b.company_id != company.id:
        raise HTTPException(404)
    audit(db, web_actor(request), "mail.block", f"Odblokowano {b.pattern}", company_id=company.id)
    db.delete(b)
    db.commit()
    flash(request, f"Odblokowano {b.pattern}. Nowe maile od tego nadawcy znów będą się pobierać.")
    return redirect("/ustawienia/poczta#blokady")


@app.post("/poczta/{mid}/przypisz")
async def mail_assign(mid: int, request: Request, db: Session = Depends(get_db)):
    m = _get_message(db, request, mid)
    form = await request.form()
    number = (form.get("invoice") or "").strip()
    if number:
        inv = bank.find_invoice_by_number(db, m.account.company_id, number)
        if inv is None:
            flash(request, f"Nie znalazłem faktury {number}.")
            return redirect(f"/poczta/{mid}")
        m.invoice_id = inv.id
    else:
        m.invoice_id = None
    db.commit()
    return redirect(f"/poczta/{mid}")


# --- ustawienia poczty

MAIL_FIELDS = ("email", "display_name", "imap_host", "smtp_host", "username")  # podpis skrzynki usuniety (2.12.2026): tylko w szablonie


@app.get("/ustawienia/poczta", response_class=HTMLResponse)
def mail_settings(request: Request, edytuj: int = 0, db: Session = Depends(get_db)):
    company = current_company(request, db)
    accounts = _mail_ordered(db, request, company.id, _company_accounts(db, company.id))
    acc = next((a for a in accounts if a.id == edytuj), None) or MailAccount(
        email="", display_name=company.name, imap_host="", imap_port=993, smtp_host="", smtp_port=465,
        smtp_security="ssl", username="", signature="", active=True)
    blocks = db.scalars(select(MailBlock).where(MailBlock.company_id == company.id).order_by(MailBlock.pattern)).all()
    trusts = db.scalars(select(MailImageTrust).where(MailImageTrust.company_id == company.id)
                        .order_by(MailImageTrust.pattern)).all()
    return render(request, db, "mail_settings.html", accounts=accounts, acc=acc, blocks=blocks, trusts=trusts,
                  mail_default=_mail_default_id(db, request, company.id, accounts))


@app.post("/ustawienia/poczta")
async def mail_settings_save(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    form = await request.form()
    aid = int(form.get("id") or 0)
    acc = db.get(MailAccount, aid) if aid else MailAccount(company_id=company.id, sync_state="{}", last_error="",
                                                            password_enc="")
    if acc is None or acc.company_id != company.id:
        raise HTTPException(404)
    if not aid:
        # Ten sam adres juz jest (np. archiwum historii z Firmao): podpinamy serwer do niej, bez drugiej skrzynki.
        same = db.scalar(select(MailAccount).where(MailAccount.company_id == company.id,
                                                   MailAccount.email == (form.get("email") or "").strip().lower()))
        if same is not None:
            acc = same
    for f in MAIL_FIELDS:
        setattr(acc, f, (form.get(f) or "").strip())
    acc.email = acc.email.lower()
    try:
        acc.imap_port = int(form.get("imap_port") or 993)
        acc.smtp_port = int(form.get("smtp_port") or 465)
    except ValueError:
        acc.imap_port, acc.smtp_port = 993, 465
    acc.smtp_security = "starttls" if form.get("smtp_security") == "starttls" else "ssl"
    acc.active = form.get("active") == "1"
    if "brand_id" in form:
        b = brands_mod.own(db, company.id, form.get("brand_id"))
        acc.brand_id = b.id if b else None
    # Haslo wklejone z panelu hostingu czesto ma spacje albo nowa linie na koncu: serwer je odrzuca.
    pw = (form.get("password") or "").strip()
    if pw:
        acc.password_enc = secretbox.seal(pw)
    if "@" not in acc.email or not acc.imap_host or not acc.smtp_host:
        return render(request, db, "mail_settings.html", accounts=_company_accounts(db, company.id), acc=acc,
                      error="Podaj adres e-mail, serwer IMAP i serwer SMTP.")
    db.add(acc)
    audit(db, web_actor(request), "mail.account", f"Skrzynka {acc.email} zapisana", company_id=company.id)
    db.commit()
    flash(request, f"Zapisano skrzynkę {acc.email}. Sprawdź połączenie przyciskiem „Test”.")
    return redirect("/ustawienia/poczta")


@app.post("/ustawienia/poczta/{aid}/test")
def mail_settings_test(aid: int, request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    acc = db.get(MailAccount, aid)
    if acc is None or acc.company_id != company.id:
        raise HTTPException(404)
    msgs = []
    try:
        m = mail.connect_imap(acc)
        folder = mail.sent_folder(m)
        m.logout()
        msgs.append(f"IMAP OK (wysłane: {folder or 'nie znaleziono folderu'})")
    except (MailError, Exception) as e:  # noqa: BLE001
        msgs.append(f"IMAP: {e}")
    try:
        s = mail.connect_smtp(acc)
        s.quit()
        msgs.append("SMTP OK")
    except (MailError, Exception) as e:  # noqa: BLE001
        msgs.append(f"SMTP: {e}")
    flash(request, f"{acc.email}: " + "; ".join(msgs))
    return redirect("/ustawienia/poczta")


@app.post("/ustawienia/poczta/{aid}/usun")
def mail_settings_delete(aid: int, request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    acc = db.get(MailAccount, aid)
    if acc is None or acc.company_id != company.id:
        raise HTTPException(404)
    msg_ids = select(MailMessage.id).where(MailMessage.account_id == aid)
    db.execute(MailAttachment.__table__.delete().where(MailAttachment.message_id.in_(msg_ids)))
    db.execute(MailMessage.__table__.delete().where(MailMessage.account_id == aid))
    db.delete(acc)
    audit(db, web_actor(request), "mail.account", f"Usunięto skrzynkę {acc.email} z Sygnavo (poczta na serwerze zostaje)",
          company_id=company.id)
    db.commit()
    flash(request, "Usunięto skrzynkę z Sygnavo. Wiadomości na serwerze poczty nie zostały ruszone.")
    return redirect("/ustawienia/poczta")


# ---------------------------------------------------------------- WZ

def _get_wz(db: Session, request: Request, wid: int) -> Delivery:
    d = db.get(Delivery, wid)
    if d is None or d.company_id != current_company(request, db).id:
        raise HTTPException(404)
    return d


def _wz_form(request: Request, db: Session, d: Delivery, error: str | None = None):
    products = prod.search(db, current_company(request, db).id, "", active_only=True)
    contractors = _contractors(db, current_company(request, db).id)
    return render(request, db, "wz_form.html", d=d, products=products, products_json=script_json(prod.picker_json(products)),
                  contractors=contractors, error=error)


WZ_SORT = {
    "numer": scol("Numer", Delivery.issue_date, Delivery.seq, desc=True),
    "opis": scol("Opis", stext(Delivery.title)),
    "data": scol("Data", Delivery.issue_date, Delivery.seq, desc=True),
    "odbiorca": scol("Odbiorca", stext(Delivery.recipient_name)),
    "netto": scol("Netto", Delivery.total_net, desc=True),
    "vat": scol("VAT", Delivery.total_vat, desc=True),
    "brutto": scol("Brutto", Delivery.total_gross, desc=True),
}


@app.get("/wz", response_class=HTMLResponse)
def wz_list(request: Request, q: str = "", rodzaj: str = "", db: Session = Depends(get_db)):
    company = current_company(request, db)
    stmt = select(Delivery).where(Delivery.company_id == company.id).options(selectinload(Delivery.invoice))
    if rodzaj in DELIVERY_KINDS:
        stmt = stmt.where(Delivery.kind == rodzaj)
    elif rodzaj == "bez-faktury":
        stmt = stmt.where(Delivery.kind == "wz", Delivery.status == "issued", Delivery.invoice_id.is_(None))
    if q:
        stmt = stmt.where(search.match(q, Delivery.number, Delivery.recipient_name, Delivery.title))
    sorter = sorting.resolve(request, db, "wz", WZ_SORT, "-data", Delivery.id)
    rows = db.scalars(sorter.apply(stmt).limit(200)).all()
    return render(request, db, "wz_list.html", rows=rows, q=q, rodzaj=rodzaj, sorter=sorter)


@app.post("/wz/faktura")
async def wz_many_to_invoice(request: Request, db: Session = Depends(get_db)):
    """Jeden szkic faktury z kilku zaznaczonych WZ (ten sam odbiorca, ta sama firma)."""
    company = current_company(request, db)
    form = await request.form()
    ids = {int(x) for x in form.getlist("ids") if str(x).isdigit()}
    docs = db.scalars(select(Delivery).where(Delivery.company_id == company.id, Delivery.id.in_(ids))).all() \
        if ids else []
    back = form.get("back") or "/wz"
    if not (back.startswith("/wz") or back.startswith("/kontrahenci/")) or back.startswith("//"):
        back = "/wz"
    try:
        if len(docs) != len(ids):
            raise ValueError("Nie znaleziono części zaznaczonych WZ.")
        inv = wz.to_invoice_many(db, web_actor(request), list(docs), wz.summary_name_from_form(form))
    except ValueError as e:
        db.rollback()
        flash(request, str(e))
        return redirect(back)
    audit(db, web_actor(request), "wz.invoice", f"Szkic faktury z {len(docs)} WZ: "
          + ", ".join(d.number for d in docs)[:400], company_id=company.id, entity="invoice", entity_id=inv.id)
    db.commit()
    flash(request, f"Utworzono szkic faktury z {len(docs)} WZ. Sprawdź i wystaw.")
    return redirect(f"/faktury/{inv.id}/edytuj")


@app.get("/wz/nowa", response_class=HTMLResponse)
def wz_new(request: Request, faktura: int = 0, rodzaj: str = "wz", kontrahent: int = 0, db: Session = Depends(get_db)):
    company = current_company(request, db)
    if faktura:
        d = wz.from_invoice(get_invoice(db, request, faktura))
    else:
        d = Delivery(company_id=company.id, kind=rodzaj if rodzaj in DELIVERY_KINDS else "wz", status="draft",
                     issue_date=clock.today_local(), recipient_name="", recipient_address="", notes="", signed_by="",
                     prices_gross=False)
        c = _own(db, request, Contractor, kontrahent) if kontrahent else None
        if c is not None:
            d.contractor_id, d.recipient_name, d.recipient_address = c.id, c.name, "\n".join(c.address_lines)
            d.recipient_country = countries.norm(c.country)
    return _wz_form(request, db, d)


async def _wz_save(request: Request, db: Session, d: Delivery):
    form = await request.form()
    issued = d.id is not None and d.status == "issued"
    before = wz.snapshot(d) if issued else None
    d.recipient_name = (form.get("recipient_name") or "").strip()[:300]
    d.recipient_address = addr.from_form(form, "recipient_address")
    if "recipient_country" in form:
        d.recipient_country = countries.norm(form.get("recipient_country"))
    d.notes = (form.get("notes") or "").strip()
    if "title" in form:
        d.title = (form.get("title") or "").strip()[:300]
    if d.id is None and form.get("kind") in DELIVERY_KINDS:
        d.kind = form.get("kind")
    d.prices_gross = form.get("prices_gross") == "1"
    if "brand_id" in form:  # marka (logo) na WZ; tylko marki tej firmy
        b = brands_mod.own(db, d.company_id, form.get("brand_id"))
        d.brand_id = b.id if b else None
    cid = form.get("contractor_id") or ""
    d.contractor_id = int(cid) if cid.isdigit() and _own(db, request, Contractor, int(cid)) else None
    iid = form.get("invoice_id") or ""
    if iid.isdigit() and not issued:
        inv = db.get(Invoice, int(iid))
        d.invoice_id = inv.id if inv and inv.company_id == d.company_id else None
    try:
        d.issue_date = dt.date.fromisoformat(form.get("issue_date") or "")
    except ValueError:
        d.issue_date = before["date"] if issued else clock.today_local()
    changes: list[str] = []
    try:
        wz.set_items(db, d, form.getlist("item_name"), form.getlist("item_qty"), form.getlist("item_unit"),
                     form.getlist("item_product"), form.getlist("item_price"), form.getlist("item_rate"))
        db.add(d)
        db.flush()
        if issued:
            changes = wz.apply_issued_edit(db, d, before)
            audit(db, web_actor(request), "wz.edit",
                  f"Zmieniono wystawioną {d.number} ({d.recipient_name}, {len(d.items)} poz., brutto "
                  f"{calc.format_money(d.total_gross)} zł)" + ("; " + "; ".join(changes) if changes else ""),
                  company_id=d.company_id, entity="wz", entity_id=d.id)
        elif form.get("action") == "issue":
            wz.issue(db, d)
            audit(db, web_actor(request), "wz.issue", f"Wystawiono {d.number} dla {d.recipient_name}",
                  company_id=d.company_id, entity="wz", entity_id=d.id)
        db.commit()
    except ValueError as e:
        db.rollback()
        return _wz_form(request, db, d, error=str(e))
    if issued:
        msg = f"Zapisano zmiany w {d.number}."
        if changes:
            msg += " " + "; ".join(c[0].upper() + c[1:] for c in changes) + "."
        if d.invoice_id:
            msg += " Faktura do tej WZ nie zmieniła się sama."
        flash(request, msg)
    else:
        flash(request, f"Wystawiono {d.number}." if d.status == "issued" else f"Zapisano szkic {d.kind_short}.")
    return redirect(f"/wz/{d.id}")


@app.post("/wz/nowa")
async def wz_create(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    return await _wz_save(request, db, Delivery(company_id=company.id, kind="wz", status="draft", signed_by=""))


@app.get("/wz/{wid}", response_class=HTMLResponse)
def wz_view(wid: int, request: Request, db: Session = Depends(get_db)):
    d = _get_wz(db, request, wid)
    return render(request, db, "wz_view.html", d=d, signature=wz.signature_data_url(d),
                  has_mail=_company_accounts(db, d.company_id) != [],
                  products_json=_products_json(db, d.company_id) if d.status == "draft" else "{}")


def _wz_require_items(db: Session, d: Delivery) -> None:
    if not d.items:
        raise ValueError(f"{d.kind_short} nie ma pozycji.")


@app.post("/wz/{wid}/pozycje")
async def wz_items_save(wid: int, request: Request, db: Session = Depends(get_db)):
    d = _get_wz(db, request, wid)
    if d.status != "draft":
        raise HTTPException(409, "Dokument jest już wystawiony.")
    return await _inline_items_save(request, db, d, wz.set_items, _wz_require_items, f"/wz/{d.id}", "wz.items",
                                    "wz", f"{d.kind_short} (szkic)")


@app.post("/wz/{wid}/opis")
async def wz_title(wid: int, request: Request, db: Session = Depends(get_db)):
    """Opis WZ/PZ edytowany prosto z listy (informacja dla nas, nie drukuje sie). Takze po wystawieniu."""
    d = _get_wz(db, request, wid)
    form = await request.form()
    title = (form.get("title") or "").strip()[:300]
    if title != (d.title or ""):
        d.title = title
        audit(db, web_actor(request), "wz.title", f"{d.display_number}: opis „{title}”",
              company_id=d.company_id, entity="wz", entity_id=d.id)
        db.commit()
    back = form.get("back") or "/wz"
    return redirect(back if _row_back_ok(back, "/wz") else "/wz")


@app.post("/wz/{wid}/zaplacone")
async def wz_paid_mark(wid: int, request: Request, db: Session = Depends(get_db)):
    """Kolumna "Zaplacone" na listach WZ (wlasciciel 2026-12-03): reczne zaznaczenie ptaszka. "set" = stan docelowy
    (tak / nie / auto), wiec podwojne klikniecie ani "Cofnij" nie przelaczaja dwa razy. Tylko informacja: nie tworzy
    faktur ani wplat, nie zmienia magazynu ani statusu zaplaty faktury."""
    d = _get_wz(db, request, wid)
    if d.kind != "wz" or d.status != "issued":
        raise HTTPException(409, "Zapłacone można zaznaczyć tylko przy wystawionej WZ.")
    form = await request.form()
    raw = str(form.get("set") or "")
    want = {"tak": True, "nie": False, "auto": None}.get(raw, not wz.paid_checked(d))
    if want != d.paid_mark:
        before = wz.paid_checked(d)
        d.paid_mark = want
        db.flush()
        label = "automatycznie" if want is None else ("zaznaczone ręcznie" if want else "odznaczone ręcznie")
        audit(db, web_actor(request), "wz.paid_mark",
              f"{d.display_number}: Zapłacone {label} ({'tak' if before else 'nie'} → {'tak' if wz.paid_checked(d) else 'nie'})",
              company_id=d.company_id, entity="wz", entity_id=d.id)
        db.commit()
    if "application/json" in (request.headers.get("accept") or ""):
        return JSONResponse({"checked": wz.paid_checked(d), "mark": "auto" if d.paid_mark is None else
                             ("tak" if d.paid_mark else "nie"), "hint": wz.paid_hint(d), "number": d.display_number})
    back = form.get("back") or "/wz"
    return redirect(back if _row_back_ok(back, "/wz") else "/wz")


@app.get("/wz/{wid}/edytuj", response_class=HTMLResponse)
def wz_edit(wid: int, request: Request, db: Session = Depends(get_db)):
    """Edycja szkicu i wystawionej WZ/PZ (numer zostaje, magazyn dostaje roznice)."""
    return _wz_form(request, db, _get_wz(db, request, wid))


@app.post("/wz/{wid}/edytuj")
async def wz_update(wid: int, request: Request, db: Session = Depends(get_db)):
    return await _wz_save(request, db, _get_wz(db, request, wid))


@app.post("/wz/{wid}/wystaw")
def wz_issue(wid: int, request: Request, db: Session = Depends(get_db)):
    d = _get_wz(db, request, wid)
    try:
        wz.issue(db, d)
        audit(db, web_actor(request), "wz.issue", f"Wystawiono {d.number} dla {d.recipient_name}",
              company_id=d.company_id, entity="wz", entity_id=d.id)
        db.commit()
        flash(request, f"Wystawiono {d.number}.")
    except ValueError as e:
        db.rollback()
        flash(request, str(e))
    return redirect(f"/wz/{d.id}")


@app.post("/wz/{wid}/podpis")
async def wz_sign(wid: int, request: Request, db: Session = Depends(get_db)):
    d = _get_wz(db, request, wid)
    form = await request.form()
    try:
        wz.sign(d, form.get("signature") or "", form.get("signed_by") or "")
        audit(db, web_actor(request), "wz.sign", f"{d.number}: podpis odbiorcy {d.signed_by}",
              company_id=d.company_id, entity="wz", entity_id=d.id)
        db.commit()
        flash(request, "Zapisano podpis odbiorcy.")
    except ValueError as e:
        db.rollback()
        flash(request, str(e))
    return redirect(f"/wz/{d.id}")


@app.post("/wz/{wid}/faktura")
async def wz_to_invoice(wid: int, request: Request, db: Session = Depends(get_db)):
    d = _get_wz(db, request, wid)
    form = await request.form()
    try:
        inv = wz.to_invoice(db, web_actor(request), d, wz.summary_name_from_form(form))
    except ValueError as e:
        db.rollback()
        flash(request, str(e))
        return redirect(f"/wz/{d.id}")
    flash(request, f"Utworzono szkic faktury z {d.number}. Sprawdź i wystaw.")
    return redirect(f"/faktury/{inv.id}/edytuj")


@app.get("/wz/{wid}/pdf")
def wz_pdf(wid: int, request: Request, db: Session = Depends(get_db), pobierz: int = 0, ceny: int = 1):
    """PDF WZ/PZ; ceny=0 drukuje sam towar i ilosci (bez cen, VAT i wartosci)."""
    d = _get_wz(db, request, wid)
    filename = (d.number or f"wz-szkic-{d.id}").replace("/", "-") + ("" if ceny else "-bez-cen") + ".pdf"
    disposition = "attachment" if pobierz else "inline"
    return Response(wz.render_pdf(d, prices=bool(ceny)), media_type="application/pdf",
                    headers={"Content-Disposition": f'{disposition}; filename="{filename}"'})


@app.post("/wz/{wid}/usun")
def wz_delete(wid: int, request: Request, db: Session = Depends(get_db)):
    d = _get_wz(db, request, wid)
    if d.status != "draft":
        flash(request, "Wystawionego dokumentu nie można usunąć.")
        return redirect(f"/wz/{d.id}")
    db.delete(d)
    db.commit()
    flash(request, f"Usunięto szkic {d.kind_short}.")
    return redirect("/wz")


# ---------------------------------------------------------------- osoby kontaktowe

CONTACT_FIELDS = ["first_name", "last_name", "position", "email", "phone", "phone2", "notes"]


def _get_contact(db: Session, pid: int, request: Request) -> Contact:
    p = _own(db, request, Contact, pid)
    if p is None:
        raise HTTPException(404)
    return p


CONTACT_SORT = {
    "osoba": scol("Osoba", stext(Contact.last_name), stext(Contact.first_name)),
    "firma": scol("Firma", stext(Contractor.name)),
    "stanowisko": scol("Stanowisko", stext(Contact.position)),
    "telefon": scol("Telefon", Contact.phone),
    "email": scol("E-mail", stext(Contact.email)),
}


@app.get("/kontakty", response_class=HTMLResponse)
def contact_list(request: Request, q: str = "", db: Session = Depends(get_db)):
    stmt = (select(Contact).outerjoin(Contractor, Contact.contractor_id == Contractor.id)
            .where(Contact.company_id == current_company(request, db).id))
    if q:
        stmt = stmt.where(global_search.contact_cond(q))
    sorter = sorting.resolve(request, db, "kontakty", CONTACT_SORT, "osoba", Contact.id)
    rows = db.scalars(sorter.apply(stmt).limit(500)).all()
    return render(request, db, "contacts.html", rows=rows, q=q, sorter=sorter)


def _contact_form(request: Request, db: Session, p: Contact, error: str | None = None):
    company_id = current_company(request, db).id
    contractors = _contractors(db, company_id)
    mails, mail_count = [], 0
    if p.id and p.email:
        stmt = _contractor_mail_stmt(db, p.contractor, company_id, p)
        if stmt is not None:
            mails = db.scalars(stmt.options(selectinload(MailMessage.attachments).defer(MailAttachment.blob))
                               .order_by(MailMessage.date.desc().nulls_last()).limit(25)).all()
            mail_count = db.scalar(select(func.count()).select_from(stmt.subquery()))
    return render(request, db, "contact_form.html", osoba=p, contractors=contractors, error=error,
                  mails=mails, mail_count=mail_count)


@app.get("/kontakty/nowy", response_class=HTMLResponse)
def contact_new(request: Request, kontrahent: int = 0, db: Session = Depends(get_db)):
    return _contact_form(request, db, Contact(contractor_id=kontrahent or None))


async def _contact_save(request: Request, db: Session, p: Contact):
    form = await request.form()
    for f in CONTACT_FIELDS:
        setattr(p, f, (form.get(f) or "").strip())
    p.first_name, p.last_name, p.position = p.first_name[:100], p.last_name[:100], p.position[:150]
    p.email, p.phone, p.phone2 = p.email[:200], p.phone[:40], p.phone2[:40]
    cid = form.get("contractor_id") or ""
    p.contractor_id = int(cid) if cid.isdigit() and _own(db, request, Contractor, int(cid)) else None
    if not (p.first_name or p.last_name or p.email):
        return _contact_form(request, db, p, error="Podaj imię, nazwisko albo e-mail.")
    if p.company_id is None:
        p.company_id = current_company(request, db).id
    db.add(p)
    db.commit()
    flash(request, f"Zapisano: {p.name}.")
    return redirect(f"/kontrahenci/{p.contractor_id}" if form.get("back") == "kontrahent" and p.contractor_id
                    else "/kontakty")


@app.post("/kontakty/nowy")
async def contact_create(request: Request, db: Session = Depends(get_db)):
    return await _contact_save(request, db, Contact())


@app.get("/kontakty/{pid}", response_class=HTMLResponse)
def contact_edit(pid: int, request: Request, db: Session = Depends(get_db)):
    return _contact_form(request, db, _get_contact(db, pid, request))


@app.post("/kontakty/{pid}")
async def contact_update(pid: int, request: Request, db: Session = Depends(get_db)):
    return await _contact_save(request, db, _get_contact(db, pid, request))


@app.post("/kontakty/{pid}/usun")
def contact_delete(pid: int, request: Request, db: Session = Depends(get_db)):
    p = _get_contact(db, pid, request)
    back = f"/kontrahenci/{p.contractor_id}" if p.contractor_id else "/kontakty"
    db.delete(p)
    db.commit()
    flash(request, f"Usunięto: {p.name}.")
    return redirect(back)


# ---------------------------------------------------------------- Sprzet i serwis

EQUIPMENT_TEXT = {"name": 300, "category": 100, "inventory_no": 100, "serial_no": 150, "barcode": 100,
                  "supplier": 300, "location": 300}
EQUIPMENT_DATES = ("purchase_date", "install_date", "warranty_until", "next_service")


def _get_equipment(db: Session, request: Request, eid: int) -> Equipment:
    e = db.get(Equipment, eid)
    if e is None or e.company_id != current_company(request, db).id:
        raise HTTPException(404)
    return e


EQUIPMENT_VAT = ("23", "8", "5", "0", "zw", "np")


def _equipment_filter(company_id: int, q: str, widok: str, kategoria: str, kontrahent: int, od: str, do: str):
    """Warunki listy sprzetu; ta sama lista, suma wartosci i eksport CSV (zestawienie dla klienta)."""
    today = clock.today_local()
    cond = [Equipment.company_id == company_id]
    if q:
        cond.append(search.match(q, Equipment.name, Equipment.serial_no, Equipment.inventory_no, Equipment.barcode,
                                 Equipment.location, Contractor.name, Contractor.short_name, Equipment.supplier, nip_cols=(Contractor.nip,)))
    if kategoria:
        cond.append(Equipment.category == kategoria)
    if kontrahent:
        cond.append(Equipment.contractor_id == kontrahent)
    for value, op_ in ((od, "ge"), (do, "le")):
        try:
            d = dt.date.fromisoformat(value) if value else None
        except ValueError:
            d = None
        if d:
            cond.append(Equipment.purchase_date >= d if op_ == "ge" else Equipment.purchase_date <= d)
    if widok == "gwarancje":
        cond += [Equipment.active, Equipment.warranty_until.is_not(None),
                 Equipment.warranty_until <= today + dt.timedelta(days=60)]
    elif widok == "przeglady":
        cond += [Equipment.active, Equipment.next_service.is_not(None),
                 Equipment.next_service <= today + dt.timedelta(days=30)]
    elif widok == "wycofane":
        cond.append(Equipment.active.is_(False))
    elif widok != "wszystkie":
        cond.append(Equipment.active)
    order = Equipment.next_service if widok == "przeglady" else (
        Equipment.warranty_until if widok == "gwarancje" else Equipment.name)
    stmt = select(Equipment).outerjoin(Contractor, Equipment.contractor_id == Contractor.id).where(*cond)
    return stmt.order_by(order, Equipment.id)


def _equipment_totals(rows) -> dict:
    net = gross = Decimal("0")
    priced = 0
    for e in rows:
        if e.value_net is not None:
            priced += 1
            net += e.value_net
            gross += e.value_gross or 0
    return {"count": len(rows), "priced": priced, "net": net, "gross": gross}


EQUIPMENT_SORT = {
    "nazwa": scol("Urządzenie", stext(Equipment.name)),
    "klient": scol("Klient", stext(Contractor.name)),
    "seryjny": scol("Nr seryjny", Equipment.serial_no),
    "lokalizacja": scol("Lokalizacja", stext(Equipment.location)),
    "gwarancja": scol("Gwarancja", Equipment.warranty_until),
    "przeglad": scol("Przegląd", Equipment.next_service),
}


@app.get("/sprzet", response_class=HTMLResponse)
def equipment_list(request: Request, q: str = "", widok: str = "", kategoria: str = "", kontrahent: int = 0,
                   od: str = "", do: str = "", db: Session = Depends(get_db)):
    company = current_company(request, db)
    default = "przeglad" if widok == "przeglady" else ("gwarancja" if widok == "gwarancje" else "nazwa")
    sorter = sorting.resolve(request, db, f"sprzet:{default}", EQUIPMENT_SORT, default, Equipment.id)
    every = db.scalars(sorter.apply(_equipment_filter(company.id, q, widok, kategoria, kontrahent, od, do))).all()
    categories = [c for c in db.scalars(select(Equipment.category).where(Equipment.company_id == company.id,
                                                                          Equipment.category != "").distinct()
                                        .order_by(Equipment.category))]
    clients = db.execute(select(Contractor.id, Contractor.name).join(Equipment, Equipment.contractor_id == Contractor.id)
                         .where(Equipment.company_id == company.id).distinct().order_by(Contractor.name)).all()
    from urllib.parse import urlencode
    params = urlencode({k: v for k, v in (("q", q), ("widok", widok), ("kategoria", kategoria),
                                          ("kontrahent", kontrahent or ""), ("od", od), ("do", do)) if v})
    return render(request, db, "equipment_list.html", sorter=sorter, rows=every[:500], q=q, widok=widok, kategoria=kategoria,
                  kontrahent=kontrahent, od=od, do=do, clients=clients, totals=_equipment_totals(every),
                  csv_url="/sprzet/csv" + (f"?{params}" if params else ""), categories=categories,
                  today=clock.today_local())


@app.get("/sprzet/csv")
def equipment_csv(request: Request, q: str = "", widok: str = "", kategoria: str = "", kontrahent: int = 0,
                  od: str = "", do: str = "", db: Session = Depends(get_db)):
    company = current_company(request, db)
    rows = db.scalars(_equipment_filter(company.id, q, widok, kategoria, kontrahent, od, do)).all()
    return Response(reports.equipment_csv(rows), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="sprzet-{clock.today_local().isoformat()}.csv"'})


def _equipment_form(request: Request, db: Session, e: Equipment, error: str | None = None):
    company = current_company(request, db)
    contractors = _contractors(db, current_company(request, db).id)
    contacts = db.scalars(select(Contact).where(Contact.contractor_id == e.contractor_id)
                          .order_by(Contact.last_name)).all() if e.contractor_id else []
    categories = [c for c in db.scalars(select(Equipment.category).where(Equipment.company_id == company.id,
                                                                          Equipment.category != "").distinct())]
    products = prod.search(db, current_company(request, db).id, "", active_only=True)
    deliveries = db.scalars(select(Delivery).where(Delivery.company_id == company.id,
                                                   Delivery.contractor_id == e.contractor_id)
                            .order_by(*_issue_order(Delivery)).limit(30)).all() if e.contractor_id else []
    task_rows = db.scalars(select(Task).where(Task.equipment_id == e.id).order_by(Task.due_at.desc())
                           .limit(30)).all() if e.id else []
    return render(request, db, "equipment_form.html", e=e, task_rows=task_rows, now=clock.now_local(), contractors=contractors, contacts=contacts,
                  categories=categories, products=products, deliveries=deliveries, KINDS=SERVICE_KINDS,
                  today=clock.today_local(), error=error)


@app.get("/sprzet/nowy", response_class=HTMLResponse)
def equipment_new(request: Request, kontrahent: int = 0, db: Session = Depends(get_db)):
    company = current_company(request, db)
    e = Equipment(company_id=company.id, name="", category="", inventory_no="", serial_no="", barcode="", supplier="",
                  location="", notes="", active=True, warranty_remind_days=30, service_interval_months=0,
                  contractor_id=kontrahent or None, source_ref="")
    if kontrahent:
        c = _own(db, request, Contractor, kontrahent)
        e.location = ", ".join(c.address_lines) if c else ""
    return _equipment_form(request, db, e)


def _equipment_value(e: Equipment, form) -> None:
    """Wartosc zakupu: netto albo brutto plus stawka VAT; druga kwota liczona. `price_from` mowi, co wpisano ostatnio."""
    rate = form.get("vat_rate") or "23"
    e.vat_rate = rate if rate in EQUIPMENT_VAT else "23"
    net = calc.parse_decimal(form.get("price") or "", None)
    gross = calc.parse_decimal(form.get("price_gross") or "", None)
    if (net is not None and net < 0) or (gross is not None and gross < 0):
        raise ValueError("ujemna kwota")
    from_gross = gross is not None and (net is None or form.get("price_from") == "gross")
    pct = calc.rate_percent(e.vat_rate)
    if from_gross:
        e.price_gross = calc.money(gross)
        e.price = calc.money(gross * 100 / (100 + pct))
    elif net is not None:
        e.price = calc.money(net)
        e.price_gross = calc.money(net * (100 + pct) / 100)
    else:
        e.price = e.price_gross = None


async def _equipment_save(request: Request, db: Session, e: Equipment):
    form = await request.form()
    for f, n in EQUIPMENT_TEXT.items():
        setattr(e, f, (form.get(f) or "").strip()[:n])
    e.notes = (form.get("notes") or "").strip()
    cid = form.get("contractor_id") or ""
    e.contractor_id = int(cid) if cid.isdigit() and _own(db, request, Contractor, int(cid)) else None
    pid = form.get("contact_id") or ""
    contact = _own(db, request, Contact, int(pid)) if pid.isdigit() else None
    e.contact_id = contact.id if contact and contact.contractor_id == e.contractor_id else None
    label = (form.get("product") or "").strip()
    product = next((p for p in prod.search(db, current_company(request, db).id, label, active_only=False) if p.label == label), None) if label else None
    e.product_id = product.id if product else None
    if product and not e.name:
        e.name = product.name[:300]
    e.active = form.get("active", "1") == "1"
    try:
        for f in EQUIPMENT_DATES:
            setattr(e, f, dt.date.fromisoformat(form[f]) if form.get(f) else None)
        _equipment_value(e, form)
        e.warranty_remind_days = max(0, int(form.get("warranty_remind_days") or 30))
        e.service_interval_months = max(0, min(60, int(form.get("service_interval_months") or 0)))
    except ValueError:
        return _equipment_form(request, db, e, "Sprawdź daty i liczby.")
    if not e.name:
        return _equipment_form(request, db, e, "Podaj nazwę urządzenia albo wybierz produkt.")
    if e.service_interval_months and not e.next_service:
        start = e.install_date or e.purchase_date or clock.today_local()
        e.next_service = recurring.add_months(start, e.service_interval_months, start.day)
    is_new = e.id is None
    db.add(e)
    db.flush()
    audit(db, web_actor(request), "equipment.save", f"{'Nowy' if is_new else 'Zmieniony'} sprzęt „{e.name}”",
          company_id=e.company_id, entity="equipment", entity_id=e.id)
    db.commit()
    flash(request, f"Zapisano: {e.name}.")
    return redirect(f"/sprzet/{e.id}")


@app.post("/sprzet/nowy")
async def equipment_create(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    return await _equipment_save(request, db, Equipment(company_id=company.id, source_ref=""))


@app.get("/sprzet/{eid}", response_class=HTMLResponse)
def equipment_edit(eid: int, request: Request, db: Session = Depends(get_db)):
    return _equipment_form(request, db, _get_equipment(db, request, eid))


@app.post("/sprzet/{eid}")
async def equipment_update(eid: int, request: Request, db: Session = Depends(get_db)):
    return await _equipment_save(request, db, _get_equipment(db, request, eid))


@app.post("/sprzet/{eid}/usun")
def equipment_delete(eid: int, request: Request, db: Session = Depends(get_db)):
    e = _get_equipment(db, request, eid)
    audit(db, web_actor(request), "equipment.delete", f"Usunięto sprzęt „{e.name}”", company_id=e.company_id,
          entity="equipment")
    db.delete(e)
    db.commit()
    flash(request, f"Usunięto: {e.name}.")
    return redirect("/sprzet")


@app.post("/sprzet/{eid}/serwis")
async def equipment_service_add(eid: int, request: Request, db: Session = Depends(get_db)):
    e = _get_equipment(db, request, eid)
    form = await request.form()
    try:
        when = dt.date.fromisoformat(form.get("date") or clock.today_local().isoformat())
    except ValueError:
        when = clock.today_local()
    kind = form.get("kind") if form.get("kind") in SERVICE_KINDS else "inne"
    text = (form.get("description") or "").strip()
    did = form.get("delivery_id") or ""
    d = db.get(Delivery, int(did)) if did.isdigit() else None
    if not text and d is None:
        flash(request, "Opisz, co zostało zrobione.")
        return redirect(f"/sprzet/{eid}#serwis")
    db.add(ServiceEntry(equipment_id=e.id, date=when, kind=kind, description=text,
                        author=request.session.get("user", ""),
                        delivery_id=d.id if d and d.company_id == e.company_id else None))
    if kind == "przeglad" and e.service_interval_months:
        e.next_service = recurring.add_months(when, e.service_interval_months, when.day)
    audit(db, web_actor(request), "equipment.service", f"Serwis „{e.name}”: {SERVICE_KINDS[kind]}",
          company_id=e.company_id, entity="equipment", entity_id=e.id)
    db.commit()
    flash(request, "Dodano wpis serwisowy." + (f" Następny przegląd: {e.next_service:%d.%m.%Y}."
                                              if kind == "przeglad" and e.next_service else ""))
    return redirect(f"/sprzet/{eid}#serwis")


@app.post("/sprzet/{eid}/serwis/{sid}/usun")
def equipment_service_delete(eid: int, sid: int, request: Request, db: Session = Depends(get_db)):
    e = _get_equipment(db, request, eid)
    se = db.get(ServiceEntry, sid)
    if se is None or se.equipment_id != e.id:
        raise HTTPException(404)
    db.delete(se)
    db.commit()
    flash(request, "Usunięto wpis serwisowy.")
    return redirect(f"/sprzet/{eid}#serwis")


# ---------------------------------------------------------------- Zadania i kalendarz

def _get_task(db: Session, request: Request, tid: int) -> Task:
    t = db.get(Task, tid)
    if t is None or t.company_id != current_company(request, db).id:
        raise HTTPException(404)
    return t


def _row_back_ok(back: str, prefix: str) -> bool:
    """Powrot po zmianie statusu/tytulu z listy: sama lista albo karta kontrahenta (ten sam wiersz listy w zakladce)."""
    return not back.startswith("//") and (back.startswith(prefix) or back.startswith("/kontrahenci/"))


def _safe_back(back: str, default: str) -> str:
    return back if back.startswith("/") and not back.startswith("//") else default


@app.get("/zadania", response_class=HTMLResponse)
def task_list(request: Request, widok: str = "dzis", q: str = "", db: Session = Depends(get_db)):
    company = current_company(request, db)
    now = clock.now_local()
    if widok == "dzis" and not q:
        rows = tasks_mod.today_tasks(db, company.id)
    else:
        cond = [Task.company_id == company.id, Task.parent_id.is_(None)]
        if widok == "zrobione":
            cond.append(Task.status.in_(("done", "cancelled")))
        elif widok != "wszystkie":
            cond.append(Task.status.in_(("todo", "doing")))
        if q:
            cond.append(search.match(q, Task.title, Task.description, Task.address, Contractor.name, Contractor.short_name))
        order = (Task.done_at.desc(),) if widok == "zrobione" else (Task.due_at.is_(None), Task.due_at, Task.start_at, Task.id)
        rows = db.scalars(select(Task).outerjoin(Contractor, Task.contractor_id == Contractor.id).where(*cond)
                          .order_by(*order).limit(300)).all()
    counts = dict(dzis=len(tasks_mod.today_tasks(db, company.id)),
                  otwarte=db.scalar(select(func.count()).select_from(Task).where(*tasks_mod.open_cond(company.id),
                                                                                 Task.parent_id.is_(None))))
    return render(request, db, "task_list.html", rows=rows, widok=widok, q=q, now=now, counts=counts,
                  today=clock.today_local())


def _task_form(request: Request, db: Session, t: Task, error: str | None = None):
    company = current_company(request, db)
    contractors = _contractors(db, current_company(request, db).id)
    contacts = db.scalars(select(Contact).where(Contact.contractor_id == t.contractor_id)
                          .order_by(Contact.last_name)).all() if t.contractor_id else []
    equipment = db.scalars(select(Equipment).where(Equipment.company_id == company.id, Equipment.active,
                                                   Equipment.contractor_id == t.contractor_id)
                           .order_by(Equipment.name)).all() if t.contractor_id else []
    if t.equipment_id and all(e.id != t.equipment_id for e in equipment) and t.equipment:
        equipment = [t.equipment, *equipment]
    categories = [c for c in db.scalars(select(Task.category).where(Task.company_id == company.id, Task.category != "")
                                        .distinct())]
    return render(request, db, "task_form.html", t=t, contractors=contractors, contacts=contacts, equipment=equipment,
                  categories=categories, STATUSES=TASK_STATUSES, PRIORITIES=TASK_PRIORITIES, now=clock.now_local(),
                  fmt_minutes=tasks_mod.fmt_minutes, error=error)


@app.get("/zadania/nowe", response_class=HTMLResponse)
def task_new(request: Request, kontrahent: int = 0, sprzet: int = 0, data: str = "", nadrzedne: int = 0,
             db: Session = Depends(get_db)):
    company = current_company(request, db)
    t = Task(company_id=company.id, title="", description="", status="todo", priority="normal", category="",
             address="", all_day=True, assignee=request.session.get("user", ""), minutes_spent=0, source_ref="")
    e = db.get(Equipment, sprzet) if sprzet else None
    if e is not None and e.company_id == company.id:
        t.equipment_id, t.contractor_id, t.address = e.id, e.contractor_id, e.location
        t.title, t.category = f"Serwis: {e.name}"[:300], "serwis"
    elif kontrahent and _own(db, request, Contractor, kontrahent):
        c = _own(db, request, Contractor, kontrahent)
        t.contractor_id, t.address = c.id, ", ".join(c.address_lines)
    parent = db.get(Task, nadrzedne) if nadrzedne else None
    if parent is not None and parent.company_id == company.id:
        t.parent_id, t.contractor_id, t.equipment_id = parent.id, parent.contractor_id, parent.equipment_id
    try:
        t.due_at = dt.datetime.combine(dt.date.fromisoformat(data), dt.time(0, 0)) if data else None
    except ValueError:
        t.due_at = None
    return _task_form(request, db, t)


async def _task_save(request: Request, db: Session, t: Task):
    form = await request.form()
    try:
        tasks_mod.apply_form(db, t, form)
    except ValueError as e:
        return _task_form(request, db, t, str(e))
    is_new = t.id is None
    db.add(t)
    db.flush()
    audit(db, web_actor(request), "task.save", f"{'Nowe' if is_new else 'Zmienione'} zadanie „{t.title}”",
          company_id=t.company_id, entity="task", entity_id=t.id)
    db.commit()
    flash(request, f"Zapisano zadanie: {t.title}.")
    return redirect(_safe_back(form.get("back") or "", f"/zadania/{t.id}"))


@app.post("/zadania/nowe")
async def task_create(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    form = await request.form()
    pid = form.get("parent_id") or ""
    parent = db.get(Task, int(pid)) if pid.isdigit() else None
    t = Task(company_id=company.id, parent_id=parent.id if parent and parent.company_id == company.id else None,
             status="todo", minutes_spent=0, source_ref="", assignee=request.session.get("user", ""))
    return await _task_save(request, db, t)


@app.post("/zadania/szybkie")
async def task_quick(request: Request, db: Session = Depends(get_db)):
    """Szybkie dodanie z listy, kalendarza albo jako podzadanie: sam tytul i ewentualnie dzien."""
    company = current_company(request, db)
    form = await request.form()
    back = _safe_back(form.get("back") or "", "/zadania")
    title = (form.get("title") or "").strip()[:300]
    if not title:
        flash(request, "Wpisz, co jest do zrobienia.")
        return redirect(back)
    t = Task(company_id=company.id, title=title, description="", status="todo", priority="normal", category="",
             address="", all_day=True, assignee=request.session.get("user", ""), minutes_spent=0, source_ref="")
    pid = form.get("parent_id") or ""
    parent = db.get(Task, int(pid)) if pid.isdigit() else None
    if parent is not None and parent.company_id == company.id:
        t.parent_id, t.contractor_id, t.equipment_id = parent.id, parent.contractor_id, parent.equipment_id
    try:
        if form.get("due_date"):
            t.due_at = dt.datetime.combine(dt.date.fromisoformat(form["due_date"]), dt.time(0, 0))
    except ValueError:
        pass
    db.add(t)
    db.commit()
    flash(request, f"Dodano: {t.title}.")
    return redirect(back)


@app.get("/zadania/{tid}", response_class=HTMLResponse)
def task_edit(tid: int, request: Request, db: Session = Depends(get_db)):
    return _task_form(request, db, _get_task(db, request, tid))


@app.post("/zadania/{tid}")
async def task_update(tid: int, request: Request, db: Session = Depends(get_db)):
    return await _task_save(request, db, _get_task(db, request, tid))


@app.post("/zadania/{tid}/status")
async def task_status(tid: int, request: Request, db: Session = Depends(get_db)):
    t = _get_task(db, request, tid)
    form = await request.form()
    status = form.get("status") if form.get("status") in TASK_STATUSES else "done"
    tasks_mod.set_status(t, status)
    audit(db, web_actor(request), "task.status", f"Zadanie „{t.title}”: {t.status_label}",
          company_id=t.company_id, entity="task", entity_id=t.id)
    db.commit()
    return redirect(_safe_back(form.get("back") or "", f"/zadania/{t.id}"))


@app.post("/zadania/{tid}/licznik")
async def task_timer(tid: int, request: Request, db: Session = Depends(get_db)):
    t = _get_task(db, request, tid)
    form = await request.form()
    if t.timer_started_at:
        tasks_mod.stop_timer(t)
        flash(request, f"Zatrzymano. Razem: {tasks_mod.fmt_minutes(t.minutes_spent)}.")
    else:
        tasks_mod.start_timer(t)
        flash(request, "Liczę czas pracy.")
    db.commit()
    return redirect(_safe_back(form.get("back") or "", f"/zadania/{t.id}"))


@app.post("/zadania/{tid}/usun")
def task_delete(tid: int, request: Request, db: Session = Depends(get_db)):
    t = _get_task(db, request, tid)
    back = f"/zadania/{t.parent_id}" if t.parent_id else "/zadania"
    audit(db, web_actor(request), "task.delete", f"Usunięto zadanie „{t.title}”", company_id=t.company_id,
          entity="task")
    db.delete(t)
    db.commit()
    flash(request, f"Usunięto: {t.title}.")
    return redirect(back)


def _staff_overlay(request: Request, db: Session, company_id: int, prac: str | None, days: list, off: set) -> dict:
    """Kalendarz firmy: nakladka z nieobecnosciami pracownikow (wlasciciel 5.12: "wyswietl kalendarz pracownika").
    Tylko dla osob, ktore moga otwierac Pracownikow, i gdy modul jest wlaczony. Wybor zapamietany w sesji."""
    org = db.get(users_mod.Organisation, request.session.get("org_id") or 0)
    role = request.session.get("role", "wlasciciel")
    if not (features.enabled(org, "pracownicy") and users_mod.can_open(role, "/pracownicy")):
        return {}
    from . import pracownicy

    people = pracownicy.employees(db, company_id, True)
    if prac is None:
        prac = request.session.get("kal_prac", "")
    if prac not in ("", "wszyscy") and not (prac.isdigit() and any(e.id == int(prac) for e in people)):
        prac = ""
    request.session["kal_prac"] = prac
    by_day: dict = {}
    if prac and days:
        ids = [e.id for e in people] if prac == "wszyscy" else [int(prac)]
        for a in pracownicy.absences(db, company_id, start=days[0], end=days[-1]):
            if a.employee_id not in ids or a.status not in pracownicy.ACTIVE_STATUSES:
                continue
            d = max(a.date_from, days[0])
            while d <= min(a.date_to, days[-1]):
                if d not in off:
                    by_day.setdefault(d, []).append(a)
                d += dt.timedelta(days=1)
    return {"people": people, "prac": prac, "by_day": by_day, "kinds": pracownicy.KINDS}


@app.get("/kalendarz", response_class=HTMLResponse)
def task_calendar(request: Request, widok: str = "miesiac", dzien: str = "", prac: str | None = None,
                  db: Session = Depends(get_db)):
    company = current_company(request, db)
    try:
        day = dt.date.fromisoformat(dzien) if dzien else clock.today_local()
    except ValueError:
        day = clock.today_local()
    cal = tasks_mod.calendar_view(db, company.id, widok, day)
    shown = cal["days"]
    hol: dict = {}
    for y in {d.year for d in shown}:
        hol.update(swieta.holidays(y))
    off = {d for d in shown if d in hol or d.weekday() >= 5}
    staff = _staff_overlay(request, db, company.id, prac, list(shown), off)
    return render(request, db, "calendar.html", cal=cal, today=clock.today_local(), now=clock.now_local(),
                  hol=hol, off=off, staff=staff)


# ---------------------------------------------------------------- Wizyty i grafik (modul "wizyty")

def _get_appt(db: Session, request: Request, aid: int) -> Appointment:
    a = db.get(Appointment, aid)
    if a is None or a.company_id != current_company(request, db).id:
        raise HTTPException(404)
    return a


def _appt_day(v: str) -> dt.date:
    try:
        return dt.date.fromisoformat(v) if v else appt.today_local()
    except ValueError:
        return appt.today_local()


@app.get("/wizyty", response_class=HTMLResponse)
def appt_day(request: Request, dzien: str = "", db: Session = Depends(get_db)):
    company = current_company(request, db)
    day = _appt_day(dzien)
    view = appt.day_view(db, company.id, day)
    return render(request, db, "appointments_day.html", v=view, today=appt.today_local(), MOVABLE=appt.MOVABLE,
                  has_people=bool(appt.resources(db, company.id, "person")))


@app.get("/wizyty/tydzien", response_class=HTMLResponse)
def appt_week(request: Request, dzien: str = "", osoba: str = "", db: Session = Depends(get_db)):
    # Parametry z formularza GET moga byc puste („Wszystkie osoby”), wiec tekst, nie int (inaczej blad 422).
    company = current_company(request, db)
    staff = appt.own_resource(db, company.id, osoba, "person") if osoba else None
    view = appt.week_view(db, company.id, _appt_day(dzien), staff)
    return render(request, db, "appointments_week.html", v=view, today=appt.today_local(), MOVABLE=appt.MOVABLE,
                  people=appt.resources(db, company.id, "person"))


@app.get("/wizyty/wolne", response_class=HTMLResponse)
def appt_free(request: Request, od: str = "", osoba: str = "", gabinet: str = "", usluga: str = "", czas: str = "",
              db: Session = Depends(get_db)):
    """Wolne terminy dla recepcji: osoba (albo kazda), gabinet, usluga -> najblizsze wolne godziny na 7 dni."""
    company = current_company(request, db)
    people = appt.resources(db, company.id, "person")
    staff = appt.own_resource(db, company.id, osoba, "person") if osoba else None
    room = appt.own_resource(db, company.id, gabinet, "room") if gabinet else None
    svc = _own(db, request, Product, usluga) if usluga.isdigit() else None
    if svc is not None and not svc.is_service:
        svc = None
    svc_min = (svc.duration_minutes or 0) if svc is not None else 0
    try:
        minutes = int(czas) if czas.strip() else (svc_min or appt.DEFAULT_MINUTES)
    except ValueError:
        minutes = svc_min or appt.DEFAULT_MINUTES
    minutes = min(max(minutes, 5), 12 * 60)
    today = appt.today_local()
    start = max(_appt_day(od), today)
    days = appt.free_slots(db, company.id, [staff] if staff else people, room, minutes, start)
    return render(request, db, "appointments_free.html", days=days, people=people, staff=staff, room=room, svc=svc,
                  svc_min=svc_min, minutes=minutes, czas=czas.strip(), start=start, today=today,
                  prev=max(today, start - dt.timedelta(days=7)), next=start + dt.timedelta(days=7),
                  base_qs="".join(f"{k}={v}&" for k, v in (("osoba", staff.id if staff else ""),
                                                           ("gabinet", room.id if room else ""),
                                                           ("usluga", svc.id if svc else ""), ("czas", czas.strip()))
                                  if str(v).isdigit()),
                  rooms=appt.resources(db, company.id, "room"), services=appt.services(db, company.id))


def _appt_form(request: Request, db: Session, a: Appointment, error: str | None = None, warning: str = ""):
    company = current_company(request, db)
    people = appt.resources(db, company.id, "person")
    rooms = appt.resources(db, company.id, "room")
    for r in (a.staff, a.room):  # wizyta z osoba albo gabinetem, ktory juz nie jest aktywny
        if r is not None and r not in people and r not in rooms:
            (people if r.kind == "person" else rooms).append(r)
    return render(request, db, "appointment_form.html", a=a, contractors=_contractors(db, company.id), people=people,
                  rooms=rooms, products=appt.products_for_sale(db, company.id), STATUSES=APPOINTMENT_STATUSES,
                  error=error, warning=warning or (appt.outside_hours(a, db) if a.id else ""),
                  history=[h for h in appt.for_contractor(db, company.id, a.contractor_id, 7) if h.id != a.id][:6]
                  if a.contractor_id else [],
                  stats=appt.client_stats(db, company.id, a.contractor_id, a.id) if a.contractor_id else None)


def _appt_client_panel(request: Request, db: Session, cid: int, pomin: int = 0):
    c = _own(db, request, Contractor, cid)
    if c is None:
        raise HTTPException(404)
    company = current_company(request, db)
    history = [h for h in appt.for_contractor(db, company.id, c.id, 7) if h.id != pomin][:6]
    return render(request, db, "_appt_client.html", c=c, history=history, skip=pomin,
                  stats=appt.client_stats(db, company.id, c.id, pomin or None))


@app.get("/wizyty/klient/{cid}", response_class=HTMLResponse)
def appt_client_panel(cid: int, request: Request, pomin: int = 0, db: Session = Depends(get_db)):
    """Panel klientki w formularzu wizyty: liczniki wizyt, odwolan, nieobecnosci i notatki."""
    return _appt_client_panel(request, db, cid, pomin)


@app.post("/wizyty/klient/{cid}/notatka", response_class=HTMLResponse)
async def appt_client_note(cid: int, request: Request, pomin: int = 0, db: Session = Depends(get_db)):
    """Notatka o klientce z formularza wizyty: zapis na karcie (Notatki), w odpowiedzi odswiezony panel."""
    c = _own(db, request, Contractor, cid)
    if c is None:
        raise HTTPException(404)
    text = ((await request.form()).get("text") or "").strip()
    if text:
        db.add(ContractorNote(contractor_id=c.id, text=text[:20000], author=web_actor(request)[:100],
                              at=appt.now_local().replace(microsecond=0)))
        db.commit()
        db.refresh(c)
    if request.headers.get("x-appt-panel") != "1":  # bez JavaScriptu: z powrotem do wizyty
        flash(request, "Dodano notatkę." if text else "Notatka była pusta.")
        return redirect(f"/wizyty/{pomin}" if pomin else f"/wizyty/nowa?kontrahent={c.id}")
    return _appt_client_panel(request, db, cid, pomin)


def _phone_tail(phone: str) -> str:
    """Ostatnie 9 cyfr numeru: 600 100 200, +48600100200 i 0048 600-100-200 to ten sam telefon."""
    return re.sub(r"\D", "", phone or "")[-9:]


@app.post("/wizyty/klient-nowy")
async def appt_client_quick_add(request: Request, db: Session = Depends(get_db)):
    """Szybkie dodanie klientki (osoby prywatnej) z formularza wizyty: imię i nazwisko + telefon.
    Gdy ten numer ma już ktoś w firmie, zwracamy tę osobę zamiast tworzyć duplikat."""
    company = current_company(request, db)
    form = await request.form()
    name = " ".join((form.get("name") or "").split())[:300]
    phone = " ".join((form.get("phone") or "").split())[:40]
    if not name:
        return JSONResponse({"error": "Wpisz imię i nazwisko."}, status_code=400)
    tail = _phone_tail(phone)
    if phone and len(tail) < 9:
        return JSONResponse({"error": "Telefon ma za mało cyfr (np. 600 100 200)."}, status_code=400)
    existing = None
    if tail:
        for c in db.scalars(select(Contractor).where(Contractor.company_id == company.id)):
            if tail in (_phone_tail(c.phone), _phone_tail(c.phone2)):
                existing = c
                break
    c = existing
    if c is None:
        c = Contractor(company_id=company.id, name=name, is_company=False, phone=phone, notes="",
                       ksef_auto=False)
        db.add(c)
        db.flush()
        audit(db, web_actor(request), "contractor.create", f"Nowa klientka z formularza wizyty: {c.name}",
              company_id=company.id, entity="contractor", entity_id=c.id)
        db.commit()
    return JSONResponse({"id": c.id, "name": c.name, "existing": existing is not None,
                         "search": f"{c.nip or ''} {c.city or ''} {c.phone or ''} {c.phone2 or ''}".strip()})


# ---------------------------------------------------------------- klientka: potwierdzam / odwoluje (link z wiadomosci)

def _appt_public(request: Request, db: Session, a: Appointment, done: str = ""):
    company = db.get(Company, a.company_id)
    now = appt.now_local()
    return templates.TemplateResponse(request, "appt_public.html", {
        "a": a, "company": company, "done": done, "past": a.start_at <= now,
        "day": appt.DAYS_FULL[a.start_at.weekday()]})


@app.get("/wizyta/{token}", response_class=HTMLResponse)
def appt_public(token: str, request: Request, db: Session = Depends(get_db)):
    a = appt_msgs.by_token(db, token)
    if a is None:
        raise HTTPException(404)
    return _appt_public(request, db, a)


@app.post("/wizyta/{token}", response_class=HTMLResponse)
async def appt_public_action(token: str, request: Request, db: Session = Depends(get_db)):
    """Klientka potwierdza albo odwoluje wizyte z linku w przypomnieniu. Status widac od razu w Recepcji."""
    a = appt_msgs.by_token(db, token)
    if a is None:
        raise HTTPException(404)
    action = (await request.form()).get("action") or ""
    now = appt.now_local().replace(microsecond=0)
    done = ""
    if a.start_at > now and a.status in ("planned", "confirmed"):
        who = a.contractor.label if a.contractor else "klientka"
        if action == "potwierdz":
            a.status, done = "confirmed", "confirmed"
            what = "potwierdziła"
        elif action == "odwolaj":
            a.status, done = "cancelled", "cancelled"
            a.notes = ((a.notes or "").rstrip() + f"\nOdwołana przez klientkę (link w wiadomości) {now:%d.%m %H:%M}.").strip()
            what = "odwołała"
        else:
            what = ""
        if what:
            audit(db, f"klientka ({who})"[:100], "appointment.client", f"Klientka {what} wizytę {a.start_at:%d.%m.%Y %H:%M}",
                  company_id=a.company_id, entity="appointment", entity_id=a.id)
            db.commit()
    return _appt_public(request, db, a, done)


# ---------------------------------------------------------------- Recepcja → Wiadomosci (wlasciciel 5.12.2026)

def _msg_rule(db: Session, request: Request, rid: int) -> AppointmentMessageRule:
    r = db.get(AppointmentMessageRule, rid)
    if r is None or r.company_id != current_company(request, db).id:
        raise HTTPException(404)
    return r


def _msg_ready(db: Session, company: Company) -> dict:
    """Czy e-mail i SMS moga wychodzic: skrzynka firmy, modul SMS z dzialajacym kontem."""
    from . import sms as sms_mod
    org = db.get(users_mod.Organisation, company.organisation_id or 0)
    has_mail = db.scalar(select(MailAccount.id).where(MailAccount.company_id == company.id, MailAccount.active)
                         .limit(1)) is not None
    sms_on = features.enabled(org, "sms")
    sms_ok = sms_on and sms_mod.provider_for(sms_mod.integration(db, company.id)) is not None
    return dict(email=has_mail, sms=sms_ok, sms_module=sms_on)


@app.get("/wizyty/wiadomosci", response_class=HTMLResponse)
def appt_messages_list(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    rows = appt_msgs.ensure_defaults(db, company.id)
    db.commit()
    return render(request, db, "appt_messages.html", rules=rows, log=appt_msgs.recent(db, company.id),
                  ready=_msg_ready(db, company), when_label=appt_msgs.when_label, who_label=appt_msgs.who_label,
                  CHANNELS=APPT_MSG_CHANNELS)


def _msg_form(request: Request, db: Session, r: AppointmentMessageRule, error: str | None = None):
    company = current_company(request, db)
    ctx = appt_msgs.sample(company)
    return render(request, db, "appt_message_form.html", r=r, error=error, TRIGGERS=APPT_MSG_TRIGGERS,
                  CHANNELS=APPT_MSG_CHANNELS, HOURS=appt_msgs.HOURS_CHOICES, TAGS=appt_msgs.TAGS,
                  people=appt.resources(db, company.id, "person"), services=appt.services(db, company.id),
                  accounts=list(db.scalars(select(MailAccount).where(MailAccount.company_id == company.id,
                                                                     MailAccount.active).order_by(MailAccount.id))),
                  ready=_msg_ready(db, company), sample=ctx,
                  preview_subject=appt_msgs.render(r.subject, ctx, r.channel),
                  preview_body=appt_msgs.render(r.body, ctx, r.channel).replace("[logo firmy]", "[logo]"),
                  sms_parts=__import__("app.sms", fromlist=["parts"]).parts(appt_msgs.render(r.body, ctx, "sms"))
                  if r.channel == "sms" else 0)


@app.get("/wizyty/wiadomosci/nowa", response_class=HTMLResponse)
def appt_message_new(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    r = AppointmentMessageRule(company_id=company.id, name="", channel="email", trigger="before", hours=24,
                               subject="", body="Dzień dobry {imie},\n\n\n\nPozdrawiamy\n{firma}", active=False)
    return _msg_form(request, db, r)


async def _msg_save(request: Request, db: Session, r: AppointmentMessageRule):
    company = current_company(request, db)
    form = await request.form()
    is_new = r.id is None
    try:
        with db.no_autoflush:
            appt_msgs.apply_form(db, r, form, company.id)
    except ValueError as e:
        if not is_new:
            db.rollback()
            r = _msg_rule(db, request, r.id)
            for k in ("name", "channel", "trigger", "subject", "body"):
                setattr(r, k, form.get(k) or "")
        return _msg_form(request, db, r, str(e))
    if is_new:
        r.position = len(appt_msgs.rules(db, company.id))
        db.add(r)
    db.flush()
    audit(db, web_actor(request), "appt_message.save", f"{'Nowa' if is_new else 'Zmieniona'} wiadomość: {r.name}",
          company_id=company.id, entity="appointment_message_rule", entity_id=r.id)
    db.commit()
    flash(request, f"Zapisano: {r.name}." + ("" if r.active else " Wiadomość jest wyłączona: włącz ją na liście."))
    return redirect("/wizyty/wiadomosci")


@app.post("/wizyty/wiadomosci/nowa")
async def appt_message_create(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    return await _msg_save(request, db, AppointmentMessageRule(company_id=company.id, active=False))


@app.get("/wizyty/wiadomosci/{rid}", response_class=HTMLResponse)
def appt_message_edit(rid: int, request: Request, db: Session = Depends(get_db)):
    return _msg_form(request, db, _msg_rule(db, request, rid))


@app.post("/wizyty/wiadomosci/{rid}")
async def appt_message_update(rid: int, request: Request, db: Session = Depends(get_db)):
    return await _msg_save(request, db, _msg_rule(db, request, rid))


@app.post("/wizyty/wiadomosci/{rid}/wlacz")
async def appt_message_toggle(rid: int, request: Request, db: Session = Depends(get_db)):
    """Wlacz/wylacz wiadomosc. Odpowiedz JSON dla przelacznika na liscie (bez przeladowania strony)."""
    r = _msg_rule(db, request, rid)
    on = (await request.form()).get("on") == "1"
    appt_msgs.set_active(db, r, on)
    audit(db, web_actor(request), "appt_message.toggle", f"Wiadomość „{r.name}”: {'włączona' if on else 'wyłączona'}",
          company_id=r.company_id, entity="appointment_message_rule", entity_id=r.id)
    db.commit()
    msg = f"„{r.name}”: {'włączona' if on else 'wyłączona'}."
    if "application/json" in (request.headers.get("accept") or ""):
        return JSONResponse({"ok": True, "on": r.active, "message": msg})
    flash(request, msg)
    return redirect("/wizyty/wiadomosci")


@app.post("/wizyty/wiadomosci/{rid}/usun")
def appt_message_delete(rid: int, request: Request, db: Session = Depends(get_db)):
    r = _msg_rule(db, request, rid)
    audit(db, web_actor(request), "appt_message.delete", f"Usunięto wiadomość: {r.name}", company_id=r.company_id,
          entity="appointment_message_rule", entity_id=r.id)
    db.delete(r)
    db.commit()
    flash(request, f"Usunięto wiadomość: {r.name}.")
    return redirect("/wizyty/wiadomosci")


@app.post("/wizyty/wiadomosci/{rid}/probna")
async def appt_message_test(rid: int, request: Request, db: Session = Depends(get_db)):
    """Wiadomosc probna z przykladowymi danymi na adres albo telefon wpisany przez recepcje (np. wlasny)."""
    r = _msg_rule(db, request, rid)
    company = current_company(request, db)
    to = ((await request.form()).get("to") or "").strip()[:200]
    if not to:
        flash(request, "Wpisz swój e-mail albo telefon, na który ma przyjść wiadomość próbna.")
        return redirect(f"/wizyty/wiadomosci/{rid}")
    ctx = appt_msgs.sample(company)
    try:
        sent_to = appt_msgs.send_one(db, r, company, to, "[Próbna] " + appt_msgs.render(r.subject, ctx, r.channel),
                                     appt_msgs.render(r.body, ctx, r.channel), actor="wiadomość próbna")
    except ValueError as e:
        db.rollback()
        flash(request, f"Wiadomość próbna nie wyszła: {e}")
        return redirect(f"/wizyty/wiadomosci/{rid}")
    audit(db, web_actor(request), "appt_message.test", f"Wiadomość próbna „{r.name}” do {sent_to}",
          company_id=company.id, entity="appointment_message_rule", entity_id=r.id)
    db.commit()
    flash(request, f"Wysłano wiadomość próbną do {sent_to}.")
    return redirect(f"/wizyty/wiadomosci/{rid}")


@app.get("/wizyty/nowa", response_class=HTMLResponse)
def appt_new(request: Request, dzien: str = "", godz: str = "", osoba: str = "", kontrahent: str = "",
             gabinet: str = "", usluga: str = "", db: Session = Depends(get_db)):
    company = current_company(request, db)
    day = _appt_day(dzien)
    try:
        t = dt.time.fromisoformat(godz) if godz else dt.time(9, 0)
    except ValueError:
        t = dt.time(9, 0)
    start = dt.datetime.combine(day, t)
    a = Appointment(company_id=company.id, status="planned", notes="", start_at=start,
                    end_at=start + dt.timedelta(minutes=appt.DEFAULT_MINUTES))
    a.items = []
    staff = appt.own_resource(db, company.id, osoba, "person") if osoba else None
    if staff is not None:
        a.staff_id, a.staff = staff.id, staff
    c = _own(db, request, Contractor, kontrahent) if kontrahent else None
    if c is not None:
        a.contractor_id, a.contractor = c.id, c
    room = appt.own_resource(db, company.id, gabinet, "room") if gabinet else None
    if room is not None:  # z „Wolnych terminow”
        a.room_id, a.room = room.id, room
    p = _own(db, request, Product, usluga) if usluga else None
    if p is not None:
        a.items = [AppointmentItem(position=1, product_id=p.id, name=p.name, quantity=1, price_gross=p.price_gross,
                                   vat_rate=p.vat_rate, minutes=p.duration_minutes or 0)]
        if p.duration_minutes:
            a.end_at = start + dt.timedelta(minutes=p.duration_minutes)
    return _appt_form(request, db, a)


async def _appt_save(request: Request, db: Session, a: Appointment):
    form = await request.form()
    is_new = a.id is None
    try:
        with db.no_autoflush:
            appt.apply_form(db, a, form)
            a.staff = db.get(Resource, a.staff_id) if a.staff_id else None
            a.room = db.get(Resource, a.room_id) if a.room_id else None
            a.contractor = db.get(Contractor, a.contractor_id) if a.contractor_id else None
            clash = appt.overlapping(db, a)
        if clash:
            raise ValueError(appt.conflict_message(clash, a))
    except ValueError as e:
        # Formularz wraca z tym, co wpisano, ale zmiany nie trafiaja do bazy (rollback + kopia poza sesja).
        keep = {k: getattr(a, k) for k in ("id", "company_id", "contractor_id", "staff_id", "room_id", "start_at",
                                            "end_at", "status", "notes", "invoice_id")}
        rows = [AppointmentItem(product_id=i.product_id, name=i.name, quantity=i.quantity, price_gross=i.price_gross,
                                vat_rate=i.vat_rate, minutes=i.minutes) for i in a.items]
        db.rollback()
        if not is_new:
            _get_appt(db, request, a.id)  # nadal nasza wizyta
        a = Appointment(**keep)
        a.items = rows
        if a.start_at is None or a.end_at is None:  # zly dzien albo godzina: formularz z dzisiejsza data
            a.start_at = dt.datetime.combine(appt.today_local(), dt.time(9, 0))
            a.end_at = a.start_at + dt.timedelta(minutes=appt.DEFAULT_MINUTES)
        a.contractor = db.get(Contractor, a.contractor_id) if a.contractor_id else None
        a.staff = db.get(Resource, a.staff_id) if a.staff_id else None
        a.room = db.get(Resource, a.room_id) if a.room_id else None
        return _appt_form(request, db, a, str(e))
    db.add(a)
    db.flush()
    who = a.contractor.label if a.contractor else a.title
    audit(db, web_actor(request), "appointment.save",
          f"{'Nowa' if is_new else 'Zmieniona'} wizyta {a.start_at:%d.%m.%Y %H:%M}: {who}",
          company_id=a.company_id, entity="appointment", entity_id=a.id)
    db.commit()
    warn = appt.outside_hours(a, db)
    flash(request, f"Zapisano wizytę: {a.start_at:%d.%m %H:%M}, {who}." + (f" Uwaga: {warn}" if warn else ""))
    return redirect(_safe_back(form.get("back") or "", f"/wizyty?dzien={a.start_at.date().isoformat()}"))


@app.post("/wizyty/nowa")
async def appt_create(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    a = Appointment(company_id=company.id, status="planned", notes="",
                    created_by=(request.session.get("user") or "")[:100])
    return await _appt_save(request, db, a)


@app.get("/wizyty/{aid}", response_class=HTMLResponse)
def appt_edit(aid: int, request: Request, db: Session = Depends(get_db)):
    return _appt_form(request, db, _get_appt(db, request, aid))


@app.post("/wizyty/{aid}")
async def appt_update(aid: int, request: Request, db: Session = Depends(get_db)):
    return await _appt_save(request, db, _get_appt(db, request, aid))


@app.post("/wizyty/{aid}/status")
async def appt_status(aid: int, request: Request, db: Session = Depends(get_db)):
    a = _get_appt(db, request, aid)
    form = await request.form()
    status = form.get("status") or ""
    if status not in APPOINTMENT_STATUSES:
        raise HTTPException(400)
    old = a.status
    a.status = status
    if old == "cancelled" and status != "cancelled":
        clash = appt.overlapping(db, a)
        if clash:
            db.rollback()
            flash(request, appt.conflict_message(clash, a))
            return redirect(f"/wizyty/{aid}")
    audit(db, web_actor(request), "appointment.status", f"Wizyta {a.start_at:%d.%m.%Y %H:%M}: {a.status_label}",
          company_id=a.company_id, entity="appointment", entity_id=a.id)
    db.commit()
    flash(request, f"Wizyta {a.start_at:%d.%m %H:%M}: {a.status_label}.")
    return redirect(_safe_back(form.get("back") or "", f"/wizyty/{aid}"))


@app.post("/wizyty/{aid}/przesun")
async def appt_move(aid: int, request: Request, db: Session = Depends(get_db)):
    """Przesuniecie wizyty przeciagnieciem w kalendarzu (wlasciciel 5.12.2026): nowy dzien i godzina, w widoku dnia
    takze inna osoba. Czas trwania zostaje. Kolizja blokuje; poza godzinami/przerwa/urlop tylko ostrzega.
    Odpowiedz JSON z danymi do „Cofnij” (poprzedni dzien, godzina i osoba)."""
    a = _get_appt(db, request, aid)
    form = await request.form()
    if a.status not in appt.MOVABLE or a.invoice_id:
        return JSONResponse({"error": "Przesuwać można tylko zaplanowane i potwierdzone wizyty bez faktury. "
                                      "Tę zmień w formularzu wizyty."}, status_code=409)
    try:
        day = dt.date.fromisoformat(form.get("day") or "")
        t = dt.time.fromisoformat(form.get("time") or "")
    except ValueError:
        return JSONResponse({"error": "Nieprawidłowy dzień albo godzina."}, status_code=400)
    company = current_company(request, db)
    undo = dict(day=a.start_at.date().isoformat(), time=a.start_at.strftime("%H:%M"), staff=str(a.staff_id or 0))
    length = a.end_at - a.start_at
    with db.no_autoflush:
        if "staff" in form:  # widok dnia: kolumna osoby (0 = bez osoby)
            v = form.get("staff") or "0"
            staff = None if v == "0" else appt.own_resource(db, company.id, v, "person")
            if v != "0" and staff is None:
                return JSONResponse({"error": "Nie ma takiej osoby w grafiku."}, status_code=400)
            a.staff_id, a.staff = (staff.id, staff) if staff else (None, None)
        a.start_at = dt.datetime.combine(day, t.replace(second=0, microsecond=0))
        a.end_at = a.start_at + length
        clash = appt.overlapping(db, a)
    if clash:
        msg = appt.conflict_message(clash, a)
        db.rollback()
        return JSONResponse({"error": msg}, status_code=409)
    who = a.contractor.label if a.contractor else a.title
    where = f"{a.start_at:%d.%m %H:%M}" + (f", {a.staff.name}" if a.staff else "")
    audit(db, web_actor(request), "appointment.move", f"Przesunięto wizytę „{who}” z {undo['day']} {undo['time']} "
          f"na {a.start_at:%Y-%m-%d %H:%M}" + (f" ({a.staff.name})" if a.staff else ""),
          company_id=a.company_id, entity="appointment", entity_id=a.id)
    db.commit()
    return JSONResponse({"ok": True, "message": f"Przesunięto: {who} → {where}.", "warn": appt.outside_hours(a, db),
                         "undo": undo})


@app.post("/wizyty/{aid}/faktura")
def appt_invoice(aid: int, request: Request, db: Session = Depends(get_db)):
    """Szkic faktury z wizyty (nabywca i uslugi). Wizyta zapamietuje fakture; druga faktura nie powstaje."""
    a = _get_appt(db, request, aid)
    if not _can_open_for(request, db)("/faktury"):  # rola Recepcja nie wystawia faktur
        flash(request, "Fakturę z wizyty wystawia osoba z dostępem do faktur.")
        return redirect(f"/wizyty/{aid}")
    if a.invoice_id:
        return redirect(f"/faktury/{a.invoice_id}")
    if not a.contractor_id:
        flash(request, "Wybierz klienta wizyty, zanim wystawisz fakturę.")
        return redirect(f"/wizyty/{aid}")
    if not a.items:
        flash(request, "Dodaj usługę do wizyty, zanim wystawisz fakturę.")
        return redirect(f"/wizyty/{aid}")
    from . import services as services_mod

    try:
        inv = services_mod.create_invoice_draft(db, web_actor(request), appt.invoice_data(a, a.company_id))
    except ServiceError as e:
        db.rollback()
        flash(request, f"Nie udało się przygotować faktury: {e}")
        return redirect(f"/wizyty/{aid}")
    a = _get_appt(db, request, aid)
    a.invoice_id = inv.id
    if a.status in ("planned", "confirmed"):
        a.status = "done"
    db.commit()
    flash(request, "Przygotowano szkic faktury z wizyty. Sprawdź i wystaw.")
    return redirect(f"/faktury/{inv.id}/edytuj")


@app.post("/wizyty/{aid}/usun")
def appt_delete(aid: int, request: Request, db: Session = Depends(get_db)):
    a = _get_appt(db, request, aid)
    day = a.start_at.date().isoformat()
    audit(db, web_actor(request), "appointment.delete", f"Usunięto wizytę {a.start_at:%d.%m.%Y %H:%M}",
          company_id=a.company_id, entity="appointment")
    db.delete(a)
    db.commit()
    flash(request, "Usunięto wizytę.")
    return redirect(f"/wizyty?dzien={day}")


@app.get("/ustawienia/grafik", response_class=HTMLResponse)
def schedule_settings(request: Request, db: Session = Depends(get_db), error: str | None = None):
    company = current_company(request, db)
    return render(request, db, "schedule_settings.html",
                  people=appt.resources(db, company.id, "person", active_only=False),
                  rooms=appt.resources(db, company.id, "room", active_only=False), hours_of=appt.hours_of,
                  DAYS=appt.DAYS, error=error, services=appt.services(db, company.id),
                  absences=appt.absence_list(db, company.id, appt.today_local()), ABSENCE_KINDS=ABSENCE_KINDS,
                  today=appt.today_local(), price=appt.reception_price,
                  billed=getattr(db.get(users_mod.Organisation, request.session.get("org_id") or 0), "plan", features.INTERNAL)
                  != features.INTERNAL)


@app.post("/ustawienia/grafik/urlop")
async def schedule_absence_add(request: Request, db: Session = Depends(get_db)):
    """Urlop albo nieobecnosc osoby z grafiku (od-do). Ostrzega o wizytach, ktore trzeba przelozyc."""
    company = current_company(request, db)
    form = await request.form()
    person = appt.own_resource(db, company.id, form.get("resource_id"), "person")
    try:
        d0 = dt.date.fromisoformat(form.get("date_from") or "")
        d1 = dt.date.fromisoformat(form.get("date_to") or "") if form.get("date_to") else d0
    except ValueError:
        d0 = d1 = None
    kind = form.get("kind") if form.get("kind") in ABSENCE_KINDS else "urlop"
    error = ("Wybierz osobę." if person is None else "Podaj dzień początku urlopu." if d0 is None
             else "Koniec nie może być przed początkiem." if d1 < d0
             else "Urlop może trwać najwyżej rok." if (d1 - d0).days > 366 else None)
    if error:
        return schedule_settings(request, db, error=error)
    x = ResourceAbsence(company_id=company.id, resource_id=person.id, date_from=d0, date_to=d1, kind=kind,
                        note=(form.get("note") or "").strip()[:200])
    db.add(x)
    db.flush()
    audit(db, web_actor(request), "schedule.absence",
          f"{person.name}: {x.kind_label} {d0:%d.%m.%Y}–{d1:%d.%m.%Y}", company_id=company.id,
          entity="resource", entity_id=person.id)
    db.commit()
    busy = [a for a in appt.in_range(db, company.id, d0, d1 + dt.timedelta(days=1))
            if a.staff_id == person.id and a.status in ("planned", "confirmed")]
    flash(request, f"Zapisano: {person.name}, {x.kind_label} {d0:%d.%m}–{d1:%d.%m}."
          + (f" Uwaga: w tym czasie ma {len(busy)} "
             f"{'wizytę' if len(busy) == 1 else 'wizyty' if 2 <= len(busy) % 10 <= 4 and not 12 <= len(busy) % 100 <= 14 else 'wizyt'}"
             f" (pierwsza {busy[0].start_at:%d.%m %H:%M}). Przełóż je." if busy else ""))
    return redirect("/ustawienia/grafik#urlopy")


@app.post("/ustawienia/grafik/urlop/{xid}/usun")
def schedule_absence_delete(xid: int, request: Request, db: Session = Depends(get_db)):
    x = _own(db, request, ResourceAbsence, xid)
    if x is None:
        raise HTTPException(404)
    who = x.resource.name if x.resource else ""
    audit(db, web_actor(request), "schedule.absence.delete",
          f"Usunięto: {who}, {x.kind_label} {x.date_from:%d.%m.%Y}–{x.date_to:%d.%m.%Y}", company_id=x.company_id,
          entity="resource", entity_id=x.resource_id)
    db.delete(x)
    db.commit()
    flash(request, f"Usunięto {x.kind_label}: {who}.")
    return redirect("/ustawienia/grafik#urlopy")


@app.post("/ustawienia/grafik")
async def schedule_settings_save(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    form = await request.form()
    try:
        added = appt.save_resources(db, company.id, form, "person") + appt.save_resources(db, company.id, form, "room")
        for p in appt.services(db, company.id):  # czas trwania uslug
            v = (form.get(f"svc_{p.id}") or "").strip()
            if v != "":
                p.duration_minutes = max(0, min(720, int(v)))
    except ValueError as e:
        db.rollback()
        msg = str(e) if "invalid literal" not in str(e) else "Czas usługi wpisz w minutach."
        return schedule_settings(request, db, error=msg)
    audit(db, web_actor(request), "schedule.save", "Zmieniono grafik (osoby, gabinety, czas usług)"
          + (f"; dodano: {', '.join(added)}" if added else ""), company_id=company.id, entity="company",
          entity_id=company.id)
    db.commit()
    flash(request, "Zapisano grafik.")
    return redirect("/ustawienia/grafik")


# ---------------------------------------------------------------- Oferty

def _get_offer(db: Session, request: Request, oid: int) -> Offer:
    o = db.get(Offer, oid)
    if o is None or o.company_id != current_company(request, db).id:
        raise HTTPException(404)
    return o


def _offer_form(request: Request, db: Session, o: Offer, error: str | None = None):
    products = prod.search(db, current_company(request, db).id, "", active_only=True)
    contractors = _contractors(db, current_company(request, db).id)
    return render(request, db, "offer_form.html", o=o, products=products,
                  STATUSES=ost.visible(db, current_company(request, db).id, o.status),
                  products_json=script_json(prod.picker_json(products)), contractors=contractors, error=error)


STATUS_KINDS = {"statusy-ofert": "offer", "statusy-umow": "contract", "statusy-zamowien": "order"}


@app.get("/ustawienia/statusy-{what}", response_class=HTMLResponse)
def offer_statuses_page(what: str, request: Request, db: Session = Depends(get_db), error: str | None = None):
    slug = f"statusy-{what}"
    kind = STATUS_KINDS.get(slug)
    if kind is None:
        raise HTTPException(404)
    company = current_company(request, db)
    return render(request, db, "offer_statuses.html", company=company, rows=ost.config(db, company.id, kind),
                  used=ost.usage(db, company.id, kind), GROUPS=ost.KINDS[kind]["groups"], COLORS=ost.COLORS,
                  error=error, kind=kind, K=ost.KINDS[kind])


@app.post("/ustawienia/statusy-{what}")
async def offer_statuses_save(what: str, request: Request, db: Session = Depends(get_db)):
    slug = f"statusy-{what}"
    kind = STATUS_KINDS.get(slug)
    if kind is None:
        raise HTTPException(404)
    company = current_company(request, db)
    form = await request.form()
    try:
        if form.get("reset"):
            ost.reset(db, company.id, kind)
        else:
            cols = {f: form.getlist(f) for f in ("k", "label", "group", "color", "hidden", "delete")}
            rows = [{"k": cols["k"][i], "label": cols["label"][i] if i < len(cols["label"]) else "",
                     "group": cols["group"][i] if i < len(cols["group"]) else "open",
                     "color": cols["color"][i] if i < len(cols["color"]) else "",
                     "hidden": (cols["hidden"][i] if i < len(cols["hidden"]) else "0") == "1",
                     "delete": (cols["delete"][i] if i < len(cols["delete"]) else "0") == "1"}
                    for i in range(len(cols["k"]))]
            ost.save(db, company.id, rows, kind)
    except ValueError as e:
        db.rollback()
        return offer_statuses_page(what, request, db, error=str(e))
    audit(db, web_actor(request), f"{kind}.statuses", f"Zmieniono: {ost.KINDS[kind]['title']}", company_id=company.id)
    db.commit()
    flash(request, f"Zapisano: {ost.KINDS[kind]['title'].lower()}.")
    return redirect(f"/ustawienia/{slug}")


OFFER_SORT = {
    "numer": scol("Numer", Offer.issue_date, Offer.seq, desc=True),
    "tytul": scol("Tytuł", stext(Offer.title)),
    "data": scol("Data", Offer.issue_date, Offer.seq, desc=True),
    "klient": scol("Klient", stext(Offer.recipient_name)),
    "wazna": scol("Ważna do", Offer.valid_until, desc=True),
    "netto": scol("Netto", Offer.total_net, desc=True),
    "vat": scol("VAT", Offer.total_vat, desc=True),
    "brutto": scol("Brutto", Offer.total_gross, desc=True),
}


@app.get("/oferty", response_class=HTMLResponse)
def offer_list(request: Request, q: str = "", status: str = "", db: Session = Depends(get_db)):
    company = current_company(request, db)
    stmt = select(Offer).where(Offer.company_id == company.id)
    all_st = {r["k"]: r["label"] for r in ost.config(db, company.id)}
    if status == "otwarte":
        stmt = stmt.where(Offer.status.in_(ost.keys(db, company.id, "open")))
    elif status in all_st:
        stmt = stmt.where(Offer.status == status)
    if q:
        stmt = stmt.where(global_search.offer_cond(q))
    sorter = sorting.resolve(request, db, "oferty", OFFER_SORT, "-data", Offer.id)
    rows = db.scalars(sorter.apply(stmt).limit(300)).all()
    open_rows = [o for o in rows if o.is_open]
    stats = dict(open_count=len(open_rows), open_gross=sum((o.total_gross for o in open_rows), Decimal("0")))
    return render(request, db, "offer_list.html", sorter=sorter, rows=rows, q=q, status=status, STATUSES=ost.visible(db, company.id),
                  ALL_STATUSES=all_st, stats=stats,
                  offer_templates=offers.templates(db, company.id))


@app.get("/oferty/nowa", response_class=HTMLResponse)
def offer_new(request: Request, kontrahent: int = 0, kopia: int = 0, wzor: int = 0, db: Session = Depends(get_db)):
    company = current_company(request, db)
    t = db.get(OfferTemplate, wzor) if wzor else None
    if kopia:
        o = offers.duplicate(_get_offer(db, request, kopia), web_actor(request))
    else:
        o = offers.from_template(t, web_actor(request)) if t and t.company_id == company.id \
            else offers.new(company.id, web_actor(request))
        c = _own(db, request, Contractor, kontrahent) if kontrahent else None
        if c is not None:
            o.contractor_id, o.recipient_name = c.id, c.name
            o.recipient_address, o.recipient_country = "\n".join(c.address_lines), countries.norm(c.country)
            o.email = (c.email or "").split(",")[0].strip()
    return _offer_form(request, db, o)


@app.post("/oferty/{oid}/wzor")
async def offer_save_template(oid: int, request: Request, db: Session = Depends(get_db)):
    o = _get_offer(db, request, oid)
    form = await request.form()
    try:
        t = offers.save_template(db, o, form.get("name") or "")
    except ValueError as e:
        flash(request, str(e))
        return redirect(f"/oferty/{oid}")
    flash(request, f"Zapisano wzór „{t.name}”. Nową ofertę z niego zaczniesz w Ofertach → Nowa ze wzoru.")
    return redirect(f"/oferty/{oid}")


@app.get("/oferty/wzory", response_class=HTMLResponse)
def offer_templates(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    rows = offers.templates(db, company.id)
    counts = {t.id: len(json.loads(t.items_json or "[]")) for t in rows}
    return render(request, db, "offer_templates.html", rows=rows, counts=counts)


@app.post("/oferty/wzory/{tid}/usun")
def offer_template_delete(tid: int, request: Request, db: Session = Depends(get_db)):
    t = db.get(OfferTemplate, tid)
    if t is None or t.company_id != current_company(request, db).id:
        raise HTTPException(404)
    db.delete(t)
    db.commit()
    flash(request, f"Usunięto wzór „{t.name}”.")
    return redirect("/oferty/wzory")


async def _offer_save(request: Request, db: Session, o: Offer):
    form = await request.form()
    o.title = (form.get("title") or "").strip()[:300]
    o.heading = (form.get("heading") or "").strip()[:300]
    o.recipient_name = (form.get("recipient_name") or "").strip()[:300]
    o.recipient_address = addr.from_form(form, "recipient_address")
    if "recipient_country" in form:
        o.recipient_country = countries.norm(form.get("recipient_country"))
    o.contact_person = (form.get("contact_person") or "").strip()[:200]
    o.email = (form.get("email") or "").strip()[:200]
    o.notes = (form.get("notes") or "").strip()
    o.internal_notes = (form.get("internal_notes") or "").strip()
    o.prices_gross = form.get("prices_gross") == "1"
    cid = form.get("contractor_id") or ""
    o.contractor_id = int(cid) if cid.isdigit() and _own(db, request, Contractor, int(cid)) else None
    prob = (form.get("probability") or "").strip().rstrip("%")
    error = None
    try:
        o.probability = int(prob) if prob else None
    except ValueError:
        error = "Szansa to liczba od 0 do 100."
    try:
        o.issue_date = dt.date.fromisoformat(form.get("issue_date") or "")
    except ValueError:
        o.issue_date = clock.today_local()
    try:
        o.valid_until = dt.date.fromisoformat(form.get("valid_until") or "")
    except ValueError:
        o.valid_until = None
    if "brand_id" in form:  # marka (logo) wybrana w formularzu; tylko marki tej firmy
        b = brands_mod.own(db, o.company_id, form.get("brand_id"))
        o.brand_id = b.id if b else None
    if "bank_account_id" in form:
        bank_acc.choose(db, o, o.company_id, form.get("bank_account_id"))
    if ost.find(db, o.company_id, form.get("status") or "") is not None:
        o.status = form.get("status")
    try:
        if error:
            raise ValueError(error)
        offers.set_items(db, o, form.getlist("item_name"), form.getlist("item_qty"), form.getlist("item_unit"),
                         form.getlist("item_product"), form.getlist("item_price"), form.getlist("item_rate"))
        is_new = o.id is None
        db.add(o)
        offers.save(db, o)
        if is_new:
            audit(db, web_actor(request), "offer.create", f"Oferta {o.number} dla {o.recipient_name}",
                  company_id=o.company_id, entity="offer", entity_id=o.id)
        db.commit()
    except ValueError as e:
        db.rollback()
        return _offer_form(request, db, o, error=str(e))
    flash(request, f"Zapisano ofertę {o.number}.")
    return redirect(f"/oferty/{o.id}")


@app.post("/oferty/nowa")
async def offer_create(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    return await _offer_save(request, db, offers.new(company.id, web_actor(request)))


@app.get("/oferty/{oid}", response_class=HTMLResponse)
def offer_view(oid: int, request: Request, db: Session = Depends(get_db)):
    o = _get_offer(db, request, oid)
    return render(request, db, "offer_view.html", o=o, STATUSES=ost.visible(db, o.company_id, o.status),
                  products_json=_products_json(db, o.company_id))


@app.post("/oferty/{oid}/pozycje")
async def offer_items_save(oid: int, request: Request, db: Session = Depends(get_db)):
    o = _get_offer(db, request, oid)
    return await _inline_items_save(request, db, o, offers.set_items, offers.save, f"/oferty/{o.id}", "offer.items",
                                    "offer", f"Oferta {o.number}")


@app.get("/oferty/{oid}/edytuj", response_class=HTMLResponse)
def offer_edit(oid: int, request: Request, db: Session = Depends(get_db)):
    return _offer_form(request, db, _get_offer(db, request, oid))


@app.post("/oferty/{oid}/edytuj")
async def offer_update(oid: int, request: Request, db: Session = Depends(get_db)):
    return await _offer_save(request, db, _get_offer(db, request, oid))


@app.post("/oferty/{oid}/status")
async def offer_status(oid: int, request: Request, db: Session = Depends(get_db)):
    o = _get_offer(db, request, oid)
    form = await request.form()
    try:
        offers.set_status(o, form.get("status") or "")
    except ValueError as e:
        flash(request, str(e))
        return redirect(f"/oferty/{o.id}")
    audit(db, web_actor(request), "offer.status", f"{o.number}: status {o.status_label}",
          company_id=o.company_id, entity="offer", entity_id=o.id)
    db.commit()
    back = form.get("back") or ""
    if _row_back_ok(back, "/oferty"):
        return redirect(back)  # zmiana prosto z listy (albo z karty kontrahenta)
    flash(request, f"Status oferty: {o.status_label}.")
    return redirect(f"/oferty/{o.id}")


@app.post("/oferty/{oid}/tytul")
async def offer_title(oid: int, request: Request, db: Session = Depends(get_db)):
    """Tytul oferty edytowany prosto z listy (informacja dla zespolu)."""
    o = _get_offer(db, request, oid)
    form = await request.form()
    title = (form.get("title") or "").strip()[:300]
    if title != o.title:
        o.title = title
        audit(db, web_actor(request), "offer.title", f"{o.number}: tytuł „{title}”",
              company_id=o.company_id, entity="offer", entity_id=o.id)
        db.commit()
    back = form.get("back") or "/oferty"
    return redirect(back if _row_back_ok(back, "/oferty") else "/oferty")


@app.post("/oferty/{oid}/faktura")
def offer_to_invoice(oid: int, request: Request, db: Session = Depends(get_db)):
    o = _get_offer(db, request, oid)
    try:
        inv = offers.to_invoice(db, web_actor(request), o)
    except ValueError as e:
        db.rollback()
        flash(request, str(e))
        return redirect(f"/oferty/{o.id}")
    flash(request, f"Utworzono szkic faktury z oferty {o.number}. Sprawdź i wystaw.")
    return redirect(f"/faktury/{inv.id}/edytuj")


@app.post("/oferty/{oid}/wz")
def offer_to_wz(oid: int, request: Request, db: Session = Depends(get_db)):
    o = _get_offer(db, request, oid)
    try:
        d = offers.to_wz(db, o)
    except ValueError as e:
        db.rollback()
        flash(request, str(e))
        return redirect(f"/oferty/{o.id}")
    flash(request, f"Utworzono szkic WZ z oferty {o.number}. Sprawdź i wystaw.")
    return redirect(f"/wz/{d.id}/edytuj")


@app.get("/oferty/{oid}/pdf")
def offer_pdf(oid: int, request: Request, db: Session = Depends(get_db), pobierz: int = 0, wyglad: str = ""):
    o = _get_offer(db, request, oid)
    filename = (o.number or f"oferta-{o.id}").replace("/", "-") + ".pdf"
    disposition = "attachment" if pobierz else "inline"
    return Response(offers.render_pdf(o, wyglad or None), media_type="application/pdf",
                    headers={"Content-Disposition": f'{disposition}; filename="{filename}"'})


@app.post("/oferty/{oid}/wyglad")
async def offer_set_look(oid: int, request: Request, db: Session = Depends(get_db)):
    o = _get_offer(db, request, oid)
    tpl = (await request.form()).get("pdf_template") or ""
    if tpl in OFFER_PDF_TEMPLATES:
        o.pdf_template = tpl
        db.commit()
    return redirect(f"/oferty/{oid}")


@app.post("/oferty/{oid}/usun")
def offer_delete(oid: int, request: Request, db: Session = Depends(get_db)):
    o = _get_offer(db, request, oid)
    if o.invoice_id or o.delivery_id:
        flash(request, "Z tej oferty jest już faktura albo WZ. Zmień jej status (np. odrzucona), zamiast ją usuwać.")
        return redirect(f"/oferty/{o.id}")
    audit(db, web_actor(request), "offer.delete", f"Usunięto ofertę {o.number}", company_id=o.company_id,
          entity="offer", entity_id=o.id)
    db.delete(o)
    db.commit()
    flash(request, f"Usunięto ofertę {o.number}.")
    return redirect("/oferty")


# ---------------------------------------------------------------- zamowienia

def _get_order(db: Session, request: Request, zid: int) -> Order:
    z = db.get(Order, zid)
    if z is None or z.company_id != current_company(request, db).id:
        raise HTTPException(404)
    return z


def _order_form(request: Request, db: Session, z: Order, error: str | None = None):
    company = current_company(request, db)
    products = prod.search(db, company.id, "", active_only=True)
    return render(request, db, "order_form.html", z=z, products=products,
                  STATUSES=ost.visible(db, company.id, z.status, kind="order"), DIRECTIONS=ORDER_DIRECTIONS,
                  products_json=script_json(prod.picker_json(products)), contractors=_contractors(db, company.id),
                  error=error)


ORDER_SORT = {
    "numer": scol("Numer", Order.issue_date, Order.seq, desc=True),
    "tytul": scol("Tytuł", stext(Order.title)),
    "data": scol("Data", Order.issue_date, Order.seq, desc=True),
    "klient": scol("Klient", stext(Order.recipient_name)),
    "termin": scol("Termin", Order.due_date, desc=True),
    "netto": scol("Netto", Order.total_net, desc=True),
    "vat": scol("VAT", Order.total_vat, desc=True),
    "brutto": scol("Brutto", Order.total_gross, desc=True),
}


@app.get("/zamowienia", response_class=HTMLResponse)
def order_list(request: Request, q: str = "", status: str = "", kierunek: str = "", db: Session = Depends(get_db)):
    company = current_company(request, db)
    stmt = select(Order).where(Order.company_id == company.id)
    all_st = {r["k"]: r["label"] for r in ost.config(db, company.id, "order")}
    open_keys = ost.keys(db, company.id, "open", "order")
    if status == "otwarte":
        stmt = stmt.where(Order.status.in_(open_keys))
    elif status in all_st:
        stmt = stmt.where(Order.status == status)
    if kierunek in ORDER_DIRECTIONS:
        stmt = stmt.where(Order.direction == kierunek)
    if q:
        stmt = stmt.where(search.match(q, Order.number, Order.recipient_name, Order.title, Order.customer_ref))
    sorter = sorting.resolve(request, db, "zamowienia", ORDER_SORT, "-data", Order.id)
    rows = db.scalars(sorter.apply(stmt).limit(300)).all()
    opened = db.scalars(select(Order).where(Order.company_id == company.id, Order.status.in_(open_keys))).all()
    stats = dict(open_count=len(opened), open_gross=sum((z.total_gross for z in opened), Decimal("0")),
                 overdue=sum(1 for z in opened if z.overdue))
    return render(request, db, "order_list.html", sorter=sorter, rows=rows, q=q, status=status, kierunek=kierunek,
                  STATUSES=ost.visible(db, company.id, kind="order"), ALL_STATUSES=all_st, DIRECTIONS=ORDER_DIRECTIONS,
                  stats=stats)


@app.get("/zamowienia/nowe", response_class=HTMLResponse)
def order_new(request: Request, kontrahent: int = 0, kopia: int = 0, oferta: int = 0, kierunek: str = "",
              db: Session = Depends(get_db)):
    company = current_company(request, db)
    if kopia:
        z = orders.duplicate(_get_order(db, request, kopia), web_actor(request))
    elif oferta:
        z = orders.from_offer(_get_offer(db, request, oferta), web_actor(request))
    else:
        z = orders.new(company.id, web_actor(request))
        if kierunek in ORDER_DIRECTIONS:
            z.direction = kierunek
        c = _own(db, request, Contractor, kontrahent) if kontrahent else None
        if c is not None:
            z.contractor_id, z.recipient_name = c.id, c.name
            z.recipient_address, z.recipient_country = "\n".join(c.address_lines), countries.norm(c.country)
            z.email = (c.email or "").split(",")[0].strip()
            z.phone = (c.phone or "")[:40]
    return _order_form(request, db, z)


async def _order_save(request: Request, db: Session, z: Order):
    form = await request.form()
    for f, n in (("title", 300), ("recipient_name", 300), ("contact_person", 200), ("email", 200), ("phone", 40),
                 ("customer_ref", 100)):
        setattr(z, f, (form.get(f) or "").strip()[:n])
    z.recipient_address = addr.from_form(form, "recipient_address")
    if "recipient_country" in form:
        z.recipient_country = countries.norm(form.get("recipient_country"))
    z.notes = (form.get("notes") or "").strip()
    z.internal_notes = (form.get("internal_notes") or "").strip()
    z.prices_gross = form.get("prices_gross") == "1"
    if "brand_id" in form:  # marka (logo) zamowienia; tylko marki tej firmy
        b = brands_mod.own(db, z.company_id, form.get("brand_id"))
        z.brand_id = b.id if b else None
    if form.get("direction") in ORDER_DIRECTIONS:
        z.direction = form.get("direction")
    cid = form.get("contractor_id") or ""
    z.contractor_id = int(cid) if cid.isdigit() and _own(db, request, Contractor, int(cid)) else None
    oid = form.get("offer_id") or ""
    if oid.isdigit() and z.offer_id is None:
        o = db.get(Offer, int(oid))
        z.offer_id = o.id if o is not None and o.company_id == z.company_id else None
    try:
        z.issue_date = dt.date.fromisoformat(form.get("issue_date") or "")
    except ValueError:
        z.issue_date = clock.today_local()
    try:
        z.due_date = dt.date.fromisoformat(form.get("due_date") or "")
    except ValueError:
        z.due_date = None
    if ost.find(db, z.company_id, form.get("status") or "", "order") is not None:
        z.status = form.get("status")
    try:
        orders.set_items(db, z, form.getlist("item_name"), form.getlist("item_qty"), form.getlist("item_unit"),
                         form.getlist("item_product"), form.getlist("item_price"), form.getlist("item_rate"))
        is_new = z.id is None
        db.add(z)
        orders.save(db, z)
        if is_new:
            audit(db, web_actor(request), "order.create", f"Zamówienie {z.number} ({z.recipient_name})",
                  company_id=z.company_id, entity="order", entity_id=z.id)
            if z.offer_id:
                o = db.get(Offer, z.offer_id)
                if o is not None and o.is_open and ost.find(db, o.company_id, "ordered") is not None:
                    o.status = "ordered"
        db.commit()
    except ValueError as e:
        db.rollback()
        return _order_form(request, db, z, error=str(e))
    flash(request, f"Zapisano zamówienie {z.number}.")
    return redirect(f"/zamowienia/{z.id}")


@app.post("/zamowienia/nowe")
async def order_create(request: Request, db: Session = Depends(get_db)):
    return await _order_save(request, db, orders.new(current_company(request, db).id, web_actor(request)))


@app.get("/zamowienia/{zid}/pdf")
def order_pdf(zid: int, request: Request, ceny: int = 1, pobierz: int = 0, db: Session = Depends(get_db)):
    z = _get_order(db, request, zid)
    name = orders.pdf_name(z, bool(ceny))
    return Response(orders.render_pdf(z, bool(ceny)), media_type="application/pdf",
                    headers={"Content-Disposition": f'{"attachment" if pobierz else "inline"}; filename="{name}"'})


@app.get("/zamowienia/{zid}", response_class=HTMLResponse)
def order_view(zid: int, request: Request, db: Session = Depends(get_db)):
    z = _get_order(db, request, zid)
    return render(request, db, "order_view.html", z=z, STATUSES=ost.visible(db, z.company_id, z.status, kind="order"),
                  products_json=_products_json(db, z.company_id),
                  pay=online_pay.view_info(db, auth.base_url(request), order=z))


@app.post("/zamowienia/{zid}/pozycje")
async def order_items_save(zid: int, request: Request, db: Session = Depends(get_db)):
    z = _get_order(db, request, zid)
    return await _inline_items_save(request, db, z, orders.set_items, orders.save, f"/zamowienia/{z.id}",
                                    "order.items", "order", f"Zamówienie {z.number}")


@app.get("/zamowienia/{zid}/edytuj", response_class=HTMLResponse)
def order_edit(zid: int, request: Request, db: Session = Depends(get_db)):
    return _order_form(request, db, _get_order(db, request, zid))


@app.post("/zamowienia/{zid}/edytuj")
async def order_update(zid: int, request: Request, db: Session = Depends(get_db)):
    return await _order_save(request, db, _get_order(db, request, zid))


@app.post("/zamowienia/{zid}/status")
async def order_status(zid: int, request: Request, db: Session = Depends(get_db)):
    z = _get_order(db, request, zid)
    form = await request.form()
    try:
        orders.set_status(z, form.get("status") or "")
    except ValueError as e:
        flash(request, str(e))
        return redirect(f"/zamowienia/{z.id}")
    audit(db, web_actor(request), "order.status", f"{z.number}: status {z.status_label}",
          company_id=z.company_id, entity="order", entity_id=z.id)
    db.commit()
    back = form.get("back") or ""
    if _row_back_ok(back, "/zamowienia"):
        return redirect(back)
    flash(request, f"Status zamówienia: {z.status_label}.")
    return redirect(f"/zamowienia/{z.id}")


@app.post("/zamowienia/{zid}/tytul")
async def order_title(zid: int, request: Request, db: Session = Depends(get_db)):
    z = _get_order(db, request, zid)
    form = await request.form()
    title = (form.get("title") or "").strip()[:300]
    if title != z.title:
        z.title = title
        db.commit()
    back = form.get("back") or "/zamowienia"
    return redirect(back if _row_back_ok(back, "/zamowienia") else "/zamowienia")


@app.post("/zamowienia/{zid}/faktura")
def order_to_invoice(zid: int, request: Request, db: Session = Depends(get_db)):
    z = _get_order(db, request, zid)
    try:
        inv = orders.to_invoice(db, web_actor(request), z)
    except ValueError as e:
        db.rollback()
        flash(request, str(e))
        return redirect(f"/zamowienia/{z.id}")
    flash(request, f"Utworzono szkic faktury z zamówienia {z.number}. Sprawdź i wystaw.")
    return redirect(f"/faktury/{inv.id}/edytuj")


@app.post("/zamowienia/{zid}/wz")
def order_to_wz(zid: int, request: Request, db: Session = Depends(get_db)):
    z = _get_order(db, request, zid)
    try:
        d = orders.to_wz(db, z)
    except ValueError as e:
        db.rollback()
        flash(request, str(e))
        return redirect(f"/zamowienia/{z.id}")
    flash(request, f"Utworzono szkic {d.kind.upper()} z zamówienia {z.number}. Sprawdź i wystaw.")
    return redirect(f"/wz/{d.id}/edytuj")


@app.post("/zamowienia/{zid}/usun")
def order_delete(zid: int, request: Request, db: Session = Depends(get_db)):
    z = _get_order(db, request, zid)
    if z.invoice_id or z.delivery_id:
        flash(request, "Z tego zamówienia jest już faktura albo WZ. Zmień jego status (np. anulowane), zamiast usuwać.")
        return redirect(f"/zamowienia/{z.id}")
    audit(db, web_actor(request), "order.delete", f"Usunięto zamówienie {z.number}", company_id=z.company_id,
          entity="order", entity_id=z.id)
    db.delete(z)
    db.commit()
    flash(request, f"Usunięto zamówienie {z.number}.")
    return redirect("/zamowienia")


# ---------------------------------------------------------------- polaczenia

CALL_SORT = {
    "kiedy": scol("Kiedy", PhoneCall.started_at, desc=True),
    "klient": scol("Klient", stext(Contractor.name)),
    "numer": scol("Numer", PhoneCall.phone),
    "czas": scol("Czas", PhoneCall.seconds, desc=True),
    "kto": scol("Kto", stext(PhoneCall.user_label)),
}


@app.get("/polaczenia", response_class=HTMLResponse)
def call_list(request: Request, q: str = "", kierunek: str = "", wynik: str = "", db: Session = Depends(get_db)):
    company = current_company(request, db)
    stmt = (select(PhoneCall).outerjoin(Contractor, PhoneCall.contractor_id == Contractor.id)
            .where(PhoneCall.company_id == company.id))
    if kierunek in CALL_DIRECTIONS:
        stmt = stmt.where(PhoneCall.direction == kierunek)
    if wynik in CALL_STATUSES:
        stmt = stmt.where(PhoneCall.status == wynik)
    if q:
        key = calls.digits(q)
        stmt = stmt.where(or_(
            search.match(q, Contractor.name, Contractor.short_name, PhoneCall.note, PhoneCall.user_label),
            *( [PhoneCall.phone.like(f"%{key[-6:]}%")] if len(key) >= 6 else [])))
    sorter = sorting.resolve(request, db, "polaczenia", CALL_SORT, "-kiedy", PhoneCall.id)
    rows = db.scalars(sorter.apply(stmt).limit(300)).all()
    return render(request, db, "call_list.html", sorter=sorter, rows=rows, q=q, kierunek=kierunek, wynik=wynik,
                  DIRECTIONS=CALL_DIRECTIONS, CALL_DIRECTIONS=CALL_DIRECTIONS, CALL_STATUSES=CALL_STATUSES, contractors=_contractors(db, company.id),
                  now=clock.now_local())


@app.post("/polaczenia/nowe")
async def call_add(request: Request, db: Session = Depends(get_db)):
    """Notatka z rozmowy (reczny wpis), z listy polaczen albo z karty klienta."""
    company = current_company(request, db)
    form = await request.form()
    cid = form.get("contractor_id") or ""
    contractor = _own(db, request, Contractor, int(cid)) if cid.isdigit() else None
    try:
        started = dt.datetime.fromisoformat(form["started_at"]) if form.get("started_at") else None
    except ValueError:
        started = None
    try:
        minutes = float((form.get("minutes") or "0").replace(",", "."))
    except ValueError:
        minutes = 0
    back = form.get("back") or "/polaczenia"
    try:
        c = calls.add(db, company.id, direction=form.get("direction") or "out", phone=form.get("phone") or "",
                      note=form.get("note") or "", status=form.get("status") or "answered", started_at=started,
                      seconds=int(minutes * 60), user_label=str(request.session.get("user", ""))[:100],
                      contractor_id=contractor.id if contractor else None)
    except ValueError as e:
        flash(request, str(e))
        return redirect(back if back.startswith(("/polaczenia", "/kontrahenci")) else "/polaczenia")
    db.flush()
    audit(db, web_actor(request), "call.add", f"Notatka z rozmowy ({c.direction_label})", company_id=company.id,
          entity="call", entity_id=c.id)
    db.commit()
    flash(request, "Zapisano rozmowę." + ("" if c.contractor_id else " Nie znalazłem klienta po numerze, możesz go wskazać."))
    return redirect(back if back.startswith(("/polaczenia", "/kontrahenci")) else "/polaczenia")


@app.post("/polaczenia/{call_id}")
async def call_update(call_id: int, request: Request, db: Session = Depends(get_db)):
    """Notatka i klient przy polaczeniu (prosto z listy)."""
    c = db.get(PhoneCall, call_id)
    if c is None or c.company_id != current_company(request, db).id:
        raise HTTPException(404)
    form = await request.form()
    if "note" in form:
        c.note = (form.get("note") or "").strip()
    if "contractor_id" in form:
        cid = form.get("contractor_id") or ""
        contractor = _own(db, request, Contractor, int(cid)) if cid.isdigit() else None
        c.contractor_id = contractor.id if contractor else None
    if "done" in form:
        c.done = form.get("done") == "1"
    db.commit()
    back = form.get("back") or "/polaczenia"
    return redirect(back if back.startswith(("/polaczenia", "/kontrahenci")) else "/polaczenia")


@app.post("/polaczenia/{call_id}/usun")
def call_delete(call_id: int, request: Request, db: Session = Depends(get_db)):
    c = db.get(PhoneCall, call_id)
    if c is None or c.company_id != current_company(request, db).id:
        raise HTTPException(404)
    db.delete(c)
    db.commit()
    flash(request, "Usunięto wpis.")
    return redirect("/polaczenia")


# ---------------------------------------------------------------- import z Firmao

IMPORT_HOME = "/ustawienia/import"
IMPORT_FIRMAO = "/ustawienia/import/firmao"
IMPORT_IFIRMA = "/ustawienia/import/ifirma"
# Przeniesienie danych z innych programow (Ustawienia -> Przeniesienie danych). Tylko w jedna strone: w starym
# programie niczego nie zmieniamy. Kolejny program = kolejny wpis tutaj i jego strona z instrukcja.
IMPORT_SOURCES = (
    {"key": "ifirma", "name": "iFirma", "url": IMPORT_IFIRMA,
     "what": "Faktury sprzedaży z płatnościami i terminami, kontrahenci z pełnymi danymi, pozycje faktur z KSeF.",
     "how": "Wklejasz klucz z iFirma. Około 2 minut pracy, resztę robi Sygnavo."},
    {"key": "firmao", "name": "Firmao", "url": IMPORT_FIRMAO,
     "what": "Faktury sprzedaży i kosztów z pozycjami i płatnościami, oferty, zamówienia, WZ i PZ, umowy, klienci, "
             "osoby kontaktowe, produkty, notatki i zadania.",
     "how": "Wpisujesz dane dostępu do API Firmao. Około 3 minut pracy, resztę robi Sygnavo."},
)


@app.get(IMPORT_HOME, response_class=HTMLResponse)
def import_home(request: Request, db: Session = Depends(get_db)):
    cid = current_company(request, db).id
    state = {s["key"]: migracje.latest(db, cid, s["key"]) for s in IMPORT_SOURCES}
    return render(request, db, "import_home.html", sources=IMPORT_SOURCES, state=state)


@app.get(IMPORT_IFIRMA, response_class=HTMLResponse)
def ifirma_import_page(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    m = migracje.latest(db, company.id, "ifirma")
    result = json.loads(m.result) if m is not None and m.result else {}
    return render(request, db, "import_ifirma.html", m=m, result=result, ksef_on=ksef.enabled(company),
                  default_from=dt.date(clock.today_local().year - 1, 1, 1), form=request.session.pop("ifirma_form", {}),
                  mig_error=request.session.pop("ifirma_error", ""))


@app.post(IMPORT_IFIRMA)
async def ifirma_import_start(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    company = current_company(request, db)
    login, key = str(form.get("login") or ""), str(form.get("key") or "")
    try:
        try:
            date_from = dt.date.fromisoformat(str(form.get("date_from") or ""))
        except ValueError:
            raise ValueError("Wybierz datę „Od dnia”.") from None
        migracje.start_ifirma(db, company, login, key, date_from, web_actor(request))
    except ValueError as e:
        db.rollback()
        request.session["ifirma_error"] = str(e)
        request.session["ifirma_form"] = {"login": login, "date_from": str(form.get("date_from") or "")}
    return redirect(IMPORT_IFIRMA)


@app.get("/import")
@app.get("/import/firmao")
def import_old_address(request: Request):
    # Dawne adresy (menu "Import z Firmao" przed 5.12.2026): import jest teraz w Ustawieniach.
    return redirect(IMPORT_FIRMAO if request.url.path == "/import/firmao" else IMPORT_HOME)


@app.get(IMPORT_FIRMAO, response_class=HTMLResponse)
def firmao_import_page(request: Request, db: Session = Depends(get_db)):
    cid = current_company(request, db).id
    counts = {"contractors": db.scalar(select(func.count(Contractor.id)).where(Contractor.company_id == cid)),
              "contractors_firmao": db.scalar(select(func.count(Contractor.id)).where(
                  Contractor.company_id == cid, Contractor.source_ref.like("firmao:%"))),
              "products": db.scalar(select(func.count(Product.id)).where(Product.company_id == cid)),
              "contacts": db.scalar(select(func.count(Contact.id)).where(Contact.company_id == cid)),
              "products_firmao": db.scalar(select(func.count(Product.id)).where(
                  Product.company_id == cid, Product.source_ref.like("firmao:%")))}
    m = migracje.latest(db, cid, "firmao")
    return render(request, db, "firmao_import.html", counts=counts, result=request.session.pop("firmao_result", None),
                  m=m, mresult=json.loads(m.result) if m is not None and m.result else {},
                  names=migracje.NAMES, form=request.session.pop("firmao_form", {}),
                  mig_error=request.session.pop("firmao_error", ""))


@app.post(IMPORT_FIRMAO + "/api")
async def firmao_api_start(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    org, login = str(form.get("org") or ""), str(form.get("login") or "")
    try:
        migracje.start_firmao(db, current_company(request, db), org, login, str(form.get("password") or ""),
                              web_actor(request))
    except ValueError as e:
        db.rollback()
        request.session["firmao_error"] = str(e)
        request.session["firmao_form"] = {"org": org, "login": login}
    return redirect(IMPORT_FIRMAO)


@app.post(IMPORT_FIRMAO)
@app.post("/import/firmao")  # dawny adres formularza (otwarte karty sprzed przeniesienia)
async def firmao_import_run(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    result = {}
    try:
        for field, label, fn in (("customers", "Klienci", firmao_import.import_customers),
                                 ("products", "Produkty", firmao_import.import_products),
                                 ("contacts", "Osoby kontaktowe", firmao_import.import_contacts)):
            f = form.get(field)
            if not getattr(f, "filename", None):
                continue
            rows = firmao_import.load(await f.read())
            result[label] = fn(db, rows, current_company(request, db).id)
        if not result:
            raise ValueError("Wybierz co najmniej jeden plik.")
        audit(db, web_actor(request), "import.firmao",
              "Import z Firmao: " + "; ".join(f"{k}: +{v['added']} nowych, {v['updated']} zaktualizowanych"
                                              for k, v in result.items()))
        db.commit()
    except ValueError as e:
        db.rollback()
        flash(request, str(e))
        return redirect(IMPORT_FIRMAO)
    request.session["firmao_result"] = result
    return redirect(IMPORT_FIRMAO)


# ---------------------------------------------------------------- aplikacja na telefon (PWA)

@app.get("/sw.js")
def service_worker():
    # Service worker: pozwala zainstalowac Sygnavo jako aplikacje i odbiera powiadomienia push; niczego nie
    # zapisuje offline (dane firmy nie zostaja w pamieci telefonu). Kod w app/static/sw.js.
    js = (HERE / "static" / "sw.js").read_text(encoding="utf-8")
    return Response(js, media_type="application/javascript", headers={"Cache-Control": "no-cache"})


# ---------------------------------------------------------------- Raporty (sprzedaz i koszty dla ksiegowej)


@app.get("/raporty")
def reports_index():
    return redirect("/raporty/sprzedaz")


def _report(request: Request, db: Session, kind: str, od: str | None, do: str | None, wg: str, zakres: str, fmt: str):
    company = current_company(request, db)
    start, end = reports.parse_period(od, do)
    if kind == "sprzedaz":
        basis = wg if wg in reports.DATE_BASIS else "issue"
        rep = reports.sales(db, company.id, start, end, basis)
        title, partial = "Raport sprzedaży", "_report_sales.html"
        subtitle = f"Wg: {reports.DATE_BASIS[basis]}. Bez proform i szkiców."
        extra = f"&wg={basis}" if basis != "issue" else ""
    else:
        scope = zakres if zakres in reports.COST_SCOPES else "all"
        rep = reports.costs(db, company.id, start, end, scope)
        title, partial = "Raport kosztów", "_report_costs.html"
        subtitle = f"Faktury kosztowe: {reports.COST_SCOPES[scope]}, wg daty wystawienia. Bez odrzuconych."
        extra = f"&zakres={scope}" if scope != "all" else ""
    q = f"?od={start}&do={end}{extra}"
    fname = f"raport-{kind}-{company.short_name}-{start}-{end}".replace(" ", "_")
    fname = "".join(ch if ch.isascii() and (ch.isalnum() or ch in "-_") else "_" for ch in fname)
    if fmt == "csv":
        data = reports.sales_csv(rep) if kind == "sprzedaz" else reports.costs_csv(rep)
        return Response(data, media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{fname}.csv"'})
    ctx = dict(rep=rep, title=title, subtitle=subtitle, partial=partial, company=company, now=clock.now_local(),
               pdf_url=f"/raporty/{kind}/pdf{q}", back_url=f"/raporty/{kind}{q}")
    if fmt in ("druk", "pdf"):
        html = templates.get_template("report_doc.html").render(**ctx, for_pdf=fmt == "pdf", link=False)
        if fmt == "druk":
            return HTMLResponse(html)
        from weasyprint import HTML

        pdf_bytes = HTML(string=html, base_url=str(HERE)).write_pdf()
        return Response(pdf_bytes, media_type="application/pdf",
                        headers={"Content-Disposition": f'inline; filename="{fname}.pdf"'})
    return render(request, db, "report.html", **ctx, kind=kind, link=True, presets=reports.presets(clock.today_local()),
                  BASIS=reports.DATE_BASIS, SCOPES=reports.COST_SCOPES, doc_url=f"/raporty/{kind}/druk{q}",
                  csv_url=f"/raporty/{kind}/csv{q}")


@app.get("/raporty/{kind}", response_class=HTMLResponse)
def report_page(kind: str, request: Request, od: str | None = None, do: str | None = None, wg: str = "",
                zakres: str = "", db: Session = Depends(get_db)):
    if kind not in ("sprzedaz", "koszty"):
        raise HTTPException(404)
    return _report(request, db, kind, od, do, wg, zakres, "html")


@app.get("/raporty/{kind}/{fmt}")
def report_export(kind: str, fmt: str, request: Request, od: str | None = None, do: str | None = None, wg: str = "",
                  zakres: str = "", db: Session = Depends(get_db)):
    if kind not in ("sprzedaz", "koszty") or fmt not in ("druk", "pdf", "csv"):
        raise HTTPException(404)
    return _report(request, db, kind, od, do, wg, zakres, fmt)


# ---------------------------------------------------------------- Koszty (faktury z KSeF)

# Foldery kosztow: klucz w adresie -> (etykieta, warunek). Brak parametru = Do weryfikacji (tu trafiaja nowe).
PURCHASE_FOLDERS = {
    "all": "Wszystkie",  # domyslny widok (wlasciciel 2.12.2026: zweryfikowane maja byc dalej widoczne)
    "new": "Do weryfikacji",
    "accepted": "Zweryfikowane",
    "nieoplacone": "Nieopłacone",
    "rejected": "Odrzucone",
}
PURCHASE_FILE_MAX = 25 * 1024 * 1024


def _get_purchase(db: Session, request: Request, pid: int) -> PurchaseInvoice:
    p = db.get(PurchaseInvoice, pid)
    if p is None or p.company_id != current_company(request, db).id:
        raise HTTPException(404)
    return p


def _purchase_folder_cond(folder: str):
    if folder in PURCHASE_STATUSES:
        return PurchaseInvoice.status == folder
    if folder == "nieoplacone":
        return and_(PurchaseInvoice.paid_at.is_(None), PurchaseInvoice.status != "rejected")
    return None


PURCHASE_SORT = {
    "data": scol("Data faktury", PurchaseInvoice.issue_date, desc=True),
    "sprzedawca": scol("Sprzedawca", stext(PurchaseInvoice.seller_name)),
    "termin": scol("Termin", PurchaseInvoice.due_date, desc=True),
    "netto": scol("Netto", PurchaseInvoice.net, desc=True),
    "vat": scol("VAT", PurchaseInvoice.vat, desc=True),
    "brutto": scol("Brutto", PurchaseInvoice.gross, desc=True),
}


@app.get("/koszty", response_class=HTMLResponse)
def purchases_list(request: Request, status: str | None = None, q: str = "", ile: int = 300,
                   db: Session = Depends(get_db)):
    company = current_company(request, db)
    folder = "all" if status is None else (status if status in PURCHASE_FOLDERS else "all")
    base = select(PurchaseInvoice).where(PurchaseInvoice.company_id == company.id)
    stmt = base
    cond = _purchase_folder_cond(folder)
    if cond is not None:
        stmt = stmt.where(cond)
    if q:
        stmt = stmt.where(search.match(q, PurchaseInvoice.invoice_number, PurchaseInvoice.seller_name,
                                       PurchaseInvoice.ksef_number, nip_cols=(PurchaseInvoice.seller_nip,)))
    limit = min(max(ile, 300), 20000)  # "Pokaż więcej" dokłada po 300 (wlasciciel 2.12.2026: nic nie moze cicho znikac)
    sorter = sorting.resolve(request, db, "koszty:nowe" if folder == "new" else "koszty",
                             PURCHASE_SORT, "data" if folder == "new" else "-data", PurchaseInvoice.id)
    rows = db.scalars(sorter.apply(stmt.options(selectinload(PurchaseInvoice.files).defer(PurchaseFile.blob)))
                      .limit(limit)).all()
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    counts = {}
    for key in PURCHASE_FOLDERS:
        c = _purchase_folder_cond(key)
        cstmt = select(func.count()).select_from(PurchaseInvoice).where(PurchaseInvoice.company_id == company.id)
        counts[key] = db.scalar(cstmt.where(c) if c is not None else cstmt)
    unpaid = db.scalars(base.where(_purchase_folder_cond("nieoplacone"))).all()
    return render(request, db, "purchases.html", sorter=sorter, rows=rows, folder=folder, q=q, FOLDERS=PURCHASE_FOLDERS,
                  total=total, limit=limit,
                  counts=counts, unpaid_sum=sum((p.gross for p in unpaid if p.currency == "PLN"), Decimal("0")),
                  ksef_on=ksef.enabled(company), today=clock.today_local(), ocr_on=koszty_ai.available(db, request))


@app.post("/koszty/pobierz")
async def purchases_fetch(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    form = await request.form()
    since = _parse_day(form.get("since") or "")  # dd.mm.rrrr z kalendarza Sygnavo albo rrrr-mm-dd
    try:
        n = purchases.fetch(db, web_actor(request), company, since=since)
        flash(request, f"Pobrano z KSeF {n} nowych faktur kosztowych." if n else "Brak nowych faktur kosztowych w KSeF.")
    except ServiceError as e:
        flash(request, str(e))
    return redirect("/koszty")


async def _purchase_add_files(db: Session, request: Request, p: PurchaseInvoice, files) -> tuple[int, list[str], list[str]]:
    """Dodaje pliki do kosztu; zwraca (dodane, pominiete puste/za duze, pominiete z braku miejsca w planie)."""
    added, skipped, full = 0, [], []
    space = quota.room(db, p.company_id)
    for f in files:
        if not getattr(f, "filename", None):
            continue
        raw = await f.read()
        name = os.path.basename(f.filename.replace("\\", "/"))[:200]
        if not raw or len(raw) > PURCHASE_FILE_MAX:
            skipped.append(name)
            continue
        if space is not None and len(raw) > space:
            full.append(name)
            continue
        if space is not None:
            space -= len(raw)
        ctype = (f.content_type or "").split(";")[0].strip().lower()[:100] or "application/octet-stream"
        if raw[:4] == b"%PDF":
            ctype = "application/pdf"
        p.files.append(PurchaseFile(company_id=p.company_id, filename=name, content_type=ctype, size=len(raw), data=raw,
                                    added_by=str(request.session.get("user", ""))[:60]))
        added += 1
    return added, skipped, full


def _form_date(v) -> dt.date | None:
    try:
        return dt.date.fromisoformat(v) if v else None
    except ValueError:
        return None


@app.get("/koszty/nowa", response_class=HTMLResponse)
def purchase_new_form(request: Request, db: Session = Depends(get_db)):
    return render(request, db, "purchase_form.html", today_iso=clock.today_local().isoformat(), v={}, error="",
                  ocr_on=koszty_ai.available(db, request))


@app.post("/koszty/nowa")
async def purchase_new(request: Request, db: Session = Depends(get_db)):
    """Koszt spoza KSeF (paragon, faktura papierowa, zagraniczna): dane recznie + skan. Trafia do weryfikacji."""
    import uuid

    company = current_company(request, db)
    form = await request.form()
    v, net, vat, gross, error = _purchase_form_values(form)
    if error:
        return render(request, db, "purchase_form.html", today_iso=clock.today_local().isoformat(), v=v, error=error,
                      ocr_on=koszty_ai.available(db, request))
    nip = "".join(ch for ch in v["seller_nip"] if ch.isalnum())[:20]
    contractor = db.scalar(select(Contractor).where(Contractor.company_id == company.id, Contractor.nip == nip)
                           .limit(1)) if nip else None
    p = PurchaseInvoice(company_id=company.id, ksef_env="", ksef_number=f"RECZNA-{uuid.uuid4().hex[:16]}",
                        invoice_number=v["invoice_number"][:256], invoice_type="Vat", issue_date=_form_date(v["issue_date"]),
                        seller_nip=nip, seller_name=v["seller_name"][:512], contractor_id=contractor.id if contractor else None,
                        net=net, vat=vat, gross=gross, currency=(v["currency"] or "PLN").upper()[:3],
                        due_date=_form_date(v["due_date"]), bank_account=v["bank_account"].replace(" ", "")[:40],
                        xml="", status="new", notes=v["notes"])
    db.add(p)
    added, skipped, full = await _purchase_add_files(db, request, p, form.getlist("files"))
    db.flush()
    audit(db, web_actor(request), "purchase.create",
          f"Koszt dodany ręcznie {p.invoice_number} od {p.seller_name[:80]} ({calc.format_money(p.gross)} {p.currency}), pliki: {added}",
          company_id=p.company_id, entity="purchase", entity_id=p.id)
    db.commit()
    msg = "Dodano koszt. Jest w folderze Do weryfikacji."
    if skipped:
        msg += " Pominięte pliki (puste albo ponad 25 MB): " + ", ".join(skipped)
    if full:
        msg += " " + quota.FULL_MSG.format(names=", ".join(full))
    flash(request, msg)
    return redirect(f"/koszty/{p.id}")


def _purchase_form_values(form):
    """Pola recznie dodanego kosztu: (wartosci tekstowe, netto, VAT, brutto, blad)."""
    v = {k: (form.get(k) or "").strip() for k in ("invoice_number", "seller_nip", "seller_name", "issue_date", "due_date",
                                                  "net", "vat", "gross", "bank_account", "notes", "currency")}
    try:
        net = calc.parse_decimal(v["net"], None)
        vat = calc.parse_decimal(v["vat"], None)
        gross = calc.parse_decimal(v["gross"], None)
    except ValueError:
        return v, None, None, None, "Niepoprawna kwota."
    if gross is None and net is not None:
        gross = net + (vat or Decimal("0"))
    if net is None and gross is not None:
        net = gross - (vat or Decimal("0"))
    vat = vat if vat is not None else ((gross or Decimal("0")) - (net or Decimal("0")))
    error = ""
    if not v["invoice_number"] or not v["seller_name"]:
        error = "Podaj numer faktury i sprzedawcę."
    elif gross is None:
        error = "Podaj kwotę brutto albo netto."
    elif not _form_date(v["issue_date"]):
        error = "Podaj datę wystawienia."
    return v, net, vat, gross, error


def _manual_purchase(p: PurchaseInvoice) -> bool:
    """Koszt dodany recznie (spoza KSeF): jego dane mozna poprawic. Faktury z KSeF sa dokumentem sprzedawcy."""
    return not p.xml and (p.ksef_number or "").startswith("RECZNA-")


@app.get("/koszty/{pid}/edytuj", response_class=HTMLResponse)
def purchase_edit_form(pid: int, request: Request, db: Session = Depends(get_db)):
    p = _get_purchase(db, request, pid)
    if not _manual_purchase(p):
        flash(request, "Faktury z KSeF nie można zmieniać: to dokument sprzedawcy. Możesz dopisać uwagi.")
        return redirect(f"/koszty/{p.id}")
    m = lambda x: calc.format_money(x) if x is not None else ""  # noqa: E731
    v = dict(invoice_number=p.invoice_number, seller_nip=p.seller_nip, seller_name=p.seller_name,
             issue_date=p.issue_date.isoformat() if p.issue_date else "", due_date=p.due_date.isoformat() if p.due_date else "",
             net=m(p.net), vat=m(p.vat), gross=m(p.gross), bank_account=p.bank_account, notes=p.notes, currency=p.currency)
    return render(request, db, "purchase_form.html", today_iso=clock.today_local().isoformat(), v=v, error="", pi=p)


@app.post("/koszty/{pid}/edytuj")
async def purchase_edit(pid: int, request: Request, db: Session = Depends(get_db)):
    p = _get_purchase(db, request, pid)
    if not _manual_purchase(p):
        raise HTTPException(409, "Faktury z KSeF nie można zmieniać.")
    form = await request.form()
    v, net, vat, gross, error = _purchase_form_values(form)
    if error:
        return render(request, db, "purchase_form.html", today_iso=clock.today_local().isoformat(), v=v, error=error, pi=p)
    nip = "".join(ch for ch in v["seller_nip"] if ch.isalnum())[:20]
    account = v["bank_account"].replace(" ", "")[:40]
    if nip != p.seller_nip:
        c = db.scalar(select(Contractor).where(Contractor.company_id == p.company_id, Contractor.nip == nip)
                      .limit(1)) if nip else None
        p.contractor_id = c.id if c else None
    if nip != p.seller_nip or account != p.bank_account:  # biala liste trzeba sprawdzic od nowa
        p.wl_status, p.wl_checked_at, p.wl_request_id = "", None, ""
    p.invoice_number, p.seller_nip, p.seller_name = v["invoice_number"][:256], nip, v["seller_name"][:512]
    p.issue_date, p.due_date = _form_date(v["issue_date"]), _form_date(v["due_date"])
    p.net, p.vat, p.gross = net, vat, gross
    p.currency = (v["currency"] or "PLN").upper()[:3]
    p.bank_account = account
    p.notes = v["notes"]
    audit(db, web_actor(request), "purchase.edit",
          f"Zmieniono koszt {p.invoice_number} od {p.seller_name[:80]} ({calc.format_money(p.gross)} {p.currency})",
          company_id=p.company_id, entity="purchase", entity_id=p.id)
    db.commit()
    flash(request, f"Zapisano zmiany w koszcie {p.invoice_number}.")
    return redirect(f"/koszty/{p.id}")


def _next_to_verify(db: Session, p: PurchaseInvoice) -> PurchaseInvoice | None:
    """Nastepna faktura w folderze Do weryfikacji (najstarsza), zeby weryfikowac jedna po drugiej."""
    return db.scalar(select(PurchaseInvoice).where(PurchaseInvoice.company_id == p.company_id,
                                                   PurchaseInvoice.status == "new", PurchaseInvoice.id != p.id)
                     .order_by(PurchaseInvoice.issue_date.asc(), PurchaseInvoice.id.asc()).limit(1))


@app.get("/koszty/{pid}", response_class=HTMLResponse)
def purchase_view(pid: int, request: Request, db: Session = Depends(get_db)):
    p = _get_purchase(db, request, pid)
    try:
        data = ksef_incoming.parse(p.xml) if p.xml else {}
    except Exception:  # noqa: BLE001
        data = {}
    files = db.scalars(select(PurchaseFile).options(defer(PurchaseFile.blob)).where(PurchaseFile.purchase_id == p.id)
                       .order_by(PurchaseFile.id)).all()
    nxt = _next_to_verify(db, p)
    waiting = db.scalar(select(func.count()).select_from(PurchaseInvoice).where(
        PurchaseInvoice.company_id == p.company_id, PurchaseInvoice.status == "new"))
    if not p.wl_checked_at and not p.paid_at and p.seller_nip and not nip_lookup.offline():
        nip_lookup.check_purchase(db, p)
    return render(request, db, "purchase_view.html", pi=p, data=data, files=files, next_pi=nxt, waiting=waiting,
                  wl_warning=nip_lookup.purchase_warning(p), WL_STATUSES=nip_lookup.WL_STATUSES,
                  wl_reg=nip_lookup.cached(db, p.seller_nip), fmt_account=nip_lookup.fmt_account,
                  STATUSES=PURCHASE_STATUSES, INLINE=_INLINE_TYPES, today_iso=clock.today_local().isoformat())


@app.post("/koszty/{pid}")
async def purchase_update(pid: int, request: Request, db: Session = Depends(get_db)):
    p = _get_purchase(db, request, pid)
    form = await request.form()
    action = form.get("action") or ""
    go_next = action == "accepted_next"
    if go_next:
        action = "accepted"
    if action in PURCHASE_STATUSES:
        p.status = action
        if action == "accepted":
            p.verified_at = clock.now_local()
            p.verified_by = str(request.session.get("user", ""))[:60]
        elif action == "new":
            p.verified_at, p.verified_by = None, ""
    if action == "paid":
        p.paid_at = _parse_day(form.get("paid_at") or "") or clock.today_local()
        if not nip_lookup.offline():  # sprawdzenie z dnia zaplaty (dowod: identyfikator zapytania MF)
            nip_lookup.check_purchase(db, p)
    elif action == "unpaid":
        p.paid_at = None
    if "notes" in form:
        p.notes = (form.get("notes") or "").strip()
    audit(db, web_actor(request), "purchase.update",
          f"Koszt {p.invoice_number} od {p.seller_name[:80]}: {p.status_label}{', zapłacona' if p.paid_at else ''}",
          company_id=p.company_id, entity="purchase", entity_id=p.id)
    db.commit()
    if request.headers.get("x-requested-with") == "fetch":  # okno podgladu na liscie: zmiana na miejscu, bez przeladowania
        return JSONResponse({"ok": True, "id": p.id, "status": p.status, "label": p.status_label,
                             "number": p.invoice_number or p.ksef_number})
    back = form.get("back") or ""
    if back.startswith("/koszty") and not back.startswith("//") and action in ("accepted", "rejected") and not go_next:
        flash(request, f"{p.invoice_number or p.ksef_number}: {'zweryfikowana' if action == 'accepted' else 'odrzucona'}.")
        return redirect(back)  # podglad z listy kosztow: zostajemy na liscie
    if go_next:
        nxt = _next_to_verify(db, p)
        flash(request, "Zweryfikowano." + ("" if nxt else " To była ostatnia faktura do weryfikacji."))
        return redirect(f"/koszty/{nxt.id}" if nxt else "/koszty?status=accepted")
    warning = nip_lookup.purchase_warning(p) if action == "paid" else ""
    done = {"accepted": "zweryfikowana", "rejected": "odrzucona", "new": "wróciła do weryfikacji"}.get(action)
    msg = f"Faktura {p.invoice_number or p.ksef_number} {done}." if done else "Zapisano."
    flash(request, f"{msg} Uwaga: {warning}" if warning else msg)
    return redirect(f"/koszty/{p.id}")


@app.post("/koszty/{pid}/biala-lista")
def purchase_registry_check(pid: int, request: Request, db: Session = Depends(get_db)):
    """Sprawdz teraz konto sprzedawcy na bialej liscie VAT (np. tuz przed przelewem)."""
    p = _get_purchase(db, request, pid)
    status = nip_lookup.check_purchase(db, p)
    audit(db, web_actor(request), "purchase.whitelist", f"Koszt {p.invoice_number}: biała lista: "
          f"{nip_lookup.WL_STATUSES.get(status, 'brak konta na fakturze')}{' (' + p.wl_request_id + ')' if p.wl_request_id else ''}",
          company_id=p.company_id, entity="purchase", entity_id=p.id)
    db.commit()
    flash(request, "Biała lista VAT: " + nip_lookup.WL_STATUSES.get(status, "brak polskiego konta na fakturze, sprawdzono tylko status VAT"))
    return redirect(f"/koszty/{p.id}")


@app.post("/koszty/{pid}/zaplacona")
async def purchase_toggle_paid(pid: int, request: Request, db: Session = Depends(get_db)):
    """Reczne odhaczenie zaplaty z listy kosztow (np. zaplacone prywatnie, bank tego nie pokaze)."""
    p = _get_purchase(db, request, pid)
    form = await request.form()
    p.paid_at = clock.today_local() if form.get("paid") == "1" else None
    if p.paid_at and not nip_lookup.offline():
        nip_lookup.check_purchase(db, p)
        if nip_lookup.purchase_warning(p):
            flash(request, f"{p.invoice_number}: {nip_lookup.purchase_warning(p)}")
    audit(db, web_actor(request), "purchase.update",
          f"Koszt {p.invoice_number} od {p.seller_name[:80]}: {'zapłacona (ręcznie)' if p.paid_at else 'cofnięto zapłatę'}",
          company_id=p.company_id, entity="purchase", entity_id=p.id)
    db.commit()
    back = form.get("back") or "/koszty"
    return redirect(back if back.startswith("/koszty") else "/koszty")


@app.get("/koszty/{pid}/xml")
def purchase_xml(pid: int, request: Request, db: Session = Depends(get_db)):
    p = _get_purchase(db, request, pid)
    if not p.xml:
        raise HTTPException(404, "Ta faktura nie ma pliku XML z KSeF.")
    return Response(p.xml.encode("utf-8"), media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="{p.ksef_number}.xml"'})


def _purchase_preview_html(p: PurchaseInvoice, for_pdf: bool = False) -> str:
    try:
        data = ksef_incoming.parse(p.xml) if p.xml else {}
    except Exception:  # noqa: BLE001
        data = {}
    return templates.get_template("purchase_preview.html").render(pi=p, data=data, for_pdf=for_pdf)


# Podglady kosztow pokazujemy w ramce na stronach Sygnavo (karta kosztu, okno weryfikacji z listy). Domyslne
# X-Frame-Options: DENY (middleware) blokowalo je i ramka byla pusta (2.12.2026); tylko te adresy: ta sama domena.
FRAME_SELF = {"X-Frame-Options": "SAMEORIGIN", "Content-Security-Policy": "frame-ancestors 'self'"}


@app.get("/koszty/{pid}/podglad", response_class=HTMLResponse)
def purchase_preview(pid: int, request: Request, db: Session = Depends(get_db)):
    """Czytelny podglad faktury z KSeF (wizualizacja XML FA(2)/FA(3)), do weryfikacji i druku."""
    p = _get_purchase(db, request, pid)
    if not p.xml:
        raise HTTPException(404, "Ta faktura nie ma danych z KSeF.")
    return HTMLResponse(_purchase_preview_html(p), headers=FRAME_SELF)


@app.get("/koszty/{pid}/podglad.pdf")
def purchase_preview_pdf(pid: int, request: Request, db: Session = Depends(get_db)):
    from weasyprint import HTML

    p = _get_purchase(db, request, pid)
    if not p.xml:
        raise HTTPException(404, "Ta faktura nie ma danych z KSeF.")
    data = HTML(string=_purchase_preview_html(p, for_pdf=True), base_url=str(Path(__file__).parent)).write_pdf()
    name = (p.invoice_number or p.ksef_number).replace("/", "-")
    safe = "".join(ch if ch.isascii() and ch.isprintable() and ch not in '"\\' else "_" for ch in name) or "koszt"
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{safe}.pdf"', **FRAME_SELF})


@app.post("/koszty/{pid}/pliki")
async def purchase_file_add(pid: int, request: Request, db: Session = Depends(get_db)):
    p = _get_purchase(db, request, pid)
    form = await request.form()
    added, skipped, full = await _purchase_add_files(db, request, p, form.getlist("files"))
    if added:
        audit(db, web_actor(request), "purchase.file_add", f"Koszt {p.invoice_number}: dodano załącznik(i): {added}",
              company_id=p.company_id, entity="purchase", entity_id=p.id)
        db.commit()
    msg = f"Dodano załączników: {added}." if added else "Nie wybrano pliku."
    if skipped:
        msg += " Pominięte (puste albo ponad 25 MB): " + ", ".join(skipped)
    if full:
        msg += " " + quota.FULL_MSG.format(names=", ".join(full))
    flash(request, msg)
    return redirect(f"/koszty/{pid}")


def _purchase_file(db: Session, request: Request, pid: int, fid: int) -> PurchaseFile:
    p = _get_purchase(db, request, pid)
    f = db.get(PurchaseFile, fid)
    if f is None or f.purchase_id != p.id or f.company_id != p.company_id:
        raise HTTPException(404)
    return f


@app.get("/koszty/{pid}/pliki/{fid}")
def purchase_file_get(pid: int, fid: int, request: Request, pobierz: int = 0, db: Session = Depends(get_db)):
    f = _purchase_file(db, request, pid, fid)
    inline = f.content_type in _INLINE_TYPES and not pobierz
    ctype = f.content_type if f.content_type in _INLINE_TYPES else "application/octet-stream"
    safe = "".join(ch if ch.isascii() and ch.isprintable() and ch not in '"\\' else "_" for ch in f.filename) or "plik"
    disp = f"{'inline' if inline else 'attachment'}; filename=\"{safe}\"; filename*=UTF-8''{quote(f.filename)}"
    headers = {"Content-Disposition": disp, "X-Content-Type-Options": "nosniff", **FRAME_SELF}
    if ctype != "application/pdf":  # przegladarka nie pokaze PDF w ramce z "sandbox"; obrazki i reszta - tak
        headers["Content-Security-Policy"] = "sandbox; frame-ancestors 'self'"
    return Response(f.data, media_type=ctype, headers=headers)


@app.post("/koszty/{pid}/pliki/{fid}/usun")
def purchase_file_delete(pid: int, fid: int, request: Request, db: Session = Depends(get_db)):
    f = _purchase_file(db, request, pid, fid)
    audit(db, web_actor(request), "purchase.file_delete", f"Koszt: usunięto załącznik {f.filename}",
          company_id=f.company_id, entity="purchase", entity_id=pid)
    db.delete(f)
    db.commit()
    flash(request, "Załącznik usunięty.")
    return redirect(f"/koszty/{pid}")


@app.get("/nip/{nip}")
def nip_data(nip: str, request: Request, db: Session = Depends(get_db)):
    """Dane firmy po NIP (GUS + biala lista VAT) do uzupelnienia formularza (kontrahent, nabywca, firma)."""
    try:
        return JSONResponse(nip_lookup.lookup(nip, db))
    except nip_lookup.NipLookupError as e:
        return JSONResponse({"error": str(e)}, status_code=422)


# ---------------------------------------------------------------- Szablony maili

def _get_template(db: Session, request: Request, tid: int) -> EmailTemplate:
    t = db.get(EmailTemplate, tid)
    if t is None or t.company_id != current_company(request, db).id:
        raise HTTPException(404)
    return t


@app.get("/szablony", response_class=HTMLResponse)
def templates_list(request: Request, rodzaj: str = "", skrzynka: str = "", db: Session = Depends(get_db)):
    company = current_company(request, db)
    mail_templates.ensure_defaults(db, company)
    db.commit()
    accounts = _company_accounts(db, company.id)
    q = select(EmailTemplate).where(EmailTemplate.company_id == company.id, EmailTemplate.kind != "podpis")
    if rodzaj in TEMPLATE_KINDS_UI:
        q = q.where(EmailTemplate.kind == rodzaj)
    else:
        rodzaj = ""
    if skrzynka == "wspolne":
        q = q.where(EmailTemplate.account_id.is_(None))
    elif skrzynka.isdigit() and any(a.id == int(skrzynka) for a in accounts):
        q = q.where(EmailTemplate.account_id == int(skrzynka))
    else:
        skrzynka = ""
    order = {k: i for i, k in enumerate(TEMPLATE_KINDS)}
    rows = sorted(db.scalars(q).all(), key=lambda t: (order.get(t.kind, 99), t.account_id is not None,
                                                      not t.is_default, t.name.lower()))
    return render(request, db, "templates_list.html", rows=rows, KINDS=TEMPLATE_KINDS_UI, accounts=accounts,
                  rodzaj=rodzaj, skrzynka=skrzynka, mail_multi=len(accounts) > 1)


def _logo_uris(db: Session, company: Company) -> dict:
    """Loga do podgladu w edytorze jako podpisane adresy /logo/... (dawniej data: URI: to samo logo kilka razy
    w stronie, ok. 800 KB): "" = logo firmy, "<id skrzynki>" = logo marki skrzynki (albo firmy), "b<id marki>" = logo
    marki. Puste = brak logo."""
    def url(kind, obj):
        return f"/logo/{brands_mod.logo_token(kind, obj.id)}?v={len(obj.logo or b'')}" if obj is not None and obj.logo else ""
    out = {"": url("c", company)}
    marks = {b.id: b for b in db.scalars(select(brands_mod.CompanyBrand).where(brands_mod.CompanyBrand.company_id == company.id))}
    for bid, b in marks.items():
        out[f"b{bid}"] = url("b", b) or out[""]
    for a in _company_accounts(db, company.id):
        out[str(a.id)] = (url("b", a.brand) if a.brand is not None and a.brand.logo else "") or out[""]
    return out


@app.get("/logo/{token}")
def logo_public(token: str, db: Session = Depends(get_db)):
    """Logo firmy albo marki pod podpisanym adresem (podglad szablonu w odizolowanej ramce). Zmniejszone do 600 px."""
    m = re.fullmatch(r"([cb])(\d+)-[0-9a-f]{20}", token or "")
    if m is None or not hmac.compare_digest(token, brands_mod.logo_token(m.group(1), int(m.group(2)))):
        raise HTTPException(404)
    obj = db.get(Company if m.group(1) == "c" else brands_mod.CompanyBrand, int(m.group(2)))
    if obj is None or not obj.logo:
        raise HTTPException(404)
    data, ctype = brands_mod.mail_logo(obj.logo, obj.logo_type or "image/png")
    if ctype not in ("image/png", "image/jpeg", "image/gif", "image/webp"):
        raise HTTPException(404)  # np. SVG: bez skryptow z obcego pliku
    return Response(data, media_type=ctype, headers={"Cache-Control": "private, max-age=3600",
                                                      "X-Content-Type-Options": "nosniff"})


def _same_account(account_id):
    return EmailTemplate.account_id == account_id if account_id else EmailTemplate.account_id.is_(None)


def _template_form(request: Request, db: Session, t: EmailTemplate, error: str | None = None):
    company = current_company(request, db)
    sample = mail_templates.sample_context(company)
    kinds = TEMPLATE_KINDS_UI if t.kind != "podpis" else {"podpis": TEMPLATE_KINDS["podpis"]}  # stary podpis do przepisania
    accs = _company_accounts(db, company.id)
    return render(request, db, "template_form.html", t=t, KINDS=kinds, mail_default=_mail_default_id(db, request, company.id, accs),
                  PLACEHOLDERS=mail_templates.PLACEHOLDERS,
                  mail_accounts=_company_accounts(db, company.id),
                  presets_json=script_json({str(a.id) if a else "": [list(x) for x in mail_templates.footer_presets(company, a)]
                                            for a in [None, *_company_accounts(db, company.id)]}),
                  sample_json=script_json(sample), error=error, logos_json=script_json(_logo_uris(db, company)),
                  preview_subject=mail_templates.render_subject(t.subject, sample),
                  editor_html=mail_templates.body_html(t), pay_on=_pay_on(db, company),
                  pay_button_json=script_json(online_pay.pay_button_html(sample["link_platnosci"])),
                  footers_json=script_json({str(t.footer.id): mail_templates.body_html(t.footer)} if t.footer else {}))


def _pay_on(db: Session, company) -> bool:
    integ = online_pay.active(db, company)
    return bool(integ is not None and online_pay.for_clients(integ))


@app.get("/szablony/nowy", response_class=HTMLResponse)
def template_new(request: Request, rodzaj: str = "general", db: Session = Depends(get_db)):
    company = current_company(request, db)
    return _template_form(request, db, EmailTemplate(company_id=company.id, kind=rodzaj if rodzaj in TEMPLATE_KINDS_UI else "general",
                                                     name="", subject="", body="", is_default=False))


@app.get("/szablony/{tid}", response_class=HTMLResponse)
def template_edit(tid: int, request: Request, db: Session = Depends(get_db)):
    return _template_form(request, db, _get_template(db, request, tid))


async def _template_save(request: Request, db: Session, t: EmailTemplate):
    form = await request.form()
    t.name = (form.get("name") or "").strip()[:120]
    t.kind = ("podpis" if t.kind == "podpis" else form.get("kind") if form.get("kind") in TEMPLATE_KINDS_UI else "general")
    t.subject = (form.get("subject") or "").strip()[:300]
    raw = (form.get("body") or "").replace("\r\n", "\n").strip()
    if form.get("body_fmt") == "html":
        # Edytor Grafika / HTML: zapisujemy HTML (oczyszczony), a w body wersje tekstowa (dla tekstowej czesci maila).
        t.body_html = mail.clean_html(raw)
        t.body = mail.html_to_text(t.body_html)
    else:
        t.body, t.body_html = raw, ""
    if "brand_id" in form:
        b = brands_mod.own(db, t.company_id, form.get("brand_id"))
        t.brand_id = b.id if b else None
    if "account_id" in form:
        aid = form.get("account_id") or ""
        acc = db.get(MailAccount, int(aid)) if aid.isdigit() else None
        t.account_id = acc.id if acc is not None and acc.company_id == t.company_id else None
    if "{podpis}" not in (t.body_html or t.body or ""):
        t.footer_id = None  # podpis osoby juz tylko w tresci szablonu (wlasciciel 2.12.2026); stary znacznik dziala do przepisania
    if not t.name:
        return _template_form(request, db, t, "Podaj nazwę szablonu.")
    unknown = mail_templates.unknown_tags(t.subject + " " + t.body + " " + mail.html_to_text(t.body_html))
    if unknown:
        return _template_form(request, db, t, "Nieznane znaczniki: " + ", ".join("{" + u + "}" for u in unknown)
                              + ". Użyj znaczników z listy obok.")
    make_default = form.get("is_default") == "1"
    db.add(t)
    db.flush()
    same = (EmailTemplate.company_id == t.company_id, EmailTemplate.kind == t.kind, _same_account(t.account_id))
    if make_default or not db.scalar(select(func.count()).select_from(EmailTemplate).where(*same, EmailTemplate.is_default)):
        # Domyslny jest jeden na rodzaj w obrebie skrzynki (szablony wspolne maja swoj domyslny).
        db.execute(update(EmailTemplate).where(*same).values(is_default=False))
        t.is_default = True
    elif t.is_default and not make_default:
        t.is_default = False
    audit(db, web_actor(request), "template.save", f"Szablon maila „{t.name}” ({t.kind_label})",
          company_id=t.company_id, entity="template", entity_id=t.id)
    db.commit()
    flash(request, f"Zapisano szablon „{t.name}”.")
    return redirect("/szablony")


@app.post("/szablony/nowy")
async def template_create(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    return await _template_save(request, db, EmailTemplate(company_id=company.id, is_default=False))


@app.post("/szablony/{tid}")
async def template_update(tid: int, request: Request, db: Session = Depends(get_db)):
    return await _template_save(request, db, _get_template(db, request, tid))


@app.post("/szablony/{tid}/domyslny")
def template_make_default(tid: int, request: Request, db: Session = Depends(get_db)):
    t = _get_template(db, request, tid)
    db.execute(update(EmailTemplate).where(EmailTemplate.company_id == t.company_id, EmailTemplate.kind == t.kind,
                                           _same_account(t.account_id)).values(is_default=False))
    t.is_default = True
    audit(db, web_actor(request), "template.save", f"Szablon „{t.name}” domyślny ({t.kind_label})",
          company_id=t.company_id, entity="template", entity_id=t.id)
    db.commit()
    flash(request, f"„{t.name}” jest teraz domyślny dla: {t.kind_label}"
                   + (f" w skrzynce {t.account.email}." if t.account else "."))
    return redirect("/szablony")


@app.post("/szablony/{tid}/duplikuj")
def template_duplicate(tid: int, request: Request, db: Session = Depends(get_db)):
    """Kopia szablonu (wlasciciel 3.12.2026: "fajna bedzie dostepna funkcja duplikuj szablon"): ta sama tresc, temat,
    rodzaj, skrzynka i marka; nie jest domyslna. Od razu otwiera edycje kopii."""
    t = _get_template(db, request, tid)
    c = EmailTemplate(company_id=t.company_id, kind=t.kind, name=f"Kopia – {t.name}"[:120], subject=t.subject,
                      body=t.body, body_html=t.body_html, is_default=False, brand_id=t.brand_id,
                      account_id=t.account_id, footer_id=t.footer_id)
    db.add(c)
    db.flush()
    audit(db, web_actor(request), "template.save", f"Kopia szablonu „{t.name}” ({t.kind_label})",
          company_id=c.company_id, entity="template", entity_id=c.id)
    db.commit()
    flash(request, f"Utworzono kopię „{t.name}”. Zmień nazwę i treść, potem Zapisz.")
    return redirect(f"/szablony/{c.id}")


@app.post("/szablony/{tid}/usun")
def template_delete(tid: int, request: Request, db: Session = Depends(get_db)):
    t = _get_template(db, request, tid)
    others = db.scalars(select(EmailTemplate).where(EmailTemplate.company_id == t.company_id, EmailTemplate.kind == t.kind,
                                                    EmailTemplate.id != t.id)).all()
    if not others:
        flash(request, "To jedyny szablon tego rodzaju. Możesz go zmienić, ale nie usunąć.")
        return redirect(f"/szablony/{t.id}")
    if t.is_default:
        others[0].is_default = True
    db.delete(t)
    db.commit()
    flash(request, "Usunięto szablon.")
    return redirect("/szablony")


# ---------------------------------------------------------------- Faktury cykliczne

def _get_recurring(db: Session, request: Request, rid: int) -> RecurringInvoice:
    r = db.get(RecurringInvoice, rid)
    if r is None or r.company_id != current_company(request, db).id:
        raise HTTPException(404)
    return r


RECURRING_SORT = {
    "umowa": scol("Umowa", stext(RecurringInvoice.name)),
    "klient": scol("Klient", stext(RecurringInvoice.buyer_name)),
    "obowiazuje": scol("Obowiązuje", RecurringInvoice.end_date, desc=True),
    "nastepna": scol("Następna", RecurringInvoice.next_date),
}


@app.get("/umowy", response_class=HTMLResponse)
def recurring_list(request: Request, q: str = "", status: str = "", db: Session = Depends(get_db)):
    company = current_company(request, db)
    base = select(RecurringInvoice).where(RecurringInvoice.company_id == company.id)
    every = db.scalars(base.where(RecurringInvoice.active)).all()
    cond = []
    if status == "zakonczone":
        cond.append(RecurringInvoice.active.is_(False))
    elif status == "wystawiaja":
        cond += [RecurringInvoice.active, RecurringInvoice.invoicing]
    elif status == "wstrzymane":
        cond += [RecurringInvoice.active, RecurringInvoice.invoicing.is_(False)]
    elif status.startswith("s:"):
        cond.append(RecurringInvoice.contract_status == status[2:])
    elif status != "wszystkie":
        cond.append(RecurringInvoice.active)
    if q:
        cond.append(search.match(q, RecurringInvoice.number, RecurringInvoice.name, RecurringInvoice.buyer_name))
    sorter = sorting.resolve(request, db, "umowy", RECURRING_SORT, "nastepna", RecurringInvoice.id)
    rows = db.scalars(base.where(*cond).order_by(RecurringInvoice.active.desc(), *sorter.order_by())).all()
    monthly = sum((recurring.totals(r)["gross"] / r.interval_months for r in every if r.invoicing), Decimal("0"))
    return render(request, db, "recurring_list.html", sorter=sorter, rows=rows, totals={r.id: recurring.totals(r) for r in rows},
                  monthly=calc.money(monthly), active_count=len(every), q=q, status=status, today=clock.today_local(),
                  CSTATUSES=ost.visible(db, company.id, kind="contract"))


def _recurring_effective_defaults(tpls, accounts) -> dict:
    """Jeden domyslny szablon na skrzynke: wlasny domyslny "Faktura cykliczna" skrzynki, potem wspolny cykliczny,
    potem (wlasny/wspolny) domyslny "Wysylka faktury". Klucz: id skrzynki jako tekst."""
    out = {}
    for a in accounts:
        for kind in ("recurring", "invoice"):
            hit = next((t for t in tpls if t.kind == kind and t.is_default and t.account_id == a.id), None) or \
                next((t for t in tpls if t.kind == kind and t.is_default and t.account_id is None), None)
            if hit:
                out[str(a.id)] = hit.id
                break
    return out


def _recurring_form(request: Request, db: Session, r: RecurringInvoice, error: str | None = None):
    company = current_company(request, db)
    products = prod.search(db, current_company(request, db).id, "", active_only=True)
    contractors = _contractors(db, current_company(request, db).id)
    mail_templates.ensure_defaults(db, company)
    tpls = db.scalars(select(EmailTemplate).where(EmailTemplate.company_id == company.id,
                                                  EmailTemplate.kind.in_(("recurring", "invoice")))
                       .order_by(EmailTemplate.kind.desc(), EmailTemplate.is_default.desc(), EmailTemplate.name)).all()
    default_tpl = mail_templates.default_for(db, company, "recurring")
    history = db.scalars(select(Invoice).where(Invoice.recurring_id == r.id).order_by(Invoice.issue_date.desc())
                         .limit(24)).all() if r.id else []
    accounts = _mail_ordered(db, request, company.id, _company_accounts(db, company.id))
    has_mail = accounts != []
    files = db.scalars(select(ContractFile).options(defer(ContractFile.blob)).where(ContractFile.recurring_id == r.id)
                       .order_by(ContractFile.doc_date.desc().nulls_last(), ContractFile.id.desc())).all() if r.id else []
    return render(request, db, "recurring_form.html", r=r, accounts=accounts, files=files, FILE_KINDS=CONTRACT_FILE_KINDS,
                  default_tpl_id=default_tpl.id if default_tpl else None, rows=recurring.items(r) or [None], products=products,
                  mail_label=_mail_label, eff_default_json=script_json(_recurring_effective_defaults(tpls, accounts)),
                  products_json=script_json(prod.picker_json(products)), contractors=contractors, tpls=tpls,
                  INTERVALS=RECURRING_INTERVALS, MODES=RECURRING_MODES,
                  totals=recurring.totals(r), history=history, has_mail=has_mail, error=error,
                  CSTATUSES=ost.visible(db, company.id, r.contract_status, kind="contract"),
                  period=recurring.period_ctx(r.next_date or clock.today_local()))


@app.get("/umowy/nowa", response_class=HTMLResponse)
def recurring_new(request: Request, faktura: int = 0, kontrahent: int = 0, db: Session = Depends(get_db)):
    company = current_company(request, db)
    if faktura:
        src = get_invoice(db, request, faktura)
        if src.margin_procedure:
            flash(request, "Faktury VAT marża nie powtarza się cyklicznie (każda sprzedaż ma swoją cenę nabycia).")
            return redirect(f"/faktury/{src.id}")
        r = recurring.from_invoice(src)
    else:
        r = RecurringInvoice(company_id=company.id, name="", buyer_name="", buyer_nip="", buyer_address="", items_json="[]",
                             prices_gross=False, payment_method="transfer", due_days=company.default_payment_days,
                             interval_months=1, day_of_month=1, next_date=recurring.first_date(clock.today_local(), 1),
                             mode="draft", email_to="", notes="", active=True, last_error="", start_date=clock.today_local())
    r.invoicing, r.number, r.contract_notes = True, "", ""
    c = _own(db, request, Contractor, kontrahent) if kontrahent and not faktura else None
    payer = db.get(Contractor, c.invoice_buyer_id) if c is not None and c.invoice_buyer_id else None
    if payer is not None and payer.company_id == c.company_id:
        recipient_mod.from_contractor(r, c)  # jednostka z nabywca (szkola -> powiat), jak przy nowej fakturze
        c = payer
    if c is not None:
        r.contractor_id, r.buyer_name, r.buyer_nip = c.id, c.name, c.nip
        r.buyer_address, r.email_to = "\n".join(c.address_lines), c.invoice_to
        r.buyer_country = countries.norm(c.country)
    return _recurring_form(request, db, r)


@app.get("/umowy/{rid}", response_class=HTMLResponse)
def recurring_edit(rid: int, request: Request, db: Session = Depends(get_db)):
    return _recurring_form(request, db, _get_recurring(db, request, rid))


async def _recurring_save(request: Request, db: Session, r: RecurringInvoice):
    form = await request.form()
    r.name = (form.get("name") or "").strip()[:200]
    cid = form.get("contractor_id") or ""
    c = _own(db, request, Contractor, int(cid)) if cid.isdigit() else None
    r.contractor_id = c.id if c else None
    r.buyer_name = (form.get("recipient_name") or (c.name if c else "")).strip()[:300]
    r.buyer_address = addr.from_form(form, "recipient_address")
    if "recipient_country" in form:
        r.buyer_country = countries.norm(form.get("recipient_country"))
    r.buyer_nip = (c.nip if c else (form.get("buyer_nip") or "")).replace("-", "").replace(" ", "")[:20]
    r.prices_gross = form.get("prices_gross") == "1"
    r.payment_method = form.get("payment_method") or "transfer"
    r.mode = form.get("mode") or "draft"
    r.email_to = (form.get("email_to") or "").strip()[:300]
    tid = form.get("template_id") or ""
    r.template_id = int(tid) if tid.isdigit() else None
    if "brand_id" in form:
        b = brands_mod.own(db, r.company_id, form.get("brand_id"))
        r.brand_id = b.id if b else None
    if "bank_account_id" in form:
        ba = bank_acc.own(db, r.company_id or current_company(request, db).id, form.get("bank_account_id"))
        r.bank_account_id = ba.id if ba else None
    r.notes = (form.get("notes") or "").strip()
    recipient_mod.apply_form(db, r, form, r.company_id or current_company(request, db).id)
    r.number = (form.get("number") or "").strip()[:60]
    r.contract_notes = (form.get("contract_notes") or "").strip()
    r.invoicing = form.get("invoicing") == "1"
    st = form.get("contract_status") or ""
    if st and ost.find(db, r.company_id or current_company(request, db).id, st, "contract") is not None:
        r.contract_status = st
    if r.active is None:
        r.active = True
    aid = form.get("mail_account_id") or ""
    r.mail_account_id = int(aid) if aid.isdigit() and any(a.id == int(aid) for a in _company_accounts(db, r.company_id)) \
        else None
    try:
        r.signed_date = dt.date.fromisoformat(form["signed_date"]) if form.get("signed_date") else None
        r.start_date = dt.date.fromisoformat(form["start_date"]) if form.get("start_date") else None
        r.interval_months = int(form.get("interval_months") or 1)
        r.day_of_month = max(0, min(28, int(form.get("day_of_month") or 1)))
        r.due_days = max(0, int(form.get("due_days") or 14))
        start = dt.date.fromisoformat(form.get("next_date") or "")
        r.next_date = recurring.day_in_month(start.year, start.month, r.day_of_month)
        if r.start_date and r.next_date < r.start_date:
            # pierwsza faktura nie moze byc przed poczatkiem umowy
            r.next_date = recurring.first_date(r.start_date, r.day_of_month)
        r.end_date = dt.date.fromisoformat(form["end_date"]) if form.get("end_date") else None
        recurring.set_items(db, r, form.getlist("item_name"), form.getlist("item_qty"), form.getlist("item_unit"),
                            form.getlist("item_price"), form.getlist("item_rate"), form.getlist("item_product"),
                            required=r.invoicing)
        recurring.validate(r)
    except ValueError as e:
        msg = str(e)
        if "isoformat" in msg or "Invalid isoformat" in msg or "invalid literal" in msg:
            msg = "Sprawdź daty i liczby."
        return _recurring_form(request, db, r, msg)
    _recurring_mail_template(db, request, r, form)
    is_new = r.id is None
    db.add(r)
    db.flush()
    audit(db, web_actor(request), "recurring.save", f"{'Nowa' if is_new else 'Zmieniona'} umowa „{r.name}”",
          company_id=r.company_id, entity="recurring", entity_id=r.id)
    db.commit()
    flash(request, f"Zapisano umowę. Najbliższa faktura: {r.next_date:%d.%m.%Y}." if r.invoicing and r.active
          else "Zapisano umowę.")
    return redirect(f"/umowy/{r.id}")


def _recurring_mail_template(db: Session, request: Request, r: RecurringInvoice, form) -> None:
    """Tresc maila edytowana w umowie: zapis w wybranym szablonie albo jako nowy szablon."""
    subject, body = (form.get("mail_subject") or "").strip(), (form.get("mail_body") or "").strip()
    if not body:
        return
    tpl = db.get(EmailTemplate, r.template_id) if r.template_id else None
    if tpl is not None and tpl.company_id != r.company_id:
        tpl = r.template_id = None
    if form.get("tpl_save") == "new":
        name = (form.get("tpl_name") or "").strip()[:120] or f"Umowa {r.number or r.name}"[:120]
        tpl = EmailTemplate(company_id=r.company_id, kind="recurring", name=name, subject=subject[:300], body=body,
                            is_default=False, account_id=r.mail_account_id)
        db.add(tpl)
        db.flush()
        r.template_id = tpl.id
        audit(db, web_actor(request), "template.save", f"Nowy szablon maila „{name}” (z umowy)", company_id=r.company_id)
    elif tpl is not None and tpl.body_html:
        pass  # szablon z grafika edytuje sie w Szablonach (edytor Grafika / HTML), tu tylko podglad
    elif tpl is not None and (tpl.subject != subject[:300] or tpl.body != body):
        tpl.subject, tpl.body = subject[:300], body
        audit(db, web_actor(request), "template.save", f"Zmieniony szablon maila „{tpl.name}” (z umowy)",
              company_id=r.company_id)


@app.post("/umowy/nowa")
async def recurring_create(request: Request, db: Session = Depends(get_db)):
    company = current_company(request, db)
    return await _recurring_save(request, db, RecurringInvoice(company_id=company.id, last_error=""))


@app.post("/umowy/{rid}")
async def recurring_update(rid: int, request: Request, db: Session = Depends(get_db)):
    return await _recurring_save(request, db, _get_recurring(db, request, rid))


@app.post("/umowy/{rid}/teraz")
def recurring_now(rid: int, request: Request, db: Session = Depends(get_db)):
    r = _get_recurring(db, request, rid)
    try:
        inv = recurring.generate(db, web_actor(request), r)
    except (ServiceError, ValueError) as e:
        db.rollback()
        flash(request, str(e))
        return redirect(f"/umowy/{rid}")
    db.refresh(r)
    flash(request, f"Utworzono {inv.display_number}. Następna: {r.next_date:%d.%m.%Y}."
          + (f" Uwaga: {r.last_error}" if r.last_error else ""))
    return redirect(f"/faktury/{inv.id}")


@app.post("/umowy/{rid}/zakoncz")
def recurring_end(rid: int, request: Request, db: Session = Depends(get_db)):
    r = _get_recurring(db, request, rid)
    recurring.end_contract(r)
    audit(db, web_actor(request), "recurring.end", f"Zakończono umowę „{r.name}” z dniem {r.end_date:%d.%m.%Y}",
          company_id=r.company_id, entity="recurring", entity_id=r.id)
    db.commit()
    flash(request, f"Umowa zakończona z dniem {r.end_date:%d.%m.%Y}. Kolejnych faktur nie będzie.")
    return redirect(f"/umowy/{rid}")


CONTRACT_FILE_MAX = 25 * 1024 * 1024
_INLINE_TYPES = {"application/pdf", "image/jpeg", "image/png", "image/webp", "image/gif"}


@app.post("/umowy/{rid}/pliki")
async def contract_file_add(rid: int, request: Request, db: Session = Depends(get_db)):
    """Skany umowy, aneksow itd. dodawane recznie; kilka plikow naraz."""
    r = _get_recurring(db, request, rid)
    form = await request.form()
    kind = form.get("kind") if form.get("kind") in CONTRACT_FILE_KINDS else "other"
    title = (form.get("title") or "").strip()[:200]
    try:
        doc_date = dt.date.fromisoformat(form["doc_date"]) if form.get("doc_date") else None
    except ValueError:
        doc_date = None
    added, skipped, full = 0, [], []
    space = quota.room(db, r.company_id)
    for f in form.getlist("files"):
        if not getattr(f, "filename", None):
            continue
        raw = await f.read()
        name = os.path.basename(f.filename.replace("\\", "/"))[:200]
        if not raw or len(raw) > CONTRACT_FILE_MAX:
            skipped.append(name)
            continue
        if space is not None and len(raw) > space:
            full.append(name)
            continue
        if space is not None:
            space -= len(raw)
        ctype = (f.content_type or "").split(";")[0].strip().lower()[:100] or "application/octet-stream"
        if raw[:4] == b"%PDF":
            ctype = "application/pdf"
        db.add(ContractFile(company_id=r.company_id, recurring_id=r.id, kind=kind, title=title or name, doc_date=doc_date,
                            filename=name, content_type=ctype, size=len(raw), data=raw,
                            added_by=str(request.session.get("user", ""))[:60]))
        added += 1
    if added:
        audit(db, web_actor(request), "recurring.file_add",
              f"Umowa „{r.name}”: dodano {added} plik(i) ({CONTRACT_FILE_KINDS[kind]})",
              company_id=r.company_id, entity="recurring", entity_id=r.id)
        db.commit()
    msg = f"Dodano plików: {added}." if added else "Nie wybrano pliku."
    if skipped:
        msg += " Pominięte (puste albo ponad 25 MB): " + ", ".join(skipped)
    if full:
        msg += " " + quota.FULL_MSG.format(names=", ".join(full))
    flash(request, msg)
    return redirect(f"/umowy/{rid}#pliki")


def _contract_file(db: Session, request: Request, rid: int, fid: int) -> ContractFile:
    r = _get_recurring(db, request, rid)
    f = db.get(ContractFile, fid)
    if f is None or f.recurring_id != r.id or f.company_id != r.company_id:
        raise HTTPException(404)
    return f


@app.get("/umowy/{rid}/pliki/{fid}")
def contract_file_get(rid: int, fid: int, request: Request, pobierz: int = 0, db: Session = Depends(get_db)):
    f = _contract_file(db, request, rid, fid)
    inline = f.content_type in _INLINE_TYPES and not pobierz
    ctype = f.content_type if f.content_type in _INLINE_TYPES else "application/octet-stream"
    safe = "".join(ch if ch.isascii() and ch.isprintable() and ch not in '"\\' else "_" for ch in f.filename) or "plik"
    disp = f"{'inline' if inline else 'attachment'}; filename=\"{safe}\"; filename*=UTF-8''{quote(f.filename)}"
    return Response(f.data, media_type=ctype, headers={"Content-Disposition": disp, "X-Content-Type-Options": "nosniff",
                                                       "Content-Security-Policy": "sandbox"})


@app.post("/umowy/{rid}/pliki/{fid}/usun")
def contract_file_delete(rid: int, fid: int, request: Request, db: Session = Depends(get_db)):
    f = _contract_file(db, request, rid, fid)
    r = f.recurring_id
    audit(db, web_actor(request), "recurring.file_delete", f"Usunięto plik umowy „{f.title}” ({f.filename})",
          company_id=f.company_id, entity="recurring", entity_id=r)
    db.delete(f)
    db.commit()
    flash(request, "Plik usunięty.")
    return redirect(f"/umowy/{rid}#pliki")


@app.post("/umowy/{rid}/status")
async def recurring_status(rid: int, request: Request, db: Session = Depends(get_db)):
    """Status umowy (informacja dla zespolu), zmieniany tez prosto z listy."""
    r = _get_recurring(db, request, rid)
    form = await request.form()
    st = form.get("status") or ""
    if ost.find(db, r.company_id, st, "contract") is None:
        raise HTTPException(400)
    if st != r.contract_status:
        r.contract_status = st
        audit(db, web_actor(request), "recurring.status", f"Umowa „{r.name}”: status {r.contract_status_label}",
              company_id=r.company_id, entity="recurring", entity_id=r.id)
        db.commit()
    back = form.get("back") or ""
    return redirect(back if _row_back_ok(back, "/umowy") else f"/umowy/{rid}")


@app.post("/umowy/{rid}/wznow")
def recurring_resume(rid: int, request: Request, db: Session = Depends(get_db)):
    r = _get_recurring(db, request, rid)
    r.active, r.end_date = True, None
    if r.contract_status == "expired":
        r.contract_status = "active"
    today = clock.today_local()
    if r.next_date < today:
        r.next_date = recurring.first_date(today, r.day_of_month)
    audit(db, web_actor(request), "recurring.resume", f"Wznowiono umowę „{r.name}”",
          company_id=r.company_id, entity="recurring", entity_id=r.id)
    db.commit()
    flash(request, f"Umowa wznowiona, bezterminowo. Najbliższa faktura: {r.next_date:%d.%m.%Y}.")
    return redirect(f"/umowy/{rid}")


@app.get("/cykliczne{rest:path}")
def recurring_old_url(rest: str):
    return redirect("/umowy" + rest)


@app.post("/umowy/{rid}/usun")
def recurring_delete(rid: int, request: Request, db: Session = Depends(get_db)):
    r = _get_recurring(db, request, rid)
    db.execute(update(Invoice).where(Invoice.recurring_id == r.id).values(recurring_id=None))
    audit(db, web_actor(request), "recurring.delete", f"Usunięto fakturę cykliczną „{r.name}”",
          company_id=r.company_id, entity="recurring")
    db.delete(r)
    db.commit()
    flash(request, "Usunięto umowę. Wystawione faktury zostają.")
    return redirect("/umowy")
