"""Uzytkownicy, role i organizacje (etap B architektury SaaS).

Kazdy uzytkownik nalezy do jednej organizacji i widzi tylko jej firmy. Rola decyduje o dostepnych
czesciach programu. Pierwsze logowanie starym loginem z .env (ADMIN_LOGIN) tworzy konto wlasciciela,
wiec przejscie z jednego loginu na konta uzytkownikow jest niewidoczne.
"""
from __future__ import annotations

import datetime as dt
import hmac
import re

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import config
from . import password as pw
from .db import get_db
from .models import AppSetting, Company, Organisation, User
from .services import audit

ROLES = {
    "wlasciciel": "Właściciel",
    "ksiegowosc": "Księgowość",
    "handlowiec": "Handlowiec",
    "magazyn": "Magazyn / serwis",
    "recepcja": "Recepcja",
    "sprzatanie": "Sprzątanie",
}
# Recepcja (wlasciciel 5.12.2026): konto osoby z recepcji salonu/gabinetu widzi tylko modul Recepcja.
# Rola do wyboru tylko, gdy organizacja ma wlaczony modul "wizyty".
RECEPTION_ROLE = "recepcja"
# Sprzatanie (modul Apartamenty, wlasciciel 5.12.2026): osoba sprzatajaca widzi tylko swoje sprzatania na telefonie.
# Rola do wyboru tylko przy wlaczonym module "apartamenty"; konto nie placi ceny planu (app/plan_change.py).
CLEANER_ROLE = "sprzatanie"
# Rola konta zakladanego z karty pracownika (modul Pracownicy). Nie ma jej w ROLES: nie wybiera sie jej na liscie
# uzytkownikow i nie da sie na nia zmienic innego konta; konto "Pracownik" nie placi ceny planu (app/plan_change.py).
EMPLOYEE_ROLE = "pracownik"
ROLE_LABELS = {**ROLES, EMPLOYEE_ROLE: "Pracownik (tylko własny panel)"}
ROLE_HINTS = {
    "wlasciciel": "Wszystko, także użytkownicy, Claude i ustawienia.",
    "ksiegowosc": "Faktury, koszty, bank, należności i ustawienia firmy. Bez zarządzania użytkownikami.",
    "handlowiec": "Kontrahenci, oferty, faktury, umowy, zadania. Bez banku, kosztów i ustawień.",
    "magazyn": "Magazyn (WZ/PZ), zamówienia, produkty, sprzęt i serwis, zadania.",
    "recepcja": "Tylko Recepcja: kalendarz wizyt, klientki, wolne terminy i grafik; przy module Apartamenty także "
                "kalendarz rezerwacji i sprzątanie. Bez faktur, banku i ustawień.",
    "sprzatanie": "Tylko własne sprzątania na telefonie (apartamenty do posprzątania, lista kontrolna, zdjęcie "
                  "usterki). Bez opłaty za konto.",
}

# Sciezki zawsze dostepne po zalogowaniu.
_COMMON = ("/konto", "/logout", "/firma/", "/static", "/zdjecia", "/sw.js", "/pomoc/", "/operator", "/szukaj/")
# Czego rola NIE moze (prefiksy sciezek). Wlasciciel moze wszystko.
_DENY = {
    "ksiegowosc": ("/ustawienia/uzytkownicy", "/ustawienia/import", "/dostep", "/import"),
    "handlowiec": ("/ustawienia", "/dostep", "/import", "/bank", "/koszty", "/dziennik", "/naleznosci", "/raporty",
                   "/pracownicy"),
    # Recepcja prowadzi rezerwacje i sprzatanie, ale nie zmienia apartamentow ani cennika (to szef).
    RECEPTION_ROLE: ("/apartamenty/lista", "/apartamenty/nowy", "/apartamenty/ceny"),
}
# Magazyn: tylko to, co jest tu wymienione.
_ALLOW_ONLY = {
    "magazyn": ("/start", "/wz", "/produkty", "/sprzet", "/zadania", "/kalendarz", "/zamowienia", "/moj"),
    RECEPTION_ROLE: ("/wizyty", "/ustawienia/grafik", "/ustawienia/kolumny", "/apartamenty", "/sprzatanie"),
}
# Strona startowa roli zamiast pulpitu firmy (pulpit pokazuje faktury i pieniadze).
HOME = {RECEPTION_ROLE: "/wizyty", CLEANER_ROLE: "/sprzatanie"}
# Pracownik: tylko wlasny panel i konto; zadnych wspolnych stron z danymi firmy (wyszukiwarka, zdjecia, zmiana firmy).
_ONLY = {
    EMPLOYEE_ROLE: ("/moj", "/konto", "/logout", "/static", "/sw.js", "/pomoc/", "/firma/logo",
                    "/ustawienia/kolumny"),  # szerokosci kolumn tabel: zapis tylko dla tej osoby
    CLEANER_ROLE: ("/sprzatanie", "/konto", "/logout", "/static", "/sw.js", "/pomoc/", "/firma/logo"),
}

MAX_FAILED = 5
LOCK_TIME = dt.timedelta(minutes=15)
LOGIN_RE = re.compile(r"^[a-z0-9._@-]{3,80}$")

router = APIRouter()


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(tzinfo=None)


def can_open(role: str | None, path: str) -> bool:
    """Czy rola moze otworzyc te strone programu."""
    role = role or "wlasciciel"
    if role in _ONLY:
        return path == "/" or path.startswith(_ONLY[role])
    if role == "wlasciciel" or path == "/" or path.startswith(_COMMON):
        return True
    if role in _ALLOW_ONLY:
        return path.startswith(_ALLOW_ONLY[role]) and not path.startswith(_DENY.get(role, ()))
    if role not in _DENY:
        return False  # nieznana rola: nic poza wspolnymi stronami
    return not path.startswith(_DENY[role])


# --- organizacje ---------------------------------------------------------------


def ensure_default_org(db: Session) -> None:
    """Firmy bez organizacji (swieza baza po seed) trafiaja do pierwszej organizacji."""
    orphans = db.scalars(select(Company).where(Company.organisation_id.is_(None)).order_by(Company.id)).all()
    if not orphans:
        return
    org = db.scalar(select(Organisation).order_by(Organisation.id))
    if org is None:
        org = Organisation(name=orphans[0].short_name or "Moja organizacja")
        db.add(org)
        db.flush()
    for c in orphans:
        c.organisation_id = org.id
    db.commit()


def org_companies(db: Session, org_id: int | None) -> list[Company]:
    q = select(Company).order_by(Company.id)
    if org_id is not None:
        q = q.where(Company.organisation_id == org_id)
    return list(db.scalars(q))


def session_companies(db: Session, session) -> list[Company]:
    """Firmy, ktore zalogowana osoba widzi. Konto pracownika (modul Pracownicy) widzi tylko firmy, w ktorych ma
    aktywna karte pracownika, a nie wszystkie firmy organizacji (wlasciciel 5.12.2026: "pracownik widzi dwie firmy?")."""
    org_id = session.get("org_id")
    if session.get("role") != EMPLOYEE_ROLE:
        return org_companies(db, org_id)
    from .models import Employee
    ids = select(Employee.company_id).where(Employee.user_id == (session.get("user_id") or 0),
                                            Employee.active.is_(True))
    q = select(Company).where(Company.id.in_(ids)).order_by(Company.id)
    if org_id is not None:
        q = q.where(Company.organisation_id == org_id)
    return list(db.scalars(q.execution_options(skip_tenant_filter=True)))


# --- logowanie -------------------------------------------------------------------


def _by_login(db: Session, login: str) -> User | None:
    """Logujemy sie adresem e-mail (albo dawnym loginem, np. "admin")."""
    key = login.strip().lower()
    if not key:
        return None
    user = db.scalar(select(User).where(func.lower(User.login) == key))
    return user or db.scalar(select(User).where(func.lower(User.email) == key))


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$")


def _operator_address(email: str) -> bool:
    """Adres operatora Sygnavo: konto z takim loginem lub e-mailem widzi Panel Sygnavo (dane wszystkich firm)."""
    return email.strip().lower() in set(config.OPERATORS) | {config.ADMIN_LOGIN.lower()}


def _blocked_operator_address(db: Session, request: Request, email: str) -> bool:
    """Klient (nie operator) nie moze dac adresu operatora zadnemu kontu w swojej organizacji."""
    from .operator_panel import is_operator  # unikamy importu cyklicznego

    return _operator_address(email) and not is_operator(db, request)


def _email_taken(db: Session, email: str, without: int | None = None) -> bool:
    q = select(User.id).where(or_(func.lower(User.email) == email, func.lower(User.login) == email))
    if without is not None:
        q = q.where(User.id != without)
    return db.scalar(q.limit(1)) is not None


def _bootstrap_owner(db: Session, login: str, password: str) -> User | None:
    """Stary login z .env: przy pierwszym udanym logowaniu zakladamy konto wlasciciela."""
    if not pw.check_login(db, login, password):
        return None
    ensure_default_org(db)
    org = db.scalar(select(Organisation).order_by(Organisation.id))
    if org is None:
        org = Organisation(name="Moja organizacja")
        db.add(org)
        db.flush()
    row = db.get(AppSetting, pw.KEY)
    user = User(organisation_id=org.id, login=login.strip().lower(), name="Właściciel", role="wlasciciel",
                password_hash=row.value if row and row.value else pw.hash_password(password))
    db.add(user)
    db.flush()
    audit(db, f"www ({user.login})", "user.bootstrap", "Utworzono konto właściciela z dotychczasowego loginu")
    return user


def authenticate(db: Session, login: str, password: str) -> User | None:
    """Sprawdza login i haslo. Po 5 blednych probach konto jest blokowane na 15 minut."""
    user = _by_login(db, login)
    if user is None:
        if hmac.compare_digest(login.strip().lower(), config.ADMIN_LOGIN.lower()):
            user = _bootstrap_owner(db, config.ADMIN_LOGIN, password)
            if user is not None:
                user.last_login_at = now()
                db.commit()
            return user
        pw.hash_password("x")  # taki sam czas odpowiedzi dla nieznanego loginu
        return None
    if user.locked_until and user.locked_until > now():
        return None
    org = db.get(Organisation, user.organisation_id)
    if not pw._verify_hash(password, user.password_hash) or not user.active or org is None or org.status != "active":
        user.failed_logins = (user.failed_logins or 0) + 1
        if user.failed_logins >= MAX_FAILED:
            user.locked_until = now() + LOCK_TIME
            user.failed_logins = 0
        db.commit()
        return None
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now()
    db.commit()
    return user


def start_session(request: Request, user: User) -> None:
    request.session["user"] = user.login
    request.session["user_id"] = user.id
    request.session["org_id"] = user.organisation_id
    request.session["role"] = user.role


def refresh_session(db: Session, request: Request) -> bool:
    """Wywolywane przy kazdym zapytaniu zalogowanej osoby. False = sesja niewazna (konto wylaczone)."""
    uid = request.session.get("user_id")
    if uid is None:
        # Sesja sprzed etapu B (tylko "user"): dopinamy konto o tym loginie albo zakladamy wlasciciela.
        login = request.session.get("user", "")
        user = _by_login(db, login)
        if user is None and hmac.compare_digest(login.lower(), config.ADMIN_LOGIN.lower()):
            ensure_default_org(db)
            org = db.scalar(select(Organisation).order_by(Organisation.id))
            row = db.get(AppSetting, pw.KEY)
            if org is not None:
                user = User(organisation_id=org.id, login=login.lower(), name="Właściciel", role="wlasciciel",
                            password_hash=row.value if row and row.value else pw.hash_password(config.ADMIN_PASSWORD))
                db.add(user)
                db.commit()
        if user is None:
            return False
    else:
        user = db.get(User, uid)
    if user is None or not user.active:
        return False
    org = db.get(Organisation, user.organisation_id)
    if org is None or org.status != "active":
        return False
    start_session(request, user)
    return True


def change_password(db: Session, user: User, old: str, new: str, repeat: str) -> None:
    if not pw._verify_hash(old, user.password_hash):
        raise ValueError("Obecne hasło jest niepoprawne.")
    if new != repeat:
        raise ValueError("Nowe hasła nie są takie same.")
    if len(new) < pw.MIN_LEN:
        raise ValueError(f"Nowe hasło musi mieć co najmniej {pw.MIN_LEN} znaków.")
    if new == old:
        raise ValueError("Nowe hasło musi być inne niż obecne.")
    user.password_hash = pw.hash_password(new)
    user.must_change_password = False


# --- zarzadzanie uzytkownikami (tylko wlasciciel) -----------------------------------------


def _owner(request: Request, db: Session) -> User:
    user = db.get(User, request.session.get("user_id") or 0)
    if user is None or user.role != "wlasciciel":
        raise HTTPException(403, "Użytkownikami zarządza tylko właściciel.")
    return user


def _member(db: Session, owner: User, user_id: int) -> User:
    u = db.get(User, user_id)
    if u is None or u.organisation_id != owner.organisation_id:
        raise HTTPException(404)
    return u


def _owners_left(db: Session, org_id: int, without: int) -> int:
    return db.scalar(select(func.count(User.id)).where(
        User.organisation_id == org_id, User.role == "wlasciciel", User.active.is_(True), User.id != without)) or 0


def _page(request: Request, db: Session, owner: User, **ctx):
    from .main import render  # unikamy importu cyklicznego

    people = db.scalars(select(User).where(User.organisation_id == owner.organisation_id).order_by(User.login)).all()
    roles = _roles_for(db, owner.organisation_id)
    return render(request, db, "users.html", people=people, roles=roles, role_hints=ROLE_HINTS, me=owner,
                  role_labels=ROLE_LABELS, **ctx)


def _roles_for(db: Session, org_id: int | None) -> dict[str, str]:
    """Role do wyboru: "Recepcja" tylko przy wlaczonym module Recepcja (albo gdy ktos juz ma te role)."""
    from . import features

    org = db.get(Organisation, org_id or 0)

    def has(role: str) -> bool:
        return db.scalar(select(User.id).where(User.organisation_id == org_id, User.role == role).limit(1)) is not None

    out = dict(ROLES)
    if not (features.enabled(org, "wizyty") or features.enabled(org, "apartamenty") or has(RECEPTION_ROLE)):
        out.pop(RECEPTION_ROLE)
    if not (features.enabled(org, "apartamenty") or has(CLEANER_ROLE)):
        out.pop(CLEANER_ROLE)
    return out


@router.get("/ustawienia/uzytkownicy")
def users_list(request: Request, db: Session = Depends(get_db)):
    return _page(request, db, _owner(request, db))


@router.post("/ustawienia/uzytkownicy")
def users_add(request: Request, login: str = Form(""), name: str = Form(""), email: str = Form(""),
              role: str = Form("handlowiec"), password: str = Form(""), db: Session = Depends(get_db)):
    owner = _owner(request, db)
    # Loginem jest adres e-mail.
    email = (email or login).strip().lower()
    login = email
    error = None
    if not EMAIL_RE.match(email) or len(email) > 80:
        error = "Podaj poprawny adres e-mail: to będzie login tej osoby."
    elif _email_taken(db, email) or _blocked_operator_address(db, request, email):
        error = "Ten adres e-mail ma już konto."
    elif role not in _roles_for(db, owner.organisation_id):
        error = "Wybierz rolę."
    elif len(password) < pw.MIN_LEN:
        error = f"Hasło startowe musi mieć co najmniej {pw.MIN_LEN} znaków."
    if error:
        return _page(request, db, owner, error=error, form=dict(login=login, name=name, email=email, role=role))
    db.add(User(organisation_id=owner.organisation_id, login=login, name=name.strip()[:200], email=email.strip()[:200],
                role=role, password_hash=pw.hash_password(password), must_change_password=True))
    audit(db, f"www ({owner.login})", "user.add", f"Dodano użytkownika {login} ({ROLES[role]})")
    db.commit()
    request.session["flash"] = f"Dodano użytkownika {login}. Przy pierwszym logowaniu zmieni hasło."
    return RedirectResponse("/ustawienia/uzytkownicy", status_code=303)


@router.post("/ustawienia/uzytkownicy/{user_id}")
def users_edit(user_id: int, request: Request, name: str = Form(""), email: str = Form(""), role: str = Form(""),
               active: str = Form(""), db: Session = Depends(get_db)):
    owner = _owner(request, db)
    u = _member(db, owner, user_id)
    email = email.strip().lower()
    if email and (not EMAIL_RE.match(email) or _email_taken(db, email, without=u.id)
                  or (email != (u.email or "").lower() and _blocked_operator_address(db, request, email))):
        return _page(request, db, owner, error="Ten adres e-mail jest niepoprawny albo ma już inne konto.")
    # Konto pracownika zostaje kontem pracownika (zarzadza nim karta pracownika), innego konta nie da sie nim zrobic.
    new_role = u.role if u.role == EMPLOYEE_ROLE else (role if role in _roles_for(db, owner.organisation_id) else u.role)
    new_active = active == "1"
    if (u.role == "wlasciciel" and (new_role != "wlasciciel" or not new_active)
            and _owners_left(db, owner.organisation_id, u.id) == 0):
        return _page(request, db, owner, error="Organizacja musi mieć co najmniej jednego aktywnego właściciela.")
    u.name, u.email, u.role, u.active = name.strip()[:200], email[:200], new_role, new_active
    audit(db, f"www ({owner.login})", "user.edit",
          f"Użytkownik {u.login}: rola {ROLE_LABELS.get(u.role, u.role)}, {'aktywny' if u.active else 'wyłączony'}")
    db.commit()
    request.session["flash"] = f"Zapisano: {u.login}."
    return RedirectResponse("/ustawienia/uzytkownicy", status_code=303)


@router.post("/ustawienia/uzytkownicy/{user_id}/haslo")
def users_reset_password(user_id: int, request: Request, password: str = Form(""), db: Session = Depends(get_db)):
    owner = _owner(request, db)
    u = _member(db, owner, user_id)
    if len(password) < pw.MIN_LEN:
        return _page(request, db, owner, error=f"Hasło musi mieć co najmniej {pw.MIN_LEN} znaków.")
    u.password_hash = pw.hash_password(password)
    u.must_change_password = u.id != owner.id
    u.failed_logins, u.locked_until = 0, None
    if u.id != owner.id:
        from . import recovery
        recovery.notify_access_change(u, "Nadano nowe hasło", f"właściciel firmy {owner.login}")
    audit(db, f"www ({owner.login})", "user.password", f"Nadano nowe hasło użytkownikowi {u.login}")
    db.commit()
    request.session["flash"] = f"Nowe hasło dla {u.login} zapisane."
    return RedirectResponse("/ustawienia/uzytkownicy", status_code=303)


# --- weryfikacja dwuetapowa (TOTP) ------------------------------------------------------

TWO_FA_TTL = dt.timedelta(minutes=5)


def has_2fa(user: User) -> bool:
    return bool(user.totp_secret_enc)


def _secret(user: User) -> str:
    from . import secretbox

    return secretbox.open_(user.totp_secret_enc) if user.totp_secret_enc else ""


def begin_2fa_login(request: Request, user: User, nxt: str | None) -> None:
    """Haslo poprawne, ale konto ma 2FA: sesja jeszcze nie jest zalogowana, czeka na kod."""
    request.session.clear()
    request.session["2fa_uid"] = user.id
    request.session["2fa_at"] = now().isoformat()
    if nxt:
        request.session["next"] = nxt


@router.get("/login/kod")
def login_code_form(request: Request):
    from .main import templates

    if not request.session.get("2fa_uid"):
        return RedirectResponse("/login", status_code=303)
    return templates.TemplateResponse(request, "login_code.html", {"error": None})


@router.post("/login/kod")
def login_code(request: Request, code: str = Form(""), db: Session = Depends(get_db)):
    from .main import templates

    uid, at = request.session.get("2fa_uid"), request.session.get("2fa_at", "")
    user = db.get(User, uid or 0)
    try:
        fresh = now() - dt.datetime.fromisoformat(at) < TWO_FA_TTL
    except ValueError:
        fresh = False
    if user is None or not user.active or not fresh or (user.locked_until and user.locked_until > now()):
        request.session.clear()
        return RedirectResponse("/login", status_code=303)
    from . import recovery, totp

    backup = recovery.looks_like_backup_code(code)
    ok = recovery.use_code(user, code) if backup else totp.verify(_secret(user), code)
    if not ok:
        user.failed_logins = (user.failed_logins or 0) + 1
        if user.failed_logins >= MAX_FAILED:
            user.locked_until, user.failed_logins = now() + LOCK_TIME, 0
            db.commit()
            request.session.clear()
            return RedirectResponse("/login", status_code=303)
        db.commit()
        return templates.TemplateResponse(request, "login_code.html", {"error": "Zły kod. Spróbuj ponownie."},
                                          status_code=401)
    user.failed_logins, user.last_login_at = 0, now()
    if backup:
        audit(db, f"www ({user.login})", "user.2fa_backup",
              f"Logowanie kodem zapasowym, zostało {recovery.codes_left(user)}")
    db.commit()
    nxt = request.session.get("next")
    request.session.clear()
    start_session(request, user)
    if backup:
        left = recovery.codes_left(user)
        request.session["flash"] = (f"Zalogowano kodem zapasowym. Zostało kodów: {left}. "
                                    "Jeśli zgubiłeś telefon, wyłącz i włącz ponownie weryfikację dwuetapową w Konto.")
        return RedirectResponse("/konto#2fa", status_code=303)
    if user.must_change_password:
        request.session["must_change"] = True
        return RedirectResponse("/konto", status_code=303)
    return RedirectResponse(nxt if nxt and nxt.startswith("/") and not nxt.startswith("//") else "/", status_code=303)


def account_context(request: Request, db: Session) -> dict:
    """Dane do strony Konto: stan 2FA i kod QR przy wlaczaniu."""
    from . import totp

    user = db.get(User, request.session.get("user_id") or 0)
    from . import recovery

    ctx = {"me": user, "has_2fa": bool(user and has_2fa(user)), "totp_qr": None, "totp_secret": None,
           "codes_left": recovery.codes_left(user) if user else 0, "new_codes": None, "codes_txt": ""}
    pending = request.session.get("totp_pending")
    if user is not None and pending and not has_2fa(user):
        ctx["totp_qr"] = totp.qr_svg(totp.uri(pending, user.login))
        ctx["totp_secret"] = pending
    return ctx


def _account_page(request: Request, db: Session, **extra):
    from .main import render

    return render(request, db, "account.html", **{**account_context(request, db), **extra})


@router.post("/konto/2fa/start")
def two_fa_start(request: Request, db: Session = Depends(get_db)):
    from . import totp

    request.session["totp_pending"] = totp.new_secret()
    return RedirectResponse("/konto#2fa", status_code=303)


@router.post("/konto/2fa/wlacz")
def two_fa_enable(request: Request, code: str = Form(""), db: Session = Depends(get_db)):
    from . import secretbox, totp

    user = db.get(User, request.session.get("user_id") or 0)
    pending = request.session.get("totp_pending")
    if user is None or not pending:
        return RedirectResponse("/konto", status_code=303)
    if not totp.verify(pending, code):
        return _account_page(request, db, error_2fa="Kod się nie zgadza. Sprawdź, czy zegar w telefonie jest dobrze ustawiony.")
    from . import recovery

    user.totp_secret_enc = secretbox.seal(pending)
    request.session.pop("totp_pending", None)
    codes = recovery.new_codes(user)
    audit(db, f"www ({user.login})", "user.2fa", "Włączono weryfikację dwuetapową")
    db.commit()
    # Kody pokazujemy tylko w tej odpowiedzi (nie w sesji i nie w bazie).
    request.session["flash"] = "Weryfikacja dwuetapowa włączona. Zapisz kody zapasowe poniżej."
    return _account_page(request, db, new_codes=codes, codes_txt=recovery.codes_txt(user, codes))


@router.post("/konto/2fa/kody")
def two_fa_new_codes(request: Request, code: str = Form(""), db: Session = Depends(get_db)):
    """Nowy komplet kodow zapasowych (stare przestaja dzialac). Wymaga kodu z telefonu."""
    from . import recovery, totp

    user = db.get(User, request.session.get("user_id") or 0)
    if user is None or not has_2fa(user):
        return RedirectResponse("/konto", status_code=303)
    if not totp.verify(_secret(user), code):
        return _account_page(request, db, error_2fa="Zły kod z telefonu. Kody zapasowe bez zmian.")
    codes = recovery.new_codes(user)
    audit(db, f"www ({user.login})", "user.2fa", "Utworzono nowe kody zapasowe")
    db.commit()
    request.session["flash"] = "Nowe kody zapasowe gotowe. Poprzednie już nie działają."
    return _account_page(request, db, new_codes=codes, codes_txt=recovery.codes_txt(user, codes))


@router.post("/konto/email-zapasowy")
def recovery_email(request: Request, email: str = Form(""), db: Session = Depends(get_db)):
    user = db.get(User, request.session.get("user_id") or 0)
    if user is None:
        return RedirectResponse("/login", status_code=303)
    email = email.strip().lower()
    if email and (not EMAIL_RE.match(email) or len(email) > 200):
        return _account_page(request, db, error_recovery="Podaj poprawny adres e-mail.")
    user.recovery_email = email
    audit(db, f"www ({user.login})", "user.recovery_email",
          "Ustawiono zapasowy e-mail" if email else "Usunięto zapasowy e-mail")
    db.commit()
    request.session["flash"] = "Zapisano zapasowy e-mail." if email else "Usunięto zapasowy e-mail."
    return RedirectResponse("/konto#odzyskiwanie", status_code=303)


@router.post("/konto/2fa/wylacz")
def two_fa_disable(request: Request, code: str = Form(""), db: Session = Depends(get_db)):
    from . import totp

    user = db.get(User, request.session.get("user_id") or 0)
    if user is None or not has_2fa(user):
        return RedirectResponse("/konto", status_code=303)
    if not totp.verify(_secret(user), code):
        return _account_page(request, db, error_2fa="Zły kod. Weryfikacja dwuetapowa nadal jest włączona.")
    user.totp_secret_enc, user.recovery_codes = "", ""
    audit(db, f"www ({user.login})", "user.2fa", "Wyłączono weryfikację dwuetapową")
    db.commit()
    request.session["flash"] = "Weryfikacja dwuetapowa wyłączona."
    return RedirectResponse("/konto", status_code=303)


@router.post("/ustawienia/uzytkownicy/{user_id}/2fa-reset")
def users_reset_2fa(user_id: int, request: Request, db: Session = Depends(get_db)):
    """Zgubiony telefon: wlasciciel wylacza 2FA tej osobie, ona wlacza ja ponownie na nowym telefonie."""
    owner = _owner(request, db)
    u = _member(db, owner, user_id)
    u.totp_secret_enc, u.recovery_codes = "", ""
    if u.id != owner.id:
        from . import recovery
        recovery.notify_access_change(u, "Wyłączono weryfikację dwuetapową", f"właściciel firmy {owner.login}")
    audit(db, f"www ({owner.login})", "user.2fa", f"Wyłączono weryfikację dwuetapową użytkownikowi {u.login}")
    db.commit()
    request.session["flash"] = f"Weryfikacja dwuetapowa dla {u.login} wyłączona."
    return RedirectResponse("/ustawienia/uzytkownicy", status_code=303)


@router.post("/ustawienia/uzytkownicy/{user_id}/link")
def users_send_reset_link(user_id: int, request: Request, db: Session = Depends(get_db)):
    """Wlasciciel wysyla osobie z firmy link do ustawienia nowego hasla (nie zna i nie widzi jej hasla)."""
    from . import recovery

    owner = _owner(request, db)
    u = _member(db, owner, user_id)
    if not recovery.recipients(u):
        return _page(request, db, owner, error=f"{u.login} nie ma adresu e-mail. Ustaw hasło ręcznie.")
    recovery.start_reset(db, u)
    audit(db, f"www ({owner.login})", "user.reset_request", f"Wysłano link do zmiany hasła: {u.login}")
    db.commit()
    request.session["flash"] = f"Link do zmiany hasła wyjdzie do {u.login} w ciągu minuty."
    return RedirectResponse("/ustawienia/uzytkownicy", status_code=303)
