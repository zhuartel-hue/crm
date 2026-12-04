"""Formularz kontaktowy na stronie sygnavo.com (strona/src/kontakt.html).

Strona jest statyczna, wiec formularz wysyla dane tutaj (app.sygnavo.com), bez logowania:
1. GET /strona/kontakt/token: podpisany znacznik czasu (HMAC) i klucz Cloudflare Turnstile, gdy jest ustawiony.
2. POST /strona/kontakt: walidacja, ochrona przed botami (pole-pulapka "strona", minimalny czas wypelniania,
   Turnstile gdy sa klucze), limity prob na IP i na e-mail (RateHit w bazie, bez stanu w pamieci procesu).
3. Wiadomosc idzie do kolejki powiadomien wlasciciela Sygnavo (owner_notify, rodzaj "kontakt"); wysyla ja zadanie
   w tle "account-mail" ze skrzynki systemowej na adresy z Panel Sygnavo -> Powiadomienia (domyslnie info@sygnavo.com),
   z Reply-To nadawcy formularza, wiec "Odpowiedz" trafia do niego.
4. W firmie sprzedajacej Sygnavo (SYGNAVO_SPRZEDAWCA_NIP) powstaje albo uzupelnia sie kontrahent z notatka
   "Wiadomosc ze strony sygnavo.com" i kontaktem na dzis. Bez firmy sprzedajacej tylko mail.

Strona sygnavo.com nie dostaje od nas zadnych cookies: odpowiedzi sa dla zapytan bez poswiadczen (credentials omit).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import logging
import os
import re

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy.orm import Session

from . import clock
from . import config, owner_notify, signup
from .db import get_db
from .models import Contractor, ContractorNote

log = logging.getLogger("sygnavo.site_contact")
router = APIRouter()

TOPICS = {
    "pytanie": "Pytanie o Sygnavo",
    "wdrozenie": "Wdrożenie i przeniesienie danych",
    "cennik": "Cennik i plany",
    "wspolpraca": "Współpraca",
    "inne": "Inne",
}
LIMIT_IP = ((5, dt.timedelta(hours=1)), (20, dt.timedelta(days=1)))
LIMIT_EMAIL = ((5, dt.timedelta(days=1)),)
MIN_FILL_SECONDS = 3
MAX_FILL = dt.timedelta(hours=6)
MAX_LINKS = 3
_EMAIL = re.compile(r"^[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]{2,}$")
ORIGINS = [o.strip().rstrip("/") for o in (os.environ.get(
    "STRONA_ORIGINS", "https://sygnavo.com,https://www.sygnavo.com")).split(",") if o.strip()]

MSG_OK = "Dziękujemy. Wiadomość dotarła do nas, odpowiemy na podany adres e-mail, zwykle w ciągu jednego dnia roboczego."
MSG_BOT = "Nie udało się potwierdzić, że jesteś człowiekiem. Odśwież stronę i spróbuj jeszcze raz."
MSG_LIMIT = "Wysłano już kilka wiadomości z tego miejsca. Spróbuj za godzinę."


def _sig(ts: str) -> str:
    return hmac.new(config.SECRET_KEY.encode(), f"strona-kontakt:{ts}".encode(), hashlib.sha256).hexdigest()[:24]


def new_token() -> str:
    ts = str(int(signup.now().timestamp()))
    return f"{ts}.{_sig(ts)}"


def token_ok(token: str) -> bool:
    try:
        ts, sig = (token or "").split(".")
        age = signup.now().timestamp() - int(ts)
    except ValueError:
        return False
    if age < MIN_FILL_SECONDS or age > MAX_FILL.total_seconds():
        return False
    return hmac.compare_digest(_sig(ts), sig)


def human(request: Request, form: dict) -> bool:
    if (form.get("strona") or "").strip():  # pole-pulapka, niewidoczne dla ludzi
        return False
    if not token_ok(form.get("t", "")):
        return False
    if config.TURNSTILE_SITE_KEY:
        return signup.turnstile_verify(form.get("cf-turnstile-response", ""),
                                       request.client.host if request.client else "")
    return True


def _one_line(v, n: int) -> str:
    return " ".join(str(v or "").split())[:n]


def validate(form: dict) -> tuple[dict, str | None, str]:
    """(dane, blad albo None, nazwa pola z bledem)."""
    d = {
        "name": _one_line(form.get("imie"), 120),
        "firm": _one_line(form.get("firma"), 200),
        "email": _one_line(form.get("email"), 200).lower(),
        "phone": _one_line(form.get("telefon"), 40),
        "topic": form.get("temat") if form.get("temat") in TOPICS else "pytanie",
        "text": str(form.get("wiadomosc") or "").replace("\r\n", "\n").strip()[:5000],
    }
    if len(d["name"]) < 2:
        return d, "Podaj imię i nazwisko.", "imie"
    if not _EMAIL.match(d["email"]):
        return d, "Podaj poprawny adres e-mail, na który odpiszemy.", "email"
    if d["phone"] and len(re.sub(r"\D", "", d["phone"])) < 9:
        return d, "Numer telefonu wygląda na niepełny. Możesz zostawić to pole puste.", "telefon"
    if len(d["text"]) < 10:
        return d, "Napisz kilka słów, w czym możemy pomóc.", "wiadomosc"
    if len(re.findall(r"https?://|www\.", d["text"], re.I)) > MAX_LINKS:
        return d, "Wiadomość ma za dużo linków. Usuń część z nich i wyślij jeszcze raz.", "wiadomosc"
    return d, None, ""


def mail_text(d: dict, contractor_url: str = "") -> tuple[str, str]:
    who = d["firm"] or d["name"]
    subject = f"Sygnavo: wiadomość ze strony – {TOPICS[d['topic']]} – {who}"
    lines = ["Nowa wiadomość z formularza na sygnavo.com/kontakt.", "",
             f"Temat: {TOPICS[d['topic']]}", f"Imię i nazwisko: {d['name']}", f"Firma: {d['firm'] or '-'}",
             f"E-mail: {d['email']}", f"Telefon: {d['phone'] or '-'}", "", "Wiadomość:", d["text"], ""]
    if contractor_url:
        lines.append(f"Kontrahent w Sygnavo (firma sprzedająca Sygnavo): {contractor_url}")
    lines.append("Odpowiedz na ten mail: odpowiedź trafi prosto do nadawcy formularza.")
    return subject, "\n".join(lines)


def save_lead(db: Session, d: dict) -> Contractor | None:
    """Kontrahent z notatka w firmie sprzedajacej Sygnavo (jak zgloszenia z reklam Meta)."""
    from . import tenancy
    from .integrations.meta_leads import _find

    seller = signup.seller_company(db)
    if seller is None:
        return None
    with tenancy.scope(None):
        c = _find(db, seller.id, d["email"], d["phone"])
        if c is None:
            c = Contractor(company_id=seller.id, name=(d["firm"] or d["name"])[:300], is_company=bool(d["firm"]),
                           email=d["email"], phone=d["phone"], customer_type="", notes="",
                           source_ref="strona-kontakt")
            db.add(c)
            db.flush()
        else:
            if not c.email:
                c.email = d["email"]
            if d["phone"] and not c.phone:
                c.phone = d["phone"]
        text = "\n".join([f"Wiadomość ze strony sygnavo.com: {TOPICS[d['topic']]}",
                          f"Osoba: {d['name']}" + (f", tel. {d['phone']}" if d["phone"] else ""),
                          f"E-mail: {d['email']}", "", d["text"]])
        db.add(ContractorNote(contractor_id=c.id, at=clock.now_local().replace(microsecond=0), author="sygnavo.com", text=text,
                              source_ref="strona-kontakt"))
        today = clock.today_local()
        if c.next_contact is None or c.next_contact > today:
            c.next_contact = today
        db.flush()
        return c


def _cors(request: Request, resp):
    origin = (request.headers.get("origin") or "").rstrip("/")
    if origin in ORIGINS or (config.TEST_PANEL and origin.startswith(("http://localhost:", "http://127.0.0.1:"))):
        resp.headers["Access-Control-Allow-Origin"] = origin
        resp.headers["Vary"] = "Origin"
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _answer(request: Request, ok: bool, message: str, status: int = 200, field: str = ""):
    # Strona wysyla fetch z polem js=1 (bez wlasnych naglowkow, zeby przegladarka nie robila zapytania OPTIONS).
    if getattr(request.state, "js", False):
        return _cors(request, JSONResponse({"ok": ok, "message": message, "field": field}, status_code=status))
    # Bez JavaScriptu (formularz wyslany zwyczajnie): prosta strona z odpowiedzia i powrotem.
    back = (ORIGINS[0] if ORIGINS else "") + "/kontakt"
    return HTMLResponse(f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
                        f'<title>Sygnavo</title><p style="font:16px system-ui;max-width:560px;margin:40px auto;padding:0 16px">'
                        f'{message}<br><br><a href="{back}">Wróć na sygnavo.com</a></p>', status_code=status)


@router.get("/strona/kontakt/token")
def contact_token(request: Request):
    return _cors(request, JSONResponse({"t": new_token(), "turnstile": config.TURNSTILE_SITE_KEY}))


@router.post("/strona/kontakt")
async def contact_submit(request: Request, db: Session = Depends(get_db)):
    form = dict(await request.form())
    request.state.js = form.get("js") == "1"
    if not human(request, form):
        return _answer(request, False, MSG_BOT, 400)
    d, error, field = validate(form)
    if error:
        return _answer(request, False, error, 400, field)
    if not signup.hit(db, f"kontakt:{signup._ip(request)}", LIMIT_IP) or \
            not signup.hit(db, "kontakt-mail:" + hashlib.sha256(d["email"].encode()).hexdigest()[:20], LIMIT_EMAIL):
        db.commit()
        return _answer(request, False, MSG_LIMIT, 429)
    c = None
    try:
        with db.begin_nested():
            c = save_lead(db, d)
    except Exception:  # noqa: BLE001 - mail do wlasciciela ma wyjsc nawet bez kontrahenta
        log.exception("Formularz kontaktowy: kontrahent nie zapisal sie")
        c = None
    base = (config.PUBLIC_URL or "").rstrip("/")
    owner_notify.queue(db, "kontakt", *mail_text(d, f"{base}/kontrahenci/{c.id}" if c is not None else ""))
    db.commit()
    log.info("Formularz kontaktowy ze strony: nowa wiadomosc (kontrahent %s)", c.id if c is not None else "-")
    return _answer(request, True, MSG_OK)
