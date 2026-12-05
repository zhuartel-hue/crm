"""Samodzielna rejestracja nowej firmy ("Wypróbuj za darmo" na sygnavo.com).

1. /rejestracja: NIP (dane z GUS / bialej listy MF jednym przyciskiem), nazwa i adres firmy, imie, e-mail,
   haslo, plan z cennika i okres (miesiecznie / rocznie = 12 miesiecy z rabatem), zgoda na regulamin.
   Ochrona: CAPTCHA (Cloudflare Turnstile, gdy sa klucze; inaczej pytanie + pole-pulapka + minimalny czas),
   limity prob na IP i na e-mail w bazie (RateHit, bez stanu w pamieci procesu).
2. Zgloszenie (Signup) czeka na potwierdzenie e-maila. Link wysyla zadanie w tle "account-mail" ze skrzynki
   systemowej (SYSTEM_MAIL_FROM). Link dziala 48 godzin; w bazie tylko nonce, link to podpis HMAC.
   Panel testowy nie wysyla maili: pokazuje link od razu na ekranie.
3. Klikniecie linku i "Aktywuj konto" (POST, zeby skanery poczty nie aktywowaly kont) zaklada nowa, pusta
   organizacje z jedna firma i kontem wlasciciela. Zadnych danych Margot/ARI. Okres probny TRIAL_DAYS dni:
   wszystkie moduly najwyzszego planu (app/features.effective_plan); potem plan "start", a po oplaceniu
   wybrany plan (chosen_plan, billing_period) - platnosci podlaczamy w osobnym kroku.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import logging
import math
import secrets
from decimal import Decimal

import httpx
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import clock, config, features, nip_lookup
from . import password as pw
from .db import get_db
from .models import Company, Organisation, RateHit, Signup, User
from .services import audit

log = logging.getLogger("sygnavo.signup")
router = APIRouter()

LINK_TTL = dt.timedelta(hours=48)
KEEP_UNCONFIRMED = dt.timedelta(days=7)
PERIODS = {"miesiac": "miesięcznie", "rok": f"rocznie (−{features.YEAR_DISCOUNT_PCT}%)"}
FREE_PLAN = "start"
# Limity: (ile, w jakim czasie)
LIMIT_SIGNUP_IP = ((5, dt.timedelta(hours=1)), (20, dt.timedelta(days=1)))
LIMIT_SIGNUP_EMAIL = ((3, dt.timedelta(days=1)),)
LIMIT_NIP_IP = ((30, dt.timedelta(hours=1)),)
LIMIT_CONFIRM_IP = ((30, dt.timedelta(hours=1)),)
MIN_FILL_SECONDS = 3
MAX_FILL = dt.timedelta(hours=3)


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(tzinfo=None)


def is_open() -> bool:
    return config.SIGNUP_OPEN or config.TEST_PANEL


# --- limity prob ----------------------------------------------------------------------------


def _ip(request: Request) -> str:
    ip = request.client.host if request.client else ""
    return hashlib.sha256(f"{config.SECRET_KEY}:ip:{ip}".encode()).hexdigest()[:20]


def hit(db: Session, key: str, limits) -> bool:
    """Zapisuje probe; False = limit przekroczony (proba sie nie liczy)."""
    t = now()
    for count, window in limits:
        n = db.scalar(select(func.count(RateHit.id)).where(RateHit.key == key, RateHit.at > t - window))
        if n >= count:
            return False
    db.add(RateHit(key=key[:100], at=t))
    db.flush()
    return True


# --- CAPTCHA ------------------------------------------------------------------------------------


def _sig(text: str) -> str:
    return hmac.new(config.SECRET_KEY.encode(), f"signup:{text}".encode(), hashlib.sha256).hexdigest()[:24]


def new_challenge() -> dict:
    """Wlasne zabezpieczenie bez zewnetrznej uslugi: proste dodawanie podpisane HMAC + znacznik czasu."""
    a, b = secrets.randbelow(8) + 2, secrets.randbelow(8) + 2
    ts = str(int(now().timestamp()))
    return {"question": f"Ile to {a} + {b}?", "token": f"{ts}.{_sig(f'{a + b}:{ts}')}"}


def _check_challenge(token: str, answer: str) -> bool:
    try:
        ts, sig = token.split(".")
        age = now().timestamp() - int(ts)
        value = int((answer or "").strip())
    except (ValueError, AttributeError):
        return False
    if age < MIN_FILL_SECONDS or age > MAX_FILL.total_seconds():
        return False
    return hmac.compare_digest(_sig(f"{value}:{ts}"), sig)


def turnstile_verify(token: str, ip: str) -> bool:
    try:
        r = httpx.post("https://challenges.cloudflare.com/turnstile/v0/siteverify", timeout=10,
                       data={"secret": config.TURNSTILE_SECRET, "response": token, "remoteip": ip})
        return bool(r.json().get("success"))
    except (httpx.HTTPError, ValueError):
        log.warning("Turnstile niedostepny")
        return False


def captcha_ok(request: Request, form: dict) -> bool:
    if (form.get("strona") or "").strip():  # pole-pulapka, niewidoczne dla ludzi
        return False
    if config.TURNSTILE_SITE_KEY:
        try:
            age = now().timestamp() - int((form.get("t") or "").split(".")[0])
        except ValueError:
            return False
        if age < MIN_FILL_SECONDS:
            return False
        return turnstile_verify(form.get("cf-turnstile-response", ""), request.client.host if request.client else "")
    return _check_challenge(form.get("t", ""), form.get("wynik", ""))


# --- link z e-maila ---------------------------------------------------------------------------------


def _link_sig(s: Signup) -> str:
    return hmac.new(config.SECRET_KEY.encode(), f"rejestracja:{s.id}:{s.nonce}".encode(),
                    hashlib.sha256).hexdigest()[:40]


def make_token(s: Signup) -> str:
    return f"{s.id}.{s.nonce}.{_link_sig(s)}"


def signup_for_token(db: Session, token: str) -> Signup | None:
    try:
        sid, nonce, sig = (token or "").split(".")
        s = db.get(Signup, int(sid))
    except (ValueError, TypeError):
        return None
    if s is None or not hmac.compare_digest(s.nonce, nonce) or not hmac.compare_digest(_link_sig(s), sig):
        return None
    return s


def _base() -> str:
    return (config.PUBLIC_URL or "http://localhost:8000").rstrip("/")


def link(s: Signup) -> str:
    return f"{_base()}/rejestracja/potwierdz/{make_token(s)}"


def mail_text(s: Signup, db: Session | None = None) -> tuple[str, str]:
    """Link aktywacyjny wedlug wzoru "aktywacja" (Panel Sygnavo -> Maile; bez bazy: wzor domyslny)."""
    from . import sygnavo_mails as sm

    data = json.loads(s.data_json or "{}")
    t = sm.system(db, "aktywacja") if db is not None else dict(zip(("subject", "body"), sm.SYSTEM["aktywacja"][4:]),
                                                                   body_html="")
    org = Organisation(name=data.get("name", ""), chosen_plan=data.get("plan", ""))
    ctx = sm.context(db, org, person=data.get("person", ""), email=s.email, link_aktywacji=link(s)) if db is not None \
        else {"osoba": data.get("person", ""), "firma": data.get("name", ""), "link_aktywacji": link(s),
              "dni_proby": str(config.TRIAL_DAYS)}
    subject, body, _ = sm.render_tpl(t, ctx)
    return subject, body


def send_pending(db: Session) -> int:
    """Zadanie w tle (account-mail): linki aktywacyjne i sprzatanie starych zgloszen oraz licznikow."""
    from .mail import service as mail
    from .recovery import system_mailbox

    t = now()
    db.execute(delete(Signup).where(Signup.confirmed_at.is_(None), Signup.created_at < t - KEEP_UNCONFIRMED))
    db.execute(delete(RateHit).where(RateHit.at < t - dt.timedelta(days=2)))
    db.commit()
    acc = system_mailbox(db)
    sent = trial_reminders(db, acc)
    rows = db.scalars(select(Signup).where(Signup.mail_pending.is_(True)).order_by(Signup.id).limit(20)).all()
    if not rows:
        return sent
    for s in rows:
        s.mail_pending = False
        if acc is None:
            log.warning("Brak skrzynki systemowej %s: link aktywacyjny nie wyszedl (zgloszenie %s)",
                        config.SYSTEM_MAIL_FROM, s.id)
        elif s.expires_at > t and s.confirmed_at is None:
            subject, body = mail_text(s, db)
            try:
                mail.send(db, acc, s.email, subject, body)
                sent += 1
            except mail.MailError as e:
                log.warning("Link aktywacyjny (zgloszenie %s) nie wyszedl: %s", s.id, e)
        db.commit()
    return sent


REMIND_DAYS = (3, 1)


def trial_mail(db: Session, org: Organisation, days: int) -> tuple[str, str]:
    """Przypomnienie przed koncem okresu probnego wedlug wzoru przyp3 / przyp1 (Panel Sygnavo -> Maile)."""
    subject, body, _ = _trial_render(db, org, days)
    return subject, body


def _trial_render(db: Session, org: Organisation, days: int) -> tuple[str, str, str]:
    from . import sygnavo_mails as sm

    key = "przyp1" if days <= 1 else "przyp3"
    left = "jutro" if days <= 1 else f"za {days} dni"
    return sm.render_tpl(sm.system(db, key), sm.context(db, org, kiedy=left))


def trial_reminders(db: Session, acc) -> int:
    """Przypomnienia 3 i 1 dzien przed koncem okresu probnego do wlascicieli (raz kazde). Wzor z ustawieniem
    "po zatwierdzeniu" czeka w Panelu Sygnavo -> Maile; inaczej wychodzi od razu (send_due)."""
    from . import sygnavo_mails as sm

    t = now()
    orgs = db.scalars(select(Organisation).where(Organisation.trial_ends_at.is_not(None),
                                                 Organisation.trial_ends_at > t,
                                                 Organisation.trial_ends_at <= t + dt.timedelta(days=max(REMIND_DAYS)),
                                                 Organisation.status == "active")).all()
    for org in orgs:
        done = {x for x in (org.trial_reminded or "").split(",") if x}
        due = [d for d in REMIND_DAYS if org.trial_ends_at - t <= dt.timedelta(days=d) and str(d) not in done]
        if not due:
            continue
        days = min(due)
        to = [u.email for u in db.scalars(select(User).where(User.organisation_id == org.id, User.active.is_(True),
                                                             User.role == "wlasciciel")) if u.email]
        if not to:
            log.warning("Przypomnienie o koncu okresu probnego (organizacja %s) nie wyszlo: brak adresu", org.id)
        else:
            left = math.ceil((org.trial_ends_at - t).total_seconds() / 86400)
            key = "przyp1" if left <= 1 else "przyp3"
            subject, body, body_html = _trial_render(db, org, left)
            m = sm.queue(db, key, org, ", ".join(to), subject, body, body_html, approve=sm.system(db, key)["approve"])
            if m.status == "czeka":
                # Starsze przypomnienie (3 dni), ktore jeszcze czeka, zastepuje to nowsze (1 dzien).
                for old in db.scalars(select(sm.SygnavoMail).where(sm.SygnavoMail.org_ref == org.id,
                                                                   sm.SygnavoMail.status == "czeka",
                                                                   sm.SygnavoMail.kind.in_(sm.REMINDERS),
                                                                   sm.SygnavoMail.id != m.id)):
                    old.status, old.error = "nieaktualny", "Zastąpione nowszym przypomnieniem."
                from . import owner_notify

                owner_notify.on_reminder(db, org, left, client_mail=m)
        # Oznaczamy tez wczesniejsze progi, zeby po przerwie nie wyslac dwoch maili naraz.
        org.trial_reminded = ",".join(sorted(done | {str(d) for d in REMIND_DAYS if d >= days}))
        db.commit()
    return sm.send_due(db, acc)


# --- zakladanie firmy ----------------------------------------------------------------------------


def plan_choices(db: Session) -> list[dict]:
    """Plany z cennika (edytor w Panelu Sygnavo) z cena roczna (features.year_price)."""
    out = []
    for p in features.load_plans(db):
        digits = "".join(ch for ch in p["price"] if ch.isdigit())
        month = int(digits) if digits else 0
        out.append({"key": p["key"], "name": p["name"], "month": month, "year": features.year_price(month)})
    return out


def _email_taken(db: Session, email: str) -> bool:
    return db.scalar(select(User.id).where((func.lower(User.email) == email) | (func.lower(User.login) == email))
                     .limit(1)) is not None


def _nip_taken(db: Session, nip: str) -> bool:
    return db.scalar(select(Company.id).where(Company.nip == nip).limit(1)) is not None


def validate(db: Session, form: dict) -> tuple[dict, str | None]:
    """Sprawdza formularz. Zwraca (oczyszczone dane, blad albo None)."""
    d = {k: (form.get(k) or "").strip() for k in
         ("nip", "name", "street", "postal_code", "city", "person", "email", "plan", "okres")}
    d["nip"] = nip_lookup.clean_nip(d["nip"])
    d["email"] = d["email"].lower()
    plans = {p["key"] for p in plan_choices(db)}
    if not nip_lookup.valid_nip(d["nip"]):
        return d, "Sprawdź NIP: potrzebne 10 cyfr z poprawną sumą kontrolną."
    if not d["name"] or len(d["name"]) > 300:
        return d, "Podaj nazwę firmy."
    if not d["city"]:
        return d, "Podaj adres firmy (co najmniej miejscowość)."
    if not d["person"] or len(d["person"]) > 200:
        return d, "Podaj imię i nazwisko."
    from .users import EMAIL_RE

    if not EMAIL_RE.match(d["email"]) or len(d["email"]) > 200:
        return d, "Podaj poprawny adres e-mail."
    if d["plan"] not in plans:
        d["plan"] = FREE_PLAN if FREE_PLAN in plans else next(iter(plans), FREE_PLAN)
    if d["okres"] not in PERIODS:
        d["okres"] = "miesiac"
    password, repeat = form.get("password") or "", form.get("repeat") or ""
    if len(password) < pw.MIN_LEN:
        return d, f"Hasło musi mieć co najmniej {pw.MIN_LEN} znaków."
    if password != repeat:
        return d, "Hasła nie są takie same."
    if not form.get("zgoda"):
        return d, "Zaakceptuj Regulamin i Umowę powierzenia przetwarzania danych."
    if d["email"] in set(config.OPERATORS) | {config.ADMIN_LOGIN.lower()} or _email_taken(db, d["email"]):
        return d, "Ten e-mail ma już konto w Sygnavo. Zaloguj się albo użyj „Nie pamiętam hasła”."
    if _nip_taken(db, d["nip"]):
        return d, "Firma z tym NIP-em ma już konto w Sygnavo. Poproś jej właściciela o dodanie Cię jako " \
                  f"użytkownika albo napisz do nas: {config.SYSTEM_MAIL_FROM}."
    return d, None


def create_signup(db: Session, data: dict, password: str) -> Signup:
    db.execute(delete(Signup).where(func.lower(Signup.email) == data["email"], Signup.confirmed_at.is_(None)))
    s = Signup(email=data["email"], nonce=secrets.token_hex(16), password_hash=pw.hash_password(password),
               data_json=json.dumps({**data, "terms_at": now().isoformat(), "terms_version": config.TERMS_VERSION},
                                    ensure_ascii=False),
               expires_at=now() + LINK_TTL, mail_pending=not config.TEST_PANEL)
    db.add(s)
    db.flush()
    return s


def short_name(name: str) -> str:
    """Krotka nazwa do przelacznika firm: bez formy prawnej, max 40 znakow."""
    out = name
    for tail in (" SPÓŁKA Z OGRANICZONĄ ODPOWIEDZIALNOŚCIĄ", " SP. Z O.O.", " SP. Z O. O.", " SPÓŁKA AKCYJNA",
                 " SPÓŁKA JAWNA", " SPÓŁKA KOMANDYTOWA", " S.A."):
        if out.upper().endswith(tail):
            out = out[: -len(tail)].rstrip(" ,")
            break
    return (out or name)[:40]


def activate(db: Session, s: Signup) -> User:
    """Zaklada pusta organizacje z jedna firma i kontem wlasciciela. Wywolujacy robi commit."""
    data = json.loads(s.data_json or "{}")
    if _email_taken(db, s.email):
        raise ValueError("Ten e-mail ma już konto w Sygnavo. Zaloguj się.")
    if _nip_taken(db, data.get("nip", "")):
        raise ValueError("Firma z tym NIP-em ma już konto w Sygnavo.")
    t = now()
    org = Organisation(name=data.get("name", "")[:200] or s.email, plan=FREE_PLAN, status="active",
                       trial_ends_at=t + dt.timedelta(days=config.TRIAL_DAYS),
                       chosen_plan=data.get("plan", ""), billing_period=data.get("okres", "miesiac"),
                       terms_accepted_at=dt.datetime.fromisoformat(data["terms_at"]) if data.get("terms_at") else t,
                       terms_version=data.get("terms_version", config.TERMS_VERSION), terms_accepted_by=s.email)
    db.add(org)
    db.flush()
    company = Company(organisation_id=org.id, short_name=short_name(data.get("name", "")),
                      name=data.get("name", "")[:300], nip=data.get("nip", ""), street=data.get("street", "")[:200],
                      postal_code=data.get("postal_code", "")[:10], city=data.get("city", "")[:100],
                      bank_account=data.get("bank_account", "")[:40], email=s.email,
                      issue_place=data.get("city", "")[:100])
    db.add(company)
    user = User(organisation_id=org.id, login=s.email, email=s.email, name=data.get("person", "")[:200],
                role="wlasciciel", password_hash=s.password_hash)
    db.add(user)
    db.flush()
    from . import bank_accounts
    bank_accounts.ensure_rows(db, company)  # konto z rejestracji = pierwsze konto domyslne
    s.confirmed_at, s.organisation_id, s.password_hash = t, org.id, ""
    s.data_json = json.dumps({"name": data.get("name", ""), "nip": data.get("nip", ""), "plan": data.get("plan", "")},
                             ensure_ascii=False)
    audit(db, f"www ({s.email})", "org.signup",
          f"Rejestracja firmy {company.name} (NIP {company.nip}), plan {org.chosen_plan or FREE_PLAN} "
          f"{org.billing_period}, okres próbny do {clock.to_local(org.trial_ends_at):%Y-%m-%d}", company_id=company.id)
    create_contract(db, org, company, data.get("person", ""), s.email)
    from . import owner_notify

    from . import sygnavo_mails

    welcome = sygnavo_mails.event(db, "powitanie", org, person=data.get("person", ""), email=s.email)
    owner_notify.on_signup(db, org, company, data.get("person", ""), s.email, client_mail=welcome)
    return user


# --- umowa z klientem w firmie sprzedajacej Sygnavo ------------------------------------------------


def source_ref(org_id: int) -> str:
    return f"sygnavo-org:{org_id}"


def seller_company(db: Session) -> Company | None:
    if not config.SYGNAVO_SELLER_NIP:
        return None
    from . import tenancy

    with tenancy.scope(None):
        return db.scalar(select(Company).where(Company.nip == config.SYGNAVO_SELLER_NIP).order_by(Company.id))


def create_contract(db: Session, org: Organisation, company: Company, person: str, email: str) -> None:
    """Umowa (zakladka Umowy) w firmie sprzedajacej Sygnavo, oznaczona marka "Sygnavo". Tylko informacja dla
    obslugi: wylaczona i bez fakturowania, nic nie wystawia ani nie wysyla. Kontrahent: istniejacy po NIP-ie
    albo nowy (source_ref, zeby przy usunieciu firmy testowej mozna go bylo sprzatnac)."""
    from . import tenancy
    from .models import CompanyBrand, Contractor, RecurringInvoice

    seller = seller_company(db)
    if seller is None:
        return
    with tenancy.scope(None):
        ref = source_ref(org.id)
        k = db.scalar(select(Contractor).where(Contractor.company_id == seller.id, Contractor.nip == company.nip)
                      .order_by(Contractor.id)) if company.nip else None
        if k is None:
            k = Contractor(company_id=seller.id, name=company.name, nip=company.nip, street=company.street,
                           postal_code=company.postal_code, city=company.city, email=email,
                           customer_type="CUSTOMER", source_ref=ref,
                           notes=f"Klient Sygnavo (rejestracja {clock.today_local():%Y-%m-%d}). Kontakt: {person}, {email}.")
            db.add(k)
            db.flush()
        plans = {p["key"]: p for p in plan_choices(db)}
        p = plans.get(org.chosen_plan) or {"name": org.chosen_plan or "Start", "month": 0, "year": 0}
        yearly = org.billing_period == "rok"
        price = p["year"] if yearly else p["month"]
        start = clock.to_local(org.trial_ends_at).date() if org.trial_ends_at else clock.today_local()
        brand = db.scalar(select(CompanyBrand).where(CompanyBrand.company_id == seller.id,
                                                     func.lower(CompanyBrand.name).like("%sygnavo%")))
        item = {"name": f"Abonament Sygnavo – plan {p['name']} ({'rok' if yearly else 'miesiąc'}, 1 osoba)",
                "quantity": "1", "unit": "szt.", "unit_price": f"{Decimal(price):.2f}", "vat_rate": "23", "product_id": None}
        db.add(RecurringInvoice(
            company_id=seller.id, name=f"Sygnavo – {company.name}"[:200], contractor_id=k.id, buyer_name=company.name,
            buyer_nip=company.nip, buyer_address=", ".join(x for x in (company.street,
                                                                       f"{company.postal_code} {company.city}".strip()) if x),
            items_json=json.dumps([item], ensure_ascii=False), prices_gross=False, payment_method="transfer",
            due_days=7, interval_months=12 if yearly else 1, day_of_month=min(start.day, 28), next_date=start,
            mode="draft", contract_status="new", email_to=email, active=False, invoicing=False,
            signed_date=clock.today_local(), start_date=start, brand_id=brand.id if brand else None, source_ref=ref,
            contract_notes=(f"Rejestracja w Sygnavo {clock.today_local():%d.%m.%Y}. Okres próbny planu {p['name']} do "
                            f"{start:%d.%m.%Y}, płatność {'rocznie' if yearly else 'miesięcznie'}. Po okresie próbnym "
                            "bez opłaty konto przechodzi na darmowy plan Start. Organizacja nr " + str(org.id) + "."),
        ))


def delete_contract(db: Session, org_id: int) -> None:
    """Przy usunieciu firmy z rejestracji: jej umowa i kontrahent utworzony przy rejestracji (gdy nie ma faktur)."""
    from . import tenancy
    from .models import Contractor, Invoice, RecurringInvoice

    with tenancy.scope(None):
        ref = source_ref(org_id)
        for r in db.scalars(select(RecurringInvoice).where(RecurringInvoice.source_ref == ref)):
            db.delete(r)
        db.flush()
        for k in db.scalars(select(Contractor).where(Contractor.source_ref == ref)):
            used = db.scalar(select(Invoice.id).where(Invoice.contractor_id == k.id).limit(1)) or \
                db.scalar(select(RecurringInvoice.id).where(RecurringInvoice.contractor_id == k.id).limit(1))
            if not used:
                db.delete(k)


# --- strony ------------------------------------------------------------------------------------


def user_org_plan(db: Session, user: User) -> str:
    org = db.get(Organisation, user.organisation_id)
    return (org.chosen_plan or FREE_PLAN) if org else FREE_PLAN


def _tpl(request: Request, name: str, ctx: dict, status: int = 200):
    from .main import templates

    return templates.TemplateResponse(request, name, ctx, status_code=status)


def _form_ctx(db: Session, values: dict, error: str | None = None) -> dict:
    return {"values": values, "error": error, "plans": plan_choices(db), "periods": PERIODS,
            "challenge": new_challenge(), "terms_url": config.TERMS_URL, "dpa_url": config.DPA_URL,
            "privacy_url": config.PRIVACY_URL, "terms_version": config.TERMS_VERSION, "turnstile": config.TURNSTILE_SITE_KEY, "trial_days": config.TRIAL_DAYS,
            "open": is_open()}


@router.get("/rejestracja")
def signup_form(request: Request, plan: str = "", okres: str = "", db: Session = Depends(get_db)):
    return _tpl(request, "signup.html", _form_ctx(db, {"plan": plan, "okres": okres or "miesiac"}),
                200 if is_open() else 503)


@router.get("/rejestracja/nip")
def signup_nip(request: Request, nip: str = "", db: Session = Depends(get_db)):
    """Dane firmy po NIP do formularza (bez logowania, z limitem prob)."""
    if not is_open():
        return JSONResponse({"error": "Rejestracja jest chwilowo wyłączona."}, status_code=503)
    if not hit(db, f"nip:{_ip(request)}", LIMIT_NIP_IP):
        db.commit()
        return JSONResponse({"error": "Za dużo sprawdzeń. Spróbuj za godzinę albo wpisz dane ręcznie."},
                            status_code=429)
    db.commit()
    try:
        data = nip_lookup.company_data(nip, db)
    except nip_lookup.NipLookupError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    if _nip_taken(db, data["nip"]):
        data["taken"] = True
    return JSONResponse(data)


@router.post("/rejestracja")
async def signup_submit(request: Request, db: Session = Depends(get_db)):
    form = dict(await request.form())
    if not is_open():
        return _tpl(request, "signup.html", _form_ctx(db, {}), 503)
    values = {k: (form.get(k) or "") for k in ("nip", "name", "street", "postal_code", "city", "person", "email",
                                               "plan", "okres", "bank_account")}
    if not captcha_ok(request, form):
        return _tpl(request, "signup.html",
                    _form_ctx(db, values, "Nie udało się potwierdzić, że jesteś człowiekiem. Spróbuj jeszcze raz."), 400)
    data, error = validate(db, form)
    data["bank_account"] = nip_lookup.fmt_account(nip_lookup.clean_account(values["bank_account"])) \
        if values["bank_account"].strip() else ""
    if error:
        return _tpl(request, "signup.html", _form_ctx(db, {**values, **data}, error), 400)
    if not hit(db, f"signup:{_ip(request)}", LIMIT_SIGNUP_IP) or \
            not hit(db, "signup-mail:" + hashlib.sha256(data["email"].encode()).hexdigest()[:20], LIMIT_SIGNUP_EMAIL):
        db.commit()
        return _tpl(request, "signup.html",
                    _form_ctx(db, {**values, **data}, "Za dużo rejestracji z tego miejsca. Spróbuj za godzinę."), 429)
    s = create_signup(db, data, form.get("password") or "")
    db.commit()
    return _tpl(request, "signup_sent.html", {"email": s.email, "test_link": f"/rejestracja/potwierdz/{make_token(s)}" if config.TEST_PANEL else ""})


@router.get("/rejestracja/potwierdz/{token}")
def confirm_page(token: str, request: Request, db: Session = Depends(get_db)):
    s = signup_for_token(db, token)
    state = "bad" if s is None else "done" if s.confirmed_at else "expired" if s.expires_at < now() else "ok"
    name = json.loads(s.data_json or "{}").get("name", "") if s else ""
    return _tpl(request, "signup_confirm.html", {"state": state, "token": token, "name": name, "error": None},
                200 if state in ("ok", "done") else 410)


@router.post("/rejestracja/potwierdz/{token}")
def confirm(token: str, request: Request, db: Session = Depends(get_db)):
    if not hit(db, f"confirm:{_ip(request)}", LIMIT_CONFIRM_IP):
        db.commit()
        return _tpl(request, "signup_confirm.html", {"state": "bad", "token": token, "name": "",
                                                     "error": "Za dużo prób. Spróbuj za godzinę."}, 429)
    s = signup_for_token(db, token)
    if s is None or s.confirmed_at or s.expires_at < now():
        db.commit()
        return RedirectResponse(f"/rejestracja/potwierdz/{token}", status_code=303)
    try:
        user = activate(db, s)
    except ValueError as e:
        db.rollback()
        return _tpl(request, "signup_confirm.html", {"state": "bad", "token": token, "name": "", "error": str(e)}, 409)
    db.commit()
    from .users import start_session

    request.session.clear()
    start_session(request, user)
    plan = features.plan_names(db).get(user_org_plan(db, user), ("", ""))[0]
    request.session["flash"] = (f"Witaj w Sygnavo! Przez {config.TRIAL_DAYS} dni masz za darmo plan {plan}. "
                                "Zacznij od Ustawień firmy: logo, konto bankowe i numeracja faktur.")
    return RedirectResponse("/", status_code=303)
