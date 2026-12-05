"""Plan i platnosc: klient sam przechodzi na wyzszy plan Sygnavo (Ustawienia -> Plan i platnosc).

Zasady (decyzja wlasciciela 2026-11-30):
- Mozna tylko w gore: w okresie probnym albo na darmowym Start dowolny plan platny, na oplaconym planie wyzszy.
- Firma sprzedajaca Sygnavo (config.SYGNAVO_SELLER_NIP) od razu wystawia fakture VAT (marka "Sygnavo", termin
  7 dni, numer konta firmy na fakturze) i daje link do zaplaty BLIKIEM / szybkim przelewem (PayU, gdy wlaczone).
  Faktura idzie do KSeF tak, jak ustawiono w tej firmie.
- Nowy plan dziala od razu. Bez oplaconego okresu: faktura za caly okres (miesiac albo rok, jak przy rejestracji),
  oplacone do = dzis + okres. W trakcie oplaconego okresu: tylko doplata (roznica cen x osoby x pozostale dni),
  oplacone do bez zmian.
- Cena za osobe: liczba aktywnych kont w organizacji (co najmniej 1).
- Umowa "Sygnavo" w firmie sprzedajacej dostaje nowy plan, status "aktywna" i date nastepnej platnosci;
  fakturowanie cykliczne zostaje wylaczone (odnowienia wlacza wlasciciel).
- Dodatkowe miejsce (decyzja 30.11.2026, app/quota.py): pakiety +10 GB 9 zl, +100 GB 49 zl, +1 TB 299 zl miesiecznie
  netto, rocznie 12 miesiecy z rabatem (features.year_price). Pierwszy pakiet: faktura za okres (miesiac albo rok), miejsce do konca okresu. Kolejny
  pakiet, gdy jakis dziala: doplata za dni do konca tego samego okresu. Pakiet trafia do pozycji umowy "Sygnavo".
"""
from __future__ import annotations

import datetime as dt
import json
from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import clock
from . import features, owner_notify, quota, services, signup, storage_usage, sygnavo_mails, tenancy
from .db import get_db
from .models import Company, CompanyBrand, Contractor, Invoice, Organisation, RecurringInvoice, User
from .recurring import add_months

router = APIRouter()
DUE_DAYS = 7


def today() -> dt.date:
    return clock.today_local()


def people_count(db: Session, org: Organisation) -> int:
    """Konta placace cene planu. Konto "Pracownik" (modul Pracownicy) nie placi ceny planu: pracownik w kartotece
    kosztuje EMPLOYEE_PRICE (employees_count)."""
    from .users import CLEANER_ROLE, EMPLOYEE_ROLE

    # Konto "Sprzatanie" (modul Apartamenty) tez nie placi ceny planu: modul jest liczony od apartamentow.
    return max(1, db.scalar(select(func.count(User.id)).where(User.organisation_id == org.id,
                                                             User.active.is_(True),
                                                             User.role.not_in((EMPLOYEE_ROLE, CLEANER_ROLE)))) or 0)


def employees_count(db: Session, org: Organisation) -> int:
    """Pracownicy w kartotekach firm organizacji (9 zl za osobe), gdy modul Pracownicy jest wlaczony."""
    from . import pracownicy

    if not features.enabled(org, pracownicy.FEATURE):
        return 0
    return pracownicy.org_employee_count(db, org.id)


def _employees(db: Session, org: Organisation, yearly: bool, prorated: bool) -> dict:
    """Pozycja "Pracownicy" do wyceny: cena za osobe (miesiac albo rok z rabatem) i kwota teraz.
    Przy doplacie za zmiane planu w trakcie okresu nie liczymy jej drugi raz (zaplacona z abonamentem)."""
    from . import pracownicy

    n = employees_count(db, org)
    unit = features.year_price(pracownicy.EMPLOYEE_PRICE) if yearly else pracownicy.EMPLOYEE_PRICE
    return {"employees": n, "emp_unit": unit, "emp_amount": Decimal("0") if prorated else unit * n}


def apartments_count(db: Session, org: Organisation) -> int:
    """Aktywne apartamenty firm organizacji, gdy modul Apartamenty jest wlaczony."""
    from . import apartamenty

    if not features.enabled(org, apartamenty.FEATURE):
        return 0
    return apartamenty.org_apartment_count(db, org.id)


def _apartments(db: Session, org: Organisation, yearly: bool, prorated: bool) -> dict:
    """Pozycja "Apartamenty" do wyceny: pierwszy apartament APT_FIRST, kolejne APT_NEXT (miesiac albo rok z rabatem).
    Przy doplacie za zmiane planu w trakcie okresu nie liczymy jej drugi raz (zaplacona z abonamentem)."""
    from . import apartamenty as ap

    n = apartments_count(db, org)
    first = features.year_price(ap.APT_FIRST) if yearly else ap.APT_FIRST
    nxt = features.year_price(ap.APT_NEXT) if yearly else ap.APT_NEXT
    amount = Decimal("0") if n <= 0 else first + nxt * (n - 1)
    return {"apartments": n, "apt_first": first, "apt_next": nxt, "apt_amount": Decimal("0") if prorated else amount}


def _apartment_items(q: dict, label: str) -> list[dict]:
    """Pozycje faktury/umowy za modul Apartamenty: pierwszy apartament i kolejne osobno (rozne ceny)."""
    n = q.get("apartments") or 0
    if n <= 0:
        return []
    out = [{"name": f"Sygnavo – moduł Apartamenty, {label} (pierwszy apartament)", "quantity": "1", "unit": "szt.",
            "unit_price": f"{q['apt_first']:.2f}", "vat_rate": "23"}]
    if n > 1:
        out.append({"name": f"Sygnavo – moduł Apartamenty, {label} (kolejny apartament)", "quantity": str(n - 1),
                    "unit": "szt.", "unit_price": f"{q['apt_next']:.2f}", "vat_rate": "23"})
    return out

def reception(db: Session, org: Organisation, yearly: bool, prorated: bool) -> dict:
    """Pozycja "Recepcja" do wyceny (modul wizyty, wariant B 5.12.2026): 49 zl za pierwszego specjaliste w grafiku,
    29 zl za kolejnych, najwyzej 299 zl za firme. Przy doplacie za zmiane planu nie liczymy jej drugi raz."""
    from . import appointments

    if not features.enabled(org, "wizyty"):
        return {"specialists": 0, "rec_month": Decimal("0"), "rec_unit": Decimal("0"), "rec_amount": Decimal("0")}
    n = sum(appointments.org_specialists(db, org.id))
    month = appointments.org_reception_price(db, org.id)
    unit = features.year_price(month) if yearly else month
    return {"specialists": n, "rec_month": month, "rec_unit": unit,
            "rec_amount": Decimal("0") if prorated else unit}


def firms_count(db: Session, org: Organisation) -> int:
    with tenancy.scope(None):
        return max(1, db.scalar(select(func.count(Company.id)).where(Company.organisation_id == org.id)) or 0)


def users_count(db: Session, org: Organisation) -> int:
    """Platne konta: osoby x firmy (NIP) organizacji. Wlasciciel 2026-12-04: kazda firma ma ten sam cennik,
    a osoba pracujaca w dwoch firmach liczy sie dwa razy. Jedno logowanie obsluguje wszystkie firmy konta."""
    return people_count(db, org) * firms_count(db, org)


def _rank(db: Session) -> dict[str, int]:
    return {p["key"]: i for i, p in enumerate(features.load_plans(db))}


def paid_active(org: Organisation) -> bool:
    return bool(org.paid_until and org.paid_until >= today() and org.plan not in (signup.FREE_PLAN, features.INTERNAL))


FREE_MSG = "Masz Sygnavo bez opłat. Plan i dodatki ustawia obsługa Sygnavo: napisz do nas, info@sygnavo.com."


def options(db: Session, org: Organisation) -> list[dict]:
    """Plany, na ktore klient moze przejsc, z kwota do zaplaty teraz."""
    if org.plan == features.INTERNAL or features.free_of_charge(org):
        return []
    rank = _rank(db)
    floor = rank.get(org.plan, -1) if paid_active(org) else rank.get(signup.FREE_PLAN, 0)
    out = []
    for p in signup.plan_choices(db):
        if rank[p["key"]] <= floor or not p["month"]:
            continue
        out.append({**p, **quote(db, org, p["key"])})
    return out


def _price(p: dict, yearly: bool) -> Decimal:
    return Decimal(p["year"] if yearly else p["month"])


def quote(db: Session, org: Organisation, key: str) -> dict:
    plans = {p["key"]: p for p in signup.plan_choices(db)}
    new = plans[key]
    yearly = org.billing_period == "rok"
    users = users_count(db, org)
    extra = {"people": people_count(db, org), "firms": firms_count(db, org)}
    if paid_active(org) and org.plan in plans:
        period = 365 if yearly else 30
        left = min((org.paid_until - today()).days + 1, period)
        diff = (_price(new, yearly) - _price(plans[org.plan], yearly)) * users * left / period
        amount = max(Decimal("0"), diff.quantize(Decimal("0.01"), ROUND_HALF_UP))
        return {**extra, **_employees(db, org, yearly, True), **reception(db, org, yearly, True),
                **_apartments(db, org, yearly, True), "amount": amount, "users": users, "yearly": yearly,
                "prorated": True, "days": left, "until": org.paid_until,
                "unit": (amount / users).quantize(Decimal("0.01"), ROUND_HALF_UP)}
    until = add_months(today(), 12 if yearly else 1, today().day) - dt.timedelta(days=1)
    unit = _price(new, yearly)
    emp = _employees(db, org, yearly, False)
    rec = reception(db, org, yearly, False)
    apt = _apartments(db, org, yearly, False)
    return {**extra, **emp, **rec, **apt, "amount": unit * users + emp["emp_amount"] + rec["rec_amount"] + apt["apt_amount"],
            "users": users, "yearly": yearly,
            "prorated": False, "days": 0, "until": until, "unit": unit}


def _specialists(n: int) -> str:
    return f"{n} specjalista" if n == 1 else f"{n} specjalistów"


def _seat(q: dict) -> str:
    """Opis jednostki na fakturze: 1 osoba, a przy kilku firmach 1 osoba w 1 firmie."""
    return "1 osoba w 1 firmie" if q.get("firms", 1) > 1 else "1 osoba"


def _contractor(db: Session, seller: Company, org: Organisation, company: Company, owner: User) -> Contractor:
    ref = signup.source_ref(org.id)
    r = db.scalar(select(RecurringInvoice).where(RecurringInvoice.source_ref == ref))
    if r is None:
        signup.create_contract(db, org, company, owner.name, owner.email)
        db.flush()
        r = db.scalar(select(RecurringInvoice).where(RecurringInvoice.source_ref == ref))
    k = db.get(Contractor, r.contractor_id) if r and r.contractor_id else None
    if k is None:
        raise services.ServiceError("Brak kontrahenta dla tej firmy. Napisz do nas.")
    return k


def change(db: Session, org: Organisation, key: str, owner: User) -> Invoice:
    """Przechodzi na wyzszy plan i wystawia fakture w firmie sprzedajacej. Wywolujacy robi commit."""
    if features.free_of_charge(org):
        raise services.ServiceError(FREE_MSG)
    allowed = {o["key"]: o for o in options(db, org)}
    if key not in allowed:
        raise services.ServiceError("Tego planu nie można teraz wybrać.")
    q = allowed[key]
    seller = signup.seller_company(db)
    if seller is None:
        raise services.ServiceError("Zmiana planu jest chwilowo niedostępna. Napisz do nas: info@sygnavo.com.")
    with tenancy.scope(None):
        company = db.scalar(select(Company).where(Company.organisation_id == org.id).order_by(Company.id))
        k = _contractor(db, seller, org, company, owner)
        period = "rok" if q["yearly"] else "miesiąc"
        if q["prorated"]:
            what = (f"Sygnavo – zmiana planu na {q['name']}, dopłata za {q['days']} dni do "
                    f"{q['until']:%d.%m.%Y} ({_seat(q)})")
        else:
            what = (f"Sygnavo – plan {q['name']}, {period} {today():%d.%m.%Y}–{q['until']:%d.%m.%Y} ({_seat(q)})")
        inv = services.create_invoice_draft(db, f"Sygnavo ({owner.login})", {
            "company": seller.id, "kind": "vat", "payment_method": "transfer", "due_days": DUE_DAYS,
            "prices_gross": False, "buyer": {"contractor_id": k.id},
            "items": [{"name": what, "quantity": q["users"], "unit": "os.", "unit_price": str(q["unit"]),
                       "vat_rate": "23"}] + ([{
                "name": f"Sygnavo – moduł Pracownicy, {period} {today():%d.%m.%Y}–{q['until']:%d.%m.%Y} "
                        "(1 pracownik w kartotece)",
                "quantity": q["employees"], "unit": "os.", "unit_price": str(q["emp_unit"]), "vat_rate": "23"}]
                if q["emp_amount"] else []) + ([{
                "name": f"Sygnavo – moduł Recepcja, {period} {today():%d.%m.%Y}–{q['until']:%d.%m.%Y} "
                        f"({_specialists(q['specialists'])} w grafiku)",
                "quantity": "1", "unit": "szt.", "unit_price": str(q["rec_unit"]), "vat_rate": "23"}]
                if q["rec_amount"] else []) + (_apartment_items(q, f"{period} {today():%d.%m.%Y}–{q['until']:%d.%m.%Y}")
                                               if q["apt_amount"] else []),
        })
        brand = db.scalar(select(CompanyBrand).where(CompanyBrand.company_id == seller.id,
                                                     func.lower(CompanyBrand.name).like("%sygnavo%")))
        inv.brand_id = brand.id if brand else None
        inv.source_ref = signup.source_ref(org.id)
        db.flush()
        old = org.plan
        org.plan, org.chosen_plan, org.trial_ends_at = key, key, None
        if not q["prorated"]:
            org.paid_until = q["until"]
        r = db.scalar(select(RecurringInvoice).where(RecurringInvoice.source_ref == signup.source_ref(org.id)))
        if r is not None:
            full = _price({"month": q["month"], "year": q["year"]}, q["yearly"])
            rec = [{"name": f"Abonament Sygnavo – plan {q['name']} ({period})", "quantity": str(q["users"]),
                    "unit": "os.", "unit_price": f"{full:.2f}", "vat_rate": "23", "product_id": None}]
            if q["employees"]:
                rec.append({"name": f"Sygnavo – moduł Pracownicy ({period}, 1 pracownik w kartotece)",
                            "quantity": str(q["employees"]), "unit": "os.", "unit_price": f"{q['emp_unit']:.2f}",
                            "vat_rate": "23", "product_id": None})
            if q["specialists"]:
                rec.append({"name": f"Sygnavo – moduł Recepcja ({period}, {_specialists(q['specialists'])} w grafiku)",
                            "quantity": "1", "unit": "szt.", "unit_price": f"{q['rec_unit']:.2f}",
                            "vat_rate": "23", "product_id": None})
            rec += [{**it, "product_id": None} for it in _apartment_items(q, period)]
            # Dokupione miejsce zostaje w umowie; dodatek Dokumenty tylko gdy nowy plan go nie ma.
            keep_docs = not features.plan_has(key, DOCS, db)
            for it in json.loads(r.items_json or "[]"):
                name = str(it.get("name", ""))
                if name.startswith("Dodatkowe miejsce") or (keep_docs and name.startswith(DOCS_ITEM)):
                    rec.append(it)
            r.items_json = json.dumps(rec, ensure_ascii=False)
            r.contract_status = "active"
            r.next_date = org.paid_until + dt.timedelta(days=1)
            r.interval_months = 12 if q["yearly"] else 1
        services.audit(db, f"www ({owner.login})", "org.plan_change",
                       f"Zmiana planu {old} → {key}, faktura za {q['amount']} zł netto",
                       company_id=company.id if company else None)
        services.audit(db, f"Sygnavo ({owner.login})", "org.plan_change",
                       f"{org.name}: zmiana planu na {q['name']}, {q['users']} os., {q['amount']} zł netto",
                       company_id=seller.id, entity="invoice", entity_id=inv.id)
        db.commit()
        services.issue_invoice(db, f"Sygnavo ({owner.login})", inv.id)
        m = sygnavo_mails.event(db, "faktura", org, invoice_id=inv.id, **sygnavo_mails.invoice_extra(db, inv))
        owner_notify.on_plan_change(db, org, old, q["users"], q["amount"], inv.number or "", owner.email or owner.login,
                                    client_mail=m)
        db.commit()
        return inv


def pack_quote(db: Session, org: Organisation, key: str) -> dict:
    """Kwota za pakiet miejsca teraz: {gb, month, amount, until, prorated, days}."""
    if key not in quota.PACKS:
        raise services.ServiceError("Nie ma takiego pakietu miejsca.")
    gb, month = quota.PACKS[key]
    yearly = org.billing_period == "rok"
    period_price = features.year_price(month) if yearly else Decimal(month)
    if quota.extra_gb(org) and org.storage_extra_until and org.storage_extra_until >= today():
        period = 365 if yearly else 30
        left = min((org.storage_extra_until - today()).days + 1, period)
        amount = (period_price * left / period).quantize(Decimal("0.01"), ROUND_HALF_UP)
        return {"key": key, "gb": gb, "month": month, "amount": amount, "until": org.storage_extra_until,
                "prorated": True, "days": left, "yearly": yearly}
    until = add_months(today(), 12 if yearly else 1, today().day) - dt.timedelta(days=1)
    return {"key": key, "gb": gb, "month": month, "amount": period_price, "until": until, "prorated": False,
            "days": 0, "yearly": yearly}


def pack_options(db: Session, org: Organisation) -> list[dict]:
    if quota.unlimited(org) or features.free_of_charge(org):
        return []
    return [pack_quote(db, org, k) for k in quota.PACKS]


def _pack_label(gb: int) -> str:
    return "1 TB" if gb == 1000 else f"{gb} GB"


def buy_pack(db: Session, org: Organisation, key: str, owner: User) -> Invoice:
    """Dokupuje miejsce i wystawia fakture w firmie sprzedajacej."""
    if features.free_of_charge(org):
        raise services.ServiceError(FREE_MSG)
    if quota.unlimited(org):
        raise services.ServiceError("Twój plan nie ma limitu miejsca.")
    q = pack_quote(db, org, key)
    seller = signup.seller_company(db)
    if seller is None:
        raise services.ServiceError("Zakup miejsca jest chwilowo niedostępny. Napisz do nas: info@sygnavo.com.")
    with tenancy.scope(None):
        company = db.scalar(select(Company).where(Company.organisation_id == org.id).order_by(Company.id))
        k = _contractor(db, seller, org, company, owner)
        label = _pack_label(q["gb"])
        if q["prorated"]:
            what = f"Sygnavo – dodatkowe miejsce na dane +{label}, dopłata za {q['days']} dni do {q['until']:%d.%m.%Y}"
        else:
            what = (f"Sygnavo – dodatkowe miejsce na dane +{label}, {'rok' if q['yearly'] else 'miesiąc'} "
                    f"{today():%d.%m.%Y}–{q['until']:%d.%m.%Y}")
        inv = services.create_invoice_draft(db, f"Sygnavo ({owner.login})", {
            "company": seller.id, "kind": "vat", "payment_method": "transfer", "due_days": DUE_DAYS,
            "prices_gross": False, "buyer": {"contractor_id": k.id},
            "items": [{"name": what, "quantity": 1, "unit": "szt.", "unit_price": str(q["amount"]), "vat_rate": "23"}],
        })
        brand = db.scalar(select(CompanyBrand).where(CompanyBrand.company_id == seller.id,
                                                     func.lower(CompanyBrand.name).like("%sygnavo%")))
        inv.brand_id = brand.id if brand else None
        inv.source_ref = signup.source_ref(org.id)
        db.flush()
        org.storage_extra_gb = quota.extra_gb(org) + q["gb"]
        org.storage_extra_until = q["until"]
        r = db.scalar(select(RecurringInvoice).where(RecurringInvoice.source_ref == signup.source_ref(org.id)))
        if r is not None:
            items = json.loads(r.items_json or "[]")
            unit = features.year_price(q["month"]) if q["yearly"] else Decimal(q["month"])
            items.append({"name": f"Dodatkowe miejsce na dane +{label} ({'rok' if q['yearly'] else 'miesiąc'})",
                          "quantity": "1", "unit": "szt.", "unit_price": f"{unit:.2f}", "vat_rate": "23",
                          "product_id": None})
            r.items_json = json.dumps(items, ensure_ascii=False)
        org.storage_alert = 0  # nowe progi ostrzezen liczone od nowej puli
        services.audit(db, f"www ({owner.login})", "org.storage_pack",
                       f"Dokupione miejsce +{label}, faktura za {q['amount']} zł netto",
                       company_id=company.id if company else None)
        services.audit(db, f"Sygnavo ({owner.login})", "org.storage_pack",
                       f"{org.name}: dodatkowe miejsce +{label}, {q['amount']} zł netto",
                       company_id=seller.id, entity="invoice", entity_id=inv.id)
        db.commit()
        services.issue_invoice(db, f"Sygnavo ({owner.login})", inv.id)
        m = sygnavo_mails.event(db, "faktura", org, invoice_id=inv.id, **sygnavo_mails.invoice_extra(db, inv))
        owner_notify.on_pack(db, org, label, q["amount"], inv.number or "", owner.email or owner.login, client_mail=m)
        db.commit()
        return inv


DOCS = "dokumenty"
DOCS_ITEM = "Sygnavo – moduł Dokumenty"


def docs_addon(db: Session, org: Organisation) -> dict | None:
    """Oferta modulu Dokumenty jako dodatku (plany Start i Faktury); None, gdy modul juz dziala albo jest w planie.
    Cena: DOCS_ADDON_PRICE za firme (NIP) miesiecznie. Na oplaconym planie doplata za dni do konca okresu."""
    if features.free_of_charge(org):
        return None
    if org.plan == features.INTERNAL or features.enabled(org, DOCS):
        return None
    if features.source(org, DOCS) == "recznie":
        return None  # wylaczony recznie w Panelu Sygnavo
    firms = firms_count(db, org)
    yearly = org.billing_period == "rok"
    unit = features.year_price(features.DOCS_ADDON_PRICE) if yearly else Decimal(features.DOCS_ADDON_PRICE)
    if paid_active(org):
        period = 365 if yearly else 30
        left = min((org.paid_until - today()).days + 1, period)
        amount = (unit * firms * left / period).quantize(Decimal("0.01"), ROUND_HALF_UP)
        return {"firms": firms, "unit": unit, "amount": amount, "until": org.paid_until, "prorated": True,
                "days": left, "yearly": yearly, "month": features.DOCS_ADDON_PRICE}
    until = add_months(today(), 12 if yearly else 1, today().day) - dt.timedelta(days=1)
    return {"firms": firms, "unit": unit, "amount": unit * firms, "until": until, "prorated": False, "days": 0,
            "yearly": yearly, "month": features.DOCS_ADDON_PRICE}


def buy_docs(db: Session, org: Organisation, owner: User) -> Invoice:
    """Wlacza modul Dokumenty jako dodatek i wystawia fakture w firmie sprzedajacej."""
    if features.free_of_charge(org):
        raise services.ServiceError(FREE_MSG)
    q = docs_addon(db, org)
    if q is None:
        raise services.ServiceError("Moduł Dokumenty już działa w Twoim planie.")
    seller = signup.seller_company(db)
    if seller is None:
        raise services.ServiceError("Zakup modułu jest chwilowo niedostępny. Napisz do nas: info@sygnavo.com.")
    with tenancy.scope(None):
        company = db.scalar(select(Company).where(Company.organisation_id == org.id).order_by(Company.id))
        k = _contractor(db, seller, org, company, owner)
        seat = "1 firma (NIP)"
        if q["prorated"]:
            what = f"{DOCS_ITEM}, dopłata za {q['days']} dni do {q['until']:%d.%m.%Y} ({seat})"
            unit_now = (q["amount"] / q["firms"]).quantize(Decimal("0.01"), ROUND_HALF_UP)
        else:
            what = (f"{DOCS_ITEM}, {'rok' if q['yearly'] else 'miesiąc'} {today():%d.%m.%Y}–{q['until']:%d.%m.%Y} "
                    f"({seat})")
            unit_now = q["unit"]
        inv = services.create_invoice_draft(db, f"Sygnavo ({owner.login})", {
            "company": seller.id, "kind": "vat", "payment_method": "transfer", "due_days": DUE_DAYS,
            "prices_gross": False, "buyer": {"contractor_id": k.id},
            "items": [{"name": what, "quantity": q["firms"], "unit": "szt.", "unit_price": str(unit_now),
                       "vat_rate": "23"}],
        })
        brand = db.scalar(select(CompanyBrand).where(CompanyBrand.company_id == seller.id,
                                                     func.lower(CompanyBrand.name).like("%sygnavo%")))
        inv.brand_id = brand.id if brand else None
        inv.source_ref = signup.source_ref(org.id)
        db.flush()
        features.set_enabled(db, org, DOCS, True)
        r = db.scalar(select(RecurringInvoice).where(RecurringInvoice.source_ref == signup.source_ref(org.id)))
        if r is not None:
            items = [it for it in json.loads(r.items_json or "[]") if not str(it.get("name", "")).startswith(DOCS_ITEM)]
            items.append({"name": f"{DOCS_ITEM} ({'rok' if q['yearly'] else 'miesiąc'}, {seat})",
                          "quantity": str(q["firms"]), "unit": "szt.", "unit_price": f"{q['unit']:.2f}",
                          "vat_rate": "23", "product_id": None})
            r.items_json = json.dumps(items, ensure_ascii=False)
        services.audit(db, f"www ({owner.login})", "org.addon",
                       f"Moduł Dokumenty jako dodatek, faktura za {q['amount']} zł netto",
                       company_id=company.id if company else None)
        services.audit(db, f"Sygnavo ({owner.login})", "org.addon",
                       f"{org.name}: moduł Dokumenty, {q['firms']} firm(a), {q['amount']} zł netto",
                       company_id=seller.id, entity="invoice", entity_id=inv.id)
        db.commit()
        services.issue_invoice(db, f"Sygnavo ({owner.login})", inv.id)
        m = sygnavo_mails.event(db, "faktura", org, invoice_id=inv.id, **sygnavo_mails.invoice_extra(db, inv))
        owner_notify.on_addon(db, org, "Dokumenty", q["amount"], inv.number or "", owner.email or owner.login,
                              client_mail=m)
        db.commit()
        return inv


def invoices(db: Session, org: Organisation) -> list[dict]:
    """Faktury Sygnavo dla tej organizacji (wystawione), z linkiem do zaplaty."""
    from .online_pay import service as pay

    out = []
    with tenancy.scope(None):
        rows = db.scalars(select(Invoice).where(Invoice.source_ref == signup.source_ref(org.id),
                                               Invoice.status == "issued").order_by(Invoice.id.desc()).limit(24)).all()
        for inv in rows:
            company = db.get(Company, inv.company_id)
            link = None
            if pay.invoice_payable(inv) and pay.active(db, company) is not None:
                link = pay.ensure_link(db, invoice=inv)
            out.append({"inv": inv, "pay": f"/zaplac/{link.token}" if link else "",
                        "bank": inv.pay_account, "seller": company.name})
        db.commit()
    return out


# --- strony ----------------------------------------------------------------------------------------


def _ctx(request: Request, db: Session) -> tuple[Organisation, User]:
    user = db.get(User, request.session.get("user_id") or 0)
    if user is None or user.role != "wlasciciel":
        raise HTTPException(403, "Plan i płatność zmienia właściciel firmy.")
    org = db.get(Organisation, user.organisation_id)
    return org, user


@router.get("/ustawienia/plan")
def plan_page(request: Request, db: Session = Depends(get_db)):
    from .main import render

    org, _ = _ctx(request, db)
    names = features.plan_names(db)
    return render(request, db, "plan.html", org=org, plan_name=names.get(features.effective_plan(org) or "", ("", ""))[0],
                  base_name=names.get(org.plan, ("", ""))[0], chosen_name=names.get(org.chosen_plan or "", ("", ""))[0],
                  in_trial=features.in_trial(org), paid=paid_active(org), options=options(db, org),
                  free=features.free_of_charge(org),
                  invoices=invoices(db, org), internal=org.plan == features.INTERNAL,
                  seller_ok=signup.seller_company(db) is not None,
                  usage=storage_usage.for_organisation(db, org.id), human_size=storage_usage.human,
                  quota=quota.state(db, org, fresh=True), packs=pack_options(db, org),
                  invoice_limit=quota.invoice_limit(db, org), extra_gb=quota.extra_gb(org),
                  employees=employees_count(db, org), docs=docs_addon(db, org),
                  reception=reception(db, org, False, False), apartments=apartments_count(db, org))


@router.post("/ustawienia/plan/dokumenty")
def plan_docs(request: Request, db: Session = Depends(get_db)):
    org, user = _ctx(request, db)
    try:
        inv = buy_docs(db, org, user)
    except services.ServiceError as e:
        db.rollback()
        request.session["flash"] = str(e)
        return RedirectResponse("/ustawienia/plan#dodatki", status_code=303)
    request.session["flash"] = (f"Gotowe: moduł Dokumenty działa od razu (menu Organizacja → Dokumenty). Faktura "
                                f"{inv.number} jest poniżej, zapłać ją w ciągu {DUE_DAYS} dni.")
    return RedirectResponse("/ustawienia/plan#dodatki", status_code=303)


@router.post("/ustawienia/plan/miejsce")
def plan_pack(request: Request, pakiet: str = Form(""), db: Session = Depends(get_db)):
    org, user = _ctx(request, db)
    try:
        inv = buy_pack(db, org, pakiet, user)
    except services.ServiceError as e:
        db.rollback()
        request.session["flash"] = str(e)
        return RedirectResponse("/ustawienia/plan#miejsce", status_code=303)
    request.session["flash"] = (f"Gotowe: dodatkowe miejsce działa od razu. Faktura {inv.number} jest poniżej, "
                                f"zapłać ją w ciągu {DUE_DAYS} dni.")
    return RedirectResponse("/ustawienia/plan#miejsce", status_code=303)


@router.post("/ustawienia/plan")
def plan_change(request: Request, plan: str = Form(""), db: Session = Depends(get_db)):
    org, user = _ctx(request, db)
    try:
        inv = change(db, org, plan, user)
    except services.ServiceError as e:
        db.rollback()
        request.session["flash"] = str(e)
        return RedirectResponse("/ustawienia/plan", status_code=303)
    request.session["flash"] = (f"Gotowe: masz plan {features.plan_names(db)[plan][0]}. Faktura {inv.number} "
                                f"jest poniżej, zapłać ją w ciągu {DUE_DAYS} dni.")
    return RedirectResponse("/ustawienia/plan", status_code=303)


@router.get("/ustawienia/plan/faktura/{invoice_id}.pdf")
def plan_invoice_pdf(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    from .pdf import render_invoice

    org, _ = _ctx(request, db)
    with tenancy.scope(None):
        inv = db.get(Invoice, invoice_id)
        if inv is None or inv.status != "issued" or inv.source_ref != signup.source_ref(org.id):
            raise HTTPException(404)
        from .online_pay import service as online_pay
        online_pay.ensure_pdf_link(db, inv)
        db.commit()
        data = render_invoice(inv)
        name = (inv.number or "faktura").replace("/", "-")
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="Sygnavo-{name}.pdf"'})
