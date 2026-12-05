"""Panel Sygnavo: strona wlasciciela Sygnavo (operatora platformy), nie klientow.

Lista organizacji (klientow abonamentu) z ich firmami, planem, statusem i przelacznikami modulow
(app/features.py). Widzi ja tylko operator: konto z dawnego loginu ADMIN_LOGIN albo login/e-mail z
SYGNAVO_OPERATORZY. Wlasciciel organizacji klienta (rola "wlasciciel") jej nie widzi - dostaje 404.
Kazda zmiana trafia do dziennika zdarzen.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import clock, config, features, tenancy
from .db import get_db
from .models import Company, Organisation, User
from .services import audit

router = APIRouter()


def is_operator(db: Session, request: Request) -> bool:
    user = db.get(User, request.session.get("user_id") or 0)
    if user is None or not user.active:
        return False
    names = {(user.login or "").lower(), (user.email or "").lower()} - {""}
    allowed = set(config.OPERATORS) or {config.ADMIN_LOGIN.lower()}
    return bool(names & allowed)


def _require(db: Session, request: Request) -> None:
    if not is_operator(db, request):
        raise HTTPException(404)  # nie zdradzamy, ze taka strona istnieje


def _actor(request: Request) -> str:
    return f"operator ({request.session.get('user', '?')})"


def _org_rows(db: Session, oid: int | None = None) -> list[dict]:
    """Wiersze organizacji do Panelu Sygnavo (oid = tylko ta jedna, do strony klienta)."""
    with tenancy.scope(None):  # operator widzi wszystkie organizacje
        q = select(Organisation).order_by(Organisation.id)
        orgs = list(db.scalars(q.where(Organisation.id == oid) if oid else q))
        companies: dict[int, list[Company]] = {}
        for c in db.scalars(select(Company).order_by(Company.id)):
            companies.setdefault(c.organisation_id or 0, []).append(c)
        users = dict(db.execute(select(User.organisation_id, func.count(User.id))
                                .where(User.active.is_(True)).group_by(User.organisation_id)).all())
        people: dict[int, list[User]] = {}
        for u in db.scalars(select(User).order_by(User.organisation_id, User.role != "wlasciciel", User.login)):
            people.setdefault(u.organisation_id, []).append(u)
        last = dict(db.execute(select(User.organisation_id, func.max(User.last_login_at))
                               .group_by(User.organisation_id)).all())
        rows = []
        from .models import Signup

        signed_up = set(db.scalars(select(Signup.organisation_id).where(Signup.organisation_id.is_not(None))))
        plans = features.load_plans(db)
        from . import storage_usage

        per_company = storage_usage.by_company(db, [c.id for cs in companies.values() for c in cs])
        where = {k: [p["name"] for p in plans if k in p["modules"]] for k in features.MODULES}
        from . import koszty_ai

        ocr = koszty_ai.usage_month(db)
        for o in orgs:
            mods = [{"key": k, "label": f.label, "on": features.enabled(o, k), "source": features.source(o, k),
                     "in_plan": features.plan_has(o.plan, k, db), "where": where[k]} for k, f in features.MODULES.items()]
            betas = [{"key": k, "label": f.label, "on": features.enabled(o, k), "stage": f.stage}
                     for k, f in features.FEATURES.items() if f.stage != "off"]
            rows.append({"org": o, "firms": [(c.short_name or c.name, c.nip) for c in companies.get(o.id, [])],
                         "users": users.get(o.id, 0), "people": people.get(o.id, []), "last_login": last.get(o.id), "modules": mods, "betas": betas,
                         "on_count": sum(m["on"] for m in mods), "in_trial": features.in_trial(o),
                         "self_signup": o.id in signed_up and o.plan != features.INTERNAL,
                         "ocr": {**ocr.get(o.id, {"all": 0, "reads": 0, "cost": 0}), "limit": koszty_ai.monthly_limit(o),
                                 "extra": o.ocr_extra_reads or 0, "on": features.enabled(o, koszty_ai.FEATURE)},
                         "addons": [m["label"] for m in mods if m["on"] and m["source"] == "recznie"],
                         "removed": [m["label"] for m in mods if not m["on"] and m["source"] == "recznie"],
                         **_money(db, o),
                         **_space(db, o, sum(sum(per_company[c.id].values()) for c in companies.get(o.id, [])))})
    return rows


def _money(db: Session, org: Organisation) -> dict:
    """Ile klient placi miesiecznie netto (cena planu x platne konta + Pracownicy + Recepcja), jak w
    app/plan_change.py, i stan platnosci w prostych slowach do listy klientow."""
    from decimal import Decimal

    from . import plan_change, signup

    prices = {p["key"]: Decimal(p["month"]) for p in signup.plan_choices(db)}
    if org.plan == features.INTERNAL:
        return {"monthly": None, "after_trial": None, "pay_state": "wewnetrzny"}
    extra = plan_change._employees(db, org, False, False)["emp_amount"] + plan_change.reception(db, org, False, False)["rec_amount"]
    seats = plan_change.users_count(db, org)

    def cost(plan: str) -> Decimal:
        return prices.get(plan, Decimal("0")) * seats + extra

    if org.status != "active":
        state = "zablokowana"
    elif features.free_of_charge(org):
        return {"monthly": Decimal("0"), "after_trial": None, "worth": cost(org.plan), "pay_state": "tester"}
    elif features.in_trial(org):
        state = "probny"
    elif plan_change.paid_active(org):
        state = "oplacony"
    elif org.plan == signup.FREE_PLAN:
        state = "darmowy"
    else:
        state = "nieoplacony"
    if state == "probny":
        return {"monthly": Decimal("0"), "after_trial": cost(org.chosen_plan or org.plan), "pay_state": state}
    return {"monthly": cost(org.plan), "after_trial": None, "pay_state": state}


def _match(row: dict, q: str) -> bool:
    """Szukanie klienta: kazde slowo w nazwie, firmach, NIP-ach albo loginach (bez wielkosci liter i ogonkow)."""
    from . import search

    o = row["org"]
    hay = search.fold(" ".join([o.name, *[f"{n} {nip or ''}" for n, nip in row["firms"]],
                                *[f"{u.login} {u.email or ''}" for u in row["people"]]]))
    digits = "".join(ch for ch in q if ch.isdigit())
    if digits and len(digits) >= 3 and not any(ch.isalpha() for ch in q):
        return any(digits in "".join(ch for ch in (nip or "") if ch.isdigit()) for _, nip in row["firms"])
    return all(w in hay for w in search.fold(q).split())


def _pending_signups(db: Session) -> list[dict]:
    """Rejestracje, w ktorych nikt jeszcze nie kliknal linku z e-maila (firmy jeszcze nie ma w Sygnavo)."""
    import datetime as dt
    import json

    from .models import Signup

    now = dt.datetime.now(dt.UTC).replace(tzinfo=None)
    out = []
    for s in db.scalars(select(Signup).where(Signup.confirmed_at.is_(None), Signup.expires_at > now)
                        .order_by(Signup.created_at.desc())):
        try:
            d = json.loads(s.data_json or "{}")
        except ValueError:
            d = {}
        out.append({"email": s.email, "name": d.get("name", ""), "nip": d.get("nip", ""), "plan": d.get("plan", ""),
                    "person": d.get("person", ""), "city": d.get("city", ""), "created": s.created_at, "expires": s.expires_at})
    return out


def _space(db: Session, org: Organisation, used: int) -> dict:
    """Zajetosc i limit miejsca organizacji dla Panelu Sygnavo (limit None = bez limitu, np. plan wewnetrzny)."""
    from . import quota

    limit = quota.limit_bytes(db, org)
    pct = int(used * 100 / limit) if limit else 0
    return {"space": used, "space_limit": limit, "space_pct": pct, "space_extra": quota.extra_gb(org),
            "space_extra_until": org.storage_extra_until if quota.extra_gb(org) else None,
            "space_level": "over" if limit and used >= limit else ("warn" if limit and pct >= quota.WARN_PCT else "")}


def _ocr_total(rows: list[dict]) -> dict:
    """Koszt ze zdjecia (AI) w tym miesiacu, wszystkie organizacje: do paska nad lista w Panelu Sygnavo."""
    from . import koszty_ai

    cfg = koszty_ai.settings()
    return {"reads": sum(r["ocr"]["reads"] for r in rows), "cost": sum(r["ocr"]["cost"] for r in rows),
            "model": cfg["model"], "key": bool(cfg["api_key"]), "alert": koszty_ai._alert_usd()}


def _log(db: Session, request: Request, action: str, summary: str) -> None:
    """Wpis w dzienniku firmy operatora (nie klienta: klient nie widzi notatek operatora)."""
    me = db.get(User, request.session.get("user_id") or 0)
    cid = db.scalar(select(Company.id).where(Company.organisation_id == me.organisation_id).order_by(Company.id)) if me else None
    audit(db, _actor(request), action, summary, company_id=cid or -1, entity="organisation")


def _org(db: Session, oid: int) -> Organisation:
    org = db.get(Organisation, oid)
    if org is None:
        raise HTTPException(404)
    return org


@router.get("/operator", response_class=HTMLResponse)
def panel(request: Request, org: int | None = None, q: str = "", db: Session = Depends(get_db)):
    """Lista klientow Sygnavo. Szczegoly klienta (plan, dodatki, osoby) na /operator/klient/{id}."""
    from .main import render

    _require(db, request)
    if org:  # dawne linki (np. w powiadomieniach o nowej firmie): od razu strona klienta
        return RedirectResponse(f"/operator/klient/{org}", status_code=303)
    from . import storage_usage, sygnavo_mails

    rows = _org_rows(db)
    me = db.get(User, request.session.get("user_id") or 0)
    mine = [r for r in rows if r["org"].plan == features.INTERNAL or (me and r["org"].id == me.organisation_id)]
    clients = [r for r in rows if r not in mine]
    q = q.strip()[:100]
    shown = [r for r in clients if _match(r, q)] if q else clients
    shown.sort(key=lambda r: r["org"].created_at or r["org"].id, reverse=True)
    pending = _pending_signups(db)
    stats = {"clients": len(clients), "paying": sum(r["pay_state"] == "oplacony" for r in clients),
             "trial": sum(r["pay_state"] == "probny" for r in clients),
             "free": sum(r["pay_state"] == "tester" for r in clients),
             "monthly": sum((r["monthly"] or 0) for r in clients if r["pay_state"] == "oplacony"),
             "pending": len(pending)}
    return render(request, db, "operator.html", rows=shown, mine=mine, stats=stats, pending=pending, q=q,
                  ocr_total=_ocr_total(rows), plans=features.plan_names(db), human_size=storage_usage.human,
                  sygnavo_waiting=len(sygnavo_mails.pending(db)))


def _client_page(request: Request, db: Session, oid: int, temp_password: dict | None = None):
    from . import storage_usage
    from .main import render
    from .users import has_2fa

    rows = _org_rows(db, oid)
    if not rows:
        raise HTTPException(404)
    me = db.get(User, request.session.get("user_id") or 0)
    r = rows[0]
    own = r["org"].plan == features.INTERNAL or bool(me and r["org"].id == me.organisation_id)
    return render(request, db, "operator_client.html", r=r, own=own, plans=features.plan_names(db),
                  human_size=storage_usage.human, me_2fa=has_2fa(me), temp_password=temp_password)


@router.get("/operator/klient/{oid}", response_class=HTMLResponse)
def client_page(oid: int, request: Request, db: Session = Depends(get_db)):
    _require(db, request)
    return _client_page(request, db, oid)


def _back(oid: int, anchor: str = "") -> RedirectResponse:
    return RedirectResponse(f"/operator/klient/{oid}" + (f"#{anchor}" if anchor else ""), status_code=303)


@router.post("/operator/{oid}/plan")
def set_plan(oid: int, request: Request, plan: str = Form(...), status: str = Form("active"),
             bez_oplat: str = Form(""), bez_oplat_pole: str = Form(""), db: Session = Depends(get_db)):
    """Plan, dostep i "Nie placi (tester)". Znacznik zmienia sie tylko, gdy formularz ma to pole (bez_oplat_pole)."""
    _require(db, request)
    if plan not in features.plan_names(db) or status not in ("active", "blocked"):
        raise HTTPException(400, "Nieznany plan lub status")
    with tenancy.scope(None):
        org = _org(db, oid)
        if status == "blocked" and org.id == db.get(User, request.session.get("user_id")).organisation_id:
            raise HTTPException(400, "Nie można zablokować własnej organizacji")
        old = (org.plan, org.status)
        was_free = features.free_of_charge(org)
        free = bool(bez_oplat) if bez_oplat_pole else was_free
        if free and org.plan == features.INTERNAL and plan == features.INTERNAL:
            free = was_free  # plan wewnetrzny i tak nic nie placi
        notes = []
        if free and not was_free and features.in_trial(org):
            # Tester w okresie probnym: zostaje na planie, ktory ma teraz (wybrany przy rejestracji), a okres probny
            # sie konczy (bez przypomnien i bez przejscia na Start).
            if plan == org.plan:
                plan = features.effective_plan(org) or plan
            notes.append(f"okres próbny do {clock.to_local(org.trial_ends_at):%d.%m.%Y} zakończony")
            org.trial_ends_at = None
        org.plan, org.status = plan, status
        if free != was_free:
            features.set_free_of_charge(org, free)
            notes.append("nie płaci (tester): " + ("tak" if free else "nie, od dziś płaci za plan"))
            from . import sygnavo_mails

            sygnavo_mails.expire_stale(db)  # czekajace przypomnienia o koncu okresu probnego nie wyjda
        _log(db, request, "operator.plan",
             f"Organizacja {org.id} {org.name}: plan {old[0]} → {plan}, status {old[1]} → {status}"
             + "".join(f"; {n}" for n in notes))
        db.commit()
    name = features.plan_names(db).get(plan, (plan,))[0]
    if free and not was_free:
        msg = f"{org.name}: nie płaci (tester). Ma plan {name} i dodatki bez opłat, bez przypomnień o płatności."
    elif was_free and not free:
        msg = (f"{org.name}: od dziś płaci za plan {name}. Klient opłaca go w Ustawienia → Plan i płatność "
               "(faktura z linkiem do zapłaty); na liście ma status „nieopłacony”, dopóki nie zapłaci.")
    else:
        msg = f"Zapisano plan i status: {org.name}."
    request.session["flash"] = msg
    return _back(oid)


@router.post("/operator/{oid}/odczyty")
def set_ocr_extra(oid: int, request: Request, extra: int = Form(0), db: Session = Depends(get_db)):
    """Pakiet odczytow AI kosztow ze zdjecia na miesiac (platny dodatek). Pakiet > 0 wlacza modul koszty_ai."""
    _require(db, request)
    if extra < 0 or extra > 100000:
        raise HTTPException(400, "Niepoprawna liczba")
    with tenancy.scope(None):
        org = _org(db, oid)
        old = org.ocr_extra_reads or 0
        org.ocr_extra_reads = extra
        if org.plan != features.INTERNAL:  # pakiet = wlaczony dodatek; 0 = jak w planie (plany go nie maja)
            features.set_enabled(db, org, "koszty_ai", True if extra > 0 else None)
        _log(db, request, "operator.odczyty_ai", f"Organizacja {org.id} {org.name}: pakiet odczytów AI {old} → {extra}")
        db.commit()
    request.session["flash"] = f"Zapisano pakiet odczytów AI: {org.name}."
    return _back(oid)


@router.post("/operator/{oid}/modul")
def set_module(oid: int, request: Request, key: str = Form(...), state: str = Form(...),
               db: Session = Depends(get_db)):
    """state: on / off / plan (przywroc stan z planu)."""
    _require(db, request)
    if features.get(key) is None or state not in ("on", "off", "plan"):
        raise HTTPException(400, "Nieznany moduł")
    with tenancy.scope(None):
        org = _org(db, oid)
        features.set_enabled(db, org, key, {"on": True, "off": False, "plan": None}[state])
        word = {"on": "włączony", "off": "wyłączony", "plan": "jak w planie"}[state]
        _log(db, request, "operator.modul", f"Organizacja {org.id} {org.name}: {features.get(key).label} - {word}")
        db.commit()
        request.session["flash"] = f"{features.get(key).label}: {word} ({org.name})."
    return _back(oid, f"m-{key}")


# --- edytor planow --------------------------------------------------------------------------------


def _plans_page(request: Request, db: Session, error: str = ""):
    from .main import render

    plans = features.load_plans(db)
    with tenancy.scope(None):
        used = dict(db.execute(select(Organisation.plan, func.count(Organisation.id)).group_by(Organisation.plan)).all())
    return render(request, db, "operator_plans.html", plans=plans, modules=features.MODULES, used=used, error=error)


@router.get("/operator/plany", response_class=HTMLResponse)
def plans_page(request: Request, db: Session = Depends(get_db)):
    _require(db, request)
    return _plans_page(request, db)


@router.post("/operator/plany")
async def plans_save(request: Request, db: Session = Depends(get_db)):
    """Jeden formularz: nazwa i cena kazdego planu oraz zaznaczone moduly (pola mod_<plan>)."""
    _require(db, request)
    form = await request.form()
    plans = features.load_plans(db)
    new = []
    for p in plans:
        if f"name_{p['key']}" not in form:  # plan dodany w innej karcie: zostaw bez zmian
            new.append(p)
            continue
        name = str(form.get(f"name_{p['key']}", p["name"])).strip()[:40] or p["name"]
        price = str(form.get(f"price_{p['key']}", p["price"])).strip()[:30]
        mods = [m for m in features.MODULES if m in form.getlist(f"mod_{p['key']}")]
        gb = features._int(form.get(f"gb_{p['key']}", p.get("gb", 0)), p.get("gb", 0))
        inv = features._int(form.get(f"inv_{p['key']}", p.get("invoices", 0)), p.get("invoices", 0))
        new.append({"key": p["key"], "name": name, "price": price, "modules": mods, "gb": gb, "invoices": inv})
    changes = []
    for old, cur in zip(plans, new):
        added = [features.MODULES[m].label for m in cur["modules"] if m not in old["modules"]]
        removed = [features.MODULES[m].label for m in old["modules"] if m not in cur["modules"]]
        bits = ([f"nazwa {old['name']} → {cur['name']}"] if old["name"] != cur["name"] else []) + \
               ([f"cena {old['price']} → {cur['price']}"] if old["price"] != cur["price"] else []) + \
               ([f"miejsce {old.get('gb')} → {cur['gb']} GB/os."] if old.get("gb") != cur["gb"] else []) + \
               ([f"faktur/mies. {old.get('invoices')} → {cur['invoices']}"] if old.get("invoices") != cur["invoices"] else []) + \
               ([f"dodano: {', '.join(added)}"] if added else []) + ([f"usunięto: {', '.join(removed)}"] if removed else [])
        if bits:
            changes.append(f"{cur['name']}: " + "; ".join(bits))
    features.save_plans(db, new)
    if changes:
        _log(db, request, "operator.plany", "Plany: " + " | ".join(changes))
    db.commit()
    request.session["flash"] = "Zapisano plany." if changes else "Bez zmian."
    return RedirectResponse("/operator/plany", status_code=303)


def _slug(text: str) -> str:
    import re
    import unicodedata

    t = unicodedata.normalize("NFKD", text.replace("ł", "l").replace("Ł", "L")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", t.lower()).strip("_")[:30]


@router.post("/operator/plany/nowy")
def plan_add(request: Request, name: str = Form(...), price: str = Form(""), kopiuj: str = Form(""),
             db: Session = Depends(get_db)):
    _require(db, request)
    plans = features.load_plans(db)
    name = name.strip()[:40]
    key = _slug(name)
    if not key or key == features.INTERNAL or any(p["key"] == key or p["name"].lower() == name.lower() for p in plans):
        return _plans_page(request, db, error=f"Plan „{name}” już jest albo nazwa jest pusta.")
    src = next((p for p in plans if p["key"] == kopiuj), None)
    plans = plans + [{"key": key, "name": name, "price": price.strip()[:30], "modules": list(src["modules"]) if src else [],
                      "gb": src.get("gb", 0) if src else 0, "invoices": src.get("invoices", 0) if src else 0}]
    features.save_plans(db, plans)
    _log(db, request, "operator.plany", f"Nowy plan {name} ({price})" + (f", moduły jak w {src['name']}" if src else ""))
    db.commit()
    request.session["flash"] = f"Dodano plan {name}."
    return RedirectResponse("/operator/plany", status_code=303)


@router.post("/operator/plany/{key}/usun")
def plan_delete(key: str, request: Request, db: Session = Depends(get_db)):
    _require(db, request)
    plans = features.load_plans(db)
    plan = next((p for p in plans if p["key"] == key), None)
    if plan is None:
        raise HTTPException(404)
    with tenancy.scope(None):
        n = db.scalar(select(func.count(Organisation.id)).where(Organisation.plan == key)) or 0
    if n:
        return _plans_page(request, db, error=f"Planu {plan['name']} używa {n} firm. Najpierw zmień im plan.")
    features.save_plans(db, [p for p in plans if p["key"] != key])
    _log(db, request, "operator.plany", f"Usunięto plan {plan['name']}")
    db.commit()
    request.session["flash"] = f"Usunięto plan {plan['name']}."
    return RedirectResponse("/operator/plany", status_code=303)


# --- przywracanie dostepu uzytkownikom klientow (sytuacje wyjatkowe) ---------------------------

ACCESS_ACTIONS = {
    "link": "wysłano link do zmiany hasła",
    "haslo": "nadano hasło tymczasowe",
    "2fa": "wyłączono weryfikację dwuetapową",
}


@router.post("/operator/{oid}/uzytkownik/{uid}/dostep")
def restore_access(oid: int, uid: int, request: Request, action: str = Form(""), reason: str = Form(""),
                   code: str = Form(""), db: Session = Depends(get_db)):
    """Obsluga Sygnavo przywraca dostep osobie z firmy klienta. Wymaga kodu 2FA operatora i powodu;
    zapis w dzienniku operatora i klienta, a osoba dostaje e-mail. Istniejacych hasel nikt nie widzi."""
    from . import recovery, totp
    from .main import render
    from .users import _secret, has_2fa

    _require(db, request)
    me = db.get(User, request.session.get("user_id") or 0)
    reason = " ".join(reason.split())[:300]

    def back(msg: str) -> RedirectResponse:
        request.session["flash"] = msg
        return _back(oid, "osoby")

    if action not in ACCESS_ACTIONS:
        raise HTTPException(400, "Nieznana akcja")
    if not has_2fa(me):
        return back("Najpierw włącz weryfikację dwuetapową na swoim koncie (Konto). Bez niej nie przywrócisz nikomu dostępu.")
    if len(reason) < 5:
        return back("Wpisz powód (min. 5 znaków), np. numer zgłoszenia albo rozmowa telefoniczna.")
    if not totp.verify(_secret(me), code):
        return back("Zły kod z Twojego telefonu. Nic nie zmieniono.")
    with tenancy.scope(None):
        user = db.get(User, uid)
        if user is None or user.organisation_id != oid:
            raise HTTPException(404)
        org = _org(db, oid)
        user.failed_logins, user.locked_until = 0, None
        temp = None
        if action == "link":
            if not recovery.recipients(user):
                return back(f"{user.login} nie ma adresu e-mail. Użyj hasła tymczasowego.")
            recovery.start_reset(db, user)
        elif action == "haslo":
            from . import password as pw

            temp = recovery.temp_password()
            user.password_hash = pw.hash_password(temp)
            user.must_change_password = True
            user.reset_nonce, user.reset_expires, user.reset_mail_pending = "", None, False
        else:
            user.totp_secret_enc, user.recovery_codes = "", ""
        what = ACCESS_ACTIONS[action]
        if action != "link":
            recovery.notify_access_change(user, what[0].upper() + what[1:], "obsługa Sygnavo")
        summary = f"{org.name}: {user.login}: {what}. Powód: {reason}"
        _log(db, request, "operator.access", summary)
        # Klient tez widzi ten wpis w swoim dzienniku (przejrzystosc).
        cid = db.scalar(select(Company.id).where(Company.organisation_id == oid).order_by(Company.id))
        audit(db, "obsługa Sygnavo", "user.access", f"{user.login}: {what}. Powód: {reason}",
              company_id=cid or -1, entity="user", entity_id=user.id)
        db.commit()
    if temp:
        # Haslo pokazujemy tylko w tej odpowiedzi; nie trafia do sesji, dziennika ani logow.
        return _client_page(request, db, oid, temp_password={"login": user.login, "password": temp, "org": oid})
    return back(f"{user.login}: {what}." + (" Link wyjdzie e-mailem w ciągu minuty." if action == "link" else ""))


@router.post("/operator/{oid}/usun")
def delete_org(oid: int, request: Request, confirm: str = Form(""), code: str = Form(""), db: Session = Depends(get_db)):
    """Calkowite usuniecie organizacji z rejestracji (np. firmy testowej). Wpisanie nazwy + kod 2FA operatora."""
    from . import org_delete, totp
    from .users import _secret, has_2fa

    _require(db, request)
    me = db.get(User, request.session.get("user_id") or 0)
    with tenancy.scope(None):
        org = _org(db, oid)
        name = org.name

        def back(msg: str, to: int | None = oid) -> RedirectResponse:
            request.session["flash"] = msg
            return _back(to) if to else RedirectResponse("/operator", status_code=303)

        why = org_delete.can_delete(db, org, me.organisation_id if me else None)
        if why:
            return back(why)
        if " ".join(confirm.split()) != " ".join(name.split()):
            return back("Nazwa się nie zgadza. Nic nie usunięto.")
        if has_2fa(me) and not totp.verify(_secret(me), code):
            return back("Zły kod z Twojego telefonu. Nic nie usunięto.")
        try:
            from . import signup

            counts = org_delete.delete_org(db, oid)
            signup.delete_contract(db, oid)
            from . import owner_notify
            owner_notify.forget_org(db, oid)
            from . import sygnavo_mails
            sygnavo_mails.forget_org(db, oid)
        except ValueError as e:
            db.rollback()
            return back(str(e))
        total = sum(counts.values())
        _log(db, request, "operator.delete_org", f"Usunięto organizację {name} (id {oid}): {total} wierszy, "
             + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
        db.commit()
    return back(f"Usunięto „{name}” razem ze wszystkimi danymi ({total} wierszy).", None)


# --- powiadomienia dla wlasciciela Sygnavo (app/owner_notify.py) ------------------------------------


@router.get("/operator/powiadomienia", response_class=HTMLResponse)
def notices_page(request: Request, db: Session = Depends(get_db)):
    from . import owner_notify
    from .main import render

    _require(db, request)
    return render(request, db, "operator_notify.html", emails=", ".join(owner_notify.recipients(db)),
                  samples=owner_notify.samples(db), recent=owner_notify.recent(db),
                  sender=config.SYSTEM_MAIL_FROM, test_panel=config.TEST_PANEL)


def _notices_back(request: Request, msg: str) -> RedirectResponse:
    request.session["flash"] = msg
    return RedirectResponse("/operator/powiadomienia", status_code=303)


@router.post("/operator/powiadomienia/adresy")
def notices_emails(request: Request, emails: str = Form(""), db: Session = Depends(get_db)):
    from . import owner_notify

    _require(db, request)
    try:
        lst = owner_notify.parse(emails)
    except ValueError as e:
        return _notices_back(request, f"{e}. Nic nie zmieniono.")
    owner_notify.save_recipients(db, lst)
    _log(db, request, "operator.notify_emails", "Powiadomienia Sygnavo na: " + (", ".join(lst) or "(nikt)"))
    db.commit()
    return _notices_back(request, "Zapisano. Powiadomienia przychodzą na: " + (", ".join(lst) or "nikogo (wyłączone)."))


@router.post("/operator/powiadomienia/test")
def notices_test(request: Request, db: Session = Depends(get_db)):
    from . import owner_notify

    _require(db, request)
    to = owner_notify.recipients(db)
    if not to:
        return _notices_back(request, "Najpierw wpisz adres, na który mają przychodzić powiadomienia.")
    n = owner_notify.queue_tests(db)
    _log(db, request, "operator.notify_test", f"Powiadomienia testowe ({n}) na: {', '.join(to)}")
    db.commit()
    return _notices_back(request, f"Wysyłamy {n} powiadomienia testowe na {', '.join(to)}. Dojdą w ciągu minuty.")


@router.post("/operator/powiadomienia/{nid}/ponow")
def notices_retry(nid: int, request: Request, db: Session = Depends(get_db)):
    from . import owner_notify

    _require(db, request)
    owner_notify.retry(db, nid)
    db.commit()
    return _notices_back(request, "Spróbujemy wysłać jeszcze raz w ciągu minuty.")
