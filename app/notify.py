"""Powiadomienia push (modul "powiadomienia").

Jak to dziala:
1. Miejsce w programie, gdzie cos sie dzieje (nowy koszt z KSeF, zamowienie ze sklepu, wplata z banku),
   wywoluje emit(). To tylko zapis wiersza w tabeli notifications w tej samej transakcji; blad tutaj
   nigdy nie psuje glownej operacji.
2. Zadanie w tle "push-send" (app/jobs.py) co minute wysyla niewyslane powiadomienia na urzadzenia osob
   z organizacji firmy, ktore: maja dostep do tej czesci programu (rola) i nie wylaczyly tego rodzaju
   powiadomien dla tej firmy. Raz dziennie to samo zadanie dodaje "faktury po terminie".
3. Kazda osoba w Konto -> Powiadomienia wlacza powiadomienia na swoim telefonie/komputerze i wybiera,
   ktore chce dostawac, osobno dla kazdej firmy.

Tresc powiadomienia jest krotka i bez szczegolow wrazliwych (ekran blokady telefonu widza inni).
API-first: te same dane sa dostepne jako JSON (/konto/powiadomienia/*.json), z ktorych skorzysta
przyszla aplikacja mobilna.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import logging
from dataclasses import dataclass
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import calc, clock, config, features, push
from .db import get_db
from .payments import PAYABLE_KINDS
from .models import Company, Invoice, RecurringInvoice, Notification, NotificationPref, Organisation, PushSubscription, User
from .services import audit

log = logging.getLogger("sygnavo.push")
WARSAW = ZoneInfo("Europe/Warsaw")
FEATURE = "powiadomienia"
MAX_DEVICES = 10
MAX_FAILURES = 20
OVERDUE_HOUR = 8  # o ktorej (czasu polskiego) przychodzi codzienne "po terminie"


@dataclass(frozen=True)
class Event:
    label: str
    hint: str
    path: str  # czesc programu; powiadomienie dostaje tylko rola, ktora moze ja otworzyc


EVENTS: dict[str, Event] = {
    "koszt_ksef": Event("Nowy koszt z KSeF", "Faktura kosztowa pobrana z KSeF czeka na zatwierdzenie.", "/koszty"),
    "zamowienie": Event("Nowe zamówienie ze sklepu", "Zamówienie z Shopify, Allegro lub innego sklepu.", "/zamowienia"),
    "lead": Event("Nowe zgłoszenie z reklamy", "Formularz z reklamy na Facebooku lub Instagramie.", "/kontrahenci"),
    "wplata": Event("Wpłata od klienta", "Wpłata z banku dopasowana do faktury.", "/faktury"),
    "po_terminie": Event("Faktura po terminie", "Raz dziennie rano: faktury, którym wczoraj minął termin.", "/naleznosci"),
    "umowa_konczy": Event("Umowa się kończy", "30 dni i 7 dni przed końcem umowy z kontrahentem.", "/umowy"),
    "blad_pobierania": Event("Pobieranie danych nie działa",
                             "KSeF, bank, poczta albo sklep: dane nie pobierają się dłużej niż zwykle.", "/"),
    "wniosek": Event("Wniosek pracownika", "Wniosek o urlop albo prośba o poprawkę czasu pracy (moduł Pracownicy).",
                     "/pracownicy"),
    "wniosek_decyzja": Event("Decyzja w sprawie mojego wniosku",
                             "Szef zaakceptował albo odrzucił Twój wniosek, wpisał nieobecność lub poprawił czas.",
                             "/moj"),
}
CONTRACT_WARN_DAYS = (30, 7)


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(tzinfo=None)


def _user_can(user: User, path: str) -> bool:
    from .users import EMPLOYEE_ROLE, can_open
    if user.role == EMPLOYEE_ROLE:
        return path.startswith("/moj")  # konto pracownika: tylko sprawy z jego panelu
    return can_open(user.role, path)


# ------------------------------------------------------------------ zglaszanie zdarzen


def emit(db: Session, company_id: int, event: str, title: str, body: str = "", url: str = "/",
         dedupe_key: str | None = None, user_id: int | None = None) -> Notification | None:
    """Dodaje powiadomienie do kolejki. Nigdy nie rzuca wyjatku (nie psuje operacji, ktora je zglasza)."""
    if event not in EVENTS and event != "test":
        return None
    try:
        with db.begin_nested():
            if dedupe_key and db.scalar(select(Notification.id).where(Notification.dedupe_key == dedupe_key)):
                return None
            n = Notification(company_id=company_id, event=event, title=title[:200], body=body[:500],
                             url=(url or "/")[:300], dedupe_key=dedupe_key[:120] if dedupe_key else None,
                             user_id=user_id)
            db.add(n)
            db.flush()
        return n
    except Exception:  # noqa: BLE001
        log.exception("Nie udało się dodać powiadomienia %s", event)
        return None


def money(v: Decimal | None) -> str:
    return calc.format_money(v or Decimal("0"))


def plural(n: int, one: str, few: str, many: str) -> str:
    if n == 1:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def ksef_costs(db: Session, company: Company, added: int) -> None:
    if added <= 0:
        return
    emit(db, company.id, "koszt_ksef", f"{company.short_name}: {added} {plural(added, 'nowy koszt', 'nowe koszty', 'nowych kosztów')} z KSeF",
         "Czeka na zatwierdzenie w Kosztach.", "/koszty")


def shop_orders(db: Session, company_id: int, source: str, new: int) -> None:
    if new <= 0:
        return
    company = db.get(Company, company_id)
    name = company.short_name if company else ""
    emit(db, company_id, "zamowienie",
         f"{name}: {new} {plural(new, 'nowe zamówienie', 'nowe zamówienia', 'nowych zamówień')} ({source})",
         "Otwórz Zamówienia, żeby je przygotować.", "/zamowienia")


def leads(db: Session, company_id: int, new: int, contractor_id: int | None = None) -> None:
    if new <= 0:
        return
    company = db.get(Company, company_id)
    name = company.short_name if company else ""
    url = f"/kontrahenci/{contractor_id}" if new == 1 and contractor_id else "/kontrahenci"
    emit(db, company_id, "lead",
         f"{name}: {new} {plural(new, 'nowe zgłoszenie', 'nowe zgłoszenia', 'nowych zgłoszeń')} z reklamy",
         "Zadzwoń dziś. Odpowiedzi z formularza są w notatce na karcie kontrahenta.", url)


def payment(db: Session, inv: Invoice, amount: Decimal, key: str) -> None:
    company = db.get(Company, inv.company_id)
    name = company.short_name if company else ""
    rest = "Opłacona w całości." if inv.to_pay <= 0 else f"Zostało {money(inv.to_pay)} zł."
    emit(db, inv.company_id, "wplata", f"{name}: wpłata {money(amount)} zł",
         f"{inv.display_number}, {inv.buyer_name[:60]}. {rest}", f"/faktury/{inv.id}", dedupe_key=f"wplata:{key}"[:120])


def overdue_scan(db: Session, today: dt.date | None = None) -> int:
    """Raz dziennie: faktury, ktorym wczoraj minal termin (jedno powiadomienie na firme)."""
    local = dt.datetime.now(WARSAW)
    today = today or local.date()
    if today == local.date() and local.hour < OVERDUE_HOUR:
        return 0
    yesterday = today - dt.timedelta(days=1)
    added = 0
    for company in db.scalars(select(Company).order_by(Company.id)):
        rows = db.execute(select(func.count(), func.coalesce(func.sum(Invoice.total_gross - Invoice.paid), 0))
                          .where(Invoice.company_id == company.id, Invoice.status == "issued",
                                 Invoice.kind.in_(PAYABLE_KINDS), Invoice.paid < Invoice.total_gross,
                                 Invoice.due_date == yesterday)).one()
        count, total = int(rows[0] or 0), Decimal(str(rows[1] or 0))
        if not count:
            continue
        n = emit(db, company.id, "po_terminie",
                 f"{company.short_name}: {count} {plural(count, 'faktura', 'faktury', 'faktur')} po terminie",
                 f"Do zapłaty {money(total)} zł. Termin minął {yesterday:%d.%m}.", "/naleznosci?filtr=po-terminie",
                 dedupe_key=f"po_terminie:{company.id}:{today.isoformat()}")
        added += 1 if n else 0
    db.commit()
    return added


def contracts_ending_scan(db: Session, today: dt.date | None = None) -> int:
    """Raz dziennie: umowy, ktore koncza sie za 30 albo za 7 dni (osobno dla kazdej umowy i progu)."""
    local = dt.datetime.now(WARSAW)
    today = today or local.date()
    if today == local.date() and local.hour < OVERDUE_HOUR:
        return 0
    added = 0
    horizon = today + dt.timedelta(days=max(CONTRACT_WARN_DAYS))
    rows = db.scalars(select(RecurringInvoice).where(RecurringInvoice.active.is_(True),
                                                     RecurringInvoice.end_date.is_not(None),
                                                     RecurringInvoice.end_date >= today,
                                                     RecurringInvoice.end_date <= horizon)
                      .order_by(RecurringInvoice.id)).all()
    for r in rows:
        left = (r.end_date - today).days
        step = min((d for d in CONTRACT_WARN_DAYS if left <= d), default=None)
        if step is None:
            continue
        who = (r.contractor.name if r.contractor else r.buyer_name)[:60]
        days = "jutro" if left == 1 else ("dziś" if left == 0 else f"za {left} {plural(left, 'dzień', 'dni', 'dni')}")
        n = emit(db, r.company_id, "umowa_konczy", f"Umowa kończy się {days}",
                 f"{r.number or r.name}, {who}. Koniec {r.end_date:%d.%m.%Y}.", f"/umowy/{r.id}",
                 dedupe_key=f"umowa_konczy:{r.id}:{r.end_date.isoformat()}:{step}")
        added += 1 if n else 0
    db.commit()
    return added


# ------------------------------------------------------------------ wybory uzytkownika


def org_enabled(db: Session, org_id: int | None) -> bool:
    return features.enabled(db.get(Organisation, org_id or 0), FEATURE)


def prefs(db: Session, user: User, companies: list[Company]) -> dict[tuple[int, str], bool]:
    """Stan wszystkich przelacznikow (firma, rodzaj) dla osoby. Brak wiersza = wlaczone."""
    rows = db.scalars(select(NotificationPref).where(NotificationPref.user_id == user.id)).all()
    saved = {(r.company_id, r.event): r.enabled for r in rows}
    return {(c.id, e): saved.get((c.id, e), True) for c in companies for e in EVENTS if _user_can(user, EVENTS[e].path)}


def save_prefs(db: Session, user: User, companies: list[Company], chosen: set[tuple[int, str]]) -> None:
    allowed = {c.id for c in companies}
    current = {(r.company_id, r.event): r for r in
               db.scalars(select(NotificationPref).where(NotificationPref.user_id == user.id))}
    for (cid, ev) in prefs(db, user, companies):
        if cid not in allowed:
            continue
        on = (cid, ev) in chosen
        row = current.get((cid, ev))
        if row is None:
            db.add(NotificationPref(user_id=user.id, company_id=cid, event=ev, enabled=on))
        else:
            row.enabled = on


def wants(db: Session, user: User, n: Notification) -> bool:
    if n.user_id is not None:
        return n.user_id == user.id
    ev = EVENTS.get(n.event)
    if ev is None or not _user_can(user, ev.path):
        return False
    row = db.scalar(select(NotificationPref.enabled).where(NotificationPref.user_id == user.id,
                                                           NotificationPref.company_id == n.company_id,
                                                           NotificationPref.event == n.event))
    return row is None or bool(row)


# ------------------------------------------------------------------ urzadzenia


def endpoint_hash(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode()).hexdigest()


def subscribe(db: Session, user: User, endpoint: str, p256dh: str, auth: str, device: str = "") -> tuple[PushSubscription, bool]:
    """Zapisuje urzadzenie osoby. Zwraca (urzadzenie, czy nowe dla tej osoby)."""
    endpoint = (endpoint or "").strip()
    if not endpoint.startswith("https://") or len(endpoint) > 1000:
        raise ValueError("Nieprawidłowy adres urządzenia.")
    try:
        if len(push.unb64u(p256dh)) != 65 or len(push.unb64u(auth)) < 16:
            raise ValueError
    except Exception:  # noqa: BLE001
        raise ValueError("Nieprawidłowe klucze urządzenia.") from None
    h = endpoint_hash(endpoint)
    sub = db.scalar(select(PushSubscription).where(PushSubscription.endpoint_hash == h))
    created = sub is None or sub.user_id != user.id
    if sub is None:
        count = db.scalar(select(func.count()).select_from(PushSubscription).where(PushSubscription.user_id == user.id))
        if count >= MAX_DEVICES:
            oldest = db.scalar(select(PushSubscription).where(PushSubscription.user_id == user.id)
                               .order_by(PushSubscription.created_at, PushSubscription.id).limit(1))
            db.delete(oldest)
        sub = PushSubscription(endpoint=endpoint, endpoint_hash=h)
        db.add(sub)
    # To samo urzadzenie po zalogowaniu innej osoby przechodzi do niej.
    sub.organisation_id, sub.user_id = user.organisation_id, user.id
    sub.p256dh, sub.auth, sub.device, sub.failures = p256dh.strip(), auth.strip(), (device or "")[:120], 0
    db.flush()
    return sub, created


def unsubscribe(db: Session, user: User, endpoint: str = "", sub_id: int | None = None) -> bool:
    q = delete(PushSubscription).where(PushSubscription.user_id == user.id)
    if sub_id is not None:
        q = q.where(PushSubscription.id == sub_id)
    else:
        q = q.where(PushSubscription.endpoint_hash == endpoint_hash((endpoint or "").strip()))
    return db.execute(q).rowcount > 0


def devices(db: Session, user: User) -> list[PushSubscription]:
    return list(db.scalars(select(PushSubscription).where(PushSubscription.user_id == user.id)
                           .order_by(PushSubscription.created_at.desc())))


# ------------------------------------------------------------------ wysylka


def subject() -> str:
    url = (config.PUBLIC_URL or "").rstrip("/")
    return url if url.startswith("https://") else "https://sygnavo.com"


def _message(n: Notification) -> dict:
    return {"title": n.title, "body": n.body, "url": n.url, "tag": f"{n.event}-{n.company_id}", "id": n.id}


def _deliver_to(db: Session, v: push.Vapid, sub: PushSubscription, msg: dict, client=None) -> bool:
    res = push.send(v, sub.endpoint, sub.p256dh, sub.auth, msg, subject(), client=client)
    if res.ok:
        sub.failures, sub.last_ok_at = 0, now()
        return True
    if res.gone:
        log.info("Urządzenie %s wypisane (%s), usuwam", sub.id, res.status)
        db.delete(sub)
    else:
        sub.failures = (sub.failures or 0) + 1
        log.warning("Powiadomienie na urządzenie %s nie doszło: %s %s", sub.id, res.status, res.error)
        if sub.failures >= MAX_FAILURES:
            db.delete(sub)
    return False


def deliver(db: Session, n: Notification, client=None) -> int:
    company = db.get(Company, n.company_id)
    org_id = company.organisation_id if company else None
    sent = 0
    if org_id is not None and (n.event == "test" or org_enabled(db, org_id)):
        v = push.vapid(db)
        users = db.scalars(select(User).where(User.organisation_id == org_id, User.active.is_(True))).all()
        for user in users:
            if not wants(db, user, n):
                continue
            for sub in devices(db, user):
                sent += 1 if _deliver_to(db, v, sub, _message(n), client) else 0
    n.sent_at, n.delivered = now(), sent
    return sent


def send_pending(db: Session, client=None, limit: int = 200) -> int:
    """Zadanie w tle: wysyla zalegle powiadomienia (najstarsze najpierw). Starsze niz 2 dni pomija."""
    stale = now() - dt.timedelta(days=2)
    rows = db.scalars(select(Notification).where(Notification.sent_at.is_(None)).order_by(Notification.id).limit(limit)).all()
    total = 0
    for n in rows:
        if n.created_at and n.created_at < stale:
            n.sent_at = now()
            continue
        try:
            total += deliver(db, n, client)
        except Exception:  # noqa: BLE001  - jedno zle powiadomienie nie blokuje kolejki
            log.exception("Powiadomienie %s", n.id)
            n.sent_at = now()
        db.commit()
    return total


def run_job(db: Session) -> None:
    overdue_scan(db)
    contracts_ending_scan(db)
    from . import recurring
    recurring.expire_ended(db)  # po dacie konca umowa sama dostaje status "wygasla"
    send_pending(db)


def history(db: Session, user: User, companies: list[Company], limit: int = 20) -> list[Notification]:
    ids = [c.id for c in companies]
    rows = db.scalars(select(Notification).where(Notification.company_id.in_(ids), Notification.sent_at.is_not(None))
                      .order_by(Notification.id.desc()).limit(limit * 3)).all()
    return [n for n in rows if wants(db, user, n)][:limit]


# ------------------------------------------------------------------ strony i API (JSON)

router = APIRouter()
BASE = "/konto/powiadomienia"


def _m():
    from . import main
    return main


def _user(request: Request, db: Session) -> User:
    user = db.get(User, request.session.get("user_id") or 0)
    if user is None:
        raise HTTPException(401)
    return user


def _companies(request: Request, db: Session) -> list[Company]:
    from .users import org_companies
    return org_companies(db, request.session.get("org_id"))


def _status(db: Session, request: Request, user: User) -> dict:
    companies = _companies(request, db)
    p = prefs(db, user, companies)
    return {
        "enabled": org_enabled(db, user.organisation_id),
        "public_key": push.vapid(db).public_b64,
        "events": [{"key": k, "label": e.label, "hint": e.hint} for k, e in EVENTS.items() if _user_can(user, e.path)],
        "companies": [{"id": c.id, "name": c.short_name,
                       "events": {e: p[(c.id, e)] for (cid, e) in p if cid == c.id}} for c in companies],
        "devices": [{"id": d.id, "device": d.device, "created_at": clock.to_local(d.created_at).isoformat() if d.created_at else None,
                     "last_ok_at": d.last_ok_at.isoformat() if d.last_ok_at else None} for d in devices(db, user)],
    }


@router.get(BASE, response_class=HTMLResponse)
def page(request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    companies = _companies(request, db)
    st = _status(db, request, user)
    db.commit()  # klucze VAPID przy pierwszym wejsciu
    return _m().render(request, db, "notifications.html", st=st, companies=companies,
                       events={k: e for k, e in EVENTS.items() if _user_can(user, e.path)},
                       chosen=prefs(db, user, companies), history=history(db, user, companies))


@router.get(BASE + "/stan.json")
def status_json(request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    st = _status(db, request, user)
    db.commit()
    return st


@router.post(BASE + "/urzadzenie")
async def add_device(request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    try:
        data = await request.json()
        keys = data.get("keys") or {}
        sub, created = subscribe(db, user, str(data.get("endpoint", "")), str(keys.get("p256dh", "")),
                        str(keys.get("auth", "")), str(data.get("device", "")))
    except (ValueError, AttributeError, TypeError) as e:
        db.rollback()
        return JSONResponse({"ok": False, "error": str(e) or "Nieprawidłowe dane."}, status_code=422)
    except IntegrityError:
        db.rollback()
        return JSONResponse({"ok": False, "error": "Spróbuj jeszcze raz."}, status_code=409)
    if created:
        audit(db, _m().web_actor(request), "push.subscribe", f"Włączono powiadomienia na urządzeniu: {sub.device or 'bez nazwy'}")
    db.commit()
    return {"ok": True, "id": sub.id}


@router.post(BASE + "/urzadzenie/usun")
async def remove_device(request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    ctype = request.headers.get("content-type", "")
    if ctype.startswith("application/json"):
        data = await request.json()
        ok = unsubscribe(db, user, endpoint=str((data or {}).get("endpoint", "")))
    else:
        form = await request.form()
        try:
            sid = int(form.get("id") or 0)
        except ValueError:
            sid = 0
        ok = unsubscribe(db, user, sub_id=sid)
    if ok:
        audit(db, _m().web_actor(request), "push.unsubscribe", "Wyłączono powiadomienia na urządzeniu")
    db.commit()
    if ctype.startswith("application/json"):
        return {"ok": ok}
    return RedirectResponse(BASE, status_code=303)


@router.post(BASE + "/ustawienia")
async def save_settings(request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    form = await request.form()
    chosen = set()
    for key in form.keys():
        if key.startswith("p_"):
            cid, _, ev = key[2:].partition("_")
            if cid.isdigit() and ev in EVENTS:
                chosen.add((int(cid), ev))
    save_prefs(db, user, _companies(request, db), chosen)
    db.commit()
    _m().flash(request, "Zapisano wybór powiadomień.")
    return RedirectResponse(BASE, status_code=303)


@router.post(BASE + "/test")
def send_test(request: Request, db: Session = Depends(get_db)):
    """Proba od razu (bez czekania na zadanie w tle): tylko na urzadzenia tej osoby."""
    user = _user(request, db)
    company = _m().current_company(request, db)
    n = emit(db, company.id, "test", "Sygnavo: powiadomienia działają", "To jest powiadomienie próbne.", BASE,
             user_id=user.id)
    sent = deliver(db, n) if n else 0
    db.commit()
    if "application/json" in request.headers.get("accept", ""):
        return {"ok": sent > 0, "delivered": sent}
    _m().flash(request, "Wysłano powiadomienie próbne." if sent else
               "Nie udało się wysłać. Włącz najpierw powiadomienia na tym urządzeniu.")
    return RedirectResponse(BASE, status_code=303)
