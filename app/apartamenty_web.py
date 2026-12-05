"""Strony modulu "Apartamenty" (logika w app/apartamenty.py).

/apartamenty                 kalendarz rezerwacji (apartamenty x dni), dzis: przyjazdy, wyjazdy, sprzatanie
/apartamenty/rezerwacje      lista rezerwacji z wyszukiwarka; nowa, edycja, status, przesuniecie, faktura, zaliczka
/apartamenty/lista           apartamenty (dane, ceny, osoba do sprzatania, lista kontrolna)
/apartamenty/ceny            sezony cenowe
/apartamenty/sprzatanie      dla szefa i recepcji: tablica stanu, przydzial, zestawienie miesiaca
/sprzatanie                  dla osoby sprzatajacej (rola "sprzatanie"): tylko jej sprzatania, na telefonie

Dostep: middleware w app/main.py (rola: app/users.py, modul: features "apartamenty"). Osoba sprzatajaca widzi
tylko sprzatania przydzielone jej albo nieprzydzielone (moze je wziac); nigdy cen, gosci ani faktur.
"""
from __future__ import annotations

import datetime as dt
import json
import os
from decimal import Decimal
from urllib.parse import quote as urlquote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import apartamenty as A
from . import quota
from .db import get_db
from .models import (CLEANING_STATUSES, RESERVATION_SOURCES, RESERVATION_STATUSES, Apartment, ApartmentSeason,
                     CleaningPhoto, CleaningTask, Contractor, Reservation, User)
from .services import ServiceError, audit

router = APIRouter()
_IMAGES = {"image/jpeg", "image/png", "image/webp", "image/gif", "image/heic", "image/heif"}


def _m():
    from . import main

    return main


def _company(request: Request, db: Session):
    return _m().current_company(request, db)


def _render(request: Request, db: Session, name: str, **ctx):
    return _m().render(request, db, name, **{"STATUSES": RESERVATION_STATUSES, "SOURCES": RESERVATION_SOURCES,
                                             "CLEANING": CLEANING_STATUSES, "DAYS_SHORT": A.DAYS_SHORT,
                                             "DAYS_FULL": A.DAYS_FULL, "today": A.today(), **ctx})


def _go(url: str):
    return _m().redirect(url)


def _flash(request: Request, text: str) -> None:
    _m().flash(request, text)


def _actor(request: Request) -> str:
    return _m().web_actor(request)


def _safe_back(back: str, default: str) -> str:
    return back if back and back.startswith("/") and not back.startswith("//") else default


def _day(v: str, default: dt.date | None = None) -> dt.date:
    try:
        return dt.date.fromisoformat(v) if v else (default or A.today())
    except ValueError:
        return default or A.today()


def _apt(request: Request, db: Session, aid) -> Apartment:
    a = A.own_apartment(db, _company(request, db).id, aid)
    if a is None:
        raise HTTPException(404)
    return a


def _res(request: Request, db: Session, rid) -> Reservation:
    r = A.own_reservation(db, _company(request, db).id, rid)
    if r is None:
        raise HTTPException(404)
    return r


def _contractor_ok(request: Request, db: Session):
    cid = _company(request, db).id

    def ok(contractor_id: int) -> bool:
        c = db.get(Contractor, contractor_id)
        return c is not None and c.company_id == cid
    return ok


def _is_cleaner(request: Request) -> bool:
    return request.session.get("role") == A.CLEANER_ROLE


def _can_invoice(request: Request, db: Session) -> bool:
    return _m()._can_open_for(request, db)("/faktury")


# ---------------------------------------------------------------- kalendarz

@router.get("/apartamenty", response_class=HTMLResponse)
def calendar(request: Request, od: str = "", dni: str = "", db: Session = Depends(get_db)):
    company = _company(request, db)
    n = 31 if dni == "31" else 14
    t0 = A.today()
    start = _day(od, t0 - dt.timedelta(days=1))
    tl = A.timeline(db, company.id, start, n)
    return _render(request, db, "apt_calendar.html", tl=tl, n=n, lists=A.day_lists(db, company.id, t0),
                   apts=A.apartments(db, company.id, active_only=False))


@router.get("/apartamenty/wycena")
def price_quote(request: Request, apartament: str = "", od: str = "", do: str = "", osoby: str = "",
                db: Session = Depends(get_db)):
    """Wycena do formularza rezerwacji (JSON), liczona przy kazdej zmianie apartamentu, dat i liczby osob."""
    a = A.own_apartment(db, _company(request, db).id, apartament)
    try:
        d1, d2 = dt.date.fromisoformat(od), dt.date.fromisoformat(do)
    except ValueError:
        return JSONResponse({"ok": False})
    if a is None or d2 <= d1 or (d2 - d1).days > A.MAX_NIGHTS:
        return JSONResponse({"ok": False})
    q = A.quote(db, a, d1, d2, A.to_int(osoby, 2, 1, 50))
    return JSONResponse({"ok": True, "nights": q["nights"], "total": f"{q['total']:.2f}" if q["total"] is not None else "",
                         "lines": [[t, f"{v:.2f}"] for t, v in q["lines"]], "warnings": q["warnings"],
                         "local_fee": f"{q['local_fee']:.2f}" if q["local_fee"] is not None else ""})


# ---------------------------------------------------------------- apartamenty

@router.get("/apartamenty/lista", response_class=HTMLResponse)
def apt_list(request: Request, db: Session = Depends(get_db)):
    company = _company(request, db)
    return _render(request, db, "apt_list.html", apts=A.apartments(db, company.id, active_only=False))


def _apt_form(request: Request, db: Session, a: Apartment, error: str | None = None):
    company = _company(request, db)
    return _render(request, db, "apt_form.html", a=a, error=error, COLORS=A.COLORS, VAT_RATES=A.VAT_RATES,
                   cleaners=A.cleaners(db, request.session.get("org_id")),
                   contractors=_m()._contractors(db, company.id))


@router.get("/apartamenty/nowy", response_class=HTMLResponse)
def apt_new(request: Request, db: Session = Depends(get_db)):
    company = _company(request, db)
    n = len(A.apartments(db, company.id, active_only=False))
    a = Apartment(company_id=company.id, name="", max_guests=2, included_guests=2, min_nights=1, vat_rate="8",
                  color=A.COLORS[n % len(A.COLORS)], checkin_time="15:00", checkout_time="11:00",
                  checklist=A.DEFAULT_CHECKLIST, active=True, long_stay_nights=0, long_stay_pct=0)
    return _apt_form(request, db, a)


async def _apt_save(request: Request, db: Session, a: Apartment):
    form = await request.form()
    is_new = a.id is None
    org_cleaners = {u.id for u in A.cleaners(db, request.session.get("org_id"))}
    try:
        A.apply_apartment_form(a, form, org_cleaners, _contractor_ok(request, db))
    except A.ApartmentError as e:
        db.rollback()
        if not is_new:
            a = _apt(request, db, a.id)
        return _apt_form(request, db, a, str(e))
    if is_new:
        a.position = len(A.apartments(db, a.company_id, active_only=False))
        db.add(a)
    db.flush()
    audit(db, _actor(request), "apartment.save", f"{'Nowy' if is_new else 'Zmieniony'} apartament {a.name}",
          company_id=a.company_id, entity="apartment", entity_id=a.id)
    db.commit()
    _flash(request, f"Zapisano apartament {a.name}." + ("" if a.cwton else " Uzupełnij numer CWTON, gdy go dostaniesz."))
    return _go("/apartamenty/lista")


@router.post("/apartamenty/nowy")
async def apt_create(request: Request, db: Session = Depends(get_db)):
    return await _apt_save(request, db, Apartment(company_id=_company(request, db).id))


@router.get("/apartamenty/lista/{aid}", response_class=HTMLResponse)
def apt_edit(aid: int, request: Request, db: Session = Depends(get_db)):
    return _apt_form(request, db, _apt(request, db, aid))


@router.post("/apartamenty/lista/{aid}")
async def apt_update(aid: int, request: Request, db: Session = Depends(get_db)):
    return await _apt_save(request, db, _apt(request, db, aid))


@router.post("/apartamenty/lista/{aid}/usun")
def apt_delete(aid: int, request: Request, db: Session = Depends(get_db)):
    """Apartament bez rezerwacji znika; z rezerwacjami tylko sie wylacza (historia i faktury zostaja)."""
    a = _apt(request, db, aid)
    has = db.scalar(select(Reservation.id).where(Reservation.apartment_id == a.id).limit(1)) is not None
    if has:
        a.active = False
        msg = f"Apartament {a.name} ma rezerwacje, więc został wyłączony (nie znika z historii)."
    else:
        db.delete(a)
        msg = f"Usunięto apartament {a.name}."
    audit(db, _actor(request), "apartment.delete", msg, company_id=a.company_id, entity="apartment")
    db.commit()
    _flash(request, msg)
    return _go("/apartamenty/lista")


# ---------------------------------------------------------------- ceny i sezony

@router.get("/apartamenty/ceny", response_class=HTMLResponse)
def prices(request: Request, db: Session = Depends(get_db)):
    company = _company(request, db)
    return _render(request, db, "apt_prices.html", seasons=A.seasons(db, company.id),
                   apts=A.apartments(db, company.id))


@router.post("/apartamenty/ceny")
async def season_add(request: Request, db: Session = Depends(get_db)):
    company = _company(request, db)
    s = ApartmentSeason(company_id=company.id)
    try:
        A.apply_season_form(db, s, await request.form(), company.id)
    except A.ApartmentError as e:
        db.rollback()
        _flash(request, str(e))
        return _go("/apartamenty/ceny")
    db.add(s)
    db.flush()
    audit(db, _actor(request), "apartment.season", f"Sezon {s.name or ''} {s.date_from:%d.%m}–{s.date_to:%d.%m.%Y}: "
          f"{s.price} zł", company_id=company.id, entity="apartment_season", entity_id=s.id)
    db.commit()
    _flash(request, f"Dodano sezon {s.name or ''} {s.date_from:%d.%m}–{s.date_to:%d.%m.%Y}.")
    return _go("/apartamenty/ceny")


@router.post("/apartamenty/ceny/{sid}/usun")
def season_delete(sid: int, request: Request, db: Session = Depends(get_db)):
    company = _company(request, db)
    s = db.get(ApartmentSeason, sid)
    if s is None or s.company_id != company.id:
        raise HTTPException(404)
    audit(db, _actor(request), "apartment.season", f"Usunięto sezon {s.name or ''} {s.date_from:%d.%m}–{s.date_to:%d.%m.%Y}",
          company_id=company.id, entity="apartment_season")
    db.delete(s)
    db.commit()
    _flash(request, "Usunięto sezon.")
    return _go("/apartamenty/ceny")


# ---------------------------------------------------------------- rezerwacje

@router.get("/apartamenty/rezerwacje", response_class=HTMLResponse)
def res_list(request: Request, q: str = "", widok: str = "", db: Session = Depends(get_db)):
    """Lista rezerwacji: nadchodzace (domyslnie), wszystkie albo odwolane; pole "q" filtruje na zywo
    (gosc, telefon, e-mail, apartament; bez wielkosci liter i polskich znakow)."""
    company = _company(request, db)
    stmt = select(Reservation).where(Reservation.company_id == company.id)
    t0 = A.today()
    if widok == "wszystkie":
        stmt = stmt.order_by(Reservation.date_from.desc(), Reservation.id.desc())
    elif widok == "odwolane":
        stmt = stmt.where(Reservation.status.in_(("cancelled", "no_show"))).order_by(Reservation.date_from.desc())
    else:
        widok = ""
        stmt = stmt.where(Reservation.date_to >= t0, Reservation.status.in_(A.ACTIVE)).order_by(
            Reservation.date_from, Reservation.id)
    rows = list(db.scalars(stmt.limit(2000)))
    from . import search

    term = search.fold(q).strip()
    if term:
        def hit(r: Reservation) -> bool:
            c = r.contractor
            hay = " ".join([r.apartment.name, c.name if c else "", c.short_name if c else "", c.phone if c else "",
                            c.phone2 if c else "", c.email if c else "", c.nip if c else "", r.notes or ""])
            return all(w in search.fold(hay) for w in term.split())
        rows = [r for r in rows if hit(r)]
    return _render(request, db, "apt_res_list.html", rows=rows[:500], q=q, widok=widok, more=len(rows) > 500)


def _res_form(request: Request, db: Session, r: Reservation, error: str | None = None, warnings=()):
    company = _company(request, db)
    apts = A.apartments(db, company.id)
    if r.apartment is not None and r.apartment not in apts:
        apts.append(r.apartment)
    q = A.quote(db, r.apartment, r.date_from, r.date_to, r.guests or 1) if r.apartment is not None and \
        r.date_to and r.date_from and r.date_to > r.date_from else None
    task = db.scalar(select(CleaningTask).where(CleaningTask.reservation_id == r.id)) if r.id else None
    back_url = f"/apartamenty?od={(r.date_from - dt.timedelta(days=1)).isoformat()}" if r.date_from else "/apartamenty"
    return _render(request, db, "apt_res_form.html", r=r, error=error, warnings=list(warnings), apts=apts, q=q,
                   back_url=back_url,
                   contractors=_m()._contractors(db, company.id), task=task, can_invoice=_can_invoice(request, db),
                   SOURCES_ORDER=A.SOURCES_ORDER)


@router.get("/apartamenty/rezerwacje/nowa", response_class=HTMLResponse)
def res_new(request: Request, apartament: str = "", od: str = "", do: str = "", kontrahent: str = "",
            db: Session = Depends(get_db)):
    company = _company(request, db)
    apts = A.apartments(db, company.id)
    if not apts:
        _flash(request, "Najpierw dodaj apartament.")
        return _go("/apartamenty")
    a = A.own_apartment(db, company.id, apartament) or apts[0]
    d1 = _day(od)
    try:
        d2 = dt.date.fromisoformat(do) if do else d1 + dt.timedelta(days=max(1, a.min_nights or 1))
    except ValueError:
        d2 = d1 + dt.timedelta(days=max(1, a.min_nights or 1))
    if d2 <= d1:
        d2 = d1 + dt.timedelta(days=1)
    r = Reservation(company_id=company.id, apartment_id=a.id, date_from=d1, date_to=d2, guests=min(2, a.max_guests or 2),
                    status="confirmed", source="telefon", notes="", paid=Decimal("0"))
    r.apartment = a
    c = _m()._own(db, request, Contractor, kontrahent) if kontrahent else None
    if c is not None:
        r.contractor_id, r.contractor = c.id, c
    return _res_form(request, db, r)


async def _res_save(request: Request, db: Session, r: Reservation):
    form = await request.form()
    is_new = r.id is None
    company = _company(request, db)
    try:
        with db.no_autoflush:
            warnings = A.apply_reservation_form(db, r, form, company.id, _contractor_ok(request, db))
            r.contractor = db.get(Contractor, r.contractor_id) if r.contractor_id else None
            clash = A.overlapping(db, r)
        if clash:
            raise A.ApartmentError(A.conflict_message(clash))
    except A.ApartmentError as e:
        keep = {k: getattr(r, k) for k in ("id", "company_id", "apartment_id", "contractor_id", "guests", "date_from",
                                            "date_to", "status", "source", "price_total", "deposit", "paid",
                                            "security_deposit", "notes", "proforma_id", "invoice_id")}
        db.rollback()
        if not is_new:
            _res(request, db, r.id)
        r = Reservation(**keep)
        if r.date_from is None or r.date_to is None or r.date_to <= r.date_from:
            r.date_from = r.date_from or A.today()
            r.date_to = r.date_from + dt.timedelta(days=1)
        r.apartment = db.get(Apartment, r.apartment_id) if r.apartment_id else None
        if r.apartment is None or r.apartment.company_id != company.id:
            r.apartment = (A.apartments(db, company.id) or [None])[0]
            r.apartment_id = r.apartment.id if r.apartment else None
        r.contractor = db.get(Contractor, r.contractor_id) if r.contractor_id else None
        return _res_form(request, db, r, str(e))
    if is_new:
        r.created_by = (request.session.get("user") or "")[:100]
        db.add(r)
    db.flush()
    A.sync_cleaning(db, r)
    audit(db, _actor(request), "reservation.save",
          f"{'Nowa' if is_new else 'Zmieniona'} rezerwacja {r.apartment.name} {r.date_from:%d.%m}–{r.date_to:%d.%m.%Y}: "
          f"{r.guest_label}", company_id=r.company_id, entity="reservation", entity_id=r.id)
    db.commit()
    msg = f"Zapisano rezerwację: {r.apartment.name}, {r.date_from:%d.%m}–{r.date_to:%d.%m}, {r.guest_label}."
    if warnings:
        msg += " Uwaga: " + " ".join(warnings)
    _flash(request, msg)
    return _go(_safe_back(form.get("back") or "", f"/apartamenty?od={(r.date_from - dt.timedelta(days=1)).isoformat()}"))


@router.post("/apartamenty/rezerwacje/nowa")
async def res_create(request: Request, db: Session = Depends(get_db)):
    company = _company(request, db)
    return await _res_save(request, db, Reservation(company_id=company.id, status="confirmed", notes="",
                                                    paid=Decimal("0")))


@router.get("/apartamenty/rezerwacje/{rid}", response_class=HTMLResponse)
def res_edit(rid: int, request: Request, db: Session = Depends(get_db)):
    return _res_form(request, db, _res(request, db, rid))


@router.post("/apartamenty/rezerwacje/{rid}")
async def res_update(rid: int, request: Request, db: Session = Depends(get_db)):
    return await _res_save(request, db, _res(request, db, rid))


@router.post("/apartamenty/rezerwacje/{rid}/status")
async def res_status(rid: int, request: Request, db: Session = Depends(get_db)):
    r = _res(request, db, rid)
    form = await request.form()
    status = form.get("status") or ""
    if status not in RESERVATION_STATUSES:
        raise HTTPException(400)
    old = r.status
    r.status = status
    if old not in A.ACTIVE and status in A.ACTIVE:
        clash = A.overlapping(db, r)
        if clash:
            db.rollback()
            _flash(request, A.conflict_message(clash))
            return _go(f"/apartamenty/rezerwacje/{rid}")
    A.sync_cleaning(db, r)
    audit(db, _actor(request), "reservation.status", f"Rezerwacja {r.apartment.name} {r.date_from:%d.%m}: "
          f"{r.status_label}", company_id=r.company_id, entity="reservation", entity_id=r.id)
    db.commit()
    _flash(request, f"Rezerwacja {r.guest_label}: {r.status_label}.")
    return _go(_safe_back(form.get("back") or "", f"/apartamenty/rezerwacje/{rid}"))


@router.post("/apartamenty/rezerwacje/{rid}/przesun")
async def res_move(rid: int, request: Request, db: Session = Depends(get_db)):
    """Przesuniecie paska w kalendarzu: nowy dzien przyjazdu i/lub inny apartament, liczba nocy zostaje.
    Cena zostaje (zmienia sie tylko w formularzu). Kolizja blokuje. Odpowiedz z danymi do "Cofnij"."""
    r = _res(request, db, rid)
    form = await request.form()
    if r.status not in ("tentative", "confirmed") or r.invoice_id:
        return JSONResponse({"error": "Przesuwać można tylko rezerwacje wstępne i potwierdzone bez faktury. "
                                      "Tę zmień w formularzu."}, status_code=409)
    try:
        day = dt.date.fromisoformat(form.get("day") or "")
    except ValueError:
        return JSONResponse({"error": "Nieprawidłowy dzień."}, status_code=400)
    company = _company(request, db)
    a = A.own_apartment(db, company.id, form.get("apartment") or r.apartment_id)
    if a is None or not a.active:
        return JSONResponse({"error": "Nie ma takiego apartamentu."}, status_code=400)
    undo = {"day": r.date_from.isoformat(), "apartment": str(r.apartment_id)}
    nights = r.nights
    with db.no_autoflush:
        r.apartment_id, r.apartment = a.id, a
        r.date_from = day
        r.date_to = day + dt.timedelta(days=nights)
        clash = A.overlapping(db, r)
    if clash:
        msg = A.conflict_message(clash)
        db.rollback()
        return JSONResponse({"error": msg}, status_code=409)
    A.sync_cleaning(db, r)
    audit(db, _actor(request), "reservation.move", f"Przesunięto rezerwację „{r.guest_label}” z {undo['day']} na "
          f"{r.date_from.isoformat()} ({a.name})", company_id=r.company_id, entity="reservation", entity_id=r.id)
    db.commit()
    return JSONResponse({"ok": True, "message": f"Przesunięto: {r.guest_label} → {a.name}, "
                                                f"{r.date_from:%d.%m}–{r.date_to:%d.%m}.", "undo": undo})


def _draft(request: Request, db: Session, r: Reservation, kind: str, amount: Decimal | None = None):
    from . import services

    if not _can_invoice(request, db):
        _flash(request, "Fakturę wystawia osoba z dostępem do faktur.")
        return None
    if not r.contractor_id:
        _flash(request, "Wybierz gościa (nabywcę), zanim wystawisz dokument.")
        return None
    try:
        inv = services.create_invoice_draft(db, _actor(request), A.invoice_data(r, kind, amount))
    except ServiceError as e:
        db.rollback()
        _flash(request, f"Nie udało się przygotować dokumentu: {e}")
        return None
    return inv


@router.post("/apartamenty/rezerwacje/{rid}/faktura")
def res_invoice(rid: int, request: Request, db: Session = Depends(get_db)):
    """Szkic faktury za pobyt (nocleg + sprzatanie, ceny brutto). Rezerwacja pamieta fakture; drugiej nie ma."""
    r = _res(request, db, rid)
    if r.invoice_id:
        return _go(f"/faktury/{r.invoice_id}")
    if not r.price_total:
        _flash(request, "Wpisz cenę pobytu, zanim wystawisz fakturę.")
        return _go(f"/apartamenty/rezerwacje/{rid}")
    inv = _draft(request, db, r, "vat")
    if inv is None:
        return _go(f"/apartamenty/rezerwacje/{rid}")
    r = _res(request, db, rid)
    r.invoice_id = inv.id
    db.commit()
    _flash(request, "Przygotowano szkic faktury za pobyt. Sprawdź i wystaw.")
    return _go(f"/faktury/{inv.id}/edytuj")


@router.post("/apartamenty/rezerwacje/{rid}/zaliczka")
def res_deposit(rid: int, request: Request, db: Session = Depends(get_db)):
    """Proforma na zaliczke (z przyciskiem "Zaplac", gdy firma ma platnosci online)."""
    r = _res(request, db, rid)
    if r.proforma_id:
        return _go(f"/faktury/{r.proforma_id}")
    if not r.deposit:
        _flash(request, "Wpisz kwotę zaliczki, zanim przygotujesz prośbę o zaliczkę.")
        return _go(f"/apartamenty/rezerwacje/{rid}")
    inv = _draft(request, db, r, "proforma", r.deposit)
    if inv is None:
        return _go(f"/apartamenty/rezerwacje/{rid}")
    r = _res(request, db, rid)
    r.proforma_id = inv.id
    db.commit()
    _flash(request, "Przygotowano proformę na zaliczkę. Sprawdź, wystaw i wyślij gościowi.")
    return _go(f"/faktury/{inv.id}/edytuj")


@router.post("/apartamenty/rezerwacje/{rid}/usun")
def res_delete(rid: int, request: Request, db: Session = Depends(get_db)):
    r = _res(request, db, rid)
    if r.invoice_id or r.proforma_id:
        _flash(request, "Rezerwacja ma dokument sprzedaży, więc nie można jej usunąć. Możesz ją odwołać.")
        return _go(f"/apartamenty/rezerwacje/{rid}")
    back = f"/apartamenty?od={(r.date_from - dt.timedelta(days=1)).isoformat()}"
    t = db.scalar(select(CleaningTask).where(CleaningTask.reservation_id == r.id))
    if t is not None and t.status == "todo":
        db.delete(t)
    audit(db, _actor(request), "reservation.delete", f"Usunięto rezerwację {r.apartment.name} "
          f"{r.date_from:%d.%m}–{r.date_to:%d.%m.%Y}: {r.guest_label}", company_id=r.company_id, entity="reservation")
    db.delete(r)
    db.commit()
    _flash(request, "Usunięto rezerwację.")
    return _go(back)


@router.post("/apartamenty/gosc-nowy")
async def guest_quick_add(request: Request, db: Session = Depends(get_db)):
    """Szybkie dodanie goscia (osoby prywatnej) z formularza rezerwacji: imie i nazwisko, telefon, e-mail.
    Gdy ten telefon albo e-mail ma juz ktos w firmie, zwracamy te osobe zamiast tworzyc duplikat."""
    company = _company(request, db)
    form = await request.form()
    name = " ".join((form.get("name") or "").split())[:300]
    phone = " ".join((form.get("phone") or "").split())[:40]
    email = (form.get("email") or "").strip()[:200]
    if not name:
        return JSONResponse({"error": "Wpisz imię i nazwisko gościa."}, status_code=400)
    tail = "".join(ch for ch in phone if ch.isdigit())[-9:]
    for c in db.scalars(select(Contractor).where(Contractor.company_id == company.id,
                                                 or_(Contractor.phone != "", Contractor.email != ""))):
        if (tail and len(tail) == 9 and tail in ("".join(ch for ch in (c.phone or "") if ch.isdigit())[-9:],
                                                  "".join(ch for ch in (c.phone2 or "") if ch.isdigit())[-9:])) \
                or (email and (c.email or "").lower() == email.lower()):
            return JSONResponse({"id": c.id, "name": c.name, "existing": True})
    c = Contractor(company_id=company.id, name=name, is_company=False, phone=phone, email=email, country="PL",
                   nip="", notes="")
    db.add(c)
    db.flush()
    audit(db, _actor(request), "contractor.add", f"Nowy gość {name} (z rezerwacji)", company_id=company.id,
          entity="contractor", entity_id=c.id)
    db.commit()
    return JSONResponse({"id": c.id, "name": c.name, "existing": False})


# ---------------------------------------------------------------- sprzatanie: szef i recepcja

def _task(request: Request, db: Session, tid) -> CleaningTask:
    company = _company(request, db)
    try:
        t = db.get(CleaningTask, int(tid))
    except (TypeError, ValueError):
        t = None
    if t is None or t.company_id != company.id:
        raise HTTPException(404)
    if _is_cleaner(request) and t.assignee_user_id not in (None, request.session.get("user_id")):
        raise HTTPException(404)
    return t


@router.get("/apartamenty/sprzatanie", response_class=HTMLResponse)
def cleaning_board(request: Request, db: Session = Depends(get_db)):
    company = _company(request, db)
    t0 = A.today()
    upcoming = A.tasks_for(db, company.id, t0, t0 + dt.timedelta(days=7))
    overdue = A.overdue_for(db, company.id, t0)
    return _render(request, db, "apt_cleaning.html", board=A.board(db, company.id, t0), tasks=overdue + upcoming,
                   cleaners=A.cleaners(db, request.session.get("org_id")), deadline=lambda t: A.deadline(db, t))


@router.post("/apartamenty/sprzatanie/nowe")
async def cleaning_add(request: Request, db: Session = Depends(get_db)):
    """Sprzatanie dodane recznie (np. generalne, przed pierwszym gosciem)."""
    company = _company(request, db)
    form = await request.form()
    a = A.own_apartment(db, company.id, form.get("apartment_id"))
    if a is None:
        _flash(request, "Wybierz apartament.")
        return _go("/apartamenty/sprzatanie")
    org_cleaners = {u.id for u in A.cleaners(db, request.session.get("org_id"))}
    who = A.to_int(form.get("assignee_user_id"), 0)
    t = CleaningTask(company_id=company.id, apartment_id=a.id, day=_day(form.get("day") or ""),
                     assignee_user_id=who if who in org_cleaners else a.cleaner_user_id, status="todo",
                     checked_json="[]", problem="", note=(form.get("note") or "").strip()[:2000])
    db.add(t)
    db.flush()
    audit(db, _actor(request), "cleaning.add", f"Sprzątanie {a.name} {t.day:%d.%m.%Y}", company_id=company.id,
          entity="cleaning", entity_id=t.id)
    db.commit()
    _flash(request, f"Dodano sprzątanie: {a.name}, {t.day:%d.%m}.")
    return _go("/apartamenty/sprzatanie")


@router.post("/apartamenty/sprzatanie/{tid}/przydziel")
async def cleaning_assign(tid: int, request: Request, db: Session = Depends(get_db)):
    t = _task(request, db, tid)
    form = await request.form()
    who = A.to_int(form.get("assignee_user_id"), 0)
    org_cleaners = {u.id: u for u in A.cleaners(db, request.session.get("org_id"))}
    t.assignee_user_id = who if who in org_cleaners else None
    name = (org_cleaners[who].name or org_cleaners[who].login) if who in org_cleaners else "nikt"
    audit(db, _actor(request), "cleaning.assign", f"Sprzątanie {t.apartment.name} {t.day:%d.%m}: {name}",
          company_id=t.company_id, entity="cleaning", entity_id=t.id)
    db.commit()
    if request.headers.get("x-apt-inline") == "1":
        return JSONResponse({"ok": True, "message": f"{t.apartment.name}, {t.day:%d.%m}: sprząta {name}."})
    _flash(request, f"{t.apartment.name}, {t.day:%d.%m}: sprząta {name}.")
    return _go(_safe_back(form.get("back") or "", "/apartamenty/sprzatanie"))


@router.get("/apartamenty/sprzatanie/zestawienie", response_class=HTMLResponse)
def cleaning_summary(request: Request, m: str = "", db: Session = Depends(get_db)):
    company = _company(request, db)
    t0 = A.today()
    try:
        y, mo = (int(x) for x in m.split("-")) if m else (t0.year, t0.month)
        dt.date(y, mo, 1)
    except ValueError:
        y, mo = t0.year, t0.month
    return _render(request, db, "apt_cleaning_summary.html", s=A.month_summary(db, company.id, y, mo))


@router.get("/apartamenty/sprzatanie/{tid}", response_class=HTMLResponse)
def cleaning_detail_boss(tid: int, request: Request, db: Session = Depends(get_db)):
    t = _task(request, db, tid)
    return _render(request, db, "apt_cleaning_task.html", t=t, done=A.checked(t), dl=A.deadline(db, t),
                   base="/apartamenty/sprzatanie", boss=True, cleaners=A.cleaners(db, request.session.get("org_id")))


# ---------------------------------------------------------------- sprzatanie: osoba sprzatajaca (i wspolne akcje)

@router.get("/sprzatanie", response_class=HTMLResponse)
def my_cleaning(request: Request, db: Session = Depends(get_db)):
    if not _is_cleaner(request):
        return _go("/apartamenty/sprzatanie")
    company = _company(request, db)
    me = request.session.get("user_id")
    t0 = A.today()
    mine = A.overdue_for(db, company.id, t0, me) + A.tasks_for(db, company.id, t0, t0 + dt.timedelta(days=1), me)
    free = [t for t in A.tasks_for(db, company.id, t0, t0 + dt.timedelta(days=1)) if t.assignee_user_id is None]
    return _render(request, db, "apt_my.html", mine=mine, free=free, deadline=lambda t: A.deadline(db, t))


@router.get("/sprzatanie/{tid}", response_class=HTMLResponse)
def cleaning_detail(tid: int, request: Request, db: Session = Depends(get_db)):
    if not _is_cleaner(request):
        return _go(f"/apartamenty/sprzatanie/{tid}")
    t = _task(request, db, tid)
    return _render(request, db, "apt_cleaning_task.html", t=t, done=A.checked(t), dl=A.deadline(db, t),
                   base="/sprzatanie", boss=False, cleaners=[])


def _base(request: Request) -> str:
    return "/sprzatanie" if _is_cleaner(request) else "/apartamenty/sprzatanie"


@router.post("/sprzatanie/{tid}/biore")
def cleaning_take(tid: int, request: Request, db: Session = Depends(get_db)):
    t = _task(request, db, tid)
    if t.assignee_user_id is None:
        t.assignee_user_id = request.session.get("user_id")
        audit(db, _actor(request), "cleaning.assign", f"Sprzątanie {t.apartment.name} {t.day:%d.%m}: wzięte",
              company_id=t.company_id, entity="cleaning", entity_id=t.id)
        db.commit()
        _flash(request, f"Twoje sprzątanie: {t.apartment.name}, {t.day:%d.%m}.")
    return _go(f"{_base(request)}/{t.id}")


@router.post("/sprzatanie/{tid}/status")
async def cleaning_status(tid: int, request: Request, db: Session = Depends(get_db)):
    t = _task(request, db, tid)
    form = await request.form()
    status = form.get("status") or ""
    if _is_cleaner(request) and status == "checked":
        raise HTTPException(403)  # sprawdza szef
    if _is_cleaner(request) and t.assignee_user_id is None:
        t.assignee_user_id = request.session.get("user_id")
    old = t.status
    try:
        A.set_status(t, status, str(request.session.get("user") or ""))
    except A.ApartmentError as e:
        _flash(request, str(e))
        return _go(f"{_base(request)}/{t.id}")
    audit(db, _actor(request), "cleaning.status", f"Sprzątanie {t.apartment.name} {t.day:%d.%m}: {t.status_label}",
          company_id=t.company_id, entity="cleaning", entity_id=t.id)
    db.commit()
    if request.headers.get("x-apt-inline") == "1":
        return JSONResponse({"ok": True, "status": t.status, "label": t.status_label, "undo": old})
    _flash(request, f"{t.apartment.name}: {t.status_label}.")
    default = _base(request) if t.status in ("done", "checked") and _is_cleaner(request) else f"{_base(request)}/{t.id}"
    return _go(_safe_back(form.get("back") or "", default))


@router.post("/sprzatanie/{tid}/lista")
async def cleaning_checklist(tid: int, request: Request, db: Session = Depends(get_db)):
    """Odhaczenie punktu listy kontrolnej (zapis od razu, bez przycisku)."""
    t = _task(request, db, tid)
    form = await request.form()
    allowed = set(t.apartment.checklist_items)
    items = [x for x in form.getlist("item") if x in allowed]
    t.checked_json = json.dumps(items, ensure_ascii=False)
    if t.status == "todo" and items:
        A.set_status(t, "in_progress", str(request.session.get("user") or ""))
        if _is_cleaner(request) and t.assignee_user_id is None:
            t.assignee_user_id = request.session.get("user_id")
    db.commit()
    if request.headers.get("x-apt-inline") == "1":
        return JSONResponse({"ok": True, "done": len(items), "all": len(allowed), "status": t.status,
                             "label": t.status_label})
    return _go(f"{_base(request)}/{t.id}")


@router.post("/sprzatanie/{tid}/problem")
async def cleaning_problem(tid: int, request: Request, db: Session = Depends(get_db)):
    """Usterka albo brak (tekst) i zdjecia; widzi je szef na tablicy i przy sprzataniu."""
    t = _task(request, db, tid)
    form = await request.form()
    text = (form.get("problem") or "").strip()[:5000]
    t.problem = text
    skipped, full = [], []
    space = quota.room(db, t.company_id)
    for f in form.getlist("photos"):
        if not getattr(f, "filename", None):
            continue
        raw = await f.read()
        name = os.path.basename(f.filename.replace("\\", "/"))[:200]
        ctype = (f.content_type or "").split(";")[0].strip().lower()
        if not raw or len(raw) > A.MAX_FILE or ctype not in _IMAGES:
            skipped.append(name)
            continue
        if space is not None and len(raw) > space:
            full.append(name)
            continue
        if space is not None:
            space -= len(raw)
        p = CleaningPhoto(company_id=t.company_id, task_id=t.id, filename=name, content_type=ctype, size=len(raw),
                          added_by=str(request.session.get("user", ""))[:100])
        p.data = raw
        db.add(p)
    audit(db, _actor(request), "cleaning.problem", f"Sprzątanie {t.apartment.name} {t.day:%d.%m}: zgłoszenie",
          company_id=t.company_id, entity="cleaning", entity_id=t.id)
    db.commit()
    msg = "Zapisano zgłoszenie." if text else "Zapisano."
    if skipped:
        msg += " Pominięte pliki (tylko zdjęcia do 10 MB): " + ", ".join(skipped) + "."
    if full:
        msg += " " + quota.FULL_MSG.format(names=", ".join(full))
    _flash(request, msg)
    return _go(f"{_base(request)}/{t.id}#zgloszenie")


@router.get("/sprzatanie/zdjecie/{pid}")
def cleaning_photo(pid: int, request: Request, db: Session = Depends(get_db)):
    p = db.get(CleaningPhoto, pid)
    if p is None:
        raise HTTPException(404)
    _task(request, db, p.task_id)  # ta sama firma; osoba sprzatajaca tylko przy swoim sprzataniu
    data = p.data
    if data is None:
        raise HTTPException(404)
    ctype = p.content_type if p.content_type in _IMAGES else "application/octet-stream"
    safe = "".join(ch if ch.isascii() and ch.isprintable() and ch not in '"\\' else "_" for ch in p.filename) or "zdjecie"
    return Response(data, media_type=ctype, headers={
        "Content-Disposition": f"inline; filename=\"{safe}\"; filename*=UTF-8''{urlquote(p.filename)}",
        "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"})
