"""Strony modulu "Pracownicy" (logika w app/pracownicy.py).

/moj            - panel pracownika: start/koniec pracy, dopisanie czasu, wnioski, saldo urlopu, karta miesiaca.
/pracownicy     - szef (wlasciciel, ksiegowosc): kartoteka, wnioski, nieobecnosci, czas pracy, zamkniecie
                  miesiaca, kalendarz zespolu, ustawienia.

Dostep: middleware w app/main.py (rola: app/users.py, modul: features "pracownicy"). Pracownik widzi tylko
swoje dane: kazda strona /moj bierze karte z konta zalogowanej osoby, nigdy z adresu.
"""
from __future__ import annotations

import datetime as dt
import os
from decimal import Decimal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import clock, notify, prawo_watch, quota, swieta
from . import pracownicy as P
from .db import get_db
from .models import (Absence, AbsenceFile, Company, EmployeeDocument, MonthConfirmation, TimeCorrection, TimeEntry, User,
                     WorkMonth)
from .services import audit

router = APIRouter()
_INLINE = {"application/pdf", "image/jpeg", "image/png", "image/webp", "image/gif"}


def _m():
    from . import main

    return main


def _actor(request: Request) -> str:
    return _m().web_actor(request)


def _ctx() -> dict:
    return {"KINDS": P.KINDS, "STATUSES": P.STATUSES, "CONTRACT_KINDS": P.CONTRACT_KINDS, "hm": P.hm,
            "MONTHS": P.MONTHS, "DAYS_SHORT": P.DAYS_SHORT, "DOC_KINDS": P.DOC_KINDS, "DOC_GROUPS": P.DOC_GROUPS,
            "doc_state": P.doc_state, "WORK_SYSTEMS": P.WORK_SYSTEMS,
            "PROOF_KINDS": P.PROOF_KINDS}


def _render(request: Request, db: Session, name: str, **ctx):
    return _m().render(request, db, name, **{**_ctx(), **ctx})


def _go(url: str):
    return _m().redirect(url)


def _flash(request: Request, text: str) -> None:
    _m().flash(request, text)


def _company(request: Request, db: Session):
    return _m().current_company(request, db)


def _emp(request: Request, db: Session, eid) -> P.Employee:
    e = P.get_employee(db, _company(request, db).id, eid)
    if e is None:
        raise HTTPException(404)
    return e


def _me(request: Request, db: Session) -> P.Employee | None:
    return P.for_user(db, request.session.get("user_id"))


def _safe_back(back: str, default: str) -> str:
    return back if back.startswith("/") and not back.startswith("//") else default


async def _files(request: Request, form, db: Session, a: Absence) -> str:
    """Zalaczniki wniosku (zaswiadczenie, L4). Zwraca komunikat o pominietych plikach albo ""."""
    skipped, full = [], []
    space = quota.room(db, a.company_id)
    for f in form.getlist("files"):
        if not getattr(f, "filename", None):
            continue
        raw = await f.read()
        name = os.path.basename(f.filename.replace("\\", "/"))[:200]
        if not raw or len(raw) > P.MAX_FILE:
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
        db.add(AbsenceFile(company_id=a.company_id, absence_id=a.id, filename=name, content_type=ctype,
                           size=len(raw), data=raw, added_by=str(request.session.get("user", ""))[:100]))
    msg = ""
    if skipped:
        msg += " Pominięte pliki (puste albo ponad 10 MB): " + ", ".join(skipped) + "."
    if full:
        msg += " " + quota.FULL_MSG.format(names=", ".join(full))
    return msg


def _file_response(f: AbsenceFile, pobierz: int = 0) -> Response:
    inline = f.content_type in _INLINE and not pobierz
    ctype = f.content_type if f.content_type in _INLINE else "application/octet-stream"
    safe = "".join(ch if ch.isascii() and ch.isprintable() and ch not in '"\\' else "_" for ch in f.filename) or "plik"
    disp = f"{'inline' if inline else 'attachment'}; filename=\"{safe}\"; filename*=UTF-8''{quote(f.filename)}"
    return Response(f.data, media_type=ctype, headers={"Content-Disposition": disp, "X-Content-Type-Options": "nosniff",
                                                       "Content-Security-Policy": "sandbox"})


def _parse_hours(v: str) -> int:
    v = (v or "").strip()
    if not v:
        return 0
    try:
        return max(0, int(v))
    except ValueError:
        raise P.EmployeeError("Liczbę godzin wpisz jako liczbę całkowitą, np. 3.")


def _karta_pdf(db: Session, e: P.Employee, y: int, m: int) -> Response:
    from weasyprint import HTML

    import base64

    view = P.month_view(db, e, y, m)
    conf = P.confirmation(db, e, y, m)
    sig = ("data:image/png;base64," + base64.b64encode(conf.signature).decode()) if conf and conf.signature else ""
    html = _m().templates.get_template("pracownicy_karta_pdf.html").render(
        v=view, e=e, company=db.get(Company, e.company_id), now=clock.now_local(), conf=conf, sig=sig,
        changes=P.changes(db, e.company_id, e.id, view["first"], view["last"]), **_ctx())
    name = f"karta-pracy-{e.last_name or 'pracownik'}-{y}-{m:02d}"
    safe = "".join(ch if ch.isascii() and ch.isalnum() or ch in "-_" else "_" for ch in name)
    return Response(HTML(string=html, base_url=str(_m().HERE)).write_pdf(), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{safe}.pdf"'})


# ================================================================== panel pracownika (/moj)


def _moj_ctx(db: Session, e: P.Employee) -> dict:
    today = clock.today_local()
    return {"me": e, "today": today, "open": P.open_entry(db, e),
            "today_rows": P.entries(db, e, today, today), "bal": P.balance(db, e, today.year) if e.contract_kind == "praca" else None,
            "limits": P.limits(db, e, today.year) if e.contract_kind == "praca" else [],
            "mine": P.absences(db, e.company_id, employee_id=e.id)[:30],
            "holiday": swieta.holiday_name(today), "workday": swieta.is_workday(today),
            "holidays": sorted(swieta.holidays(today.year).items()),
            "terms": P.current_terms(P.documents(db, e.company_id, e.id), today)}


@router.get("/moj", response_class=HTMLResponse)
def moj(request: Request, db: Session = Depends(get_db)):
    e = _me(request, db)
    if e is None:
        return _render(request, db, "pracownicy_moj.html", me=None)
    ctx = _moj_ctx(db, e)
    db.commit()  # saldo moglo zalozyc wiersz wymiaru urlopu na nowy rok
    return _render(request, db, "pracownicy_moj.html", company=db.get(Company, e.company_id), **ctx)


def _need_me(request: Request, db: Session) -> P.Employee:
    e = _me(request, db)
    if e is None:
        raise HTTPException(404)
    return e


@router.post("/moj/start")
def moj_start(request: Request, db: Session = Depends(get_db)):
    e = _need_me(request, db)
    try:
        t = P.start_work(db, e, _actor(request))
    except P.EmployeeError as err:
        _flash(request, str(err))
        return _go("/moj")
    audit(db, _actor(request), "pracownik.start", f"{e.name}: początek pracy {t.start_at:%d.%m %H:%M}",
          company_id=e.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, f"Zapisano początek pracy: {t.start_at:%H:%M}.")
    return _go("/moj")


@router.post("/moj/koniec")
def moj_stop(request: Request, db: Session = Depends(get_db)):
    e = _need_me(request, db)
    try:
        t = P.stop_work(db, e)
    except P.EmployeeError as err:
        _flash(request, str(err))
        return _go("/moj")
    audit(db, _actor(request), "pracownik.koniec",
          f"{e.name}: koniec pracy {t.end_at:%d.%m %H:%M} ({P.hm(t.minutes)} h)",
          company_id=e.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, f"Zapisano koniec pracy: {t.end_at:%H:%M}. Dziś: {P.hm(t.minutes)} h.")
    return _go("/moj")


@router.post("/moj/czas")
def moj_add_time(request: Request, day: str = Form(""), start: str = Form(""), end: str = Form(""),
                 brk: str = Form(""), note: str = Form(""), back: str = Form(""), db: Session = Depends(get_db)):
    e = _need_me(request, db)
    back = _safe_back(back, "/moj")
    try:
        d = P._date(day) or clock.today_local()
        t = P.add_entry(db, e, d, start, end, brk, note, _actor(request), by_employee=True)
    except P.EmployeeError as err:
        _flash(request, str(err))
        return _go(back)
    audit(db, _actor(request), "pracownik.czas",
          f"{e.name}: czas pracy {t.day:%d.%m.%Y} {t.start_at:%H:%M}–{t.end_at:%H:%M}",
          company_id=e.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, f"Zapisano: {t.day:%d.%m} {t.start_at:%H:%M}–{t.end_at:%H:%M} ({P.hm(t.minutes)} h). "
                    "Zmienić wpis może już tylko szef.")
    return _go(back)


@router.get("/moj/czas", response_class=HTMLResponse)
def moj_month(request: Request, m: str = "", db: Session = Depends(get_db)):
    e = _need_me(request, db)
    y, mo = P.month_arg(m)
    return _render(request, db, "pracownicy_moj_czas.html", me=e, v=P.month_view(db, e, y, mo),
                   prev=P.month_shift(y, mo, -1), next=P.month_shift(y, mo, 1), m=f"{y}-{mo:02d}",
                   today=clock.today_local(), company=db.get(Company, e.company_id),
                   conf=P.confirmation(db, e, y, mo))


@router.post("/moj/czas/potwierdz")
def moj_month_confirm(request: Request, m: str = Form(""), signature: str = Form(""), zgoda: str = Form(""),
                      db: Session = Depends(get_db)):
    """Pracownik potwierdza godziny zamknietego miesiaca (wlasciciel 5.12: "podpisywac liste godzin przez telefon")."""
    e = _need_me(request, db)
    y, mo = P.month_arg(m)
    back = f"/moj/czas?m={y}-{mo:02d}#potwierdz"
    v = P.month_view(db, e, y, mo)
    if not v["closed"]:
        _flash(request, "Godziny potwierdzisz, gdy szef zamknie miesiąc.")
        return _go(back)
    if zgoda != "1":
        _flash(request, "Zaznacz, że godziny się zgadzają.")
        return _go(back)
    try:
        png = P.signature_png(signature)
    except P.EmployeeError as err:
        _flash(request, str(err))
        return _go(back)
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "")).split(",")[0]
    db.add(MonthConfirmation(company_id=e.company_id, employee_id=e.id, year=y, month=mo, worked=v["tot"]["worked"],
                             norm=v["tot"]["norm"], signature=png, ip=ip.strip()[:64],
                             device=(request.headers.get("user-agent") or "")[:300],
                             by_login=str(request.session.get("user", ""))[:200]))
    audit(db, _actor(request), "pracownik.potwierdzenie", f"{e.name}: potwierdzono godziny {mo:02d}.{y} "
          f"({P.hm(v['tot']['worked'])} h)", company_id=e.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, f"Dziękujemy, godziny za {P.MONTHS[mo - 1]} {y} są potwierdzone.")
    return _go(back)


@router.get("/moj/czas/podpis/{cid}.png")
def moj_signature(cid: int, request: Request, db: Session = Depends(get_db)):
    e = _need_me(request, db)
    c = db.get(MonthConfirmation, cid)
    if c is None or c.employee_id != e.id or not c.signature:
        raise HTTPException(404)
    return Response(c.signature, media_type="image/png", headers={"Cache-Control": "private, max-age=300"})


@router.post("/moj/poprawka")
def moj_correction(request: Request, day: str = Form(""), text: str = Form(""), back: str = Form(""),
                   db: Session = Depends(get_db)):
    e = _need_me(request, db)
    back = _safe_back(back, "/moj/czas")
    text = (text or "").strip()
    try:
        d = P._date(day)
    except P.EmployeeError as err:
        _flash(request, str(err))
        return _go(back)
    if d is None or not text:
        _flash(request, "Wybierz dzień i napisz, co trzeba poprawić.")
        return _go(back)
    c = TimeCorrection(company_id=e.company_id, employee_id=e.id, day=d, text=text[:2000])
    db.add(c)
    db.flush()
    notify.emit(db, e.company_id, "wniosek", f"Prośba o poprawkę czasu pracy: {e.name}",
                f"{d:%d.%m.%Y}: {text[:200]}", url=f"/pracownicy/{e.id}/czas?m={d:%Y-%m}",
                dedupe_key=f"poprawka-{c.id}")
    audit(db, _actor(request), "pracownik.poprawka", f"{e.name}: prośba o poprawkę czasu {d:%d.%m.%Y}",
          company_id=e.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, "Wysłano prośbę o poprawkę do szefa.")
    return _go(back)


@router.get("/moj/wnioski/nowy", response_class=HTMLResponse)
def moj_request_form(request: Request, rodzaj: str = "wypoczynkowy", db: Session = Depends(get_db)):
    e = _need_me(request, db)
    today = clock.today_local()
    return _render(request, db, "pracownicy_wniosek.html", me=e, form={"kind": rodzaj, "od": today.isoformat(),
                                                                         "do": today.isoformat()},
                   bal=P.balance(db, e, today.year) if e.contract_kind == "praca" else None,
                   krew_dni=P.settings(db, e.company_id)["krew_dni"], company=db.get(Company, e.company_id))


@router.post("/moj/wnioski")
async def moj_request(request: Request, db: Session = Depends(get_db)):
    e = _need_me(request, db)
    form = await request.form()
    kind, comment = str(form.get("kind") or ""), str(form.get("comment") or "")
    try:
        start = P._date(str(form.get("od") or ""))
        end = P._date(str(form.get("do") or "")) or start
        if start is None:
            raise P.EmployeeError("Wybierz datę „od”.")
        a = P.create(db, e, kind, start, end, _parse_hours(str(form.get("hours") or "")), comment,
                     _actor(request), by_employee=True)
    except P.EmployeeError as err:
        today = clock.today_local()
        return _render(request, db, "pracownicy_wniosek.html", me=e, error=str(err),
                       form={"kind": kind, "od": form.get("od"), "do": form.get("do"), "hours": form.get("hours"),
                             "comment": comment},
                       bal=P.balance(db, e, today.year) if e.contract_kind == "praca" else None,
                       krew_dni=P.settings(db, e.company_id)["krew_dni"], company=db.get(Company, e.company_id))
    extra = await _files(request, form, db, a)
    notify.emit(db, e.company_id, "wniosek", f"Wniosek: {e.name}", P.describe(a), url="/pracownicy/wnioski",
                dedupe_key=f"wniosek-{a.id}")
    audit(db, _actor(request), "pracownik.wniosek", f"{e.name}: wniosek {P.describe(a)}",
          company_id=e.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, f"Wysłano wniosek: {P.describe(a)}. Szef dostał powiadomienie." + extra)
    return _go("/moj")


@router.post("/moj/wnioski/{aid}/anuluj")
def moj_request_cancel(aid: int, request: Request, db: Session = Depends(get_db)):
    e = _need_me(request, db)
    a = db.get(Absence, aid)
    if a is None or a.employee_id != e.id:
        raise HTTPException(404)
    try:
        P.cancel(db, a, _actor(request), by_employee=True)
    except P.EmployeeError as err:
        _flash(request, str(err))
        return _go("/moj")
    audit(db, _actor(request), "pracownik.wniosek_anuluj", f"{e.name}: anulowano wniosek {P.describe(a)}",
          company_id=e.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, "Wniosek anulowany.")
    return _go("/moj")


def _new_dates(od: str, do: str) -> tuple[dt.date, dt.date]:
    start = P._date(od)
    if start is None:
        raise P.EmployeeError("Wybierz nową datę „od”.")
    return start, P._date(do) or start


@router.post("/moj/wnioski/{aid}/daty")
def moj_request_dates(aid: int, request: Request, od: str = Form(""), do: str = Form(""), note: str = Form(""),
                      db: Session = Depends(get_db)):
    """Pracownik: wniosek, ktory czeka - nowe daty od razu (dalej czeka); zaakceptowany - prosba o zmiane dat."""
    e = _need_me(request, db)
    a = db.get(Absence, aid)
    if a is None or a.employee_id != e.id:
        raise HTTPException(404)
    old = P.describe(a)
    try:
        start, end = _new_dates(od, do)
        if a.status == "pending":
            P.reschedule(db, a, start, end, _actor(request), by_employee=True, note=note)
            title, msg = f"Zmiana dat wniosku: {e.name}", f"{old} → {P.span(a.date_from, a.date_to)}"
            done = f"Zmieniono daty wniosku: {P.describe(a)}. Wniosek dalej czeka na decyzję szefa."
        else:
            P.ask_change(db, a, start, end, note, _actor(request))
            title, msg = f"Prośba o zmianę dat: {e.name}", f"{old} → {P.span(a.change_from, a.change_to)}"
            done = "Wysłano prośbę o zmianę dat. Do decyzji szefa obowiązują dotychczasowe daty."
    except P.EmployeeError as err:
        _flash(request, str(err))
        return _go("/moj#wnioski")
    notify.emit(db, e.company_id, "wniosek", title, msg + (f". {note.strip()[:300]}" if note.strip() else ""),
                url="/pracownicy/wnioski", dedupe_key=f"daty-{a.id}-{clock.now_utc():%Y%m%d%H%M%S}")
    audit(db, _actor(request), "pracownik.wniosek_daty", f"{e.name}: {title.split(':')[0].lower()} – {msg}",
          company_id=e.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, done + " Szef dostał powiadomienie.")
    return _go("/moj#wnioski")


@router.post("/moj/wnioski/{aid}/daty/wycofaj")
def moj_request_dates_withdraw(aid: int, request: Request, db: Session = Depends(get_db)):
    e = _need_me(request, db)
    a = db.get(Absence, aid)
    if a is None or a.employee_id != e.id:
        raise HTTPException(404)
    try:
        P.withdraw_change(db, a, _actor(request))
    except P.EmployeeError as err:
        _flash(request, str(err))
        return _go("/moj#wnioski")
    audit(db, _actor(request), "pracownik.wniosek_daty", f"{e.name}: wycofano prośbę o zmianę dat – {P.describe(a)}",
          company_id=e.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, "Prośba o zmianę dat wycofana.")
    return _go("/moj#wnioski")


@router.get("/moj/wnioski/{aid}/pliki/{fid}")
def moj_file(aid: int, fid: int, request: Request, pobierz: int = 0, db: Session = Depends(get_db)):
    e = _need_me(request, db)
    f = db.get(AbsenceFile, fid)
    a = db.get(Absence, aid)
    if f is None or a is None or f.absence_id != a.id or a.employee_id != e.id:
        raise HTTPException(404)
    return _file_response(f, pobierz)


@router.get("/moj/karta.pdf")
def moj_pdf(request: Request, m: str = "", db: Session = Depends(get_db)):
    e = _need_me(request, db)
    y, mo = P.month_arg(m)
    return _karta_pdf(db, e, y, mo)


# ================================================================== szef: kartoteka


@router.get("/pracownicy", response_class=HTMLResponse)
def staff_list(request: Request, q: str = "", widok: str = "", db: Session = Depends(get_db)):
    company = _company(request, db)
    active = {"": True, "zakonczeni": False, "wszyscy": None}.get(widok, True)
    rows = P.employees(db, company.id, active, q)
    today = clock.today_local()
    bal = {e.id: P.balance(db, e, today.year) for e in rows if e.contract_kind == "praca" and e.active}
    terms: dict[int, list] = {}
    for t in P.expiring(db, company.id, today):
        terms.setdefault(t["doc"].employee_id, []).append(t)
    db.commit()
    return _render(request, db, "pracownicy_list.html", rows=rows, q=q, widok=widok, bal=bal, terms=terms, year=today.year,
                   status=P.today_status(db, company.id, today), pending=P.pending_count(db, company.id),
                   total=len(P.employees(db, company.id, True)), price=P.EMPLOYEE_PRICE)


def _form_page(request: Request, db: Session, e: P.Employee, error: str | None = None, form=None):
    years, rest = divmod(e.prior_months or 0, 12)
    return _render(request, db, "pracownicy_form.html", e=e, error=error, f=form, prior_years=years, prior_rest=rest)


@router.get("/pracownicy/nowy", response_class=HTMLResponse)
def staff_new(request: Request, db: Session = Depends(get_db)):
    e = P.Employee(company_id=_company(request, db).id, contract_kind="praca", fte=Decimal("1.00"),
                   daily_minutes=480, prior_months=0, no_hours=False, active=True)
    return _form_page(request, db, e)


@router.post("/pracownicy/nowy")
async def staff_create(request: Request, db: Session = Depends(get_db)):
    company = _company(request, db)
    form = await request.form()
    e = P.Employee(company_id=company.id)
    try:
        P.apply_form(e, form)
    except P.EmployeeError as err:
        return _form_page(request, db, e, str(err), form)
    db.add(e)
    db.flush()
    audit(db, _actor(request), "pracownik.dodaj", f"Dodano pracownika: {e.name}",
          company_id=company.id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, f"Dodano: {e.name}. Sprawdź wymiar urlopu i, jeśli trzeba, załóż konto do panelu.")
    return _go(f"/pracownicy/{e.id}")


@router.get("/pracownicy/wnioski", response_class=HTMLResponse)
def requests_list(request: Request, status: str = "", db: Session = Depends(get_db)):
    company = _company(request, db)
    rows = P.absences(db, company.id, status=status if status in P.STATUSES else None)
    pending = [a for a in rows if a.status == "pending"]
    history = [a for a in rows if a.status != "pending"][:200]
    corrections = list(db.scalars(select(TimeCorrection).where(TimeCorrection.company_id == company.id,
                                                               TimeCorrection.status == "open")
                                  .order_by(TimeCorrection.created_at)))
    bal = {(a.employee_id, a.date_from.year): P.balance(db, a.employee, a.date_from.year) for a in pending
           if a.kind in P.LEAVE_KINDS and a.employee.contract_kind == "praca"}
    return _render(request, db, "pracownicy_wnioski.html", pending=pending, history=history, status=status,
                   corrections=corrections, pending_n=P.pending_count(db, company.id), bal=bal,
                   changes=P.change_requests(db, company.id))


def _absence(request: Request, db: Session, aid: int) -> Absence:
    a = db.get(Absence, aid)
    if a is None or a.company_id != _company(request, db).id:
        raise HTTPException(404)
    return a


@router.post("/pracownicy/wnioski/{aid}/decyzja")
def request_decide(aid: int, request: Request, approve: str = Form(""), answer: str = Form(""),
                   back: str = Form(""), db: Session = Depends(get_db)):
    a = _absence(request, db, aid)
    back = _safe_back(back, "/pracownicy/wnioski")
    ok = approve == "1"
    try:
        P.decide(db, a, ok, answer, _actor(request))
    except P.EmployeeError as err:
        _flash(request, str(err))
        return _go(back)
    e = a.employee
    word = "zaakceptowany" if ok else "odrzucony"
    if e.user_id:
        notify.emit(db, a.company_id, "wniosek_decyzja", f"Wniosek {word}", P.describe(a)
                    + (f". {a.answer}" if a.answer else ""), url="/moj", dedupe_key=f"decyzja-{a.id}",
                    user_id=e.user_id)
    audit(db, _actor(request), "pracownik.decyzja", f"{e.name}: wniosek {word} – {P.describe(a)}",
          company_id=a.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, f"{e.name}: wniosek {word}." + (" Pracownik dostał powiadomienie." if e.user_id else ""))
    return _go(back)


@router.post("/pracownicy/wnioski/{aid}/daty")
def request_dates(aid: int, request: Request, od: str = Form(""), do: str = Form(""), note: str = Form(""),
                  back: str = Form(""), db: Session = Depends(get_db)):
    """Szef zmienia daty wniosku przed decyzja (np. po rozmowie z pracownikiem); wniosek dalej czeka."""
    a = _absence(request, db, aid)
    back = _safe_back(back, "/pracownicy/wnioski")
    old = P.describe(a)
    try:
        start, end = _new_dates(od, do)
        P.reschedule(db, a, start, end, _actor(request), by_employee=False, note=note)
    except P.EmployeeError as err:
        _flash(request, str(err))
        return _go(back)
    e = a.employee
    msg = f"{old} → {P.span(a.date_from, a.date_to)}"
    if e.user_id:
        notify.emit(db, a.company_id, "wniosek_decyzja", "Szef zmienił daty wniosku",
                    msg + (f". {note.strip()[:300]}" if note.strip() else ""), url="/moj#wnioski",
                    dedupe_key=f"daty-szef-{a.id}-{clock.now_utc():%Y%m%d%H%M%S}", user_id=e.user_id)
    audit(db, _actor(request), "pracownik.wniosek_daty", f"{e.name}: szef zmienił daty wniosku – {msg}",
          company_id=a.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, f"{e.name}: nowe daty {P.span(a.date_from, a.date_to)}. Wniosek dalej czeka na Twoją decyzję.")
    return _go(back)


@router.post("/pracownicy/wnioski/{aid}/zmiana")
def request_change_decide(aid: int, request: Request, approve: str = Form(""), answer: str = Form(""),
                          back: str = Form(""), db: Session = Depends(get_db)):
    """Szef przyjmuje albo odrzuca prosbe pracownika o zmiane dat zaakceptowanej nieobecnosci."""
    a = _absence(request, db, aid)
    back = _safe_back(back, "/pracownicy/wnioski")
    ok = approve == "1"
    try:
        ch = P.decide_change(db, a, ok, answer, _actor(request))
    except P.EmployeeError as err:
        _flash(request, str(err))
        return _go(back)
    e = a.employee
    word = "przyjęta" if ok else "odrzucona"
    msg = f"{P.span(ch.old_from, ch.old_to)} → {P.span(ch.new_from, ch.new_to)}"
    if e.user_id:
        notify.emit(db, a.company_id, "wniosek_decyzja", f"Zmiana dat {word}",
                    msg + (f". {answer.strip()[:300]}" if answer.strip() else ""), url="/moj#wnioski",
                    dedupe_key=f"zmiana-{ch.id}", user_id=e.user_id)
    audit(db, _actor(request), "pracownik.decyzja", f"{e.name}: zmiana dat {word} – {msg}",
          company_id=a.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, f"{e.name}: zmiana dat {word}." + (" Pracownik dostał powiadomienie." if e.user_id else ""))
    return _go(back)


@router.post("/pracownicy/wnioski/{aid}/zaswiadczenie")
def request_ask_certificate(aid: int, request: Request, answer: str = Form(""), db: Session = Depends(get_db)):
    """Krwiodawstwo, L4 itd. (nie mozna odmowic): szef prosi o zaswiadczenie, wniosek dalej czeka."""
    a = _absence(request, db, aid)
    e = a.employee
    if a.status != "pending":
        _flash(request, "Ten wniosek ma już decyzję.")
        return _go("/pracownicy/wnioski")
    text = "Dołącz zaświadczenie (zdjęcie albo skan) w Moim panelu przy tym wniosku." + (
        f" {answer.strip()[:500]}" if answer.strip() else "")
    if e.user_id:
        notify.emit(db, a.company_id, "wniosek_decyzja", "Szef prosi o zaświadczenie", f"{P.describe(a)}. {text}",
                    url="/moj#wnioski", dedupe_key=f"zaswiadczenie-{a.id}-{clock.now_utc():%Y%m%d%H%M}",
                    user_id=e.user_id)
    audit(db, _actor(request), "pracownik.prosba_zaswiadczenie", f"{e.name}: prośba o zaświadczenie – {P.describe(a)}",
          company_id=a.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, f"{e.name}: poproszono o zaświadczenie." + ("" if e.user_id else
                     " Pracownik nie ma konta w panelu, więc powiedz mu to osobiście."))
    return _go("/pracownicy/wnioski")


@router.post("/moj/wnioski/{aid}/pliki")
async def moj_request_add_file(aid: int, request: Request, db: Session = Depends(get_db)):
    """Pracownik dolacza zaswiadczenie pozniej (np. krwiodawstwo: zaswiadczenie jest dopiero po oddaniu krwi)."""
    e = _need_me(request, db)
    a = db.get(Absence, aid)
    if a is None or a.employee_id != e.id:
        raise HTTPException(404)
    if a.status not in P.ACTIVE_STATUSES:
        _flash(request, "Ten wniosek jest zamknięty.")
        return _go("/moj#wnioski")
    form = await request.form()
    before = len(a.files)
    extra = await _files(request, form, db, a)
    db.flush()
    db.refresh(a)
    if len(a.files) == before:
        _flash(request, "Nie dodano pliku." + extra)
        return _go("/moj#wnioski")
    notify.emit(db, a.company_id, "wniosek", f"{e.name}: dołączono zaświadczenie", P.describe(a),
                url="/pracownicy/wnioski", dedupe_key=f"plik-{a.id}-{len(a.files)}")
    audit(db, _actor(request), "pracownik.wniosek_plik", f"{e.name}: dołączono plik do {P.describe(a)}",
          company_id=e.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, "Dołączono zaświadczenie. Szef dostał powiadomienie." + extra)
    return _go("/moj#wnioski")


@router.post("/pracownicy/wnioski/{aid}/anuluj")
def request_cancel(aid: int, request: Request, back: str = Form(""), db: Session = Depends(get_db)):
    a = _absence(request, db, aid)
    back = _safe_back(back, "/pracownicy/wnioski")
    try:
        P.cancel(db, a, _actor(request), by_employee=False)
    except P.EmployeeError as err:
        _flash(request, str(err))
        return _go(back)
    e = a.employee
    if e.user_id:
        notify.emit(db, a.company_id, "wniosek_decyzja", "Nieobecność cofnięta", P.describe(a), url="/moj",
                    dedupe_key=f"cofniety-{a.id}", user_id=e.user_id)
    audit(db, _actor(request), "pracownik.anuluj", f"{e.name}: cofnięto {P.describe(a)}",
          company_id=a.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, f"{e.name}: cofnięto {P.describe(a)}.")
    return _go(back)


@router.get("/pracownicy/wnioski/{aid}/pliki/{fid}")
def request_file(aid: int, fid: int, request: Request, pobierz: int = 0, db: Session = Depends(get_db)):
    a = _absence(request, db, aid)
    f = db.get(AbsenceFile, fid)
    if f is None or f.absence_id != a.id:
        raise HTTPException(404)
    return _file_response(f, pobierz)


@router.get("/pracownicy/kalendarz", response_class=HTMLResponse)
def team_calendar(request: Request, m: str = "", p: int = 0, db: Session = Depends(get_db)):
    company = _company(request, db)
    y, mo = P.month_arg(m)
    people = P.employees(db, company.id, active=None)
    sel = p if any(e.id == p for e in people) else 0
    return _render(request, db, "pracownicy_kalendarz.html", cal=P.team_calendar(db, company.id, y, mo, sel or None),
                   people=people, sel=sel,
                   y=y, mo=mo, m=f"{y}-{mo:02d}", prev=P.month_shift(y, mo, -1), next=P.month_shift(y, mo, 1),
                   today=clock.today_local(), norm=swieta.month_norm(y, mo), pending=P.pending_count(db, company.id))


@router.get("/pracownicy/kalendarz/rok", response_class=HTMLResponse)
def team_calendar_year(request: Request, r: int = 0, p: int = 0, db: Session = Depends(get_db)):
    """Caly rok do wgladu (wlasciciel 5.12): 12 wierszy miesiecy x 31 dni, dla wszystkich albo jednej osoby."""
    company = _company(request, db)
    today = clock.today_local()
    y = r if 2000 <= r <= 2100 else today.year
    people = P.employees(db, company.id, active=None)
    sel = p if any(e.id == p for e in people) else 0
    return _render(request, db, "pracownicy_kalendarz_rok.html", y=y, today=today, sel=sel,
                   cal=P.year_calendar(db, company.id, y, sel or None),
                   people=people, pending=P.pending_count(db, company.id))


def _back_to_calendar(back: str, start) -> str:
    if back.startswith("/pracownicy/kalendarz") and back != "/pracownicy/kalendarz":
        return back
    return f"/pracownicy/kalendarz?m={start:%Y-%m}" if start else "/pracownicy/kalendarz"


@router.get("/pracownicy/nieobecnosc/nowa", response_class=HTMLResponse)
def staff_absence_new(request: Request, pracownik: int = 0, od: str = "", back: str = "",
                      db: Session = Depends(get_db)):
    """Dodaj nieobecnosc z kalendarza (wlasciciel 5.12: "jak dodawac urlop"): wybor osoby, daty z kliknietego dnia."""
    company = _company(request, db)
    day = P._date(od) or clock.today_local()
    return _absence_new_page(request, db, company, {"employee_id": pracownik, "kind": "wypoczynkowy",
                                                     "od": day.isoformat(), "do": day.isoformat()},
                             _safe_back(back, f"/pracownicy/kalendarz?m={day:%Y-%m}"))


def _absence_new_page(request: Request, db: Session, company, f: dict, back: str, error: str = ""):
    return _render(request, db, "pracownicy_nieobecnosc.html", af=f, back=back, error=error,
                   people=P.employees(db, company.id), krew_dni=P.settings(db, company.id)["krew_dni"],
                   pending=P.pending_count(db, company.id))


@router.post("/pracownicy/nieobecnosc")
async def staff_absence_from_calendar(request: Request, db: Session = Depends(get_db)):
    company = _company(request, db)
    form = await request.form()
    back = _safe_back(request.query_params.get("back") or "", "/pracownicy/kalendarz")
    raw = str(form.get("employee_id") or "")
    e = P.get_employee(db, company.id, int(raw)) if raw.isdigit() else None
    f = {"employee_id": raw, "kind": str(form.get("kind") or ""), "od": form.get("od"), "do": form.get("do"),
         "hours": form.get("hours"), "comment": str(form.get("comment") or "")}
    if e is None or not e.active:
        return _absence_new_page(request, db, company, f, back, "Wybierz pracownika.")
    a, err = await _add_absence(request, db, e, form)
    if err:
        return _absence_new_page(request, db, company, f, back, err)
    return _go(_back_to_calendar(back, a.date_from))


@router.get("/pracownicy/ustawienia", response_class=HTMLResponse)
def staff_settings(request: Request, db: Session = Depends(get_db)):
    company = _company(request, db)
    today = clock.today_local()
    return _render(request, db, "pracownicy_ustawienia.html", st=P.settings(db, company.id),
                   holidays=sorted(swieta.holidays(today.year).items()), year=today.year,
                   holidays_next=sorted(swieta.holidays(today.year + 1).items()),
                   law_checked=prawo_watch.status(db), pending=P.pending_count(db, company.id))


@router.post("/pracownicy/ustawienia")
def staff_settings_save(request: Request, krew_dni: str = Form("2"), noc_od: str = Form("22"),
                        db: Session = Depends(get_db)):
    company = _company(request, db)
    st = P.save_settings(db, company.id, 1 if krew_dni == "1" else 2, 21 if noc_od == "21" else 22)
    audit(db, _actor(request), "pracownicy.ustawienia",
          f"Pracownicy: krwiodawstwo {st['krew_dni']} dni, pora nocna od {st['noc_od']}:00", company_id=company.id)
    db.commit()
    _flash(request, "Zapisano ustawienia.")
    return _go("/pracownicy/ustawienia")


# ================================================================== szef: czas pracy (zbiorczo)


@router.get("/pracownicy/czas", response_class=HTMLResponse)
def time_overview(request: Request, m: str = "", db: Session = Depends(get_db)):
    company = _company(request, db)
    y, mo = P.month_arg(m)
    wm = db.scalar(select(WorkMonth).where(WorkMonth.company_id == company.id, WorkMonth.year == y,
                                             WorkMonth.month == mo))
    return _render(request, db, "pracownicy_czas.html", rows=P.overview(db, company.id, y, mo), y=y, mo=mo,
                   m=f"{y}-{mo:02d}", prev=P.month_shift(y, mo, -1), next=P.month_shift(y, mo, 1),
                   norm=swieta.month_norm(y, mo), wm=wm if wm and wm.closed_at else None,
                   confs=P.confirmations(db, company.id, y, mo), pending=P.pending_count(db, company.id))


@router.get("/pracownicy/czas.csv")
def time_csv(request: Request, m: str = "", db: Session = Depends(get_db)):
    company = _company(request, db)
    y, mo = P.month_arg(m)
    return Response(P.overview_csv(db, company.id, y, mo), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="czas-pracy-{y}-{mo:02d}.csv"'})


@router.post("/pracownicy/czas/zamknij")
def time_close(request: Request, m: str = Form(""), closed: str = Form("1"), db: Session = Depends(get_db)):
    company = _company(request, db)
    y, mo = P.month_arg(m)
    shut = closed == "1"
    if shut:
        rows = P.overview(db, company.id, y, mo)
        open_n = sum(r["tot"]["open"] for r in rows)
        if open_n:
            _flash(request, f"Nie można zamknąć: {open_n} wpis(y) bez godziny zakończenia. Uzupełnij je najpierw.")
            return _go(f"/pracownicy/czas?m={y}-{mo:02d}")
    P.set_closed(db, company.id, y, mo, shut, _actor(request))
    if shut:
        for emp in P.employees(db, company.id):
            if emp.user_id and not emp.no_hours:
                notify.emit(db, company.id, "wniosek_decyzja", f"Potwierdź godziny za {P.MONTHS[mo - 1]} {y}",
                            "Szef zamknął miesiąc. Sprawdź godziny i potwierdź je podpisem w Moim panelu.",
                            url=f"/moj/czas?m={y}-{mo:02d}#potwierdz", dedupe_key=f"potwierdz-{emp.id}-{y}-{mo}",
                            user_id=emp.user_id)
    audit(db, _actor(request), "pracownicy.miesiac",
          f"Czas pracy {mo:02d}.{y}: {'zamknięto' if shut else 'otwarto ponownie'}", company_id=company.id)
    db.commit()
    _flash(request, f"Miesiąc {P.MONTHS[mo - 1]} {y} " + ("zamknięty: nikt już nie zmieni czasu pracy ani nieobecności."
                                                         if shut else "otwarty ponownie."))
    return _go(f"/pracownicy/czas?m={y}-{mo:02d}")


@router.post("/pracownicy/poprawki/{rid}/zalatwione")
def correction_done(rid: int, request: Request, back: str = Form(""), db: Session = Depends(get_db)):
    c = db.get(TimeCorrection, rid)
    if c is None or c.company_id != _company(request, db).id:
        raise HTTPException(404)
    back = _safe_back(back, "/pracownicy/wnioski")
    if c.status == "open":
        c.status, c.done_by, c.done_at = "done", _actor(request)[:100], clock.now_utc()
        e = c.employee
        if e.user_id:
            notify.emit(db, c.company_id, "wniosek_decyzja", "Poprawka czasu pracy załatwiona",
                        f"{c.day:%d.%m.%Y}", url=f"/moj/czas?m={c.day:%Y-%m}", dedupe_key=f"poprawka-ok-{c.id}",
                        user_id=e.user_id)
        audit(db, _actor(request), "pracownik.poprawka_ok", f"{e.name}: załatwiono prośbę o poprawkę {c.day:%d.%m.%Y}",
              company_id=c.company_id, entity="employee", entity_id=e.id)
        db.commit()
        _flash(request, "Oznaczono jako załatwione.")
    return _go(back)


# ================================================================== szef: karta pracownika


def _card(request: Request, db: Session, e: P.Employee, **extra):
    today = clock.today_local()
    year = today.year
    ctx = dict(e=e, today=today, year=year,
               bal=P.balance(db, e, year) if e.contract_kind == "praca" else None,
               bal_next=None, limits=P.limits(db, e, year) if e.contract_kind == "praca" else [],
               rows=P.absences(db, e.company_id, employee_id=e.id)[:100],
               auto_days=P.auto_leave_days(e, year), staz=P.staz_months(e, today),
               open=P.open_entry(db, e), krew_dni=P.settings(db, e.company_id)["krew_dni"],
               user=db.get(User, e.user_id) if e.user_id else None)
    docs = P.documents(db, e.company_id, e.id)
    current = {t["doc"].id for t in P.current_terms(docs, today)}
    ctx.update(docs=docs, superseded={d.id for d in docs if d.valid_until and d.id not in current},
               doc_error=False, docf=None)
    db.commit()
    return _render(request, db, "pracownicy_card.html", **{**ctx, **extra})


@router.get("/pracownicy/{eid}", response_class=HTMLResponse)
def staff_card(eid: int, request: Request, db: Session = Depends(get_db)):
    return _card(request, db, _emp(request, db, eid))


@router.get("/pracownicy/{eid}/edytuj", response_class=HTMLResponse)
def staff_edit_form(eid: int, request: Request, db: Session = Depends(get_db)):
    return _form_page(request, db, _emp(request, db, eid))


@router.post("/pracownicy/{eid}/edytuj")
async def staff_edit(eid: int, request: Request, db: Session = Depends(get_db)):
    e = _emp(request, db, eid)
    form = await request.form()
    try:
        P.apply_form(e, form)
    except P.EmployeeError as err:
        db.rollback()
        e = _emp(request, db, eid)
        return _form_page(request, db, e, str(err), form)
    audit(db, _actor(request), "pracownik.edytuj", f"Zmieniono dane pracownika: {e.name}",
          company_id=e.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, "Zapisano.")
    return _go(f"/pracownicy/{e.id}")


@router.post("/pracownicy/{eid}/urlop")
def staff_leave(eid: int, request: Request, year: int = Form(0), days: str = Form(""), carryover: str = Form(""),
                auto: str = Form(""), db: Session = Depends(get_db)):
    e = _emp(request, db, eid)
    if not 2000 <= year <= 2100:
        raise HTTPException(400)
    ly = P.leave_year(db, e, year)
    if auto == "1":
        ly.days, ly.auto = P.auto_leave_days(e, year), True
    else:
        try:
            d, c = int(days or 0), int(carryover or 0)
        except ValueError:
            _flash(request, "Wpisz liczbę dni.")
            return _go(f"/pracownicy/{e.id}#urlop")
        if not (0 <= d <= 60 and 0 <= c <= 120):
            _flash(request, "Urlop: od 0 do 60 dni, zaległy od 0 do 120 dni.")
            return _go(f"/pracownicy/{e.id}#urlop")
        ly.days, ly.carryover, ly.auto = d, c, False
    audit(db, _actor(request), "pracownik.urlop",
          f"{e.name}: urlop {year} = {ly.days} dni + zaległy {ly.carryover}", company_id=e.company_id,
          entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, f"Zapisano urlop na {year}: {ly.days} dni + zaległy {ly.carryover}.")
    return _go(f"/pracownicy/{e.id}#urlop")


@router.post("/pracownicy/{eid}/nieobecnosc")
async def staff_absence(eid: int, request: Request, db: Session = Depends(get_db)):
    e = _emp(request, db, eid)
    form = await request.form()
    kind, comment = str(form.get("kind") or ""), str(form.get("comment") or "")
    a, err = await _add_absence(request, db, e, form)
    if err:
        e = _emp(request, db, eid)
        return _card(request, db, e, error=err, af={"kind": kind, "od": form.get("od"), "do": form.get("do"),
                                                    "hours": form.get("hours"), "comment": comment})
    return _go(f"/pracownicy/{e.id}#nieobecnosci")


async def _add_absence(request: Request, db: Session, e: P.Employee, form):
    """Szef wpisuje nieobecnosc (od razu zaakceptowana). Zwraca (wpis, None) albo (None, blad)."""
    kind, comment = str(form.get("kind") or ""), str(form.get("comment") or "")
    try:
        start = P._date(str(form.get("od") or ""))
        end = P._date(str(form.get("do") or "")) or start
        if start is None:
            raise P.EmployeeError("Wybierz datę „od”.")
        a = P.create(db, e, kind, start, end, _parse_hours(str(form.get("hours") or "")), comment,
                     _actor(request), by_employee=False)
    except P.EmployeeError as err:
        db.rollback()
        return None, str(err)
    extra = await _files(request, form, db, a)
    if e.user_id:
        notify.emit(db, e.company_id, "wniosek_decyzja", "Szef wpisał nieobecność", P.describe(a), url="/moj",
                    dedupe_key=f"wpis-{a.id}", user_id=e.user_id)
    audit(db, _actor(request), "pracownik.nieobecnosc", f"{e.name}: wpisano {P.describe(a)}",
          company_id=e.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, f"Wpisano: {P.describe(a)}." + extra)
    return a, None


@router.post("/pracownicy/{eid}/konto")
def staff_account(eid: int, request: Request, email: str = Form(""), password: str = Form(""),
                  db: Session = Depends(get_db)):
    e = _emp(request, db, eid)
    if e.user_id and db.get(User, e.user_id) is not None:
        _flash(request, "Ten pracownik ma już konto.")
        return _go(f"/pracownicy/{e.id}#konto")
    if not e.active:
        _flash(request, "Współpraca zakończona: najpierw przywróć pracownika.")
        return _go(f"/pracownicy/{e.id}#konto")
    try:
        u = P.user_for_new_account(db, e, request.session.get("org_id"), email or e.email, password)
    except P.EmployeeError as err:
        return _card(request, db, e, error=str(err), acc={"email": email})
    audit(db, _actor(request), "user.add", f"Dodano konto pracownika {u.login} ({e.name}), rola Pracownik",
          company_id=e.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, f"Konto gotowe. Login: {u.login}. Przekaż pracownikowi hasło startowe; "
                    "przy pierwszym logowaniu ustawi własne.")
    return _go(f"/pracownicy/{e.id}#konto")


@router.post("/pracownicy/{eid}/konto/{state}")
def staff_account_state(eid: int, state: str, request: Request, db: Session = Depends(get_db)):
    e = _emp(request, db, eid)
    u = db.get(User, e.user_id) if e.user_id else None
    if u is None or u.organisation_id != request.session.get("org_id") or state not in ("wylacz", "wlacz"):
        raise HTTPException(404)
    if u.role != "pracownik":
        _flash(request, "To konto ma inną rolę: zmień je w Ustawienia → Użytkownicy.")
        return _go(f"/pracownicy/{e.id}#konto")
    u.active = state == "wlacz" and e.active
    audit(db, _actor(request), "user.edit",
          f"Konto pracownika {u.login}: {'włączone' if u.active else 'wyłączone'}", company_id=e.company_id,
          entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, "Konto włączone." if u.active else "Konto wyłączone: pracownik nie zaloguje się do panelu.")
    return _go(f"/pracownicy/{e.id}#konto")


@router.post("/pracownicy/{eid}/zakoncz")
def staff_end(eid: int, request: Request, ended_on: str = Form(""), db: Session = Depends(get_db)):
    e = _emp(request, db, eid)
    try:
        d = P._date(ended_on) or clock.today_local()
    except P.EmployeeError as err:
        _flash(request, str(err))
        return _go(f"/pracownicy/{e.id}")
    e.active, e.ended_on = False, d
    u = db.get(User, e.user_id) if e.user_id else None
    if u is not None and u.role == "pracownik":
        u.active = False
    audit(db, _actor(request), "pracownik.zakoncz", f"{e.name}: zakończenie współpracy {d:%d.%m.%Y}",
          company_id=e.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, f"{e.name}: współpraca zakończona {d:%d.%m.%Y}. Dane i ewidencja zostają; "
                    "od następnego miesiąca nie płacisz za tę osobę.")
    return _go(f"/pracownicy/{e.id}")


@router.post("/pracownicy/{eid}/przywroc")
def staff_restore(eid: int, request: Request, db: Session = Depends(get_db)):
    e = _emp(request, db, eid)
    e.active, e.ended_on = True, None
    audit(db, _actor(request), "pracownik.przywroc", f"{e.name}: przywrócono", company_id=e.company_id,
          entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, f"{e.name}: przywrócono. Konto do panelu włącz osobno, jeśli trzeba.")
    return _go(f"/pracownicy/{e.id}")


# ================================================================== szef: czas pracy pracownika


@router.get("/pracownicy/{eid}/czas", response_class=HTMLResponse)
def staff_month(eid: int, request: Request, m: str = "", edit: int = 0, db: Session = Depends(get_db)):
    e = _emp(request, db, eid)
    y, mo = P.month_arg(m)
    v = P.month_view(db, e, y, mo)
    return _render(request, db, "pracownicy_czas_osoba.html", e=e, v=v, m=f"{y}-{mo:02d}",
                   prev=P.month_shift(y, mo, -1), next=P.month_shift(y, mo, 1), today=clock.today_local(),
                   edit=edit, changes=P.changes(db, e.company_id, e.id, v["first"], v["last"]),
                   corrections=list(db.scalars(select(TimeCorrection).where(
                       TimeCorrection.employee_id == e.id, TimeCorrection.day >= v["first"],
                       TimeCorrection.day <= v["last"]).order_by(TimeCorrection.day))))


@router.post("/pracownicy/{eid}/czas")
def staff_time_add(eid: int, request: Request, day: str = Form(""), start: str = Form(""), end: str = Form(""),
                   brk: str = Form(""), note: str = Form(""), reason: str = Form(""), db: Session = Depends(get_db)):
    e = _emp(request, db, eid)
    try:
        d = P._date(day)
        if d is None:
            raise P.EmployeeError("Wybierz dzień.")
        t = P.add_entry(db, e, d, start, end, brk, note, _actor(request), by_employee=False, reason=reason)
    except P.EmployeeError as err:
        _flash(request, str(err))
        return _go(f"/pracownicy/{e.id}/czas?m={(day or '')[:7]}")
    audit(db, _actor(request), "pracownik.czas_szef",
          f"{e.name}: dodano czas {t.day:%d.%m.%Y} {t.start_at:%H:%M}–{t.end_at:%H:%M} ({reason.strip()[:100]})",
          company_id=e.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, f"Dodano: {t.day:%d.%m} {t.start_at:%H:%M}–{t.end_at:%H:%M}.")
    return _go(f"/pracownicy/{e.id}/czas?m={t.day:%Y-%m}#d{t.day:%d}")


def _entry(request: Request, db: Session, e: P.Employee, tid: int) -> TimeEntry:
    t = db.get(TimeEntry, tid)
    if t is None or t.employee_id != e.id or t.company_id != e.company_id:
        raise HTTPException(404)
    return t


@router.post("/pracownicy/{eid}/czas/{tid}")
def staff_time_edit(eid: int, tid: int, request: Request, start: str = Form(""), end: str = Form(""),
                    brk: str = Form(""), note: str = Form(""), reason: str = Form(""), db: Session = Depends(get_db)):
    e = _emp(request, db, eid)
    t = _entry(request, db, e, tid)
    try:
        P.edit_entry(db, t, start, end, brk, note, reason, _actor(request))
    except P.EmployeeError as err:
        db.rollback()
        _flash(request, str(err))
        return _go(f"/pracownicy/{eid}/czas?m={t.day:%Y-%m}&edit={tid}#d{t.day:%d}")
    audit(db, _actor(request), "pracownik.czas_popraw",
          f"{e.name}: poprawiono czas {t.day:%d.%m.%Y} ({reason.strip()[:100]})",
          company_id=e.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, "Poprawka zapisana. Zostaje w historii zmian.")
    return _go(f"/pracownicy/{e.id}/czas?m={t.day:%Y-%m}#d{t.day:%d}")


@router.post("/pracownicy/{eid}/czas/{tid}/usun")
def staff_time_delete(eid: int, tid: int, request: Request, reason: str = Form(""), db: Session = Depends(get_db)):
    e = _emp(request, db, eid)
    t = _entry(request, db, e, tid)
    try:
        P.delete_entry(db, t, reason, _actor(request))
    except P.EmployeeError as err:
        _flash(request, str(err))
        return _go(f"/pracownicy/{eid}/czas?m={t.day:%Y-%m}&edit={tid}#d{t.day:%d}")
    audit(db, _actor(request), "pracownik.czas_usun", f"{e.name}: usunięto wpis {t.day:%d.%m.%Y} ({reason.strip()[:100]})",
          company_id=e.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, "Wpis usunięty. Zostaje w historii zmian.")
    return _go(f"/pracownicy/{e.id}/czas?m={t.day:%Y-%m}#d{t.day:%d}")


@router.get("/pracownicy/{eid}/karta.pdf")
def staff_pdf(eid: int, request: Request, m: str = "", db: Session = Depends(get_db)):
    e = _emp(request, db, eid)
    y, mo = P.month_arg(m)
    return _karta_pdf(db, e, y, mo)


# ================================================================== dokumenty pracownika (szef, ksiegowosc)


def _doc(request: Request, db: Session, eid: int, did: int) -> tuple[P.Employee, EmployeeDocument]:
    e = _emp(request, db, eid)
    d = db.get(EmployeeDocument, did)
    if d is None or d.employee_id != e.id or d.company_id != e.company_id:
        raise HTTPException(404)
    return e, d


def _doc_fields(form) -> tuple[dict, str]:
    f = {k: str(form.get(k) or "").strip() for k in ("kind", "title", "issued_on", "valid_until", "note")}
    if f["kind"] not in P.DOC_KINDS:
        return f, "Wybierz rodzaj dokumentu."
    for k in ("issued_on", "valid_until"):
        if f[k] and P._date(f[k]) is None:
            return f, "Zła data."
    if not P.DOC_KINDS[f["kind"]].expires:
        f["valid_until"] = ""
    if f["issued_on"] and f["valid_until"] and f["valid_until"] < f["issued_on"]:
        return f, "Data ważności jest wcześniejsza niż data wydania."
    return f, ""


@router.post("/pracownicy/{eid}/dokumenty")
async def staff_doc_add(eid: int, request: Request, db: Session = Depends(get_db)):
    e = _emp(request, db, eid)
    form = await request.form()
    f, err = _doc_fields(form)
    up = form.get("file")
    raw, name, ctype = b"", "", "application/octet-stream"
    if not err and getattr(up, "filename", None):
        raw = await up.read()
        name = os.path.basename(up.filename.replace("\\", "/"))[:200]
        ctype = (up.content_type or "").split(";")[0].strip().lower()[:100] or ctype
        if raw[:4] == b"%PDF":
            ctype = "application/pdf"
        if not raw or len(raw) > P.MAX_FILE:
            err = "Plik jest pusty albo ma ponad 10 MB."
        else:
            space = quota.room(db, e.company_id)
            if space is not None and len(raw) > space:
                err = quota.FULL_MSG.format(names=name)
    if not err and not raw and not f["valid_until"] and not f["issued_on"]:
        err = "Dodaj plik albo wpisz datę."
    if err:
        return _card(request, db, e, error=err, doc_error=True, docf=f)
    d = EmployeeDocument(company_id=e.company_id, employee_id=e.id, kind=f["kind"], title=f["title"][:200],
                         issued_on=P._date(f["issued_on"]), valid_until=P._date(f["valid_until"]),
                         note=f["note"][:500], added_by=str(request.session.get("user", ""))[:100])
    if raw:
        d.filename, d.content_type, d.size, d.data = name, ctype, len(raw), raw
    db.add(d)
    label = P.DOC_KINDS[d.kind].label
    audit(db, _actor(request), "pracownik.dokument", f"{e.name}: dodano dokument {label}"
          + (f", ważny do {d.valid_until:%d.%m.%Y}" if d.valid_until else ""), company_id=e.company_id,
          entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, f"Dodano: {label}.")
    return _go(f"/pracownicy/{e.id}#dokumenty")


@router.get("/pracownicy/{eid}/dokumenty/{did}")
def staff_doc_file(eid: int, did: int, request: Request, pobierz: int = 0, db: Session = Depends(get_db)):
    e, d = _doc(request, db, eid, did)
    if not d.stored:
        raise HTTPException(404)
    return _file_response(d, pobierz)


@router.post("/pracownicy/{eid}/dokumenty/{did}/edytuj")
async def staff_doc_edit(eid: int, did: int, request: Request, db: Session = Depends(get_db)):
    e, d = _doc(request, db, eid, did)
    form = await request.form()
    f, err = _doc_fields({**{k: form.get(k) for k in ("title", "issued_on", "valid_until", "note")}, "kind": d.kind})
    if err:
        _flash(request, err)
        return _go(f"/pracownicy/{e.id}#dokumenty")
    d.title, d.note = f["title"][:200], f["note"][:500]
    d.issued_on, d.valid_until = P._date(f["issued_on"]), P._date(f["valid_until"])
    audit(db, _actor(request), "pracownik.dokument_zmiana", f"{e.name}: zmieniono dokument {P.DOC_KINDS[d.kind].label}"
          + (f", ważny do {d.valid_until:%d.%m.%Y}" if d.valid_until else ""), company_id=e.company_id,
          entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, "Zapisano dokument.")
    return _go(f"/pracownicy/{e.id}#dokumenty")


@router.post("/pracownicy/{eid}/dokumenty/{did}/usun")
def staff_doc_delete(eid: int, did: int, request: Request, db: Session = Depends(get_db)):
    """Plik w magazynie bez wiersza w bazie sprzata zadanie files-sweep (jak przy innych plikach)."""
    e, d = _doc(request, db, eid, did)
    label = P.DOC_KINDS.get(d.kind, P.DOC_KINDS["inny"]).label
    db.delete(d)
    audit(db, _actor(request), "pracownik.dokument_usun", f"{e.name}: usunięto dokument {label}",
          company_id=e.company_id, entity="employee", entity_id=e.id)
    db.commit()
    _flash(request, f"Usunięto: {label}.")
    return _go(f"/pracownicy/{e.id}#dokumenty")
