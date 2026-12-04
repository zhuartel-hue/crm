"""Modul Wizyty i grafik (salony, gabinety): osoby i gabinety, godziny pracy, wizyty, kolizje, widok dnia, faktura.

Wszystko w zakresie jednej firmy (company_id). Godziny sa lokalne (czas Warszawy), jak w Zadaniach.
Kolizja: ta sama osoba albo ten sam gabinet w nakladajacym sie czasie (wizyty odwolane sie nie licza).
"""
from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal, InvalidOperation

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from .models import (APPOINTMENT_STATUSES, RESOURCE_COLORS, Appointment, AppointmentItem, Contractor, Product,
                     Resource)

DAYS = ["pon", "wt", "śr", "czw", "pt", "sob", "nd"]
DAYS_FULL = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]
DEFAULT_MINUTES = 30
SLOT = 15  # minuty jednej kratki w widoku dnia
SLOT_PX = 22  # wysokosc kratki
ACTIVE = ("planned", "confirmed", "done", "no_show")  # odwolane nie blokuja terminu


# ---------------------------------------------------------------- godziny pracy

def _hm(v: str) -> dt.time:
    h, m = v.strip().split(":")
    return dt.time(int(h), int(m))


def parse_range(v: str) -> tuple[dt.time, dt.time] | None:
    """'9:00-17:00' -> (9:00, 17:00); puste = wolne. ValueError przy blednym zapisie."""
    v = (v or "").strip().replace("–", "-").replace(" ", "")
    if not v:
        return None
    try:
        a, b = v.split("-")
        start, end = _hm(a), _hm(b)
    except (ValueError, TypeError):
        raise ValueError(f"Godziny pracy zapisz jak 9:00-17:00 (jest „{v}”).") from None
    if end <= start:
        raise ValueError(f"Koniec pracy musi być po początku ({v}).")
    return start, end


def hours_of(r: Resource) -> dict[int, str]:
    try:
        data = json.loads(r.hours or "{}")
    except ValueError:
        data = {}
    return {int(k): str(v) for k, v in data.items() if str(k).isdigit() and v}


def day_hours(r: Resource, day: dt.date) -> tuple[dt.time, dt.time] | None:
    try:
        return parse_range(hours_of(r).get(day.weekday(), ""))
    except ValueError:
        return None


def resources(db: Session, company_id: int, kind: str, active_only: bool = True) -> list[Resource]:
    cond = [Resource.company_id == company_id, Resource.kind == kind]
    if active_only:
        cond.append(Resource.active)
    return list(db.scalars(select(Resource).where(*cond).order_by(Resource.position, Resource.name, Resource.id)))


def own_resource(db: Session, company_id: int, rid, kind: str) -> Resource | None:
    r = db.get(Resource, int(rid)) if str(rid or "").isdigit() else None
    return r if r is not None and r.company_id == company_id and r.kind == kind else None


def save_resources(db: Session, company_id: int, form, kind: str) -> list[str]:
    """Zapis listy osob albo gabinetow z formularza ustawien. Zwraca nazwy nowych pozycji."""
    ids, names = form.getlist(f"{kind}_id"), form.getlist(f"{kind}_name")
    colors, actives = form.getlist(f"{kind}_color"), set(form.getlist(f"{kind}_active"))
    added = []
    for i, name in enumerate(names):
        name = (name or "").strip()[:120]
        rid = ids[i] if i < len(ids) else ""
        r = own_resource(db, company_id, rid, kind) if rid else None
        if r is None and not name:
            continue
        if not name:
            raise ValueError("Każda osoba i każdy gabinet musi mieć nazwę.")
        if r is None:
            used = {x.color for x in resources(db, company_id, kind, active_only=False)}
            r = Resource(company_id=company_id, kind=kind, name=name, hours="", active=True,
                         color=next((c for c in RESOURCE_COLORS if c not in used), RESOURCE_COLORS[0]),
                         position=len(resources(db, company_id, kind, active_only=False)))
            db.add(r)
            added.append(name)
        r.name = name
        color = colors[i] if i < len(colors) else ""
        if color and color.startswith("#") and len(color) in (4, 7):
            r.color = color
        if rid:
            r.active = rid in actives
        if kind == "person":
            hours = {}
            for d in range(7):
                v = (form.get(f"{kind}_h_{rid or 'new' + str(i)}_{d}") or "").strip()
                if parse_range(v):
                    hours[str(d)] = v.replace(" ", "")
            r.hours = json.dumps(hours) if hours else ""
    return added


# ---------------------------------------------------------------- uslugi

def services(db: Session, company_id: int) -> list[Product]:
    return list(db.scalars(select(Product).where(Product.company_id == company_id, Product.active,
                                                 Product.is_service).order_by(Product.name)))


def products_for_sale(db: Session, company_id: int) -> list[Product]:
    """Uslugi najpierw, potem towary (np. kosmetyk sprzedany przy wizycie)."""
    return list(db.scalars(select(Product).where(Product.company_id == company_id, Product.active)
                           .order_by(Product.is_service.desc(), Product.name)))


def _price(v) -> Decimal | None:
    v = (v or "").strip().replace(" ", "").replace(",", ".")
    if not v:
        return None
    try:
        return Decimal(v).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise ValueError(f"Sprawdź cenę „{v}”.") from None


# ---------------------------------------------------------------- wizyty

def overlapping(db: Session, a: Appointment) -> list[Appointment]:
    """Inne wizyty tej osoby albo tego gabinetu w tym samym czasie."""
    who = []
    if a.staff_id:
        who.append(Appointment.staff_id == a.staff_id)
    if a.room_id:
        who.append(Appointment.room_id == a.room_id)
    if not who or a.status == "cancelled":
        return []
    cond = [Appointment.company_id == a.company_id, Appointment.status.in_(ACTIVE), or_(*who),
            Appointment.start_at < a.end_at, Appointment.end_at > a.start_at]
    if a.id:
        cond.append(Appointment.id != a.id)
    return list(db.scalars(select(Appointment).where(*cond).order_by(Appointment.start_at)))


def apply_form(db: Session, a: Appointment, form) -> None:
    """Przepisuje formularz do wizyty. ValueError z komunikatem dla uzytkownika (wtedy nic nie jest zapisane)."""
    cid = form.get("contractor_id") or ""
    c = db.get(Contractor, int(cid)) if cid.isdigit() else None
    a.contractor_id = c.id if c is not None and c.company_id == a.company_id else None
    staff = own_resource(db, a.company_id, form.get("staff_id"), "person")
    room = own_resource(db, a.company_id, form.get("room_id"), "room")
    a.staff_id, a.room_id = (staff.id if staff else None), (room.id if room else None)
    a.notes = (form.get("notes") or "").strip()
    status = form.get("status") or a.status or "planned"
    a.status = status if status in APPOINTMENT_STATUSES else "planned"

    # Uslugi: wiersze item_product / item_name / item_price / item_minutes / item_qty.
    prods, names = form.getlist("item_product"), form.getlist("item_name")
    prices, mins, qtys = form.getlist("item_price"), form.getlist("item_minutes"), form.getlist("item_qty")
    items: list[AppointmentItem] = []
    for i in range(max(len(prods), len(names))):
        pid = prods[i] if i < len(prods) else ""
        p = db.get(Product, int(pid)) if str(pid).isdigit() else None
        if p is not None and p.company_id != a.company_id:
            p = None
        name = ((names[i] if i < len(names) else "") or (p.name if p else "")).strip()[:300]
        if not name:
            continue
        price = _price(prices[i] if i < len(prices) else "")
        if price is None and p is not None:
            price = p.price_gross
        try:
            m = int((mins[i] if i < len(mins) else "") or (p.duration_minutes if p and p.is_service else 0) or 0)
            q = int((qtys[i] if i < len(qtys) else "") or 1)
        except ValueError:
            raise ValueError("Czas i ilość wpisz liczbą.") from None
        items.append(AppointmentItem(position=len(items) + 1, product_id=p.id if p else None, name=name,
                                     quantity=max(1, q), price_gross=price, vat_rate=p.vat_rate if p else "23",
                                     minutes=max(0, m)))

    try:
        day = dt.date.fromisoformat(form.get("day") or "")
        start = dt.datetime.combine(day, _hm(form.get("time") or ""))
    except (ValueError, TypeError):
        raise ValueError("Podaj dzień i godzinę wizyty.") from None
    dur = form.get("duration") or ""
    try:
        minutes = int(dur) if dur.strip() else (sum(i.minutes * i.quantity for i in items) or DEFAULT_MINUTES)
    except ValueError:
        raise ValueError("Czas trwania wpisz w minutach.") from None
    if minutes < 5 or minutes > 12 * 60:
        raise ValueError("Wizyta może trwać od 5 minut do 12 godzin.")
    a.start_at, a.end_at = start, start + dt.timedelta(minutes=minutes)
    if a.contractor_id is None and not items:
        raise ValueError("Wybierz klienta albo usługę.")
    a.items = items


def conflict_message(rows: list[Appointment], a: Appointment) -> str:
    x = rows[0]
    who = x.staff.name if x.staff_id and x.staff_id == a.staff_id and x.staff else (x.room.name if x.room else "")
    client = x.contractor.label if x.contractor else x.title
    return (f"Termin zajęty: {who} ma o {x.start_at:%H:%M}–{x.end_at:%H:%M} wizytę „{client}”. "
            "Zmień godzinę, osobę albo gabinet.")


def outside_hours(a: Appointment) -> str:
    """Ostrzezenie (bez blokady), gdy wizyta wypada poza godzinami pracy osoby."""
    if not a.staff or a.status == "cancelled":
        return ""
    h = day_hours(a.staff, a.start_at.date())
    if h is None:
        return f"{a.staff.name} nie pracuje w {DAYS_FULL[a.start_at.weekday()]} wg grafiku."
    if a.start_at.time() < h[0] or a.end_at.time() > h[1] or a.end_at.date() != a.start_at.date():
        return f"Wizyta wychodzi poza godziny pracy: {a.staff.name} pracuje {h[0]:%H:%M}–{h[1]:%H:%M}."
    return ""


def in_range(db: Session, company_id: int, start: dt.date, end: dt.date) -> list[Appointment]:
    a, b = dt.datetime.combine(start, dt.time()), dt.datetime.combine(end, dt.time())
    return list(db.scalars(select(Appointment).where(Appointment.company_id == company_id, Appointment.start_at < b,
                                                     Appointment.end_at > a)
                           .order_by(Appointment.start_at, Appointment.id)))


def for_contractor(db: Session, company_id: int, contractor_id: int, limit: int = 50) -> list[Appointment]:
    return list(db.scalars(select(Appointment).where(Appointment.company_id == company_id,
                                                     Appointment.contractor_id == contractor_id)
                           .order_by(Appointment.start_at.desc()).limit(limit)))


def day_view(db: Session, company_id: int, day: dt.date) -> dict:
    """Siatka dnia: kolumna na kazda aktywna osobe (+ 'bez osoby', gdy sa takie wizyty), kratki co 15 minut."""
    people = resources(db, company_id, "person")
    rows = in_range(db, company_id, day, day + dt.timedelta(days=1))
    start_h, end_h = 8, 18
    for p in people:
        h = day_hours(p, day)
        if h:
            start_h, end_h = min(start_h, h[0].hour), max(end_h, h[1].hour + (1 if h[1].minute else 0))
    for a in rows:
        s = a.start_at if a.start_at.date() == day else dt.datetime.combine(day, dt.time())
        e = a.end_at if a.end_at.date() == day else dt.datetime.combine(day, dt.time(23, 59))
        start_h, end_h = min(start_h, s.hour), max(end_h, e.hour + (1 if e.minute else 0))
    end_h = min(end_h, 24)
    t0 = dt.datetime.combine(day, dt.time(start_h))
    total = (end_h - start_h) * 60
    by_staff: dict[int | None, list[dict]] = {}
    for a in rows:
        s = max(a.start_at, t0)
        e = min(a.end_at, t0 + dt.timedelta(minutes=total))
        top = (s - t0).total_seconds() / 60 / SLOT * SLOT_PX
        height = max(SLOT_PX, (e - s).total_seconds() / 60 / SLOT * SLOT_PX - 2)
        by_staff.setdefault(a.staff_id, []).append(dict(a=a, top=round(top), height=round(height)))
    cols = [dict(r=p, hours=day_hours(p, day), items=by_staff.get(p.id, [])) for p in people]
    if by_staff.get(None) or not people:
        cols.append(dict(r=None, hours=None, items=by_staff.get(None, [])))
    # Kratki: (godzina, czy pelna godzina, czy w godzinach pracy dla kazdej kolumny)
    slots = []
    for i in range(total // SLOT):
        t = (t0 + dt.timedelta(minutes=i * SLOT)).time()
        slots.append(dict(t=t, label=t.strftime("%H:%M") if t.minute == 0 else "", full=t.minute == 0))
    for c in cols:
        h = c["hours"]
        c["work"] = [bool(h and h[0] <= s["t"] < h[1]) for s in slots]
    return dict(day=day, prev=day - dt.timedelta(days=1), next=day + dt.timedelta(days=1), cols=cols, slots=slots,
                height=len(slots) * SLOT_PX, slot_px=SLOT_PX, title=f"{DAYS_FULL[day.weekday()]} {day:%d.%m.%Y}",
                count=sum(1 for a in rows if a.status != "cancelled"),
                total=sum((a.total_gross for a in rows if a.status in ("done", "confirmed", "planned")), Decimal("0")))


def invoice_data(a: Appointment, company_id: int) -> dict:
    """Dane do services.create_invoice_draft: nabywca z wizyty, pozycje z uslug (ceny brutto)."""
    items = []
    for i in a.items:
        it = dict(name=i.name, quantity=i.quantity, unit="usł." if i.product is None or i.product.is_service else
                  (i.product.unit or "szt."), vat_rate=i.vat_rate or "23")
        if i.product_id:
            it["product_id"] = i.product_id
        if i.price_gross is not None:
            it["unit_price"] = i.price_gross
        items.append(it)
    return dict(company=company_id, kind="vat", prices_gross=True, payment_method="card",
                sale_date=a.start_at.date().isoformat(), buyer={"contractor_id": a.contractor_id}, items=items, due_days=0,
                internal_notes=f"Wizyta {a.start_at:%d.%m.%Y %H:%M}")
