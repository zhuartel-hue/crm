"""Odzyskiwanie dostepu do konta (dla kazdego uzytkownika kazdej organizacji).

1. "Nie pamietam hasla" na stronie logowania: osoba podaje swoj e-mail, a zadanie w tle
   ("account-mail", app/jobs.py) wysyla link na e-mail konta i na zapasowy e-mail (Konto).
   Link jest jednorazowy i wazny 30 minut. W bazie trzymamy tylko losowy nonce; sam link to podpis
   HMAC (SECRET_KEY) z id konta, nonce i obecnego skrotu hasla, wiec po zmianie hasla przestaje dzialac.
   Strona zawsze odpowiada tak samo, niezaleznie od tego, czy konto istnieje.
   Zmiana hasla linkiem NIE wylacza 2FA: przy logowaniu nadal trzeba podac kod z telefonu albo kod zapasowy.
2. Kody zapasowe 2FA: 10 jednorazowych kodow pokazanych raz po wlaczeniu 2FA (do pobrania jako .txt).
   W bazie tylko ich skroty. Kod zapasowy zastepuje kod z telefonu przy logowaniu.
3. Gdy zawiedzie wszystko: komenda awaryjna na serwerze, `python -m app.konto_awaryjne`
   (docs/wiedza/moduly/odzyskiwanie-dostepu.md).

Maile wychodza ze skrzynki o adresie SYSTEM_MAIL_FROM (domyslnie info@sygnavo.com) podlaczonej w Poczcie.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import logging
import secrets
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import config
from . import password as pw
from .db import get_db
from .models import MailAccount, User
from .services import audit

log = logging.getLogger("sygnavo.account-mail")
_WARSAW = ZoneInfo("Europe/Warsaw")
RESET_TTL = dt.timedelta(minutes=30)
RESET_COOLDOWN = dt.timedelta(minutes=2)
CODES_COUNT = 10
_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # bez 0/o, 1/l/i

router = APIRouter()


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(tzinfo=None)


# --- kody zapasowe 2FA --------------------------------------------------------------


def _norm(code: str) -> str:
    return "".join(ch for ch in (code or "").lower() if ch.isalnum())


def _code_hash(user_id: int, code: str) -> str:
    return hashlib.sha256(f"sygnavo-kod:{user_id}:{_norm(code)}".encode()).hexdigest()


def temp_password() -> str:
    """Haslo tymczasowe (16 znakow, bez mylacych sie znakow). Pokazujemy je tylko raz."""
    alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(16))


def new_codes(user: User) -> list[str]:
    """Nowy komplet kodow (stare przestaja dzialac). Zwraca jawne kody: pokazujemy je tylko raz."""
    codes = []
    for _ in range(CODES_COUNT):
        raw = "".join(secrets.choice(_ALPHABET) for _ in range(10))
        codes.append(f"{raw[:5]}-{raw[5:]}")
    user.recovery_codes = json.dumps([_code_hash(user.id, c) for c in codes])
    return codes


def _hashes(user: User) -> list[str]:
    try:
        data = json.loads(user.recovery_codes or "[]")
    except ValueError:
        return []
    return [h for h in data if isinstance(h, str)]


def codes_left(user: User) -> int:
    return len(_hashes(user))


def looks_like_backup_code(code: str) -> bool:
    return len(_norm(code)) == 10 and not _norm(code).isdigit()


def use_code(user: User, code: str) -> bool:
    """Sprawdza kod zapasowy; poprawny zostaje zuzyty."""
    if not looks_like_backup_code(code):
        return False
    want = _code_hash(user.id, code)
    left = _hashes(user)
    for h in left:
        if hmac.compare_digest(h, want):
            left.remove(h)
            user.recovery_codes = json.dumps(left)
            return True
    return False


def codes_txt(user: User, codes: list[str]) -> str:
    lines = ["Sygnavo - kody zapasowe weryfikacji dwuetapowej", f"Konto: {user.login}",
             f"Utworzono: {now():%Y-%m-%d %H:%M} UTC", "",
             "Kazdy kod dziala tylko raz. Wpisz go przy logowaniu zamiast kodu z telefonu.",
             "Trzymaj je w bezpiecznym miejscu (np. menedzer hasel), nie w telefonie z aplikacja do kodow.", ""]
    return "\n".join(lines + codes) + "\n"


# --- link "Nie pamietam hasla" ---------------------------------------------------------


def _sign(user: User) -> str:
    msg = f"{user.id}:{user.reset_nonce}:{user.password_hash}".encode()
    return hmac.new(config.SECRET_KEY.encode(), msg, hashlib.sha256).hexdigest()[:40]


def make_token(user: User) -> str:
    return f"{user.id}.{user.reset_nonce}.{_sign(user)}"


def recipients(user: User) -> list[str]:
    out = []
    for addr in (user.email, user.login if "@" in user.login else "", user.recovery_email):
        addr = (addr or "").strip().lower()
        if addr and "@" in addr and addr not in out:
            out.append(addr)
    return out


def start_reset(db: Session, user: User) -> None:
    """Nowy jednorazowy link (poprzedni przestaje dzialac) i zlecenie wysylki."""
    user.reset_nonce = secrets.token_hex(16)
    user.reset_expires = now() + RESET_TTL
    user.reset_requested_at = now()
    user.reset_mail_pending = True


def request_reset(db: Session, login: str) -> None:
    """Zaklada jednorazowy link i zleca wysylke. Nic nie zwraca (nie zdradzamy, czy konto istnieje)."""
    from .users import _by_login

    user = _by_login(db, login)
    if user is None:
        key = (login or "").strip().lower()
        user = db.scalar(select(User).where(func.lower(User.recovery_email) == key)) if "@" in key else None
    if user is None or not user.active or not recipients(user):
        return
    if user.reset_requested_at and now() - user.reset_requested_at < RESET_COOLDOWN:
        return  # nie zasypujemy skrzynki
    start_reset(db, user)
    audit(db, "www (logowanie)", "user.reset_request", f"Prośba o link do zmiany hasła: {user.login}")
    db.commit()


def user_for_token(db: Session, token: str) -> User | None:
    try:
        uid, nonce, sig = (token or "").split(".")
        user = db.get(User, int(uid))
    except (ValueError, TypeError):
        return None
    if (user is None or not user.active or not user.reset_nonce or not nonce
            or not hmac.compare_digest(user.reset_nonce, nonce) or not hmac.compare_digest(_sign(user), sig)):
        return None
    if not user.reset_expires or user.reset_expires < now():
        return None
    return user


def system_mailbox(db: Session) -> MailAccount | None:
    if not config.SYSTEM_MAIL_FROM:
        return None
    return db.scalar(select(MailAccount).where(MailAccount.active.is_(True),
                                                func.lower(MailAccount.email) == config.SYSTEM_MAIL_FROM)
                     .order_by(MailAccount.id))


def _base_url() -> str:
    url = (config.PUBLIC_URL or "").rstrip("/")
    return url or "http://localhost:8000"


def reset_mail(user: User) -> tuple[str, str]:
    link = f"{_base_url()}/login/haslo/{make_token(user)}"
    body = (f"Dzień dobry,\n\nktoś (prawdopodobnie Ty) poprosił o zmianę hasła do Sygnavo dla konta {user.login}.\n\n"
            f"Ustaw nowe hasło tutaj (link działa raz, przez 30 minut):\n{link}\n\n"
            "Jeśli to nie Ty, zignoruj tę wiadomość. Twoje hasło się nie zmieni.\n"
            "Weryfikacja dwuetapowa zostaje włączona: przy logowaniu nadal podasz kod z telefonu.\n\nSygnavo")
    return "Sygnavo: zmiana hasła", body


def notify_access_change(user: User, what: str, by: str) -> None:
    """Zleca e-mail do osoby, ktorej dostep zmienil ktos inny (obsluga Sygnavo albo wlasciciel firmy)."""
    when = dt.datetime.now(dt.UTC).astimezone(_WARSAW).strftime("%Y-%m-%d %H:%M")
    line = f"{when}: {what} ({by})."
    user.account_notice = ((user.account_notice + "\n") if user.account_notice else "") + line


def notice_mail(user: User) -> tuple[str, str]:
    body = (f"Dzień dobry,\n\nw Twoim koncie Sygnavo ({user.login}) zmieniono dostęp:\n\n{user.account_notice}\n\n"
            "Jeśli o tym wiesz, nic nie musisz robić. Jeśli nie, od razu napisz do właściciela swojej firmy "
            f"albo do obsługi Sygnavo ({config.SYSTEM_MAIL_FROM}).\n\nSygnavo")
    return "Sygnavo: zmiana dostępu do Twojego konta", body


def send_pending(db: Session) -> int:
    """Zadanie w tle: wysyla zlecone linki do zmiany hasla i powiadomienia o zmianie dostepu."""
    from .mail import service as mail

    users = db.scalars(select(User).where((User.reset_mail_pending.is_(True)) | (User.account_notice != ""))
                       .order_by(User.id).limit(50)).all()
    if not users:
        return 0
    acc = system_mailbox(db)
    sent = 0
    for user in users:
        if user.account_notice:
            if acc is not None and recipients(user):
                subject, body = notice_mail(user)
                try:
                    mail.send(db, acc, ", ".join(recipients(user)), subject, body)
                    sent += 1
                except mail.MailError as e:
                    log.warning("Powiadomienie o zmianie dostepu (konto %s) nie wyszlo: %s", user.id, e)
            user.account_notice = ""
        if not user.reset_mail_pending:
            db.commit()
            continue
        user.reset_mail_pending = False
        if acc is None:
            log.warning("Brak skrzynki systemowej %s: link do zmiany hasla nie wyszedl (konto %s)",
                        config.SYSTEM_MAIL_FROM, user.id)
        elif user.reset_expires and user.reset_expires > now():
            subject, body = reset_mail(user)
            try:
                mail.send(db, acc, ", ".join(recipients(user)), subject, body)
                sent += 1
            except mail.MailError as e:
                log.warning("Link do zmiany hasla (konto %s) nie wyszedl: %s", user.id, e)
        db.commit()
    return sent


# --- strony ------------------------------------------------------------------------------


def _tpl(request: Request, name: str, ctx: dict, status: int = 200):
    from .main import templates

    return templates.TemplateResponse(request, name, ctx, status_code=status)


@router.get("/login/haslo")
def forgot_form(request: Request):
    return _tpl(request, "login_forgot.html", {"sent": False})


@router.post("/login/haslo")
def forgot(request: Request, login: str = Form(""), db: Session = Depends(get_db)):
    request_reset(db, login)
    return _tpl(request, "login_forgot.html", {"sent": True})


@router.get("/login/haslo/{token}")
def reset_form(token: str, request: Request, db: Session = Depends(get_db)):
    user = user_for_token(db, token)
    return _tpl(request, "login_reset.html", {"ok": user is not None, "token": token,
                                              "login": user.login if user else "", "error": None},
                200 if user else 410)


@router.post("/login/haslo/{token}")
def reset(token: str, request: Request, new: str = Form(""), repeat: str = Form(""), db: Session = Depends(get_db)):
    user = user_for_token(db, token)
    if user is None:
        return _tpl(request, "login_reset.html", {"ok": False, "token": token, "login": "", "error": None}, 410)
    error = None
    if new != repeat:
        error = "Hasła nie są takie same."
    elif len(new) < pw.MIN_LEN:
        error = f"Hasło musi mieć co najmniej {pw.MIN_LEN} znaków."
    if error:
        return _tpl(request, "login_reset.html", {"ok": True, "token": token, "login": user.login, "error": error}, 400)
    user.password_hash = pw.hash_password(new)
    user.must_change_password = False
    user.reset_nonce, user.reset_expires, user.reset_mail_pending = "", None, False
    user.failed_logins, user.locked_until = 0, None
    audit(db, f"www ({user.login})", "user.reset_password", "Ustawiono nowe hasło linkiem z e-maila")
    db.commit()
    request.session.clear()
    request.session["flash_login"] = "Hasło zmienione. Zaloguj się nowym hasłem."
    return RedirectResponse("/login", status_code=303)
