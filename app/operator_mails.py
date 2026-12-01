"""Panel Sygnavo -> Maile: wzory maili do klientow, kolejka do zatwierdzenia, wlasne maile do firm.
Tylko operator (jak reszta Panelu Sygnavo); klient dostaje 404. Logika w app/sygnavo_mails.py."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from . import features
from . import sygnavo_mails as sm
from .db import get_db
from .models import SygnavoMail, SygnavoTemplate
from .operator_panel import _log, _require

router = APIRouter()


def _back(request: Request, msg: str, to: str = "/operator/maile") -> RedirectResponse:
    request.session["flash"] = msg
    return RedirectResponse(to, status_code=303)


def _who(request: Request) -> str:
    return f"operator ({request.session.get('user', '?')})"


def _body_from_form(form) -> tuple[str, str]:
    """(tekst, html) z edytora Grafika/HTML (htmledit.js), tak samo jak szablony skrzynek."""
    from .mail import service as mail

    raw = (form.get("body") or "").replace("\r\n", "\n").strip()
    if form.get("body_fmt") == "html":
        h = mail.clean_html(raw)
        return mail.html_to_text(h), h
    return raw, ""


def _tags_error(*parts: str) -> str:
    bad = sm.unknown_tags(" ".join(parts))
    return ("Nieznane znaczniki: " + ", ".join("{" + b + "}" for b in bad) + ". Użyj znaczników z listy.") if bad else ""


@router.get("/operator/maile", response_class=HTMLResponse)
def mails_page(request: Request, db: Session = Depends(get_db)):
    from .main import render

    _require(db, request)
    waiting = sm.pending(db)
    return render(request, db, "operator_mails.html", waiting=waiting, systems=sm.systems(db),
                  own=sm.own_templates(db), history=sm.history(db), STATES=sm.MAIL_STATES,
                  editor={m.id: (m.body_html or sm.text_to_html(m.body)) for m in waiting})


# --- kolejka: zatwierdz / odrzuc / ponow ------------------------------------------------------------


def _mail(db: Session, mid: int) -> SygnavoMail:
    m = db.get(SygnavoMail, mid)
    if m is None:
        raise HTTPException(404)
    return m


@router.post("/operator/maile/{mid}/wyslij")
async def mail_approve(mid: int, request: Request, db: Session = Depends(get_db)):
    _require(db, request)
    m = _mail(db, mid)
    form = await request.form()
    body = html_ = None
    if "body" in form:
        body, html_ = _body_from_form(form)
    try:
        sm.approve(db, m, _who(request), subject=form.get("subject"), body=body, body_html=html_)
    except ValueError as e:
        db.commit()  # przypomnienie nieaktualne: zapisujemy ten stan
        return _back(request, str(e))
    _log(db, request, "operator.client_mail", f"Zatwierdzony mail do {m.to_email}: {m.subject}")
    db.commit()
    return _back(request, f"Wysyłamy „{m.subject}” do {m.to_email}. Wyjdzie w ciągu minuty.")


@router.post("/operator/maile/{mid}/odrzuc")
def mail_reject(mid: int, request: Request, db: Session = Depends(get_db)):
    _require(db, request)
    m = _mail(db, mid)
    try:
        sm.reject(db, m, _who(request))
    except ValueError as e:
        return _back(request, str(e))
    _log(db, request, "operator.client_mail", f"Odrzucony mail do {m.to_email}: {m.subject}")
    db.commit()
    return _back(request, f"Nie wyślemy „{m.subject}”.")


@router.post("/operator/maile/{mid}/ponow")
def mail_retry(mid: int, request: Request, db: Session = Depends(get_db)):
    _require(db, request)
    sm.retry(db, _mail(db, mid))
    db.commit()
    return _back(request, "Spróbujemy wysłać jeszcze raz w ciągu minuty.")


# --- wzory systemowe -------------------------------------------------------------------------------


def _form_page(request: Request, db: Session, *, t: dict, action: str, system_key: str = "", error: str = ""):
    from .main import render

    preview_ctx = sm.sample_context(db, system_key)
    subject, _, _ = sm.render_tpl(t, preview_ctx)
    return render(request, db, "operator_mail_form.html", t=t, action=action, system_key=system_key, error=error,
                  editor_html=sm.editor_html(t), PLACEHOLDERS=sm.PLACEHOLDERS, preview_subject=subject,
                  sample=preview_ctx)


@router.get("/operator/maile/wzor/{key}", response_class=HTMLResponse)
def system_form(key: str, request: Request, db: Session = Depends(get_db)):
    _require(db, request)
    if key not in sm.SYSTEM:
        raise HTTPException(404)
    return _form_page(request, db, t=sm.system(db, key), action=f"/operator/maile/wzor/{key}", system_key=key)


@router.post("/operator/maile/wzor/{key}")
async def system_save(key: str, request: Request, db: Session = Depends(get_db)):
    _require(db, request)
    if key not in sm.SYSTEM:
        raise HTTPException(404)
    form = await request.form()
    body, html_ = _body_from_form(form)
    t = sm.system(db, key) | {"subject": " ".join((form.get("subject") or "").split())[:300], "body": body,
                              "body_html": html_, "approve": form.get("approve") == "1" and sm.SYSTEM[key][3]}
    err = ("Podaj temat i treść." if not (t["subject"] and body.strip()) else "") or _tags_error(t["subject"], body)
    if key == "aktywacja" and "{link_aktywacji}" not in body:
        err = err or "Ten mail musi mieć {link_aktywacji}, inaczej klient nie aktywuje konta."
    if err:
        return _form_page(request, db, t=t, action=f"/operator/maile/wzor/{key}", system_key=key, error=err)
    row = sm.system_row(db, key) or SygnavoTemplate(key=key, name=sm.SYSTEM[key][0])
    row.subject, row.body, row.body_html, row.approve = t["subject"], body, html_, t["approve"]
    db.add(row)
    _log(db, request, "operator.mail_template", f"Wzor maila do klientow: {sm.SYSTEM[key][0]}"
         + (" (po zatwierdzeniu)" if t["approve"] else ""))
    db.commit()
    return _back(request, f"Zapisano wzór „{sm.SYSTEM[key][0]}”.")


@router.post("/operator/maile/wzor/{key}/domyslny")
def system_reset(key: str, request: Request, db: Session = Depends(get_db)):
    _require(db, request)
    row = sm.system_row(db, key) if key in sm.SYSTEM else None
    if row is not None:
        db.delete(row)
        _log(db, request, "operator.mail_template", f"Wzor maila do klientow przywrocony: {sm.SYSTEM[key][0]}")
        db.commit()
    return _back(request, "Przywrócono domyślną treść i ustawienie wysyłki.")


# --- wlasne szablony -------------------------------------------------------------------------------


def _own(db: Session, tid: int) -> SygnavoTemplate:
    t = db.get(SygnavoTemplate, tid)
    if t is None or t.key is not None:
        raise HTTPException(404)
    return t


def _own_dict(t: SygnavoTemplate | None) -> dict:
    if t is None:
        return {"name": "", "subject": "", "body": "Dzień dobry {osoba},\n\n\n\nPozdrawiamy\nSygnavo", "body_html": "",
                "id": None}
    return {"name": t.name, "subject": t.subject, "body": t.body, "body_html": t.body_html, "id": t.id}


@router.get("/operator/maile/szablon/nowy", response_class=HTMLResponse)
def own_new(request: Request, db: Session = Depends(get_db)):
    _require(db, request)
    return _form_page(request, db, t=_own_dict(None), action="/operator/maile/szablon/nowy")


@router.get("/operator/maile/szablon/{tid}", response_class=HTMLResponse)
def own_edit(tid: int, request: Request, db: Session = Depends(get_db)):
    _require(db, request)
    return _form_page(request, db, t=_own_dict(_own(db, tid)), action=f"/operator/maile/szablon/{tid}")


async def _own_save(request: Request, db: Session, t: SygnavoTemplate, action: str):
    form = await request.form()
    body, html_ = _body_from_form(form)
    d = {"name": (form.get("name") or "").strip()[:120], "subject": " ".join((form.get("subject") or "").split())[:300],
         "body": body, "body_html": html_, "id": t.id}
    err = ("Podaj nazwę, temat i treść." if not (d["name"] and d["subject"] and body.strip()) else "") \
        or _tags_error(d["subject"], body)
    if err:
        return _form_page(request, db, t=d, action=action, error=err)
    t.name, t.subject, t.body, t.body_html = d["name"], d["subject"], body, html_
    db.add(t)
    _log(db, request, "operator.mail_template", f"Szablon maila do klientow: {t.name}")
    db.commit()
    return _back(request, f"Zapisano szablon „{t.name}”.")


@router.post("/operator/maile/szablon/nowy")
async def own_create(request: Request, db: Session = Depends(get_db)):
    _require(db, request)
    return await _own_save(request, db, SygnavoTemplate(key=None), "/operator/maile/szablon/nowy")


@router.post("/operator/maile/szablon/{tid}")
async def own_update(tid: int, request: Request, db: Session = Depends(get_db)):
    _require(db, request)
    return await _own_save(request, db, _own(db, tid), f"/operator/maile/szablon/{tid}")


@router.post("/operator/maile/szablon/{tid}/usun")
def own_delete(tid: int, request: Request, db: Session = Depends(get_db)):
    _require(db, request)
    t = _own(db, tid)
    name = t.name
    db.delete(t)
    _log(db, request, "operator.mail_template", f"Usuniety szablon maila do klientow: {name}")
    db.commit()
    return _back(request, f"Usunięto szablon „{name}”.")


# --- wlasny mail do firm ---------------------------------------------------------------------------


def _groups(db: Session) -> dict[str, str]:
    out = dict(sm.GROUPS)
    for key, (name, _) in features.plan_names(db).items():
        if key != features.INTERNAL:
            out[f"plan:{key}"] = f"Na planie {name}"
    return out


def _compose(request: Request, db: Session, d: dict, error: str = "", confirm: list | None = None):
    from .main import render

    sample = sm.sample_context(db)
    subject, _, _ = sm.render_tpl(d, sample)
    return render(request, db, "operator_mail_compose.html", d=d, t=d, sample=sample, clients=sm.clients(db),
                  sg_groups=_groups(db),
                  own=sm.own_templates(db), PLACEHOLDERS=sm.PLACEHOLDERS, editor_html=sm.editor_html(d),
                  error=error, confirm=confirm, preview_subject=subject)


@router.get("/operator/maile/nowy", response_class=HTMLResponse)
def compose(request: Request, szablon: int = 0, db: Session = Depends(get_db)):
    _require(db, request)
    t = db.get(SygnavoTemplate, szablon) if szablon else None
    d = _own_dict(t if t is not None and t.key is None else None) | {"group": "wybrane", "ids": []}
    return _compose(request, db, d)


@router.post("/operator/maile/nowy", response_class=HTMLResponse)
async def compose_post(request: Request, db: Session = Depends(get_db)):
    from . import owner_notify

    _require(db, request)
    form = await request.form()
    body, html_ = _body_from_form(form)
    ids = [int(x) for x in form.getlist("org") if str(x).isdigit()]
    group = form.get("group") or "wybrane"
    d = {"name": "", "subject": " ".join((form.get("subject") or "").split())[:300], "body": body, "body_html": html_,
         "id": None, "group": group, "ids": ids}
    err = ("Podaj temat i treść." if not (d["subject"] and body.strip()) else "") or _tags_error(d["subject"], body)
    if err:
        return _compose(request, db, d, err)
    action = form.get("action") or ""
    if action == "test":
        to = owner_notify.recipients(db)
        if not to:
            return _compose(request, db, d, "Najpierw wpisz swój adres w Panel Sygnavo → Powiadomienia.")
        subject, text, h = sm.render_tpl(d, sm.sample_context(db))
        sm.queue(db, "test", None, ", ".join(to), "[TEST] " + subject, text, h, approved_by=_who(request))
        db.commit()
        request.session["flash"] = f"Kopia testowa (na przykładowej firmie) wyjdzie na {', '.join(to)} w ciągu minuty."
        return _compose(request, db, d)
    targets = sm.select_clients(db, group, ids)
    if not targets:
        return _compose(request, db, d, "Nie wybrano żadnej firmy (albo w tej grupie nie ma firm).")
    if action != "send" or form.get("count") != str(len(targets)):
        return _compose(request, db, d, confirm=targets)  # najpierw lista adresatow do potwierdzenia
    n = sm.send_own(db, d, targets, _who(request))
    _log(db, request, "operator.client_mail", f"Wlasny mail „{d['subject']}” do {n} firm: "
         + ", ".join(r["org"].name for r in targets)[:900])
    db.commit()
    return _back(request, f"Wysyłamy „{d['subject']}” do {n} firm. Maile wyjdą w ciągu kilku minut.")
